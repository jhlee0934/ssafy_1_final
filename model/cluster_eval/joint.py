"""합동(국내·미국) 주간 군집 실험의 패널(설계 2026-12-04-joint-cluster 5.7).

    docker exec -w /opt/project/model/cluster_eval jmc-airflow-scheduler-1 \
        spark-submit --master spark://spark-master:7077 --conf spark.driver.memory=4g joint.py export
    docker exec -w /opt/project/model/cluster_eval jmc-airflow-scheduler-1 \
        python joint.py run [--us-cap value|real] [--set K_TOP=20 ...] [--tag 이름]

out/joint_panel.npz
    weeks(2016~ 금요일), symbol·market·name·sector·code3(빈 값은 ""), adr(bool),
    close·value(주 × 종목 주말 종가·주간 평균 거래대금, 현지 통화),
    points(매월 첫 거래일 이하 마지막 금요일의 주 위치. 마지막은 서비스와 같은 as_of),
    cap(points × 종목 국내 실제 시가총액, 미국 NaN), cap_us_real(마지막 point의 미국 실제 시가총액), fx(points별 usdkrw)
시점마다 Spark로 창을 다시 자르면 100번 넘게 silver를 읽게 되어, 패널을 한 번 만들고 universe_at이 numpy로 자른다.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
# 서비스 배치와 같은 함수로 계산해야 마지막 시점이 서비스 결과와 맞는다(설계 5.7 마지막 줄)
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))
OUT = HERE / "out"
START = date(2016, 1, 1)

import cluster_tree  # noqa: E402
from cluster_tree import WEEKS, Universe, adjusted_rand, build_tree, market_residuals  # noqa: E402

# 설계 5.7 '남길 숫자': 같은 군집에 드는 달 수를 세는 대표 종목 묶음
MEGA = {"mem": [("kr", "005930"), ("kr", "000660"), ("us", "MU")], "ai": [("us", "NVDA"), ("us", "AVGO"), ("us", "AMD")]}
# 설계 5.7 조정 목표. 안정성은 cluster@1 월간 ARI(JMC-49)보다 높아야 한다
TARGET = {"ari_kr": 0.43, "ari_us": 0.63, "top100": 0.8, "max_child": 0.10, "max_parent": 0.30, "n_cross": 1}


def _none(a: np.ndarray) -> np.ndarray:
    return np.array([x if x else None for x in a], dtype=object)


def universe_at(panel, p: int, us_cap: str = "value") -> tuple[np.ndarray, Universe]:
    """p번째 시점에서 끝나는 105주로 만든 (종목 × 104주 잔차, Universe). ADR은 뺀다.

    us_cap="value": 미국 시가총액 대신 창 평균 주간 거래대금(설계 5.7. 미국 과거 시가총액이 깨져 있다).
    us_cap="real": 마지막 시점의 미국 실제 시가총액(서비스와 맞춰 보는 용도라 마지막 시점만 된다).
    """
    points = panel["points"]
    if us_cap == "real" and p % len(points) != len(points) - 1:
        raise ValueError("us_cap='real'은 마지막 시점에서만 쓴다")
    end = int(points[p])
    sl = slice(end - WEEKS, end + 1)
    weeks = panel["weeks"][sl]
    adr = panel["adr"].astype(bool)
    resid, rows = [], []
    for m in ("kr", "us"):
        cols = np.flatnonzero((panel["market"] == m) & ~adr)
        close = pd.DataFrame(panel["close"][sl][:, cols], index=weeks, columns=cols)
        if m == "kr":
            cap = panel["cap"][p, cols]
        elif us_cap == "real":
            cap = panel["cap_us_real"][cols]
        else:
            with np.errstate(invalid="ignore"):
                cap = np.nanmean(panel["value"][sl][:, cols], axis=0)
        kept, E, c = market_residuals(close, pd.Series(cap, index=cols))
        resid.append(E)
        rows.append((np.asarray(kept, dtype=int), c * (1.0 if m == "kr" else float(panel["fx"][p]))))
    idx = np.concatenate([k for k, _ in rows])
    u = Universe(symbol=panel["symbol"][idx], market=panel["market"][idx], name=_none(panel["name"][idx]),
                 sector=_none(panel["sector"][idx]), code3=_none(panel["code3"][idx]),
                 cap_krw=np.concatenate([c for _, c in rows]))
    return np.vstack(resid), u


def month_of(week) -> str:
    """시점(매월 첫 거래일 이하 마지막 금요일) → 그 첫 거래일의 달. 첫 거래일은 그 금요일부터 6일 안에 있다."""
    return str((np.datetime64(week, "D") + 6).astype("datetime64[M]"))


def _core(m: pd.DataFrame, market: str) -> pd.DataFrame:
    return m[(m.market == market) & m.role.isin(["hub", "core"])].set_index("symbol")


def market_ari(prev: pd.DataFrame, cur: pd.DataFrame, market: str, col: str = "cluster_id") -> float | None:
    """합동 군집을 한 시장 종목으로 잘라 구한 이웃 시점 ARI(핵심 소속만, 두 시점 모두 있는 종목)."""
    a, b = _core(prev, market)[col], _core(cur, market)[col]
    both = a.index.intersection(b.index)
    return adjusted_rand(list(a[both]), list(b[both])) if len(both) >= 2 else None


def top100_share(members: pd.DataFrame, u: Universe, market: str, top: int = 100) -> float:
    """시장마다 원화 시가총액 상위 top 종목 중 의미 군집(핵심·약한)에 든 비율(설계 5.7 대형주 목표)."""
    idx = np.flatnonzero((u.market == market) & np.isfinite(u.cap_krw))
    big = set(u.symbol[idx[np.argsort(-u.cap_krw[idx], kind="stable")[:top]]])
    if not big:
        return 0.0
    return len(big & set(members.symbol[members.market == market])) / len(big)


def _numbers(m: pd.DataFrame) -> tuple[dict[str, int], dict[str, int]]:
    # 서비스(cluster.prev_numbers)처럼 핵심 소속으로만 다음 시점 번호를 물려준다
    c = m[m.role.isin(["hub", "core"])]
    keys = c.market + ":" + c.symbol
    return (dict(zip(keys, c.cluster_id.str[2:].astype(int))), dict(zip(keys, c.parent_id.str[3:].astype(int))))


def point_metrics(tree, u: Universe, prev) -> dict:
    """한 시점의 트리 → 설계 5.7 '남길 숫자'."""
    m, n = tree.members, tree.nodes
    row = dict(tree.stats)
    clustered = len(m)
    child = m.groupby("cluster_id").size()
    parent = m.groupby("parent_id").size()
    kids = n[n.kind.isin(["industry", "theme"])].groupby("parent_id").size()
    row.update(max_child=child.max() / len(u.symbol), max_parent=parent.max() / clustered,
               big_clusters=int((child >= 0.4 * len(u.symbol)).sum()),
               kids_per_parent_min=int(kids.min()), kids_per_parent_max=int(kids.max()),
               single_kid_parents=int((kids == 1).sum()))
    for mk in ("kr", "us"):
        tgt = (u.market == mk).sum()
        row[f"cover_core_{mk}"] = row[f"core_{mk}"] / tgt
        row[f"cover_all_{mk}"] = (row[f"core_{mk}"] + row[f"weak_{mk}"]) / tgt
        row[f"top100_{mk}"] = top100_share(m, u, mk)
        row[f"ari_{mk}"] = market_ari(prev.members, m, mk) if prev is not None else None
        row[f"ari_parent_{mk}"] = market_ari(prev.members, m, mk, "parent_id") if prev is not None else None
    ids = m.set_index(m.market + ":" + m.symbol).cluster_id
    for k, keys in MEGA.items():
        got = [ids.get(f"{a}:{b}") for a, b in keys]
        row[f"together_{k}"] = got[0] is not None and len(set(got)) == 1
    # 중심 종목: 시장 안 원화 시가총액 순위, 이웃 시점에 같은 번호 군집의 중심 종목이 바뀐 비율
    rank = {}
    for mk in ("kr", "us"):
        idx = np.flatnonzero(u.market == mk)
        order = idx[np.argsort(-np.nan_to_num(u.cap_krw[idx], nan=-np.inf), kind="stable")]
        rank.update({f"{mk}:{u.symbol[i]}": r + 1 for r, i in enumerate(order)})
    hubs = m[m.role == "hub"].assign(k=lambda d: d.market + ":" + d.symbol)
    ranks = hubs.k.map(rank)
    row.update(hub_rank_median=float(ranks.median()), hub_rank_le20=float((ranks <= 20).mean()))
    if prev is not None:
        old = prev.members[prev.members.role == "hub"].assign(k=lambda d: d.market + ":" + d.symbol).set_index("cluster_id").k
        cur = hubs.set_index("cluster_id").k
        same = old.index.intersection(cur.index)
        row["hub_changed"] = float((old[same] != cur[same]).mean()) if len(same) else None
    return row


def diversification(trees: dict[str, object], market: str, n: int = 10, draws: int = 300) -> pd.DataFrame:
    """시장마다 그 시장 종목만으로 JMC-49 실험(analyze.run_month)을 돌린다. 묶음은 합동 군집 ID, 없으면 업종(설계 5.7)."""
    import analyze

    panel = analyze.load_panel(market)
    points = analyze.formation_points(panel["dates"], analyze.START, analyze.POOL_WINDOW)
    panel["crash"] = analyze.crash_days(panel["ilr"], points[0] + 1)
    pos = {s: j for j, s in enumerate(panel["symbols"])}
    rows, hold_ret, prev = [], {}, None
    for i, (t, t_next) in enumerate(zip(points, points[1:])):
        month = str(panel["dates"][t].astype("datetime64[M]"))
        tree = trees.get(month)
        kept = None
        if tree is not None:
            m = tree.members[tree.members.market == market]
            kept = {pos[s]: int(c[2:]) for s, c in zip(m.symbol, m.cluster_id) if s in pos}
        month_rows = analyze.run_month(panel, i, t, t_next, {"joint": kept}, n, draws)
        for r in month_rows:
            if r["method"] == "joint" and prev is not None and tree is not None:
                r["ari"] = market_ari(prev.members, tree.members, market)
        prev = tree if tree is not None else prev
        rows += month_rows
        hold_ret[month] = float(np.nansum(panel["ilr"][t + 1: t_next + 1]))
    months = pd.DataFrame(rows)
    hr = pd.Series(hold_ret)
    crisis = set(hr[hr <= hr.quantile(analyze.CRISIS_Q)].index)
    return analyze.summarize(months, crisis).assign(market=market)


def run(us_cap: str, tag: str, div: bool = True) -> None:
    panel = dict(np.load(OUT / "joint_panel.npz"))
    weeks = panel["weeks"][panel["points"]]
    trees, rows, prev = {}, [], None
    for p, week in enumerate(weeks):
        if us_cap == "real" and p != len(weeks) - 1:
            continue
        E, u = universe_at(panel, p, us_cap)
        pc, pp = _numbers(prev.members) if prev is not None else ({}, {})
        tree = build_tree(E, u, pc, pp)
        rows.append({"week": str(week), "month": month_of(week), **point_metrics(tree, u, prev)})
        trees[month_of(week)] = tree
        prev = tree
    months = pd.DataFrame(rows)
    months.to_csv(OUT / f"joint_months{tag}.csv", index=False)
    div = pd.concat([diversification(trees, mk) for mk in ("kr", "us")]) if us_cap == "value" and div else pd.DataFrame()
    div.to_csv(OUT / f"joint_div{tag}.csv", index=False)
    (OUT / f"joint_summary{tag}.md").write_text(summary_text(months, div), encoding="utf-8")
    print(summary_text(months, div))


def summary_text(months: pd.DataFrame, div: pd.DataFrame) -> str:
    d = months.mean(numeric_only=True)
    lines = [f"points={len(months)} {months.week.iloc[0]}~{months.week.iloc[-1]}"]
    checks = {"ari_kr": d.get("ari_kr"), "ari_us": d.get("ari_us"),
              "top100": min(d.get("top100_kr", 0), d.get("top100_us", 0)),
              "max_child": months.max_child.max(), "max_parent": months.max_parent.max(),
              "n_cross": months.n_cross.min()}
    for k, v in checks.items():
        ok = v <= TARGET[k] if k.startswith("max") else v >= TARGET[k] if k == "n_cross" else v > TARGET[k] \
            if k.startswith("ari") else v >= TARGET[k]
        lines.append(f"{k}: {v:.3f} (목표 {'≤' if k.startswith('max') else '≥'}{TARGET[k]}) {'통과' if ok else '미달'}")
    cols = ["n_clusters", "n_parents", "n_industry", "n_theme", "n_dissolved", "n_split", "cover_core_kr", "cover_core_us",
            "cover_all_kr", "cover_all_us", "ari_parent_kr", "ari_parent_us", "single_kid_parents", "kids_per_parent_max",
            "big_clusters", "hub_changed", "hub_rank_median", "hub_rank_le20", "max_parent"]
    lines.append("평균: " + " ".join(f"{c}={d[c]:.3f}" for c in cols if c in d))
    lines.append(f"together_mem={int(months.together_mem.sum())}/{len(months)} "
                 f"together_ai={int(months.together_ai.sum())}/{len(months)}")
    if len(div):
        lines.append(div[["market", "months", "vol_diff", "p_value", "div_diff", "crisis_vol_diff", "crisis_mdd_diff",
                          "coverage", "ari_mean", "adopt"]].to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    return "\n".join(lines) + "\n"


def point_weeks(trading_days: list[date], weeks: np.ndarray, as_of: date) -> np.ndarray:
    """매월 첫 거래일 이하 마지막 금요일의 주 위치. 창(105주)이 다 차는 시점만 두고, as_of가 빠졌으면 끝에 더한다."""
    first = pd.Series(trading_days).groupby([d.strftime("%Y-%m") for d in trading_days]).min()
    fridays = [d - timedelta(days=(d.weekday() - 4) % 7) for d in first]
    fridays += [as_of] if as_of > max(fridays) else []
    pos = np.searchsorted(weeks, np.array(fridays, dtype="datetime64[D]"))
    return np.array([q for q in pos if WEEKS <= q < len(weeks)], dtype=int)


def export() -> None:
    from pyspark.sql import functions as F

    import fundamentals
    from cluster import as_of_friday, weekly_closes
    from common import RAW, SILVER, get_spark
    from features import market_as_of
    from silver import MARKETS, _ref

    spark = get_spark("cluster_eval_joint_export")

    def silver(table: str, market: str):
        return spark.read.parquet(f"{SILVER}/{table}/market={market}")

    prices = {m: silver("price_daily", m) for m in MARKETS}
    inst = {m: silver("instrument", m) for m in MARKETS}
    as_of = as_of_friday(*[date.fromisoformat(market_as_of(prices[m])) for m in MARKETS])
    first = START + timedelta(days=(4 - START.weekday()) % 7)
    n_weeks = (as_of - first).days // 7 + 1
    weeks = np.array([first + timedelta(weeks=i) for i in range(n_weeks)], dtype="datetime64[D]")
    adr = {r.us_symbol for r in _ref(spark, RAW, "adr_kr.csv", ["us_symbol", "kr_symbol"]).collect()}
    kr_days = sorted(r.date for r in prices["kr"].where((F.col("volume") > 0) & (F.col("date") >= F.lit(START)))
                     .select("date").distinct().collect())
    points = point_weeks(kr_days, weeks, as_of)
    point_days = [str(pd.Timestamp(weeks[q]).date()) for q in points]

    usd = (silver("macro_daily", "kr").where((F.col("series") == "usdkrw") & F.col("value").isNotNull())
           .select("date", "value").toPandas().sort_values("date"))
    fx = np.array([usd[usd.date <= pd.Timestamp(d).date()].value.iloc[-1] for d in point_days], dtype=float)

    blocks = []
    for m in MARKETS:
        stocks = inst[m].where(~F.coalesce(F.col("is_etf"), F.lit(False)))
        wc = weekly_closes(prices[m], stocks, as_of, weeks=n_weeks).toPandas()
        close = wc.pivot(index="week", columns="symbol", values="close").reindex(weeks.astype(object))
        close = close.reindex(columns=sorted(close.columns))
        # 주간 평균 거래대금(미국 시가총액 대용). 주 정의는 weekly_closes와 같다
        week = F.date_add(F.date_trunc("week", F.col("date")).cast("date"), 4)
        wv = (prices[m].where((F.col("volume") > 0) & (F.col("date") >= F.lit(START)) & (F.col("date") <= F.lit(as_of)))
              .groupBy("symbol", week.alias("week")).agg(F.avg("value").alias("value")).toPandas())
        value = wv.pivot(index="week", columns="symbol", values="value").reindex(index=weeks.astype(object),
                                                                                  columns=close.columns)
        caps = fundamentals.market_caps(fundamentals.anchors(silver("share_count", m), prices[m], m), prices[m],
                                        inst[m], point_days if m == "kr" else [point_days[-1]]
                                        ).select("symbol", "date", "cap").toPandas()
        cap = caps.pivot(index="date", columns="symbol", values="cap")
        cap.index = [str(d) for d in cap.index]
        info = stocks.select("symbol", "name", "sector", "industry_code").toPandas().set_index("symbol").reindex(close.columns)
        blocks.append(dict(
            symbol=np.array(close.columns, dtype=str), market=np.full(close.shape[1], m),
            name=info["name"].fillna("").to_numpy(dtype=str), sector=info["sector"].fillna("").to_numpy(dtype=str),
            code3=np.array([c[:3] if isinstance(c, str) and len(c) >= 3 else "" for c in info.industry_code], dtype=str),
            adr=np.array([m == "us" and s in adr for s in close.columns]),
            close=close.to_numpy(dtype=np.float64), value=value.to_numpy(dtype=np.float64),
            cap=(cap.reindex(index=point_days, columns=close.columns).to_numpy(dtype=np.float64) if m == "kr"
                 else np.full((len(points), close.shape[1]), np.nan)),
            cap_us_real=(cap.reindex(columns=close.columns).iloc[-1].to_numpy(dtype=np.float64) if m == "us"
                         else np.full(close.shape[1], np.nan)),
        ))
    out = {k: np.concatenate([b[k] for b in blocks], axis=1 if k in ("close", "value", "cap") else 0)
           for k in blocks[0]}
    OUT.mkdir(exist_ok=True)
    np.savez_compressed(OUT / "joint_panel.npz", weeks=weeks, points=points, fx=fx, **out)
    print(f"joint export as_of={as_of} weeks={len(weeks)} points={len(points)} first_point={point_days[0]} "
          f"symbols={len(out['symbol'])} adr={int(out['adr'].sum())}")
    spark.stop()


def main() -> None:
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=("export", "run"))
    p.add_argument("--us-cap", choices=("value", "real"), default="value")
    # 조정 실험(설계 5.7): cluster_tree의 상수를 바꿔 다시 돈다. 예: --set K_TOP=20 MIN_COHESION=0.12
    p.add_argument("--set", nargs="*", default=[])
    p.add_argument("--tag", default="")
    # 상수 조정 격자에서는 분산 실험(시장마다 수 분)을 건너뛴다
    p.add_argument("--no-div", action="store_true")
    args = p.parse_args()
    if args.cmd == "export":
        export()
        return
    for kv in args.set:
        name, val = kv.split("=", 1)
        old = getattr(cluster_tree, name)
        setattr(cluster_tree, name, type(old)(val))
    run(args.us_cap, args.tag, not args.no_div)


if __name__ == "__main__":
    main()
