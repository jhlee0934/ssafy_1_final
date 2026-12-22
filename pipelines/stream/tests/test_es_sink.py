import json
from datetime import datetime, timezone

import pytest

from es_sink import MAPPINGS, ensure_indices, sink_batch, to_action

NOW = datetime(2026, 12, 22, 0, 0, 5, tzinfo=timezone.utc)
ALERT = {"alert_id": "surge:kr:005930:2026-12-22:up", "type": "surge", "market": "kr", "symbol": "005930",
         "ts": "2026-12-22T00:00:01Z", "replay": False}


def test_doc_ids_are_stable():
    a = to_action("alert.event", 0, 10, json.dumps(ALERT).encode(), NOW)
    assert (a["_index"], a["_id"]) == ("alert-event", ALERT["alert_id"])
    assert a["_source"] == {**ALERT, "indexed_at": "2026-12-22T00:00:05Z"}
    disc = {"market": "kr", "symbol": "005930", "source_id": "2026"}
    d = to_action("disclosure.new", 0, 3, json.dumps(disc).encode(), NOW)
    # 공시 매핑은 strict라 indexed_at을 붙이지 않는다(배치 색인과 같은 모양)
    assert (d["_index"], d["_id"], d["_source"]) == ("disclosure", "kr:005930:2026", disc)
    # Kafka 오프셋은 볼륨을 지우면 0부터 다시 시작해 옛 문서를 덮으므로 DB의 활동 id를 쓴다
    u = to_action("user.event", 2, 41, json.dumps({"id": 907, "user_key": "k", "market": "kr", "symbol": "005930"}).encode(), NOW)
    assert (u["_index"], u["_id"]) == ("user-event", "907")
    p = to_action("price.stat", 0, 1,
                  json.dumps({"market": "kr", "symbol": "005930", "ts": "2026-12-22T00:05:00Z"}).encode(), NOW)
    assert (p["_index"], p["_id"]) == ("price-stat", "kr:005930:2026-12-22T00:05:00Z")


@pytest.mark.parametrize("topic,value", [("alert.event", None), ("alert.event", b"not json"),
                                         ("alert.event", b"[1]"), ("disclosure.new", b'{"market": "kr"}'),
                                         ("user.event", b'{"user_key": "k", "market": "kr", "symbol": "005930"}'),
                                         # _id가 문자열·정수가 아니면 ES가 자동 id를 붙여 다시 읽을 때 문서가 늘어난다
                                         ("alert.event", b'{"alert_id": null}'), ("alert.event", b'{"alert_id": 3}'),
                                         ("user.event", b'{"id": true}'), ("user.event", b'{"id": "7"}'),
                                         ("unknown.topic", b"{}")])
def test_bad_message_is_skipped(topic, value):
    assert to_action(topic, 0, 0, value, NOW) is None


def test_mapping_files_exist_for_sink_indices():
    for index in ("user-event", "alert-event", "price-stat", "pipeline-log"):
        assert "mappings" in json.loads((MAPPINGS / f"{index}.json").read_text(encoding="utf-8"))


class FakeMsg:
    def __init__(self, topic, value, partition=0, offset=0):
        self._t, self._v, self._p, self._o = topic, value, partition, offset

    def topic(self):
        return self._t

    def value(self):
        return self._v

    def partition(self):
        return self._p

    def offset(self):
        return self._o

    def error(self):
        return self._err

    _err = None


class FakeConsumer:
    def __init__(self):
        self.commits = 0

    def commit(self, asynchronous=True):
        self.commits += 1


def msg(topic, value):
    return FakeMsg(topic, json.dumps(value).encode() if isinstance(value, dict) else value)


def test_sink_batch_indexes_then_commits():
    consumer, calls = FakeConsumer(), []
    n = sink_batch(None, consumer, [msg("alert.event", ALERT), msg("alert.event", None)], NOW,
                   bulk=lambda es, actions, **kw: calls.append(list(actions)) or (1, []))
    assert n == 1 and len(calls[0]) == 1 and consumer.commits == 1


def test_bulk_failure_does_not_commit():
    consumer = FakeConsumer()

    def boom(es, actions, **kw):
        raise ConnectionError("es down")

    with pytest.raises(ConnectionError):
        sink_batch(None, consumer, [msg("alert.event", ALERT)], NOW, bulk=boom)
    assert consumer.commits == 0


def test_all_bad_batch_still_commits():
    consumer = FakeConsumer()
    assert sink_batch(None, consumer, [msg("alert.event", b"x")], NOW, bulk=lambda *a, **k: pytest.fail()) == 0
    assert consumer.commits == 1


def test_ensure_indices_registers_templates_and_creates_missing():
    # 템플릿이 있어야 색인이 지워진 뒤 bulk가 자동으로 만들 때도 keyword 매핑이 붙는다
    class Indices:
        def __init__(self):
            self.created, self.templates = [], []

        def exists(self, index):
            return index == "price-stat"

        def create(self, index, **body):
            self.created.append(index)

        def put_index_template(self, name, index_patterns, template):
            self.templates.append((index_patterns, set(template)))

    class ES:
        indices = Indices()

    ensure_indices(ES)
    assert ES.indices.created == ["user-event", "alert-event"]
    assert ES.indices.templates == [(["user-event"], {"settings", "mappings"}), (["alert-event"], {"settings", "mappings"}),
                                    (["price-stat"], {"settings", "mappings"})]


