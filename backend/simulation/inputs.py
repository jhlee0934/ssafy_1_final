"""model/rebalance_sim/inputs.py가 만든 점검일 폴더를 배치 표에 넣는다. 트랜잭션은 부르는 쪽이 잡는다."""
import json
from datetime import date
from pathlib import Path

import pandas as pd

from market.models import Cluster, ClusterCandidate, ClusterMeta, Instrument, RecommendScore, RiskScore, VolForecast

TABLES = {
    "vol_forecast": (VolForecast, ["as_of", "sigma_ann", "method"]),
    "risk_score": (RiskScore, ["as_of", "total", "grade", "s_vol", "s_drawdown", "s_liquidity", "s_financial",
                               "s_event", "new_listing", "insufficient", "suspended", "method"]),
    "recommend_score": (RecommendScore, ["as_of", "total", "s_trend", "s_momentum", "s_earnings", "s_value", "ema",
                                         "situations", "method"]),
    "cluster": (Cluster, ["as_of", "cluster_id", "cluster_name", "method", "role", "parent_id", "parent_name",
                           "cap_krw"]),
    "cluster_candidate": (ClusterCandidate, ["as_of", "cluster_id", "rank"]),
}
BOOLS = {"new_listing", "insufficient", "suspended", "ema"}
META_COLS = ["as_of", "node_id", "kind", "parent_id", "name", "hub", "cohesion", "lift", "size_kr", "size_us", "top",
             "links", "near"]


def read_manifest(folder: Path) -> dict:
    m = json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))
    return {**m, "day": date.fromisoformat(m["day"]), "as_of": {k: date.fromisoformat(v) for k, v in m["as_of"].items()},
            "cluster_as_of": date.fromisoformat(m["cluster_as_of"])}


def _value(col: str, v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if col in BOOLS:
        return v if isinstance(v, bool) else str(v) == "True"
    if col == "as_of":
        return date.fromisoformat(str(v)[:10])
    return v


def _read(path: Path) -> pd.DataFrame:
    # 미국 티커 NA가 결측이 되지 않게 빈 칸만 결측으로 읽는다(명세서 2.5 silver와 같은 이유)
    df = pd.read_csv(path, dtype={"symbol": str}, keep_default_na=False, na_values=[""])
    return df.astype(object).where(df.notna(), None)


def load_day(folder: Path) -> dict[str, int]:
    folder = Path(folder)
    # JMC-89 전 inputs.py로 만든 폴더는 시가총액·스타일 묶음이 없어 카드가 한 장도 안 나온다. 틀린 결과로 끝까지 돌지 않게 멈춘다
    old = not (folder / "cluster_meta.csv").exists() or "cap_krw" not in pd.read_csv(folder / "cluster.csv", nrows=0).columns
    if old:
        raise ValueError(f"{folder}: 시가총액·스타일 묶음이 없는 옛 입력이다. model/rebalance_sim/inputs.py --refresh-cluster로 다시 만든다")
    ids = {(m, s): i for i, m, s in Instrument.objects.values_list("id", "market", "symbol")}
    counts = {}
    for name, (model, cols) in TABLES.items():
        df = _read(folder / f"{name}.csv")
        objs = [model(instrument_id=ids[(r["market"], r["symbol"])], **{c: _value(c, r[c]) for c in cols})
                for r in df.to_dict("records") if (r["market"], r["symbol"]) in ids]
        # 최근 점검일은 배치가 넣은 실제 행과 날짜가 겹친다(예측은 지우지 않고 쌓인다). 그 시장·날짜 행을 지우고 넣고,
        # 부르는 쪽 트랜잭션이 롤백하면 실제 행은 돌아온다
        for m, d in {(r["market"], _value("as_of", r["as_of"])) for r in df.to_dict("records")}:
            model.objects.filter(instrument__market=m, as_of=d).delete()
        model.objects.bulk_create(objs)
        counts[name] = len(objs)
    # 트리 노드는 종목 FK가 없어 날짜로만 바꿔 넣는다. 카드 고르기가 스타일 묶음을 여기서 찾는다(JMC-89 설계 4.1)
    rows = _read(folder / "cluster_meta.csv").to_dict("records")
    ClusterMeta.objects.filter(as_of__in={_value("as_of", r["as_of"]) for r in rows}).delete()
    ClusterMeta.objects.bulk_create([ClusterMeta(**{c: _value(c, r[c]) for c in META_COLS} | {"top": r["top"] or ""})
                                     for r in rows])
    counts["cluster_meta"] = len(rows)
    return counts
