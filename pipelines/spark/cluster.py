"""silver → gold/cluster, gold/cluster_meta, gold/cluster_eval (명세서 3.5 군집, 설계 2026-12-04-joint-cluster).

    spark-submit --master $SPARK_MASTER_URL --conf spark.driver.memory=4g /opt/project/pipelines/spark/cluster.py [--as-of YYYY-MM-DD]

국내·미국 보통주를 한 번에 묶는다. 주간 종가는 Spark로 만들고, 수익률·잔차·상관·계층 군집은 드라이버의
numpy·scipy(cluster_tree)로 한다. 두 시장이 같은 as_of(금요일)를 쓰고, 결과는 종목의 시장대로
{GOLD}/cluster/as_of={as_of}/market={kr,us}/ 에 나눠 덮어쓴다(load_service_db의 시장별 병합을 그대로 쓰려고).
"""
import argparse
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from cluster_tree import (  # noqa: F401 (MIN_COHESION·cluster_labels·cohesion·adjusted_rand는 S4-2 실험이 cluster.*로 쓴다)
    METHOD, MIN_COHESION, WEEKS, Universe, adjusted_rand, assign_etfs, build_tree, cluster_labels, cohesion,
    annual_vol, etf_best_clusters, etf_residuals, market_residuals,
)

CLUSTER_SCHEMA = ("market string, symbol string, as_of date, cluster_id string, cluster_name string, method string, "
                  "role string, parent_id string, parent_name string, fit double, cap_krw double")
META_SCHEMA = ("as_of date, node_id string, kind string, parent_id string, name string, hub string, cohesion double, "
               "lift double, size_kr int, size_us int, top string, links string, near string")
STAT_COLS = ["n_target", "core_kr", "core_us", "weak_kr", "weak_us", "n_clusters", "n_parents", "n_split",
             "n_industry", "n_theme", "n_dissolved", "n_cross", "ari", "ari_parent", "n_common"]
EVAL_SCHEMA = "as_of date, prev_as_of string, method string, " + ", ".join(
    f"{c} double" if c.startswith("ari") else f"{c} long" for c in STAT_COLS)


def as_of_friday(last_kr: date, last_us: date) -> date:
    """두 시장 모두 데이터가 있는 마지막 금요일(설계 5.1)."""
    d = min(last_kr, last_us)
    return d - timedelta(days=(d.weekday() - 4) % 7)


def cluster_targets(inst: DataFrame, market: str) -> DataFrame:
    """군집 대상 종목(명세서 3.5의 1번). ETF는 빼고, 미국은 SEC가 SIC를 주지 않는 투자회사(폐쇄형 펀드·BDC)도 뺀다.

    투자회사는 업종 코드가 빈 문자열이라 업종 lift를 못 내고, 채권·대출 바구니라 주식 군집에 잡음으로 들어간다(JMC-48).
    """
    stocks = inst.where(~F.coalesce(F.col("is_etf"), F.lit(False)))
    if market == "us":
        stocks = stocks.where(F.coalesce(F.col("industry_code"), F.lit("-")) != "")
    return stocks


def etf_targets(inst: DataFrame, category: DataFrame) -> DataFrame:
    """군집에 붙일 ETF(명세서 3.5 ETF 배정): 업종·테마 주식 ETF. 시장 전체 지수(broad)와 채권·원자재·현금 ETF는 뺀다.

    category는 한 시장의 etf_category.csv 행이다. 시장 전체를 따르는 ETF는 시장 수익률을 뺀 잔차가 작아
    어느 군집에 붙든 근거가 약하다(2026-12-08 결정).
    """
    # HDFS ref의 분류표가 broad 열이 생기기 전 것이면 빈 열로 채우지 말고 멈춘다. 채우면 지수 ETF까지 군집에 붙는다
    if "broad" not in category.columns:
        raise ValueError("etf_category.csv에 broad 열이 없다. raw_upload.py --ref로 새 분류표를 올렸는지 확인한다")
    broad = category.where(F.lower("broad") == "true").select("symbol")
    return (inst.where(F.coalesce(F.col("is_etf"), F.lit(False)) & (F.col("asset_class") == "equity"))
            .join(broad, "symbol", "left_anti"))


