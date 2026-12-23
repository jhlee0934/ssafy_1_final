"""태스크 실행 한 건을 ES pipeline-log 색인에 남기는 Airflow 콜백 (명세서 2.7). Kibana '수집 실패율'의 재료다."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

INDEX = "pipeline-log"
MAPPING = Path("/opt/project/infra/elasticsearch/pipeline-log.json")
# BashOperator는 출력 마지막 줄을 XCom으로 남긴다. 처리 행 수를 따로 받을 길이 없어 그 줄에 rows=N이 있는 태스크만 채운다
ROWS = re.compile(r"\brows=(\d+)\b")
_es = None


def log_doc(context: dict, status: str) -> dict:
    ti = context["ti"]
    seconds = ti.duration
    if seconds is None and ti.start_date and ti.end_date:
        seconds = (ti.end_date - ti.start_date).total_seconds()
    try:
        out = ti.xcom_pull(task_ids=ti.task_id)
    except Exception:
        out = None
    m = ROWS.search(out) if isinstance(out, str) else None
    tail = ti.dag_id.rsplit("_", 1)[-1]
    exc = context.get("exception")
    return {"dag": ti.dag_id, "task": ti.task_id, "market": tail if tail in ("kr", "us") else None, "status": status,
            "rows": int(m.group(1)) if m else None, "seconds": seconds, "error": str(exc) if exc is not None else None,
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def _index(doc: dict) -> None:
    global _es
    if _es is None:
        # DAG 파일을 읽을 때 elasticsearch를 불러오지 않게 콜백이 처음 돌 때 만든다
        from elasticsearch import BadRequestError, Elasticsearch

        # 재시도하지 않는다: ES가 멈췄을 때 기본 3회 재시도면 콜백이 태스크를 20초 가까이 붙잡는다
        es = Elasticsearch(os.environ["ELASTICSEARCH_URL"], request_timeout=5, max_retries=0)
        if not es.indices.exists(index=INDEX):
            try:
                es.indices.create(index=INDEX, **json.loads(MAPPING.read_text(encoding="utf-8")))
            except BadRequestError as e:
                # 처음 빈 ES에서 병렬 태스크 둘이 동시에 만들면 진 쪽이 받는다. 다른 400(매핑 오류)을 삼키면
                # 다음 index가 동적 매핑으로 색인을 만들어 Kibana 집계가 깨지므로 그것만 넘어간다
                if e.error != "resource_already_exists_exception":
                    raise
        # 색인을 확인한 뒤에 둔다. 생성이 실패하면 다음 콜백이 다시 확인한다
        _es = es
    _es.index(index=INDEX, document=doc)


def _record(context: dict, status: str) -> None:
    # ES가 꺼진 날에도 태스크 결과가 바뀌면 안 된다. 기록 실패는 경고만 남긴다
    try:
        _index(log_doc(context, status))
    except Exception as e:
        logging.warning("pipeline-log 기록 실패: %r", e)


def on_success(context: dict) -> None:
    _record(context, "success")


def on_failure(context: dict) -> None:
    _record(context, "failed")


def on_retry(context: dict) -> None:
    _record(context, "up_for_retry")
