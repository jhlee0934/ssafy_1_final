"""의미 검사 기준값 맞추기(설계 2026-12-04-joint-cluster 5.7).

    docker exec -w /opt/project/model/cluster_eval jmc-airflow-scheduler-1 python calibrate.py

2026-11-27 시점(미국 시가총액은 거래대금 대용)에서 후보 군집을 한 번 만들고, 의미 검사 기준값 격자를
finish_tree로만 다시 돌린다. 사람 판정(labels/meaning_2026-11-27_members.csv)에 대한 잡음 통과율·의미 군집 보존율로
고르고, 표를 out/calibrate.csv에 쓴다.
"""
import itertools
from dataclasses import asdict, replace

import numpy as np
import pandas as pd

from joint import HERE, OUT, universe_at
from cluster_tree import MeaningParams, Tree, candidate_labels, finish_tree

LABELS = HERE / "labels" / "meaning_2026-11-27_members.csv"
AS_OF = "2026-11-27"
GRID = {"l_ind": [2.5, 3.0, 4.0], "c_ind": [0.12, 0.15, 0.2], "c_theme": [0.18, 0.2, 0.25], "n_big": [1, 2, 3],
        "top_big": [100, 200, 300]}
# 설계 5.7 조정 목표: 잡음 통과 5% 이하(33개 중 1개 이하), 의미 보존 85% 이상(46개 중 39개 이상)
NOISE_MAX, KEEP_MIN = 0.05, 0.85
# 격자를 고른 출발점(설계 5.3의 시작값). 기본값은 이 격자로 바뀌었으므로 다시 돌려도 같은 칸을 고르게 따로 둔다
START = MeaningParams(l_ind=3.0, c_ind=0.15, c_theme=0.2, n_big=2, top_big=200)


def load_labels() -> pd.DataFrame:
    # 국내 코드의 앞자리 0과 미국 티커 NA가 숫자·결측으로 읽히지 않게 문자열 그대로 읽는다
    return pd.read_csv(LABELS, dtype=str, keep_default_na=False)


def survival(tree: Tree, labels: pd.DataFrame) -> pd.DataFrame:
    """판정 군집마다 (label, n, survived). 구성 종목 50% 이상이 통과 군집의 핵심 소속이면 살아남는다(설계 5.7).

    군집 번호는 실행마다 달라지므로 판정 군집 쪽에서 잰다. 핵심 소속이 어느 통과 군집이든 센다.
    """
    m = tree.members
    core = set((m.market + ":" + m.symbol)[m.role.isin(["hub", "core"])])
    hit = (labels.market + ":" + labels.symbol).isin(core)
    g = labels.assign(hit=hit).groupby("cluster", sort=False).agg(label=("label", "first"), n=("hit", "size"),
                                                                     hits=("hit", "sum"))
    return pd.DataFrame({"label": g.label, "n": g.n, "survived": g.hits >= 0.5 * g.n}).reset_index()


def score(surv: pd.DataFrame) -> dict:
    def rate(label):
        s = surv.survived[surv.label == label]
        return float(s.mean()) if len(s) else float("nan")
    return {"noise_pass": rate("잡음"), "meaning_keep": rate("의미"), "partial_keep": rate("부분")}


def pick(rows: pd.DataFrame, start: MeaningParams = START) -> tuple[pd.Series, list[str]]:
    """목표를 넘는 칸 중 보존율 최대 → 잡음 통과 최소 → 시작값과 다른 칸 수 최소. 없으면 모자란 정도의 합이 가장 작은 칸."""
    diff = sum((rows[k] != v).astype(int) for k, v in asdict(start).items() if k in GRID)
    ok = (rows.noise_pass <= NOISE_MAX) & (rows.meaning_keep >= KEEP_MIN)
    if ok.any():
        r = rows[ok].assign(_d=diff[ok]).sort_values(["meaning_keep", "noise_pass", "_d"], ascending=[False, True, True])
        return r.iloc[0].drop("_d"), []
    gap = (rows.noise_pass - NOISE_MAX).clip(lower=0) + (KEEP_MIN - rows.meaning_keep).clip(lower=0)
    r = rows.assign(_g=gap, _d=diff).sort_values(["_g", "_d"]).iloc[0]
    missed = [k for k, bad in (("noise_pass", r.noise_pass > NOISE_MAX), ("meaning_keep", r.meaning_keep < KEEP_MIN)) if bad]
    return r.drop(["_g", "_d"]), missed


def main() -> None:
    panel = dict(np.load(OUT / "joint_panel.npz"))
    p = int(np.flatnonzero(panel["weeks"][panel["points"]] == np.datetime64(AS_OF))[0])
    E, u = universe_at(panel, p, "value")
    cand, n_split = candidate_labels(E)
    labels = load_labels()
    rows = []
    for vals in itertools.product(*GRID.values()):
        params = replace(START, **dict(zip(GRID, vals)))
        row = dict(zip(GRID, vals))
        try:
            t = finish_tree(E, u, cand, n_split, params, {}, {})
        except RuntimeError:
            rows.append({**row, "noise_pass": np.nan, "meaning_keep": 0.0, "partial_keep": 0.0})
            continue
        s = t.stats
        rows.append({**row, **score(survival(t, labels)), "n_clusters": s["n_clusters"], "n_industry": s["n_industry"],
                     "n_theme": s["n_theme"], "n_dissolved": s["n_dissolved"], "n_cross": s["n_cross"],
                     "core": s["core_kr"] + s["core_us"], "weak": s["weak_kr"] + s["weak_us"]})
        print(" ".join(f"{k}={v}" for k, v in rows[-1].items()), flush=True)
    table = pd.DataFrame(rows)
    table.to_csv(OUT / "calibrate.csv", index=False)
    best, missed = pick(table)
    print("pick", best.to_dict(), "missed", missed or "없음")


if __name__ == "__main__":
    main()
