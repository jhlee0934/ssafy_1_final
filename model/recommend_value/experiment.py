"""가치 갈래 실험: 세 갈래(rec3) vs 네 갈래(rec4) 추천 점수 백테스트 (JMC-56, 설계 6.1).

    docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -w /opt/project/model/recommend_value \
        airflow-scheduler spark-submit --master spark://spark-master:7077 experiment.py [--market kr]
    python experiment.py --summary     # Spark 없이: out/samples_*.csv로 요약만 다시 낸다
    python experiment.py --flow        # 국내 수급 갈래(Task 5b): out/samples_kr.csv에 s_flow를 붙여 비교한다(scipy 필요)

JMC-55 백테스트(model/recommend_backtest)와 같은 기준일·모집단·재무 지연·이후 수익률을 쓰고, 총점만 바꿔 비교한다.
"""
import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
# 서비스 점수·JMC-55 백테스트와 같은 계산을 쓰려고 그 함수를 그대로 가져온다
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))
sys.path.insert(0, str(HERE.parent / "recommend_backtest"))

import backtest as bt  # noqa: E402

OUT = HERE / "out"
METHODS = {"rec3": "total", "rec4": "total4"}
FLOW_METHODS = {**METHODS, "rec3+flow": "total3f", "rec4+flow": "total4f"}
FLOW_RAW = HERE.parents[1] / "data" / "raw" / "kr" / "kis_flow"
PERIODS = {"2017-2021": ("2017-01-01", "2021-12-31"), "2022-2026": ("2022-01-01", "2026-12-31")}
SAMPLE_COLS = ["market", "symbol", "as_of", "value60", "fwd_ret60", "fwd_mdd60", "total", "total4", "s_value",
               "s_momentum"]
SCORED_SCHEMA = ("market string, symbol string, as_of date, value60 double, total double, total4 double, "
                 "s_value double, s_momentum double")
SCORED_SCHEMA_COLS = [c.split()[0] for c in SCORED_SCHEMA.split(", ")]


def _long(samples: pd.DataFrame, methods: dict[str, str]) -> pd.DataFrame:
    """방법마다 그 총점을 total 자리에 넣어 bt.summarize가 method 열로 나눠 읽게 한다."""
    base = samples.drop(columns=list(methods.values()))
    return pd.concat([base.assign(method=m, total=samples[c]) for m, c in methods.items()], ignore_index=True)


def report(samples: pd.DataFrame, methods: dict[str, str] = METHODS,
           corr_col: str | None = "s_value") -> dict[str, pd.DataFrame]:
    long = _long(samples, methods)
    overall = bt.summarize(long)
    parts = []
    for name, (a, b) in PERIODS.items():
        sub = long[(long["as_of"].astype(str) >= a) & (long["as_of"].astype(str) <= b)]
        if not sub.empty:
            parts.append(bt.summarize(sub).assign(period=name))
    periods = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    out = {"overall": overall, "periods": periods}
    if corr_col:
        # 새 갈래가 모멘텀을 메운다는 근거: 같은 날 두 갈래 점수의 순위 상관이 음수여야 한다
        daily = samples.dropna(subset=[corr_col, "s_momentum"]).groupby(["market", "as_of"]).apply(
            lambda g: g[corr_col].corr(g["s_momentum"], method="spearman"), include_groups=False)
        out["corr"] = daily.groupby(level="market").mean().rename("corr").reset_index()
    return out


