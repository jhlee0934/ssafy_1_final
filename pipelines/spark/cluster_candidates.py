"""gold/cluster·gold/risk_score → gold/cluster_candidate (명세서 3.5 후보).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/cluster_candidates.py [--market kr] [--as-of YYYY-MM-DD]

--as-of는 군집 as_of다. 없으면 그 시장 최신 gold/cluster. {GOLD}/cluster_candidate/as_of={as_of}/market={market}/ 에 덮어쓴다.
"""
import argparse

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

TOP_N = 10
# 명세서 3.5: 거래대금 백분위 50 이상. 위험 점수의 s_liquidity는 거래대금을 거꾸로 매긴 같은 시장 백분위라
# 거래대금 백분위 = 100 − s_liquidity(동점 처리만 다르다)이고, 새로 계산하지 않고 이 값을 쓴다
LIQUIDITY_MAX = 50.0


def candidates(clusters: DataFrame, scores: DataFrame) -> DataFrame:
    """군집마다 거래대금이 중간 이상인 종목을 위험 점수 낮은 순으로 TOP_N개(market, symbol, as_of, cluster_id, rank)."""
    # 거래정지 종목은 정지 전 거래대금으로 유동성 조건을 통과하고 점수도 받지만(명세서 3.2) 지금 담을 수 없어 뺀다
    ok = scores.where(
        F.col("total").isNotNull() & (F.col("s_liquidity") <= LIQUIDITY_MAX) & ~F.coalesce(F.col("suspended"), F.lit(True))
    ).select("symbol", "total")
    # 같은 점수는 종목 코드 순으로 끊어 실행마다 같은 10개가 나오게 한다
    rank = F.row_number().over(Window.partitionBy("cluster_id").orderBy("total", "symbol"))
    return (
        clusters.select("market", "symbol", "as_of", "cluster_id")
        .join(ok, "symbol")
        .withColumn("rank", rank)
        .where(F.col("rank") <= TOP_N)
        .select("market", "symbol", "as_of", "cluster_id", F.col("rank").cast("int"))
    )


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from common import GOLD, get_spark, latest_partition
    from load_service_db import _gold_as_of
    from silver import MARKETS

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of", help="군집 as_of. 없으면 그 시장 최신 gold/cluster")
    args = p.parse_args()

    spark = get_spark("cluster_candidates")
    for market in [args.market] if args.market else MARKETS:
        as_of = _gold_as_of(spark, "cluster", market, args.as_of)
        if as_of is None:
            print(f"cluster_candidates market={market} skipped: no cluster")
            continue
        # 군집 as_of는 지수(ECOS) 때문에 일봉보다 하루 늦을 수 있다. 같은 날을 요구하지 않고 그 시장 최신 점수를 쓴다
        risk_as_of = latest_partition(spark, f"{GOLD}/risk_score", require=f"market={market}")
        if risk_as_of is None:
            raise RuntimeError(f"gold/risk_score market={market} 이 없다")
        clusters = spark.read.parquet(f"{GOLD}/cluster/as_of={as_of}/market={market}")
        scores = spark.read.parquet(f"{GOLD}/risk_score/as_of={risk_as_of}/market={market}")
        path = f"{GOLD}/cluster_candidate/as_of={as_of}/market={market}"
        candidates(clusters, scores).write.mode("overwrite").parquet(path)
        per_cluster = spark.read.parquet(path).groupBy("cluster_id").count().collect()
        short = sum(1 for r in per_cluster if r["count"] < TOP_N)
        n_clusters = clusters.select("cluster_id").distinct().count()
        print(f"cluster_candidates market={market} as_of={as_of} risk_as_of={risk_as_of} clusters={n_clusters} "
              f"with_candidates={len(per_cluster)} rows={sum(r['count'] for r in per_cluster)} short_clusters={short}")
    spark.stop()


if __name__ == "__main__":
    main()
