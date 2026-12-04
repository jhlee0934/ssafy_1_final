"""silver → gold/cluster, gold/cluster_eval (명세서 3.5 군집).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/cluster.py [--market kr] [--as-of YYYY-MM-DD]

252거래일 지수 회귀 잔차는 Spark로 만들고, 종목 수 × 종목 수 상관과 계층 군집은 드라이버에서 numpy·scipy로 한다(명세서 2.5).
{GOLD}/cluster/as_of={as_of}/market={market}/ 에 그날 한 벌을 덮어쓴다. 잔차·군집 함수는 S4-2 비교 실험도 가져다 쓴다.
"""
import argparse
from collections import Counter
from datetime import date

import numpy as np
import pandas as pd
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from scipy import stats
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

METHOD = "cluster@1"
WINDOW = 252
# 명세서 3.5의 1번: 최근 252거래일 중 200일 이상. 사이가 빈 수익률은 빼므로 수익률 일수로 센다
MIN_RETURNS = 200
N_CLUSTERS = {"kr": 25, "us": 30}
# 명세서 3.5의 4번: 평균 연결은 무관한 종목(유의하지 않아 상관 0, 거리가 모두 같다)을 사슬처럼 이어 붙여
# 2026-12-01에 한 군집에 국내 95%·미국 50%가 몰렸다. ward는 15%·34%였다(complete는 국내가 16개로만 나뉘었다)
LINKAGE = "ward"
# 명세서 3.5의 5번: 군집 안 평균 잔차 상관이 이보다 낮으면 묶음으로 쓰지 않는다. 2026-12-01 ward에서 국내 359종목(0.061),
# 미국 1,718종목(0.016)·597종목(0.057) 군집은 서로 무관한 종목이 남아 모인 것인데 대형주 이름이 붙었다. 그다음으로 낮은 군집은 국내 0.179, 미국 0.141이었다
MIN_COHESION = 0.1
# 명세서 3.5의 2번: 국내 KOSPI(ECOS macro_daily), 미국 SPY(KIS 일봉)
INDEX = {"kr": "kospi", "us": "SPY"}
# batch_cluster.cluster_name이 varchar(100)이다
NAME_MAX = 100


def index_close(macro: DataFrame | None, prices: DataFrame, market: str) -> DataFrame:
    if market == "kr":
        return macro.where((F.col("series") == INDEX["kr"]) & F.col("value").isNotNull()).select(
            "date", F.col("value").alias("close"))
    # 장 전에 받은 일봉의 거래량 0 자리표시 행(features.market_as_of)을 지수 날짜로 세지 않는다
    return prices.where((F.col("symbol") == INDEX["us"]) & (F.col("volume") > 0)).select("date", "close")


def window_dates(index: DataFrame, as_of: str) -> list[date]:
    """as_of 이하 지수 날짜 마지막 WINDOW + 1개(수익률 WINDOW개). 오름차순."""
    rows = (
        index.where(F.col("date") <= F.to_date(F.lit(as_of)))
        .select("date").distinct().orderBy(F.col("date").desc()).limit(WINDOW + 1).collect()
    )
    if len(rows) < WINDOW + 1:
        raise ValueError(f"지수 날짜가 {len(rows)}개뿐이다(as_of={as_of}, 필요 {WINDOW + 1}개)")
    return sorted(r.date for r in rows)


def _positions(spark, dates: list[date]) -> DataFrame:
    return spark.createDataFrame(list(zip(dates, range(len(dates)))), "date date, pos int")


def stock_returns(prices: DataFrame, instrument: DataFrame, dates: list[date]) -> DataFrame:
    """보통주의 창 안 일별 로그수익률(symbol, date, r). 수익률 일수가 MIN_RETURNS 미만인 종목은 뺀다."""
    stocks = instrument.where(~F.coalesce(F.col("is_etf"), F.lit(False))).select("symbol")
    p = (
        prices.where((F.col("volume") > 0) & (F.col("close") > 0))
        .join(_positions(prices.sparkSession, dates), "date")
        .join(stocks, "symbol")
    )
    w = Window.partitionBy("symbol").orderBy("pos")
    # 바로 앞 지수 날짜에 거래가 없으면 여러 날 수익률이 하루치로 들어가 지수 수익률과 맞지 않으므로 뺀다
    r = p.select(
        "symbol", "date",
        F.log(F.col("close") / F.lag("close").over(w)).alias("r"),
        (F.col("pos") - F.lag("pos").over(w)).alias("gap"),
    ).where(F.col("gap") == 1)
    return (
        r.withColumn("n", F.count(F.lit(1)).over(Window.partitionBy("symbol")))
        .where(F.col("n") >= MIN_RETURNS)
        .select("symbol", "date", "r")
    )


