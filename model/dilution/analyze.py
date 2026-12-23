"""희석성 공시 효과 검증 (JMC-39, 설계 docs/superpowers/specs/2026-12-02-dilution-penalty-design.md).

    docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -w /opt/project/model/dilution \
        airflow-scheduler spark-submit --master spark://spark-master:7077 analyze.py [--market kr] [--reuse]

1단계(Spark): 분기 말 as_of마다 risk_score.py로 네 갈래·총점을, silver/event로 최근 365일 희석 공시 건수를,
일봉으로 이후 60거래일 최대 낙폭을 만들어 out/sample_{market}.csv에 쓴다.
2단계(pandas): 표본으로 A·B·페널티 크기·C(설계 6절)를 계산해 out/result_{market}.json에 쓰고 표를 출력한다.
--reuse면 1단계를 건너뛰고 있는 표본으로 2단계만 한다.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
# 서비스 점수와 같은 계산을 쓰려고 pipelines/spark의 함수를 그대로 가져온다
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))

OUT = HERE / "out"
MARKETS = ("kr", "us")
FIRST_QUARTER = "2017-03-31"
LAST_QUARTER = "2026-06-30"
# 설계 5절: 앞 기간은 크기 정하기와 A·B 판정, 뒤 기간은 C 검증
EARLY_END_YEAR = 2021
FWD_DAYS = 60
MIN_GROUP = 5
MAX_PENALTY = 20.0
SCORE_COLS = ["s_vol", "s_drawdown", "s_liquidity", "s_financial"]


# ---------- 1단계: Spark로 표본 만들기 ----------

def _with_market(df, market):
    from pyspark.sql import functions as F
    # market=… 폴더를 바로 읽으면 파티션 열이 빠질 수 있다
    return df if "market" in df.columns else df.withColumn("market", F.lit(market))


def quarter_ends(dates: list, first: str, last: str, fwd: int) -> list[str]:
    """거래일 목록에서 분기마다 마지막 거래일. 그 뒤로 fwd거래일이 데이터에 없으면 뺀다."""
    s = pd.Series(pd.to_datetime(sorted(dates)))
    pos = {d: i for i, d in enumerate(s)}
    out = []
    for q in pd.period_range(first, last, freq="Q"):
        in_q = s[(s >= q.start_time) & (s <= q.end_time)]
        if len(in_q) and pos[in_q.iloc[-1]] + fwd < len(s):
            out.append(in_q.iloc[-1].strftime("%Y-%m-%d"))
    return out


def forward_path(prices, as_of: str, days: int = FWD_DAYS):
    """as_of의 마지막 종가에서 시작해 다음 days개 일봉 행까지의 최대 낙폭과 실현 변동성."""
    from pyspark.sql import Window
    from pyspark.sql import functions as F
    key = ["market", "symbol"]
    d = F.to_date(F.lit(as_of))
    p = prices.where(F.col("close").isNotNull()).select(*key, "date", "close")
    base = (p.where(F.col("date") <= d)
            .withColumn("k", F.row_number().over(Window.partitionBy(*key).orderBy(F.col("date").desc())))
            .where("k = 1").withColumn("k", F.lit(0)))
    # 분석 당시 하락 갈래(pct4@1)와 같게 일봉 행 기준으로 센다. 하락 갈래는 뒤에 유효 거래일 기준(pct4+dil@2)으로 바뀌었다
    ahead = (p.where(F.col("date") > d)
             .withColumn("k", F.row_number().over(Window.partitionBy(*key).orderBy("date")))
             .where(F.col("k") <= days))
    path = base.unionByName(ahead)
    w = Window.partitionBy(*key).orderBy("k")
    path = (path.withColumn("peak", F.max("close").over(w.rowsBetween(Window.unboundedPreceding, 0)))
            .withColumn("r", F.log(F.col("close") / F.lag("close").over(w))))
    return (path.groupBy(*key)
            .agg(F.max(1 - F.col("close") / F.col("peak")).alias("fwd_mdd"),
                 (F.stddev("r") * F.sqrt(F.lit(252.0))).alias("fwd_rv"),
                 F.max("k").alias("n_fwd"), F.min("k").alias("k0"))
            # 시작 종가가 없거나 60행을 못 채운 종목은 뺀다
            .where((F.col("n_fwd") == days) & (F.col("k0") == 0))
            .drop("n_fwd", "k0"))


def build_sample(spark, market: str):
    from pyspark import StorageLevel
    from pyspark.sql import functions as F

    import risk_score
    from common import GOLD, SILVER

    def silver(table):
        return _with_market(spark.read.parquet(f"{SILVER}/{table}/market={market}"), market)

    prices = silver("price_daily").select("market", "symbol", "date", "close", "volume", "value")
    prices = prices.persist(StorageLevel.MEMORY_AND_DISK)
    instrument = silver("instrument").persist()
    fin = silver("financial_q").persist()
    events = silver("event").persist()
    feats = _with_market(spark.read.parquet(f"{GOLD}/features/market={market}"), market).select(
        "market", "symbol", "date", "rv20").persist()

    dates = [r[0] for r in prices.select("date").distinct().collect()]
    as_ofs = quarter_ends(dates, FIRST_QUARTER, LAST_QUARTER, FWD_DAYS)
    print(f"[{market}] as_of {len(as_ofs)}개: {as_ofs[0]} … {as_ofs[-1]}", flush=True)

    parts = []
    for as_of in as_ofs:
        # 설계 5절: 과거 시점에는 예측 변동성이 없어 그날 rv20을 가격 변동 갈래에 넣는다
        vol = feats.where(F.col("date") == F.to_date(F.lit(as_of))).select(
            "market", "symbol", F.col("rv20").alias("sigma_ann"))
        # dilution을 넘기지 않아 페널티 없는 네 갈래 평균을 받는다(페널티를 정하는 쪽이라 넣으면 안 된다)
        scored = risk_score.score(instrument, risk_score.price_values(prices, as_of),
                                  risk_score.financial_values(fin, as_of), vol, as_of)
        stocks = instrument.where(~F.coalesce(F.col("is_etf"), F.lit(False))).select("market", "symbol")
        rows = (scored.join(stocks, ["market", "symbol"])
                # 거래정지 중인 종목은 이후 일봉이 같은 종가의 거래량 0 행이라 낙폭이 0으로 잡힌다(관측할 수 없다).
                # 하락 창을 유효 거래일로 바꾼 뒤(pct4+dil@2) 이들의 총점이 높아져 1점당 낙폭을 끌어내렸으므로 뺀다
                .where(~F.col("insufficient") & ~F.col("suspended"))
                .join(risk_score.event_counts(events, as_of), ["market", "symbol"], "left")
                .join(forward_path(prices, as_of), ["market", "symbol"])
                .select("market", "symbol", F.col("as_of").cast("string"), *SCORE_COLS, "total",
                        F.coalesce("dilution_365", F.lit(0)).alias("dilution_365"), "fwd_mdd", "fwd_rv"))
        pdf = rows.toPandas()
        print(f"[{market}] {as_of} rows={len(pdf)} with_dilution={(pdf.dilution_365 > 0).sum()}", flush=True)
        parts.append(pdf)
    sample = pd.concat(parts, ignore_index=True)
    OUT.mkdir(exist_ok=True)
    sample.to_csv(OUT / f"sample_{market}.csv", index=False)

    # 설계 5절: 미국 offering에 회사채 발행이 섞였는지 보려고 건수 상위 발행사를 남긴다
    top = (events.where(F.col("event_type") == "dilution")
           .groupBy("symbol").agg(F.countDistinct("source_id").alias("n"))
           .join(instrument.select("symbol", "name", "sector", "is_etf"), "symbol", "left")
           .orderBy(F.col("n").desc()).limit(30).toPandas())
    top.to_csv(OUT / f"top_issuers_{market}.csv", index=False)
    for df in (prices, instrument, fin, events, feats):
        df.unpersist()
    return sample


# ---------- 2단계: 판정 (순수 함수) ----------

def prepare(sample: pd.DataFrame) -> pd.DataFrame:
    df = sample.dropna(subset=["total", "fwd_mdd"]).copy()
    df["as_of"] = pd.to_datetime(df["as_of"])
    df["year"] = df["as_of"].dt.year
    df["bucket"] = df["dilution_365"].clip(upper=2).astype(int)
    # 등급 경계와 같은 다섯 묶음(risk_score.grade_of와 같게 반올림 뒤 경계는 위로)
    df["band"] = np.minimum(4, np.floor(df["total"].round(6) / 20)).astype(int)
    return df


def asof_gap(g: pd.DataFrame, group: str) -> float:
    """한 as_of에서 묶음별 (구간 평균 낙폭 − 0건 평균 낙폭)을 구간 종목 수로 가중 평균. group: '1', '2', '1+'."""
    sel = {"1": g.bucket == 1, "2": g.bucket == 2, "1+": g.bucket >= 1}[group]
    num = den = 0.0
    for _, b in g.groupby("band"):
        hit, zero = b[sel.loc[b.index]], b[b.bucket == 0]
        if len(hit) >= MIN_GROUP and len(zero) > 0:
            num += len(hit) * (hit.fwd_mdd.mean() - zero.fwd_mdd.mean())
            den += len(hit)
    return num / den if den else np.nan


def method_a(df: pd.DataFrame) -> pd.DataFrame:
    """as_of별 gap → 연도별 평균. 열: year, gap_1, gap_2, gap_1p."""
    rows = [{"as_of": a, "year": a.year, **{f"gap_{k.replace('+', 'p')}": asof_gap(g, k) for k in ("1", "2", "1+")}}
            for a, g in df.groupby("as_of")]
    by_asof = pd.DataFrame(rows)
    return by_asof, by_asof.groupby("year")[["gap_1", "gap_2", "gap_1p"]].mean().reset_index()


def method_b(df: pd.DataFrame) -> dict:
    """as_of별 횡단면 최소제곱 → d1·d2 계수의 평균과 t값(Fama-MacBeth)."""
    coefs = []
    for _, g in df.groupby("as_of"):
        g = g.dropna(subset=["s_vol", "s_drawdown", "s_liquidity"])
        if len(g) < 30:
            continue
        fin_missing = g.s_financial.isna().astype(float)
        X = np.column_stack([np.ones(len(g)), g.s_vol, g.s_drawdown, g.s_liquidity, g.s_financial.fillna(0.0),
                             fin_missing, (g.bucket == 1).astype(float), (g.bucket == 2).astype(float)])
        beta, *_ = np.linalg.lstsq(X, g.fwd_mdd.to_numpy(), rcond=None)
        coefs.append(beta[-2:])
    c = np.array(coefs)
    out = {"n_asof": len(c)}
    for i, name in enumerate(("d1", "d2")):
        m, s = c[:, i].mean(), c[:, i].std(ddof=1)
        out[name] = {"mean": float(m), "t": float(m / (s / np.sqrt(len(c))))}
    return out


def slope_per_point(df: pd.DataFrame) -> float:
    """총점 1점당 이후 낙폭: as_of별 단순 회귀 기울기의 평균."""
    return float(np.mean([np.polyfit(g.total, g.fwd_mdd, 1)[0] for _, g in df.groupby("as_of") if len(g) > 2]))


def penalty_size(by_asof: pd.DataFrame, beta: float) -> dict:
    if not beta > 0:
        return {"mode": "none", "a": 0.0, "b": 0.0, "reason": f"beta={beta:.6f} <= 0"}

    def pts(gap):
        return float(round(min(MAX_PENALTY, max(0.0, gap / beta)), 1))
    a, b = pts(by_asof.gap_1.mean()), pts(by_asof.gap_2.mean())
    if b <= a:
        a1 = pts(by_asof.gap_1p.mean())
        return {"mode": "binary", "a": a1, "b": a1}
    return {"mode": "tiered", "a": a, "b": b}


def apply_penalty(df: pd.DataFrame, pen: dict) -> pd.Series:
    add = df.bucket.map({0: 0.0, 1: pen["a"], 2: pen["b"]})
    return np.minimum(100.0, df.total + add)


def spearman(x: pd.Series, y: pd.Series) -> float:
    # pandas의 method="spearman"은 scipy가 필요한데 컨테이너에 없다. 평균 순위의 피어슨 상관이 같은 값이다
    return x.rank().corr(y.rank())


def method_c(df: pd.DataFrame, pen: dict) -> dict:
    base, with_pen = [], []
    for _, g in df.groupby("as_of"):
        base.append(spearman(g.total, g.fwd_mdd))
        with_pen.append(spearman(apply_penalty(g, pen), g.fwd_mdd))
    return {"base": float(np.mean(base)), "penalty": float(np.mean(with_pen)), "n_asof": len(base)}


def judge(sample: pd.DataFrame) -> dict:
    df = prepare(sample)
    early, late = df[df.year <= EARLY_END_YEAR], df[df.year > EARLY_END_YEAR]
    by_asof_e, yearly = method_a(df)
    by_asof_early = by_asof_e[by_asof_e.year <= EARLY_END_YEAR]
    yearly_early = yearly[yearly.year <= EARLY_END_YEAR]
    a_pass = int((yearly_early.gap_1p > 0).sum()) >= 4
    b = method_b(early)
    b_pass = any(b[k]["mean"] > 0 and b[k]["t"] > 2 for k in ("d1", "d2"))
    beta = slope_per_point(early)
    pen = penalty_size(by_asof_early, beta)
    c_late, c_early = method_c(late, pen), method_c(early, pen)
    c_pass = c_late["penalty"] >= c_late["base"]
    return {
        "n_rows": len(df), "n_asof": int(df.as_of.nunique()),
        "share_with_dilution": float((df.bucket > 0).mean()),
        "mean_fwd_mdd": df.groupby("bucket").fwd_mdd.mean().round(4).to_dict(),
        "A": {"yearly": yearly.round(4).to_dict(orient="records"), "pass": a_pass},
        "B": {**b, "pass": b_pass},
        "beta": beta, "penalty": pen,
        "C": {"late": c_late, "early": c_early, "pass": c_pass},
        "adopt": a_pass and b_pass and c_pass,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--reuse", action="store_true", help="out/sample_*.csv가 있으면 1단계를 건너뛴다")
    args = p.parse_args()
    markets = [args.market] if args.market else list(MARKETS)

    spark = None
    for market in markets:
        path = OUT / f"sample_{market}.csv"
        if args.reuse and path.exists():
            sample = pd.read_csv(path, dtype={"symbol": str})
        else:
            if spark is None:
                from common import get_spark
                spark = get_spark("dilution_analyze")
            sample = build_sample(spark, market)
        result = judge(sample)
        (OUT / f"result_{market}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        print(f"\n===== {market} =====")
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    if spark is not None:
        spark.stop()


if __name__ == "__main__":
    main()
