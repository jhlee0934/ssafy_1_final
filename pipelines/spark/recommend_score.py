"""silver → gold/recommend_score (설계 docs/superpowers/specs/2026-12-04-recommendation-score-design.md 6.2).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/recommend_score.py [--market kr] [--as-of YYYY-MM-DD]

추세·이평선, 모멘텀, 실적 세 갈래를 사분위수 표준점수로 0~100에 놓고 균등 평균한다. 계산 함수는 날짜 목록을 받아
일일 배치(날짜 하나)와 발표용 백테스트(model/recommend_backtest, 월말 여럿)가 같은 함수를 쓴다.
{GOLD}/recommend_score/as_of={as_of}/market={market}/ 에 그날 한 벌을 덮어쓴다.
"""
import argparse
from datetime import date

import pandas as pd
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from scipy.stats import norm

from features import MIN_TRADING_DAYS, market_as_of
from fundamentals import TTM_SPAN_DAYS, YOY_DAYS
from risk_score import STALE_MONTHS
from silver import MARKETS

PRICE_OUT = ["market", "symbol", "as_of", "n_days", "gap20", "gap60", "slope60", "momentum", "value60", "ema",
             "aligned", "breakout", "breakdown"]
PRICE_SCHEMA = ("market string, symbol string, as_of date, n_days int, gap20 double, gap60 double, slope60 double, "
                "momentum double, value60 double, ema boolean, aligned boolean, breakout boolean, breakdown boolean")
MA_SHORT = 20
MA_LONG = 60
SLOPE_DAYS = 20
ALIGN = (5, 20, 60, 120)
# 12-1 모멘텀: 최근 1개월(21거래일)은 단기 반전이 섞여 빼고 그 앞 11개월 수익률을 본다(Jegadeesh·Titman)
MOM_SKIP = 21
MOM_DAYS = 252
# 설계 8절(정훈의 판단): 거래량이 평소보다 크게 늘면 단순 평균이 늦게 따라와 EMA로 판단한다
SURGE_RATIO = 1.5
SURGE_SHORT = 20
SURGE_LONG = 60
# 돌파·이탈은 '막 넘어선 상태'만 본다. 오래전에 넘어선 종목은 추세 점수가 이미 반영한다
CROSS_DAYS = 10
VALUE_DAYS = 60
KEY = ["market", "symbol"]
# 설계 6.7: silver 재무에는 공시일이 없어 백테스트는 분기 끝 + 90일부터 쓴다. 국내 법정 기한(분기 45일·사업보고서 90일)과
# 미국 10-Q·10-K 기한(40~90일)을 모두 덮는다. 매일 도는 서비스 배치는 그날까지 공시된 재무만 갖고 있어 0이다
BACKTEST_LAG_DAYS = 90
SUB_COLS = ["gap20", "gap60", "slope60", "momentum", "growth", "margin"]
METHOD = "rec3@1"
OUT_COLS = ["market", "symbol", "as_of", "total", "s_trend", "s_momentum", "s_earnings", "ema", "situations", "method"]
# value60은 백테스트(유동성 거르기)만 쓰고 gold에는 쓰지 않는다
BUILD_COLS = OUT_COLS + ["value60"]
BUILD_SCHEMA = ("market string, symbol string, as_of date, total double, s_trend double, s_momentum double, "
                "s_earnings double, ema boolean, situations string, method string, value60 double")
