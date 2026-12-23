# Flink 알림 잡 구현 계획 (JMC-61)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 리플레이로 흘린 틱에서 급변(평소 하루 변동의 2.5배)과 손절선 도달이 감지돼 `alert.event`로, 5분마다 장중 등락률·실현 변동성이 `price.stat`으로 나간다.

**Architecture:** 판정 로직은 PyFlink를 가져오지 않는 순수 파이썬 `alert_logic.py`(종목 상태 dataclass + 함수)에 두고 호스트에서 테스트한다. `alert_job.py`는 Kafka 소스 셋을 읽어 종목 키로 `connect`하고, `KeyedCoProcessFunction`이 상태를 피클 한 덩어리로 읽고 써서 로직 함수에 넘긴다. 결과는 Table API Kafka 싱크(`raw` 키·값)로 `"{market}:{symbol}"` 키를 달아 내보낸다. `realtime` 프로필을 올리면 일회성 컨테이너 `flink-alert-job`이 잡을 제출한다(이미 돌고 있으면 건너뜀).

**Tech Stack:** Flink 1.20.1 / PyFlink 1.20.1(이미지 안 Python 3.10.12), Kafka 커넥터 3.3.0-1.20(`flink-sql-connector-kafka`, 이미 이미지에 있음), Kafka 3.9.0, Docker Compose. 테스트는 호스트 `.venv`(Python 3.12) pytest.

**Spec:** `docs/spec.md` 0(급변 기준값), 1(공통 규약), 2.1(인프라), 2.6(토픽 표·Flink 잡 1~7번·완료 기준), 4.5(알림 컨슈머가 이 값을 받는다). 노션 카드 JMC-61. 별도 설계 문서는 없고 아래 '결정'이 설계를 대신한다.

## 결정

- **로직과 Flink 연결을 나눈다.** 호스트 `.venv`에는 PyFlink가 없고(Windows에 2GB짜리를 깔 이유가 없다) 판정 규칙이 이 카드의 본체라서, `alert_logic.py`는 표준 라이브러리만 쓴다. `alert_job.py`는 테스트하지 않고 Task 3의 실제 실행으로 확인한다.
- **종목 상태는 `SymbolState` dataclass 하나를 `Types.PICKLED_BYTE_ARRAY()` `ValueState`에 통째로 넣는다.** 명세서 2.6 3번의 상태(σ_daily, 손절선 맵, 오늘 보낸 표시, 5분 구간 첫·끝 가격, 당일 Σr₅²)를 Flink 상태 다섯 개로 쪼개지 않는다. 구독 상한이 40종목이라 틱마다 피클하는 비용은 문제가 되지 않는다.
- **5분 구간은 별도 윈도 연산자가 아니라 같은 함수 안의 이벤트 시각 타이머로 닫는다.** 구간 `[⌊ts/5분⌋·5분, +5분)`. 틱이 다음 구간에 오면 그 자리에서 앞 구간을 닫고, 틱이 끊긴 종목은 타이머(구간 끝 시각)가 워터마크에 닿을 때 닫는다. 이미 닫힌 구간보다 이른 틱(늦은 틱)은 구간에 넣지 않되 알림 판정은 한다.
- **워터마크:** `price.tick`은 `ts` 기준 지연 5초(`for_bounded_out_of_orderness(5초)`). 제어 스트림(`ref.instrument`+`rule.stoploss`)은 Kafka 레코드 시각에 `for_monotonous_timestamps().with_idleness(10초)`. 두 입력 연산자의 워터마크는 둘 중 작은 값이라, 제어 스트림이 유휴로 빠지지 않으면 타이머가 영영 안 돈다.
- **체크포인트를 켜지 않는다.** 잡이 다시 뜨면 제어 토픽(compact)은 처음부터 읽어 σ와 손절선을 복구하고, `price.tick`은 최신부터 읽는다. '오늘 보낸 표시'는 사라지므로 같은 알림이 다시 나갈 수 있는데, `alert_id`를 결정적으로 만들어 알림 컨슈머(JMC-62, 명세서 4.5 "같은 `alert_id`는 한 번만 저장")가 거른다. 재시작 전략은 fixed-delay 10회·10초.
- **`alert_id`:** `surge:{market}:{symbol}:{day}:{up|down}`, `stoploss:{market}:{symbol}:{day}:{user_key}`. `day`는 시장 날짜(`kr` Asia/Seoul, `us` America/New_York) `YYYY-MM-DD`.
- **키가 있는 Kafka 싱크는 Table API로 만든다.** PyFlink DataStream `KafkaRecordSerializationSchema`의 키 스키마는 원소 전체를 직렬화해서 필드 하나를 키로 뽑을 수 없다. `Row(k, v)` 스트림을 `from_data_stream`으로 바꿔 `'key.format'='raw', 'key.fields'='k', 'value.format'='raw', 'value.fields-include'='EXCEPT_KEY'` 테이블에 넣고 `StatementSet.attach_as_datastream()`으로 같은 잡에 붙인다(이미지에서 `attach_as_datastream` 있음을 확인했다).
- **잡 제출은 일회성 컨테이너 `flink-alert-job`이 한다**(`kafka-init`과 같은 방식). `flink list -r`에 `alert_job`이 있으면 제출하지 않고 0으로 끝난다. 잡매니저가 다시 뜨면(HA 없음) 잡이 사라지므로 `up`마다 다시 확인해야 한다.
- **값의 null 규칙:** `alert.event`는 2.6 표의 필드를 항상 모두 담고, 해당 없거나 모르면 `null`(급변의 `user_key`·`stop_price`, σ가 없을 때 손절선 알림의 `sigma_daily`·`multiple`, `prev_close`가 없을 때 `day_return`·`multiple`).
- **범위 밖**: Django의 `rule.stoploss` 발행과 알림 컨슈머·Channels(JMC-62), 미국 장중 감시(확장), 실시간 시세 화면(만들지 않음, 4.5).

