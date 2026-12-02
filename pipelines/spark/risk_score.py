"""silver·gold → gold/risk_score (명세서 3.2).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/risk_score.py [--market kr] [--as-of YYYY-MM-DD]

갈래별 원값을 만드는 함수와 백분위·총점을 매기는 함수는 순수 함수로 두고, main만 읽고 쓴다.
{GOLD}/risk_score/as_of={as_of}/market={market}/ 에 그날 한 벌을 덮어쓴다.
"""
import argparse

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from features import MIN_TRADING_DAYS, market_as_of
from silver import MARKETS

METHOD = "pct4+dil@2"
# 명세서 3.2: 희석성 공시 페널티(최근 365일 0건, 1건, 2건 이상). 값은 model/dilution/RESULT.md에서 앞 기간(2017~2021)으로 정했다.
# 시장을 빼면 그 시장은 페널티 없이(s_event 빈 값) 돈다
DILUTION_PENALTY = {"kr": (0.0, 7.4, 17.3), "us": (0.0, 10.5, 11.8)}
DILUTION_DAYS = 365
OUT_COLS = ["market", "symbol", "as_of", "total", "grade", "s_vol", "s_drawdown", "s_liquidity", "s_financial",
            "s_event", "new_listing", "insufficient", "suspended", "method"]
KEY = ["market", "symbol"]
NEW_LISTING_DAYS = 252
FINANCIAL_SECTOR = "금융"
DRAWDOWN_DAYS = 252
LIQUIDITY_DAYS = 60
# 명세서 3.2: 가장 최근 분기가 이보다 오래되면 재무 자료가 없는 것으로 본다
STALE_MONTHS = 18


def price_values(prices: DataFrame, as_of: str) -> DataFrame:
    d = F.to_date(F.lit(as_of))
    p = prices.where((F.col("date") <= d) & F.col("close").isNotNull())
    latest_first = Window.partitionBy(*KEY).orderBy(F.col("date").desc())
    # 유동성 창은 거래량 0인 행도 센다: 거래대금 0은 유동성이 없는 날로 들어가야 한다
    liquidity = p.withColumn("rn", F.row_number().over(latest_first)).where(F.col("rn") <= LIQUIDITY_DAYS).groupBy(*KEY).agg(
        # 명세서 3.2: ln이 아니라 ln(1 + x)다. ln(0)은 null이라 거래대금이 0인(가장 위험한) 종목이 갈래에서 빠진다.
        # 백분위는 순위만 쓰므로 둘의 결과는 같다
        F.log1p(F.avg("value")).alias("liquidity"),
    )
    # 명세서 3.2: 하락 창은 유효 거래일로 센다. 행 기준이면 장기 정지 종목의 창이 같은 종가의 거래량 0 행으로 채워져 낙폭이 0이 됐다
    traded = p.where(F.col("volume") > 0).withColumn("rn", F.row_number().over(latest_first)).where(
        F.col("rn") <= DRAWDOWN_DAYS
    )
    peak = F.max("close").over(Window.partitionBy(*KEY).orderBy("date").rowsBetween(Window.unboundedPreceding, 0))
    drawdown = traded.withColumn("dd", 1 - F.col("close") / peak).groupBy(*KEY).agg(F.max("dd").alias("drawdown"))
    # 명세서 3.2: 플래그의 거래일은 피처(features.py)와 같은 유효 거래일로 센다
    stats = p.groupBy(*KEY).agg(
        F.count(F.when(F.col("volume") > 0, 1)).alias("n_days"),
        F.max(F.when(F.col("volume") > 0, F.col("date"))).alias("last_traded"),
    )
    return stats.join(liquidity, KEY).join(drawdown, KEY, "left").select(
        *KEY, "n_days", "drawdown", "liquidity",
        # 명세서 3.2: as_of에 거래량이 있는 일봉이 없으면 거래정지 중으로 본다
        F.coalesce(F.col("last_traded") < d, F.lit(True)).alias("suspended"),
    )


def financial_values(fin: DataFrame, as_of: str) -> DataFrame:
    f = fin.where(F.col("period_end") <= F.to_date(F.lit(as_of))).withColumn(
        "rn", F.row_number().over(Window.partitionBy(*KEY).orderBy(F.col("period_end").desc()))
    )
    # 영업이익이 비어 있는 분기도 연속 적자를 끊는다(적자인지 모르는 분기를 적자로 세지 않는다)
    streak = f.groupBy(*KEY).agg(
        (F.coalesce(F.min(F.when(~F.coalesce(F.col("op_income") < 0, F.lit(False)), F.col("rn"))), F.count("*") + 1) - 1)
        .alias("streak")
    )
    latest = f.where(F.col("rn") == 1).where(
        F.col("period_end") >= F.add_months(F.to_date(F.lit(as_of)), -STALE_MONTHS)
    )
    return latest.join(streak, KEY).select(
        *KEY,
        F.when(F.col("equity") > 0, F.col("liabilities") / F.col("equity")).alias("debt_ratio"),
        F.coalesce(F.col("equity") <= 0, F.lit(False)).alias("equity_nonpos"),
        F.when(F.col("op_income").isNotNull(), F.col("streak")).cast("int").alias("loss_quarters"),
    )


