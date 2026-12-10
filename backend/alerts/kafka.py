"""Django 쪽 Kafka 발행. 서비스 프로필만 띄우면 Kafka가 없으므로 실패해도 요청을 막지 않는다."""
import json
import logging

from django.conf import settings

logger = logging.getLogger(__name__)
_producer = None


def _get():
    global _producer
    if _producer is None:
        from confluent_kafka import Producer

        # 브로커가 없으면 5초 뒤 그 메시지를 버린다(기본 5분 동안 쌓아 두지 않게)
        _producer = Producer({"bootstrap.servers": settings.KAFKA_BOOTSTRAP, "message.timeout.ms": 5000})
    return _producer


def _delivered(err, msg) -> None:
    if err is not None:
        logger.warning("kafka delivery failed: topic=%s key=%s: %s", msg.topic(), msg.key(), err)


def send(topic: str, key: str, value: dict) -> bool:
    try:
        p = _get()
        p.produce(topic, key=key.encode(), value=json.dumps(value, ensure_ascii=False).encode(), on_delivery=_delivered)
        # 전송을 기다리지 않는다(요청을 붙잡지 않게). 앞서 보낸 것의 결과 콜백만 돌린다
        p.poll(0)
        return True
    except Exception:
        logger.warning("kafka send failed: topic=%s key=%s", topic, key, exc_info=True)
        return False


def flush(timeout: float = 10) -> None:
    if _producer is not None:
        _producer.flush(timeout)
