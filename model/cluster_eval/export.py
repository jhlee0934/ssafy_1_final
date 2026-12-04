"""군집·업종 비교 실험(JMC-49, 명세서 3.5의 7번)의 시장 패널을 silver에서 한 번 뽑는다.

    docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -w /opt/project/model/cluster_eval \
        airflow-scheduler spark-submit --master spark://spark-master:7077 --conf spark.driver.memory=4g export.py [--market kr]

out/panel_{market}.npz: dates(지수 날짜), symbols(보통주), close·value(지수 날짜 × 종목, 거래 없는 날 NaN), index_close,
    cap(지수 날짜 × 종목 시가총액. 매월 첫 지수 날짜에만 값이 있고 나머지는 NaN)
out/meta_{market}.csv: symbol, name, sector
시점마다 Spark로 창을 다시 자르면 100번 넘게 silver를 읽게 되어, 패널을 한 번 만들고 analyze.py가 numpy로 자른다.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from pyspark.sql import functions as F

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))
OUT = HERE / "out"
INDEX = {"kr": "kospi", "us": "SPY"}


def index_close(macro, prices, market: str):
    """cluster@1 서비스 군집의 지수 정의(국내 ECOS kospi, 미국 SPY의 거래량 > 0인 날).

    cluster@2가 주간 √시가총액 시장 수익률로 바뀌며 서비스 배치에서 빠졌다. 이 실험의 결과를 다시 낼 수 있게 여기에 둔다.
    """
    if market == "kr":
        return macro.where((F.col("series") == INDEX["kr"]) & F.col("value").isNotNull()).select(
            "date", F.col("value").alias("close"))
    # 장 전에 받은 일봉의 거래량 0 자리표시 행(features.market_as_of)을 지수 날짜로 세지 않는다
    return prices.where((F.col("symbol") == INDEX["us"]) & (F.col("volume") > 0)).select("date", "close")


def main() -> None:
    import fundamentals
    from common import SILVER, get_spark
    from silver import MARKETS

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    args = p.parse_args()

    OUT.mkdir(exist_ok=True)
    spark = get_spark("cluster_eval_export")
    for market in [args.market] if args.market else MARKETS:
        def silver(table: str):
            return spark.read.parquet(f"{SILVER}/{table}/market={market}")

        prices, inst = silver("price_daily"), silver("instrument")
        index = index_close(silver("macro_daily") if market == "kr" else None, prices, market)
        idx = index.toPandas().drop_duplicates("date").sort_values("date")
        stocks = inst.where(~F.coalesce(F.col("is_etf"), F.lit(False))).select("symbol", "name", "sector")
        # 명세서 3.5의 1번과 같이 거래량·종가가 있는 날만 거래일로 본다. 지수 날짜에 없는 일봉(국내는 지수가 하루 늦은 날)은 버린다
        rows = (
            prices.where((F.col("volume") > 0) & (F.col("close") > 0))
            .join(index.select("date"), "date")
            .join(stocks.select("symbol"), "symbol")
            .select("date", "symbol", F.col("close").cast("float"), F.col("value").cast("double"))
            .toPandas()
        )
        close = rows.pivot(index="date", columns="symbol", values="close").reindex(idx["date"])
        value = rows.pivot(index="date", columns="symbol", values="value").reindex(index=idx["date"], columns=close.columns)
        # 시가총액 가중 시장 수익률(analyze.py의 sqrtcap·capped)은 형성 시점(매월 첫 지수 날짜)의 시가총액만 쓴다.
        # 매일 다 구하면 종목 × 날짜 교차 조인이 1천만 행을 넘는다
        months = idx.assign(m=idx["date"].astype(str).str[:7]).groupby("m")["date"].min()
        caps = fundamentals.market_caps(fundamentals.anchors(silver("share_count"), prices, market), prices, inst,
                                        [str(d) for d in months]).select("symbol", "date", "cap").toPandas()
        cap = caps.pivot(index="date", columns="symbol", values="cap").reindex(index=idx["date"], columns=close.columns)
        np.savez_compressed(
            OUT / f"panel_{market}.npz",
            dates=np.array(idx["date"], dtype="datetime64[D]"),
            symbols=np.array(close.columns, dtype=str),
            close=close.to_numpy(dtype=np.float32),
            value=value.to_numpy(dtype=np.float32),
            index_close=idx["close"].to_numpy(dtype=np.float64),
            cap=cap.to_numpy(dtype=np.float64),
        )
        stocks.toPandas().set_index("symbol").reindex(close.columns).to_csv(OUT / f"meta_{market}.csv")
        print(f"export market={market} dates={len(idx)} symbols={close.shape[1]} "
              f"first={idx['date'].iloc[0]} last={idx['date'].iloc[-1]} cap_months={len(months)} "
              f"cap_filled={int(np.isfinite(cap.to_numpy()).sum())}")
    spark.stop()


if __name__ == "__main__":
    main()
