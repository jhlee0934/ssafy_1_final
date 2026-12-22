# ES 싱크·Kibana 대시보드 Implementation Plan (JMC-70)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 실시간 이벤트 4종과 Airflow 태스크 실행을 ES에 쌓고 Kibana 개발자 대시보드 넷을 저장소 파일로 다시 만들 수 있게 한다.

**Architecture:** Django가 `user.event`를 보낸다. `pipelines/stream/es_sink.py`(파이썬 컨슈머 하나)가 네 토픽을 bulk 색인하고 오프셋을 커밋한다. Airflow 콜백이 `pipeline-log`에 쓴다. Kibana와 1회용 `kibana-init`이 `service` 프로필에서 뜨며 `infra/kibana/dashboards.ndjson`을 불러온다.

**Tech Stack:** confluent-kafka, elasticsearch-py 8.17(airflow 이미지에 있음), Airflow 2.10.5 콜백, Kibana 8.17.4, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-22-es-sink-kibana-design.md` (근거: `docs/spec.md` 2.1, 2.6, 2.7, 4.3)

## Global Constraints

- ES·Kibana 버전 8.17.4, 보안 끔, 포트는 `127.0.0.1`에만 연다(명세서 2.1).
- 시각은 UTC ISO(`streamlib.iso_utc` 형식 `YYYY-MM-DDTHH:MM:SSZ`)(명세서 1장).
- 토픽 키는 `"{market}:{symbol}"`(명세서 2.6).
- 싱크·콜백·발행 실패가 기존 경로(알림, 배치 태스크, `POST /events`)를 실패시키지 않는다.
- 주석은 이유만, 한글, 근거가 명세서에 있으면 절 번호(CLAUDE.md).
- 구현과 달라진 명세서(2.1, 2.7, 4.3)는 같은 태스크에서 고친다.

## Review Focus

1. ES가 꺼진 채 `realtime`만 띄움 → 싱크는 죽지 않고 커밋하지 않은 채 다시 시도하며, ES가 뜨면 밀린 메시지를 넣는다. (Task 3 `test_bulk_failure_does_not_commit`)
2. 형식이 틀린 메시지(JSON 아님, 값 없음, 필드 빠짐) → 그 메시지만 건너뛰고 나머지는 넣는다(제어 토픽에서 잡이 거듭 죽던 2.6과 같은 이유). (Task 2 `test_bad_message_is_skipped`)
3. 같은 메시지를 두 번 받음(재시작) → 문서 수가 늘지 않는다. (Task 2 `test_doc_ids_are_stable`)
4. ES가 꺼진 날의 Airflow 태스크 → 콜백이 예외를 삼켜 태스크 상태가 바뀌지 않는다. (Task 4 `test_callback_swallows_es_error`)
5. Kafka가 없는 `service` 프로필에서 `POST /events` → 201이고 DB에 저장된다(기존 동작). (Task 1 `test_saves_event_when_kafka_send_fails`)

---

### Task 1: `POST /events`가 `user.event`를 보낸다

**Files:**
- Modify: `backend/feed/views.py` (`events`)
- Modify: `backend/feed/models.py` (머리말 문장), `docs/spec.md` 4.3 `POST /events` 행
- Test: `backend/feed/tests/test_events.py`

**Interfaces:**
- Consumes: `alerts.kafka.send(topic: str, key: str, value: dict) -> bool`
- Produces: `user.event` 값 `{user_key, event, market, symbol, doc_id, ts}` (`ts`는 UTC `...Z`, `doc_id`는 없으면 `null`)

- [ ] **Step 1: 실패하는 테스트**

```python
def test_publishes_user_event_after_commit(self):
    self.client.force_login(self.user)
    with mock.patch("feed.views.kafka.send") as send, self.captureOnCommitCallbacks(execute=True):
        r = self.post({"event": "open_news", "market": "kr", "symbol": "005930", "doc_id": "abc"})
    assert r.status_code == 201
    topic, key, value = send.call_args.args
    assert (topic, key) == ("user.event", "kr:005930")
    assert value == {"user_key": self.user.user_key, "event": "open_news", "market": "kr", "symbol": "005930",
                     "doc_id": "abc", "ts": UserEvent.objects.get().ts.strftime("%Y-%m-%dT%H:%M:%SZ")}