## Global Constraints

- 브랜치 `feature/infra-flink-alert-job`(develop에서). 커밋은 `<타입>(<영역>): <한글 요약>`, Flink 잡·Compose는 `infra`, 명세서·안내 문서는 `docs`. 마침표 없음.
- 명세서 0·2.6: 급변은 `|day_return| ≥ 2.5 × sigma_daily`, `sigma_daily = sigma_ann / √252`, 종목·방향별 하루 1회. 손절선은 `price ≤ stop_price`, 사용자별 하루 1회. `rv_intraday = √Σ r₅²`, `r₅ = ln(끝가격 / 첫가격)`. `sigma_daily`가 없으면 급변을 판단하지 않는다.
- 명세서 2.6 토픽 값(필드 이름 그대로):
  - `alert.event`: `alert_id, type(surge/stoploss), market, currency, symbol, user_key, ts, price, day_return, sigma_daily, multiple, rv_intraday, stop_price`
  - `price.stat`: `market, symbol, ts, price, day_return, rv_intraday`
  - 입력 `price.tick`: `market, currency, symbol, ts, price, volume, prev_close, replay` / `ref.instrument`: `market, symbol, sigma_ann, as_of`(`sigma_ann`은 연환산 소수, 예 0.35) / `rule.stoploss`: `market, symbol, user_key, stop_price`(해제는 `stop_price: null`)
  - 키는 모두 `"{market}:{symbol}"`, 값은 `json.dumps(..., ensure_ascii=False)`.
- 명세서 1장: 시각은 UTC, `YYYY-MM-DDTHH:MM:SSZ`(초 단위).
- **`alert_logic.py`는 Python 3.10에서 돈다**(Flink 이미지). 3.11 이상 문법·API를 쓰지 않는다. 특히 `datetime.fromisoformat`은 3.10에서 끝의 `Z`를 못 읽으므로 `strptime(ts, "%Y-%m-%dT%H:%M:%SZ")`를 쓴다.
- `alert_logic.py`는 `pyflink`·`confluent_kafka`·`streamlib`을 가져오지 않는다(Flink 이미지에 `confluent_kafka`가 없다).
- 서비스 문구 규칙: 알림 값에 매수·매도 판정 필드를 넣지 않는다(사실만).
- 주석은 '왜'만, 한글, 근거가 명세서에 있으면 절 번호.
- 테스트: `.venv/Scripts/python -m pytest pipelines/flink/tests -q`(저장소 루트). Compose 명령은 `docker compose -f infra/docker-compose.yml --env-file .env ...`.

