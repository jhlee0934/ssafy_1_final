"""raw → silver (명세서 2.3, 2.5). 표마다 함수 하나를 TABLES에 등록한다.

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/silver.py [--table 이름] [--market kr]

표는 매번 전체를 다시 써서 {SILVER}/{table}/market={market}/ 에 둔다.
"""
import argparse
import csv
import io
from typing import Callable

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

# 미국(us)은 JMC-28에서 더한다
MARKETS = ["kr"]
CURRENCY = {"kr": "KRW", "us": "USD"}


def price_daily(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    # 폴더째 읽으면 Spark가 '_'로 시작하는 파일(_universe.csv, _meta.json)을 빼고,
    # 경로의 dt=… 를 dt 열로 붙여 준다. 형 추론을 끄면 모든 열이 문자열이고,
    # 헤더도 없는 빈 파일(수집 실패 종목)은 행이 없어 저절로 빠진다.
    # 열은 파일끼리 위치로 맞춰지므로 수집 스크립트가 파일마다 같은 열 순서로 쓴다는 데 기댄다.
    raw = spark.read.option("header", True).csv(f"{raw_root}/{market}/kis_daily")
    close = F.col("stck_clpr").cast("double")
    volume = F.col("acml_vol").cast("long")
    rows = raw.select(
        # 종목코드는 파일 이름에만 있다
        F.regexp_extract(F.input_file_name(), r"([^/]+)\.csv$", 1).alias("symbol"),
        F.to_date("stck_bsop_date", "yyyyMMdd").alias("date"),
        F.col("stck_oprc").cast("double").alias("open"),
        F.col("stck_hgpr").cast("double").alias("high"),
        F.col("stck_lwpr").cast("double").alias("low"),
        close.alias("close"),
        volume.alias("volume"),
        # 명세서 2.3: 거래대금이 없으면 close × volume
        F.coalesce(F.col("acml_tr_pbmn").cast("double"), close * volume).alias("value"),
        "dt",
    ).where(F.col("date").isNotNull())
    # 설계 5.3: 같은 (symbol, date)는 가장 최근 dt의 행을 남긴다. 수정주가가 바뀌어 다시 받은 종목이 이 규칙으로 새 값이 된다.
    latest = rows.groupBy("symbol", "date").agg(
        F.max_by(F.struct("open", "high", "low", "close", "volume", "value"), "dt").alias("r")
    )
    return latest.select(F.lit(market).alias("market"), "symbol", "date", "r.*")


def instrument(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    # 가장 최근 dt의 _universe.csv만 쓴다(현재 상장 종목 기준).
    # Spark는 '_'로 시작하는 파일을 경로를 직접 줘도 읽지 않는다("All paths were ignored").
    # 수천 줄짜리 파일이라 드라이버에서 Hadoop FileSystem으로 읽어 DataFrame으로 만든다.
    jvm = spark._jvm
    pattern = jvm.org.apache.hadoop.fs.Path(f"{raw_root}/{market}/kis_daily/dt=*/_universe.csv")
    fs = pattern.getFileSystem(spark._jsc.hadoopConfiguration())
    latest = max(fs.globStatus(pattern), key=lambda s: str(s.getPath())).getPath()
    stream = fs.open(latest)
    try:
        text = jvm.org.apache.commons.io.IOUtils.toString(stream, "UTF-8")
    finally:
        stream.close()
    # csv 모듈은 빈 문자열과 'NA'를 결측으로 바꾸지 않는다(명세서 2.5)
    header, *body = csv.reader(io.StringIO(text))
    uni = spark.createDataFrame(body, schema=", ".join(f"{c} string" for c in header))
    return uni.select(
        F.lit(market).alias("market"),
        F.col("stock_code").alias("symbol"),
        F.lit(CURRENCY[market]).alias("currency"),
        F.col("corp_name").alias("name"),
        F.col("market").alias("exchange"),
        # 업종·ETF 분류는 분류표(etf_category, sector_map)가 생기는 JMC-28에서 채운다
        F.lit(None).cast("string").alias("sector"),
        F.lit(False).alias("is_etf"),
        F.lit("equity").alias("asset_class"),
        F.lit("risky").alias("risk_bucket"),
        F.lit(False).alias("leveraged"),
        F.col("corp_code").alias("issuer_id"),
        # 상장일 원천이 아직 없다
        F.lit(None).cast("date").alias("listed_at"),
    )


TABLES: dict[str, Callable[[SparkSession, str, str], DataFrame]] = {
    "instrument": instrument,
    "price_daily": price_daily,
}


def main() -> None:
    from common import RAW, SILVER, get_spark

    p = argparse.ArgumentParser()
    p.add_argument("--table", choices=list(TABLES))
    p.add_argument("--market", choices=MARKETS)
    args = p.parse_args()

    spark = get_spark("silver")
    for market in [args.market] if args.market else MARKETS:
        for table in [args.table] if args.table else TABLES:
            path = f"{SILVER}/{table}/market={market}"
            TABLES[table](spark, RAW, market).write.mode("overwrite").parquet(path)
            print(f"{table} market={market} rows={spark.read.parquet(path).count()}")
    spark.stop()


if __name__ == "__main__":
    main()
