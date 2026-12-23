"""silver → gold/fundamentals (명세서 2.5). PER·PBR과 그 백분위, 영업이익 증가율, 200일선 이격.

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/fundamentals.py [--market kr] [--as-of YYYY-MM-DD]

계산 함수는 순수 함수로 두고 main만 읽고 쓴다. {GOLD}/fundamentals/as_of={as_of}/market={market}/ 에 그날 한 벌을 덮어쓴다.
"""
from datetime import date

import argparse
import math

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from features import market_as_of
from risk_score import STALE_MONTHS, pct
from silver import MARKETS

KEY = ["market", "symbol"]
OUT_COLS = ["market", "symbol", "as_of", "per", "pbr", "per_sector_pct", "per_5y_pct", "pbr_sector_pct", "pbr_5y_pct",
            "op_income_yoy", "ma200_gap", "ma200_days"]
YEARS = 5
# 업종 안 위치는 값이 있는 종목이 이보다 적으면 내지 않는다. 두세 종목 사이의 백분위는 위치라고 읽기 어렵다
MIN_PEERS = 5
# 5년 안 위치는 값이 있는 월말 표본이 이보다 적으면(상장 2년 미만, 적자가 길었던 회사) 내지 않는다
MIN_SAMPLES = 24
MA_DAYS = 200
# TTM의 첫째·넷째 분기 끝 날짜 차이(약 9개월). 분기가 빠져 1년에 걸치면 연간 이익이 아니다.
# 하한은 12·12·12·16주로 나누는 회사(PEP)의 16주 4분기가 첫 분기일 때(36주 = 252일)도 받게 잡는다
TTM_SPAN_DAYS = (245, 290)
# 1년 전 같은 분기: 끝 날짜가 이만큼 앞선 분기(결산일이 며칠씩 달라지는 회사가 있다)
YOY_DAYS = (350, 380)
# 분할 감지: 이웃한 두 주식수의 비율이 정수 n(≥2)에서 n의 5% 안이면 n:1 분할로 본다(명세서 2.5)
SPLIT_TOLERANCE = 0.05
# 마지막 종가가 이보다 오래되면 가격 지표를 비운다. 상세 API가 종가를 내는 365일과 같게 둔다(명세서 4.3)
PRICE_STALE_DAYS = 365
# 하루 종가가 이 배수 넘게 오르내리면 수정주가에 빠진 분할로 본다(명세서 2.5)
JUMP_RATIO = 3
# 같은 날 기준점이 둘이면 실제 시가총액을 매일 주는 fsc를 먼저 쓴다(결과가 실행마다 달라지지 않게)
SOURCE_RANK = {"fsc": 0, "kis_quote": 1, "dei": 2}


def sample_dates(prices: DataFrame, as_of: str) -> list[str]:
    """as_of 전 60개월의 각 월 마지막 거래일과 as_of. 5년 내 백분위의 표본이다."""
    end = date.fromisoformat(as_of)
    first_month = (end.year - YEARS) * 12 + end.month - 1  # as_of 달의 60개월 전 달(0부터 센 달 번호)
    rows = prices.where((F.col("volume") > 0) & (F.col("date") <= F.lit(end))).select("date").distinct().collect()
    last_of_month: dict[int, date] = {}
    for (d,) in rows:
        m = d.year * 12 + d.month - 1
        if first_month <= m < end.year * 12 + end.month - 1:
            last_of_month[m] = max(d, last_of_month.get(m, d))
    return [d.isoformat() for d in sorted(last_of_month.values())] + [as_of]