## Review Focus

1. **Flink 이미지(Python 3.10)에서만 깨지는 코드** → 호스트 3.12 테스트는 통과하는데 잡이 첫 틱에서 죽는다. Task 1의 `test_ts_ms_parses_z_suffix`가 `strptime` 사용을 못 박고, Task 2 Step 4가 컨테이너 Python으로 `parse_tick`을 한 번 돌린다.
2. **제어 스트림이 조용해 워터마크가 멈춘다** → 알림은 나가는데 `price.stat`이 하나도 안 나온다. Task 2의 `with_idleness`, Task 3 Step 5가 리플레이 중 `price.stat`이 나오는지 본다.
3. **잡이 다시 뜨거나 두 번 제출된다** → 같은 날 같은 알림이 다시 나가도 `alert_id`가 같아 컨슈머가 한 번만 저장하고, `up`을 두 번 해도 잡은 하나다. Task 1의 `test_alert_id_is_deterministic_across_restart`, Task 2 Step 6.
4. **값이 비거나 이상한 입력**(깨진 JSON, `prev_close` 0·없음, `sigma_ann` 0·음수·NaN·null) → 잡이 죽지 않고 그 판정만 건너뛴다. σ가 없어도 손절선은 판단한다. Task 1의 `test_parse_tick_rejects_bad_input`, `test_bad_sigma_disables_surge_only`, `test_missing_prev_close_still_checks_stoploss`.
5. **손절선이 바뀌거나 풀린다** → 해제(`null`) 뒤에는 알림이 없고, 이미 가격 아래인 손절선을 새로 걸면 다음 틱에 한 번만 나간다. 같은 날 알림 뒤 손절선을 다시 걸어도 그날은 다시 안 나간다. Task 1의 `test_stoploss_release_and_reset_rules`.

---

## File Structure

| 파일 | 책임 |
| --- | --- |
| `pipelines/flink/alert_logic.py` (새) | 입력 파싱, `SymbolState`, 틱·제어·구간 닫기 판정. 표준 라이브러리만 |
| `pipelines/flink/alert_job.py` (새) | PyFlink 잡: 소스 셋, `connect`, `KeyedCoProcessFunction`, Table API 싱크 둘 |
| `pipelines/flink/tests/conftest.py`, `test_alert_logic.py` (새) | `pipelines/flink`를 `sys.path`에 넣고 로직을 테스트 |
| `pipelines/flink/.gitkeep` (삭제) | |
| `infra/flink/submit-alert-job.sh` (새) | 잡이 없을 때만 `flink run -d` |
| `infra/docker-compose.yml` (수정) | `flink-alert-job` 서비스, Flink 재시작 전략 |
| `docs/spec.md` 2.1·2.6, `README.md`, `CLAUDE.md` (수정) | 결정 반영, "`pipelines/flink/`는 빈 뼈대" 문장 고침 |

---

### Task 1: 판정 로직 `alert_logic.py`

**Files:**
- Create: `pipelines/flink/alert_logic.py`, `pipelines/flink/tests/conftest.py`, `pipelines/flink/tests/test_alert_logic.py`
- Delete: `pipelines/flink/.gitkeep`

