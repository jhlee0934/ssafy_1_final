"""silver → gold/market_sentiment (설계 docs/superpowers/specs/2026-12-04-recommendation-score-design.md 6.5, 명세서 3.10).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/market_sentiment.py [--market kr] [--as-of YYYY-MM-DD]

CNN 공포·탐욕 지수의 구조를 따라 시장마다 지표 여섯(국내는 하이일드가 없어 다섯)을 최근 1년 백분위로 0~100에 놓고 평균한다.
시장 폭(신고가·신저가, 상승·하락 거래대금)만 Spark로 날짜별로 모으고, 나머지는 날짜 수천 행이라 드라이버의 pandas로 계산한다.
{GOLD}/market_sentiment/market={market}/ 에 전 기간을 덮어쓴다.
"""
import argparse

import numpy as np
import pandas as pd
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

SERIES = {
    "us": {"index": "SP500", "vol": "VIXCLS", "junk": "BAMLH0A0HYM2", "bond": "DGS10"},
    # 설계 10절: VKOSPI는 수집하지 않아 KOSPI 실현 변동성으로 대신한다. 국내 하이일드 계열은 없다
    "kr": {"index": "kospi", "vol": None, "junk": None, "bond": "ktb10y"},
}
INDICATORS = ["momentum", "strength", "breadth", "volatility", "junk", "safe_haven"]
# 높을수록 공포인 지표라 점수를 뒤집는다
INVERTED = {"volatility", "junk"}
OUT_COLS = ["market", "date", "score", "score_5d", *[f"s_{k}" for k in INDICATORS], "method"]
METHOD = "sent@1"
YEAR = 252
MIN_YEAR = 126
MA_INDEX = 125
MA_VOL = 50
REALIZED_DAYS = 20
RETURN_DAYS = 20
BREADTH_DAYS = 20
# 10년물 수정 듀레이션 근사. 금리만 있고 채권 가격이 없어 금리 변화로 채권 수익률을 근사한다
DURATION = 8
# 원천 하나가 늦어도 지수가 끊기지 않게 있는 지표로 평균하되, 일봉 지표 둘만 남으면 비운다
MIN_INDICATORS = 3
SMOOTH_DAYS = 5
# FRED·ECOS는 휴일이 시장과 달라 그날 값이 없을 수 있다. 7일 넘게 비면 그 지표만 비운다
MACRO_TOLERANCE = pd.Timedelta("7D")
KEY = ["market", "symbol"]


def breadth_daily(prices: DataFrame, instrument: DataFrame) -> DataFrame:
    """ETF가 아닌 종목의 유효 거래일로 날짜마다 date, n_active, n_high, n_low, up_value, down_value."""
    stocks = instrument.where(~F.coalesce(F.col("is_etf"), F.lit(False))).select(*KEY)
    # 명세서 3.2와 같이 창은 유효 거래일로 센다. 거래정지 중 같은 종가가 이어지면 신고가로 잡히기 때문이다
    p = prices.join(stocks, KEY, "left_semi").where((F.col("volume") > 0) & F.col("close").isNotNull())
    w = Window.partitionBy(*KEY).orderBy("date")
    year = w.rowsBetween(-(YEAR - 1), 0)
    p = p.select(
        "date", "close", "value",
        (F.count("close").over(year) == YEAR).alias("full"),
        F.max("close").over(year).alias("hi"),
        F.min("close").over(year).alias("lo"),
        F.lag("close").over(w).alias("prev"),
    )
    value = F.coalesce(F.col("value"), F.lit(0.0))
    return p.groupBy("date").agg(
        F.sum(F.col("full").cast("int")).alias("n_active"),
        F.sum((F.col("full") & (F.col("close") >= F.col("hi"))).cast("int")).alias("n_high"),
        F.sum((F.col("full") & (F.col("close") <= F.col("lo"))).cast("int")).alias("n_low"),
        F.sum(F.when(F.col("close") > F.col("prev"), value).otherwise(0.0)).alias("up_value"),
        F.sum(F.when(F.col("close") < F.col("prev"), value).otherwise(0.0)).alias("down_value"),
    )


def rolling_pct(x: pd.Series, window: int = YEAR, min_periods: int = MIN_YEAR) -> pd.Series:
    """오늘 값의 최근 window행 안 백분위. 명세서 3.2의 (최소 순위 − 1) ÷ (N − 1) × 100을 시간 축에 쓴다."""
    def pct(a: np.ndarray) -> float:
        if np.isnan(a[-1]):
            return np.nan
        v = a[~np.isnan(a)]
        return 0.0 if len(v) <= 1 else (v < v[-1]).sum() / (len(v) - 1) * 100

    return x.astype(float).rolling(window, min_periods=min_periods).apply(pct, raw=True)


