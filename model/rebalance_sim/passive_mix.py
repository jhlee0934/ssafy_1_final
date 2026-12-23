"""RESULT.md '같은 비율 단순 계산'을 다시 낸다. 저장된 시뮬레이션(simulation 표)과 일봉이 있는 개발 DB에서 돌린다.

    cd backend
    POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py shell -c "exec(open('../model/rebalance_sim/passive_mix.py', encoding='utf-8').read())"

1. 관리·지수 실행마다 점검 뒤 보유의 주식(asset_class=equity) 평가액 중 국내 몫을 점검일 종가로 재 성향별로 평균한다.
2. 성향 템플릿 비율대로 주식은 KODEX 200·SPY, 채권은 114260·AGG 반반, 현금은 원화로 들고
   2개월 점검일마다 템플릿 비율로 되돌린다. 주식의 국내 몫을 0.5와 1의 관리 실행 값으로 각각 돌린다.
   심리 기울기·덜기·정수 주는 넣지 않는다.
"""
import statistics as st
from collections import defaultdict
from datetime import date

import pandas as pd

from risk.performance import stats
from risk.performance_data import load_prices_krw
from risk.profiles import TEMPLATES
from simulation.models import Simulation

END = date(2026, 12, 8)
runs = list(Simulation.objects.exclude(variant="hold"))
held = sorted({f'{h["market"]}:{h["symbol"]}' for s in runs for c in s.checks for h in c["holdings"] if "symbol" in h})
px = load_prices_krw(held, date(2019, 12, 1), END).ffill()

kr_share = defaultdict(list)
for s in runs:
    xs = []
    for c in s.checks:
        row = px.loc[:c["date"]].iloc[-1]
        v = {"kr": 0.0, "us": 0.0}
        for h in c["holdings"]:
            if h.get("asset_class") == "equity":
                v[h["market"]] += h["quantity"] * row[f'{h["market"]}:{h["symbol"]}']
        if v["kr"] + v["us"] > 0:
            xs.append(v["kr"] / (v["kr"] + v["us"]))
    kr_share[(s.risk_profile, s.variant)].append(st.mean(xs))
kr_share = {k: st.mean(v) for k, v in kr_share.items()}

keys = ["kr:069500", "us:SPY", "kr:114260", "us:AGG"]
p = load_prices_krw(keys, date(2020, 1, 2), END)[keys].ffill()
grid_run = Simulation.objects.get(risk_profile="neutral", seed_krw=10_000_000, check_months=2, variant="managed")
grid = {p.index[p.index.searchsorted(pd.Timestamp(c["date"]))] for c in grid_run.checks}


def passive(w: dict, kr: float) -> dict:
    value, qty, cash, out = 1.0, None, 0.0, []
    for d, row in p.iterrows():
        if qty is not None:
            value = float((qty * row).sum()) + cash
        if qty is None or d in grid:
            target = pd.Series({"kr:069500": w["stock"] * kr, "us:SPY": w["stock"] * (1 - kr),
                                "kr:114260": w["bond"] / 2, "us:AGG": w["bond"] / 2})
            qty, cash = value * target / row, value * w["cash"]
        out.append(value)
    return stats(pd.Series(out, index=p.index))


for prof in ("stable", "neutral", "aggressive"):
    managed = kr_share[(prof, "managed")]
    print(f"{prof}: 주식 국내 몫 관리 {managed:.3f} 지수 {kr_share[(prof, 'index')]:.3f}")
    for kr in (0.5, managed):
        s = passive(TEMPLATES[prof], kr)
        print(f"  국내 {kr:.3f}: {s['return']:.1%} / {s['volatility']:.1%} / {s['max_drawdown']:.1%}")
