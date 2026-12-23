#!/usr/bin/env bash
# 명세서 2.6의 토픽을 만들고 설정을 맞춘다. kafka-init 컨테이너가 realtime 프로필을 띄울 때마다 돈다.
# 이미 있는 토픽은 --if-not-exists로 건너뛰고, 설정은 kafka-configs로 다시 적어 표를 고치면 다음 기동에 반영된다.
set -euo pipefail

BOOTSTRAP=kafka:9092
BIN=/opt/kafka/bin
DAY=86400000
WEEK=604800000

# 토픽 이름과 설정. 파티션은 1: 브로커가 1대이고 Flink 잡 병렬도도 1이라 나눠도 얻는 것이 없다
TOPICS=(
  "price.tick retention.ms=$DAY"
  "disclosure.new retention.ms=$WEEK"
  "ref.instrument cleanup.policy=compact"
  "rule.stoploss cleanup.policy=compact"
  "alert.event retention.ms=$WEEK"
  "price.stat retention.ms=$DAY"
  "user.event retention.ms=$WEEK"
)

for entry in "${TOPICS[@]}"; do
  read -r name config <<< "$entry"
  "$BIN/kafka-topics.sh" --bootstrap-server "$BOOTSTRAP" --create --if-not-exists \
    --topic "$name" --partitions 1 --replication-factor 1 --config "$config"
  "$BIN/kafka-configs.sh" --bootstrap-server "$BOOTSTRAP" --alter \
    --entity-type topics --entity-name "$name" --add-config "$config"
done

"$BIN/kafka-topics.sh" --bootstrap-server "$BOOTSTRAP" --list
