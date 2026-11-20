"""raw → silver (명세서 2.3, 2.5). 표마다 함수 하나를 TABLES에 등록한다.

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/silver.py [--table 이름] [--market kr]

표는 매번 전체를 다시 써서 {SILVER}/{table}/market={market}/ 에 둔다.
"""
import argparse
import csv
import io
from functools import reduce
from typing import Callable

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

MARKETS = ["kr", "us"]
CURRENCY = {"kr": "KRW", "us": "USD"}
# 원천 열 → silver 열. 국내 ETF 일봉도 국내 주식과 같은 stck_* 열로 받는다
PRICE_COLS = {
    "kr": {"date": "stck_bsop_date", "open": "stck_oprc", "high": "stck_hgpr", "low": "stck_lwpr",
           "close": "stck_clpr", "volume": "acml_vol", "value": "acml_tr_pbmn"},
    "us": {"date": "xymd", "open": "open", "high": "high", "low": "low",
           "close": "clos", "volume": "tvol", "value": "tamt"},
}
PRICE_SOURCES = ["kis_daily", "kis_etf_daily"]
MACRO_SOURCE = {"kr": "ecos", "us": "fred"}


def _file_stem() -> Column:
    return F.regexp_extract(F.input_file_name(), r"([^/]+)\.csv$", 1)


def _fs(spark: SparkSession, path: str):
    hpath = spark._jvm.org.apache.hadoop.fs.Path(path)
    return hpath.getFileSystem(spark._jsc.hadoopConfiguration()), hpath


def _latest_files(spark: SparkSession, path: str) -> list[str]:
    # 일봉 파일은 종목 전체 이력이고 kis_prices update가 매일 파일 전체를 다시 쓰므로 거래일마다 사본이 쌓인다.
    # 파일마다 가장 최근 dt 사본만 읽어야 읽는 양이 날마다 늘지 않는다(MR !27 리뷰 지적, 미국 약 860MB/일).
    fs, pattern = _fs(spark, f"{path}/dt=*/*.csv")
    latest: dict[str, str] = {}
    for s in fs.globStatus(pattern) or []:
        name, full = s.getPath().getName(), str(s.getPath())
        # '_'로 시작하는 메타 파일(_universe.csv)은 Spark가 경로를 줘도 읽지 않는다. dt=YYYY-MM-DD라 경로 문자열 비교가 날짜 비교다
        if not name.startswith("_") and full > latest.get(name, ""):
            latest[name] = full
    return list(latest.values())


def _latest_csv(spark: SparkSession, pattern: str, cols: list[str] | None = None) -> DataFrame:
    """pattern(dt=* 포함)에 맞는 파일 중 가장 최근 dt의 것을 모든 열이 문자열인 표로 읽는다.

    파일이 없으면 cols 열의 빈 표를 준다. cols가 없으면 꼭 있어야 하는 파일이라 실패한다.
    """
    # Spark는 '_'로 시작하는 파일(_universe.csv)을 경로를 직접 줘도 읽지 않는다("All paths were ignored").
    # 수천 줄짜리 파일이라 드라이버에서 Hadoop FileSystem으로 읽어 DataFrame으로 만든다.
    fs, hpattern = _fs(spark, pattern)
    found = fs.globStatus(hpattern) or []
    if not found:
        if cols is None:
            raise FileNotFoundError(pattern)
        return spark.createDataFrame([], schema=", ".join(f"`{c}` string" for c in cols))
    stream = fs.open(max(found, key=lambda s: str(s.getPath())).getPath())
    try:
        text = spark._jvm.org.apache.commons.io.IOUtils.toString(stream, "UTF-8")
    finally:
        stream.close()
    # csv 모듈은 빈 문자열과 'NA'를 결측으로 바꾸지 않는다(명세서 2.5, 티커 NA)
    header, *body = csv.reader(io.StringIO(text))
    return spark.createDataFrame(body, schema=", ".join(f"`{c}` string" for c in header))


def _ref(spark: SparkSession, raw_root: str, name: str, cols: list[str]) -> DataFrame:
    # 분류표·매핑표(pipelines/collect/*.csv)는 raw_upload.py --ref가 {RAW}/ref/dt=…/ 에 올린다
    return _latest_csv(spark, f"{raw_root}/ref/dt=*/{name}", cols)