def event_counts(events: DataFrame, as_of: str) -> DataFrame:
    """as_of까지 최근 365일 희석성 공시 건수. 공시가 없는 종목은 행이 없다."""
    d = F.to_date(F.lit(as_of))
    e = events.where(
        (F.col("event_type") == "dilution") & (F.col("filed_at") > F.date_sub(d, DILUTION_DAYS)) & (F.col("filed_at") <= d)
    )
    # 미국 공시 하나가 dilution으로 묶이는 유형을 둘 가질 수 있어 행이 아니라 공시 건수를 센다
    return e.groupBy(*KEY).agg(F.countDistinct("source_id").alias("dilution_365"))


def penalty_of(market: Column, n: Column) -> Column:
    expr = None
    for m, (p0, p1, p2) in DILUTION_PENALTY.items():
        value = F.when(n >= 2, p2).when(n == 1, p1).otherwise(p0)
        expr = F.when(market == m, value) if expr is None else expr.when(market == m, value)
    return F.lit(None).cast("double") if expr is None else expr.cast("double")


def pct(raw: Column, *groups: str, average: bool = False) -> Column:
    """average=True면 동점에 최소 순위 대신 평균 순위를 준다."""
    # rank()는 null을 앞에 세워 순위를 밀어내므로 null을 다른 창으로 떼어 낸다
    rank = F.rank().over(Window.partitionBy(*groups, raw.isNull()).orderBy(raw))
    if average:
        rank = rank + (F.count(F.lit(1)).over(Window.partitionBy(*groups, raw)) - 1) / 2
    n = F.count(raw).over(Window.partitionBy(*groups))
    return F.when(raw.isNotNull(), F.when(n > 1, (rank - 1) / (n - 1) * 100).otherwise(F.lit(0.0)))


def grade_of(total: Column) -> Column:
    # 등급 경계는 위 등급으로 올린다(20.0 → 2). 갈래 평균의 부동소수 오차로 40이 39.999…가 되어 내려가지 않게 반올림한다
    g = F.least(F.lit(5), F.floor(F.round(total, 6) / 20) + 1)
    return F.when(total.isNotNull(), g).cast("int")


def _mean(cols: list[Column]) -> Column:
    n = sum(F.when(c.isNotNull(), 1).otherwise(0) for c in cols)
    return F.when(n > 0, sum(F.coalesce(c, F.lit(0.0)) for c in cols) / n)