def test_saves_event_when_kafka_send_fails(self):
    self.client.force_login(self.user)
    with mock.patch("feed.views.kafka.send", return_value=False), self.captureOnCommitCallbacks(execute=True):
        r = self.post({"event": "open_disclosure", "market": "kr", "symbol": "005930"})
    assert r.status_code == 201 and UserEvent.objects.count() == 1
```

- [ ] **Step 2:** `cd backend && python -m pytest feed/tests/test_events.py -q` → 새 두 테스트 FAIL(`kafka` 속성 없음).
- [ ] **Step 3:** `events`에서 저장한 행으로 값을 만들어 `transaction.on_commit`으로 `kafka.send`를 부른다(`stoploss.publish_changes`와 같은 이유: 롤백되면 보내지 않는다). 키는 `f"{market}:{symbol}"`. "JMC-60 뒤" 주석과 `models.py` 머리말, 명세서 4.3 행의 "지금은 저장만 하고 …" 문장을 현재 동작으로 고친다(누른 횟수는 여전히 DB에서 센다).
- [ ] **Step 4:** 같은 명령 → 전부 PASS.
- [ ] **Step 5:** 커밋 `feat(backend): 활동 로그 user.event 발행 추가`

---

### Task 2: 색인 매핑과 싱크 문서 변환

**Files:**
- Create: `infra/elasticsearch/user-event.json`, `alert-event.json`, `price-stat.json`, `pipeline-log.json`
- Create: `pipelines/stream/es_sink.py` (이 태스크는 순수 함수만)
- Test: `pipelines/stream/tests/test_es_sink.py`

**Interfaces:**
- Produces:
  - `TOPIC_INDEX: dict[str, str]` = `{"user.event": "user-event", "alert.event": "alert-event", "disclosure.new": "disclosure", "price.stat": "price-stat"}`
  - `to_action(topic: str, partition: int, offset: int, value: bytes | None, now: datetime) -> dict | None` — bulk 액션 `{"_index", "_id", "_source"}`, 형식이 틀리면 `None`
  - `MAPPINGS: Path` = `infra/elasticsearch` (컨테이너 `/opt/project/infra/elasticsearch`), 파일 이름 = 색인 이름 + `.json`

매핑(모두 `"dynamic": "strict"`이 아닌 기본값, 필드는 명세서 2.6 표 + `indexed_at`):
- `user-event`: `user_key, event, market, symbol, doc_id` keyword, `ts, indexed_at` date
- `alert-event`: `alert_id, type, market, currency, symbol, user_key` keyword, `replay` boolean, `ts, indexed_at` date, `price, day_return, sigma_daily, multiple, rv_intraday, stop_price` double
- `price-stat`: `market, symbol` keyword, `ts, indexed_at` date, `price, day_return, rv_intraday` double
- `pipeline-log`: `dag, task, market, status, error` keyword(`error`는 `ignore_above: 2048`), `rows` long, `seconds` double, `ts` date

- [ ] **Step 1: 실패하는 테스트**

```python
NOW = datetime(2026, 12, 22, 0, 0, 5, tzinfo=timezone.utc)
ALERT = {"alert_id": "surge:kr:005930:2026-12-22:up", "type": "surge", "market": "kr", "symbol": "005930",
         "ts": "2026-12-22T00:00:01Z", "replay": False}

def test_doc_ids_are_stable():
    a = to_action("alert.event", 0, 10, json.dumps(ALERT).encode(), NOW)
    assert (a["_index"], a["_id"]) == ("alert-event", ALERT["alert_id"])
    assert a["_source"] == {**ALERT, "indexed_at": "2026-12-22T00:00:05Z"}
    d = to_action("disclosure.new", 0, 3, json.dumps({"market": "kr", "symbol": "005930", "source_id": "2026"}).encode(), NOW)
    assert (d["_index"], d["_id"]) == ("disclosure", "kr:005930:2026")
    u = to_action("user.event", 2, 41, json.dumps({"user_key": "k", "market": "kr", "symbol": "005930"}).encode(), NOW)
    assert u["_id"] == "2:41"
    p = to_action("price.stat", 0, 1, json.dumps({"market": "kr", "symbol": "005930", "ts": "2026-12-22T00:05:00Z"}).encode(), NOW)
    assert (p["_index"], p["_id"]) == ("price-stat", "kr:005930:2026-12-22T00:05:00Z")

