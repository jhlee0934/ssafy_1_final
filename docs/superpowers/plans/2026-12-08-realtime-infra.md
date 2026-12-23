# 실시간 인프라·프로듀서·리플레이 구현 계획 (JMC-60)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `realtime` 프로필로 Kafka·Flink가 뜨고, 국내 실시간 체결가가 `price.tick`으로 들어오며 녹화되고, 장이 닫힌 시간에는 녹화 파일을 리플레이로 다시 흘린다. 신규 공시는 `disclosure.new`, 종목별 예측 변동성은 `ref.instrument`로 나간다.

**Architecture:** Compose에 `realtime` 프로필(Kafka KRaft 1대, 토픽 생성 일회성 컨테이너, Flink jobmanager·taskmanager, 상시 프로듀서 `kis-ws`·`dart-poll`)을 더한다. 프로듀서는 `pipelines/stream/`의 파이썬 스크립트이고 Airflow 이미지를 그대로 쓴다(Python 3.11·수집 의존성이 이미 들어 있다). KIS 토큰·DART 호출·희석성 판별은 `pipelines/collect/`의 것을 불러 쓰고 다시 짜지 않는다. `publish_ref`는 Spark 잡으로 gold `vol_forecast`를 드라이버로 모아 Kafka에 보내고, 일일 DAG의 곁가지로 붙는다.

**Tech Stack:** Docker Compose, Apache Kafka 3.9.0(KRaft), Flink 1.20.1(PyFlink 이미지, Kafka 커넥터 jar), Python 3.11, `confluent-kafka`, `websockets`, `psycopg`(3), PySpark 3.5.4, Airflow 2.10.5, KIS WebSocket(시세 구독만), DART Open API.

**Spec:** `docs/spec.md` 1(공통 규약), 2.1(인프라), 2.4(DAG의 `publish_ref`), 2.6(토픽·프로듀서), 7(KIS 구독 한도·약관). 노션 카드 JMC-60. 별도 설계 문서는 없고 아래 '결정'이 설계를 대신한다.

## 결정

- **녹화 파일 한 줄은 `price.tick` 값 그대로다.** KIS 원문 프레임이 아니라 파싱한 JSON을 적는다. 리플레이가 파서를 다시 거치지 않고, Flink가 받는 모양과 녹화 모양이 같다.
- **틱의 `ts`는 체결 시각**(KIS `STCK_CNTG_HOUR`, KST)을 그날 날짜에 붙여 UTC로 바꾼 값이다. 받은 시각이 아니다. Flink가 이벤트 시각으로 쓴다(2.6 Flink 1번).
- **구독 상한은 40종목**(`MAX_SUBS`)이다. KIS는 한 세션 실시간 등록을 41건으로 안내한다(Task 7에서 확인해 명세서 7장에 적는다). 순서는 보유자 수 → 관심 등록자 수 → 종목코드.
- **`kis_ws`는 장 시간 앞뒤 10분에만 접속한다.** `calendar_kr.csv`의 `open_utc − 10분 ~ close_utc + 10분`. 밖에서는 5분마다 깨어 heartbeat만 남긴다.
- **`dart_poll`은 직전 거래일부터 오늘까지를 조회한다.** 장 마감 뒤(16~18시)에 나온 공시와 금요일 저녁 공시를 다음 거래일 첫 조회에서 놓치지 않기 위해서다. 본 접수번호는 `data/stream/dart_seen.txt` 한 파일에 두고, 접수번호 앞 8자리(접수일)가 7일보다 오래된 줄은 지운다. **파일이 없으면(첫 실행) 받은 목록을 모두 본 것으로 적고 하나도 보내지 않는다**(어제 공시가 한꺼번에 알림으로 나가는 것을 막는다). 조회 구간은 장중(`open_utc ~ close_utc`)이고 `--once`는 시간과 관계없이 한 번만 돈다.
- **`disclosure.new`의 값은 배치(`silver.disclosure`·`load_service_db`)가 `batch_disclosure`에 넣는 값과 같게 만든다.** 유형 A·B만, 코스피(Y)·코스닥(K) 상장사만, `form`은 제목에서 앞 `[...]`과 끝 `(...)`을 뗀 이름, `filed_at`은 `rcept_dt`의 KST 0시를 UTC로, `url`은 `https://dart.fss.or.kr/dsaf001/main.do?rcpNo=<rcept_no>`, `event_type`은 희석성 원공시면 `"dilution"`(silver `EVENT_TYPE`에서 국내 네 유형이 모두 `dilution`), 아니면 `null`. 알림 컨슈머(JMC-62)가 이 값을 그대로 넣어도 다음 배치 병합과 어긋나지 않는다.
- **`publish_ref`는 본 체인 끝이 아니라 `load_service_db` 뒤 곁가지다.** `realtime` 프로필을 띄우지 않은 날 Kafka 접속 실패가 `daily_us`의 `index_es`를 막지 않게 한다. 명세서 2.4를 이에 맞게 고친다.
- **범위 밖**: `daily_us`가 미국 새 공시를 `disclosure.new`로 보내는 것(2.4 표, 카드에 없다. 후속), `tick_archive` DAG(JMC-71), Flink 잡(JMC-61), 알림 컨슈머·Channels(JMC-62), 미국 장중 감시(확장).

## Global Constraints

- **KIS는 실전 앱키다.** 접속키 발급(`/oauth2/Approval`)과 국내 실시간 체결가 `H0STCNT0` 구독·해제만 한다. 주문·잔고·체결통보(`H0STCNI0`) TR은 부르지 않는다. 접속키·토큰·앱키를 로그에 찍지 않는다.
- 데이터 출처는 KIS·DART 공식 API만.
- 명세서 1장: 시각은 UTC로 저장한다(ISO 8601, 초 단위, 끝에 `Z`). 종목 식별은 `(market, symbol)`, `market`은 `kr`.
- 명세서 2.6 토픽 표 그대로: 키는 모두 `"{market}:{symbol}"`, 값은 UTF-8 JSON.

  | 토픽 | 값 | 설정 |
  | --- | --- | --- |
  | `price.tick` | `market, currency, symbol, ts, price, volume, prev_close, replay` | 보존 1일 |
  | `disclosure.new` | `market, symbol, source_id, form, title, event_type, filed_at, url` | 보존 7일 |
  | `ref.instrument` | `market, symbol, sigma_ann, as_of` | compact |
  | `rule.stoploss` | (Django, 이번엔 토픽만) | compact |
  | `alert.event` | (Flink, 이번엔 토픽만) | 보존 7일 |
  | `price.stat` | (Flink, 이번엔 토픽만) | 보존 1일 |
  | `user.event` | (Django, 이번엔 토픽만) | 보존 7일 |

