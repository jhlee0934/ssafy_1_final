"""실시간 토픽을 ES 색인에 넣는 컨슈머 (명세서 2.7). Kibana 개발자 대시보드의 재료다.

user.event·alert.event·disclosure.new·price.stat을 한 컨슈머 그룹으로 읽어 bulk로 넣고, 넣은 뒤에 오프셋을 커밋한다.
같은 메시지를 다시 받아도 문서가 늘지 않게 _id를 메시지에서 정한다(재시작하면 마지막 커밋 뒤부터 다시 읽는다).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from streamlib import env, heartbeat, iso_utc, log

TOPIC_INDEX = {"user.event": "user-event", "alert.event": "alert-event", "disclosure.new": "disclosure",
               "price.stat": "price-stat"}
# 컨테이너에서는 infra/elasticsearch를 /opt/project/infra/elasticsearch에 붙인다(index_es.py와 같은 파일)
MAPPINGS = Path(__file__).resolve().parents[2] / "infra" / "elasticsearch"


def _key(v: dict, field: str, kind: type) -> str:
    # _id가 null·다른 타입이면 ES가 거부하거나 자동 id를 붙여, 다시 읽을 때 문서가 늘어난다
    x = v[field]
    if not isinstance(x, kind) or isinstance(x, bool) or x == "":
        raise KeyError(field)
    return str(x)


def _doc_id(topic: str, partition: int, offset: int, v: dict) -> str:
    if topic == "alert.event":
        return _key(v, "alert_id", str)
    if topic == "disclosure.new":
        # 배치 색인(index_es.py main_disclosure)과 같은 _id라, DB에 실린 뒤 배치 색인이 같은 문서를 덮는다
        return f"{v['market']}:{v['symbol']}:{v['source_id']}"
    if topic == "price.stat":
        return f"{v['market']}:{v['symbol']}:{v['ts']}"
    # 활동은 DB 행 id(POST /events가 넣는다). 파티션·오프셋은 Kafka 볼륨을 지우면 0부터 다시 시작해 옛 문서를 덮는다
    return _key(v, "id", int)


def to_action(topic: str, partition: int, offset: int, value: bytes | None, now: datetime) -> dict | None:
    """bulk 액션 하나. 형식이 틀린 메시지는 None(그 메시지 하나 때문에 싱크가 거듭 멈추지 않게 건너뛴다)."""
    index = TOPIC_INDEX.get(topic)
    if index is None or value is None:
        return None
    try:
        v = json.loads(value)
        if not isinstance(v, dict):
            return None
        _id = _doc_id(topic, partition, offset, v)
    except (ValueError, KeyError):
        return None
    # 공시 매핑은 strict이고 배치 문서와 모양이 같아야 해서 indexed_at을 붙이지 않는다. 처리 지연은 알림만 본다
    if topic == "disclosure.new":
        # 없을 때만 넣는다: 배치 색인은 DB에서 바뀐 공시만 다시 넣으므로(명세서 2.7), 배치가 넣은 문서를 뒤늦은 메시지가
        # 덮으면 되돌릴 기회가 없다
        return {"_op_type": "create", "_index": index, "_id": _id, "_source": v}
    return {"_index": index, "_id": _id, "_source": {**v, "indexed_at": iso_utc(now)}}


OWN_INDICES = ("user-event", "alert-event", "price-stat")


def ensure_indices(es) -> None:
    for index in OWN_INDICES:
        body = json.loads((MAPPINGS / f"{index}.json").read_text(encoding="utf-8"))
        # 싱크가 한가한 사이 service 프로필만 다시 올려 색인이 사라지면 bulk가 동적 매핑으로 자동 생성한다(text가 되어
        # Kibana 집계가 깨진다). 템플릿이 있으면 자동 생성에도 이 매핑이 붙는다
        es.indices.put_index_template(name=f"jmc-{index}", index_patterns=[index], template=body)
        if not es.indices.exists(index=index):
            es.indices.create(index=index, **body)


def _without_orphan_disclosure(es, actions: list[dict]) -> list[dict]:
    # disclosure는 배치(index_es.py)가 별칭으로 만든다. 별칭이 없을 때 넣으면 ES가 같은 이름의 일반 색인을 자동으로 만들어
    # 다음 배치 색인이 "별칭이 아니라 색인이다"로 매일 실패한다. 별칭이 생기기 전 공시는 버린다(배치가 다시 넣는다)
    if not any(a["_index"] == "disclosure" for a in actions) or es.indices.exists_alias(name="disclosure"):
        return actions
    log("es_sink: disclosure 별칭이 없어 공시를 넣지 않는다(index_disclosure가 돈 뒤부터 넣는다)")
    return [a for a in actions if a["_index"] != "disclosure"]


def sink_batch(es, consumer, messages: list, now: datetime, bulk=None) -> int:
    """변환해 넣고 커밋한다. bulk가 예외이거나 다시 넣으면 들어갈 거부가 있으면 커밋하지 않고 올린다
    (다시 떠서 같은 메시지를 다시 읽는다. _id가 같아 이미 들어간 문서는 늘지 않는다)."""
    actions, skipped, kafka_errors = [], [], []
    for m in messages:
        if m.error() is not None:
            kafka_errors.append(str(m.error()))
            continue
        a = to_action(m.topic(), m.partition(), m.offset(), m.value(), now)
        if a is None:
            skipped.append(m.topic() or "?")
        else:
            actions.append(a)
    if kafka_errors:
        log(f"es_sink: Kafka 오류 {len(kafka_errors)}건: {', '.join(sorted(set(kafka_errors)))}")
    if skipped:
        # 명세서 2.7: 건너뛴 것을 남긴다. id 없는 옛 user.event처럼 소리 없이 빠지면 대시보드가 빈 까닭을 모른다
        log(f"es_sink: 형식이 틀린 메시지 {len(skipped)}건을 건너뛴다({', '.join(sorted(set(skipped)))})")
    if actions:
        actions = _without_orphan_disclosure(es, actions)
    ok = 0
    if actions:
        if bulk is None:
            from elasticsearch import helpers
            bulk = helpers.bulk
        ok, errors = bulk(es, actions, raise_on_error=False)
        # 이미 있는 공시(create의 409)는 실패가 아니다
        errors = [e for e in errors if e.get("create", {}).get("status") != 409]
        # status가 없으면 helpers.bulk처럼 500으로 본다
        statuses = [next(iter(e.values()), {}).get("status", 500) for e in errors]
        # 429(과부하)·5xx는 다시 넣으면 들어간다. 커밋하지 않고 올려 다시 읽게 한다.
        # 원인(red 색인, 디스크 블록)이 오래가면 같은 묶음을 계속 다시 읽으므로 로그에 원인을 남긴다
        if any(st == 429 or st >= 500 for st in statuses):
            for e in errors[:5]:
                log(f"es_sink 색인 거부: {e}")
            first = next(iter(errors[0].values()), {})
            raise RuntimeError(f"es_sink: 일시적 색인 거부 {len(errors)}건, 다시 읽는다 "
                               f"(첫 건 {first.get('_index')} {first.get('status', 500)} {first.get('error')})")
        # 매핑 오류 같은 4xx는 다시 넣어도 거부된다. 묶음 전체를 끝없이 되풀이하지 않게 기록만 하고 넘어간다
        if errors:
            log(f"es_sink: 색인이 거부한 문서 {len(errors)}건(앞 5건을 남긴다)")
            for e in errors[:5]:
                log(f"es_sink 색인 실패: {e}")
    # Kafka 오류만 받은 묶음은 커밋할 오프셋이 없어 commit이 _NO_OFFSET으로 실패한다
    if len(kafka_errors) < len(messages):
        consumer.commit(asynchronous=False)
    return ok


def _consumer(bootstrap: str):
    from confluent_kafka import Consumer

    c = Consumer({"bootstrap.servers": bootstrap, "group.id": "es-sink", "auto.offset.reset": "earliest",
                  "enable.auto.commit": False})
    c.subscribe(list(TOPIC_INDEX))
    return c


def main() -> None:
    from elasticsearch import Elasticsearch

    cfg = env()
    bootstrap, url = cfg.get("KAFKA_BOOTSTRAP", "127.0.0.1:9094"), cfg.get("ELASTICSEARCH_URL", "http://127.0.0.1:9200")
    log(f"es_sink: {bootstrap} -> {url} {list(TOPIC_INDEX)}")
    while True:
        consumer = _consumer(bootstrap)
        try:
            es = Elasticsearch(url, request_timeout=30)
            ensure_indices(es)
            while True:
                heartbeat("es_sink")
                messages = consumer.consume(num_messages=500, timeout=1)
                if messages:
                    sink_batch(es, consumer, messages, datetime.now(timezone.utc))
        except Exception as e:
            # ES가 꺼진 채 realtime만 띄운 경우도 여기로 온다. 컨슈머를 닫고 다시 만들면 마지막 커밋 뒤부터 다시 읽는다
            log(f"es_sink 실패, 5초 뒤 다시: {e!r}")
            heartbeat("es_sink")
            time.sleep(5)
        finally:
            consumer.close()


if __name__ == "__main__":
    main()