def split_adjusted(shares: DataFrame) -> DataFrame:
    """주식수를 현재 단위로 바꾼다. 3:2처럼 정수가 아닌 분할은 증자와 구별할 수 없어 보정하지 않는다."""
    w = Window.partitionBy(*KEY).orderBy("date", "source")
    r = F.col("shares") / F.lag("shares").over(w)
    n, m = F.round(r), F.round(1 / r)
    factor = (
        F.when((n >= 2) & (F.abs(r - n) <= SPLIT_TOLERANCE * n), n)
        .when((m >= 2) & (F.abs(1 / r - m) <= SPLIT_TOLERANCE * m), 1 / m)
        .otherwise(F.lit(1.0))
    )
    later = Window.partitionBy(*KEY).orderBy("date", "source").rowsBetween(1, Window.unboundedFollowing)
    # 각 관측치에 그 뒤에 일어난 분할 배수를 모두 곱한다. 곱을 로그 합으로 바꿔 창 함수로 더한다
    return (
        shares.withColumn("_lf", F.log(F.coalesce(factor, F.lit(1.0))))
        .withColumn("_lf", F.coalesce(F.sum("_lf").over(later), F.lit(0.0)))
        .withColumn("shares", F.col("shares") * F.exp("_lf"))
        .drop("_lf")
    )


def _with_close(points: DataFrame, prices: DataFrame) -> DataFrame:
    """points(symbol, date, …)에 그날 이전 마지막 종가 close와 그 날짜 close_date를 붙인다(같은 날 종가 포함)."""
    cols = points.columns
    p = prices.select("symbol", "date", F.col("close").alias("_c"), F.col("date").alias("_cd"), F.lit(0).alias("_k"))
    # 종목마다 날짜순 한 줄로 세우고 앞의 마지막 종가를 끌어온다. 범위 조인보다 행 수가 훨씬 적다
    timeline = points.withColumn("_k", F.lit(1)).unionByName(p, allowMissingColumns=True)
    w = Window.partitionBy("symbol").orderBy("date", "_k").rowsBetween(Window.unboundedPreceding, 0)
    return (
        timeline.withColumn("close", F.last("_c", ignorenulls=True).over(w))
        .withColumn("close_date", F.last("_cd", ignorenulls=True).over(w))
        .where(F.col("_k") == 1)
        .select(*cols, "close", "close_date")
    )


def anchors(shares: DataFrame, prices: DataFrame, market: str) -> DataFrame:
    """시가총액 기준점 (symbol, date, cap). fsc·KIS 스냅샷은 실제 시가총액 그대로, dei는 주식수 × 그날 수정종가 × 단위 비율."""
    if market == "us":
        shares = split_adjusted(shares)
    rank = F.coalesce(*[F.when(F.col("source") == k, F.lit(v)) for k, v in SOURCE_RANK.items()], F.lit(len(SOURCE_RANK)))
    shares = shares.withColumn("_r", F.row_number().over(Window.partitionBy("symbol", "date").orderBy(rank))).where("_r = 1")
    # 시가총액 0(거래정지 등)은 값이 없는 것으로 본다. 그대로 쓰면 PER이 0이 되고 단위 비율까지 0이 된다
    shares = shares.withColumn("market_cap", F.when(F.col("market_cap") > 0, F.col("market_cap")))
    out = _with_close(shares.select("symbol", "date", "shares", "market_cap"), prices.where(F.col("close").isNotNull()))
    # 주식수는 마지막 관측 단위로 맞춰져 있는데 수정종가는 마지막 일봉 재수집 단위다. 그사이 분할이 끼면 둘이 어긋나므로
    # 실제 시가총액이 있는 가장 최근 관측의 '실제 ÷ (주식수 × 수정종가)'를 곱해 수정종가를 그날 단위로 되돌린다
    latest = Window.partitionBy("symbol").orderBy(F.col("date").desc())
    unit = (
        out.where(F.col("market_cap").isNotNull() & (F.col("close") > 0))
        .withColumn("_rn", F.row_number().over(latest)).where("_rn = 1")
        .select("symbol", (F.col("market_cap") / (F.col("shares") * F.col("close"))).alias("_unit"))
    )
    return out.join(unit, "symbol", "left").select(
        "symbol", "date",
        F.coalesce(F.col("market_cap"), F.col("shares") * F.col("close") * F.coalesce("_unit", F.lit(1.0))).alias("cap"),
    ).where(F.col("cap").isNotNull())