- `.env`, `data/`, `.kis_token.json`은 커밋하지 않는다. 녹화 파일은 `data/tick/kr/YYYYMMDD.jsonl.gz`(날짜는 KST).
- `pipelines/stream/`에 `common.py`를 만들지 않는다. 프로듀서가 `pipelines/collect/`를 `sys.path`에 넣어 `common`·`kis`·`kr_dart`를 가져오므로 이름이 겹치면 수집 쪽 `common`이 가려진다. 공용 코드는 `streamlib.py`에 둔다.
- 브랜치 `feature/infra-realtime-stream`(develop에서). 커밋은 `<타입>(<영역>): <한글 요약>`, Compose는 `infra`, 프로듀서·DAG·Spark는 `collect`, 명세서·안내 문서는 `docs`.
- 주석은 '왜'만, 한글, 근거가 명세서에 있으면 절 번호.
- 테스트 실행: 프로듀서는 호스트 `.venv/Scripts/python -m pytest pipelines/stream/tests -q`(저장소 루트에서), 수집은 `.venv/Scripts/python -m pytest pipelines/collect/tests -q`, Spark·DAG는 `docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 pytest tests/<파일> -q`(DAG는 `-w /opt/project/pipelines/dags`). Compose 명령은 `docker compose -f infra/docker-compose.yml --env-file .env ...`.

## Review Focus

1. **장중에 WebSocket이 끊기거나 접속키 발급이 실패한다** → 프로세스가 죽지 않고 점점 길게 쉬며(최대 60초) 다시 접속해 지금 원하는 목록을 전부 다시 구독하고, 녹화는 같은 날 파일에 이어 붙는다. Task 3 Step 7의 실제 끊김 확인(컨테이너 네트워크 끊기)으로 본다.
2. **구독이 한도를 넘어 KIS가 `MAX SUBSCRIBE OVER`로 거절한다** → 그 종목을 구독 중 목록에서 빼고 로그만 남긴다. 다음 5분 갱신에서 다시 넣으려다 같은 거절을 되풀이해도 다른 종목 구독은 그대로다. Task 3의 `test_rejected_symbol_from_ack`.
3. **녹화 중 컨테이너가 죽어 gzip 꼬리가 잘린다** → 리플레이는 잘리기 전까지의 틱을 보내고, 몇 줄을 읽었는지 경고한다. 예외로 하루치를 통째로 못 쓰면 안 된다. Task 4의 `test_read_ticks_truncated_tail`.
4. **KIS 프레임 하나가 깨져 있다**(필드 수가 건수로 나눠지지 않거나 숫자가 아님) → 그 프레임만 버리고 로그를 남긴다. 파서 예외로 세션이 끊기면 안 된다. Task 3의 `test_parse_ticks_malformed_returns_empty`.
5. **`dart_poll`을 처음 띄우거나 seen 파일을 지운다** → 어제·오늘 공시가 한꺼번에 알림으로 나가지 않는다. DART가 한도 초과(020)나 네트워크 오류를 주면 그 회차만 건너뛰고 10분 뒤 다시 돈다. Task 5의 `test_poll_first_run_seeds_without_sending`, `test_poll_survives_dart_error`.

---

## File Structure

| 파일 | 책임 |
| --- | --- |
| `infra/docker-compose.yml` (수정) | `realtime` 프로필: `kafka`, `kafka-init`, `flink-jobmanager`, `flink-taskmanager`, `kis-ws`, `dart-poll`. `postgres`를 `realtime`에도 넣는다. airflow에 `KAFKA_BOOTSTRAP` |
| `infra/kafka/create-topics.sh` (새) | 2.6 토픽 7개를 만들고 설정을 맞춘다(여러 번 돌려도 같다) |
| `infra/flink/Dockerfile` (새) | Flink 1.20.1 + Python·PyFlink + Kafka 커넥터 jar + curl. JMC-61이 이 이미지에 잡을 올린다 |
| `requirements.txt` (수정) | `confluent-kafka`, `websockets`, `psycopg[binary]` |
| `pipelines/stream/streamlib.py` (새) | 환경값, Kafka 전송(`Sender`), 키, 시각 문자열, 녹화 경로, 거래일 창, heartbeat |
| `pipelines/stream/kis_ws.py` (새) | KIS WebSocket 구독, 틱 파싱, 녹화, 5분마다 구독 갱신 |
| `pipelines/stream/replay.py` (새) | 녹화 파일을 원래 간격의 `1/배속`으로 다시 보낸다 |
| `pipelines/stream/dart_poll.py` (새) | 장중 10분마다 DART 목록 → 처음 보는 접수번호만 `disclosure.new` |
| `pipelines/stream/tests/` (새) | `conftest.py`, `test_streamlib.py`, `test_kis_ws.py`, `test_replay.py`, `test_dart_poll.py` |
| `pipelines/collect/kis.py` (수정) | `approval_key()` |
| `pipelines/collect/kr_dart.py` (수정) | 희석성 판별을 함수 `dilution_etype`·`is_correction`으로 빼고 `events()`가 그것을 쓴다 |
| `pipelines/spark/publish_ref.py` (새) | gold `vol_forecast` → `ref.instrument` |
| `pipelines/dags/daily_kr.py`, `daily_us.py` (수정) | `load_service_db >> publish_ref` 곁가지 |
| `docs/spec.md`, `CLAUDE.md`, `pipelines/collect/CLAUDE.md`, `README.md`, `FOR_HUMAN.md` (수정) | 정한 값과 새 폴더 상태 |
| `pipelines/stream/.gitkeep`, (삭제) | 파일이 생기므로 |

---

### Task 1: `realtime` 프로필 — Kafka·토픽·Flink

**Files:**
- Modify: `infra/docker-compose.yml`
- Create: `infra/kafka/create-topics.sh`, `infra/flink/Dockerfile`
- Modify: `docs/spec.md` 2.1

**Interfaces:**
- Produces: 컨테이너 안 Kafka 주소 `kafka:9092`, 호스트 주소 `localhost:9094`. 토픽 7개. Flink REST `flink-jobmanager:8081`(호스트 `127.0.0.1:8082`, 8081은 spark-master 화면이 쓴다). 이미지 `jmc-flink:local`.