**Interfaces:**
- Produces (Task 2가 쓴다):
  - 상수 `SURGE_MULTIPLE = 2.5`, `WINDOW_MS = 300_000`, `TRADING_DAYS = 252`, `MARKET_TZ = {"kr": "Asia/Seoul", "us": "America/New_York"}`
  - `ts_ms(ts: str) -> int` / `iso(ms: int) -> str`
  - `parse_tick(raw: str) -> dict | None` — `market, symbol, ts, price`가 있고 `price > 0`이면 dict(`currency`, `prev_close`는 그대로, `prev_close`가 0 이하·없음이면 `None`으로 바꾼다), 아니면 `None`
  - `parse_control(raw: str, kind: str) -> dict | None` — `kind`는 `"ref"`·`"stop"`, 결과 dict에 `"kind"`를 더한다. 필수 필드(ref: `market, symbol`, stop: `market, symbol, user_key`)가 없거나 JSON이 깨지면 `None`
  - `key_of(msg: dict) -> str` — `"{market}:{symbol}"`
  - `@dataclass class SymbolState`: `market, symbol, currency: str|None`, `sigma_daily: float|None`, `stops: dict[str, float]`, `day: str|None`, `sent: set[str]`, `bucket_start: int|None`, `first: float|None`, `last: float|None`, `prev_close: float|None`, `sum_r5_sq: float = 0.0` (가변 기본값은 `field(default_factory=...)`)
  - `on_control(s: SymbolState, msg: dict) -> None`
  - `on_tick(s: SymbolState, tick: dict) -> tuple[list[dict], list[dict], int | None]` — (알림 값들, `price.stat` 값들, 새로 걸 타이머 시각 ms 또는 `None`)
  - `close_bucket(s: SymbolState, end_ms: int) -> dict | None` — `s.bucket_start + WINDOW_MS == end_ms`일 때만 구간을 닫고 `price.stat` 값을 돌려준다(이미 닫힌 구간의 늦은 타이머는 `None`)

`on_tick` 순서(이 순서가 테스트를 결정한다):
1. 상태에 `market, symbol, currency, prev_close`를 틱 값으로 채운다.
2. 틱 구간 `b = ts − ts % WINDOW_MS`. 열린 구간이 있고 `b > bucket_start`면 `close_bucket(s, bucket_start + WINDOW_MS)` 결과를 stats에 넣는다.
3. 시장 날짜 `d`가 `s.day`보다 뒤면(문자열 비교) `day = d`, `sent`·`sum_r5_sq`·열린 구간을 비운다. 앞이면 날짜를 되돌리지 않는다.
4. 열린 구간이 없으면 `b`로 열고(`first = last = price`) 타이머 `b + WINDOW_MS`를 돌려준다. 같은 구간이면 `last = price`. `b < bucket_start`(늦은 틱)면 구간을 건드리지 않는다.
5. 급변: `sigma_daily`와 `prev_close`가 있고 `|r| ≥ SURGE_MULTIPLE × sigma_daily`, 방향 `up`(r > 0)/`down`, `sent`에 `surge:{방향}`이 없으면 알림. 손절선: `stops`의 각 `user_key`에 대해 `price ≤ stop_price`이고 `sent`에 `stoploss:{user_key}`가 없으면 알림. 알림의 `rv_intraday`는 지금까지 닫힌 구간의 `√sum_r5_sq`, `ts`는 틱의 `ts` 그대로.

`close_bucket`: `r₅ = ln(last/first)`, `sum_r5_sq += r₅²`, 구간을 비우고 `{market, symbol, ts: iso(end_ms), price: last, day_return: last/prev_close − 1 또는 None, rv_intraday: √sum_r5_sq}`.

`on_control`: ref → `sigma_ann`이 유한한 양수면 `sigma_daily = sigma_ann / √252`, 아니면 `None`. stop → `stop_price`가 유한한 양수면 `stops[user_key] = stop_price`, `null`·0 이하면 `stops`에서 뺀다.

- [ ] **Step 1: 실패하는 테스트 작성** (`test_alert_logic.py`. 헬퍼 `tick(price, ts="2026-12-09T01:00:00Z", prev_close=100.0)`는 `kr`·`KRW`·`005930` 틱 dict를 바로 만들고(`parse_tick`을 거치지 않는다), `state(sigma_daily=None)`는 `SymbolState(sigma_daily=...)`를 돌려준다. `sigma_daily = 0.02`면 급변 기준은 `|r| ≥ 0.05`)

