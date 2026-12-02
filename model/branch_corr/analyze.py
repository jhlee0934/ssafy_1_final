"""위험 점수 갈래 간 순위 상관 (JMC-40, 2단계 점검 S2-06).

    docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -w /opt/project/model/branch_corr \
        airflow-scheduler spark-submit --master spark://spark-master:7077 analyze.py [--market kr] [--reuse]
    python analyze.py --explain     # Spark 없이: model/dilution/out/sample_*.csv로 갈래 조합별 설명력

명세서 3.2 "갈래끼리도 순위 상관이 0.8을 넘으면 하나를 뺀다"를 한 시점이 아니라 분기 말마다 확인한다.
분기 말 as_of마다 risk_score.py로 네 갈래를 매기고(가격 변동은 그날 피처에 현재 HAR 계수를 넣은 예측),
갈래 쌍의 스피어만 상관과 갈래 하나를 뺀 총점이 원래 총점과 얼마나 같은지를 out/에 쓴다.
--explain은 갈래 조합 평균과 이후 60거래일 최대 낙폭의 스피어만 상관을 기간별로 낸다(명세서 3.2의 '빼서 설명력이 떨어지면' 판단).
"""
import argparse
import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
# 서비스 점수와 같은 계산을 쓰려고 pipelines/spark의 함수를 그대로 가져온다
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))

OUT = HERE / "out"
# 이후 낙폭이 붙은 표본은 희석 분석이 만든다(거래정지·insufficient 제외, 과거 가격 변동은 rv20)
DILUTION_SAMPLE = HERE.parent / "dilution" / "out"
EARLY_END_YEAR = 2021
MARKETS = ("kr", "us")
FIRST_QUARTER = "2017-03-31"
BRANCHES = ["s_vol", "s_drawdown", "s_liquidity", "s_financial"]
COMBOS = {
    "네 갈래": BRANCHES,
    "하락 뺌": ["s_vol", "s_liquidity", "s_financial"],
    "가격 변동 뺌": ["s_drawdown", "s_liquidity", "s_financial"],
    "가격 변동만": ["s_vol"],
    "하락만": ["s_drawdown"],
}
THRESHOLD = 0.8


def quarter_ends(dates: list, first: str) -> list[str]:
    s = pd.Series(pd.to_datetime(sorted(dates)))
    last_q = pd.Period(s.iloc[-1], freq="Q")
    out = []
    # 마지막 분기는 아직 안 끝났을 수 있어 뺀다(분기 말 시점만 비교한다)
    for q in pd.period_range(first, last_q - 1, freq="Q"):
        in_q = s[(s >= q.start_time) & (s <= q.end_time)]
        if len(in_q):
            out.append(in_q.iloc[-1].strftime("%Y-%m-%d"))
    return out


def scores_at(spark, market: str, as_ofs: list[str]) -> pd.DataFrame:
    from pyspark import StorageLevel
    from pyspark.sql import functions as F

    import predict
    import risk_score
    from common import GOLD, MODEL, SILVER, read_text

    def silver(table):
        df = spark.read.parquet(f"{SILVER}/{table}/market={market}")
        return df if "market" in df.columns else df.withColumn("market", F.lit(market))

    prices = silver("price_daily").persist(StorageLevel.MEMORY_AND_DISK)
    instrument = silver("instrument").persist()
    fin = silver("financial_q").persist()
    feats = spark.read.parquet(f"{GOLD}/features/market={market}")
    feats = (feats if "market" in feats.columns else feats.withColumn("market", F.lit(market))).persist()
    model = read_text(spark, f"{MODEL}/{market}/har/current.json")
    # 계수는 현재 것 하나를 쓴다. 과거 시점에 미래 자료로 맞춘 계수지만, 순위 상관만 보므로 예측 정확도와 상관없다
    coef = json.loads(model)["b"] if model else None

    parts = []
    for as_of in as_ofs:
        vol = predict.predict(feats.where(F.col("date") == F.to_date(F.lit(as_of))), coef, as_of)
        scored = risk_score.score(instrument, risk_score.price_values(prices, as_of),
                                  risk_score.financial_values(fin, as_of), vol, as_of)
        pdf = scored.where(~F.col("insufficient")).select(
            "symbol", F.col("as_of").cast("string"), *BRANCHES).toPandas()
        print(f"[{market}] {as_of} rows={len(pdf)}", flush=True)
        parts.append(pdf)
    for df in (prices, instrument, fin, feats):
        df.unpersist()
    return pd.concat(parts, ignore_index=True)