- [ ] **Step 1: `kafka` 서비스.** 이미지 `apache/kafka:3.9.0`, 프로필 `realtime`. KRaft 단일 노드(broker,controller), 리스너 셋: `PLAINTEXT://:9092`(광고 `kafka:9092`), `CONTROLLER://:9093`, `EXTERNAL://:9094`(광고 `localhost:9094`, 포트 `127.0.0.1:9094:9094`). 내부 토픽 복제 1, `KAFKA_AUTO_CREATE_TOPICS_ENABLE=false`(토픽은 스크립트로만 만든다. 오타 난 토픽 이름이 조용히 생기지 않게), 로그 폴더는 볼륨 `kafkadata`. healthcheck `/opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server localhost:9092`.
- [ ] **Step 2: `infra/kafka/create-topics.sh`.** Global Constraints의 7개 토픽을 파티션 1, 복제 1로 `--if-not-exists` 생성한 뒤 `kafka-configs.sh --alter --add-config`로 설정을 다시 적는다(이미 있는 토픽도 값이 맞춰진다). 보존: 1일 `retention.ms=86400000`, 7일 `604800000`, compact `cleanup.policy=compact`. `set -euo pipefail`. 파티션 1인 이유(브로커 1대, Flink 병렬도 1)를 주석으로.
- [ ] **Step 3: `kafka-init` 서비스.** `kafka`와 같은 이미지, 스크립트를 읽기 전용으로 붙여 실행, `restart: "no"`, `kafka` healthy 뒤.
- [ ] **Step 4: `infra/flink/Dockerfile`.** `FROM flink:1.20.1-scala_2.12-java17`, apt로 `python3 python3-pip curl`, `python` 링크, `pip install apache-flink==1.20.1`, `flink-sql-connector-kafka-3.3.0-1.20.jar`를 Maven Central에서 `/opt/flink/lib/`에 받는다.
- [ ] **Step 5: `flink-jobmanager`·`flink-taskmanager` 서비스.** 이미지 `jmc-flink:local`, `FLINK_PROPERTIES`로 `jobmanager.rpc.address: flink-jobmanager`, `taskmanager.numberOfTaskSlots: 2`, `parallelism.default: 1`, `jobmanager.memory.process.size: 1024m`, `taskmanager.memory.process.size: 1536m`(개발 PC 메모리). `../pipelines`를 `/opt/project/pipelines:ro`로 붙인다(JMC-61이 잡을 올린다). healthcheck: jobmanager `curl -fs http://localhost:8081/overview`, taskmanager `curl -fs http://flink-jobmanager:8081/overview | grep -q '"taskmanagers":[1-9]'`.
- [ ] **Step 6: `postgres` 프로필에 `realtime` 추가**(Task 3의 `kis-ws`가 읽는다). 파일 머리말의 실행 예와 "realtime은 뒤 단계에 더한다" 줄을 고친다.
- [ ] **Step 7: 띄워서 확인.**
  Run: `docker compose -f infra/docker-compose.yml --env-file .env --profile realtime up -d --build kafka kafka-init flink-jobmanager flink-taskmanager`
  Then: `docker compose ... ps` → kafka·flink 둘이 `healthy`, kafka-init `exited (0)`.
  Then: `docker exec jmc-kafka-1 /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --describe` → 토픽 7개, `price.tick`의 `retention.ms=86400000`, `ref.instrument`의 `cleanup.policy=compact`.
  Then: `kafka-init`을 한 번 더 돌려(`docker compose ... run --rm kafka-init`) 오류 없이 끝나는지(멱등).
- [ ] **Step 8: 명세서 2.1** 고정 버전 목록에 Kafka 3.9.0·Flink 1.20.1·커넥터 3.3.0-1.20을 더하고, 표의 `realtime` 행을 서비스 이름과 포트(9094, 8082), `postgres` 공유로 고친다.
- [ ] **Step 9: Commit** `feat(infra): realtime 프로필에 Kafka·Flink와 토픽 생성 추가`

### Task 2: `streamlib` — 프로듀서 공용

**Files:**
- Create: `pipelines/stream/streamlib.py`, `pipelines/stream/tests/conftest.py`, `pipelines/stream/tests/test_streamlib.py`
- Modify: `requirements.txt`
- Delete: `pipelines/stream/.gitkeep`

**Interfaces:**
- Consumes: `pipelines/collect/common.py`의 `DATA`, `load_env`, `log`; `pipelines/collect/calendar_kr.csv`.
- Produces:
  - `env() -> dict[str, str]`: `{**load_env(), **os.environ}`(컨테이너는 `env_file`, 호스트는 `.env`)
  - `key_of(msg: dict) -> str`: `f"{msg['market']}:{msg['symbol']}"`
  - `iso_utc(dt: datetime) -> str`: 시간대가 있는 시각 → `"2026-12-09T00:33:54Z"`
  - `class Sender`: `__init__(self, producer=None)`(없으면 `confluent_kafka.Producer({"bootstrap.servers": env().get("KAFKA_BOOTSTRAP", "localhost:9094")})`), `send(self, topic: str, msg: dict) -> None`(키는 `key_of`의 UTF-8 바이트, 값 `json.dumps(ensure_ascii=False)` UTF-8, 버퍼가 차면 `poll` 후 다시), `flush(self, timeout: float = 10) -> int`(못 보낸 건수)
  - `tick_path(market: str, day: date) -> Path`: `DATA / "tick" / market / f"{day:%Y%m%d}.jsonl.gz"`
  - `trading_window(market: str, day: date) -> tuple[datetime, datetime] | None`: 캘린더의 `(open_utc, close_utc)`(UTC aware), 휴장일이면 `None`, `day`가 캘린더 마지막 날보다 뒤면 `ValueError`(DAG `is_trading_day`와 같은 이유: 조용히 매일 쉬면 캘린더를 늘릴 때인 줄 모른다)
  - `previous_trading_day(market: str, day: date) -> date`: `day`보다 앞선 마지막 거래일
  - `heartbeat(name: str) -> None`: `Path(tempfile.gettempdir()) / f"{name}.alive"`를 만든다·시각을 갱신한다
  - `KST = ZoneInfo("Asia/Seoul")`

- [ ] **Step 1: `conftest.py`**: `pipelines/stream`과 `pipelines/collect`를 `sys.path` 앞에 넣는다(수집 테스트 conftest와 같은 이유). 아래 `FakeProducer`도 여기에 두어 Task 5 테스트가 함께 쓴다.
- [ ] **Step 2: 실패하는 테스트 작성** (`test_streamlib.py`)

