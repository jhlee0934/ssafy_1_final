import sys

import pytest
from datetime import datetime, timezone
from pathlib import Path

DAGS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DAGS))

import pipeline_log  # noqa: E402
from common import DEFAULT_ARGS  # noqa: E402
from pipeline_log import log_doc  # noqa: E402


class FakeTI:
    def __init__(self, dag_id, task_id, duration=None, xcom=None, start=None, end=None):
        self.dag_id, self.task_id, self.duration = dag_id, task_id, duration
        self.start_date, self.end_date, self._xcom = start, end, xcom

    def xcom_pull(self, task_ids=None):
        return self._xcom


def test_log_doc_fields():
    doc = log_doc({"ti": FakeTI("daily_kr", "silver", duration=12.5, xcom="rows=340")}, "success")
    assert {k: doc[k] for k in ("dag", "task", "market", "status", "rows", "seconds", "error")} == \
        {"dag": "daily_kr", "task": "silver", "market": "kr", "status": "success", "rows": 340, "seconds": 12.5,
         "error": None}
    assert doc["ts"].endswith("Z")


def test_rows_none_unless_marker_and_market_none_for_shared_dag():
    doc = log_doc({"ti": FakeTI("hourly_news", "news", xcom="done 3 files"), "exception": ValueError("x")}, "failed")
    assert (doc["rows"], doc["market"], doc["error"], doc["seconds"]) == (None, None, "x", None)


def test_seconds_from_dates_when_duration_missing():
    start, end = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc), datetime(2026, 12, 22, 0, 1, 30, tzinfo=timezone.utc)
    assert log_doc({"ti": FakeTI("daily_us", "silver", start=start, end=end)}, "up_for_retry")["seconds"] == 90.0


def test_callback_swallows_es_error(monkeypatch):
    def down(doc):
        raise ConnectionError("down")

    monkeypatch.setattr(pipeline_log, "_index", down)
    pipeline_log.on_failure({"ti": FakeTI("daily_us", "silver")})


def test_callbacks_pass_status(monkeypatch):
    seen = []
    monkeypatch.setattr(pipeline_log, "_index", lambda doc: seen.append(doc["status"]))
    for cb in (pipeline_log.on_success, pipeline_log.on_failure, pipeline_log.on_retry):
        cb({"ti": FakeTI("daily_kr", "silver")})
    assert seen == ["success", "failed", "up_for_retry"]


def test_default_args_carry_callbacks():
    assert DEFAULT_ARGS["on_success_callback"] is pipeline_log.on_success
    assert DEFAULT_ARGS["on_failure_callback"] is pipeline_log.on_failure
    assert DEFAULT_ARGS["on_retry_callback"] is pipeline_log.on_retry
    assert DEFAULT_ARGS["retries"] == 2


def test_rows_found_inside_last_line():
    # Spark 잡은 "features market=kr rows=123 off_calendar=0" 꼴로 끝난다
    ti = FakeTI("daily_kr", "features", xcom="features market=kr rows=123 off_calendar=0")
    assert log_doc({"ti": ti}, "success")["rows"] == 123
    assert log_doc({"ti": FakeTI("daily_kr", "x", xcom="arrows=5")}, "success")["rows"] is None


class _BadRequest(Exception):
    def __init__(self, error):
        self.error = error


def _fake_es(monkeypatch, create_error=None):
    made = {"docs": []}

    class Indices:
        def exists(self, index):
            return False

        def create(self, index, **body):
            made["create"] = made.get("create", 0) + 1
            if create_error:
                raise _BadRequest(create_error)

    class ES:
        indices = Indices()

        def __init__(self, url, **kw):
            made["kw"] = kw

        def index(self, index, document):
            made["docs"].append(document)

    import elasticsearch
    monkeypatch.setattr(elasticsearch, "Elasticsearch", ES)
    monkeypatch.setattr(elasticsearch, "BadRequestError", _BadRequest)
    monkeypatch.setattr(pipeline_log, "_es", None)
    monkeypatch.setenv("ELASTICSEARCH_URL", "http://es:9200")
    return made


def test_index_creation_race_is_tolerated_without_retries(monkeypatch):
    # 처음 빈 ES에서 병렬 태스크 둘이 동시에 만들면 진 쪽이 resource_already_exists를 받는다. 문서는 그대로 쓴다
    made = _fake_es(monkeypatch, "resource_already_exists_exception")
    pipeline_log._index({"dag": "d"})
    assert made["kw"]["max_retries"] == 0 and made["create"] == 1 and made["docs"] == [{"dag": "d"}]


def test_other_create_error_is_raised_and_retried_next_time(monkeypatch):
    # 매핑 오류를 삼키면 다음 index가 동적 매핑으로 색인을 만들어 Kibana 집계가 깨진다
    made = _fake_es(monkeypatch, "mapper_parsing_exception")
    with pytest.raises(_BadRequest):
        pipeline_log._index({"dag": "d"})
    with pytest.raises(_BadRequest):
        pipeline_log._index({"dag": "d"})
    assert made["create"] == 2 and made["docs"] == []