def _mean(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    return df[cols].mean(axis=1, skipna=True)


def _grade(total: pd.Series) -> pd.Series:
    return np.minimum(5, np.floor(total.round(6) / 20) + 1)


def summarize(sample: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    rows = []
    for as_of, g in sample.groupby("as_of"):
        row = {"as_of": as_of, "n": len(g)}
        for a, b in combinations(BRANCHES, 2):
            pair = g[[a, b]].dropna()
            # 컨테이너에 scipy가 없어 method="spearman" 대신 순위의 피어슨 상관으로 낸다(같은 값)
            ranked = pair.rank()
            row[f"{a}~{b}"] = ranked[a].corr(ranked[b]) if len(pair) > 2 else np.nan
        # 갈래 하나를 뺀 총점(페널티 없이)이 원래 네 갈래 총점과 같은 등급을 주는 비율
        total = _mean(g, BRANCHES)
        for drop in ("s_vol", "s_drawdown"):
            alt = _mean(g, [c for c in BRANCHES if c != drop])
            row[f"same_grade_without_{drop}"] = float((_grade(total) == _grade(alt)).mean())
        rows.append(row)
    by_asof = pd.DataFrame(rows)
    pairs = [c for c in by_asof.columns if "~" in c]
    summary = {
        "quarters": len(by_asof),
        "pairs": {p: {"mean": round(by_asof[p].mean(), 3), "min": round(by_asof[p].min(), 3),
                      "max": round(by_asof[p].max(), 3), "quarters_over": int((by_asof[p] > THRESHOLD).sum())}
                  for p in pairs},
        "same_grade_without": {d: round(by_asof[f"same_grade_without_{d}"].mean(), 3)
                               for d in ("s_vol", "s_drawdown")},
    }
    return by_asof, summary


def _spearman(a: pd.Series, b: pd.Series) -> float:
    # 컨테이너에 scipy가 없어 순위의 피어슨 상관으로 낸다
    m = a.notna() & b.notna()
    return a[m].rank().corr(b[m].rank())


def explain(sample: pd.DataFrame) -> pd.DataFrame:
    """기간(앞 2017~2021, 뒤 2022~) × 갈래 조합별로, 시점마다 낸 '조합 평균 ~ 이후 낙폭' 스피어만 상관의 평균."""
    df = sample.dropna(subset=["fwd_mdd"]).copy()
    df["period"] = np.where(df["as_of"].str[:4].astype(int) <= EARLY_END_YEAR, "early", "late")
    rows = []
    for period, g in df.groupby("period"):
        row = {"period": period, "quarters": g["as_of"].nunique()}
        for name, cols in COMBOS.items():
            row[name] = round(np.mean([_spearman(x[cols].mean(axis=1), x["fwd_mdd"]) for _, x in g.groupby("as_of")]), 3)
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--reuse", action="store_true", help="out/sample_*.csv가 있으면 Spark 단계를 건너뛴다")
    p.add_argument("--explain", action="store_true", help="희석 분석 표본으로 갈래 조합별 설명력만 낸다")
    args = p.parse_args()

    if args.explain:
        OUT.mkdir(exist_ok=True)
        for market in [args.market] if args.market else MARKETS:
            table = explain(pd.read_csv(DILUTION_SAMPLE / f"sample_{market}.csv", dtype={"symbol": str}))
            table.to_csv(OUT / f"explain_{market}.csv", index=False)
            print(f"===== {market} =====\n{table.to_string(index=False)}")
        return

    spark = None
    OUT.mkdir(exist_ok=True)
    for market in [args.market] if args.market else MARKETS:
        path = OUT / f"sample_{market}.csv"
        if args.reuse and path.exists():
            sample = pd.read_csv(path, dtype={"symbol": str})
        else:
            from pyspark.sql import functions as F

            from common import SILVER, get_spark
            spark = spark or get_spark("branch_corr")
            dates = [r[0] for r in spark.read.parquet(f"{SILVER}/price_daily/market={market}")
                     .where(F.col("volume") > 0).select("date").distinct().collect()]
            sample = scores_at(spark, market, quarter_ends(dates, FIRST_QUARTER))
            sample.to_csv(path, index=False)
        by_asof, summary = summarize(sample)
        by_asof.to_csv(OUT / f"corr_{market}.csv", index=False)
        (OUT / f"result_{market}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
        print(f"\n===== {market} =====\n{json.dumps(summary, ensure_ascii=False, indent=2)}", flush=True)
    if spark is not None:
        spark.stop()


if __name__ == "__main__":
    main()
