from datetime import datetime, timedelta, timezone

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotAuthenticated, NotFound, Throttled
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from alerts import kafka
from feed import commentary, es, summary, topics
from feed.models import UserEvent
from feed.scoring import cap_per_symbol, dedupe, holding_weights, key, merge_symbols, symbol_weights
from market.models import Disclosure, Instrument, Watchlist
from portfolio.models import Holding
from market.queries import Unavailable, get_instrument, score_as_of

ATTENTION_KEY = "feed:attention"
# 명세서 4.4: 관심도 랭킹 10분 캐시
ATTENTION_TTL = 600
CLICK_DAYS = 30
CLICK_TTL = 600


def attention_snapshot() -> tuple[list[dict], datetime]:
    """(랭킹, 집계 창의 끝). FeedUnavailable은 캐시하지 않고 그대로 올린다."""
    got = cache.get(ATTENTION_KEY)
    if got is None:
        end = es.anchor(datetime.now(timezone.utc))
        got = (es.attention(now=end), end)
        cache.set(ATTENTION_KEY, got, ATTENTION_TTL)
    return got


def attention_cached() -> list[dict]:
    # 종목 목록 sort=attention과 피드 대체 목록은 랭킹만 쓴다
    return attention_snapshot()[0]


def _unavailable(e: Exception) -> Response:
    return Response({"detail": str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def with_names(rows: list[dict]) -> list[dict]:
    keys = {(r["market"], r["symbol"]) for r in rows}
    names = {(i.market, i.symbol): i.name for i in Instrument.objects.filter(
        market__in={m for m, _ in keys}, symbol__in={s for _, s in keys})}
    return [{**r, "name": names.get((r["market"], r["symbol"]))} for r in rows]


@api_view(["GET"])
@permission_classes([AllowAny])
def instrument_news(request, market, symbol):
    inst = get_instrument(market, symbol)
    try:
        return Response(es.instrument_news(inst.market, inst.symbol))
    except es.FeedUnavailable as e:
        return _unavailable(e)


# 명세서 4.3 digest: 공시는 하루 한 번 들어와 30일, 피드의 주의 공시는 '새로 나온 것'이라 7일
DIGEST_DISCLOSURE_DAYS = 30
FEED_EVENT_DAYS = 7
FEED_SUMMARY_TOP = 3


def disclosure_digest(inst, now: datetime) -> dict:
    rows = list(Disclosure.objects.filter(instrument=inst, filed_at__gte=now - timedelta(days=DIGEST_DISCLOSURE_DAYS))
                .order_by("-filed_at", "source_id").values("filed_at", "title", "event_type"))
    events = {}
    for r in rows:
        # 최신 순으로 돌므로 종류마다 처음 본 것이 가장 최근 건이다
        if r["event_type"]:
            e = events.setdefault(r["event_type"], {"event_type": r["event_type"], "count": 0,
                                                    "latest": {"filed_at": r["filed_at"], "title": r["title"]}})
            e["count"] += 1
    latest = rows[0] if rows else None
    return {"days": DIGEST_DISCLOSURE_DAYS, "count": len(rows), "events": list(events.values()),
            "latest": {"filed_at": latest["filed_at"], "title": latest["title"]} if latest else None}


# 로그인 없이 부르는 화면 요청이라 종목마다 잠깐 캐시한다. 새 기사는 매시 들어오므로 1분 늦어도 된다
DIGEST_TTL = 60


@api_view(["GET"])
@permission_classes([AllowAny])
def instrument_digest(request, market, symbol):
    # 요약은 저장하지 않고 요청 때 센다. 새 기사·공시가 들어오면 다음 요청에 바로 반영된다(LLM 요약은 범위 밖)
    inst = get_instrument(market, symbol)
    cache_key = f"feed:digest:{inst.market}:{inst.symbol}"
    body = cache.get(cache_key)
    if body is None:
        now = datetime.now(timezone.utc)
        end = es.anchor(now)
        try:
            news = es.news_digest(inst.market, inst.symbol, end)
            news["stories"] = es.top_stories(inst.market, inst.symbol, now)
        except es.FeedUnavailable:
            # ES가 꺼져도 공시 요약은 DB에서 줄 수 있다. 꺼진 응답은 캐시하지 않는다
            news = None
        body = {"news": news, "disclosures": disclosure_digest(inst, now),
                "as_of": end.isoformat(timespec="seconds"), "method": "digest@1"}
        if news is not None:
            cache.set(cache_key, body, DIGEST_TTL)
    return Response(body)


class NewsSummaryThrottle(UserRateThrottle):
    # 하루 호출 상한은 모두가 나눠 쓴다. 한 계정이 종목을 돌며 다 쓰면 그날 다른 사람은 요약을 못 본다
    scope = "news_summary"


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def instrument_news_summary(request, market, symbol):
    # LLM 호출 비용이 들어 로그인한 사람만 부른다. 종목마다 한 시간에 한 번만 만든다(feed/summary.py)
    inst = get_instrument(market, symbol)
    now = datetime.now(timezone.utc)
    hit = summary.cached(inst.market, inst.symbol, now)
    if hit is not None:
        return Response(hit)
    # 캐시 적중은 Claude를 부르지 않아 세지 않는다. @throttle_classes는 뷰에 들어오기 전에 세므로 직접 검사한다
    throttle = NewsSummaryThrottle()
    if not throttle.allow_request(request, None):
        raise Throttled(throttle.wait())
    return Response(summary.get_summary(inst.market, inst.symbol, inst.name, now))


class CommentaryThrottle(UserRateThrottle):
    scope = "commentary"


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def instrument_commentary(request, market, symbol):
    # 명세서 4.3 commentary: 상세를 열 때 만들고 그 종목 점수 기준일마다 한 번이다(feed/commentary.py)
    inst = get_instrument(market, symbol)
    try:
        as_of = score_as_of(inst.market)[inst.market]
    except (Unavailable, KeyError):
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    hit = commentary.cached(inst, as_of)
    if hit is not None:
        return Response(hit)
    # news-summary와 같이 캐시 적중은 세지 않는다
    throttle = CommentaryThrottle()
    if not throttle.allow_request(request, None):
        raise Throttled(throttle.wait())
    return Response(commentary.get_commentary(inst, as_of, datetime.now(timezone.utc)))


@api_view(["GET"])
@permission_classes([AllowAny])
def news_briefing(request):
    # 명세서 4.3 news-briefing: 시장마다 한 시간에 한 번만 만들어 호출이 하루 48번(성공 기준)으로 정해지므로
    # 로그인 없이 연다(첫 화면에 보인다)
    market = request.query_params.get("market")
    if market not in summary.MARKET_NAME:
        raise serializers.ValidationError({"market": ["kr 또는 us여야 합니다."]})
    return Response(summary.get_briefing(market, datetime.now(timezone.utc)))


def my_pairs(user) -> list[tuple[str, str]]:
    """보유(모든 포트폴리오) ∪ 즐겨찾기 종목."""
    held = Holding.objects.filter(portfolio__user=user, instrument__isnull=False).values_list(
        "instrument__market", "instrument__symbol")
    watch = Watchlist.objects.filter(user=user).values_list("instrument__market", "instrument__symbol")
    return sorted({*held, *watch})


def topic_snapshot(request) -> dict:
    scope = request.query_params.get("scope", "market")
    if scope not in ("market", "mine"):
        raise serializers.ValidationError({"scope": ["market 또는 mine이어야 합니다."]})
    # 시장 전체는 첫 화면에도 쓸 수 있게 로그인 없이 열고, 내 종목만 로그인을 본다
    if scope == "mine" and not request.user.is_authenticated:
        raise NotAuthenticated()
    return topics.snapshot(scope, my_pairs(request.user) if scope == "mine" else [], datetime.now(timezone.utc))


@api_view(["GET"])
@permission_classes([AllowAny])
def news_topics(request):
    # 명세서 4.3 news/topics: 워드 클라우드의 낱말. 낱말별 기사는 topics/articles가 따로 준다(응답을 작게 둔다)
    try:
        snap = topic_snapshot(request)
    except es.FeedUnavailable as e:
        return _unavailable(e)
    return Response({k: snap[k] for k in topics.PUBLIC})


@api_view(["GET"])
@permission_classes([AllowAny])
def news_topic_articles(request):
    try:
        snap = topic_snapshot(request)
    except es.FeedUnavailable as e:
        return _unavailable(e)
    word = (request.query_params.get("word") or "").strip()
    rows = snap["articles"].get(word.lower())
    # 회차가 바뀌어 구름에서 빠진 낱말도 여기로 온다. 화면은 토픽을 다시 받는다
    if rows is None:
        raise NotFound("지금 토픽에 없는 낱말입니다.")
    return Response({"results": rows, "word": word, "scope": snap["scope"], "to": snap["to"]})


def feed_summary(pairs: list[tuple[str, str]]) -> dict:
    """명세서 4.4: 보유·즐겨찾기 중 기사가 평소보다 많은 종목, 최근 주의 공시가 나온 종목, 함께 묶은 이야기."""
    now = datetime.now(timezone.utc)
    end = es.anchor(now)
    wanted = set(pairs)
    insts = {(i.market, i.symbol): i for i in Instrument.objects.filter(
        market__in={m for m, _ in pairs}, symbol__in={s for _, s in pairs}) if (i.market, i.symbol) in wanted}

    def named(r):
        i = insts.get((r["market"], r["symbol"]))
        return {**r, "name": i.name if i else None}

    busy = es.busy_symbols(pairs, end)[:FEED_SUMMARY_TOP]
    events, seen = [], set()
    for r in (Disclosure.objects.filter(instrument_id__in=[i.id for i in insts.values()], event_type__isnull=False,
                                        filed_at__gte=now - timedelta(days=FEED_EVENT_DAYS))
              .order_by("-filed_at", "source_id")
              .values("instrument__market", "instrument__symbol", "event_type", "filed_at", "title")):
        k = (r["instrument__market"], r["instrument__symbol"])
        # 한 종목은 가장 최근 주의 공시 하나만 보인다
        if k in seen:
            continue
        seen.add(k)
        events.append({"market": k[0], "symbol": k[1], "event_type": r["event_type"], "filed_at": r["filed_at"],
                       "title": r["title"]})
        if len(events) == FEED_SUMMARY_TOP:
            break
    stories = es.feed_stories(pairs, now)
    return {"busy": [named(r) for r in busy], "events": [named(r) for r in events], "event_days": FEED_EVENT_DAYS,
            "stories": [{**st, "symbols": [named(x) for x in st["symbols"]]} for st in stories],
            "as_of": end.isoformat(timespec="seconds")}


@api_view(["GET"])
@permission_classes([AllowAny])
def attention_ranking(request):
    try:
        rows, end = attention_snapshot()
    except es.FeedUnavailable as e:
        return _unavailable(e)
    # 명세서 4.4: 기준 시각은 응답 시각이 아니라 집계 창의 끝(직전 01시 전체 회차)
    return Response({"results": with_names(rows), "as_of": end.isoformat(timespec="seconds"),
                     "method": "attention@1"})


class EventSerializer(serializers.Serializer):
    event = serializers.ChoiceField([e for e, _ in UserEvent.EVENTS])
    market = serializers.ChoiceField(["kr", "us"])
    symbol = serializers.CharField(max_length=20)
    doc_id = serializers.CharField(max_length=64, required=False, allow_null=True, allow_blank=True)

    def validate(self, data):
        inst = Instrument.objects.filter(market=data["market"], symbol=data["symbol"].upper()).first()
        if inst is None:
            raise serializers.ValidationError({"symbol": ["없는 종목입니다."]})
        return {**data, "symbol": inst.symbol}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def events(request):
    s = EventSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    e = UserEvent.objects.create(user=request.user, **s.validated_data)
    # id는 ES user-event의 _id다(명세서 2.7). Kafka 오프셋은 볼륨을 지우면 다시 0부터라 쓰지 않는다
    value = {"id": e.pk, "user_key": request.user.user_key, "event": e.event, "market": e.market, "symbol": e.symbol,
             "doc_id": e.doc_id or None, "ts": e.ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    # 명세서 2.6·4.3: 저장이 롤백되면 보내지 않는다. Kafka가 없는 service 프로필에서도 send가 실패를 삼켜 201이다
    transaction.on_commit(lambda: kafka.send("user.event", f"{e.market}:{e.symbol}", value))
    return Response({}, status=status.HTTP_201_CREATED)


def clicks(user) -> dict[str, int]:
    # 명세서 4.4: 누른 횟수는 최근 30일, 10분 캐시. user-event 색인이 아니라 DB에서 센다(색인은 Kibana용)
    cache_key = f"feed:clicks:{user.pk}"
    got = cache.get(cache_key)
    if got is None:
        since = datetime.now(timezone.utc) - timedelta(days=CLICK_DAYS)
        rows = (UserEvent.objects.filter(user=user, ts__gte=since).values("market", "symbol")
                .annotate(n=Count("id")))
        got = {key(r["market"], r["symbol"]): r["n"] for r in rows}
        cache.set(cache_key, got, CLICK_TTL)
    return got


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def feed(request):
    # 피드는 포트폴리오를 고르지 않는다. 사용자의 모든 포트폴리오 보유를 합쳐 본다
    holding = holding_weights(Holding.objects.filter(portfolio__user=request.user))
    watch = {key(m, s) for m, s in Watchlist.objects.filter(user=request.user)
             .values_list("instrument__market", "instrument__symbol")}
    weights = symbol_weights(holding, watch, clicks(request.user))
    try:
        fallback = not weights
        if fallback:
            # 보유·관심·누른 기록이 없으면(현금만 있는 경우 포함) 관심도 상위 종목을 같은 비중으로 보여 준다
            weights = {key(r["market"], r["symbol"]): 1.0 for r in attention_cached()}
        items = cap_per_symbol(merge_symbols(dedupe(es.feed(weights))), es.PER_SYMBOL)[:es.FEED_SIZE] if weights else []
    except es.FeedUnavailable as e:
        return _unavailable(e)
    # 요약은 내 종목(보유·즐겨찾기)만 본다. 대체 목록(관심도 상위)이면 랭킹과 같은 말이라 주지 않는다.
    # 요약은 덧붙인 칸이라 그 질의가 실패해도 목록은 그대로 준다
    mine = sorted({tuple(k.split(":", 1)) for k in [*holding, *watch]})
    try:
        summary = feed_summary(mine) if mine else None
    except es.FeedUnavailable:
        summary = None
    results = [{**r, "symbols": with_names(r["symbols"])} for r in with_names(items)]
    return Response({"results": results, "fallback": fallback, "summary": summary, "method": "feed@1"})