```python
def test_ts_ms_parses_z_suffix():
    assert ts_ms("2026-12-09T00:06:35Z") == 1796774795000
    assert iso(1796774795000) == "2026-12-09T00:06:35Z"

def test_parse_tick_rejects_bad_input():
    assert parse_tick("not json") is None
    assert parse_tick('{"market":"kr","symbol":"005930","ts":"2026-12-09T00:00:00Z"}') is None  # price 없음
    assert parse_tick('{"market":"kr","symbol":"005930","ts":"2026-12-09T00:00:00Z","price":0}') is None
    t = parse_tick('{"market":"kr","currency":"KRW","symbol":"005930","ts":"2026-12-09T00:00:00Z","price":100,"prev_close":0}')
    assert t["prev_close"] is None

def test_surge_once_per_direction_per_day():
    s = state(sigma_daily=0.02)
    a, _, _ = on_tick(s, tick(105.0))            # +5% = 2.5배 → 경계 포함
    assert [x["type"] for x in a] == ["surge"]
    assert a[0]["alert_id"] == "surge:kr:005930:2026-12-09:up"
    assert a[0]["multiple"] == pytest.approx(2.5) and a[0]["user_key"] is None and a[0]["stop_price"] is None
    assert on_tick(s, tick(106.0, ts="2026-12-09T01:00:10Z"))[0] == []   # 같은 방향 두 번째
    a, _, _ = on_tick(s, tick(94.0, ts="2026-12-09T01:00:20Z"))
    assert a[0]["alert_id"].endswith(":down")
    assert on_tick(s, tick(104.9, ts="2026-12-09T01:00:30Z"))[0] == []   # 2.45배 → 기준 미만

def test_day_rollover_resets_sent_and_rv():
    # 2026-12-09T15:00:00Z = KST 12-10 00:00 → 시장 날짜가 바뀐다
    s = state(sigma_daily=0.02); on_tick(s, tick(105.0))
    s.sum_r5_sq = 0.01
    a, _, _ = on_tick(s, tick(105.0, ts="2026-12-09T15:00:00Z"))
    assert a[0]["alert_id"] == "surge:kr:005930:2026-12-10:up"
    assert a[0]["rv_intraday"] == 0.0

def test_no_sigma_no_surge():
    assert on_tick(state(sigma_daily=None), tick(150.0))[0] == []

def test_bad_sigma_disables_surge_only():
    s = state()
    for bad in (0, -0.1, float("nan"), None):
        on_control(s, {"kind": "ref", "market": "kr", "symbol": "005930", "sigma_ann": bad})
        assert s.sigma_daily is None
    on_control(s, {"kind": "stop", "market": "kr", "symbol": "005930", "user_key": "u1", "stop_price": 90.0})
    a, _, _ = on_tick(s, tick(80.0))
    assert [x["type"] for x in a] == ["stoploss"] and a[0]["sigma_daily"] is None and a[0]["multiple"] is None

def test_missing_prev_close_still_checks_stoploss():
    s = state(sigma_daily=0.02); s.stops["u1"] = 90.0
    a, _, _ = on_tick(s, tick(80.0, prev_close=None))
    assert [x["type"] for x in a] == ["stoploss"] and a[0]["day_return"] is None

def test_stoploss_release_and_reset_rules():
    s = state()
    stop = lambda p: on_control(s, {"kind": "stop", "market": "kr", "symbol": "005930", "user_key": "u1", "stop_price": p})
    stop(90.0); stop(None)
    assert on_tick(s, tick(80.0))[0] == []                                   # 해제 뒤 없음
    stop(90.0)
    a, _, _ = on_tick(s, tick(85.0, ts="2026-12-09T01:00:10Z"))              # 이미 아래 → 다음 틱에 한 번
    assert a[0]["alert_id"] == "stoploss:kr:005930:2026-12-09:u1" and a[0]["stop_price"] == 90.0
    stop(95.0)
    assert on_tick(s, tick(84.0, ts="2026-12-09T01:00:20Z"))[0] == []        # 같은 날 다시 걸어도 없음

def test_alert_id_is_deterministic_across_restart():
    a1 = on_tick(state(sigma_daily=0.02), tick(105.0))[0][0]
    a2 = on_tick(state(sigma_daily=0.02), tick(107.0, ts="2026-12-09T03:00:00Z"))[0][0]
    assert a1["alert_id"] == a2["alert_id"]

def test_bucket_closes_on_next_bucket_tick():
    s = state()
    _, st, timer = on_tick(s, tick(100.0, ts="2026-12-09T01:00:00Z"))
    assert st == [] and timer == ts_ms("2026-12-09T01:05:00Z")
    on_tick(s, tick(102.0, ts="2026-12-09T01:04:59Z"))
    _, st, timer = on_tick(s, tick(103.0, ts="2026-12-09T01:05:00Z"))
    assert st[0]["ts"] == "2026-12-09T01:05:00Z" and st[0]["price"] == 102.0
    assert st[0]["rv_intraday"] == pytest.approx(abs(math.log(1.02)))
    assert st[0]["day_return"] == pytest.approx(0.02) and timer == ts_ms("2026-12-09T01:10:00Z")

def test_timer_closes_bucket_and_accumulates():
    s = state()
    on_tick(s, tick(100.0, ts="2026-12-09T01:00:00Z")); on_tick(s, tick(101.0, ts="2026-12-09T01:01:00Z"))
    st = close_bucket(s, ts_ms("2026-12-09T01:05:00Z"))
    on_tick(s, tick(101.0, ts="2026-12-09T01:06:00Z")); on_tick(s, tick(99.0, ts="2026-12-09T01:07:00Z"))
    st2 = close_bucket(s, ts_ms("2026-12-09T01:10:00Z"))
    assert st2["rv_intraday"] == pytest.approx(math.sqrt(math.log(1.01) ** 2 + math.log(99 / 101) ** 2))
    assert close_bucket(s, ts_ms("2026-12-09T01:10:00Z")) is None            # 이미 닫힘

def test_late_tick_skips_bucket_but_alerts():
    s = state(sigma_daily=0.02)
    on_tick(s, tick(100.0, ts="2026-12-09T01:06:00Z"))
    a, st, timer = on_tick(s, tick(106.0, ts="2026-12-09T01:04:00Z"))
    assert [x["type"] for x in a] == ["surge"] and st == [] and timer is None and s.last == 100.0
```