@pytest.mark.parametrize("topic,value", [("alert.event", None), ("alert.event", b"not json"),
                                         ("alert.event", b"[1]"), ("disclosure.new", b'{"market": "kr"}')])
def test_bad_message_is_skipped(topic, value):
    assert to_action(topic, 0, 0, value, NOW) is None

def test_mapping_files_exist_for_sink_indices():
    for index in ("user-event", "alert-event", "price-stat", "pipeline-log"):
        assert "mappings" in json.loads((MAPPINGS / f"{index}.json").read_text(encoding="utf-8"))
```

- [ ] **Step 2:** `python -m pytest pipelines/stream/tests/test_es_sink.py -q` → FAIL(모듈 없음).
- [ ] **Step 3:** 매핑 네 파일과 `to_action`을 만든다. `_id`에 필요한 키가 빠지면(`KeyError`) `None`. `disclosure` 매핑은 기존 `disclosure.json`을 그대로 둔다(배치가 만든 별칭에 쓴다).
- [ ] **Step 4:** 같은 명령 → PASS.
- [ ] **Step 5:** 커밋 `feat(infra): ES 싱크 색인 매핑과 문서 변환 추가`

---

### Task 3: 싱크 루프와 `es-sink` 컨테이너

**Files:**
- Modify: `pipelines/stream/es_sink.py` (루프, `main`)
- Modify: `infra/docker-compose.yml` (`es-sink`), `docs/spec.md` 2.1 `realtime` 행·2.7(표에 `price-stat`, `indexed_at`, `_id` 규칙)
- Test: `pipelines/stream/tests/test_es_sink.py`

**Interfaces:**
- Consumes: `to_action`, `TOPIC_INDEX`, `MAPPINGS`, `streamlib.env`, `streamlib.heartbeat`
- Produces:
  - `ensure_indices(es) -> None` — `user-event`·`alert-event`·`price-stat`이 없으면 매핑 파일로 만든다(`disclosure`는 만들지 않는다: 배치가 별칭으로 만든다)
  - `sink_batch(es, consumer, messages: list, now: datetime, bulk=helpers.bulk) -> int` — 변환→bulk→성공 시 `consumer.commit(asynchronous=False)`, 넣은 건수 반환. bulk가 예외면 커밋하지 않고 예외를 올린다
  - `main()` — 컨슈머 그룹 `es-sink`, `auto.offset.reset=earliest`, `enable.auto.commit=False`, `consume(num_messages=500, timeout=1)` 루프, 예외 시 5초 쉬고 마지막 커밋 위치로 `seek`해 다시 읽는다(또는 컨슈머를 다시 만든다), 루프마다 `heartbeat("es_sink")`

- [ ] **Step 1: 실패하는 테스트** (가짜 메시지 객체: `topic()`, `partition()`, `offset()`, `value()`, `error()`)

```python
def test_sink_batch_indexes_then_commits():
    consumer, calls = FakeConsumer(), []
    n = sink_batch(None, consumer, [msg("alert.event", ALERT), msg("alert.event", None)], NOW,
                   bulk=lambda es, actions, **kw: calls.append(list(actions)) or (1, []))
    assert n == 1 and len(calls[0]) == 1 and consumer.commits == 1

def test_bulk_failure_does_not_commit():
    consumer = FakeConsumer()
    def boom(es, actions, **kw): raise ConnectionError("es down")
    with pytest.raises(ConnectionError):
        sink_batch(None, consumer, [msg("alert.event", ALERT)], NOW, bulk=boom)
    assert consumer.commits == 0

def test_all_bad_batch_still_commits():
    consumer = FakeConsumer()
    assert sink_batch(None, consumer, [msg("alert.event", b"x")], NOW, bulk=lambda *a, **k: pytest.fail()) == 0
    assert consumer.commits == 1
