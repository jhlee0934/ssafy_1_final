"""gold/vol_forecast → Kafka `ref.instrument` (명세서 2.5·2.6). 종목별 sigma_ann을 실시간 경로(Flink 급변 판단)에 넘긴다.

종목 수가 시장당 수천 개라 드라이버로 모아 파이썬 클라이언트로 보낸다(index_es.py와 같은 방식).
Spark Kafka 커넥터 jar를 이미지에 더하지 않아도 된다. ref.instrument는 compact 토픽이라 매일 전 종목을 다시 보내도
종목마다 마지막 값만 남는다.

실행 예(컨테이너 안):
    spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/publish_ref.py --market kr
"""
import argparse
import json
import os

from pyspark.sql import DataFrame

from common import GOLD, get_spark, gold_as_of

TOPIC = "ref.instrument"


def ref_messages(df: DataFrame) -> list[dict]:
    rows = df.select("market", "symbol", "as_of", "sigma_ann").orderBy("symbol").collect()
    return [
        {"market": r.market, "symbol": r.symbol, "sigma_ann": float(r.sigma_ann), "as_of": r.as_of.isoformat()}
        for r in rows
    ]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--market", choices=["kr", "us"], required=True)
    p.add_argument("--as-of", help="보낼 예측의 as_of. 없으면 그 시장 최신")
    args = p.parse_args()

    spark = get_spark(f"publish_ref_{args.market}")
    as_of = gold_as_of(spark, "vol_forecast", args.market, args.as_of)
    if as_of is None:
        # 다른 로더와 같다(설계 5.6): 맞는 gold가 없으면 실패하지 않고 건너뛴다
        print(f"publish_ref market={args.market} skipped: no gold")
        spark.stop()
        return
    msgs = ref_messages(spark.read.parquet(f"{GOLD}/vol_forecast/as_of={as_of}/market={args.market}"))
    spark.stop()

    # pipelines/stream/streamlib.Sender는 가져오지 않는다: Spark 잡은 pipelines/spark만 경로에 둔다
    from confluent_kafka import Producer

    producer = Producer({"bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")})
    for m in msgs:
        # 명세서 2.6: 키는 "{market}:{symbol}"
        producer.produce(TOPIC, key=f"{m['market']}:{m['symbol']}".encode(), value=json.dumps(m).encode())
        producer.poll(0)
    left = producer.flush(30)
    print(f"publish_ref market={args.market} as_of={as_of} sent={len(msgs) - left}")
    if left:
        raise SystemExit(f"publish_ref: {left}건을 보내지 못했다. realtime 프로필(kafka)이 떠 있는지 본다")


if __name__ == "__main__":
    main()