- [ ] **Step 2: 실패 확인** — `.venv/Scripts/python -m pytest pipelines/flink/tests -q` → `ModuleNotFoundError: No module named 'alert_logic'`

- [ ] **Step 3: `alert_logic.py` 구현**, `conftest.py`(`sys.path.insert(0, <pipelines/flink>)`), `.gitkeep` 삭제. 위 Interfaces와 `on_tick` 순서를 따른다. 시장 날짜는 `zoneinfo.ZoneInfo(MARKET_TZ[market])`.

- [ ] **Step 4: 통과 확인** — 같은 명령 → 전부 PASS

- [ ] **Step 5: Commit** — `feat(infra): Flink 알림 잡의 급변·손절선·장중 변동성 판정 로직 추가`

---

### Task 2: PyFlink 잡과 자동 제출

**Files:**
- Create: `pipelines/flink/alert_job.py`, `infra/flink/submit-alert-job.sh`
- Modify: `infra/docker-compose.yml` (`flink-alert-job` 서비스, `&flink-properties`에 재시작 전략)

**Interfaces:**
- Consumes: Task 1의 `parse_tick`, `parse_control`, `key_of`, `ts_ms`, `SymbolState`, `on_tick`, `on_control`, `close_bucket`
- Produces: Flink 잡 이름 `alert_job`(제출 스크립트가 이 이름으로 찾는다). 환경변수 `KAFKA_BOOTSTRAP`(기본 `kafka:9092`), 소비자 그룹 `alert-job`

잡 구성:
- 소스: `KafkaSource`(`SimpleStringSchema`) 셋. `price.tick`은 `KafkaOffsetsInitializer.latest()`, `ref.instrument`·`rule.stoploss`는 `earliest()`(compact 토픽에서 상태를 다시 만든다).
- 틱: `from_source(..., WatermarkStrategy.no_watermarks())` → `flat_map(parse_tick)`(`None`은 버림, `output_type=Types.PICKLED_BYTE_ARRAY()`) → `assign_timestamps_and_watermarks(for_bounded_out_of_orderness(Duration.of_seconds(5)).with_timestamp_assigner(ts 필드 → ts_ms))`.
- 제어: 두 소스를 각각 `for_monotonous_timestamps().with_idleness(Duration.of_seconds(10))`로 읽어 `parse_control(raw, "ref"|"stop")` → `union`.
- `ticks.connect(control).key_by(key_of, key_of, key_type=Types.STRING()).process(AlertFunction(), output_type=Types.ROW_NAMED(["topic","k","v"], [STRING]*3))`. `AlertFunction(KeyedCoProcessFunction)`: `open`에서 `ValueStateDescriptor("symbol", Types.PICKLED_BYTE_ARRAY())`, 요소·타이머마다 상태를 읽어(없으면 `SymbolState()`) 로직 함수를 부르고 되돌려 쓴다. `on_tick`이 준 타이머는 `register_event_time_timer`, `on_timer`는 `close_bucket(s, timestamp)`.
- 출력: `topic` 필드로 두 스트림을 걸러 `Row(k, v)`로 바꾸고, 결정에 적은 `raw` 키·값 테이블 `alert_event`·`price_stat`에 `StatementSet.add_insert` → `attach_as_datastream()` → `env.execute("alert_job")`.