def market_caps(anchors: DataFrame, prices: DataFrame, instrument: DataFrame, dates: list[str]) -> DataFrame:
    """날짜별 종목 시가총액 cap과 같은 발행사 합 issuer_cap(명세서 2.5).

    d의 시가총액 = 기준점 시가총액 × close(d) / close(기준점). KIS 일봉이 수정주가라 분할이 끼어도 비율은 맞는다.
    기준점은 d 이전 가장 가까운 것, 없으면 d 이후 가장 가까운 것. 둘 다 d와의 사이에 가격 점프가 있으면 비운다.
    """
    prices = prices.where(F.col("close").isNotNull())
    # KIS 수정주가가 일부 역분할을 반영하지 않아 하루 3배 넘게 뛰는 자리가 있다(JMC-54).
    # 그 날을 건너면 종가 비율 역산이 틀리므로, 점프 누적 횟수 _j가 같은 구간의 기준점만 쓴다
    by_date = Window.partitionBy("symbol").orderBy("date")
    jump = F.abs(F.log(F.col("close") / F.lag("close").over(by_date))) >= math.log(JUMP_RATIO)
    seg = prices.select("symbol", F.col("date").alias("close_date"), F.when(jump, 1).otherwise(0).alias("_j"))
    seg = seg.withColumn("_j", F.sum("_j").over(Window.partitionBy("symbol").orderBy("close_date")))
    # 기준점마다 '시가총액 ÷ 그날 종가'(가격 1당 시가총액)를 구해 두면 d에서는 close(d)만 곱하면 된다
    k = _with_close(anchors, prices).join(seg, ["symbol", "close_date"], "left").select(
        "symbol", "date", (F.col("cap") / F.col("close")).alias("_k"), F.col("_j").alias("_kj"))
    days = instrument.sparkSession.createDataFrame([(date.fromisoformat(d),) for d in dates], "date date")
    samples = _with_close(instrument.select("symbol").distinct().crossJoin(days), prices).join(
        seg, ["symbol", "close_date"], "left")
    timeline = samples.withColumn("_s", F.lit(1)).unionByName(k.withColumn("_s", F.lit(0)), allowMissingColumns=True)
    order = Window.partitionBy("symbol").orderBy("date", "_s")
    prev, nxt = order.rowsBetween(Window.unboundedPreceding, 0), order.rowsBetween(0, Window.unboundedFollowing)
    before = F.when(F.last("_kj", ignorenulls=True).over(prev) == F.col("_j"), F.last("_k", ignorenulls=True).over(prev))
    after = F.when(F.first("_kj", ignorenulls=True).over(nxt) == F.col("_j"), F.first("_k", ignorenulls=True).over(nxt))
    caps = (
        timeline.withColumn("cap", F.when(
            F.col("close_date") >= F.date_sub("date", PRICE_STALE_DAYS), F.coalesce(before, after) * F.col("close")))
        .where(F.col("_s") == 1)
        .select("symbol", "date", "cap")
    )
    # 재무는 회사 전체 값이라 PER·PBR에는 같은 발행사 상장 종목의 시가총액 합을 쓴다(GOOG·GOOGL, BRK.A·BRK.B)
    # 형제 종목 하나라도 시가총액을 모르면 합을 작게 잡지 않고 비운다
    group = Window.partitionBy("market", F.coalesce(F.col("issuer_id"), F.col("symbol")), "date")
    return (
        instrument.select(*KEY, "issuer_id").join(caps, "symbol")
        .withColumn("issuer_cap", F.when(F.count("cap").over(group) == F.count("*").over(group), F.sum("cap").over(group)))
        .select(*KEY, "date", "cap", "issuer_cap")
    )


