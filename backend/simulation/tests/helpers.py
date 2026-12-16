"""model/rebalance_sim/inputs.py가 쓰는 점검일 폴더를 흉내 낸다."""
import json
from datetime import date
from pathlib import Path

import pandas as pd


def write_inputs(folder: Path, day: date, as_of: dict[str, date], friday: date, stocks: list[tuple[str, str]],
                 sigma: float = 0.3, risk_total: float = 40.0, rec_total: float = 60.0,
                 clusters: dict[tuple[str, str], str] | None = None,
                 candidates: list[tuple[str, str]] | None = None,
                 caps: dict[tuple[str, str], float] | None = None, styles: dict[str, str] | None = None) -> Path:
    """stocks의 종목마다 예측·위험 점수·추천 점수 한 줄을 쓴다. 군집·후보 행은 candidates(없으면 stocks 전부)에만
    쓰고, clusters로 종목의 군집 ID를 정한다. 시가총액은 caps(없으면 1e12 − n × 1e9), 상위 군집의 스타일은
    styles(없으면 gp-{n+1} → gs-{n+1})로 정한다."""
    out = folder / day.isoformat()
    out.mkdir(parents=True)
    clusters, caps, styles = clusters or {}, caps or {}, styles or {}
    rows = [{"market": m, "symbol": s} for m, s in stocks]
    pd.DataFrame([{**r, "as_of": as_of[r["market"]], "sigma_ann": sigma, "method": "har@1"} for r in rows]) \
        .to_csv(out / "vol_forecast.csv", index=False)
    pd.DataFrame([{**r, "as_of": as_of[r["market"]], "total": risk_total, "grade": 3, "s_vol": 40.0, "s_drawdown": 40.0,
                   "s_liquidity": 30.0, "s_financial": 40.0, "s_event": None, "new_listing": False,
                   "insufficient": False, "suspended": False, "method": "pct4+dil@2"} for r in rows]) \
        .to_csv(out / "risk_score.csv", index=False)
    pd.DataFrame([{**r, "as_of": as_of[r["market"]], "total": rec_total, "s_trend": 60.0, "s_momentum": 60.0,
                   "s_earnings": 60.0, "s_value": None, "ema": False, "situations": None, "method": "rec3@1"}
                  for r in rows]).to_csv(out / "recommend_score.csv", index=False)
    cl = [{**r, "as_of": friday, "cluster_id": clusters.get((r["market"], r["symbol"]), f"g-{n + 1}"),
           "cluster_name": f"군집{n + 1}", "method": "cluster@2", "role": "core", "parent_id": f"gp-{n + 1}",
           "parent_name": f"상위{n + 1}",
           "cap_krw": caps.get((r["market"], r["symbol"]), 1e12 - n * 1e9)} for n, r in enumerate(rows)
          if candidates is None or (r["market"], r["symbol"]) in candidates]
    pd.DataFrame(cl).to_csv(out / "cluster.csv", index=False)
    pd.DataFrame([{"market": c["market"], "symbol": c["symbol"], "as_of": friday, "cluster_id": c["cluster_id"],
                   "rank": 1} for c in cl]).to_csv(out / "cluster_candidate.csv", index=False)
    meta = []
    for c in cl:
        style = styles.get(c["parent_id"], c["parent_id"].replace("gp-", "gs-"))
        meta += [{"node_id": c["parent_id"], "kind": "parent", "parent_id": style, "name": c["parent_name"]},
                 {"node_id": style, "kind": "style", "parent_id": None, "name": f"스타일{style[3:]}"}]
    pd.DataFrame([{"as_of": friday, **m, "hub": None, "cohesion": None, "lift": None, "size_kr": 1, "size_us": 0,
                   "top": "", "links": None, "near": None} for m in {r["node_id"]: r for r in meta}.values()]) \
        .to_csv(out / "cluster_meta.csv", index=False)
    (out / "manifest.json").write_text(json.dumps({
        "day": day.isoformat(), "as_of": {m: d.isoformat() for m, d in as_of.items()},
        "cluster_as_of": friday.isoformat(), "har": {"kr": [0, 0.3, 0.4, 0.3], "us": None}}), encoding="utf-8")
    return out