def adr_symbols(table: DataFrame) -> list[str]:
    """국내 원주가 있는 미국 상장주(설계 5.1). 참조표가 비면 제외가 조용히 꺼지므로 멈춘다."""
    symbols = [r.us_symbol for r in table.collect()]
    if not symbols:
        raise ValueError("ADR 참조표(adr_kr.csv)가 비어 있다. HDFS ref에 올라갔는지 확인한다")
    return symbols


def weekly_closes(prices: DataFrame, stocks: DataFrame, as_of: date, weeks: int = WEEKS + 1) -> DataFrame:
    """as_of(금요일)에서 끝나는 weeks개 주의 주말 종가(symbol, week, close). week는 그 주 금요일 날짜."""
    start = as_of - timedelta(weeks=weeks - 1, days=4)
    # 주말 종가는 그 주의 마지막 거래일 종가다. 거래량 0 행(장 전 자리표시, features.market_as_of)은 쓰지 않는다
    week = F.date_add(F.date_trunc("week", F.col("date")).cast("date"), 4)
    return (
        prices.where((F.col("volume") > 0) & (F.col("close") > 0)
                     & F.col("date").between(F.lit(start), F.lit(as_of)))
        .join(stocks.select("symbol"), "symbol")
        .groupBy("symbol", week.alias("week"))
        .agg(F.max_by("close", "date").alias("close"))
    )