def financial_values(fin: DataFrame, dates: list[str]) -> DataFrame:
    """날짜별 TTM 순이익, 최근 분기 자본, 영업이익 전년 동기 대비 증가율(명세서 2.5)."""
    days = fin.sparkSession.createDataFrame([(date.fromisoformat(d),) for d in dates], "date date")
    # 명세서 3.2와 같이 가장 최근 분기가 18개월보다 오래되면 재무가 없는 것으로 본다. 1년 전 분기까지 볼 수 있게 1년 더 읽는다
    f = fin.crossJoin(days).where(
        (F.col("period_end") <= F.col("date")) & (F.col("period_end") >= F.add_months("date", -(STALE_MONTHS + 13)))
    )
    group = Window.partitionBy(*KEY, "date")
    f = (
        f.withColumn("_rn", F.row_number().over(group.orderBy(F.col("period_end").desc())))
        .withColumn("_q1", F.max("period_end").over(group))
        .where(F.col("_q1") >= F.add_months("date", -STALE_MONTHS))
    )
    last4 = F.col("_rn") <= 4
    span = F.datediff(F.max(F.when(last4, F.col("period_end"))), F.min(F.when(last4, F.col("period_end"))))
    ni_n = F.count(F.when(last4, F.col("net_income")))
    prev_op = F.max(F.when(F.datediff("_q1", "period_end").between(*YOY_DAYS), F.col("op_income")))
    op = F.max(F.when(F.col("_rn") == 1, F.col("op_income")))
    return f.groupBy(*KEY, "date").agg(
        F.when((ni_n == 4) & span.between(*TTM_SPAN_DAYS), F.sum(F.when(last4, F.col("net_income")))).alias("ni_ttm"),
        F.max(F.when(F.col("_rn") == 1, F.col("equity"))).alias("equity"),
        # 적자 분기를 기준으로 한 증가율은 부호가 뒤집혀 읽히므로 1년 전이 0 이하이면 비운다
        F.when(prev_op > 0, op / prev_op - 1).alias("op_income_yoy"),
    )


def valuations(caps: DataFrame, fin_vals: DataFrame) -> DataFrame:
    """PER = 발행사 시가총액 ÷ TTM 순이익, PBR = 발행사 시가총액 ÷ 최근 분기 자본. 0 이하 분모는 비운다(명세서 4.2)."""
    df = caps.join(fin_vals, [*KEY, "date"], "left")
    return df.select(
        *KEY, "date",
        F.when(F.col("ni_ttm") > 0, F.col("issuer_cap") / F.col("ni_ttm")).alias("per"),
        F.when(F.col("equity") > 0, F.col("issuer_cap") / F.col("equity")).alias("pbr"),
    )


def percentiles(vals: DataFrame, instrument: DataFrame, as_of: str) -> DataFrame:
    """as_of의 PER·PBR과 업종 안·5년 안 백분위(명세서 3.2의 식)."""
    d = F.lit(date.fromisoformat(as_of))
    issuer = F.coalesce(F.col("issuer_id"), F.col("symbol")).alias("_issuer")
    df = vals.join(instrument.select(*KEY, "sector", issuer), KEY, "left")
    today = df.where(F.col("date") == d)
    # 한 회사의 클래스주(GOOG·GOOGL)는 발행사 시가총액이라 PER·PBR이 같다. 업종 안 위치에서 두 번 세지 않게 한 표만 남긴다
    sector = (today.withColumn("_r", F.row_number().over(Window.partitionBy("market", "_issuer").orderBy("symbol")))
              .where("_r = 1"))
    own = Window.partitionBy(*KEY)
    for c in ["per", "pbr"]:
        peers = F.count(c).over(Window.partitionBy("market", "sector"))
        sector = sector.withColumn(
            f"{c}_sector_pct",
            F.when(F.col("sector").isNotNull() & (peers >= MIN_PEERS), pct(F.col(c), "market", "sector")),
        )
        df = df.withColumn(f"{c}_5y_pct", F.when(F.count(c).over(own) >= MIN_SAMPLES, pct(F.col(c), *KEY)))
    five = df.where(F.col("date") == d).select(*KEY, "per_5y_pct", "pbr_5y_pct")
    sector = today.select(*KEY, "_issuer", "per", "pbr").join(
        sector.select("market", "_issuer", "per_sector_pct", "pbr_sector_pct"), ["market", "_issuer"], "left")
    return sector.select(*KEY, "per", "pbr", "per_sector_pct", "pbr_sector_pct").join(five, KEY, "left")


