"""as_of의 gold/features → gold/vol_forecast/as_of=…/market=… (명세서 3.1, 설계 5.2·5.4).

    spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/predict.py [--market kr] [--as-of YYYY-MM-DD]

출력 열 market, symbol, as_of, sigma_ann, method는 B(risk_score)와의 약속이다. 바꾸려면 설계 5.2부터 고친다.
"""
import argparse
import json

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from silver import MARKETS
from train import BASELINE, METHOD, har_hat


def predict(feat_day: DataFrame, coef: list[float] | None, as_of: str) -> DataFrame:
    # 세 RV가 모두 양수일 때만 HAR을 쓴다(log 0은 null). 신규 상장으로 rv60이 비면 rv20, 그것도 없으면 행을 내지 않는다.
    # sigma_ann은 batch_vol_forecast에서 NOT NULL이고 위험 점수가 양수를 가정한다
    # features를 다시 돌리기 전이면 기준일 행이 없다. 빈 예측도 _SUCCESS가 생겨 적재가 최신 날짜로 고르므로 멈춘다
    if feat_day.limit(1).count() == 0:
        raise ValueError(f"gold/features에 as_of={as_of} 행이 없다. features.py를 먼저 돌린다")
    har_ok = (F.col("rv5") > 0) & (F.col("rv20") > 0) & (F.col("rv60") > 0)
    rv_ok = F.col("rv20") > 0
    if coef is None:
        sigma, method = F.when(rv_ok, F.col("rv20")), F.when(rv_ok, F.lit(BASELINE))
    else:
        sigma = F.when(har_ok, har_hat(coef)).when(rv_ok, F.col("rv20"))
        method = F.when(har_ok, F.lit(METHOD)).when(rv_ok, F.lit(BASELINE))
    return (
        feat_day.select(
            "market", "symbol", F.to_date(F.lit(as_of)).alias("as_of"),
            sigma.cast("double").alias("sigma_ann"), method.alias("method"),
        )
        .where(F.col("sigma_ann").isNotNull())
    )


def main() -> None:
    from common import GOLD, MODEL, SILVER, get_spark, read_text
    from features import market_as_of

    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--as-of", help="예측 기준일. 없으면 거래량이 있는 최신 거래일")
    args = p.parse_args()

    spark = get_spark("predict")
    for market in [args.market] if args.market else MARKETS:
        as_of = args.as_of or market_as_of(spark.read.parquet(f"{SILVER}/price_daily/market={market}"))
        day = spark.read.parquet(f"{GOLD}/features/market={market}").where(F.col("date") == F.to_date(F.lit(as_of)))
        model = read_text(spark, f"{MODEL}/{market}/har/current.json")
        # 모델이 없으면(train 전) 전 종목을 rv20으로 낸다(명세서 2.5)
        coef = json.loads(model)["b"] if model else None
        path = f"{GOLD}/vol_forecast/as_of={as_of}/market={market}"
        predict(day, coef, as_of).write.mode("overwrite").parquet(path)
        counts = {r.method: r["count"] for r in spark.read.parquet(path).groupBy("method").count().collect()}
        print(f"predict market={market} as_of={as_of} model={'yes' if coef else 'no'} rows={sum(counts.values())} {counts}")
    spark.stop()


if __name__ == "__main__":
    main()