```

- [ ] **Step 2:** 같은 테스트 명령 → 새 세 테스트 FAIL.
- [ ] **Step 3:** `ensure_indices`, `sink_batch`, `main`을 만든다. `msg.error()`가 있는 메시지는 건너뛴다. compose에 `es-sink`를 `<<: *stream`으로 더한다: `entrypoint: ["python", "es_sink.py"]`, `environment`에 `KAFKA_BOOTSTRAP`·`ELASTICSEARCH_URL: http://elasticsearch:9200`, `./elasticsearch:/opt/project/infra/elasticsearch:ro` 마운트, `kafka-init` 완료 의존, heartbeat 헬스체크(`-mmin -5`). elasticsearch에는 의존을 걸지 않는다(service 프로필이라 realtime만 띄우면 없다. 싱크가 다시 시도한다). 명세서 2.1·2.7을 고친다.
- [ ] **Step 4:** 단위 테스트 PASS. 그 다음 실제 확인:
  - `docker compose -f infra/docker-compose.yml --profile service --profile realtime up -d --build es-sink elasticsearch` 후 `docker compose ... ps es-sink` → healthy
  - 리플레이(`docker compose ... run --rm --entrypoint python kis-ws replay.py --date <녹화 날짜> --speed 60`) 뒤 `curl -s 127.0.0.1:9200/alert-event/_count` → `count` > 0, `price-stat`도 > 0
  - 로그인한 사용자로 `POST /api/events` 한 번 뒤 `curl -s 127.0.0.1:9200/user-event/_count` → 1 이상
- [ ] **Step 5:** 커밋 `feat(infra): ES 싱크 컨슈머와 es-sink 컨테이너 추가`

---

### Task 4: Airflow 태스크 실행을 `pipeline-log`에 남긴다

**Files:**
- Create: `pipelines/dags/pipeline_log.py`
- Modify: `pipelines/dags/common.py` (`DEFAULT_ARGS`에 콜백 셋)
- Modify: `docs/spec.md` 2.4 또는 2.7 `pipeline-log` 행(필드 채우는 규칙)
- Test: `pipelines/dags/tests/test_pipeline_log.py`

**Interfaces:**
- Produces:
  - `log_doc(context: dict, status: str) -> dict` — `{dag, task, market, status, rows, seconds, error, ts}`
  - `_index(doc: dict) -> None` — ES에 한 건 넣는다(테스트가 바꿔 끼운다)
  - `on_success(context)`, `on_failure(context)`, `on_retry(context)` — `log_doc` 후 `_index`를 부르고 예외를 삼킨다. `status`가 각각 `success`·`failed`·`up_for_retry`
  - `DEFAULT_ARGS`에 `on_success_callback`·`on_failure_callback`·`on_retry_callback` 추가(기존 `retries`·`retry_delay` 유지)

규칙: `market`은 `dag_id`가 `_kr`/`_us`로 끝나면 그 값, 아니면 `None`. `seconds`는 `ti.duration`(없으면 `end_date − start_date`, 둘 다 없으면 `None`). `error`는 `str(context.get("exception"))`, 없으면 `None`. `rows`는 `ti.xcom_pull(task_ids=ti.task_id)`가 `rows=N` 꼴의 문자열이면 `int(N)`, 아니면 `None`. `ts`는 지금 UTC. 색인은 `ELASTICSEARCH_URL`, 없으면 `pipeline-log.json`으로 만든다. 모든 예외는 `logging.warning`만 남긴다.

- [ ] **Step 1: 실패하는 테스트** (가짜 `ti`: `dag_id`, `task_id`, `duration`, `start_date`, `end_date`, `xcom_pull`)

```python
def test_log_doc_fields():
    doc = log_doc({"ti": FakeTI("daily_kr", "silver", duration=12.5, xcom="rows=340")}, "success")
    assert {k: doc[k] for k in ("dag", "task", "market", "status", "rows", "seconds", "error")} == \
        {"dag": "daily_kr", "task": "silver", "market": "kr", "status": "success", "rows": 340, "seconds": 12.5, "error": None}

def test_rows_none_unless_marker_and_market_none_for_shared_dag():
    doc = log_doc({"ti": FakeTI("hourly_news", "news", xcom="done 3 files"), "exception": ValueError("x")}, "failed")
    assert (doc["rows"], doc["market"], doc["error"]) == (None, None, "x")

def test_callback_swallows_es_error(monkeypatch):
    monkeypatch.setattr(pipeline_log, "_index", lambda doc: (_ for _ in ()).throw(ConnectionError("down")))
    pipeline_log.on_failure({"ti": FakeTI("daily_us", "silver")})  # 예외가 나지 않는다

def test_default_args_carry_callbacks():
    assert DEFAULT_ARGS["on_failure_callback"] is pipeline_log.on_failure and DEFAULT_ARGS["retries"] == 2
```