def run_flow() -> None:
    """국내만(수급은 국내 데이터뿐). 가치 실험 표본에 s_flow를 붙인다: 총점이 갈래 균등 평균이라 Spark 없이 다시 셀 수 있다."""
    import flow

    samples = pd.read_csv(OUT / "samples_kr.csv", dtype={"symbol": str})
    dates = sorted(samples["as_of"].unique())
    inv, sh = flow.load_raw(FLOW_RAW, sorted(samples["symbol"].unique()))
    vals = flow.flow_values(inv, sh, dates)
    df = samples.merge(vals, on=["symbol", "as_of"], how="left")
    df["s_flow"] = df.groupby("as_of", group_keys=False)[["net_buy20", "short_chg20"]].apply(flow.score_flow)
    df = flow.flow_totals(df)
    df.to_csv(OUT / "samples_kr_flow.csv", index=False)
    print(f"flow rows={len(df)} s_flow={df['s_flow'].notna().mean():.0%} "
          f"net_buy20={df['net_buy20'].notna().mean():.0%} short_chg20={df['short_chg20'].notna().mean():.0%}")
    for tag, part in (("all", df), ("noban", flow.outside_short_bans(df))):
        for name, table in report(part, FLOW_METHODS, corr_col="s_flow").items():
            table.to_csv(OUT / f"report_flow_{tag}_{name}.csv", index=False)
            print(f"\n== {tag} {name}\n{table.to_string(index=False)}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=["kr", "us"])
    p.add_argument("--summary", action="store_true", help="out/samples_*.csv로 요약만 다시 낸다")
    p.add_argument("--flow", action="store_true", help="국내 수급 갈래 비교(out/samples_kr.csv가 있어야 한다)")
    args = p.parse_args()
    if args.flow:
        run_flow()
        return
    markets = [args.market] if args.market else ["kr", "us"]
    OUT.mkdir(exist_ok=True)

    if not args.summary:
        from pyspark import cloudpickle
        from pyspark.sql import functions as F

        import fundamentals as fd
        import recommend_score as rs
        import value
        from common import SILVER, get_spark

        # pandas 함수가 워커로 갈 때 모듈 이름으로만 실려 가면 워커에서 import하지 못한다(backtest.py와 같은 이유).
        # spark 워커에는 pipelines/만 붙어 있어 model/의 backtest·value도 값으로 보낸다
        for mod in (rs, value, bt):
            cloudpickle.register_pickle_by_value(mod)

        spark = get_spark("recommend_value")
        for market in markets:
            def silver(table: str):
                return spark.read.parquet(f"{SILVER}/{table}/market={market}")

            prices, inst, fin = silver("price_daily").cache(), silver("instrument"), silver("financial_q")
            days = [r.date for r in prices.where("volume > 0").select("date").distinct().collect()]
            ends = bt.month_ends(days, bt.FIRST_MONTH, bt.HORIZON)
            end_days = [date.fromisoformat(d) for d in ends]

            scored = rs.build(inst, prices, fin, ends, rs.BACKTEST_LAG_DAYS, "iqr").select(
                "market", "symbol", "as_of", "value60", "total", "s_trend", "s_momentum", "s_earnings")
            caps = fd.market_caps(fd.anchors(silver("share_count"), prices, market), prices, inst, ends)
            vals = value.value_values(caps, value.lagged_fin(fin, ends, rs.BACKTEST_LAG_DAYS))
            meta = inst.select("market", "symbol", "sector", F.coalesce("issuer_id", "symbol").alias("issuer"))
            df = scored.join(vals, ["market", "symbol", "as_of"], "left").join(meta, ["market", "symbol"], "left")

            def score(g: pd.DataFrame) -> pd.DataFrame:
                g = g.assign(s_value=value.score_value(g))
                return g.assign(total4=value.total4(g))[SCORED_SCHEMA_COLS]

            out = df.groupBy("market", "as_of").applyInPandas(score, SCORED_SCHEMA)
            fwd = prices.select("market", "symbol", "date", "close", "volume").groupBy("market", "symbol").applyInPandas(
                lambda g: bt.forward(g, end_days), bt.FWD_SCHEMA)
            res = out.join(fwd, ["market", "symbol", "as_of"], "left").toPandas()[SAMPLE_COLS]
            res.to_csv(OUT / f"samples_{market}.csv", index=False)
            print(f"value market={market} months={len(ends)} rows={len(res)} first={ends[0]} last={ends[-1]} "
                  f"s_value={res['s_value'].notna().mean():.0%}")
        spark.stop()

    samples = pd.concat([pd.read_csv(OUT / f"samples_{m}.csv", dtype={"symbol": str}) for m in markets])
    for name, table in report(samples).items():
        table.to_csv(OUT / f"report_{name}.csv", index=False)
        print(f"\n== {name}\n{table.to_string(index=False)}")


if __name__ == "__main__":
    main()
