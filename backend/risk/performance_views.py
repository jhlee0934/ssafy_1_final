"""성과 API(명세서 3.8, 4.3). risk/views.py와 나눈 것은 JMC-75가 그 파일을 크게 고쳐 취합 때 충돌하지 않게 하려는 것이다."""
from datetime import date, datetime, timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from portfolio.models import pick_portfolio
from risk import performance_summary
from risk.base import base_allocation
from risk.calc import portfolio_risk
from risk.data import Unavailable, load_assets
from risk.performance import asset_key, benchmark_line, compare, drawdown, drawdown_periods, stats, valuation
from risk.performance_data import BENCHMARKS, KST, align_history, applied_day, load_prices_krw, load_snapshots
from risk.profiles import PROFILES
from risk.serializers import EvaluateSerializer
from risk.views import _allocation, _prepare

# 252거래일을 휴장일까지 넉넉히 덮는 달력 기간
DAILY_WINDOW = timedelta(days=400)
# 첫 저장이 마지막 종가일보다 뒤일 때 그 종가일을 찾으려고 거슬러 읽는 기간(연휴·배치 지연을 덮는다)
LOOKBACK = timedelta(days=30)
# 명세서 1: 계산 응답의 method. 시간가중수익률 계산 방식이 바뀌면 판을 올린다
METHOD = "twr@1"
NO_BENCHMARK = "벤치마크 시세가 아직 없습니다."
EMPTY = {"series": [], "snapshots": [], "drawdowns": [], "summary": None, "price_range_krw": None,
         "target_sigma": None}


class NoBenchmark(Exception):
    """시계열 첫날에 벤치마크 종가가 없다. 부르는 쪽이 503으로 바꾼다."""


def _benchmark(params) -> str:
    key = params.get("benchmark") or "kodex200"
    if key not in BENCHMARKS:
        raise ValidationError({"benchmark": [f"{', '.join(BENCHMARKS)} 중 하나여야 합니다."]})
    return key


def _from(params) -> date | None:
    raw = params.get("from")
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValidationError({"from": ["YYYY-MM-DD 형식이어야 합니다."]}) from None


def _iso(ts) -> str:
    return ts.date().isoformat()