def members_by_market(members: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {m: members[members.market == m] for m in ("kr", "us")}


def prev_numbers(rows) -> tuple[dict[str, int], dict[str, int]]:
    """직전 gold/cluster 행 → ("market:symbol" → 하위 번호, → 상위 번호). 핵심 소속만(설계 5.3의 7번)."""
    child, parent = {}, {}
    for r in rows:
        d = r.asDict()
        if d.get("role") not in ("hub", "core"):
            continue
        key = f"{d['market']}:{d['symbol']}"
        child[key] = int(d["cluster_id"].rsplit("-", 1)[1])
        parent[key] = int(d["parent_id"].rsplit("-", 1)[1])
    return child, parent


def _plain(v):
    # Spark의 pickle 역직렬화는 numpy 스칼라(np.float64·np.str_ 등)를 받지 못한다
    if isinstance(v, np.generic):
        v = v.item()
    return None if isinstance(v, float) and np.isnan(v) else v


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from pyspark.sql.utils import AnalysisException

    from common import GOLD, get_spark, latest_partition
    from silver import MARKETS

    p = argparse.ArgumentParser()
    p.add_argument("--as-of", help="기준일 상한. 그 이하 마지막 금요일을 쓴다")
    # 첫 cluster@2 as_of(2026-12-04 이후, 설계 5.5) 전에도 결과를 확인하고 실험과 맞춰 보려고 둔다
    p.add_argument("--dry-run", metavar="DIR", help="gold에 쓰지 않고 드라이버의 DIR에 members.csv·nodes.csv·etf_scores.csv만 쓴다")
    args = p.parse_args()

    spark = get_spark("cluster")
    as_of = target_as_of(spark, date.fromisoformat(args.as_of) if args.as_of else None)
    # 설계 5.5: 더 늦은 as_of의 군집이 있으면 적재와 Django가 그쪽을 최신으로 읽어 이번 결과가 서비스에 나가지 않는다
    later = latest_partition(spark, f"{GOLD}/cluster", require="market=kr")
    if later and later > str(as_of) and not args.dry_run:
        raise RuntimeError(f"gold/cluster에 더 늦은 as_of={later}가 있다(이번 as_of={as_of})")

    # 같은 날을 다시 돌려도 그날 것이 아니라 그 앞 군집에서 번호를 물려받는다
    prev_as_of = latest_partition(spark, f"{GOLD}/cluster", require="market=kr", before=str(as_of))
    rows = []
    if prev_as_of:
        for m in MARKETS:
            try:
                rows += spark.read.parquet(f"{GOLD}/cluster/as_of={prev_as_of}/market={m}").collect()
            except AnalysisException:
                pass
    run = cluster_at(spark, as_of, rows)
    members, st = run.members, run.stats
    summary = f"cluster as_of={as_of} prev_as_of={prev_as_of} {run.detail}"
    if args.dry_run:
        import os
        os.makedirs(args.dry_run, exist_ok=True)
        members.to_csv(f"{args.dry_run}/members.csv", index=False)
        run.etf_scores.to_csv(f"{args.dry_run}/etf_scores.csv", index=False)
        run.nodes.to_csv(f"{args.dry_run}/nodes.csv", index=False)
        print(summary + f" dry_run={args.dry_run}")
        spark.stop()
        return

    for m, part in members_by_market(members).items():
        out = [(r.market, r.symbol, as_of, r.cluster_id, r.cluster_name, METHOD, r.role, r.parent_id, r.parent_name,
                _plain(r.fit), _plain(r.cap_krw))
               for r in part.itertuples()]
        spark.createDataFrame(out, CLUSTER_SCHEMA).write.mode("overwrite").parquet(
            f"{GOLD}/cluster/as_of={as_of}/market={m}")
    nodes = [(as_of, *(_plain(v) for v in (r.node_id, r.kind, r.parent_id, r.name, r.hub, r.cohesion, r.lift)),
              int(r.size_kr), int(r.size_us), *(_plain(v) for v in (r.top, r.links, r.near))) for r in run.nodes.itertuples()]
    spark.createDataFrame(nodes, META_SCHEMA).write.mode("overwrite").parquet(f"{GOLD}/cluster_meta/as_of={as_of}")
    spark.createDataFrame(
        [(as_of, prev_as_of, METHOD, *[None if st[c] is None else (float(st[c]) if c.startswith("ari") else int(st[c]))
                                       for c in STAT_COLS])], EVAL_SCHEMA
    ).write.mode("overwrite").parquet(f"{GOLD}/cluster_eval/as_of={as_of}/market=all")

    print(summary)
    spark.stop()


def target_as_of(spark, day: date | None) -> date:
    """군집 기준일: 두 시장 마지막 일봉과 day 중 이른 날 이하의 가장 최근 금요일(명세서 3.5의 1번)."""
    from common import SILVER
    from features import market_as_of
    from silver import MARKETS

    last = [date.fromisoformat(market_as_of(spark.read.parquet(f"{SILVER}/price_daily/market={m}"))) for m in MARKETS]
    if day is not None:
        last.append(day)
    return as_of_friday(min(last), min(last))


@dataclass
class ClusterRun:
    members: pd.DataFrame     # ETF 행(role = "etf")까지 든 소속표
    nodes: pd.DataFrame
    stats: dict
    etf_scores: pd.DataFrame
    detail: str               # 로그용 요약(as_of·prev_as_of 뒤에 붙는다)


def cluster_at(spark, as_of: date, prev_rows: list) -> ClusterRun:
    """as_of(금요일)의 합동 군집. prev_rows는 번호를 물려받을 앞 군집 행(gold/cluster 행)이고, 비면 번호를 새로 매긴다.
    주기별 시뮬레이션(model/rebalance_sim)이 과거 점검일마다 같은 계산을 부른다."""
    import fundamentals
    from common import RAW, SILVER
    from silver import MARKETS, _ref

    def silver(table: str, market: str) -> DataFrame:
        return spark.read.parquet(f"{SILVER}/{table}/market={market}")

    prices = {m: silver("price_daily", m) for m in MARKETS}
    inst = {m: silver("instrument", m) for m in MARKETS}
    fx_row = (silver("macro_daily", "kr").where((F.col("series") == "usdkrw") & (F.col("date") <= F.lit(as_of))
                                                & F.col("value").isNotNull())
              .orderBy(F.col("date").desc()).select("value").first())
    if fx_row is None:
        raise RuntimeError(f"as_of={as_of} 이하 usdkrw가 없다")
    fx = {"kr": 1.0, "us": float(fx_row.value)}
    # 설계 5.1: 국내 원주가 있는 회사의 미국 상장주는 원주와 서로를 끌어당겨 가짜 "시장을 넘는 군집"을 만든다
    adr = adr_symbols(_ref(spark, RAW, "adr_kr.csv", ["us_symbol", "kr_symbol"]))
    category = _ref(spark, RAW, "etf_category.csv", ["market", "symbol", "broad"])

    fridays = [as_of - timedelta(weeks=WEEKS - i) for i in range(WEEKS + 1)]
    resid, meta, etf_resid, etf_keys = [], [], [], []
    for m in MARKETS:
        stocks = cluster_targets(inst[m], m)
        if m == "us":
            stocks = stocks.where(~F.col("symbol").isin(adr))
        wc = weekly_closes(prices[m], stocks, as_of).toPandas()
        close = wc.pivot(index="week", columns="symbol", values="close").reindex(fridays)
        # 설계 5.2: 비중은 as_of 시가총액으로 창 안에서 고정한다(미국 과거 시가총액 오류를 피한다)
        caps = fundamentals.market_caps(
            fundamentals.anchors(silver("share_count", m), prices[m], m), prices[m], inst[m], [str(as_of)]
        ).select("symbol", "cap").toPandas().set_index("symbol").cap
        cols, E_m, cap = market_residuals(close, caps)
        resid.append(E_m)
        # 명세서 3.5 ETF 배정: 주식과 같은 창·같은 시장 수익률로 잔차를 만들어야 군집 핵심 종목과 상관을 비교할 수 있다
        etfs = etf_targets(inst[m], category.where(F.col("market") == m))
        we = weekly_closes(prices[m], etfs, as_of).toPandas()
        close_etf = we.pivot(index="week", columns="symbol", values="close").reindex(fridays)
        ecols, E_e = etf_residuals(close_etf, close, caps)
        etf_resid.append(E_e)
        etf_keys += [(m, s) for s in ecols]
        info = stocks.select("symbol", "name", "sector", "industry_code").toPandas().set_index("symbol").reindex(cols)
        meta.append(pd.DataFrame({
            "symbol": cols, "market": m, "name": info["name"].to_numpy(), "sector": info["sector"].to_numpy(),
            "code3": [c[:3] if isinstance(c, str) and len(c) >= 3 else None for c in info.industry_code],
            "cap_krw": cap * fx[m], "vol": annual_vol(close, cols),
        }))
    E = np.vstack(resid)
    mt = pd.concat(meta, ignore_index=True)
    u = Universe(symbol=mt["symbol"].to_numpy(), market=mt["market"].to_numpy(), name=mt["name"].to_numpy(dtype=object),
                 sector=mt["sector"].astype(object).where(mt["sector"].notna(), None).to_numpy(),
                 code3=mt["code3"].to_numpy(dtype=object), cap_krw=mt["cap_krw"].to_numpy(dtype=float),
                 vol=mt["vol"].to_numpy(dtype=float))

    prev_child, prev_parent = prev_numbers(prev_rows)
    tree = build_tree(E, u, prev_child, prev_parent)
    # ETF는 트리를 다 만든 뒤 붙인다. 번호·이름·중심 종목·상위 군집·통계에 들어가지 않게 하려는 순서다
    best = etf_best_clusters(np.vstack(etf_resid), np.array([k[0] for k in etf_keys], dtype=object),
                             np.array([k[1] for k in etf_keys], dtype=object), E, u, tree.members)
    etf_rows = assign_etfs(best, tree.members)
    members = pd.concat([tree.members, etf_rows], ignore_index=True)
    st = tree.stats
    # cluster_eval 파티션끼리 스키마가 달라지면 읽기가 깨지므로 ETF 수는 STAT_COLS가 아니라 로그에만 남긴다
    detail = (f"fx={fx['us']} adr_excluded={len(adr)} "
              + " ".join(f"{c}={round(st[c], 4) if c.startswith('ari') and st[c] is not None else st[c]}" for c in STAT_COLS)
              + f" etf_target={len(best)} etf_kr={int((etf_rows.market == 'kr').sum())}"
              + f" etf_us={int((etf_rows.market == 'us').sum())}")
    return ClusterRun(members, tree.nodes, st, best, detail)


if __name__ == "__main__":
    main()
