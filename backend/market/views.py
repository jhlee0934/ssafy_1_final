from datetime import date, timedelta
from functools import reduce
from operator import or_

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Avg, Case, Count, F, FloatField, OuterRef, Q, RowRange, Subquery, Value, When, Window
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotAuthenticated, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from market import recommend, search, sentiment
from market.tree import cluster_tree, instrument_cluster
from market.models import (Disclosure, Fundamentals, FxDaily, Instrument, PriceDaily, RiskScore, VolForecast,
                           Watchlist)
from market.queries import (Unavailable, fundamentals_as_of, get_instrument, last_trade_date, latest_close,
                            score_as_of, sector_stats)
from risk.calc import price_range
from risk.data import quote_krw

MARKETS = ["kr", "us"]
SCORE_COLS = ["total", "grade", "s_vol", "s_drawdown", "s_liquidity", "s_financial", "s_event"]
FLAG_COLS = ["new_listing", "insufficient", "suspended"]
NO_BATCH = {"detail": "배치 결과가 아직 없습니다."}
INSTRUMENT_COLS = ["market", "symbol", "name", "currency", "exchange", "sector", "is_etf", "asset_class",
                   "risk_bucket", "leveraged", "listed_at"]
FUNDAMENTAL_COLS = ["per", "pbr", "per_sector_pct", "per_5y_pct", "pbr_sector_pct", "pbr_5y_pct", "op_income_yoy",
                    "ma200_gap", "ma200_days"]
# 명세서 3.3: 가격 범위의 기본 방법
RANGE_METHOD = "sym_normal"
MA_DAYS = 200
DISCLOSURE_LIMIT = 20

# 종목명·코드 자동완성이라 이보다 긴 입력은 붙여 넣기 실수로 본다
MAX_Q = 50


