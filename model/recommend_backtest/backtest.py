"""추천 점수 발표용 백테스트 (JMC-55, 설계 docs/superpowers/specs/2026-12-04-recommendation-score-design.md 6.7).

    docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -w /opt/project/model/recommend_backtest \
        airflow-scheduler spark-submit --master spark://spark-master:7077 backtest.py [--market kr]
    python backtest.py --summary     # Spark 없이: out/samples_*.csv로 요약만 다시 낸다

2017-01부터 매월 마지막 거래일에 서비스 배치와 같은 함수(recommend_score.build)로 추천 점수를 매기고,
점수 상위 20% 종목의 이후 60거래일 수익률·최대 낙폭을 같은 날 모집단 평균과 비교한다.
갈래 점수는 사분위수 표준점수(iqr)와 순위 백분위(rank) 두 가지로 돌려 비교한다.
"""
import argparse
import math
import sys
from datetime import date
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
# 서비스 점수와 같은 계산을 쓰려고 pipelines/spark의 함수를 그대로 가져온다
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))

OUT = HERE / "out"
FIRST_MONTH = "2017-01"
HORIZON = 60
TOP = 0.2
# 설계 6.7: 모집단은 그날 거래대금 백분위 50 이상(추천 후보가 나오는 범위와 같게)
LIQUID_PCT = 50
METHODS = ("iqr", "rank")
FWD_SCHEMA = "market string, symbol string, as_of date, fwd_ret60 double, fwd_mdd60 double"


def month_ends(dates: list[date], first: str, last_needed_after: int) -> list[str]:
    """first 달부터 각 달의 마지막 거래일. 뒤에 거래일이 last_needed_after개 남지 않은 달은 뺀다."""
    s = pd.Series(sorted(set(dates)))
    month = s.map(lambda d: f"{d.year:04d}-{d.month:02d}")
    last = s.groupby(month).idxmax()
    keep = last[(last.index >= first) & (last + last_needed_after <= len(s) - 1)]
    return [s[i].isoformat() for i in keep]


def forward(pdf: pd.DataFrame, dates: list[date]) -> pd.DataFrame:
    """한 종목의 dates마다 이후 HORIZON 유효 거래일 수익률과, 기준일 종가에서 시작한 최대 낙폭(양수)."""
    # 거래정지 중 거래량 0 행은 같은 종가라 낙폭을 0으로 끌어내린다(model/dilution과 같은 이유로 유효 거래일만 센다)
    p = pdf[(pdf["volume"] > 0) & pdf["close"].notna()].sort_values("date").reset_index(drop=True)
    close = p["close"].to_numpy(dtype=float)
    pos = {d: i for i, d in enumerate(p["date"])}
    rows = []
    for d in dates:
        i = pos.get(d)
        if i is None or i + HORIZON >= len(close):
            continue
        path = close[i:i + HORIZON + 1]
        peak = pd.Series(path).cummax().to_numpy()
        rows.append((p["market"].iloc[0], p["symbol"].iloc[0], d, path[-1] / path[0] - 1, float((1 - path / peak).max())))
    return pd.DataFrame(rows, columns=["market", "symbol", "as_of", "fwd_ret60", "fwd_mdd60"])


def _one_day(g: pd.DataFrame) -> pd.Series:
    v = g["value60"]
    pct = (v.rank(method="average") - 1) / max(v.count() - 1, 1) * 100
    pop = g[(pct >= LIQUID_PCT) & g["total"].notna() & g["fwd_ret60"].notna()]
    top = pop.nlargest(math.ceil(len(pop) * TOP), "total")
    return pd.Series({"top_ret": top["fwd_ret60"].mean(), "all_ret": pop["fwd_ret60"].mean(),
                      "top_mdd": top["fwd_mdd60"].mean(), "all_mdd": pop["fwd_mdd60"].mean(), "n": len(pop)})


def summarize(samples: pd.DataFrame) -> pd.DataFrame:
    """시장·방법마다 월별 상위 20%와 모집단 평균을 구해 달마다 같은 무게로 평균한다."""
    days = samples.groupby(["market", "method", "as_of"]).apply(_one_day, include_groups=False).reset_index()
    days = days[days["n"] > 0]
    out = days.groupby(["market", "method"]).agg(
        months=("as_of", "count"), top_ret=("top_ret", "mean"), all_ret=("all_ret", "mean"),
        top_mdd=("top_mdd", "mean"), all_mdd=("all_mdd", "mean"),
        win_rate=("top_ret", lambda s: (s > days.loc[s.index, "all_ret"]).mean()),
    ).reset_index()
    out["diff_ret"] = out["top_ret"] - out["all_ret"]
    out["diff_mdd"] = out["top_mdd"] - out["all_mdd"]
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=["kr", "us"])
    p.add_argument("--summary", action="store_true", help="out/samples_*.csv로 요약만 다시 낸다")
    args = p.parse_args()
    markets = [args.market] if args.market else ["kr", "us"]
    OUT.mkdir(exist_ok=True)

    if not args.summary:
        from pyspark.sql import functions as F

        from pyspark import cloudpickle

        import recommend_score as rs
        from common import SILVER, get_spark

        # build의 pandas 함수가 워커로 갈 때 모듈 이름으로만 실려 가는데, 워커의 sys.path에는 pipelines/spark가 없다.
        # 배치 잡은 스크립트 자체를 실행해 함수가 값으로 실려 가므로 같게 맞춘다
        cloudpickle.register_pickle_by_value(rs)

        spark = get_spark("recommend_backtest")
        for market in markets:
            def silver(table: str):
                return spark.read.parquet(f"{SILVER}/{table}/market={market}")

            prices, inst, fin = silver("price_daily").cache(), silver("instrument"), silver("financial_q")
            days = [r.date for r in prices.where("volume > 0").select("date").distinct().collect()]
            ends = month_ends(days, FIRST_MONTH, HORIZON)
            end_days = [date.fromisoformat(d) for d in ends]
            fwd = prices.select("market", "symbol", "date", "close", "volume").groupBy("market", "symbol").applyInPandas(
                lambda g: forward(g, end_days), FWD_SCHEMA)
            for method in METHODS:
                scored = rs.build(inst, prices, fin, ends, rs.BACKTEST_LAG_DAYS, method).select(
                    "market", "symbol", "as_of", "total", "value60")
                df = scored.join(fwd, ["market", "symbol", "as_of"], "left").withColumn("method", F.lit(method)).toPandas()
                df.to_csv(OUT / f"samples_{market}_{method}.csv", index=False)
                print(f"backtest market={market} method={method} months={len(ends)} rows={len(df)} "
                      f"first={ends[0]} last={ends[-1]}")
        spark.stop()

    samples = pd.concat([pd.read_csv(f, dtype={"symbol": str}) for m in markets for f in sorted(OUT.glob(f"samples_{m}_*.csv"))])
    summary = summarize(samples)
    summary.to_csv(OUT / "summary.csv", index=False)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