def _safe_haven(index: pd.Series, yld: pd.Series) -> pd.Series:
    """지수 20일 수익률 − 채권 20일 수익률. 채권은 이자(연율 금리의 20/252) − 듀레이션 × 금리 변화로 근사한다."""
    stock = index / index.shift(RETURN_DAYS) - 1
    y0 = yld.shift(RETURN_DAYS) / 100
    bond = y0 * RETURN_DAYS / YEAR - DURATION * (yld / 100 - y0)
    return stock - bond


def _macro(dates: pd.Series, macro: pd.DataFrame, series: str | None) -> pd.Series:
    """날짜 축에 맞춘 거시 계열. 그날 이하 가장 최근 값을 7일 안에서 쓴다."""
    if series is None:
        return pd.Series(np.nan, index=dates.index)
    s = macro[macro["series"] == series][["date", "value"]].dropna()
    s = s.assign(date=pd.to_datetime(s["date"])).sort_values("date")
    left = pd.DataFrame({"date": dates})
    return pd.merge_asof(left, s, on="date", direction="backward", tolerance=MACRO_TOLERANCE)["value"]


def sentiment(breadth: pd.DataFrame, macro: pd.DataFrame, market: str) -> pd.DataFrame:
    """날짜별 지표 점수와 지수(OUT_COLS). 지수가 있는 행만, 날짜 오름차순."""
    names = SERIES[market]
    b = breadth.assign(date=pd.to_datetime(breadth["date"])).sort_values("date").reset_index(drop=True)
    index = _macro(b["date"], macro, names["index"])
    if names["vol"]:
        vol = _macro(b["date"], macro, names["vol"])
    else:
        vol = np.log(index).diff().rolling(REALIZED_DAYS).std() * np.sqrt(YEAR)
    up = b["up_value"].rolling(BREADTH_DAYS).sum()
    down = b["down_value"].rolling(BREADTH_DAYS).sum()
    raw = {
        "momentum": index / index.rolling(MA_INDEX).mean() - 1,
        "strength": (b["n_high"] - b["n_low"]) / b["n_active"].where(b["n_active"] > 0),
        # 하루치는 출렁임이 커서 안전자산 지표와 같은 20일로 묶는다. 주식 수는 종목마다 단위가 달라 거래대금을 쓴다
        "breadth": (up - down) / (up + down).where(up + down > 0),
        "volatility": vol / vol.rolling(MA_VOL).mean() - 1,
        "junk": _macro(b["date"], macro, names["junk"]),
        "safe_haven": _safe_haven(index, _macro(b["date"], macro, names["bond"])),
    }
    out = pd.DataFrame({"market": market, "date": b["date"].dt.date})
    for k in INDICATORS:
        s = rolling_pct(raw[k])
        out[f"s_{k}"] = 100 - s if k in INVERTED else s
    scores = out[[f"s_{k}" for k in INDICATORS]]
    out["score"] = scores.mean(axis=1).where(scores.notna().sum(axis=1) >= MIN_INDICATORS)
    out = out[out["score"].notna()].reset_index(drop=True)
    out["score_5d"] = out["score"].rolling(SMOOTH_DAYS).mean()
    out["method"] = METHOD
    return out[OUT_COLS]


def spark_rows(out: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """spark.createDataFrame에 넘길 (행, 스키마)."""
    schema = "market string, date date, " + ", ".join(f"{c} double" for c in OUT_COLS[2:-1]) + ", method string"
    # pandas의 NaN은 Spark에서 null이 아니라 NaN double로 남아 DB와 JSON까지 간다. null로 바꿔 넘긴다
    return out.astype(object).where(out.notna(), None), schema


def main() -> None:
    # common은 import할 때 HDFS_URL을 읽으므로 main 안에서 가져온다(계산 함수 테스트가 환경변수에 묶이지 않게)
    from common import GOLD, SILVER, get_spark
    from silver import MARKETS

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of", help="이날 이하 자료로만 계산한다. 없으면 전부")
    args = p.parse_args()

    spark = get_spark("market_sentiment")
    for market in [args.market] if args.market else MARKETS:
        def silver(table: str) -> DataFrame:
            df = spark.read.parquet(f"{SILVER}/{table}/market={market}")
            return df.where(F.col("date") <= F.lit(args.as_of).cast("date")) if args.as_of and "date" in df.columns else df

        names = [s for s in SERIES[market].values() if s]
        macro = silver("macro_daily").where(F.col("series").isin(names)).toPandas()
        breadth = breadth_daily(silver("price_daily"), silver("instrument")).toPandas()
        out = sentiment(breadth, macro, market)
        if out.empty:
            print(f"market_sentiment market={market} skipped: no rows")
            continue
        path = f"{GOLD}/market_sentiment/market={market}"
        spark.createDataFrame(*spark_rows(out)).write.mode("overwrite").parquet(path)
        last = out.iloc[-1]
        print(f"market_sentiment market={market} rows={len(out)} last={last['date']} score={last['score']:.1f} "
              f"score_5d={last['score_5d']:.1f}")
    spark.stop()


if __name__ == "__main__":
    main()