def residuals(returns: DataFrame, index: DataFrame, dates: list[date]) -> DataFrame:
    """종목 수익률을 지수 수익률에 회귀한 잔차(symbol, date, resid). 계수는 그 종목이 수익률을 가진 날로 추정한다."""
    # 창 날짜가 모두 지수 날짜라 이웃한 행이 이웃한 지수 날짜다. 253행이라 파티션 없는 창으로 충분하다
    rm = (
        index.join(_positions(index.sparkSession, dates), "date")
        .select("date", F.log(F.col("close") / F.lag("close").over(Window.orderBy("pos"))).alias("rm"))
        .where(F.col("rm").isNotNull())
    )
    j = returns.join(rm, "date")
    coef = j.groupBy("symbol").agg(
        (F.covar_samp("r", "rm") / F.var_samp("rm")).alias("beta"),
        F.avg("r").alias("mean_r"),
        F.avg("rm").alias("mean_rm"),
    )
    alpha = F.col("mean_r") - F.col("beta") * F.col("mean_rm")
    return j.join(coef, "symbol").select("symbol", "date", (F.col("r") - alpha - F.col("beta") * F.col("rm")).alias("resid"))


def avg_value(prices: DataFrame, dates: list[date]) -> DataFrame:
    """창 안 거래일의 평균 거래대금(symbol, value_avg). 군집 이름의 상위 3종목을 고른다."""
    return (
        prices.where(F.col("volume") > 0)
        .join(_positions(prices.sparkSession, dates), "date")
        .groupBy("symbol").agg(F.avg("value").alias("value_avg"))
    )


def partial_corr(resid: np.ndarray, n: int = WINDOW) -> np.ndarray:
    """종목 × 날짜 잔차(결측 0)의 상관. 지수 하나를 통제한 편상관과 같고, 5%에서 유의하지 않은 계수는 0이다(명세서 3.5의 3번)."""
    # 분산 0인 줄(창 안 수익률이 모두 같은 종목)의 상관은 NaN이다. 아무 종목과도 묶이지 않게 0으로 둔다
    with np.errstate(invalid="ignore", divide="ignore"):
        rho = np.nan_to_num(np.corrcoef(resid), nan=0.0)
    # t = ρ√(n−3)/√(1−ρ²)는 |ρ|에 단조라 임계 t를 임계 상관으로 바꿔 한 번에 비교한다.
    # 결측을 0으로 채운 쌍도 n을 창 길이로 둔다: 대상이 200일 이상이라 차이가 작고, 쌍마다 n을 세면 N² 반복이 된다
    tc = stats.t.ppf(0.975, n - 3)
    rho[np.abs(rho) < tc / np.sqrt(n - 3 + tc**2)] = 0.0
    np.fill_diagonal(rho, 1.0)
    return rho


def cluster_labels(resid: np.ndarray, k: int) -> np.ndarray:
    """LINKAGE 계층 군집을 k개(종목이 더 적으면 종목 수)로 자른 라벨, 1부터(명세서 3.5의 3·4번)."""
    if len(resid) < 2:
        return np.ones(len(resid), dtype=int)
    # 부동소수 오차로 1 − ρ가 음수가 되면 sqrt가 NaN이다
    d = np.sqrt(np.clip(2 * (1 - partial_corr(resid)), 0.0, None))
    np.fill_diagonal(d, 0.0)
    # ward는 유클리드 거리를 전제한다. √(2(1−ρ))는 표준화한 잔차 사이의 유클리드 거리지만,
    # 유의하지 않은 ρ를 0으로 바꾼 뒤에는 그 보장이 없다. 군집 크기와 실험(3.5의 7번)으로 판단한다
    z = linkage(squareform(d, checks=False), method=LINKAGE)
    return fcluster(z, t=min(k, len(resid)), criterion="maxclust")