- [ ] **Step 1: `alert_job.py` 작성** (위 구성, `if __name__ == "__main__":` 아래에서 실행)

- [ ] **Step 2: 제출 스크립트와 Compose**
  - `submit-alert-job.sh`: `set -euo pipefail`; `flink list -r -m flink-jobmanager:8081`에 `alert_job`이 있으면 "이미 실행 중"을 찍고 0으로 끝. 없으면 `flink run -d -m flink-jobmanager:8081 -py /opt/project/pipelines/flink/alert_job.py -pyfs /opt/project/pipelines/flink`.
  - `flink-alert-job` 서비스: `image: jmc-flink:local`, `profiles: [realtime]`, `command: ["bash", "/opt/submit-alert-job.sh"]`, 스크립트를 읽기 전용으로 붙이고 `../pipelines:/opt/project/pipelines:ro`, `restart: "no"`, `environment: KAFKA_BOOTSTRAP: kafka:9092`, `depends_on`: `flink-taskmanager` healthy, `kafka-init` completed_successfully.
  - `&flink-properties`에 `restart-strategy.type: fixed-delay`, `restart-strategy.fixed-delay.attempts: 10`, `restart-strategy.fixed-delay.delay: 10 s`(체크포인트 없이도 깨진 입력 하나로 잡이 영영 멈추지 않게, 결정 참고).

- [ ] **Step 3: 기동** — `docker compose -f infra/docker-compose.yml --env-file .env --profile realtime up -d --build` → `docker compose ... ps -a flink-alert-job`이 `Exited (0)`, `curl -s http://127.0.0.1:8082/jobs/overview`에 `"name":"alert_job"`, `"state":"RUNNING"`. 실패하면 `docker compose ... logs flink-alert-job`과 `logs flink-taskmanager`.

- [ ] **Step 4: Python 3.10 확인** — `docker compose ... exec flink-jobmanager python3 -c "import sys; sys.path.insert(0, '/opt/project/pipelines/flink'); import alert_logic as a; print(a.parse_tick('{\"market\":\"kr\",\"symbol\":\"005930\",\"ts\":\"2026-12-09T00:06:35Z\",\"price\":1}'))"` → dict가 찍힌다(예외 없음).

- [ ] **Step 5: 제어 스트림 연결 확인** — 키 `kr:005930`으로 `rule.stoploss`에 `{"market":"kr","symbol":"005930","user_key":"plan-check","stop_price":999999999}`를 콘솔 프로듀서(`docker exec -i jmc-kafka-1 /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server localhost:9092 --topic rule.stoploss --property parse.key=true --property key.separator='|'`)로 보내고, Flink 화면(`127.0.0.1:8082`)의 잡 그래프에서 제어 쪽 `Records Received`가 늘었는지 본다. 이 손절선은 Task 3에서 그대로 쓴다.

- [ ] **Step 6: 중복 제출 방지 확인** — `docker compose ... up -d flink-alert-job`을 한 번 더 → 로그에 "이미 실행 중", `jobs/overview`의 RUNNING `alert_job`은 하나.

- [ ] **Step 7: Commit** — `feat(infra): PyFlink 알림 잡과 realtime 기동 때 자동 제출 추가`

---

### Task 3: 리플레이로 끝까지 확인하고 문서 맞추기

**Files:**
- Modify: `docs/spec.md`(2.1 표의 `realtime` 행, 2.6 Flink 잡), `README.md`(실시간 경로 문단), `CLAUDE.md`(현재 코드 문장)

