"""주기별 시뮬레이션 API(JMC-76, 명세서 4.3). 가상 포트폴리오 결과라 로그인 없이 준다."""
from datetime import date

import pandas as pd
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from market.models import MarketSentiment
from risk.performance import drawdown_periods
from risk.performance_data import BENCHMARKS, load_prices_krw
from risk.performance_views import _benchmark, _stats
from risk.profiles import PROFILES
from simulation.models import METHOD, Simulation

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