def trend(prices: DataFrame, as_of: str) -> DataFrame:
    """as_of의 200일선 이격과, 지금과 같은 쪽에 연속으로 있던 행 수(오늘 포함). 일봉 행 기준이다."""
    p = prices.where((F.col("date") <= F.lit(date.fromisoformat(as_of))) & F.col("close").isNotNull())
    frame = Window.partitionBy(*KEY).orderBy("date").rowsBetween(-(MA_DAYS - 1), 0)
    latest = Window.partitionBy(*KEY).orderBy(F.col("date").desc())
    p = (
        p.withColumn("_ma", F.avg("close").over(frame))
        .withColumn("_n", F.count("close").over(frame))
        .withColumn("_above", F.col("close") >= F.col("_ma"))
        .withColumn("_rn", F.row_number().over(latest))
        .withColumn("_now", F.first("_above").over(latest))
    )
    full = F.col("_n") >= MA_DAYS
    # 200일선이 없는 행이나 반대쪽으로 넘어간 행에서 연속이 끊긴다
    broken = F.min(F.when(~full | (F.col("_above") != F.col("_now")), F.col("_rn")))
    agg = p.groupBy(*KEY).agg(
        F.max(F.when((F.col("_rn") == 1) & full & (F.col("date") >= F.date_sub(F.lit(date.fromisoformat(as_of)), PRICE_STALE_DAYS)),
                     F.col("close") / F.col("_ma") - 1)).alias("ma200_gap"),
        (F.coalesce(broken, F.max("_rn") + 1) - 1).alias("_days"),
    )
    return agg.select(*KEY, "ma200_gap", F.when(F.col("ma200_gap").isNotNull(), F.col("_days")).cast("int").alias("ma200_days"))


def build(instrument: DataFrame, prices: DataFrame, fin: DataFrame, shares: DataFrame, as_of: str,
          market: str) -> DataFrame:
    """유니버스 전 종목 한 행씩. ETF는 재무가 없어 PER·PBR이 비고 200일선만 있다."""
    dates = sample_dates(prices, as_of)
    caps = market_caps(anchors(shares, prices, market), prices, instrument, dates)
    fin_vals = financial_values(fin, dates)
    d = F.lit(date.fromisoformat(as_of))
    yoy = fin_vals.where(F.col("date") == d).select(*KEY, "op_income_yoy")
    return (
        instrument.select(*KEY)
        .join(percentiles(valuations(caps, fin_vals), instrument, as_of), KEY, "left")
        .join(yoy, KEY, "left")
        .join(trend(prices, as_of), KEY, "left")
        .withColumn("as_of", d)
        .select(*OUT_COLS)
    )


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from common import GOLD, SILVER, get_spark

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of")
    args = p.parse_args()

    spark = get_spark("fundamentals")
    for market in [args.market] if args.market else MARKETS:
        def silver(table: str) -> DataFrame:
            return spark.read.parquet(f"{SILVER}/{table}/market={market}")

        prices = silver("price_daily")
        as_of = args.as_of or market_as_of(prices)
        out = build(silver("instrument"), prices, silver("financial_q"), silver("share_count"), as_of, market)
        path = f"{GOLD}/fundamentals/as_of={as_of}/market={market}"
        out.write.mode("overwrite").parquet(path)
        w = spark.read.parquet(path)
        print(f"fundamentals market={market} as_of={as_of} rows={w.count()} per={w.where('per IS NOT NULL').count()} "
              f"pbr={w.where('pbr IS NOT NULL').count()} per_5y={w.where('per_5y_pct IS NOT NULL').count()} "
              f"ma200={w.where('ma200_gap IS NOT NULL').count()}")
    spark.stop()


if __name__ == "__main__":
    main()
