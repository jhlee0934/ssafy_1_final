"""raw → silver (명세서 2.3, 2.5). 표마다 함수 하나를 TABLES에 등록한다.

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/silver.py [--table 이름] [--market kr]

표는 매번 전체를 다시 써서 {SILVER}/{table}/market={market}/ 에 둔다.
"""
import argparse
import csv
import io
from functools import reduce
from pathlib import Path
from typing import Callable

import pandas as pd

from pyspark.sql import Column, DataFrame, SparkSession, Window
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


def _latest_files(spark: SparkSession, path: str, name: str = "*.csv") -> list[str]:
    # 일봉 파일은 종목 전체 이력이고 kis_prices update가 매일 파일 전체를 다시 쓰므로 거래일마다 사본이 쌓인다.
    # 파일마다 가장 최근 dt 사본만 읽어야 읽는 양이 날마다 늘지 않는다(MR !27 리뷰 지적, 미국 약 860MB/일).
    fs, pattern = _fs(spark, f"{path}/dt=*/{name}")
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
        # 수집을 다시 돌리기 전의 _universe.csv에는 stock_name 열이 없다
        name = (F.coalesce(F.nullif(F.trim("stock_name"), F.lit("")), F.col("corp_name"))
                if "stock_name" in uni.columns else F.col("corp_name"))
        stocks = uni.select(
            F.col("stock_code").alias("symbol"), name.alias("name"),
            F.col("market").alias("exchange"), F.col("corp_code").alias("issuer_id"),
            F.col("induty_code").alias("industry_code"), F.col("corp_name").alias("legal_name"),
        )
    else:
        prof = _latest_csv(spark, f"{raw_root}/us/sec/dt=*/company_profile.csv", ["cik", "sic"])
        sic = prof.select(F.col("cik").alias("issuer_id"), F.col("sic").alias("industry_code")).dropDuplicates(["issuer_id"])
        stocks = uni.select(
            "symbol", "name", "exchange", F.col("cik").alias("issuer_id"),
        ).join(sic, "issuer_id", "left").withColumn("legal_name", F.lit(None).cast("string"))
    stocks = _with_sector(spark, raw_root, market, stocks).select(
        "symbol", "name", "exchange", "sector",
        F.lit(False).alias("is_etf"), F.lit("equity").alias("asset_class"),
        F.lit("risky").alias("risk_bucket"), F.lit(False).alias("leveraged"), "issuer_id", "industry_code", "legal_name",
    )
    etf = _ref(spark, raw_root, "etf_category.csv",
               ["market", "symbol", "name", "asset_class", "risk_bucket", "leveraged"]).where(F.col("market") == market)
    etfs = etf.select(
        "symbol", "name", F.lit(None).cast("string").alias("exchange"), F.lit(None).cast("string").alias("sector"),
        F.lit(True).alias("is_etf"), "asset_class", "risk_bucket",
        (F.lower("leveraged") == "true").alias("leveraged"), F.lit(None).cast("string").alias("issuer_id"),
        F.lit(None).cast("string").alias("industry_code"), F.lit(None).cast("string").alias("legal_name"),
    )
    # 같은 종목이 유니버스에도 있으면 분류표의 ETF 속성이 이긴다
    rows = stocks.join(etfs.select("symbol"), "symbol", "left_anti").unionByName(etfs)
    return rows.select(
        F.lit(market).alias("market"), "symbol", F.lit(CURRENCY[market]).alias("currency"),
        "name", "exchange", "sector", "is_etf", "asset_class", "risk_bucket", "leveraged", "issuer_id",
        # 합동 군집의 의미 검사가 세부 업종(앞 3자리) lift에 쓴다(설계 2026-12-04-joint-cluster 5.3의 3번). DB에는 싣지 않는다
        "industry_code",
        # DART 법인명. name이 종목명(NAVER)이라 '네이버' 검색과 초성을 위해 검색 색인만 쓴다. DB에는 싣지 않는다(명세서 2.7)
        "legal_name",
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


# ---- 재무·이벤트·공시 (JMC-31) ----

FIN_COLS = ["revenue", "op_income", "net_income", "assets", "liabilities", "equity"]
FLOW_COLS = ["revenue", "op_income", "net_income"]
ACCOUNTS_KR = {
    "매출액": "revenue", "영업이익": "op_income", "당기순이익(손실)": "net_income",
    "자산총계": "assets", "부채총계": "liabilities", "자본총계": "equity",
}
# 앞에 있을수록 우선한다. 회사·연도마다 쓰는 계정이 달라 기간마다 있는 것 중 가장 앞의 것을 고른다.
CONCEPTS_US = {
    "revenue": [("us-gaap", "Revenues"), ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
                ("us-gaap", "SalesRevenueNet"), ("ifrs-full", "Revenue"),
                ("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax"),
                # 은행(JPM 등)은 이자비용을 뺀 순영업수익만 낸다
                ("us-gaap", "RevenuesNetOfInterestExpense")],
    # 명세서 2.3: 영업이익 태그가 없는 회사(은행·보험·일부 제약·에너지)는 세전이익을 맨 뒤 순위로 쓴다
    "op_income": [("us-gaap", "OperatingIncomeLoss"), ("ifrs-full", "ProfitLossFromOperatingActivities"),
                  ("us-gaap", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"),
                  # CVX·DE·WELL은 지분법 손익을 더하기 전 세전이익 태그만 쓴다
                  ("us-gaap", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments")],
    "net_income": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLoss")],
    "assets": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
    "liabilities": [("us-gaap", "Liabilities"), ("ifrs-full", "Liabilities")],
    "equity": [("us-gaap", "StockholdersEquity"), ("ifrs-full", "Equity")],
}
# 명세서 2.2: 회사 재편으로 CIK가 바뀐 종목의 옛 CIK(수집 스크립트와 같은 표)
CIK_ALIAS = Path(__file__).resolve().parents[1] / "collect" / "sec_cik_alias.csv"
# 명세서 2.3: 자체 분류. 여기 없는 원천 값(shelf, delisting_notice 등)은 그대로 쓴다.
EVENT_TYPE = {
    "rights_offering": "dilution", "cb": "dilution", "bw": "dilution", "eb": "dilution",
    "offering": "dilution", "unregistered_equity": "dilution", "non_reliance_restatement": "restatement",
}


def _raw_csv(spark: SparkSession, raw_root: str, market: str, source: str, name: str) -> DataFrame:
    # source 폴더에 형식이 다른 파일이 섞여 있어 파일 이름으로 고른다. basePath를 줘야 dt=… 가 dt 열로 붙는다.
    # 'name*'으로 .csv와 .csv.gz를 함께 받는다.
    base = f"{raw_root}/{market}/{source}"
    return spark.read.option("header", True).option("basePath", base).csv(f"{base}/dt=*/{name}*")


def _latest_dt(df: DataFrame, keys: list[str]) -> DataFrame:
    # 설계 5.3: 같은 키가 여러 dt에 있으면 가장 최근 dt의 행을 남긴다
    w = Window.partitionBy(*keys).orderBy(F.col("dt").desc())
    return df.withColumn("_rn", F.row_number().over(w)).where("_rn = 1").drop("_rn", "dt")


def _universe_us(spark: SparkSession, raw_root: str) -> DataFrame:
    # 한 CIK에 티커가 여럿이면(BRK.A·BRK.B) 티커마다 행을 만든다
    uni = _latest_csv(spark, f"{raw_root}/us/kis_daily/dt=*/_universe.csv")
    return uni.where(F.col("cik") != "").select("cik", "symbol")


def _event_type() -> Column:
    mapping = F.create_map(*[F.lit(x) for kv in EVENT_TYPE.items() for x in kv])
    return F.coalesce(mapping[F.col("etype")], F.col("etype"))


def event(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    if market == "kr":
        raw = _raw_csv(spark, raw_root, "kr", "dart", "events_dilution.csv")
        rows = raw.where(
            (F.col("listed") == "True") & (F.col("is_correction") == "False") & F.col("stock_code").isNotNull()
        ).select(
            F.col("stock_code").alias("symbol"),
            F.to_date("rcept_dt", "yyyyMMdd").alias("filed_at"),
            _event_type().alias("event_type"),
            F.col("rcept_no").alias("source_id"),
            F.col("report_nm").alias("title"),
            "dt",
        )
    else:
        raw = _raw_csv(spark, raw_root, "us", "sec", "events.csv")
        rows = raw.join(_universe_us(spark, raw_root), "cik").select(
            "symbol",
            F.to_date("filing_date").alias("filed_at"),
            _event_type().alias("event_type"),
            F.col("accession").alias("source_id"),
            F.concat_ws(" ", "form", "items").alias("title"),
            "dt",
        )
    # 미국은 한 공시가 유형을 여럿 가질 수 있어(8-K 3.02와 4.01 등) 유형까지 키에 넣는다. 빼면 dilution이 무작위로 사라진다.
    return _latest_dt(rows, ["symbol", "source_id", "event_type"]).select(F.lit(market).alias("market"), "*")


def disclosure(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    if market == "kr":
        raw = _raw_csv(spark, raw_root, "kr", "dart", "disclosures_AB.csv")
        # 유가(Y)·코스닥(K) 상장사만. 'form'은 "[기재정정]분기보고서 (2026.09)"에서 앞뒤 괄호를 뗀 이름
        form = F.trim(F.regexp_replace(F.regexp_replace("report_nm", r"^\[[^\]]*\]", ""), r"\([^)]*\)\s*$", ""))
        rows = raw.where(F.col("corp_cls").isin("Y", "K") & F.col("stock_code").isNotNull()).select(
            F.col("stock_code").alias("symbol"),
            F.to_date("rcept_dt", "yyyyMMdd").alias("filed_at"),
            form.alias("form"),
            F.col("report_nm").alias("title"),
            F.col("rcept_no").alias("source_id"),
            F.concat(F.lit("https://dart.fss.or.kr/dsaf001/main.do?rcpNo="), "rcept_no").alias("url"),
            "dt",
        )
    else:
        raw = _raw_csv(spark, raw_root, "us", "sec", "filings.csv")
        url = F.concat_ws(
            "/", F.lit("https://www.sec.gov/Archives/edgar/data"), F.regexp_replace("cik", "^0+", ""),
            F.regexp_replace("accession", "-", ""), "primary_doc",
        )
        rows = raw.join(_universe_us(spark, raw_root), "cik").select(
            "symbol",
            F.to_date("filing_date").alias("filed_at"),
            "form",
            F.concat_ws(" ", "form", "items").alias("title"),
            F.col("accession").alias("source_id"),
            F.when(F.col("primary_doc").isNotNull(), url).alias("url"),
            "dt",
        )
    return _latest_dt(rows, ["symbol", "source_id"]).select(F.lit(market).alias("market"), "*")


def _financial_kr(spark: SparkSession, raw_root: str) -> DataFrame:
    raw = _raw_csv(spark, raw_root, "kr", "dart", "financials_major.csv")
    metric = F.create_map(*[F.lit(x) for kv in ACCOUNTS_KR.items() for x in kv])[F.col("account_nm")]
    # thstrm_dt는 "2025.01.01 ~ 2025.09.30"(손익, 누적 기간) 또는 "2025.09.30 현재"(재무상태표)다.
    # 결산월이 12월이 아닌 회사가 있어 reprt_code 대신 기간 끝 날짜를 분기 말로 쓴다.
    period_end = F.to_date(F.regexp_extract("thstrm_dt", r"(\d{4}\.\d{2}\.\d{2})(\s*현재)?\s*$", 1), "yyyy.MM.dd")
    report = ["symbol", "bsns_year", "reprt_code", "fs_div"]
    # 국내 상장 외국 기업(900xxx·950xxx)은 USD·CNY 등으로 낸다. 미국의 'USD만'과 같이 원화만 남긴다.
    rows = _latest_dt(raw.where(metric.isNotNull() & (F.col("currency") == "KRW")).select(
        F.col("stock_code").alias("symbol"), "bsns_year", "reprt_code", "fs_div",
        metric.alias("metric"),
        period_end.alias("period_end"),
        # 금액은 "1,234" 꼴이고 값이 없으면 "-"다. "-"는 double로 바꾸면 null이 된다.
        F.regexp_replace("thstrm_amount", ",", "").cast("double").alias("value"),
        "dt",
    ), [*report, "metric"])

    # DART 원천에 보고서 하나의 금액 전체가 1,000배·100만 배로 들어온 경우가 있다(약 30건, 0.03%).
    # 그 보고서의 자산총계가 회사 중앙값과 10^2.5배 넘게 차이 나면 1,000의 거듭제곱으로 되돌린다.
    # 10^2.5인 까닭: 1,000배 오류도 회사가 성장하면 중앙값 대비 수백 배로 보인다. 정상 성장으로는 이만큼 벌어지지 않는다.
    assets = rows.where(F.col("metric") == "assets").select(*report, F.col("value").alias("assets"))
    med = assets.groupBy("symbol", "fs_div").agg(F.percentile_approx("assets", 0.5).alias("med"))
    lg = F.log10(F.col("assets") / F.col("med"))
    scale = assets.join(med, ["symbol", "fs_div"]).select(
        *report, F.when(F.abs(lg) >= 2.5, F.pow(F.lit(1000.0), F.round(lg / 3))).alias("scale")
    )
    rows = rows.join(scale, report, "left").withColumn(
        "value", F.col("value") / F.coalesce(F.col("scale"), F.lit(1.0))
    ).drop("scale")

    # 분기·반기 보고서의 손익 thstrm_amount는 3개월 값이고, 사업보고서(11011)만 연간 값이다.
    # 4분기 손익 = 연간 − 1~3분기. 세 분기가 다 있을 때만 만든다.
    is_fy = F.col("reprt_code") == "11011"
    is_flow = F.col("metric").isin(FLOW_COLS)
    q4 = rows.where(is_flow).groupBy("symbol", "bsns_year", "fs_div", "metric").agg(
        F.max(F.when(is_fy, F.col("period_end"))).alias("period_end"),
        F.max(F.when(is_fy, F.col("value"))).alias("fy"),
        F.sum(F.when(~is_fy, F.col("value"))).alias("q_sum"),
        F.count(F.when(~is_fy, F.col("value"))).alias("q_n"),
    ).where(F.col("q_n") == 3).select("symbol", "fs_div", "metric", "period_end", (F.col("fy") - F.col("q_sum")).alias("value"))
    quarterly = rows.where(~(is_flow & is_fy)).select("symbol", "fs_div", "metric", "period_end", "value")
    long = quarterly.unionByName(q4).where(F.col("period_end").isNotNull())

    # 명세서 2.3: 연결(CFS)이 있으면 연결, 없으면 별도(OFS). 한 분기 안에서 기준을 섞지 않도록 분기 단위로 고른다.
    has_cfs = F.max(F.when(F.col("fs_div") == "CFS", 1)).over(Window.partitionBy("symbol", "period_end"))
    long = long.withColumn("has_cfs", has_cfs).where(
        (F.col("fs_div") == "CFS") | F.col("has_cfs").isNull()
    )
    return long.select("symbol", "period_end", "metric", "value")


def _us_versions(spark: SparkSession, raw_root: str) -> tuple[DataFrame, DataFrame]:
    """(가장 늦게 낸 값, 최초 공시 값). 열은 cik, metric, prio, kind, start, end, value."""
    raw = _raw_csv(spark, raw_root, "us", "sec", "facts_major.csv")
    rank = {(t, c): (m, i) for m, cs in CONCEPTS_US.items() for i, (t, c) in enumerate(cs)}
    key = F.concat_ws("|", "taxonomy", "concept")
    metric_of = F.create_map(*[F.lit(x) for (t, c), (m, _) in rank.items() for x in (f"{t}|{c}", m)])
    prio_of = F.create_map(*[F.lit(x) for (t, c), (_, i) in rank.items() for x in (f"{t}|{c}", i)])
    days = F.datediff(F.to_date("end"), F.to_date("start"))
    # 손익은 기간 80~100일을 분기, 350~380일을 연간으로 본다. 그 밖의 기간(반기·9개월 누적)은 버린다.
    kind = (
        F.when(F.col("start").isNull(), "stock").when(days.between(80, 100), "q").when(days.between(350, 380), "fy")
    )
    facts = raw.where((F.col("unit") == "USD") & metric_of[key].isNotNull()).select(
        "cik", metric_of[key].alias("metric"), prio_of[key].alias("prio"), kind.alias("kind"),
        F.to_date("start").alias("start"), F.to_date("end").alias("end"),
        F.col("val").cast("double").alias("value"), "filed", "dt",
    ).where(F.col("kind").isNotNull())
    # 기간을 start가 아니라 종류와 끝 날짜로 묶는다. 같은 분기를 시작일만 하루 다르게 낸 회사가 있다
    # (AIG 2012 1분기 2011-12-31·2012-01-01 시작, 2,265건). start로 묶으면 한 분기가 둘이 되어 값이 무작위로 골리고 4분기가 빠진다.
    period = Window.partitionBy("cik", "metric", "prio", "kind", "end")

    def version(order: F.Column) -> DataFrame:
        w = period.orderBy(order, F.col("start").desc(), F.col("dt").desc())
        return facts.withColumn("_rn", F.row_number().over(w)).where("_rn = 1").drop("_rn", "filed", "dt")

    # 같은 기간이 여러 번 공시되면(다음 해 보고서의 비교 수치, 정정) 가장 늦게 낸 값을 쓴다
    return version(F.col("filed").desc()), version(F.col("filed").asc())


def _pick_us(spark: SparkSession, raw_root: str, long: DataFrame) -> DataFrame:
    """(cik, metric, prio, period_end, value)에서 기간마다 우선순위가 가장 높은 계정을 고르고 티커를 붙인다."""
    best = Window.partitionBy("cik", "metric", "period_end").orderBy("prio")
    long = long.withColumn("_rn", F.row_number().over(best)).where("_rn = 1").drop("_rn", "prio")
    alias = spark.createDataFrame(pd.read_csv(CIK_ALIAS, dtype=str)[["cik", "old_cik"]])
    old = long.join(alias.withColumnRenamed("cik", "_new").withColumnRenamed("old_cik", "cik"), "cik")
    old = old.withColumn("cik", F.col("_new")).drop("_new")
    first = long.groupBy("cik", "metric").agg(F.min("period_end").alias("_first"))
    # 새 CIK가 비교 수치로 낸 기간(전년 동기 등)과 겹치면 새 CIK 값을 쓴다
    old = old.join(first, ["cik", "metric"], "left").where(
        F.col("_first").isNull() | (F.col("period_end") < F.col("_first"))).drop("_first")
    return long.unionByName(old).join(_universe_us(spark, raw_root), "cik").select("symbol", "period_end", "metric", "value")


def _financial_us(spark: SparkSession, raw_root: str) -> DataFrame:
    latest, first = _us_versions(spark, raw_root)
    stock = latest.where(F.col("kind") == "stock").select("cik", "metric", "prio", F.col("end").alias("period_end"), "value")
    quarter = latest.where(F.col("kind") == "q")

    # 4분기 손익 = 연간 − 같은 회계연도 안에 끝나는 1~3분기. 10-K는 4분기 값을 따로 내지 않는 경우가 많다.
    # 연간만 나중에 고쳐 내는 회사가 있어(분사 반영 등) 최초 공시 값끼리 뺀다. 늦은 값끼리 빼면 HPQ 2014가 −264억 달러가 된다.
    q, a = first.where(F.col("kind") == "q").alias("q"), first.where(F.col("kind") == "fy").alias("a")
    q4 = a.join(
        q,
        (F.col("q.cik") == F.col("a.cik")) & (F.col("q.metric") == F.col("a.metric")) & (F.col("q.prio") == F.col("a.prio"))
        # 분기의 시작일은 회사마다 하루씩 어긋나므로 끝 날짜가 회계연도 안에 있는지로 고른다
        & (F.col("q.end") > F.col("a.start")) & (F.col("q.end") < F.col("a.end")),
    ).groupBy("a.cik", "a.metric", "a.prio", "a.end", "a.value").agg(
        F.count("q.value").alias("q_n"), F.sum("q.value").alias("q_sum")
    ).where(F.col("q_n") == 3).select(
        "cik", "metric", "prio", F.col("end").alias("period_end"), (F.col("value") - F.col("q_sum")).alias("value")
    )
    direct = quarter.select("cik", "metric", "prio", F.col("end").alias("period_end"), "value")
    # 4분기 값을 직접 낸 회사는 그 값을 쓴다
    q4 = q4.join(direct, ["cik", "metric", "prio", "period_end"], "left_anti")
    return _pick_us(spark, raw_root, direct.unionByName(q4).unionByName(stock))


def financial_fy(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    """연간 손익(미국만). 분기 손익을 내지 않는 20-F 발행사의 추천 실적 갈래가 쓴다(명세서 3.9)."""
    if market != "us":
        return spark.createDataFrame([], "market string, symbol string, period_end date, "
                                         + ", ".join(f"{c} double" for c in FLOW_COLS))
    latest, _ = _us_versions(spark, raw_root)
    fy = latest.where(F.col("kind") == "fy").select("cik", "metric", "prio", F.col("end").alias("period_end"), "value")
    long = _pick_us(spark, raw_root, fy)
    wide = long.groupBy("symbol", "period_end").pivot("metric", FLOW_COLS).agg(F.first("value"))
    return wide.select(F.lit(market).alias("market"), "symbol", "period_end", *FLOW_COLS)


SHARE_COLS = ["market", "symbol", "date", "shares", "market_cap", "source"]
# 원천 열 이름: KIS 현재가 스냅샷의 상장주식수(미국은 클래스별 주수)
QUOTE_SHARES = {"kr": "lstn_stcn", "us": "shar"}
QUOTE_PRICE = {"kr": "stck_prpr", "us": "last"}


def _csv_files(spark: SparkSession, paths: list[str]) -> DataFrame | None:
    # 파일마다 이름(월·날짜)이 달라 경로를 그대로 다 읽는다. 원천이 아직 없으면(수집 전) None
    return spark.read.option("header", True).csv(paths).withColumn("_path", F.input_file_name()) if paths else None


def share_count(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    """상장주식수 관측치(명세서 2.2). 시가총액 계산(fundamentals.py)의 기준점이 된다."""
    parts = []
    if market == "kr":
        # 월 파일은 그 달이 끝날 때까지 날마다 다시 받아 올라오므로 파일마다 가장 최근 dt 사본만 읽는다
        fsc = _csv_files(spark, _latest_files(spark, f"{raw_root}/kr/fsc_stock", "*.csv*"))
        if fsc is not None:
            parts.append(fsc.select(
                F.col("srtnCd").alias("symbol"), F.to_date("basDt", "yyyyMMdd").alias("date"),
                F.col("lstgStCnt").cast("double").alias("shares"),
                # 명세서 2.2: 그날의 실제 주식수 × 실제 종가라 수정주가와 섞지 않고 그대로 쓴다
                F.col("mrktTotAmt").cast("double").alias("market_cap"), F.lit("fsc").alias("source"),
            ))
    quote = _csv_files(spark, _latest_files(spark, f"{raw_root}/{market}/kis_quote", "quote_*.csv"))
    if quote is not None:
        file_day = F.to_date(F.regexp_extract("_path", r"quote_(\d{8})", 1), "yyyyMMdd")
        # 가격이 속한 거래일(kis_quotes.session_day). 모든 스냅샷 파일에 이 열이 있다고 전제한다: 여러 파일을 함께 읽으면
        # 한 파일의 헤더가 전체 열을 정해, 열이 없는 옛 파일이 섞이면 새 파일의 날짜까지 조용히 어긋나기 때문이다.
        # 값이 빈 행(장중에 받은 옛 국내 스냅샷)만 파일 이름(받은 한국 날짜)을 쓴다
        day = F.coalesce(F.to_date("session_date"), file_day)
        price = F.col(QUOTE_PRICE[market]).cast("double")
        parts.append(quote.select(
            "symbol", day.alias("date"),
            F.col(QUOTE_SHARES[market]).cast("double").alias("shares"),
            # 그날의 실제 종가로 실제 시가총액을 만든다: 스냅샷 뒤 분할로 일봉이 다시 수정돼도 기준점이 흔들리지 않는다.
            # 가격 0(거래정지 종목에 오는 값)은 시가총액 0 기준점이 되어 PER을 0으로 만들므로 비운다
            F.when(price > 0, F.col(QUOTE_SHARES[market]).cast("double") * price).alias("market_cap"),
            F.lit("kis_quote").alias("source"),
        ))
    if market == "us":
        facts = _raw_csv(spark, raw_root, "us", "sec", "facts_major.csv").where(
            (F.col("taxonomy") == "dei") & (F.col("concept") == "EntityCommonStockSharesOutstanding")
            & (F.col("unit") == "shares")
        )
        w = Window.partitionBy("cik", "end").orderBy(F.col("filed").desc(), F.col("dt").desc())
        dei = facts.withColumn("_rn", F.row_number().over(w)).where("_rn = 1")
        uni = _universe_us(spark, raw_root)
        # dei는 회사 전체 주식수라 티커가 둘 이상인 CIK(BRK.A·BRK.B)는 클래스별로 나눌 수 없어 쓰지 않는다(KIS 스냅샷만 쓴다)
        single = uni.groupBy("cik").count().where("count = 1").select("cik")
        parts.append(dei.join(single, "cik").join(uni, "cik").select(
            "symbol", F.to_date("end").alias("date"), F.col("val").cast("double").alias("shares"),
            F.lit(None).cast("double").alias("market_cap"), F.lit("dei").alias("source"),
        ))
    if not parts:
        return spark.createDataFrame([], "market string, symbol string, date date, shares double, "
                                         "market_cap double, source string")
    df = reduce(DataFrame.unionByName, parts)
    # 값이 비거나 0인 행(우선주·SPAC 등 KIS no_shares)은 시가총액을 만들 수 없다
    return df.where(F.col("shares") > 0).select(F.lit(market).alias("market"), *SHARE_COLS[1:])


def financial_q(spark: SparkSession, raw_root: str, market: str) -> DataFrame:
    """손익 세 계정은 분기(3개월) 값, 재무상태표 세 계정은 분기 말 잔액."""
    long = _financial_kr(spark, raw_root) if market == "kr" else _financial_us(spark, raw_root)
    wide = long.groupBy("symbol", "period_end").pivot("metric", FIN_COLS).agg(F.first("value"))
    return wide.select(F.lit(market).alias("market"), "symbol", "period_end", *FIN_COLS)


TABLES: dict[str, Callable[[SparkSession, str, str], DataFrame]] = {
    "instrument": instrument,
    "price_daily": price_daily,
    "macro_daily": macro_daily,
    "financial_q": financial_q,
    "financial_fy": financial_fy,
    "share_count": share_count,
    "event": event,
    "disclosure": disclosure,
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