def cohesion(resid: np.ndarray, labels: np.ndarray) -> dict[int, float]:
    """군집 라벨마다 서로 다른 두 종목 잔차 상관의 평균(명세서 3.5의 5번). 한 종목 군집은 NaN."""
    # 유의성으로 0으로 바꾸기 전 상관을 쓴다: 바꾼 값은 약한 상관이 많은 군집을 실제보다 0에 가깝게 만든다.
    # 군집마다 따로 구해 시장 전체 N×N 행렬을 한 번 더 만들지 않는다
    out = {}
    for k in np.unique(labels):
        sub = resid[labels == k]
        if len(sub) < 2:
            out[int(k)] = float("nan")
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            rho = np.nan_to_num(np.corrcoef(sub), nan=0.0)
        out[int(k)] = float(rho[~np.eye(len(sub), dtype=bool)].mean())
    return out


def inherit_ids(new: dict[str, int], prev: dict[str, int]) -> dict[int, int]:
    """새 라벨 → 군집 번호. 직전 군집과 가장 많이 겹치는 번호를 물려받는다(명세서 3.5의 8번)."""
    overlap = Counter((n, prev[s]) for s, n in new.items() if s in prev)
    ids: dict[int, int] = {}
    used: set[int] = set()
    # 겹침이 큰 짝부터 정한다. 같으면 번호가 작은 쪽이 먼저라 결과가 실행마다 같다
    for (n, p), _ in sorted(overlap.items(), key=lambda kv: (-kv[1], kv[0])):
        if n not in ids and p not in used:
            ids[n] = p
            used.add(p)
    free = 1
    for n in sorted(set(new.values())):
        if n not in ids:
            while free in used:
                free += 1
            ids[n] = free
            used.add(free)
    return ids


def assign(symbols: list[str], labels: np.ndarray, coh: dict[int, float],
           prev: dict[str, int]) -> tuple[dict[str, int], float | None, int]:
    """응집도 기준을 넘는 군집의 종목 → 군집 번호, 직전 군집과의 ARI, 공통 종목 수(명세서 3.5의 5·8번)."""
    # 기준 미만 군집의 종목은 batch_cluster에 넣지 않아 Django가 업종 대체 묶음을 붙인다(3.5의 6번).
    # 번호도 받지 않아 다음 달 번호 물려받기에 끼지 않는다. 한 종목 군집은 응집도가 NaN이라 함께 빠진다
    new = {s: int(k) for s, k in zip(symbols, labels) if coh[int(k)] >= MIN_COHESION}
    if not new:
        # 빈 채로 성공하면 적재가 그날 행을 지우고 Django가 30일 안의 지난 군집을 최신으로 읽는다
        raise RuntimeError(f"응집도 {MIN_COHESION} 이상인 군집이 없다(대상 {len(symbols)}종목)")
    ids = inherit_ids(new, prev)
    both = [s for s in new if s in prev]
    # ARI는 라벨 이름과 무관하므로 새 라벨과 직전 번호를 그대로 비교한다. 공통 종목이 하나면 0/0이다
    ari = adjusted_rand([new[s] for s in both], [prev[s] for s in both]) if len(both) >= 2 else None
    return {s: ids[k] for s, k in new.items()}, ari, len(both)


def adjusted_rand(a: list, b: list) -> float:
    """두 분할의 Adjusted Rand Index. scikit-learn을 이 함수 하나 때문에 이미지에 넣지 않는다."""
    _, ai = np.unique(a, return_inverse=True)
    _, bi = np.unique(b, return_inverse=True)
    table = np.zeros((ai.max() + 1, bi.max() + 1))
    np.add.at(table, (ai, bi), 1)

    def pairs(x):
        return (x * (x - 1) / 2).sum()

    index, sa, sb = pairs(table), pairs(table.sum(axis=1)), pairs(table.sum(axis=0))
    expected = sa * sb / pairs(np.array([len(a)]))
    top = (sa + sb) / 2
    # 두 분할이 모두 한 덩어리(또는 모두 한 종목씩)면 분모가 0이다. 같은 분할이므로 1로 둔다
    return 1.0 if top == expected else float((index - expected) / (top - expected))