```python
# conftest.py
class FakeProducer:
    def __init__(self): self.sent = []
    def produce(self, topic, key, value, **kw): self.sent.append((topic, key, value))
    def poll(self, t=0): return 0
    def flush(self, t=10): return 0

# test_streamlib.py
def test_sender_key_and_utf8_json():
    p = FakeProducer()
    Sender(p).send("disclosure.new", {"market": "kr", "symbol": "005930", "title": "유상증자결정"})
    topic, key, value = p.sent[0]
    assert topic == "disclosure.new" and key == b"kr:005930"
    assert json.loads(value.decode("utf-8"))["title"] == "유상증자결정"

def test_iso_utc_from_kst():
    assert iso_utc(datetime(2026, 12, 9, 9, 33, 54, tzinfo=KST)) == "2026-12-09T00:33:54Z"

def test_tick_path():
    assert tick_path("kr", date(2026, 12, 9)).parts[-3:] == ("tick", "kr", "20261209.jsonl.gz")

def test_trading_window_weekday_and_holiday():
    o, c = trading_window("kr", date(2026, 12, 8))
    assert (iso_utc(o), iso_utc(c)) == ("2026-12-08T00:00:00Z", "2026-12-08T06:30:00Z")
    assert trading_window("kr", date(2026, 12, 6)) is None          # 일요일

def test_trading_window_after_calendar_end_raises():
    with pytest.raises(ValueError):
        trading_window("kr", date(2099, 1, 2))

def test_previous_trading_day_skips_weekend():
    assert previous_trading_day("kr", date(2026, 12, 7)) == date(2026, 12, 4)   # 월 → 금
```

- [ ] **Step 3: 실패 확인**: `.venv/Scripts/python -m pytest pipelines/stream/tests -q` → `ModuleNotFoundError: streamlib`
- [ ] **Step 4: `requirements.txt`에** `confluent-kafka>=2.6,<3`, `websockets>=13,<16`, `psycopg[binary]>=3.2,<3.3`를 각각 쓰는 곳을 적은 주석과 함께 더하고 `.venv/Scripts/python -m pip install -r requirements.txt`. 캘린더는 `csv` 모듈로 한 번 읽어 모듈 안에 캐시한다.
- [ ] **Step 5: `streamlib.py` 구현** 후 통과 확인(같은 명령 → 6 passed). `.gitkeep` 삭제.
- [ ] **Step 6: Commit** `feat(collect): 실시간 프로듀서 공용 모듈 streamlib 추가`

### Task 3: `kis_ws.py` — 국내 실시간 체결가 구독·녹화

**Files:**
- Modify: `pipelines/collect/kis.py`, `pipelines/collect/CLAUDE.md`('구조'의 KIS TR 목록)
- Create: `pipelines/stream/kis_ws.py`, `pipelines/stream/tests/test_kis_ws.py`
- Modify: `infra/docker-compose.yml` (`kis-ws` 서비스)

**Interfaces:**
- Consumes: Task 2 전부; `kis.BASE`, `kis.PAPER`, `kis.ENV`.
- Produces:
  - `kis.approval_key() -> str`: `POST {BASE}/oauth2/Approval`, 본문 `{"grant_type": "client_credentials", "appkey": ..., "secretkey": ...}` → `approval_key`. 실패하면 키 값 없이 `RuntimeError`.
  - `kis_ws.TR_ID = "H0STCNT0"`, `MAX_SUBS = 40`, `REFRESH_SEC = 300`, `WS_URL = {False: "ws://ops.koreainvestment.com:21000", True: "ws://ops.koreainvestment.com:31000"}`(키는 `kis.PAPER`)
  - `parse_ticks(raw: str, trade_day: date) -> list[dict]`: `price.tick` 값 목록(`replay: False`)
  - `control_reply(raw: str) -> str | None`: `PINGPONG`이면 받은 문자열 그대로
  - `rejected_symbol(raw: str) -> str | None`: 구독 응답의 `body.rt_cd != "0"`이면 `header.tr_key`
  - `subscribe_msg(approval_key: str, symbol: str, on: bool) -> str`: 헤더 `approval_key, custtype "P", tr_type "1"/"2", content-type "utf-8"`, 본문 `input.tr_id, tr_key`
  - `diff_subs(current: set[str], want: list[str]) -> tuple[list[str], list[str]]`: (더할 것, `want` 순서), (뺄 것, 정렬)
  - `wanted_symbols(conn, limit: int = MAX_SUBS) -> list[str]`
  - `class TickRecorder(root: Path | None = None)`: `write(tick: dict, day: date) -> None`(날짜가 바뀌면 파일을 바꾼다, gzip `"at"`로 이어 붙인다, flush는 마지막 flush 뒤 5초가 지났을 때만 하고 `close`에서는 항상 한다), `close() -> None`

`H0STCNT0` 데이터 프레임은 `0|H0STCNT0|<건수>|<필드^필드^...>`이고 한 프레임에 여러 체결이 이어 붙는다. 필드 수 ÷ 건수로 한 건의 길이를 정한다(필드 수를 하드코딩하지 않는다). 쓰는 필드: 0 종목코드, 1 체결시각 `HHMMSS`(KST), 2 현재가, 3 전일 대비 부호(1 상한·2 상승·3 보합·4 하한·5 하락), 4 전일 대비, 12 체결 거래량. `prev_close = price − 부호를 붙인 |전일 대비|`(부호 필드로 방향을 정해 원문 부호 표기에 기대지 않는다). 첫 글자가 `1`인 프레임(암호화)은 이 TR에 오지 않으므로 버린다.

`wanted_symbols`의 SQL: 보유(`portfolio_holding` ⨝ `portfolio_portfolio`, `instrument_id IS NOT NULL`)와 관심(`watchlist`)을 사용자 단위로 세어 `batch_instrument.market = 'kr'`만, `보유자 수 DESC, 관심 등록자 수 DESC, symbol`로 `LIMIT`. 사용자는 `COUNT(DISTINCT user_id)`로 센다(다중 포트폴리오 JMC-59가 들어와도 한 사람이 두 번 세지지 않는다).

- [ ] **Step 1: 실패하는 테스트 작성** (`test_kis_ws.py`)

