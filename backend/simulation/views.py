"""주기별 시뮬레이션 API(JMC-76, 명세서 4.3). 가상 포트폴리오 결과라 로그인 없이 준다."""
import re
from datetime import date, datetime

import pandas as pd
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from market.models import Instrument, MarketSentiment
from risk.performance import benchmark_line, drawdown_periods, valuation
from risk.performance_data import BENCHMARKS, KST, SEED, load_prices_krw
from risk.performance_views import NO_BENCHMARK, _benchmark, _iso, _stats
from risk.profiles import PROFILES
from simulation.dca import MODES, dca_history
from simulation.models import METHOD, Simulation

# 명세서 1: 계산 응답의 method. 적립식 매수 규칙(매수일·끝수 처리)이 바뀌면 판을 올린다
DCA_METHOD = "dca@1"
DCA_AMOUNT_RANGE = (10_000, 100_000_000)
LIST_FIELDS = ("id", "risk_profile", "seed_krw", "check_months", "start", "end", "summary")


@api_view(["GET"])
@permission_classes([AllowAny])
def simulation_list(request):
    profile = request.query_params.get("risk_profile")
    if profile is not None and profile not in PROFILES:
        raise ValidationError({"risk_profile": [f"{', '.join(PROFILES)} 중 하나여야 합니다."]})
    # 조정 안 함(hold)은 결과 문서에서만 비교하고 화면에 내지 않는다
    rows = Simulation.objects.filter(variant="managed").values(*LIST_FIELDS)
    if profile:
        rows = rows.filter(risk_profile=profile)
    order = list(PROFILES)
    rows = sorted(rows, key=lambda r: (order.index(r["risk_profile"]), r["seed_krw"], r["check_months"]))
    return Response({"results": rows, "method": METHOD})


@api_view(["GET"])
@permission_classes([AllowAny])
def simulation_detail(request, pk: int):
    bench_key = _benchmark(request.query_params)
    run = get_object_or_404(Simulation, pk=pk, variant="managed")
    days = pd.to_datetime([r["date"] for r in run.series])
    bench = "{}:{}".format(*BENCHMARKS[bench_key])
    closes = load_prices_krw([bench], run.start, run.end)[bench]
    # 벤치마크가 쉰 날(다른 시장 거래일)은 직전 종가를 쓴다
    closes = closes.reindex(closes.index.union(days)).ffill().reindex(days)
    ratio = closes / closes.iloc[0]
    first = run.series[0]["value_krw"]
    # 시뮬레이션은 입출금이 없어 벤치마크 선은 첫날 평가액을 그대로 들고 있을 때의 값이다
    series = [{**r, "benchmark_krw": round(first * float(x))} for r, x in zip(run.series, ratio)]
    index = pd.Series([r["index"] for r in run.series], index=days)
    return Response({
        "id": run.id, "risk_profile": run.risk_profile, "seed_krw": run.seed_krw, "check_months": run.check_months,
        "start": run.start, "end": run.end, "benchmark": bench_key, "method": run.method, "series": series,
        "checks": [{k: v for k, v in c.items() if k != "holdings"} for c in run.checks],
        "sentiment": _sentiment(run.start, run.end),
        "drawdowns": [{"start": p["start"].date(), "end": p["end"].date(), "depth": round(p["depth"], 4)}
                      for p in drawdown_periods(index)],
        "summary": {"portfolio": run.summary, "benchmark": _stats(ratio)},
    })


def _sentiment(start: date, end: date) -> list[dict]:
    by_day: dict[date, dict] = {}
    for m, d, s in (MarketSentiment.objects.filter(date__gte=start, date__lte=end)
                    .values_list("market", "date", "score_5d").order_by("date")):
        by_day.setdefault(d, {"date": d, "kr": None, "us": None})[m] = s
    return list(by_day.values())