@api_view(["GET"])
@permission_classes([AllowAny])
def search_view(request):
    # 상단 검색창은 로그인 전에도 쓴다(명세서 4.3)
    q = request.query_params.get("q", "").strip()
    zone = request.query_params.get("zone") or None
    if len(q) > MAX_Q:
        raise ValidationError({"q": [f"검색어는 {MAX_Q}자 이하로 입력해 주세요."]})
    if zone is not None and zone not in search.ZONES:
        raise ValidationError({"zone": ["zone은 stock, bond, etf 중 하나입니다."]})
    # 입력 중에 지운 경우다. 빈 질의는 ES가 전부 맞는 것으로 볼 수 있어 부르지 않는다
    if not q:
        return Response([])
    try:
        return Response(search.search(q, zone))
    except search.SearchUnavailable as e:
        return Response({"detail": str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


# 보유 자산 한도(risk.serializers.HoldingList)와 같다
QUOTES_MAX = 100


class QuoteItemSerializer(serializers.Serializer):
    market = serializers.ChoiceField(MARKETS, error_messages={"invalid_choice": "market은 kr, us 중 하나입니다."})
    symbol = serializers.CharField(max_length=20)

    def validate_symbol(self, value):
        return value.upper()


class QuotesSerializer(serializers.Serializer):
    items = QuoteItemSerializer(many=True, allow_empty=False, max_length=QUOTES_MAX)


@api_view(["POST"])
@permission_classes([AllowAny])
def instrument_quotes(request):
    """처음 구성 화면의 장바구니·채권 기본값에 쓰는 마지막 종가의 원화 환산(명세서 4.3).
    없는 종목과 시세가 없는 종목은 오류 대신 응답에서 뺀다: 하나 때문에 나머지 가격까지 못 받으면 장바구니가 멈춘다."""
    s = QuotesSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    keys = list(dict.fromkeys((i["market"], i["symbol"]) for i in s.validated_data["items"]))
    found = {(i.market, i.symbol): i for i in Instrument.objects.filter(
        reduce(or_, (Q(market=m, symbol=sym) for m, sym in keys)), active=True)}
    as_of, usdkrw, prices = quote_krw(list(found.values()))
    if not as_of:
        return Response(NO_BATCH, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    items = []
    for k in keys:
        inst = found.get(k)
        if inst is None or inst.id not in prices:
            continue
        price, price_krw = prices[inst.id]
        items.append({**{c: getattr(inst, c) for c in ("market", "symbol", "name", "currency", "is_etf", "asset_class")},
                      "price": price, "price_krw": price_krw})
    return Response({"as_of": {m: d.isoformat() for m, d in as_of.items()}, "usdkrw": usdkrw, "items": items})


WATCHLIST_MAX = 100


class WatchItemSerializer(serializers.Serializer):
    market = serializers.ChoiceField(MARKETS, error_messages={"invalid_choice": "market은 kr, us 중 하나입니다."})
    symbol = serializers.CharField(max_length=20)

    def validate(self, data):
        # 미국 티커는 대문자로 저장한다(BRK.B). 국내 숫자 코드는 바뀌지 않는다
        insts = Instrument.objects.filter(market=data["market"], symbol=data["symbol"].upper())
        # 지울 때는 상장폐지 종목(active=false)도 찾는다: 담아 둔 뒤 빠진 종목이 목록과 한도를 계속 차지하지 않게
        if self.context.get("active_only", True):
            insts = insts.filter(active=True)
        inst = insts.first()
        if inst is None:
            raise ValidationError({"symbol": ["없는 종목입니다."]})
        return inst


def _watch_response(user, code=status.HTTP_200_OK) -> Response:
    rows = Watchlist.objects.filter(user=user).order_by("created_at", "id").values(
        "instrument__market", "instrument__symbol", "instrument__name")
    rows = [{"market": r["instrument__market"], "symbol": r["instrument__symbol"], "name": r["instrument__name"]}
            for r in rows]
    return Response(rows, status=code)


@api_view(["GET", "POST", "DELETE"])
def watchlist(request):
    if request.method == "GET":
        return _watch_response(request.user)
    s = WatchItemSerializer(data=request.data, context={"active_only": request.method == "POST"})
    s.is_valid(raise_exception=True)
    inst = s.validated_data
    mine = Watchlist.objects.filter(user=request.user)
    if request.method == "DELETE":
        # 이미 없는 종목을 지워도 성공으로 본다: 두 탭에서 같은 종목을 지우는 경우가 있다
        mine.filter(instrument=inst).delete()
        return _watch_response(request.user)
    with transaction.atomic():
        # 두 탭이 서로 다른 종목을 동시에 담으면 한도 검사를 둘 다 통과해 100개를 넘는다. 사용자 행을 잠가 차례로 센다
        get_user_model().objects.select_for_update().filter(pk=request.user.pk).first()
        if mine.filter(instrument=inst).exists():
            return _watch_response(request.user)
        if mine.count() >= WATCHLIST_MAX:
            raise ValidationError(f"즐겨찾기는 {WATCHLIST_MAX}개까지 담을 수 있습니다.")
        # 잠금이 한도 초과를 막고, 그래도 같은 종목이 겹치면 get_or_create가 유일 제약 충돌을 기존 행으로 받는다
        _, created = Watchlist.objects.get_or_create(user=request.user, instrument=inst)
    return _watch_response(request.user, status.HTTP_201_CREATED if created else status.HTTP_200_OK)


def _score(rs: RiskScore) -> dict:
    return {**{c: getattr(rs, c) for c in SCORE_COLS}, "flags": [c for c in FLAG_COLS if getattr(rs, c)]}


class ListParams(serializers.Serializer):
    market = serializers.ChoiceField(MARKETS, required=False)
    sector = serializers.CharField(max_length=50, required=False)
    grade = serializers.IntegerField(min_value=1, max_value=5, required=False)
    sort = serializers.ChoiceField(["score", "value", "attention"], default="score")
    order = serializers.ChoiceField(["asc", "desc"], default="desc")
    zone = serializers.ChoiceField(list(search.ZONES), required=False)
    watch = serializers.BooleanField(default=False)


# 명세서 3.7의 입력 구역. 자동완성(search._zone_filter)과 같은 기준이라 목록과 검색이 같은 종목을 '채권'으로 본다
ZONE_Q = {
    "stock": Q(instrument__is_etf=False),
    "bond": Q(instrument__is_etf=True, instrument__asset_class="bond"),
    "etf": Q(instrument__is_etf=True) & ~Q(instrument__asset_class="bond"),
}


@api_view(["GET"])
@permission_classes([AllowAny])
def instrument_list(request):
    p = ListParams(data=request.query_params)
    p.is_valid(raise_exception=True)
    p = p.validated_data
    try:
        as_of = score_as_of(p.get("market"))
    except Unavailable:
        return Response(NO_BATCH, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if "market" in p:
        as_of = {m: d for m, d in as_of.items() if m == p["market"]}
        if not as_of:
            return Response(NO_BATCH, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    latest = RiskScore.objects.filter(reduce(or_, (Q(instrument__market=m, as_of=d) for m, d in as_of.items())))
    # 명세서 1장: 계산 결과 응답에는 항상 method. 필터에 맞는 행이 없어도 그 as_of의 방법을 주도록 필터 전에 읽는다
    method = ",".join(sorted(set(latest.order_by().values_list("method", flat=True).distinct())))
    qs = latest.filter(instrument__active=True).select_related("instrument")
    if "sector" in p:
        qs = qs.filter(instrument__sector=p["sector"])
    if "grade" in p:
        qs = qs.filter(grade=p["grade"])
    if "zone" in p:
        qs = qs.filter(ZONE_Q[p["zone"]])
    if p["watch"]:
        # 목록은 로그인 없이 부르지만 즐겨찾기(watchlist)는 사용자 것이라 이 조건만 로그인을 요구한다(비로그인 403, /watchlist와 같다)
        if not request.user.is_authenticated:
            raise NotAuthenticated()
        qs = qs.filter(instrument__in=Watchlist.objects.filter(user=request.user).values("instrument"))
    day_value = Subquery(PriceDaily.objects.filter(instrument=OuterRef("instrument"), date=OuterRef("as_of"))
                         .values("value")[:1], output_field=FloatField())
    # 상세 화면과 같은 _fx로 미국 점수 기준일 이하 환율을 쓴다. 기준일 뒤 환율이 쌓여도 두 화면의 원화 값이 같다
    fx = (_fx(as_of["us"]) or {}).get("usdkrw") if "us" in as_of else None
    # 두 시장을 한 줄로 세우므로 미국 거래대금은 원화로 바꾼다. 환율이 아직 없으면 미국 행은 값 없음으로 뒤에 선다.
    # 화면의 거래대금 열(5.2)이 정렬 키와 같은 값을 보이도록 정렬과 상관없이 붙인다
    qs = qs.annotate(value_krw=Case(When(instrument__market="us", then=day_value * fx if fx else None),
                                    default=day_value, output_field=FloatField()))
    if p["sort"] == "value":
        key = F("value_krw")
    elif p["sort"] == "attention":
        key = _attention_key()
    else:
        key = F("total")
    keys = [] if key is None else [key.asc(nulls_last=True) if p["order"] == "asc" else key.desc(nulls_last=True)]
    qs = qs.order_by(*keys, "instrument__market", "instrument__symbol")

    paginator = PageNumberPagination()
    page = paginator.paginate_queryset(qs, request)
    # 추천 점수는 자른 페이지 종목만 한 번에 읽는다(쿼리 하나)
    recs = recommend.latest([rs.instrument_id for rs in page])
    weights = recommend.current_weights()
    rows = [{"market": rs.instrument.market, "symbol": rs.instrument.symbol, "name": rs.instrument.name,
             "currency": rs.instrument.currency, "sector": rs.instrument.sector, "is_etf": rs.instrument.is_etf,
             **_score(rs),
             "value_krw": round(rs.value_krw) if rs.value_krw is not None else None,
             "recommend": recommend.payload(recs[rs.instrument_id], weights.get(rs.instrument.market))
             if rs.instrument_id in recs else None}
            for rs in page]
    resp = paginator.get_paginated_response(rows)
    resp.data["as_of"] = {m: d.isoformat() for m, d in as_of.items()}
    resp.data["method"] = method
    return resp


def _attention_key():
    from feed.es import FeedUnavailable
    from feed.views import attention_cached

    # 뉴스 검색 서버가 꺼져도 목록 화면은 멈추지 않게, 관심도 없이(모두 값 없음) 기본 순서로 준다
    try:
        rows = attention_cached()
    except FeedUnavailable:
        rows = []
    whens = [When(instrument__market=r["market"], instrument__symbol=r["symbol"], then=Value(r["ratio"]))
             for r in rows]
    # 상수로는 ORDER BY를 할 수 없다(Postgres). 관심도가 없으면 None을 돌려 정렬 키를 뺀다
    return Case(*whens, default=Value(None), output_field=FloatField()) if whens else None


def _fx(as_of: date) -> dict | None:
    # 명세서 5.5: 미국 종목 가격은 원화 환산을 같이 쓴다. 점수 기준일 이후 환율은 쓰지 않는다
    row = FxDaily.objects.filter(date__lte=as_of).order_by("-date").values("usdkrw", "date").first()
    return {"usdkrw": row["usdkrw"], "date": row["date"].isoformat()} if row else None


@api_view(["GET"])
@permission_classes([AllowAny])
def instrument_detail(request, market, symbol):
    inst = get_instrument(market, symbol)
    try:
        as_of = score_as_of(inst.market)[inst.market]
    except (Unavailable, KeyError):
        return Response(NO_BATCH, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    rs = RiskScore.objects.filter(instrument=inst, as_of=as_of).first()
    vf = VolForecast.objects.filter(instrument=inst, as_of=as_of).first()
    price = latest_close(inst, as_of)
    last_trade = last_trade_date(inst, as_of)
    fund_as_of = fundamentals_as_of(inst.market).get(inst.market)
    fund = Fundamentals.objects.filter(instrument=inst, as_of=fund_as_of).first() if fund_as_of else None
    instrument = {c: getattr(inst, c) for c in INSTRUMENT_COLS}
    cluster, cluster_reason = instrument_cluster(inst)
    rec = recommend.latest([inst.id]).get(inst.id)
    stats = (sector_stats(inst.market, as_of, fund_as_of).get(inst.sector)
             if inst.sector and not inst.is_etf else None)
    return Response({
        "instrument": instrument,
        "score": _score(rs) if rs else None,
        "forecast": {
            "sigma_ann": vf.sigma_ann if vf else None,
            "method": vf.method if vf else None,
            "as_of": as_of.isoformat(),
            # 예측이 없어도(신규 상장·정지) 현재가는 대시보드 카드에 쓴다
            "price_range": list(price_range(price, vf.sigma_ann)) if vf and price is not None else None,
            "price": price,
            "last_trade": last_trade.isoformat() if last_trade else None,
            "range_method": RANGE_METHOD,
        },
        "fundamentals": {**{c: getattr(fund, c) for c in FUNDAMENTAL_COLS}, "as_of": fund.as_of.isoformat()}
        if fund else None,
        "fx": _fx(as_of) if inst.market == "us" else None,
        "as_of": as_of.isoformat(),
        "method": rs.method if rs else None,
        # ETF·상장 60거래일 미만은 추천 점수 대상이 아니라 null이다(명세서 3.9)
        "recommend": recommend.payload(rec, recommend.current_weights().get(inst.market)) if rec else None,
        "sector_stats": {"sector": inst.sector, **stats, "as_of": as_of.isoformat()} if stats else None,
        # 종목 화면의 '종목 묶음 지도에서 보기'(명세서 5.4). 지도에서 고를 수 있는 하위 묶음만
        "cluster": cluster,
        "cluster_reason": cluster_reason,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def instrument_prices(request, market, symbol):
    inst = get_instrument(market, symbol)
    try:
        start = date.fromisoformat(request.query_params["from"]) if "from" in request.query_params else None
    except ValueError:
        raise ValidationError({"from": ["날짜는 YYYY-MM-DD 형식입니다."]})
    rows = PriceDaily.objects.filter(instrument=inst)
    if start is None:
        last = rows.order_by("-date").values_list("date", flat=True).first()
        start = last - timedelta(days=365) if last else None
    if start:
        # 일반 열 필터는 윈도 계산 전에 걸려 창을 줄이므로, from 앞 199행이 들어가게 하한을 당겨 읽고 파이썬에서 자른다
        lead = rows.filter(date__lt=start).order_by("-date").values_list("date", flat=True)[MA_DAYS - 2:MA_DAYS - 1]
        lead = lead.first()
        if lead:
            rows = rows.filter(date__gte=lead)
    frame = RowRange(start=-(MA_DAYS - 1), end=0)
    rows = rows.annotate(
        ma=Window(Avg("close"), order_by="date", frame=frame),
        n=Window(Count("close"), order_by="date", frame=frame),
    ).order_by("date")
    # 명세서 4.3: 200거래일이 안 되면 이동평균을 비운다(fundamentals.py의 ma200_gap과 같은 행 기준)
    return Response([{"date": r.date, "close": r.close, "ma200": r.ma if r.n >= MA_DAYS else None}
                     for r in rows if not start or r.date >= start])


@api_view(["GET"])
@permission_classes([AllowAny])
def instrument_disclosures(request, market, symbol):
    inst = get_instrument(market, symbol)
    rows = Disclosure.objects.filter(instrument=inst).order_by("-filed_at", "source_id")[:DISCLOSURE_LIMIT]
    return Response(list(rows.values("filed_at", "form", "title", "event_type", "url")))


@api_view(["GET"])
@permission_classes([AllowAny])
def market_sentiment(request):
    # 시장 전체의 정보라 로그인 없이 준다. 한 시장만 있으면 그 시장만 내고 나머지는 null(두 시장 배치가 따로 돈다)
    latest = sentiment.latest_sentiment()
    if not latest:
        return Response(NO_BATCH, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response({m: sentiment.payload(latest[m]) if m in latest else None for m in MARKETS})


@api_view(["GET"])
@permission_classes([AllowAny])
def clusters_tree(request):
    # 군집 지도는 개인 보유와 무관한 시장 정보라 로그인 없이 준다
    tree = cluster_tree()
    if tree is None:
        return Response(NO_BATCH, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(tree)