def test_disclosure_dropped_when_alias_missing():
    # 별칭이 없을 때 넣으면 ES가 일반 색인 disclosure를 만들어 다음 날 배치 재색인(index_es.publish)이 매일 실패한다
    class Indices:
        def exists_alias(self, name):
            return False

    class ES:
        indices = Indices()

    consumer, calls = FakeConsumer(), []
    disc = {"market": "kr", "symbol": "005930", "source_id": "1"}
    n = sink_batch(ES, consumer, [msg("disclosure.new", disc), msg("alert.event", ALERT)], NOW,
                   bulk=lambda es, actions, **kw: calls.append(list(actions)) or (len(calls[-1]), []))
    assert [a["_index"] for a in calls[0]] == ["alert-event"] and n == 1 and consumer.commits == 1


def test_skipped_messages_are_logged(monkeypatch):
    import es_sink

    lines = []
    monkeypatch.setattr(es_sink, "log", lines.append)
    sink_batch(None, FakeConsumer(), [msg("alert.event", b"x"), msg("user.event", {"user_key": "k"})], NOW,
               bulk=lambda *a, **k: pytest.fail())
    assert lines == ["es_sink: 형식이 틀린 메시지 2건을 건너뛴다(alert.event, user.event)"]


def test_disclosure_kept_when_alias_exists():
    class Indices:
        def exists_alias(self, name):
            return True

    class ES:
        indices = Indices()

    calls = []
    sink_batch(ES, FakeConsumer(), [msg("disclosure.new", {"market": "kr", "symbol": "005930", "source_id": "1"})], NOW,
               bulk=lambda es, actions, **kw: calls.append(list(actions)) or (1, []))
    assert [a["_index"] for a in calls[0]] == ["disclosure"]


def test_disclosure_never_overwrites_batch_document(monkeypatch):
    # 배치가 넣은 문서를 뒤늦은 메시지가 덮으면 변경분 색인이 되돌리지 못한다(명세서 2.7). 이미 있으면(409) 조용히 넘어간다
    import es_sink

    class ES:
        class indices:
            exists_alias = staticmethod(lambda name: True)

    lines, consumer, calls = [], FakeConsumer(), []
    monkeypatch.setattr(es_sink, "log", lines.append)
    sink_batch(ES, consumer, [msg("disclosure.new", {"market": "kr", "symbol": "005930", "source_id": "1"})], NOW,
               bulk=lambda es, actions, **kw: calls.extend(actions) or (0, [{"create": {"status": 409}}]))
    assert calls[0]["_op_type"] == "create" and lines == [] and consumer.commits == 1


def kafka_error(topic=None):
    m = FakeMsg(topic, None)
    m._err = "_PARTITION_EOF"
    return m


def test_kafka_errors_logged_apart_and_not_committed_alone(monkeypatch):
    # 정상 메시지가 하나도 없으면 커밋할 오프셋이 없어 librdkafka가 _NO_OFFSET으로 실패한다
    import es_sink

    lines, consumer = [], FakeConsumer()
    monkeypatch.setattr(es_sink, "log", lines.append)
    assert sink_batch(None, consumer, [kafka_error()], NOW, bulk=lambda *a, **k: pytest.fail()) == 0
    assert consumer.commits == 0 and lines == ["es_sink: Kafka 오류 1건: _PARTITION_EOF"]


@pytest.mark.parametrize("status", [429, 503, None])
def test_transient_bulk_rejection_does_not_commit_and_says_why(monkeypatch, status):
    # 429(과부하)·5xx(샤드 미할당)는 다시 넣으면 들어간다. 커밋하면 잃는다. status가 없으면 helpers처럼 500으로 본다
    import es_sink

    lines, consumer = [], FakeConsumer()
    monkeypatch.setattr(es_sink, "log", lines.append)
    item = {"_index": "alert-event", "_id": "a", "error": {"type": "unavailable_shards_exception", "reason": "r"}}
    if status is not None:
        item["status"] = status
    with pytest.raises(RuntimeError, match="unavailable_shards_exception"):
        sink_batch(None, consumer, [msg("alert.event", ALERT)], NOW, bulk=lambda *a, **k: (0, [{"index": item}]))
    assert consumer.commits == 0 and any("unavailable_shards_exception" in line for line in lines)


def test_mixed_kafka_error_and_valid_message_commits():
    consumer = FakeConsumer()
    sink_batch(None, consumer, [kafka_error("alert.event"), msg("alert.event", ALERT)], NOW,
               bulk=lambda *a, **k: (1, []))
    assert consumer.commits == 1


def test_mapping_rejection_is_logged_with_count_and_committed(monkeypatch):
    import es_sink

    lines, consumer = [], FakeConsumer()
    monkeypatch.setattr(es_sink, "log", lines.append)
    bad = [{"index": {"_id": str(i), "status": 400, "error": {"type": "mapper_parsing_exception"}}} for i in range(7)]
    sink_batch(None, consumer, [msg("alert.event", ALERT)], NOW, bulk=lambda *a, **k: (0, bad))
    assert consumer.commits == 1
    assert lines[0] == "es_sink: 색인이 거부한 문서 7건(앞 5건을 남긴다)" and len(lines) == 6