**Interfaces:**
- Consumes: Task 2의 실행 중인 `alert_job`, Task 2 Step 5의 `plan-check` 손절선
- Produces: JMC-62가 읽을 `alert.event` 실제 값(명세서 2.6에 예시 한 줄)

장중에는 `kis-ws`의 실제 틱이 섞이므로 장이 닫힌 시간(KST 15:40 이후)에 한다.

- [ ] **Step 1: 원래 σ 보관** — `docker exec jmc-kafka-1 /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic ref.instrument --from-beginning --property print.key=true --timeout-ms 15000 | grep '^kr:005930'` → 마지막 줄을 적어 둔다(없으면 Step 6에서 되돌릴 것이 없다).

- [ ] **Step 2: 급변이 반드시 나게 σ를 작게** — `ref.instrument`에 키 `kr:005930`, `{"market":"kr","symbol":"005930","sigma_ann":0.01,"as_of":"2026-12-09"}`(σ_daily ≈ 0.00063 → 기준 ≈ 0.16%).

- [ ] **Step 3: 결과 구독을 띄운다**(별도 터미널, `--property print.key=true`): `alert.event`, `price.stat` 각각.

- [ ] **Step 4: 리플레이** — `docker compose ... --profile realtime run --rm --entrypoint python kis-ws replay.py --date 2026-12-09 --speed 60`

- [ ] **Step 5: 확인** — 기대 결과:
  - `alert.event`에 키 `kr:005930`, `alert_id`가 `surge:kr:005930:<오늘 KST>:up|down`인 줄이 방향마다 최대 한 번(2026-12-09 녹화는 전일 대비 하락이라 `down`), `stoploss:kr:005930:<오늘>:plan-check`가 정확히 한 번. 2.6 표의 13개 필드가 모두 있다.
  - `price.stat`에 리플레이 도중 키 `kr:…` 줄이 나오고 `ts`가 5분 경계(`:00:00Z`, `:05:00Z` …)이며 `rv_intraday`가 0 이상.
  - 하나도 안 나오면: 알림만 없으면 Step 2 값이 상태에 들어갔는지(Task 2 Step 5와 같은 방법), `price.stat`만 없으면 워터마크(Review Focus 2)를 Flink 화면의 Watermarks 탭에서 본다.

- [ ] **Step 6: 되돌리기** — Step 1의 줄을 다시 보내고(없었으면 그 키로 실제 `publish_ref`를 다시 돌린다: `docker exec jmc-airflow-scheduler-1 bash -c "spark-submit --master \$SPARK_MASTER_URL --jars \$JDBC_JAR /opt/project/pipelines/spark/publish_ref.py --market kr"`), `rule.stoploss`에 `plan-check`의 `stop_price: null`을 보낸다.

- [ ] **Step 7: 명세서·안내 문서**
  - 2.1 `realtime` 행 서비스 목록에 `flink-alert-job`(알림 잡이 없으면 제출하고 끝난다)을 더한다.
  - 2.6 Flink 잡 목록 아래에: `alert_id` 형식, 체크포인트 없이 다시 뜨면 제어 토픽은 처음부터·틱은 최신부터 읽고 중복 알림은 `alert_id`로 거른다는 것, 제어 스트림 유휴 처리, 늦은 틱 규칙, null 규칙. Step 5에서 받은 `alert.event` 한 줄을 예시로(`user_key`는 `plan-check` 그대로).
  - README 실시간 문단: `realtime`을 올리면 알림 잡이 자동 제출되고 Flink 화면은 `127.0.0.1:8082`라는 한 줄.
  - `CLAUDE.md` 프로젝트 절의 "`pipelines/flink/`는 아직 빈 뼈대다."를 "Flink 알림 잡(`pipelines/flink/alert_job.py`)이 급변·손절선을 `alert.event`로 보낸다."로.

- [ ] **Step 8: 전체 테스트** — `.venv/Scripts/python -m pytest pipelines/flink/tests pipelines/stream/tests -q` → 전부 통과.

- [ ] **Step 9: Commit** — `docs(infra): Flink 알림 잡의 alert_id·재시작 규칙을 명세서에 반영`