```python
DAY = date(2026, 12, 9)

def frame(*records):  # 한 건 46필드, 나머지는 0
    body = []
    for code, hhmmss, price, sign, diff, vol in records:
        f = ["0"] * 46
        f[0], f[1], f[2], f[3], f[4], f[12] = code, hhmmss, price, sign, diff, vol
        body += f
    return f"0|H0STCNT0|{len(records):03d}|" + "^".join(body)

def test_parse_ticks_two_records():
    ticks = parse_ticks(frame(("005930", "093354", "71900", "2", "500", "10"),
                              ("000660", "093355", "180000", "5", "-2000", "3")), DAY)
    assert ticks[0] == {"market": "kr", "currency": "KRW", "symbol": "005930", "ts": "2026-12-09T00:33:54Z",
                        "price": 71900.0, "volume": 10, "prev_close": 71400.0, "replay": False}
    assert ticks[1]["prev_close"] == 182000.0          # 하락: price + |diff|

def test_parse_ticks_unsigned_diff_uses_sign_field():
    assert parse_ticks(frame(("005930", "093354", "71900", "5", "500", "1")), DAY)[0]["prev_close"] == 72400.0

def test_parse_ticks_malformed_returns_empty():
    assert parse_ticks("0|H0STCNT0|002|005930^093354^71900", DAY) == []
    assert parse_ticks(frame(("005930", "093354", "abc", "2", "1", "1")), DAY) == []

def test_control_reply_pingpong():
    raw = '{"header":{"tr_id":"PINGPONG","datetime":"20261209093000"}}'
    assert control_reply(raw) == raw and control_reply(frame(("005930", "093354", "1", "3", "0", "1"))) is None

def test_rejected_symbol_from_ack():
    ok = '{"header":{"tr_id":"H0STCNT0","tr_key":"005930"},"body":{"rt_cd":"0","msg1":"SUBSCRIBE SUCCESS"}}'
    over = '{"header":{"tr_id":"H0STCNT0","tr_key":"000660"},"body":{"rt_cd":"1","msg_cd":"OPSP0008","msg1":"MAX SUBSCRIBE OVER"}}'
    assert rejected_symbol(ok) is None and rejected_symbol(over) == "000660"

def test_subscribe_msg_shape():
    m = json.loads(subscribe_msg("KEY", "005930", on=False))
    assert m["header"]["tr_type"] == "2" and m["body"]["input"] == {"tr_id": "H0STCNT0", "tr_key": "005930"}

def test_diff_subs():
    assert diff_subs({"A", "B"}, ["C", "A"]) == (["C"], ["B"])

def test_recorder_appends_across_reopen(tmp_path):
    t = {"market": "kr", "symbol": "005930", "price": 1.0}
    r = TickRecorder(tmp_path); r.write(t, DAY); r.close()
    r = TickRecorder(tmp_path); r.write({**t, "price": 2.0}, DAY); r.close()
    with gzip.open(tmp_path / "kr" / "20261209.jsonl.gz", "rt", encoding="utf-8") as f:
        assert [json.loads(x)["price"] for x in f] == [1.0, 2.0]
```

- [ ] **Step 2: 실패 확인**: `.venv/Scripts/python -m pytest pipelines/stream/tests/test_kis_ws.py -q` → `ModuleNotFoundError: kis_ws`
- [ ] **Step 3: `kis.approval_key()`와 `kis_ws.py`의 위 함수 구현.** `TickRecorder`의 기본 `root`는 `tick_path`의 상위(`DATA / "tick"`).
- [ ] **Step 4: 통과 확인**(같은 명령 → 8 passed)
- [ ] **Step 5: 실행 루프 `main()` 구현.** 인자 `--list`(DB에서 `wanted_symbols`를 읽어 찍고 끝낸다). 루프: 오늘(KST) `trading_window`의 앞뒤 10분 밖이면 5분 자고 `heartbeat("kis_ws")`. 안이면 `approval_key()` → `websockets.connect(WS_URL[kis.PAPER], ping_interval=None)`(KIS는 앱 수준 `PINGPONG`을 쓴다) → 원하는 목록 구독 → 메시지마다 `control_reply`면 그대로 돌려보내고, `rejected_symbol`이면 구독 중 목록에서 빼고 로그, 데이터면 `parse_ticks` → `Sender.send("price.tick", …)`·`TickRecorder.write`. `REFRESH_SEC`마다 `wanted_symbols`를 다시 읽어 `diff_subs`만큼 해제·구독하고 heartbeat. DB를 못 읽으면 지금 구독을 그대로 둔다. 끊기거나 예외가 나면 1·2·4…초(최대 60초) 쉬고 다시 접속, 창이 닫히면 해제 없이 끊고 `Sender.flush`. 녹화 날짜는 창의 거래일이다.
- [ ] **Step 6: `kis-ws` 서비스.** `x-pipeline-image`를 쓰고 `entrypoint: ["python", "kis_ws.py"]`, `working_dir: /opt/project/pipelines/stream`, 프로필 `realtime`, `env_file: ../.env`, `KAFKA_BOOTSTRAP: kafka:9092`, `POSTGRES_HOST: postgres`, 붙이기 `../pipelines`(읽기)·`../data`(녹화·토큰, 읽기·쓰기)·`../.env`(읽기), `restart: unless-stopped`, `kafka-init` 완료·`postgres` healthy 뒤, healthcheck `find /tmp/kis_ws.alive -mmin -15 | grep -q .`.
- [ ] **Step 7: 장중 확인**(거래일 09:00~15:30 KST에만 가능. 장 밖이면 Task 7로 미룬다).
  Run: `docker compose ... --profile realtime --profile service up -d kis-ws`, 그다음 `docker compose ... run --rm kis-ws --list` → 보유·관심 국내 종목이 찍힌다(사용자가 없으면 빈 목록. 이때는 서비스 화면에서 국내 종목 2~3개를 보유에 넣는다).
  Then: `docker exec jmc-kafka-1 /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic price.tick --max-messages 5 --property print.key=true` → `kr:005930	{"market": "kr", ... "replay": false}`. `data/tick/kr/<오늘>.jsonl.gz`가 커진다.
  Then: `docker network disconnect jmc_default jmc-kis-ws-1`, 30초 뒤 `connect` → 로그에 재접속과 재구독이 보이고 틱이 다시 들어온다(Review Focus 1).
- [ ] **Step 8: `pipelines/collect/CLAUDE.md`** '구조'의 KIS TR 목록에 "실시간: 접속키 `/oauth2/Approval`, 국내 체결가 `H0STCNT0`(`pipelines/stream/kis_ws.py`)"를 더한다.
- [ ] **Step 9: Commit** `feat(collect): KIS 실시간 체결가 구독·녹화 프로듀서 kis_ws 추가`

### Task 4: `replay.py` — 녹화 파일 다시 보내기