@api_view(["GET"])
@permission_classes([AllowAny])
def dca(request):
    """적립식 시뮬레이션(JMC-90, 명세서 3.8). 요청 때 계산하고 적재하지 않는다."""
    q = request.query_params
    market, symbol, mode = q.get("market"), q.get("symbol"), q.get("mode")
    if not market or not symbol:
        raise ValidationError({"symbol": ["종목을 골라 주세요."]})
    if mode not in MODES:
        raise ValidationError({"mode": [f"{', '.join(MODES)} 중 하나여야 합니다."]})
    start = _month(q.get("start"))
    amount = _amount(q.get("amount")) if mode == "amount" else None
    bench_key = _benchmark(q)
    inst = get_object_or_404(Instrument, market=market, symbol=symbol)

    key = f"{market}:{symbol}"
    today = datetime.now(KST).date()
    # 종목 열만 읽어야 달력이 그 종목의 거래일이 되고, 매수일이 그 종목이 실제로 거래된 날이 된다
    prices = load_prices_krw([key, "cash:KRW"], start, today)
    history = dca_history(prices[key], pd.Timestamp(start), mode, key, amount)
    if not history:
        raise ValidationError({"start": ["고른 달부터는 이 종목의 시세가 없습니다."]})
    v = valuation(history, prices)
    days = v.value.index

    bench = "{}:{}".format(*BENCHMARKS[bench_key])
    # 가격표는 달력을 시작일 이후로 자른다. 첫 매수일에 벤치마크 시장이 쉬면(한국 종목과 SPY, 미국 종목과 KODEX 200)
    # 직전 종가가 잘려 나가 아래 ffill로도 못 채우므로 조금 앞부터 읽는다
    closes = load_prices_krw([bench], days[0].date() - SEED, today)[bench]
    # 벤치마크가 쉰 날(다른 시장 거래일)은 직전 종가를 쓴다
    closes = closes.reindex(closes.index.union(days)).ffill().reindex(days)
    if not closes.iloc[0] > 0:
        # 첫 매수일에 벤치마크 시세가 없으면 나눗셈이 inf·NaN이 되어 응답이 500이 된다
        return Response({"detail": NO_BENCHMARK}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    line = benchmark_line(v, closes)
    paid = v.flows.cumsum()
    held = history[-1][1]
    return Response({
        "market": market, "symbol": symbol, "name": inst.name, "mode": mode, "amount_krw": amount,
        "start": _iso(days[0]), "as_of": _iso(days[-1]), "benchmark": bench_key, "method": DCA_METHOD,
        "buys": len(history),
        "series": [{"date": _iso(d), "value_krw": round(v.value[d]), "paid_krw": round(paid[d]),
                    "benchmark_krw": round(line[d]), "index": round(float(v.index[d]), 6)} for d in days],
        "drawdowns": [{"start": _iso(p["start"]), "end": _iso(p["end"]), "depth": round(p["depth"], 4)}
                      for p in drawdown_periods(v.index)],
        "summary": {
            "portfolio": {**_dca_stats(v.value.iloc[-1], paid.iloc[-1], v.index),
                          "shares": held[key], "cash_krw": round(held["cash:KRW"])},
            "benchmark": _dca_stats(line.iloc[-1], paid.iloc[-1], closes / closes.iloc[0]),
        },
    })


def _month(raw) -> date:
    if not raw or not re.fullmatch(r"\d{4}-\d{2}", raw):
        raise ValidationError({"start": ["YYYY-MM 형식이어야 합니다."]})
    try:
        return date(int(raw[:4]), int(raw[5:]), 1)
    except ValueError:
        raise ValidationError({"start": ["YYYY-MM 형식이어야 합니다."]}) from None


def _amount(raw) -> int:
    lo, hi = DCA_AMOUNT_RANGE
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = None
    if n is None or not lo <= n <= hi:
        raise ValidationError({"amount": ["1만 원 이상 1억 원 이하의 정수여야 합니다."]})
    return n


def _dca_stats(final, paid, index) -> dict:
    # 낸 돈 대비(gain)는 돈 가중 단순 비율이고, 변동성·최대 낙폭은 입출금을 뺀 시간가중 지수로 낸다(명세서 3.8)
    s = _stats(index)
    return {"final_krw": round(final), "paid_krw": round(paid), "gain": round(float(final / paid - 1), 4),
            "volatility": s["volatility"], "max_drawdown": s["max_drawdown"]}
