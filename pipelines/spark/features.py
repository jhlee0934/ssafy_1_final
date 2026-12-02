"""silver 일봉 → gold/features (명세서 3.1, 설계 5.3).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/features.py [--market kr]

매일 전 기간을 다시 계산해 {GOLD}/features/market={market}/ 한 벌을 덮어쓴다(설계 5.2: as_of 파티션 없음).
"""
import argparse
import math

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from silver import MARKETS, _latest_csv

RV_WINDOWS = (5, 20, 60)
HORIZON = 20
# 명세서 3.1: 정답 창의 결측은 5일까지 허용한다
Y_MIN_VALID = HORIZON - 5
MIN_TRADING_DAYS = 60


def market_as_of(prices: DataFrame) -> str:
    # 장이 열리기 전에 받은 일봉에는 거래량 0인 그날 자리표시 행이 붙으므로(pipelines/collect/CLAUDE.md) 단순 최대 날짜를 쓰지 않는다.
    # 미국은 한국 낮에 받을 때마다, 국내도 개장 전에 받으면 생긴다(2026-11-09 국내 24종목)
    # 장 마감 전 봉은 수집(kis_prices.py)이 거른다(명세서 2.4). 계산 시각으로 거르면 장중에 받아 둔 raw를 마감 뒤에 돌릴 때 새어 든다
    last = prices.where(F.col("volume") > 0).agg(F.max("date")).first()[0]
    if last is None:
        raise ValueError("거래량이 있는 일봉이 없다")
    return str(last)


def _ann_vol(window, minimum: int) -> Column:
    n = F.count("r").over(window)
    return F.when(n >= minimum, F.sqrt(F.lit(252.0) / n * F.sum(F.col("r") * F.col("r")).over(window)))


def build(prices: DataFrame, calendar: DataFrame, as_of: str) -> DataFrame:
    # 캘린더는 2027-06-30까지 있어 as_of에서 자르지 않으면 미래 날짜가 격자에 들어가 짧은 정답 창이 유효해진다
    cal = calendar.select("market", F.to_date("date").alias("date"))
    # 캘린더 끝을 지나면 새 거래일이 격자에 없어 오류 없이 빠진다. 캘린더(pipelines/collect)를 늘려야 한다
    cal_end = cal.agg(F.max("date")).first()[0]
    if cal_end is None or str(cal_end) < as_of:
        raise ValueError(f"캘린더가 {cal_end}에서 끝나 as_of={as_of}를 덮지 못한다")
    cal = cal.where(F.col("date") <= F.to_date(F.lit(as_of)))
    first = prices.groupBy("market", "symbol").agg(F.min("date").alias("first"))
    grid = first.join(F.broadcast(cal), "market").where(F.col("date") >= F.col("first")).drop("first")

    # 설계 5.3: 캘린더상 거래일인데 행이 없거나 거래량 0이면 거래정지일이라 종가를 비운다
    px = prices.select(
        "market", "symbol", "date",
        F.when(F.col("volume") > 0, F.col("close")).alias("close"),
        F.lit(True).alias("traded_row"),
    )
    g = grid.join(px, ["market", "symbol", "date"], "left")

    by_symbol = Window.partitionBy("market", "symbol")
    w = by_symbol.orderBy("date")
    # 직전 격자일 종가가 비어 있으면 r도 빈다. 재개일은 여러 날 변동이 한 날에 몰리므로 이렇게 저절로 빠진다
    g = g.withColumn("r", F.log(F.col("close") / F.lag("close").over(w)))
    for n in RV_WINDOWS:
        # 명세서 3.1: 창 안의 유효 수익률이 75% 미만이면 비운다
        g = g.withColumn(f"rv{n}", _ann_vol(w.rowsBetween(-(n - 1), 0), math.ceil(0.75 * n)))

    ahead = w.rowsBetween(1, HORIZON)
    valid_ahead = (F.count(F.lit(1)).over(ahead) == HORIZON) & (F.count("r").over(ahead) >= Y_MIN_VALID)
    g = (
        # 결측이 많은 창의 y는 남기지 않는다: y만 읽는 쪽(model/ 노트북 등)이 믿을 수 없는 값을 쓰지 않게
        g.withColumn("y", F.when(valid_ahead, _ann_vol(ahead, 1)))
        .withColumn("y_valid", F.coalesce(valid_ahead, F.lit(False)))
        .withColumn("n_days", F.count("close").over(by_symbol))
    )
    return g.where(F.col("traded_row") & (F.col("n_days") >= MIN_TRADING_DAYS)).select(
        "market", "symbol", "date", "r", "rv5", "rv20", "rv60", "y", "y_valid"
    )


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from common import GOLD, RAW, SILVER, get_spark

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    args = p.parse_args()

    spark = get_spark("features")
    for market in [args.market] if args.market else MARKETS:
        prices = spark.read.parquet(f"{SILVER}/price_daily/market={market}")
        calendar = _latest_csv(spark, f"{RAW}/ref/dt=*/calendar_{market}.csv")
        as_of = market_as_of(prices)
        path = f"{GOLD}/features/market={market}"
        build(prices, calendar, as_of).write.mode("overwrite").parquet(path)
        # 캘린더가 거래일을 휴일로 잘못 적으면 그날 행이 경고 없이 빠지고 다음 날 r에 이틀 치 변동이 남는다.
        # 캘린더는 손으로 늘리는 파일이라 실패시키지 않고 수만 알린다(MR !36 리뷰)
        traded = prices.where((F.col("volume") > 0) & (F.col("date") <= F.to_date(F.lit(as_of))))
        cal_dates = calendar.select(F.to_date("date").alias("date"))
        off_calendar = traded.join(F.broadcast(cal_dates), "date", "left_anti").count()
        print(f"features market={market} rows={spark.read.parquet(path).count()} off_calendar={off_calendar}")
    spark.stop()


if __name__ == "__main__":
    main()