**Files:**
- Create: `pipelines/stream/replay.py`, `pipelines/stream/tests/test_replay.py`

**Interfaces:**
- Consumes: `streamlib.Sender`, `tick_path`, `iso_utc`; 녹화 모양은 Task 3의 `TickRecorder`.
- Produces:
  - `read_ticks(path: Path) -> list[dict]`: 끝이 잘린 gzip(`EOFError`, `gzip.BadGzipFile`, `zlib.error`)이나 마지막 줄 JSON 오류를 만나면 그때까지 읽은 틱을 돌려주고 읽은 줄 수를 경고한다
  - `delays(ticks: list[dict], speed: float) -> list[float]`: 첫 값 0, 이후 `max(0, ts_i − ts_{i−1}) / speed`초(시각이 거꾸로 가면 0)
  - `restamp(tick: dict, now: datetime) -> dict`: 새 dict, `ts = iso_utc(now)`, `replay = True`, 나머지 그대로
  - `main(argv: list[str] | None = None) -> None`: `--date YYYY-MM-DD`(필수), `--speed`(기본 10, 0 이하는 인자 오류). 파일이 없으면 경로를 적은 메시지로 `SystemExit`. 보낸 건수를 찍고 `flush`.

- [ ] **Step 1: 실패하는 테스트 작성** (`test_replay.py`)

```python
def tick(ts, price=1.0):
    return {"market": "kr", "currency": "KRW", "symbol": "005930", "ts": ts, "price": price,
            "volume": 1, "prev_close": 1.0, "replay": False}

def test_delays_scaled_and_clamped():
    ts = ["2026-12-09T00:00:00Z", "2026-12-09T00:00:10Z", "2026-12-09T00:00:05Z", "2026-12-09T00:00:25Z"]
    assert delays([tick(t) for t in ts], speed=10) == [0, 1.0, 0, 2.0]

def test_restamp_marks_replay_without_mutating():
    t = tick("2026-12-09T00:00:00Z")
    out = restamp(t, datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc))
    assert out["ts"] == "2026-12-09T12:00:00Z" and out["replay"] is True and t["replay"] is False

def test_read_ticks_roundtrip_with_recorder(tmp_path):
    r = TickRecorder(tmp_path); r.write(tick("2026-12-09T00:00:00Z"), date(2026, 12, 9)); r.close()
    assert read_ticks(tmp_path / "kr" / "20261209.jsonl.gz") == [tick("2026-12-09T00:00:00Z")]

def test_read_ticks_truncated_tail(tmp_path):
    p = tmp_path / "t.jsonl.gz"
    with gzip.open(p, "wt", encoding="utf-8") as f:
        for i in range(2000):
            f.write(json.dumps(tick(f"2026-12-09T00:00:{i % 60:02d}Z", price=i)) + "\n")
    p.write_bytes(p.read_bytes()[:-20])
    got = read_ticks(p)
    assert 0 < len(got) < 2000 and got[0]["price"] == 0

def test_main_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "tick_path", lambda m, d: tmp_path / "none.jsonl.gz")
    with pytest.raises(SystemExit, match="none.jsonl.gz"):
        replay.main(["--date", "2026-12-09"])
```

- [ ] **Step 2: 실패 확인**: `.venv/Scripts/python -m pytest pipelines/stream/tests/test_replay.py -q` → `ModuleNotFoundError: replay`
- [ ] **Step 3: 구현**(`time.sleep(delay)` 뒤 `restamp(tick, 지금 UTC)`를 `price.tick`으로)
- [ ] **Step 4: 통과 확인** → 5 passed
- [ ] **Step 5: 토픽까지 확인.** 테스트처럼 `TickRecorder`로 틱 20개짜리 파일을 `data/tick/kr/20000103.jsonl.gz`에 만들고 `KAFKA_BOOTSTRAP=localhost:9094 .venv/Scripts/python pipelines/stream/replay.py --date 2000-01-03 --speed 100` → 콘솔 컨슈머(Task 3 Step 7 명령)에서 `"replay": true`인 20건. 확인 뒤 그 파일을 지운다.
- [ ] **Step 6: Commit** `feat(collect): 녹화 틱 리플레이 replay 추가`

### Task 5: `dart_poll.py` — 신규 공시

**Files:**
- Modify: `pipelines/collect/kr_dart.py`
- Create: `pipelines/collect/tests/test_kr_dart.py`, `pipelines/stream/dart_poll.py`, `pipelines/stream/tests/test_dart_poll.py`
- Modify: `infra/docker-compose.yml` (`dart-poll` 서비스)

**Interfaces:**
- Consumes: Task 2; `kr_dart.call`, `kr_dart.DartError`.
- Produces:
  - `kr_dart.dilution_etype(report_nm: str) -> str | None`: `EVENT_PATTERNS`의 키(먼저 맞는 것), `자회사|종속회사`가 들어가면 `None`
  - `kr_dart.is_correction(report_nm: str) -> bool`: `CORRECTION` 정규식
  - `dart_poll.SEEN = DATA / "stream" / "dart_seen.txt"`, `POLL_SEC = 600`, `KEEP_DAYS = 7`
  - `to_message(item: dict) -> dict | None`: DART `list.json`의 한 행 → `disclosure.new` 값(결정의 규칙). `corp_cls`가 Y·K가 아니거나 `stock_code`가 6자리가 아니면 `None`
  - `select_new(items: list[dict], seen: set[str]) -> list[dict]`: 처음 보는 `rcept_no`만, 같은 접수번호는 한 번(유형 A·B에 둘 다 오는 경우), `to_message`가 `None`인 행은 빼되 seen에는 넣지 않는다
  - `prune(seen: set[str], today: date) -> set[str]`: 앞 8자리 날짜가 `today − KEEP_DAYS`보다 앞서면 뺀다
  - `fetch(bgn: date, end: date) -> list[dict]`: 유형 A·B 각각 `page_count=100`으로 모든 페이지
  - `poll_once(sender, today: date, fetch=fetch, seen_path: Path = SEEN) -> int`: 보낸 건수. 조회는 `previous_trading_day("kr", today)` ~ `today`

- [ ] **Step 1: 실패하는 테스트 작성**

`pipelines/collect/tests/test_kr_dart.py`:

```python
@pytest.mark.parametrize("title,etype", [
    ("주요사항보고서(유상증자결정)", "rights_offering"),
    ("[기재정정]주요사항보고서(전환사채권발행결정)", "cb"),
    ("주요사항보고서(신주인수권부사채권발행결정)", "bw"),
    ("주요사항보고서(무상증자결정)", None),
    ("주요사항보고서(자회사의 유상증자결정)", None),
    ("분기보고서 (2026.09)", None),
])
def test_dilution_etype(title, etype):
    assert kr_dart.dilution_etype(title) == etype

def test_is_correction():
    assert kr_dart.is_correction("[기재정정]주요사항보고서(유상증자결정)")
    assert not kr_dart.is_correction("주요사항보고서(유상증자결정)")
```

`pipelines/stream/tests/test_dart_poll.py`:

```python
def item(no, nm="주요사항보고서(유상증자결정)", cls="Y", code="005930", dt="20261208"):
    return {"rcept_no": no, "report_nm": nm, "corp_cls": cls, "stock_code": code, "rcept_dt": dt}

def test_to_message_matches_batch_values():
    assert to_message(item("20261208000123", nm="[기재정정]주요사항보고서(유상증자결정)")) == {
        "market": "kr", "symbol": "005930", "source_id": "20261208000123",
        "form": "주요사항보고서", "title": "[기재정정]주요사항보고서(유상증자결정)",
        "event_type": None,                                     # 정정은 이벤트로 세지 않는다
        "filed_at": "2026-12-07T15:00:00Z",
        "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261208000123"}
    assert to_message(item("1"))["event_type"] == "dilution"
    assert to_message(item("2", cls="N")) is None and to_message(item("3", code=" ")) is None

def test_select_new_dedups_and_skips_seen():
    got = select_new([item("A1"), item("A1"), item("B2"), item("C3", cls="E")], seen={"B2"})
    assert [m["source_id"] for m in got] == ["A1"]

def test_prune_keeps_recent():
    assert prune({"20261130000001", "20261201000001"}, date(2026, 12, 8)) == {"20261201000001"}

def test_poll_first_run_seeds_without_sending(tmp_path):
    p = FakeProducer(); seen = tmp_path / "seen.txt"
    n = poll_once(Sender(p), date(2026, 12, 8), fetch=lambda b, e: [item("20261208000001")], seen_path=seen)
    assert n == 0 and p.sent == [] and "20261208000001" in seen.read_text()
    n = poll_once(Sender(p), date(2026, 12, 8),
                  fetch=lambda b, e: [item("20261208000001"), item("20261208000002")], seen_path=seen)
    assert n == 1 and p.sent[0][1] == b"kr:005930"

def test_poll_queries_from_previous_trading_day(tmp_path):
    asked = []
    poll_once(Sender(FakeProducer()), date(2026, 12, 7), fetch=lambda b, e: asked.append((b, e)) or [],
              seen_path=tmp_path / "s.txt")
    assert asked == [(date(2026, 12, 4), date(2026, 12, 7))]

def test_poll_survives_dart_error(tmp_path):
    def boom(b, e): raise kr_dart.DartError("020")
    assert poll_once(Sender(FakeProducer()), date(2026, 12, 8), fetch=boom, seen_path=tmp_path / "s.txt") == 0
```

(`FakeProducer`는 Task 2의 `conftest.py`에 있다.)

- [ ] **Step 2: 실패 확인**: 두 테스트 파일 → `AttributeError: dilution_etype`, `ModuleNotFoundError: dart_poll`
- [ ] **Step 3: 바꾸기 전 이벤트 표를 남긴다**: `cp data/raw/kr/dart/events_dilution.csv <scratchpad>/events_before.csv`
- [ ] **Step 4: `kr_dart.py` 리팩터.** `events()`가 `dilution_etype`·`is_correction`을 `report_nm`에 적용해 같은 열을 만들게 바꾼다(정렬·열 순서 유지).
- [ ] **Step 5: 이벤트 표가 같은지 확인**: `cd pipelines/collect && ../../.venv/Scripts/python kr_dart.py events` 뒤 두 CSV를 pandas로 `rcept_no, etype` 기준 정렬해 `equals` → `True`. 다르면 한 제목이 두 패턴에 맞는 경우다(예전 코드는 두 줄을 냈다). 그 행을 보고 함수 순서를 정한 뒤 명세서 2.3에 한 줄로 적는다.
- [ ] **Step 6: `dart_poll.py` 구현.** `form` 정규식은 `silver.disclosure`와 같은 것(주석으로 그 함수를 가리킨다). `poll_once`는 `DartError`·`requests.RequestException`을 잡아 로그를 남기고 0을 돌려준다(seen은 그대로). seen 파일이 없으면 첫 실행으로 보고 전부 seen에 적고 0. 보낸 뒤 `flush`하고 나서 seen을 저장한다(못 보낸 공시를 본 것으로 적지 않는다). `main()`: `--once`면 한 번 돌고 끝, 아니면 오늘(KST) `trading_window` 안에서 `POLL_SEC`마다, 밖이면 5분 쉼. 회차마다 `heartbeat("dart_poll")`.
- [ ] **Step 7: 통과 확인**: `.venv/Scripts/python -m pytest pipelines/collect/tests pipelines/stream/tests -q` → 전부 통과
- [ ] **Step 8: `dart-poll` 서비스.** `kis-ws`와 같은 모양(`entrypoint: ["python", "dart_poll.py"]`, postgres 의존 없음, healthcheck `/tmp/dart_poll.alive`).
- [ ] **Step 9: 실제 확인**: `docker compose ... run --rm dart-poll --once` 두 번 → 첫 번째는 "처음 실행: N건을 본 것으로 적음", 두 번째는 0건 또는 그사이 새 공시 수. `data/stream/dart_seen.txt`의 한 줄을 지우고 다시 `--once` → 콘솔 컨슈머(`--topic disclosure.new`)에 그 공시 1건.
- [ ] **Step 10: Commit** 두 개: `refactor(collect): DART 희석성 판별을 함수로 분리`, `feat(collect): DART 신규 공시 폴링 프로듀서 dart_poll 추가`

### Task 6: `publish_ref.py`와 일일 DAG 곁가지

**Files:**
- Create: `pipelines/spark/publish_ref.py`, `pipelines/spark/tests/test_publish_ref.py`
- Modify: `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py`, `pipelines/dags/tests/test_daily.py`, `infra/docker-compose.yml`(`x-airflow` 환경에 `KAFKA_BOOTSTRAP: kafka:9092`), `docs/spec.md` 2.4