def name_clusters(members: pd.DataFrame) -> dict[int, str]:
    """군집 번호 → 이름. 가장 많은 업종 · 거래대금 상위 3종목(명세서 3.5의 5번). 열: number, symbol, name, sector, value_avg."""
    out = {}
    for number, g in members.groupby("number"):
        top = g.sort_values(["value_avg", "symbol"], ascending=[False, True], na_position="last").head(3)
        # 명세서 4.2: 이름을 비우지 않는다. 종목 이름이 없으면 코드로 대신한다
        name = ", ".join(top["name"].fillna(top["symbol"]))
        counts = g["sector"].dropna().value_counts()
        if len(counts):
            name = f"{min(counts[counts == counts.max()].index)} · {name}"
        out[int(number)] = name[:NAME_MAX]
    return out


CLUSTER_SCHEMA = "market string, symbol string, as_of date, cluster_id string, cluster_name string, method string"
EVAL_SCHEMA = ("market string, as_of date, prev_as_of string, ari double, n_common long, n_members long, "
               "n_clusters int, n_unclustered long, method string, linkage string")


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from common import GOLD, SILVER, get_spark, latest_partition
    from features import market_as_of
    from silver import MARKETS

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of", help="창의 마지막 날 상한. 그날 지수가 없으면 그 앞 지수 날짜에서 끝난다")
    args = p.parse_args()

    spark = get_spark("cluster")
    for market in [args.market] if args.market else MARKETS:
        def silver(table: str) -> DataFrame:
            return spark.read.parquet(f"{SILVER}/{table}/market={market}")

        prices, inst = silver("price_daily"), silver("instrument")
        index = index_close(silver("macro_daily") if market == "kr" else None, prices, market)
        # ECOS kospi는 KIS 일봉보다 하루 늦게 올라오기도 한다. 창 끝을 지수가 있는 마지막 날로 당기고 그날을 as_of로 쓴다
        dates = window_dates(index, args.as_of or market_as_of(prices))
        as_of = str(dates[-1])

        res = residuals(stock_returns(prices, inst, dates), index, dates).toPandas()
        mat = res.pivot(index="symbol", columns="date", values="resid").fillna(0.0)
        m = mat.to_numpy()
        labels = cluster_labels(m, N_CLUSTERS[market])
        coh = cohesion(m, labels)

        # 같은 날을 다시 돌려도 그날 것이 아니라 그 앞 군집에서 번호를 물려받는다
        prev_as_of = latest_partition(spark, f"{GOLD}/cluster", require=f"market={market}", before=as_of)
        prev: dict[str, int] = {}
        if prev_as_of:
            rows = (spark.read.parquet(f"{GOLD}/cluster/as_of={prev_as_of}/market={market}")
                    .where(F.col("method") == METHOD).select("symbol", "cluster_id").collect())
            prev = {r.symbol: int(r.cluster_id.rsplit("-", 1)[1]) for r in rows}
        numbers, ari, n_common = assign(list(mat.index), labels, coh, prev)
        n_unclustered = len(mat) - len(numbers)

        members = (
            pd.DataFrame({"symbol": list(numbers), "number": list(numbers.values())})
            .merge(inst.select("symbol", "name", "sector").toPandas(), on="symbol", how="left")
            .merge(avg_value(prices, dates).toPandas(), on="symbol", how="left")
        )
        names = name_clusters(members)
        out = [(market, s, dates[-1], f"{market}-{n}", names[n], METHOD) for s, n in zip(members.symbol, members.number)]
        spark.createDataFrame(out, CLUSTER_SCHEMA).write.mode("overwrite").parquet(
            f"{GOLD}/cluster/as_of={as_of}/market={market}")
        # train.py가 gold/model_eval/market=…을 통째로 덮어써서 ARI는 따로 둔다
        spark.createDataFrame(
            [(market, dates[-1], prev_as_of, ari, n_common, len(numbers), len(names), n_unclustered,
              METHOD, LINKAGE)], EVAL_SCHEMA
        ).write.mode("overwrite").parquet(f"{GOLD}/cluster_eval/as_of={as_of}/market={market}")

        sizes = members.number.value_counts()
        print(f"cluster market={market} as_of={as_of} members={len(numbers)} clusters={len(names)} "
              f"prev_as_of={prev_as_of} ari={None if ari is None else round(ari, 4)} "
              f"min_size={sizes.min()} max_size={sizes.max()}")
        dropped = sorted((round(c, 3), int((labels == k).sum())) for k, c in coh.items() if not c >= MIN_COHESION)
        print(f"cluster market={market} unclustered={n_unclustered} dropped(cohesion, size)={dropped}")
    spark.stop()


if __name__ == "__main__":
    main()