# 화면 문장은 설계 6.4의 목록에서 이 키로 찾는다. 순서가 situations 문자열의 순서다
SITUATIONS = ["ma_aligned", "ma_breakout", "ma_breakout_volume", "ma_breakdown", "momentum_12_1_high", "earnings_growth"]
MOMENTUM_HIGH = 80
# 실적 갈래가 빈 종목(금융업처럼 영업이익이 없거나 매출·1년 전 값이 없는 종목, 2026-12 미국은 57%)은 총점에서만
# 중앙값으로 둔다. 빼고 두 갈래로 평균하면 실적이 나쁜 종목보다 실적을 모르는 종목이 앞선다(2026-12 실제 데이터: 미국 상위 10개가 모두 실적 없음)
MISSING_EARNINGS = 50.0
GROWTH_HIGH = 70
# 일일 배치가 읽는 일봉 기간. 252거래일 모멘텀 창에 거래정지 여유를 더했다. EMA를 이 기간 처음부터 시작해도
# 380거래일쯤 지나면 시작값의 무게가 e^-12 아래라 전체 이력으로 계산한 값과 같다
PRICE_LOOKBACK_DAYS = 550


def _crossed(diff: pd.Series) -> tuple[pd.Series, pd.Series]:
    """(돌파, 이탈). diff = 종가 − 이평선. 이평선이 없는 날이 창에 끼면 rolling이 NaN을 내어 둘 다 False다."""
    prev = diff.shift(1)
    up = (diff > 0) & (prev.rolling(CROSS_DAYS).min() <= 0)
    down = (diff < 0) & (prev.rolling(CROSS_DAYS).max() >= 0)
    return up, down


def price_signals(pdf: pd.DataFrame, dates: list[date]) -> pd.DataFrame:
    """한 종목의 일봉에서 dates 가운데 유효 거래일인 날마다 가격 신호 한 행(PRICE_OUT)."""
    # 명세서 3.2와 같이 창은 유효 거래일로 센다. 거래정지 중 거래량 0 행이 끼면 같은 종가가 이평선을 끌어당긴다
    p = pdf[(pdf["volume"] > 0) & pdf["close"].notna()].sort_values("date").reset_index(drop=True)
    close, volume = p["close"].astype(float), p["volume"].astype(float)
    sma = {n: close.rolling(n).mean() for n in {*ALIGN, MA_SHORT, MA_LONG}}
    ema = {n: close.ewm(span=n, adjust=False, min_periods=n).mean() for n in (MA_SHORT, MA_LONG)}
    surge = volume.rolling(SURGE_SHORT).mean() >= SURGE_RATIO * volume.rolling(SURGE_LONG).mean()

    def pick(s: pd.Series, e: pd.Series) -> pd.Series:
        return e.where(surge, s)

    up_s, down_s = _crossed(close - sma[MA_LONG])
    up_e, down_e = _crossed(close - ema[MA_LONG])
    a = [sma[n] for n in ALIGN]
    out = pd.DataFrame({
        "market": p["market"], "symbol": p["symbol"], "as_of": p["date"],
        "n_days": pd.Series(range(1, len(p) + 1), dtype="int32"),
        "gap20": close / pick(sma[MA_SHORT], ema[MA_SHORT]) - 1,
        "gap60": close / pick(sma[MA_LONG], ema[MA_LONG]) - 1,
        "slope60": pick(sma[MA_LONG] / sma[MA_LONG].shift(SLOPE_DAYS), ema[MA_LONG] / ema[MA_LONG].shift(SLOPE_DAYS)) - 1,
        "momentum": close.shift(MOM_SKIP) / close.shift(MOM_DAYS) - 1,
        "value60": p["value"].astype(float).rolling(VALUE_DAYS).mean(),
        "ema": surge,
        "aligned": (a[0] > a[1]) & (a[1] > a[2]) & (a[2] > a[3]),
        "breakout": pick(up_s, up_e).astype(bool),
        "breakdown": pick(down_s, down_e).astype(bool),
    })
    return out[out["as_of"].isin(set(dates))][PRICE_OUT].reset_index(drop=True)


def price_values(prices: DataFrame, dates: list[str]) -> DataFrame:
    days = [date.fromisoformat(d) for d in dates]
    return (
        prices.select("market", "symbol", "date", "close", "volume", "value")
        .groupBy("market", "symbol")
        .applyInPandas(lambda pdf: price_signals(pdf, days), PRICE_SCHEMA)
    )