**Interfaces:**
- Consumes: `common.get_spark`, `common.gold_as_of`, `common.GOLD`; gold `vol_forecast` 열 `market, symbol, as_of, sigma_ann, method`.
- Produces:
  - `ref_messages(df: DataFrame) -> list[dict]`: `{"market", "symbol", "sigma_ann": float, "as_of": "YYYY-MM-DD"}`, `symbol` 순
  - `main()`: `--market {kr,us}`(필수), `--as-of`(선택). `gold_as_of(spark, "vol_forecast", market, as_of)`가 `None`이면 건너뛴다고 찍고 정상 종료(다른 로더와 같다, 설계 5.6). 아니면 `confluent_kafka.Producer`로 `ref.instrument`에 키 `"{market}:{symbol}"`로 보내고, `flush` 뒤 못 보낸 건수가 0보다 크면 실패. `streamlib`은 가져오지 않는다(Spark 잡은 `pipelines/spark/`만 경로에 있다). 보낸 건수를 찍는다.
  - DAG 태스크 `publish_ref`: `spark_submit("publish_ref.py", "--market", <시장>)`, 위는 `load_service_db` 하나, 아래는 없음.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# test_publish_ref.py
def test_ref_messages(spark):
    df = spark.createDataFrame(
        [("kr", "000660", date(2026, 12, 8), 0.41, "har@1"), ("kr", "005930", date(2026, 12, 8), 0.25, "rv20@1")],
        "market string, symbol string, as_of date, sigma_ann double, method string")
    assert ref_messages(df) == [
        {"market": "kr", "symbol": "000660", "sigma_ann": 0.41, "as_of": "2026-12-08"},
        {"market": "kr", "symbol": "005930", "sigma_ann": 0.25, "as_of": "2026-12-08"}]
```

`test_daily.py`: `FUND_SIDE`에 `"publish_ref": {"load_service_db"}`를 더하고, `test_chain_and_retries`에 `assert dag.get_task("publish_ref").bash_command.endswith(f"publish_ref.py --market {dag_id[-2:]}")`.

- [ ] **Step 2: 실패 확인**: `docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 pytest tests/test_publish_ref.py -q` → ImportError, `-w /opt/project/pipelines/dags pytest tests/test_daily.py -q` → KeyError/AssertionError
- [ ] **Step 3: 구현**(DAG 두 파일에 `load >> publish_ref`, 곁가지인 이유를 주석으로). 이미지에 `confluent-kafka`가 들어가도록 `docker compose ... --profile batch up -d --build`.
- [ ] **Step 4: 통과 확인**(같은 두 명령 → 통과)
- [ ] **Step 5: 실제 확인**: `realtime`과 `batch`를 함께 띄우고 `docker exec jmc-airflow-scheduler-1 bash -c "spark-submit --master \$SPARK_MASTER_URL --jars \$JDBC_JAR /opt/project/pipelines/spark/publish_ref.py --market kr"` → `publish_ref market=kr as_of=… sent=N`. 콘솔 컨슈머 `--topic ref.instrument --from-beginning --max-messages 3 --property print.key=true` → `kr:…	{"market": "kr", "symbol": …, "sigma_ann": …, "as_of": …}`.
- [ ] **Step 6: 명세서 2.4** 표의 `daily_kr` 행에서 본 체인 끝 `→ publish_ref`를 빼고 곁가지 목록에 "`load_service_db` 뒤 `publish_ref`(`realtime` 프로필이 꺼져 있으면 실패하지만 본 체인과 `index_es`를 막지 않는다)"를 더한다. 표 아래 "`publish_ref`는 5단계에 더한다" 문장을 지운다.
- [ ] **Step 7: Commit** `feat(collect): 예측 변동성을 ref.instrument로 보내는 publish_ref 곁가지 추가`

### Task 7: KIS 한도·약관 확인, 하루치 녹화, 리플레이 완료 확인, 문서

**Files:**
- Modify: `docs/spec.md` 2.6·7, `CLAUDE.md`, `README.md`, `FOR_HUMAN.md`

- [ ] **Step 1: KIS 확인(사람).** KIS Developers 포털의 공지·FAQ에서 (가) 한 세션(앱키 하나)의 실시간 등록 한도, (나) 앱키당 동시 WebSocket 세션 수, (다) 이용약관에서 시세 정보를 다른 사람에게 보여 주는 것(재배포)의 허용 범위를 찾는다. (가)가 41이 아니면 `MAX_SUBS`를 그 값 − 1로 고친다. (다)가 금지면 4.5의 "알림 안에서만"도 넘는지 판단해 정훈·지환이 정한다.
- [ ] **Step 2: 명세서 7장** 'KIS 실시간 시세…' 행의 '그때까지'를 확인한 값과 출처(공지 제목·날짜)로 바꾼다.
- [ ] **Step 3: 하루치 녹화.** 거래일 08:50 KST 전에 `docker compose ... --profile realtime --profile service up -d`. 장 마감 뒤 `data/tick/kr/<그날>.jsonl.gz`의 줄 수와 종목 수를 센다(`python -c` 한 줄, 0이 아니어야 한다). 이 파일이 발표 시연용이다.
- [ ] **Step 4: 완료 확인(장이 닫힌 시간).** `docker compose ... run --rm --entrypoint python kis-ws replay.py --date <그날> --speed 60` → 콘솔 컨슈머에서 `"replay": true` 틱이 원래 순서로 들어온다. 카드 완료 조건: 토픽에 리플레이 틱이 들어온다(알림까지는 JMC-61·62).
- [ ] **Step 5: 명세서 2.6** 프로듀서 문단에 이번에 정한 것을 짧게 더한다: 녹화 한 줄 = `price.tick` 값, `ts` = 체결 시각, 구독 상한·순서, 접속 창(앞뒤 10분), `dart_poll`의 조회 구간(직전 거래일~오늘)·seen 파일·첫 실행 규칙·`--once`, `replay --date YYYY-MM-DD`.
- [ ] **Step 6: 안내 문서.** `CLAUDE.md`의 "`pipelines/stream/`은 아직 빈 뼈대다"를 고치고 '현재 코드'에 실시간 프로듀서를 더한다. `README.md`·`FOR_HUMAN.md`의 `stream/` 줄에서 "빈 폴더"를 지우고, `README.md`에 `realtime` 프로필 띄우기와 리플레이 명령 두 줄을 더한다.
- [ ] **Step 7: 전체 테스트**: 프로듀서·수집(`pytest pipelines/stream/tests pipelines/collect/tests -q`), Spark `test_publish_ref.py`, DAG `tests -q` → 전부 통과.
- [ ] **Step 8: Commit** `docs(docs): 실시간 경로 결정과 KIS 구독 한도를 명세서에 반영`