- [ ] **Step 2:** `python -m pytest pipelines/dags/tests/test_pipeline_log.py -q`(airflow 컨테이너: `docker compose ... exec airflow-scheduler pytest /opt/project/pipelines/dags/tests -q`) → FAIL.
- [ ] **Step 3:** `pipeline_log.py`를 만들고 `common.py`에 연결한다. ES 클라이언트는 콜백 안에서 가져온다(DAG 파싱 때 elasticsearch를 불러오지 않게).
- [ ] **Step 4:** 새 테스트와 기존 `pipelines/dags/tests` 전체 PASS. 실제 확인: `airflow tasks test hourly_news <첫 태스크> <오늘>`은 콜백을 부르지 않으므로, `airflow dags trigger hourly_news` 뒤 `curl -s '127.0.0.1:9200/pipeline-log/_search?size=1&sort=ts:desc'` → 방금 태스크 문서.
- [ ] **Step 5:** 커밋 `feat(infra): Airflow 태스크 실행 pipeline-log 기록 추가`

---

### Task 5: Kibana와 대시보드 넷

**Files:**
- Modify: `infra/docker-compose.yml` (`kibana`, `kibana-init`, 머리말의 "kibana는 7단계에 더한다" 주석)
- Create: `infra/kibana/dashboards.ndjson`, `infra/kibana/import.sh`
- Modify: `docs/spec.md` 2.1(표와 kibana 문장), 2.7(대시보드 목록), README의 서비스 주소 목록(있다면)

**Interfaces:**
- Consumes: Task 2·3·4의 색인과 필드(`indexed_at`, `ts`, `type`, `replay`, `event`, `status`, `dag`)

- [ ] **Step 1:** compose에 `kibana`(`docker.elastic.co/kibana/kibana:8.17.4`, `profiles: [service]`, `ELASTICSEARCH_HOSTS: http://elasticsearch:9200`, `127.0.0.1:5601:5601`, elasticsearch healthy 의존, 헬스체크 `curl -fs http://localhost:5601/api/status | grep -q '"level":"available"'`)와 `kibana-init`(curl 이미지, `restart: "no"`, kibana healthy 의존, `import.sh`가 `POST /api/saved_objects/_import?overwrite=true`에 `kbn-xsrf: true`로 `dashboards.ndjson`을 올리고 응답의 `success`가 `true`가 아니면 실패)을 더한다.
- [ ] **Step 2:** `docker compose ... --profile service up -d kibana` → `ps`에서 kibana healthy.
- [ ] **Step 3:** Kibana 화면에서 데이터 뷰 넷(`pipeline-log`·`alert-event`·`user-event`·`price-stat`, 시간 필드 `ts`)과 대시보드 넷을 만든다.
  - 수집 실패율: DAG별 `status: failed` 비율(재시도 `up_for_retry`는 분모에서 뺀다), 최근 실패 표(`dag, task, error, ts`)
  - 처리 지연: `alert-event` 데이터 뷰의 런타임 필드 `lag_seconds = indexed_at − ts`(초), 시간별 중앙값·최댓값 선
  - 알림 발송 건수: `type`별 시간 막대, `replay`로 나눈다
  - 사용자 활동: `event`별 시간 막대, 많이 연 종목 상위 10
- [ ] **Step 4:** Saved objects에서 대시보드 넷을 "관련 객체 포함"으로 내보내 `infra/kibana/dashboards.ndjson`로 저장한다.
- [ ] **Step 5:** 다시 만들어지는지 확인: Kibana 볼륨이 없으므로(설정은 ES의 `.kibana` 색인) 대시보드를 화면에서 지운 뒤 `docker compose ... --profile service up kibana-init` → 종료 코드 0, 대시보드 넷이 다시 보이고 Task 3·4에서 쌓인 데이터로 채워진다.
- [ ] **Step 6:** 명세서 2.1·2.7과 compose 주석을 고치고 커밋 `feat(infra): Kibana 서비스와 개발자 대시보드 추가`

---

## 마무리

- [ ] `cd backend && python -m pytest -q`, `python -m pytest pipelines/stream/tests -q`, airflow 컨테이너의 `pytest /opt/project/pipelines/dags/tests -q` 모두 PASS
- [ ] 카드 완료 조건 일곱 개를 하나씩 확인해 체크하고 `self-review`로 넘긴다
