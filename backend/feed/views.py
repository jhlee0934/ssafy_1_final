from datetime import datetime, timedelta, timezone

from django.core.cache import cache
from django.db.models import Count
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from feed import es
from feed.models import UserEvent
from feed.scoring import cap_per_symbol, dedupe, holding_weights, key, symbol_weights
from market.models import Instrument, Watchlist
from portfolio.models import Holding
from market.queries import get_instrument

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
    # 명세서 4.3: user.event 발행은 JMC-60(Kafka) 뒤. 그전에는 저장만 한다
    UserEvent.objects.create(user=request.user, **s.validated_data)
    return Response({}, status=status.HTTP_201_CREATED)


def clicks(user) -> dict[str, int]:
    # 명세서 4.4: 누른 횟수는 최근 30일, 10분 캐시. JMC-60(user-event 색인) 전까지 DB에서 센다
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
        items = cap_per_symbol(dedupe(es.feed(weights)), es.PER_SYMBOL)[:es.FEED_SIZE] if weights else []
    except es.FeedUnavailable as e:
        return _unavailable(e)
    return Response({"results": with_names(items), "fallback": fallback, "method": "feed@1"})