def ttm(fin: DataFrame) -> DataFrame:
    """분기마다 최근 4분기 영업이익·매출 합(op_ttm, rev_ttm)과 1년 전 분기의 op_ttm(op_ttm_prev)."""
    w = Window.partitionBy(*KEY).orderBy("period_end")
    last4 = w.rowsBetween(-3, 0)
    span = F.datediff("period_end", F.min("period_end").over(last4))
    # 분기가 빠지면 '4분기'가 1년을 넘겨 연간 값이 아니다. fundamentals의 TTM과 같은 기준으로 비운다
    full = (F.count("op_income").over(last4) == 4) & (F.count("revenue").over(last4) == 4) & span.between(*TTM_SPAN_DAYS)
    q = fin.select(*KEY, "period_end", "revenue", "op_income").select(
        *KEY, "period_end",
        F.when(full, F.sum("op_income").over(last4)).alias("op_ttm"),
        F.when(full, F.sum("revenue").over(last4)).alias("rev_ttm"),
    )
    # 결산일이 며칠씩 달라지는 회사가 있어 1년 전 분기를 날짜 범위로 찾는다
    year_ago = Window.partitionBy(*KEY).orderBy(F.datediff("period_end", F.lit("1970-01-01"))).rangeBetween(
        -YOY_DAYS[1], -YOY_DAYS[0])
    return q.withColumn("op_ttm_prev", F.last("op_ttm").over(year_ago))


def earnings_values(ttm_df: DataFrame, dates: list[str], lag_days: int = 0) -> DataFrame:
    """날짜마다 그날 쓸 수 있는 가장 최근 분기의 실적 값(growth, margin). 쓸 분기가 없는 종목은 행이 없다."""
    days = ttm_df.sparkSession.createDataFrame([(date.fromisoformat(d),) for d in dates], "as_of date")
    f = ttm_df.crossJoin(days).where(
        (F.date_add("period_end", lag_days) <= F.col("as_of"))
        # 명세서 3.2와 같이 가장 최근 분기가 18개월보다 오래되면 재무가 없는 것으로 본다
        & (F.col("period_end") >= F.add_months("as_of", -STALE_MONTHS))
    )
    latest = f.withColumn("_rn", F.row_number().over(Window.partitionBy(*KEY, "as_of").orderBy(F.col("period_end").desc())))
    rev = F.col("rev_ttm")
    # 설계 6.2: 증가율은 전년 이익이 0 근처이거나 적자면 뜻이 없어, 이익 차이를 매출로 나눈다(전년 적자여도 계산한다)
    return latest.where("_rn = 1").select(
        *KEY, "as_of",
        F.when(rev > 0, (F.col("op_ttm") - F.col("op_ttm_prev")) / rev).alias("growth"),
        F.when(rev > 0, F.col("op_ttm") / rev).alias("margin"),
    )


def robust_score(x: pd.Series, method: str = "iqr") -> pd.Series:
    """0~100 점수. iqr은 설계 6.2의 사분위수 표준점수, rank는 평균 순위 백분위(백테스트 비교용). NaN은 NaN으로 둔다."""
    x = x.astype(float)
    valid = x.dropna()
    if method == "iqr":
        q1, med, q3 = valid.quantile([0.25, 0.5, 0.75])
        iqr = q3 - q1
        # 설계 8절(정훈의 판단): 같은 값이 절반 넘게 몰려 IQR이 0이면 나눌 수 없어 그 갈래만 순위 백분위로 대신한다
        if iqr > 0:
            z = (x.clip(q1 - 1.5 * iqr, q3 + 1.5 * iqr) - med) / iqr
            return pd.Series(norm.cdf(z) * 100, index=x.index).where(x.notna())
    n = len(valid)
    if n <= 1:
        return pd.Series(50.0, index=x.index).where(x.notna())
    return (x.rank(method="average") - 1) / (n - 1) * 100


def _mean(df: pd.DataFrame) -> pd.Series:
    return df.mean(axis=1, skipna=True)