def _current(items: list[dict], user) -> dict:
    """마지막 스냅숏 보유의 3.3 가격 범위와 투자성향 목표 변동성(설계 2026-12-08 4.3, evaluate의 profile.target_sigma와 같은 값)."""
    none = {"price_range_krw": None, "target_sigma": None}
    holdings = [{k: r[k] for k in ("cash_currency", "quantity")} if "cash_currency" in r
                else {k: r[k] for k in ("market", "symbol", "quantity")} for r in items]
    if not holdings:
        return none
    # evaluate 전체(군집·경고)를 돌리지 않고 두 값만 낸다. 배치가 없거나 시세가 끊긴 종목이 있으면 비운다
    try:
        p = _prepare(holdings)
    except (Unavailable, ValidationError):
        return none
    out = {**none, "price_range_krw": [round(x) for x in portfolio_risk(p.weights, p.sigmas, p.corr, p.total).price_range_krw]}
    try:
        alloc = _allocation(p, base_allocation(user, user.risk_profile), PROFILES[user.risk_profile])
    except Unavailable:
        # 지수 ETF 예측이 없으면 목표만 비운다. 가격 범위는 보유 종목 예측만으로 나온다
        return out
    return {**out, "target_sigma": round(alloc.target_sigma, 4)}


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def performance(request):
    bench_key, start = _benchmark(request.query_params), _from(request.query_params)
    portfolio = pick_portfolio(request.user, request.query_params.get("portfolio"))
    try:
        return Response(_performance(request.user, portfolio, bench_key, start))
    except NoBenchmark:
        return Response({"detail": NO_BENCHMARK}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class PerformanceSummaryThrottle(UserRateThrottle):
    scope = "performance_summary"


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def performance_summary_view(request):
    # 명세서 4.6: 성과 API와 같은 조건을 받아 같은 값으로 요약한다
    user = request.user
    bench_key, start = _benchmark(request.query_params), _from(request.query_params)
    portfolio = pick_portfolio(user, request.query_params.get("portfolio"))
    if portfolio:
        # 적중은 Claude를 부르지 않아 횟수에 세지 않는다(진단과 같다)
        hit = performance_summary.cached(user, portfolio, start, bench_key)
        if hit is not None:
            return Response(hit)
        throttle = PerformanceSummaryThrottle()
        if not throttle.allow_request(request, None):
            raise Throttled(throttle.wait())
    try:
        return Response(performance_summary.get_summary(
            user, portfolio, start, bench_key, lambda: _performance(user, portfolio, bench_key, start), timezone.now()))
    except NoBenchmark:
        return Response({"detail": NO_BENCHMARK}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _performance(user, portfolio, bench_key: str, start: date | None) -> dict:
    head = {"benchmark": bench_key, "from": start.isoformat() if start else None, "as_of": None, "method": METHOD}
    snaps = load_snapshots(portfolio) if portfolio else None
    if not snaps or not snaps.dates:
        return {**head, **EMPTY}

    bench = "{}:{}".format(*BENCHMARKS[bench_key])
    # cash:USD 열은 그날 환율이다. 보유에 없어도 읽어 달러 보기용 usdkrw로 싣는다(평가는 보유 키만 쓴다)
    keys = sorted({k for h in snaps.holdings for k in h} | {bench, "cash:USD"})
    first, today = snaps.dates[0], datetime.now(KST).date()
    begin = max(first, start) if start else first
    prices = load_prices_krw(keys, begin, today)
    if prices.empty and begin == first:
        # 종가가 아직 없는 날(배치 뒤 오늘) 처음 저장했으면 마지막 종가일 하나로 지금 보유를 보여 준다
        prices = load_prices_krw(keys, first - LOOKBACK, today).iloc[-1:]
    if prices.empty:
        return {**head, **EMPTY}

    # from보다 앞선 스냅숏은 달력 첫날로 모여 그날 보유가 되므로, 지수는 from에서 1.0으로 다시 출발한다
    v = valuation(align_history(snaps, prices.index), prices)
    days = v.value.index
    if not prices[bench].loc[days[0]] > 0:
        # 가격표는 시세가 한 번도 없는 날을 0으로 채운다. 그대로 나누면 inf·NaN이 응답에 실려 500이 된다
        raise NoBenchmark
    line = benchmark_line(v, prices[bench])
    flags = {}
    for d, fp in zip(snaps.dates, snaps.from_proposal):
        day = applied_day(d, prices.index)
        flags[day] = flags.get(day, False) or fp
    bench_index = prices[bench].loc[days] / prices[bench].loc[days[0]]
    # 요약의 최대 낙폭과 같은 지수로 낸다(입출금 제외, 명세서 3.8)
    dd, bench_dd = drawdown(v.index), drawdown(bench_index)
    return {
        **head, "from": _iso(days[0]), "as_of": _iso(days[-1]),
        "series": [{"date": _iso(d), "value_krw": round(v.value[d]), "benchmark_krw": round(line[d]),
                    "index": round(float(v.index[d]), 6), "usdkrw": _fx(prices.loc[d, "cash:USD"]),
                    "drawdown": round(float(dd[d]), 4), "benchmark_drawdown": round(float(bench_dd[d]), 4)}
                   for d in days],
        "snapshots": [{"date": _iso(d), "flow_krw": round(v.flows[d]), "from_proposal": flags[d]}
                      for d in days if d in flags],
        "drawdowns": [{"start": _iso(p["start"]), "end": _iso(p["end"]), "depth": round(p["depth"], 4)}
                      for p in drawdown_periods(v.index)],
        # 벤치마크 선은 입출금을 더한 금액이라, 요약은 입출금이 없는 가격 비율(시간가중과 같다)로 낸다
        "summary": {"portfolio": _stats(v.index), "benchmark": _stats(bench_index)},
        **_current(snaps.items[-1], user),
    }


def _fx(x) -> float | None:
    # 가격표는 환율이 한 번도 없는 날을 0으로 채운다. 화면이 0으로 나누지 않게 null로 낸다
    return round(float(x), 2) if x > 0 else None


def _round(x):
    return round(x, 4) if x is not None else None


def _stats(index) -> dict:
    return {k: _round(x) for k, x in stats(index).items()}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def benchmark(request):
    s = EvaluateSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    bench_key = _benchmark(request.data)
    market, symbol = BENCHMARKS[bench_key]
    try:
        p = _prepare(s.validated_data["holdings"])
        try:
            bench_assets, bench_meta = load_assets([{"market": market, "symbol": symbol, "quantity": 1}])
        except ValidationError:
            bench_assets = None
    except Unavailable:
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if bench_assets is None:
        # 벤치마크 ETF가 종목 표나 시세에 없는 것은 사용자의 입력 오류(400 holdings)가 아니라 데이터 미비다
        return Response({"detail": NO_BENCHMARK}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    keys = [asset_key(a) for a in p.assets]
    bench = f"{market}:{symbol}"
    end = max(date.fromisoformat(d) for d in p.meta["as_of"].values())
    daily = load_prices_krw([*keys, bench], end - DAILY_WINDOW, end)
    got = compare(p.weights, p.meta["returns"], bench_meta["returns"][0],
                  daily[keys].set_axis(range(len(keys)), axis=1), daily[bench])
    methods = sorted({a["forecast_method"] for a in [*p.assets, *bench_assets] if a.get("forecast_method")})
    sigma_p = portfolio_risk(p.weights, p.sigmas, p.corr, p.total).sigma_p
    bench_sigma = bench_assets[0]["sigma"]
    equity = float(sum(w for w, a in zip(p.weights, p.assets) if a["asset_class"] == "equity"))
    return Response({
        "benchmark": bench_key, "as_of": p.meta["as_of"], "method": "+".join([*methods, "lw@1", "bench@1"]),
        "common_start": _iso(got["common_start"]),
        "sigma_ratio": round(sigma_p / bench_sigma, 4) if bench_sigma > 0 else None,
        "beta": _round(got["beta"]), "correlation": _round(got["correlation"]),
        "max_drawdown": {k: round(v, 4) for k, v in got["max_drawdown"].items()},
        # 벤치마크 둘(SPY, KODEX 200)은 모두 주식 ETF다
        "equity_weight": {"portfolio": round(equity, 4), "benchmark": 1.0},
    })
