"""추천 점수 가치 갈래 실험의 값·점수 함수 (설계 docs/superpowers/specs/2026-12-05-recommend-value-flow-design.md 6.1).

서비스 배치(recommend_score.py)에는 아직 넣지 않았다. 채택이 정해지면 옮긴다.
"""
from datetime import date

import pandas as pd
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from fundamentals import MIN_PEERS, TTM_SPAN_DAYS
from recommend_score import MISSING_EARNINGS, robust_score
from risk_score import STALE_MONTHS

KEY = ["market", "symbol"]
RAW = ["ep", "bm"]


def lagged_fin(fin: DataFrame, dates: list[str], lag_days: int) -> DataFrame:
    """기준일마다 그날 쓸 수 있는 분기(분기 끝 + lag_days ≤ 기준일)로 만든 TTM 순이익과 최근 분기 자본."""
    days = fin.sparkSession.createDataFrame([(date.fromisoformat(d),) for d in dates], "as_of date")
    f = fin.select(*KEY, "period_end", "net_income", "equity").crossJoin(days).where(
        (F.date_add("period_end", lag_days) <= F.col("as_of"))
        & (F.col("period_end") >= F.add_months("as_of", -(STALE_MONTHS + 13)))
    )
    group = Window.partitionBy(*KEY, "as_of")
    f = (
        f.withColumn("_rn", F.row_number().over(group.orderBy(F.col("period_end").desc())))
        .withColumn("_q1", F.max("period_end").over(group))
        # fundamentals.financial_values와 같이 가장 최근 분기가 18개월보다 오래되면 재무가 없는 것으로 본다
        .where(F.col("_q1") >= F.add_months("as_of", -STALE_MONTHS))
    )
    last4 = F.col("_rn") <= 4
    span = F.datediff(F.max(F.when(last4, F.col("period_end"))), F.min(F.when(last4, F.col("period_end"))))
    n = F.count(F.when(last4, F.col("net_income")))
    return f.groupBy(*KEY, "as_of").agg(
        F.when((n == 4) & span.between(*TTM_SPAN_DAYS), F.sum(F.when(last4, F.col("net_income")))).alias("ni_ttm"),
        F.max(F.when(F.col("_rn") == 1, F.col("equity"))).alias("equity"),
    )


def value_values(caps: DataFrame, fin_vals: DataFrame) -> DataFrame:
    """ep = TTM 순이익 ÷ 발행사 시가총액, bm = 자본 ÷ 발행사 시가총액."""
    c = caps.select(*KEY, F.col("date").alias("as_of"), "issuer_cap")
    df = c.join(fin_vals, [*KEY, "as_of"], "left")
    cap = F.col("issuer_cap")
    # PER과 달리 적자·자본잠식을 비우지 않는다. 비우면 가장 비싼 쪽 종목이 모집단에서 사라져 가치 점수가 위로 쏠린다
    return df.select(
        *KEY, "as_of",
        F.when(cap > 0, F.col("ni_ttm") / cap).alias("ep"),
        F.when(cap > 0, F.col("equity") / cap).alias("bm"),
    )


def score_value(pdf: pd.DataFrame) -> pd.Series:
    """한 시장·한 날짜 묶음의 s_value(0~100). 열: symbol, issuer, sector, ep, bm. 반환은 pdf.index 기준."""
    # 같은 발행사 클래스주는 시가총액·재무가 같아 값이 같다. 중앙값과 점수 분포에서 두 번 세지 않게 발행사당 한 행만 쓴다
    # 한 클래스에만 재무가 붙어 있으면 그 행을 남긴다(첫 행이 비면 발행사 전체가 비지 않게)
    iss = pdf.sort_values(list(RAW), na_position="last").drop_duplicates("issuer").set_index("issuer")
    scores = []
    for c in RAW:
        x = iss[c].astype(float)
        peers = x.groupby(iss["sector"]).transform("count")
        sector_med = x.groupby(iss["sector"]).transform("median")
        # 업종 안 비교: 값 있는 발행사가 MIN_PEERS 이상인 업종만 업종 중앙값, 나머지(업종 없음 포함)는 시장 중앙값
        center = sector_med.where(iss["sector"].notna() & (peers >= MIN_PEERS), x.median())
        scores.append(robust_score(x - center, "iqr"))
    s_value = pd.concat(scores, axis=1).mean(axis=1, skipna=True)
    return pd.Series(pdf["issuer"].map(s_value).to_numpy(), index=pdf.index, dtype=float)


def total4(pdf: pd.DataFrame) -> pd.Series:
    """네 갈래 균등 평균. 실적·가치가 비면 총점에서만 50(명세서 3.9의 실적 결측 처리와 같다), 추세·모멘텀이 없으면 비운다."""
    b = pdf[["s_trend", "s_momentum", "s_earnings", "s_value"]].astype(float)
    b = b.assign(s_earnings=b["s_earnings"].fillna(MISSING_EARNINGS), s_value=b["s_value"].fillna(MISSING_EARNINGS))
    return b.mean(axis=1).where(pdf["s_trend"].notna() & pdf["s_momentum"].notna())