def _score_group(pdf: pd.DataFrame, method: str) -> pd.DataFrame:
    """한 시장·한 날짜의 종목들에 갈래 점수·총점·상황 키를 붙인다. 표준화 모집단은 이 묶음 전부다."""
    s = pd.DataFrame({c: robust_score(pdf[c], method) for c in SUB_COLS}, index=pdf.index)
    out = pdf.assign(
        s_trend=_mean(s[["gap20", "gap60", "slope60"]]),
        s_momentum=s["momentum"],
        s_earnings=_mean(s[["growth", "margin"]]),
    )
    branches = out[["s_trend", "s_momentum"]].assign(s_earnings=out["s_earnings"].fillna(MISSING_EARNINGS))
    # 가격 갈래가 빠지면(상장 1년 미만) 순위에 넣지 않는다
    out["total"] = _mean(branches).where(out["s_trend"].notna() & out["s_momentum"].notna())
    flags = pd.DataFrame({
        "ma_aligned": out["aligned"],
        "ma_breakout": out["breakout"] & ~out["ema"],
        "ma_breakout_volume": out["breakout"] & out["ema"],
        "ma_breakdown": out["breakdown"],
        "momentum_12_1_high": out["s_momentum"] >= MOMENTUM_HIGH,
        "earnings_growth": (out["growth"] > 0) & (s["growth"] >= GROWTH_HIGH),
    })[SITUATIONS]
    out["situations"] = [",".join(k for k, on in zip(SITUATIONS, row) if on) or None for row in flags.to_numpy()]
    out["method"] = METHOD
    return out[BUILD_COLS]


def build(instrument: DataFrame, prices: DataFrame, fin: DataFrame, dates: list[str], lag_days: int = 0,
          method: str = "iqr") -> DataFrame:
    """ETF가 아니고 유효 거래일이 MIN_TRADING_DAYS 이상인 종목의 날짜별 추천 점수(BUILD_COLS)."""
    # 설계 6.2: ETF는 실적 갈래가 없고 레버리지 ETF가 추세 상위를 채워 대상에서 뺀다
    stocks = instrument.where(~F.coalesce(F.col("is_etf"), F.lit(False))).select(*KEY)
    pv = price_values(prices.join(stocks, KEY, "left_semi"), dates).where(F.col("n_days") >= MIN_TRADING_DAYS)
    ev = earnings_values(ttm(fin.join(stocks, KEY, "left_semi")), dates, lag_days)
    df = pv.join(ev, [*KEY, "as_of"], "left")
    return df.groupBy("market", "as_of").applyInPandas(lambda g: _score_group(g, method), BUILD_SCHEMA)


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from common import GOLD, SILVER, get_spark

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of")
    args = p.parse_args()

    spark = get_spark("recommend_score")
    for market in [args.market] if args.market else MARKETS:
        def silver(table: str) -> DataFrame:
            return spark.read.parquet(f"{SILVER}/{table}/market={market}")

        prices = silver("price_daily")
        as_of = args.as_of or market_as_of(prices)
        recent = prices.where(F.col("date") > F.date_sub(F.lit(as_of).cast("date"), PRICE_LOOKBACK_DAYS))
        out = build(silver("instrument"), recent, silver("financial_q"), [as_of]).select(*OUT_COLS)
        rows = out.count()
        if rows == 0:
            # 손으로 준 날짜가 그 시장 휴장일이면 빈 파티션이 최신 as_of로 잡히지 않게 쓰지 않는다
            print(f"recommend_score market={market} as_of={as_of} skipped: no rows")
            continue
        path = f"{GOLD}/recommend_score/as_of={as_of}/market={market}"
        out.write.mode("overwrite").parquet(path)
        w = spark.read.parquet(path)
        print(f"recommend_score market={market} as_of={as_of} rows={rows} total={w.where('total IS NOT NULL').count()} "
              f"ema={w.where('ema').count()} situations={w.where('situations IS NOT NULL').count()}")
    spark.stop()


if __name__ == "__main__":
    main()
