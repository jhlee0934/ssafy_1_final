"""Flink 알림 잡(명세서 2.6). price.tick에서 급변·손절선을 감지해 alert.event로, 5분 구간 통계를 price.stat으로 보낸다.

realtime 프로필의 flink-alert-job 컨테이너가 `flink run -py ... -pyfs pipelines/flink`로 제출한다. 판정은 alert_logic.py에 있다.
"""
import json
import os

from pyflink.common import Duration, Row, Types, WatermarkStrategy
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common.watermark_strategy import TimestampAssigner
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import KafkaOffsetsInitializer, KafkaSource
from pyflink.datastream.formats.json import JsonRowDeserializationSchema
from pyflink.datastream.functions import KeyedCoProcessFunction, RuntimeContext
from pyflink.datastream.state import ValueStateDescriptor
from pyflink.table import StreamTableEnvironment

import alert_logic as logic

BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")
OUT = Types.ROW_NAMED(["topic", "k", "v"], [Types.STRING(), Types.STRING(), Types.STRING()])
KV = Types.ROW_NAMED(["k", "v"], [Types.STRING(), Types.STRING()])
REF = Types.ROW_NAMED(["market", "symbol", "sigma_ann"], [Types.STRING(), Types.STRING(), Types.DOUBLE()])
STOP = Types.ROW_NAMED(["market", "symbol", "user_key", "stop_price"],
                       [Types.STRING(), Types.STRING(), Types.STRING(), Types.DOUBLE()])


def source(topic: str, offsets, deserializer=None) -> KafkaSource:
    return (KafkaSource.builder()
            .set_bootstrap_servers(BOOTSTRAP)
            .set_topics(topic)
            .set_group_id("alert-job")
            .set_starting_offsets(offsets)
            .set_value_only_deserializer(deserializer or SimpleStringSchema())
            .build())


def control_source(topic: str, row_type) -> KafkaSource:
    # compact 토픽은 처음부터 다시 읽으므로, 값 없는 레코드(tombstone)나 틀린 값 하나에 SimpleStringSchema가
    # 예외를 내면 재시작마다 같은 레코드에서 죽는다. 파싱 오류를 건너뛰는 JSON 행 역직렬화로 읽는다
    rows = JsonRowDeserializationSchema.builder().type_info(row_type).ignore_parse_errors().build()
    return source(topic, KafkaOffsetsInitializer.earliest(), rows)


class TickTime(TimestampAssigner):
    def extract_timestamp(self, value, record_timestamp) -> int:
        return logic.ts_ms(value["ts"])


def out(topic: str, msg: dict) -> Row:
    return Row(topic, logic.key_of(msg), json.dumps(msg, ensure_ascii=False))


class AlertFunction(KeyedCoProcessFunction):
    def open(self, runtime_context: RuntimeContext):
        # 명세서 2.6 3번의 종목 상태를 dataclass 한 덩어리로 둔다(구독 상한 40종목이라 피클 비용은 작다)
        self.state = runtime_context.get_state(ValueStateDescriptor("symbol", Types.PICKLED_BYTE_ARRAY()))

    def _load(self) -> logic.SymbolState:
        return self.state.value() or logic.SymbolState()

    def process_element1(self, tick, ctx):
        s = self._load()
        alerts, stats, timer = logic.on_tick(s, tick)
        self.state.update(s)
        if timer is not None:
            ctx.timer_service().register_event_time_timer(timer)
        for a in alerts:
            yield out("alert.event", a)
        for st in stats:
            yield out("price.stat", st)

    def process_element2(self, control, ctx):
        s = self._load()
        logic.on_control(s, control)
        self.state.update(s)
        return iter(())

    def on_timer(self, timestamp: int, ctx):
        s = self._load()
        st = logic.close_bucket(s, timestamp)
        self.state.update(s)
        if st is not None:
            yield out("price.stat", st)


def parsed(stream, parse):
    def flat(raw):
        msg = parse(raw)
        if msg is not None:
            yield msg
    return stream.flat_map(flat, output_type=Types.PICKLED_BYTE_ARRAY())


def main() -> None:
    env = StreamExecutionEnvironment.get_execution_environment()
    t_env = StreamTableEnvironment.create(env)

    # 체크포인트가 없어 다시 뜨면 틱은 최신부터, compact 제어 토픽은 처음부터 읽어 σ·손절선을 복구한다
    ticks = parsed(env.from_source(source("price.tick", KafkaOffsetsInitializer.latest()),
                                   WatermarkStrategy.no_watermarks(), "price.tick"), logic.parse_tick)
    ticks = ticks.assign_timestamps_and_watermarks(
        WatermarkStrategy.for_bounded_out_of_orderness(Duration.of_seconds(5)).with_timestamp_assigner(TickTime()))

    # 두 입력 연산자의 워터마크는 작은 쪽을 따른다. 조용한 제어 스트림을 유휴로 빼지 않으면 5분 타이머가 돌지 않는다
    idle = WatermarkStrategy.for_monotonous_timestamps().with_idleness(Duration.of_seconds(10))
    refs = parsed(env.from_source(control_source("ref.instrument", REF), idle, "ref.instrument"),
                  lambda row: logic.parse_control(row.as_dict(), "ref"))
    stops = parsed(env.from_source(control_source("rule.stoploss", STOP), idle, "rule.stoploss"),
                   lambda row: logic.parse_control(row.as_dict(), "stop"))

    results = (ticks.connect(refs.union(stops))
               .key_by(logic.key_of, logic.key_of, key_type=Types.STRING())
               .process(AlertFunction(), output_type=OUT))

    # DataStream Kafka 싱크의 키 스키마는 원소 전체를 직렬화해 키 필드만 뽑지 못한다. raw 키·값 테이블로 보낸다
    statements = t_env.create_statement_set()
    for topic, table in (("alert.event", "alert_event"), ("price.stat", "price_stat")):
        t_env.execute_sql(f"""
            CREATE TEMPORARY TABLE {table} (k STRING, v STRING) WITH (
              'connector' = 'kafka',
              'topic' = '{topic}',
              'properties.bootstrap.servers' = '{BOOTSTRAP}',
              'key.format' = 'raw',
              'key.fields' = 'k',
              'value.format' = 'raw',
              'value.fields-include' = 'EXCEPT_KEY'
            )""")
        rows = (results.filter(lambda r, t=topic: r[0] == t)
                .map(lambda r: Row(r[1], r[2]), output_type=KV))
        statements.add_insert(table, t_env.from_data_stream(rows))
    statements.attach_as_datastream()
    env.execute("alert_job")


if __name__ == "__main__":
    main()