def score(instrument: DataFrame, price_vals: DataFrame, fin_vals: DataFrame, vol: DataFrame | None,
          as_of: str, dilution: DataFrame | None = None) -> DataFrame:
    """dilution(event_counts 결과)이 None이면 페널티 없이 네 갈래 평균만 낸다(model/dilution 검증이 이 값을 쓴다)."""
    # 명세서 3.2: 대상은 현재 유니버스 전부. instrument에 없는 일봉(상장폐지 종목의 옛 파일)은 left 조인으로 빠진다
    df = instrument.select(*KEY, "sector", "is_etf").join(price_vals, KEY, "left").join(fin_vals, KEY, "left")
    if dilution is not None:
        df = df.join(dilution.select(*KEY, "dilution_365"), KEY, "left")
    if vol is None:
        # A2(vol_forecast)보다 먼저 병합돼도 돌게 가격 변동 갈래만 비운다
        df = df.withColumn("sigma_ann", F.lit(None).cast("double"))
    else:
        df = df.join(vol.select(*KEY, "sigma_ann"), KEY, "left")

    # 일봉이 하나도 없는 종목(수집 실패)도 insufficient로 둔다. 두 플래그는 DB에서 NOT NULL이다
    n_days = F.coalesce(F.col("n_days"), F.lit(0))
    df = (
        df.withColumn("insufficient", n_days < MIN_TRADING_DAYS)
        .withColumn("new_listing", n_days < NEW_LISTING_DAYS)
        # 일봉이 없는 종목도 as_of에 거래가 없으니 정지로 둔다(insufficient라 점수는 어차피 비어 있다)
        .withColumn("suspended", F.coalesce(F.col("suspended"), F.lit(True)))
    )
    ok = ~F.col("insufficient")
    stock = ok & ~F.coalesce(F.col("is_etf"), F.lit(False))
    # insufficient 종목의 원값을 지워야 N에서 빠진다. ETF는 재무 순위에 들지 않는다
    df = (
        df.withColumn("is_fin", F.coalesce(F.col("sector") == FINANCIAL_SECTOR, F.lit(False)))
        .withColumn("s_vol", pct(F.when(ok, F.col("sigma_ann")), "market"))
        .withColumn("s_drawdown", pct(F.when(ok, F.col("drawdown")), "market"))
        # 유동성은 낮을수록 위험이라 부호를 뒤집어 순위를 매긴다
        .withColumn("s_liquidity", pct(F.when(ok, -F.col("liquidity")), "market"))
        # 자본 0 이하는 가장 높은 부채비율로 순위에 넣어 다른 종목의 N에 들게 하고, 자기 점수는 100으로 덮는다
        .withColumn("_debt", pct(F.when(stock, F.when(F.col("equity_nonpos"), F.lit(float("inf")))
                                        .otherwise(F.col("debt_ratio"))), "market", "is_fin"))
        .withColumn("_debt", F.when(stock & F.col("equity_nonpos"), F.lit(100.0)).otherwise(F.col("_debt")))
        # 명세서 3.2: 흑자 기업이 모두 0분기로 동점이라 최소 순위면 0점에 몰려 재무 갈래가 아래로 쏠린다
        .withColumn("_loss", pct(F.when(stock, F.col("loss_quarters")), "market", "is_fin", average=True))
        .withColumn("s_financial", _mean([F.col("_debt"), F.col("_loss")]))
    )
    if dilution is None:
        df = df.withColumn("s_event", F.lit(None).cast("double"))
    else:
        # 공시가 없는 종목은 event_counts에 행이 없어 0건이다. ETF는 희석성 공시가 없어 페널티 대상이 아니다
        df = df.withColumn("s_event", F.when(stock, penalty_of(F.col("market"), F.coalesce(F.col("dilution_365"), F.lit(0)))))
    # 명세서 3.2: 미국은 가격 변동–하락 상관이 0.8을 넘지만 둘 다 남긴다(빼면 이후 낙폭 설명력이 떨어진다, model/branch_corr)
    mean = _mean([F.col(c) for c in ["s_vol", "s_drawdown", "s_liquidity", "s_financial"]])
    # 명세서 3.2: 페널티는 평균 갈래가 아니라 총점에 더하고 100에서 자른다. least는 null을 건너뛰므로 평균이 없으면 비운다
    total = F.when(mean.isNotNull(), F.least(F.lit(100.0), mean + F.coalesce(F.col("s_event"), F.lit(0.0))))
    return (
        df.withColumn("total", total)
        .withColumn("grade", grade_of(F.col("total")))
        .withColumn("as_of", F.to_date(F.lit(as_of)))
        .withColumn("method", F.lit(METHOD))
        .select(*OUT_COLS)
    )


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from common import GOLD, SILVER, get_spark
    from load_service_db import _gold_as_of

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of")
    args = p.parse_args()

    spark = get_spark("risk_score")
    for market in [args.market] if args.market else MARKETS:
        def silver(table: str) -> DataFrame:
            return spark.read.parquet(f"{SILVER}/{table}/market={market}")

        prices = silver("price_daily")
        as_of = args.as_of or market_as_of(prices)
        has_vol = _gold_as_of(spark, "vol_forecast", market, as_of) is not None
        if args.as_of and not has_vol:
            # 손으로 준 날짜에 그 시장 예측이 없으면(그 시장은 그날 장이 없었거나 predict 전) 가격 변동 갈래가 빈 점수를 남기지 않는다.
            # --market 없이 돌리면 다른 시장도 같은 날짜로 돌기 때문이다. 예측 없이 내는 대체 경로는 기본 as_of에만 남긴다
            print(f"risk_score market={market} as_of={as_of} skipped: no vol_forecast")
            continue
        vol = spark.read.parquet(f"{GOLD}/vol_forecast/as_of={as_of}/market={market}") if has_vol else None
        out = score(silver("instrument"), price_values(prices, as_of), financial_values(silver("financial_q"), as_of),
                    vol, as_of, event_counts(silver("event"), as_of))
        path = f"{GOLD}/risk_score/as_of={as_of}/market={market}"
        out.write.mode("overwrite").parquet(path)
        written = spark.read.parquet(path)
        grades = dict(sorted((r.grade or 0, r["count"]) for r in written.groupBy("grade").count().collect()))
        insufficient = written.where("insufficient").count()
        # 예측이 없는 종목(대개 거래정지)은 가격 변동 갈래 없이 총점을 받으므로 그 수를 남긴다
        no_vol = written.where("NOT insufficient AND s_vol IS NULL").count()
        suspended = written.where("NOT insufficient AND suspended").count()
        print(f"risk_score market={market} as_of={as_of} grades={grades} insufficient={insufficient} "
              f"vol={'yes' if has_vol else 'no'} no_vol={no_vol} suspended={suspended}")
    spark.stop()


if __name__ == "__main__":
    main()