def price_daily(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    # 종목 파일마다 가장 최근 dt 사본만 읽고(_latest_files), 경로의 dt=… 를 dt 열로 붙인다. 형 추론을 끄면 모든 열이 문자열이고,
    # 헤더도 없는 빈 파일(수집 실패 종목)은 행이 없어 저절로 빠진다.
    # 열은 파일끼리 위치로 맞춰지므로 수집 스크립트가 파일마다 같은 열 순서로 쓴다는 데 기댄다.
    c = PRICE_COLS[market]
    close = F.col(c["close"]).cast("double")
    volume = F.col(c["volume"]).cast("long")
    cols = [
        # 종목코드는 파일 이름에만 있다
        _file_stem().alias("file"),
        F.to_date(c["date"], "yyyyMMdd").alias("date"),
        F.col(c["open"]).cast("double").alias("open"),
        F.col(c["high"]).cast("double").alias("high"),
        F.col(c["low"]).cast("double").alias("low"),
        close.alias("close"),
        volume.alias("volume"),
        # 명세서 2.3: 거래대금이 없으면 close × volume
        F.coalesce(F.col(c["value"]).cast("double"), close * volume).alias("value"),
        "dt",
    ]
    # 두 폴더를 한 번에 읽으면 Spark가 dt 파티션의 뿌리가 둘이라며 거부한다. 폴더마다 읽어 합친다.
    # ETF 일봉은 kis_prices.py의 ETF 모드를 돌린 시장에만 있으므로 종목 파일이 없는 폴더는 뺀다
    # (_universe.csv만 있는 폴더를 읽으면 Spark가 열을 추론하지 못해 실패한다).
    parts = []
    for s in PRICE_SOURCES:
        base = f"{raw_root}/{market}/{s}"
        if files := _latest_files(spark, base):
            # basePath를 주면 파일 목록으로 읽어도 dt 열이 붙는다
            raw = spark.read.option("header", True).option("basePath", base).csv(files)
            parts.append(raw.select(*cols, F.lit(s).alias("source")))
    if not parts:
        raise FileNotFoundError(f"{raw_root}/{market}/kis_daily")
    rows = reduce(DataFrame.unionByName, parts).where(F.col("date").isNotNull())
    if market == "us":
        # kis_prices.py가 파일 이름에서 '/'와 '.'을 '_'로 바꾼다. BRK_B는 파일 이름만으로 되돌릴 수 없어
        # 유니버스의 티커를 같은 규칙으로 바꿔 맞춘다. 유니버스에 없는 ETF는 파일 이름이 곧 티커다.
        uni = _latest_csv(spark, f"{raw_root}/us/kis_daily/dt=*/_universe.csv")
        names = uni.select(F.translate("symbol", "/.", "__").alias("file"), F.col("symbol").alias("ticker"))
        rows = (
            rows.join(F.broadcast(names), "file", "left")
            # 유니버스에서 빠진 주식의 옛 파일(예: CO_.csv)은 뺀다. 남기면 없는 티커 'CO_'가 silver에 생기고
            # 적재 때 종목 조인에서 빠져 silver와 batch_price_daily의 행 수가 어긋난다(설계 2절 기준 4)
            .where(F.col("ticker").isNotNull() | (F.col("source") == "kis_etf_daily"))
            .withColumn("file", F.coalesce("ticker", "file"))
        )
    # 설계 5.3: 같은 (symbol, date)는 가장 최근 dt의 행을 남긴다. 수정주가가 바뀌어 다시 받은 종목이 이 규칙으로 새 값이 된다.
    latest = rows.groupBy(F.col("file").alias("symbol"), "date").agg(
        F.max_by(F.struct("open", "high", "low", "close", "volume", "value"), "dt").alias("r")
    )
    return latest.select(F.lit(market).alias("market"), "symbol", "date", "r.*")


def _with_sector(spark: SparkSession, raw_root: str, market: str, df: DataFrame) -> DataFrame:
    # 명세서 2.2: sector_override.csv가 먼저이고, 없으면 sector_map.csv에서 가장 긴 접두어가 이긴다
    smap = _ref(spark, raw_root, "sector_map.csv", ["market", "code_prefix", "sector"]).where(F.col("market") == market)
    over = _ref(spark, raw_root, "sector_override.csv", ["market", "symbol", "sector", "name"]).where(F.col("market") == market)
    mapped = (
        df.join(F.broadcast(smap), F.col("industry_code").startswith(F.col("code_prefix")))
        .groupBy("symbol")
        .agg(F.max_by("sector", F.length("code_prefix")).alias("map_sector"))
    )
    return (
        df.join(mapped, "symbol", "left")
        .join(over.select("symbol", F.col("sector").alias("over_sector")), "symbol", "left")
        .withColumn("sector", F.coalesce("over_sector", "map_sector"))
    )


def instrument(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    # 가장 최근 dt의 _universe.csv만 쓴다(현재 상장 종목 기준)
    uni = _latest_csv(spark, f"{raw_root}/{market}/kis_daily/dt=*/_universe.csv")
    if market == "kr":
        stocks = uni.select(
            F.col("stock_code").alias("symbol"), F.col("corp_name").alias("name"),
            F.col("market").alias("exchange"), F.col("corp_code").alias("issuer_id"),
            F.col("induty_code").alias("industry_code"),
        )
    else:
        prof = _latest_csv(spark, f"{raw_root}/us/sec/dt=*/company_profile.csv", ["cik", "sic"])
        sic = prof.select(F.col("cik").alias("issuer_id"), F.col("sic").alias("industry_code")).dropDuplicates(["issuer_id"])
        stocks = uni.select(
            "symbol", "name", "exchange", F.col("cik").alias("issuer_id"),
        ).join(sic, "issuer_id", "left")
    stocks = _with_sector(spark, raw_root, market, stocks).select(
        "symbol", "name", "exchange", "sector",
        F.lit(False).alias("is_etf"), F.lit("equity").alias("asset_class"),
        F.lit("risky").alias("risk_bucket"), F.lit(False).alias("leveraged"), "issuer_id",
    )
    etf = _ref(spark, raw_root, "etf_category.csv",
               ["market", "symbol", "name", "asset_class", "risk_bucket", "leveraged"]).where(F.col("market") == market)
    etfs = etf.select(
        "symbol", "name", F.lit(None).cast("string").alias("exchange"), F.lit(None).cast("string").alias("sector"),
        F.lit(True).alias("is_etf"), "asset_class", "risk_bucket",
        (F.lower("leveraged") == "true").alias("leveraged"), F.lit(None).cast("string").alias("issuer_id"),
    )
    # 같은 종목이 유니버스에도 있으면 분류표의 ETF 속성이 이긴다
    rows = stocks.join(etfs.select("symbol"), "symbol", "left_anti").unionByName(etfs)
    return rows.select(
        F.lit(market).alias("market"), "symbol", F.lit(CURRENCY[market]).alias("currency"),
        "name", "exchange", "sector", "is_etf", "asset_class", "risk_bucket", "leveraged", "issuer_id",
        # 상장일 원천이 아직 없다
        F.lit(None).cast("date").alias("listed_at"),
    )


def macro_daily(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    # market 파티션은 원천을 뜻한다: kr은 ECOS, us는 FRED. 계열 이름은 파일 이름 그대로(usdkrw, VIXCLS)
    raw = spark.read.option("header", True).csv(f"{raw_root}/{market}/{MACRO_SOURCE[market]}")
    rows = raw.select(
        _file_stem().alias("series"),
        F.to_date("date", "yyyy-MM-dd").alias("date"),
        F.col("value").cast("double").alias("value"),
        "dt",
    ).where(F.col("date").isNotNull() & F.col("value").isNotNull())
    return rows.groupBy("series", "date").agg(F.max_by("value", "dt").alias("value"))


TABLES: dict[str, Callable[[SparkSession, str, str], DataFrame]] = {
    "instrument": instrument,
    "price_daily": price_daily,
    "macro_daily": macro_daily,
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
