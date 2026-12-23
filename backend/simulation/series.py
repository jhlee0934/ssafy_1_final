"""점검 기록 → 날마다의 평가액·자산군 비율(명세서 3.8의 성과 계산을 그대로 쓴다)."""
from datetime import date

import pandas as pd

from risk.allocation import asset_group
from risk.performance import asset_key, stats, valuation
from risk.performance_data import applied_day, load_prices_krw

GROUPS = ("stock", "bond", "cash")


def build_series(checks: list[dict], end: date) -> tuple[list[dict], dict]:
    # 첫 점검은 반영되지 않았어도(오류) 시작 보유가 있으니 시계열의 시작점이다
    steps = [c for n, c in enumerate(checks) if n == 0 or c["applied"]]
    group = {asset_key(h): asset_group(h) for c in steps for h in c["holdings"]}
    start = date.fromisoformat(steps[0]["date"])
    prices = load_prices_krw(sorted(group), start, end)
    merged: dict[pd.Timestamp, dict[str, float]] = {}
    for c in steps:
        merged[applied_day(date.fromisoformat(c["date"]), prices.index)] = {asset_key(h): h["quantity"]
                                                                            for h in c["holdings"]}
    history = sorted(merged.items())
    v = valuation(history, prices)

    rows, held, changes = [], {}, dict(history)
    for d in v.value.index:
        held = changes.get(d, held)
        by_group = dict.fromkeys(GROUPS, 0.0)
        for k, q in held.items():
            by_group[group[k]] += q * prices.at[d, k]
        total = sum(by_group.values())
        rows.append({"date": d.date().isoformat(), "value_krw": round(float(v.value[d])), "index": float(v.index[d]),
                     **{g: (by_group[g] / total if total > 0 else 0.0) for g in GROUPS}})
    summary = {**stats(v.index), "final_krw": rows[-1]["value_krw"], "checks": len(checks),
               "applied": sum(1 for c in checks if c["applied"]), "errors": sum(1 for c in checks if c["error"])}
    return rows, summary
