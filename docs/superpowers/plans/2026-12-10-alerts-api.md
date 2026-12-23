# 알림 API 구현 계획 (JMC-62)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 급변·손절선·새 공시(실시간)와 점검일·급한 변화·심리 전환(일별)을 사용자별 `Alert`로 저장하고 WebSocket과 `GET`·`PATCH /alerts`로 내보낸다.

**Architecture:** 새 Django 앱 `backend/alerts/`. 알림을 만드는 두 곳(`consume_alerts` Kafka 컨슈머, `daily_alerts` 일별 명령)이 `deliver()` 하나를 불러 중복을 거르고 저장한 뒤 Channels 그룹 `user_{id}`로 보낸다. 손절선은 보유 저장·포트폴리오 삭제·탈퇴 뒤 `rule.stoploss`로 발행한다.

**Tech Stack:** Django 5.2, DRF, Channels 4 + channels-redis, daphne, confluent-kafka, PostgreSQL, Redis.

**Spec:** `docs/superpowers/specs/2026-12-10-alerts-api-design.md` (이하 '설계'). 실시간 규칙은 `docs/spec.md` 4.5·2.6·4.2('명세서').

## Global Constraints

- 서버는 문장을 만들지 않는다. 한 건은 `{id, type, payload, created_at, read_at}`이고 `id`는 `Alert` pk다.
- Kafka 발행 실패, 채널 레이어 전송 실패는 기록만 하고 저장·응답을 막지 않는다.
- 한 사용자에게 같은 `alert_id`는 한 번만 저장한다.
- 테스트는 실제 Kafka·Redis 없이 돈다: `cd backend && python manage.py test alerts` (PostgreSQL은 떠 있어야 한다).
- 테스트를 먼저 실패시키는 절차는 요구하지 않는다(CLAUDE.md: TDD는 요청할 때만). 각 태스크는 테스트와 구현을 함께 쓰고 통과를 확인한 뒤 커밋한다.
- 주석은 한글로, 코드만 봐서는 알 수 없는 이유만 적는다. 근거가 명세서에 있으면 절 번호를 적는다.
- 커밋은 `feat(backend): …추가` 형식, 태스크 하나에 커밋 하나. 끝에 `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- 의존성: `channels>=4.2,<4.3`, `channels-redis>=4.2,<4.3`, `confluent-kafka>=2.6,<3`(루트 `requirements.txt`와 같은 범위).
- KIS·주문 API는 건드리지 않는다. `.env` 값을 출력하지 않는다.

## Review Focus

1. Kafka가 꺼진 채 `PUT /portfolio`로 손절선을 바꾼다 → 200이고 저장된다 (Task 3).
2. 같은 `alert_id`가 다시 온다(Flink 재시작, 명령 재실행) → 행도 전송도 한 번 (Task 1, 6).
3. 한 사용자가 공시 종목을 보유하면서 관심 등록도 했다 / BRK.A·BRK.B를 같이 가졌다 → 알림 한 건 (Task 4).
4. `alert.event`의 `day_return`·`multiple`이 `null`이거나 종목 이름이 없다 → 그대로 저장하고 죽지 않는다 (Task 4).
5. 보유가 없거나 평가할 수 없는 포트폴리오가 섞여 있다 → 그것만 건너뛰고 나머지는 알림이 나간다 (Task 6).

## 파일 구조

| 파일 | 책임 |
| --- | --- |
| `backend/alerts/models.py` | `Alert` |
| `backend/alerts/deliver.py` | `serialize`, `deliver` |
| `backend/alerts/consumers.py` | `AlertConsumer`(WebSocket) |
| `backend/alerts/views.py` | `GET /alerts`, `PATCH /alerts/{id}` |
| `backend/alerts/kafka.py` | Django 쪽 Kafka 프로듀서 한 개(`send`) |
| `backend/alerts/stoploss.py` | 손절선 값 계산과 `rule.stoploss` 발행 |
| `backend/alerts/consume.py` | 토픽 메시지 → `deliver` (순수 처리 함수와 루프) |
| `backend/alerts/daily.py` | 일별 알림 판정 함수와 `run()` |
| `backend/alerts/management/commands/{consume_alerts,daily_alerts,sync_stoploss}.py` | 얇은 명령 |
| `backend/alerts/tests/test_*.py` | 태스크별 테스트 |
| 수정: `config/settings.py`, `config/asgi.py`, `config/urls.py`, `requirements.txt`, `portfolio/views.py`, `accounts/views.py`, `risk/allocation.py`, `infra/docker-compose.yml`, `docs/spec.md`, `CLAUDE.md` | |

---

### Task 1: Alert 모델, deliver, WebSocket

**Files:**
- Create: `backend/alerts/{__init__,apps,models,deliver,consumers}.py`, `backend/alerts/migrations/0001_initial.py`, `backend/alerts/tests/{__init__,test_deliver,test_ws}.py`
- Modify: `backend/requirements.txt`, `backend/config/settings.py`, `backend/config/asgi.py`

**Interfaces (Produces):**
- `Alert(user FK CASCADE related_name="alerts", type CharField(12), alert_id CharField(200), instrument FK market.Instrument null PROTECT, payload JSONField, created_at auto_now_add, read_at null)`. 유일 `(user, alert_id)`, 색인 `(user, -created_at)`.
- `alerts.deliver.serialize(a: Alert) -> dict` — `{id, type, payload, created_at, read_at}`. 시각은 DRF `DateTimeField().to_representation`으로 만들어 REST 응답과 WebSocket 메시지의 문자열이 같게 한다.
- `alerts.deliver.deliver(user_id: int, type: str, alert_id: str, payload: dict, instrument=None) -> Alert | None` — `get_or_create`. 이미 있으면 `None`. 새로 넣었으면 `transaction.on_commit`에서 `group_send(f"user_{user_id}", {"type": "alert.message", "alert": serialize(a)})`. 전송 예외는 `logger.warning`으로만 남긴다.
- `alerts.consumers.AlertConsumer(AsyncJsonWebsocketConsumer)` — `scope["user"]`가 로그인 사용자면 그룹에 넣고 accept, 아니면 close. `alert_message(event)`는 `event["alert"]`를 그대로 보낸다. 받은 메시지는 무시.

- [ ] **Step 1: 설정**
  - `requirements.txt`에 세 의존성, `INSTALLED_APPS`에 `"channels"`, `"alerts"`.
  - `CHANNEL_LAYERS`: `channels_redis.core.RedisChannelLayer`, `hosts: [REDIS_URL]`. `manage.py test`일 때는 `channels.layers.InMemoryChannelLayer`(이미 있는 CACHES 분기 옆).
  - `KAFKA_BOOTSTRAP = env("KAFKA_BOOTSTRAP", "127.0.0.1:9094")` (Task 3·4가 쓴다).
  - `asgi.py`: `ProtocolTypeRouter({"http": get_asgi_application(), "websocket": AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter([path("ws/alerts/", AlertConsumer.as_asgi())])))})`. `get_asgi_application()`을 부른 뒤에 `alerts.consumers`를 import한다(앱 로딩 전 모델 import 오류). 기존 `import config.urls` 미리 읽기는 남긴다.
- [ ] **Step 2: 모델과 마이그레이션** (`python manage.py makemigrations alerts`)
- [ ] **Step 3: 테스트** (`test_deliver.py`, `test_ws.py`)
  - `test_same_alert_id_saved_once`: 같은 인자로 `deliver` 두 번 → 첫 번째는 `Alert`, 두 번째는 `None`, 행 1개.
  - `test_same_alert_id_goes_to_each_user`: 두 사용자에게 같은 `alert_id` → 행 2개.
  - `test_send_failure_keeps_row`: `group_send`가 예외를 던지게 patch → 행은 남고 예외가 밖으로 안 나온다.
  - `test_serialize_shape`: 키가 정확히 `{id, type, payload, created_at, read_at}`.
  - `test_anonymous_is_rejected`: `WebsocketCommunicator`로 익명 접속 → `connected is False`.
  - `test_logged_in_receives_alert`: 사용자 scope로 접속한 뒤 `deliver(...)`(on_commit 실행) → `receive_json_from()`이 `serialize` 결과와 같다.
  - `test_other_user_receives_nothing`: 다른 사용자에게 `deliver` → `receive_nothing()`.
- [ ] **Step 4: 구현 후 실행** — `python manage.py test alerts` 전부 통과, `python manage.py check` 경고 없음.
- [ ] **Step 5: 커밋** — `feat(backend): Alert 모델과 알림 WebSocket 추가`

### Task 2: GET /alerts, PATCH /alerts/{id}

**Files:**
- Create: `backend/alerts/views.py`, `backend/alerts/tests/test_api.py`
- Modify: `backend/config/urls.py`(`re_path(r"^api/", …)` 위에 `path("api/alerts", …)`, `path("api/alerts/<int:pk>", …)`)

**Interfaces:** Consumes `serialize`. Produces 엔드포인트 둘.
- `GET /api/alerts` → 로그인 사용자의 알림 배열(페이지 없음), `created_at` 내림차순, 최대 50건.
- `PATCH /api/alerts/{id}` → 본문 없이 `read_at`을 지금으로 채우고 그 한 건을 돌려준다. 이미 읽은 건은 `read_at`을 바꾸지 않는다. 남의 알림·없는 알림은 404.

- [ ] **Step 1: 테스트**
  - `test_list_is_newest_first_and_capped`: 55건 만들기 → 50건, 첫 건이 가장 최근.
  - `test_list_only_mine`: 다른 사용자의 알림은 안 나온다.
  - `test_patch_marks_read_once`: 첫 PATCH로 `read_at`이 채워지고, 두 번째 PATCH 뒤에도 같은 값.
  - `test_patch_other_users_alert_is_404`.
  - `test_anonymous_is_rejected`: 로그인 없이 GET → 기존 API와 같은 거절 코드(다른 API 테스트가 기대하는 값을 따른다).
- [ ] **Step 2: 구현 후 실행** — `python manage.py test alerts.tests.test_api`
- [ ] **Step 3: 커밋** — `feat(backend): 알림 내역·읽음 처리 API 추가`

### Task 3: rule.stoploss 발행

**Files:**
- Create: `backend/alerts/kafka.py`, `backend/alerts/stoploss.py`, `backend/alerts/management/commands/sync_stoploss.py`, `backend/alerts/tests/test_stoploss.py`
- Modify: `backend/portfolio/views.py`(`portfolio` PUT, `portfolio_detail` DELETE — 5단계 주석 자리), `backend/accounts/views.py`(탈퇴 — 5단계 주석 자리)

**Interfaces (Produces):**
- `alerts.kafka.send(topic: str, key: str, value: dict) -> bool` — 모듈에 프로듀서 하나를 늦게 만든다(`bootstrap.servers=settings.KAFKA_BOOTSTRAP`, `message.timeout.ms=5000`). `produce` 뒤 `poll(0)`만 하고 기다리지 않는다(요청을 붙잡지 않게). 어떤 예외든 `logger.warning` 후 `False`. 값은 `json.dumps(ensure_ascii=False)`. 테스트는 `alerts.kafka._producer`를 가짜로 바꾼다.
- `alerts.kafka.flush(timeout: float = 10) -> None` — 명령이 끝날 때 쓴다.
- `alerts.stoploss.stop_prices(user) -> dict[tuple[str, str], float]` — `(market, symbol)` → 그 사용자의 모든 포트폴리오 손절선 중 최댓값(명세서 4.2).
- `alerts.stoploss.publish(user_key: str, keys, current: dict) -> None` — `keys`의 종목마다 `{"market", "symbol", "user_key", "stop_price": current.get(key)}`를 토픽 `rule.stoploss`, 키 `"{market}:{symbol}:{user_key}"`로 보낸다(해제는 `null`).

발행 규칙: 저장 전 `before = stop_prices(user)`, 커밋 뒤(`transaction.on_commit`) `after = stop_prices(user)`, 값이 달라진 종목만 `publish`. 탈퇴는 지우기 전에 `before`와 `user_key`를 잡아 두고 지운 뒤 전부 `null`로 보낸다. `sync_stoploss`는 손절선이 있는 모든 사용자의 현재 값을 전부 보내고 `flush`한다.

- [ ] **Step 1: 테스트** (가짜 프로듀서가 `(topic, key, value)`를 모은다. `captureOnCommitCallbacks(execute=True)` 사용)
  - `test_put_publishes_changed_stop`: 손절선 70000으로 저장 → `rule.stoploss`에 `stop_price == 70000`, 키 `kr:005930:{user_key}`.
  - `test_put_same_stop_publishes_nothing`: 같은 값으로 다시 저장 → 발행 0건.
  - `test_put_removed_holding_publishes_null`.
  - `test_two_portfolios_publish_highest`: 같은 종목을 두 포트폴리오에 60000·70000 → 70000. 70000짜리 포트폴리오를 DELETE → 60000.
  - `test_withdraw_publishes_null_for_all`: 탈퇴 → 손절선 종목마다 `null`.
  - `test_kafka_down_does_not_fail_put`(Review Focus 1): 가짜 프로듀서의 `produce`가 예외 → PUT 200, `Holding` 저장됨.
  - `test_sync_stoploss_republishes_all`: `call_command("sync_stoploss")` → 사용자·종목 수만큼.
- [ ] **Step 2: 구현 후 실행** — `python manage.py test alerts.tests.test_stoploss portfolio accounts`
- [ ] **Step 3: 커밋** — `feat(backend): 손절선 변경 시 rule.stoploss 발행 추가`

### Task 4: consume_alerts

**Files:**
- Create: `backend/alerts/consume.py`, `backend/alerts/management/commands/consume_alerts.py`, `backend/alerts/tests/test_consume.py`

**Interfaces:** Consumes `deliver`. Produces:
- `alerts.consume.handle(topic: str, msg: dict) -> int` — 보낸(새로 저장한) 알림 수. `alert.event`와 `disclosure.new`를 나눠 처리한다.
- `alerts.consume.run(consumer, stop=lambda: False) -> None` — `poll(1.0)` 루프. 메시지마다 JSON을 읽어 `handle` 뒤 그 메시지를 커밋한다. JSON이 깨졌으면 기록하고 커밋한다. `handle`에서 예상 못 한 예외가 나면 커밋하지 않고 그대로 올려 프로세스를 끝낸다(Compose가 다시 띄워 마지막 커밋부터 다시 읽는다). 루프마다 `close_old_connections()`.
- 명령: `Consumer({"bootstrap.servers": settings.KAFKA_BOOTSTRAP, "group.id": "django-alerts", "auto.offset.reset": "latest", "enable.auto.commit": False})`, 두 토픽 구독, SIGTERM이면 닫고 끝낸다.

처리 규칙(명세서 4.5 표, 설계 5절):

| 입력 | 받는 사람 | payload | 건너뛰는 때 |
| --- | --- | --- | --- |
| `surge` | 그 종목 `Holding`이 있는 사용자(중복 없이) | `market, symbol, name, currency, price, day_return, multiple` | 종목이 DB에 없음 |
| `stoploss` | `user_key`의 사용자 | `market, symbol, name, currency, price, stop_price` | 사용자 없음, 또는 그 사용자에게 이 종목의 `stop_price`가 있는 `Holding`이 없음 |
| `disclosure.new` | 보유자 ∪ `Watchlist` 사용자 | `market, symbol, name, title, url, form` | 종목이 DB에 없음 |

- `name`은 `Instrument.name`의 앞뒤 공백을 뗀 값(없으면 `None`). `instrument`를 `Alert`에 넣는다.
- `alert_id`: `alert.event`는 메시지의 값 그대로, 공시는 `disclosure:{market}:{source_id}`.
- 공시는 `Disclosure.objects.get_or_create(instrument, source_id, defaults={filed_at, form, title, event_type, url})`. 알림은 행이 새것이든 아니든 보낸다.
- `alert_id`·`type`·`market`·`symbol`(공시는 `source_id`·`title`)이 없거나 `type`이 모르는 값이면 기록하고 0을 돌려준다.

- [ ] **Step 1: 테스트**
  - `test_surge_goes_to_every_holder_once`: 보유자 둘(한 명은 두 포트폴리오에 보유) → 알림 2건, payload 키가 표와 같고 `name`이 채워짐.
  - `test_surge_with_null_numbers`(Review Focus 4): `day_return`·`multiple`이 `None`, 종목 이름도 `None` → 저장되고 payload에 `None` 그대로.
  - `test_stoploss_goes_to_user_key_only`.
  - `test_stoploss_dropped_when_stop_removed`: 손절선을 지운 뒤 온 알림 → 0건.
  - `test_disclosure_holder_and_watcher_once`(Review Focus 3): 보유+관심 사용자 1명, 관심만 1명 → 2건.
  - `test_disclosure_same_filing_two_tickers_once`(Review Focus 3): BRK.A·BRK.B 메시지 두 개, 둘 다 가진 사용자 → 1건, `batch_disclosure`는 2행.
  - `test_disclosure_existing_row_still_alerts`: `Disclosure` 행이 이미 있어도 알림 1건, 행은 그대로 1개.
  - `test_unknown_symbol_and_bad_message_are_skipped`: 0건, 예외 없음.
  - `test_duplicate_event_delivers_once`(Review Focus 2).
  - `test_run_commits_each_message_and_skips_bad_json`: 가짜 컨슈머(정상 1, 깨진 JSON 1) → 커밋 2번, 알림 1건.
  - `test_run_does_not_commit_on_handler_error`: `handle`이 예외 → 커밋 0번, 예외가 올라온다.
- [ ] **Step 2: 구현 후 실행** — `python manage.py test alerts.tests.test_consume`
- [ ] **Step 3: 커밋** — `feat(backend): alert.event·disclosure.new 컨슈머 추가`

### Task 5: 일별 알림 판정 함수

**Files:**
- Create: `backend/alerts/daily.py`, `backend/alerts/tests/test_daily_rules.py`
- Modify: `backend/risk/allocation.py`(+ `risk/tests/test_allocation.py`)

**Interfaces (Produces):**
- `risk.allocation.last_check_date(base: date, months: int, today: date) -> date | None` — `base + k×months`(k ≥ 1) 중 오늘 이하인 가장 늦은 날. `next_check_date`와 같은 월말 처리.
- `alerts.daily.URGENT_BAND = 0.10`
- `alerts.daily.checkup_reasons(evaluation: dict, risky: dict) -> list[str]` — 순서 `allocation, risky, concentration`. `allocation`: 경고에 `allocation_off`. `concentration`: `asset_over_limit` 또는 `cluster_over_limit`. `risky`: `risky`가 비지 않음. `sigma_over_target`만으로는 이유가 아니다.
- `alerts.daily.urgent_groups(evaluation: dict) -> list[dict]` — `allocation.current`와 `allocation.applied`의 차가 `URGENT_BAND + 1e-9`를 넘는 자산군마다 `{"group", "current", "applied"}`. `current`가 `None`이면 빈 목록.
- `alerts.daily.is_transition(zones: list[str]) -> bool` — 한 시장의 구간을 오래된 것부터. 설계 7절 '심리 전환' 그대로.
- `alerts.daily.market_transition(market: str) -> tuple[date, str, float] | None` — `current_scores()`에 없는 시장은 `None`. `score_5d`가 있는 최근 60행의 구간으로 `is_transition`을 보고, 참이면 `(최신 날짜, 구간, score_5d)`.
- `alerts.daily.sentiment_payload(evaluation: dict, market: str, zone: str, score: float) -> dict` — `stock_from = allocation.base.stock`, `stock_to = allocation.applied.stock`, `cash_krw = round((stock_to − stock_from) × total_krw)`. 방향이 구간의 쪽과 반대면 `stock_to = stock_from`, `cash_krw = 0`(설계 '섞인 포트폴리오').
- `alerts.daily.holds_market(evaluation: dict, market: str) -> bool` — `assets`에 그 시장의 주식·채권 행(`risk.allocation.asset_group`이 `stock`·`bond`)이 있다.
- `alerts.daily.suspended_since(instrument_id: int) -> date | None` — 그 종목의 가장 최근 `RiskScore`가 `suspended`가 아니면 `None`. 맞으면 기준일을 거슬러 올라가 `suspended`가 이어진 구간의 첫 기준일.

- [ ] **Step 1: 테스트**
  - `last_check_date`: `(2026-06-08, 6, 2026-12-08) → 2026-12-08`, `(2026-06-08, 6, 2026-12-07) → None`, `(2026-01-10, 2, 2026-12-08) → 2026-11-10`, `(2026-08-31, 6, 2027-03-01) → 2027-02-28`.
  - `is_transition`(F=fear, EF=extreme_fear, N=neutral, G=greed, EG=extreme_greed):

    | 구간(오래된 것 → 최신) | 결과 |
    | --- | --- |
    | `F, EF` | True (극단 진입) |
    | `G, EG` | True |
    | `EF, EF` | False |
    | `G, G, G, F, F, F, F, F` | True (5일째) |
    | `G, F, F, F, F, F, F` | False (6일째) |
    | `G, F, F, F, F` | False (4일째) |
    | `G, N, F, F, F, F, F` | True (중립을 건너 반대쪽에서 옴) |
    | `F, N, F, F, F, F, F` | False (같은 쪽으로 돌아옴) |
    | `G, F, F, N, F, F, F` | False (중립이 묶음을 끊음) |
    | `F, F, F, F, F` | False (앞선 쪽 없음) |
    | `[]`, `[F]` | False |
  - `checkup_reasons`: `allocation_off`+`cluster_over_limit`+risky → `["allocation", "risky", "concentration"]`. `sigma_over_target`만 → `[]`.
  - `urgent_groups`: 차 0.12 → 1건, 정확히 0.10 → 0건, `current None` → 0건.
  - `sentiment_payload`: 공포 쪽·비율 0.75→0.81·총액 38,333,333 → `cash_krw == 2_300_000`. 공포 쪽인데 0.60→0.55 → `stock_to == stock_from == 0.60`, `cash_krw == 0`. 탐욕 쪽 0.60→0.55·총액 10,000,000 → `-500_000`.
  - `suspended_since`: 기준일 3개 중 마지막 2개가 `suspended` → 그 둘 중 이른 날. 마지막이 정지 아님 → `None`. 정지→해제→정지 → 마지막 정지의 날짜.
  - `market_transition`: 지수가 오래돼 `current_scores`에서 빠진 시장 → `None`.
- [ ] **Step 2: 구현 후 실행** — `python manage.py test alerts.tests.test_daily_rules risk.tests.test_allocation`
- [ ] **Step 3: 커밋** — `feat(backend): 일별 알림 판정 함수 추가`

### Task 6: daily_alerts 명령

**Files:**
- Create: `backend/alerts/management/commands/daily_alerts.py`, `backend/alerts/tests/test_daily_run.py`
- Modify: `backend/alerts/daily.py`(`run`), `backend/portfolio/views.py`(`_row` → `holding_row`, `_evaluation` → `evaluate_rows`로 이름만 바꿔 공개. 명령이 주 화면과 같은 함수를 부르게)

**Interfaces:** Consumes Task 1 `deliver`, Task 5 함수, `portfolio.views.holding_row/evaluate_rows`, `risk.candidates.risky_holdings`, `risk.profiles.PROFILES`. Produces:
- `alerts.daily.run(today: date | None = None) -> dict[str, int]` — type별 새로 보낸 건수와 `skipped`. 명령은 이것을 부르고 한 줄로 찍는다.

`run`의 순서(설계 7절):
1. `transitions = {m: market_transition(m) for m in ("kr", "us")}` 한 번.
2. 사용자마다 `D = last_check_date(...)`, `P = D or check_base_date`, `is_check_day = (D == today)`.
3. 포트폴리오마다: 보유가 없으면 건너뜀. `evaluate_rows`가 `None`이면 `skipped += 1`. 포트폴리오 하나에서 난 예외는 기록하고 다음으로 간다.
4. 알림과 `alert_id`·payload는 설계 7절 표 그대로. 모든 payload에 `portfolio_id`, `portfolio_name`을 더한다. `checkup`의 `next_check`는 `next_check_date(base, months, today + 1일)`의 ISO 날짜.
5. 거래정지는 `risky_holdings` 결과에서 `suspended`가 든 종목마다 `suspended_since`로 시작일을 얻어 보낸다(`Alert.instrument`에 종목).

- [ ] **Step 1: 테스트** (판정은 Task 5가 검증했으므로 `evaluate_rows`·`risky_holdings`·`market_transition`을 patch해 흐름을 본다. 마지막 하나만 patch 없이 돈다)
  - `test_checkup_only_on_check_day`: 점검일 + 이유 있음 → `checkup` 1건, `alert_id == f"checkup:{pid}:{D}"`, payload에 `reasons`, `next_check`, `portfolio_id`, `portfolio_name`. 하루 뒤 날짜로 돌리면 0건.
  - `test_no_checkup_when_nothing_to_adjust`.
  - `test_urgent_allocation_not_on_check_day_and_once_per_period`: 점검일 아님 + 12%p 이탈 → 1건. 다음 날 다시 → 0건. 점검일 당일 → `urgent` 0건.
  - `test_urgent_suspended_once_per_suspension`: 정지 종목 → 1건, `alert_id`에 정지 시작일. `check_base_date`를 바꿔 다시 돌려도 0건.
  - `test_sentiment_only_for_portfolios_holding_that_market`: `kr` 전환, 국내 보유 포트폴리오와 미국만 보유한 포트폴리오 → 1건.
  - `test_each_portfolio_checked_separately`: 한 사용자의 포트폴리오 둘 → 알림 2건, `portfolio_id`가 다름.
  - `test_rerun_same_day_adds_nothing`(Review Focus 2).
  - `test_empty_and_unevaluable_portfolios_are_skipped`(Review Focus 5): 빈 포트폴리오 1, `evaluate_rows`가 `None`인 것 1, 예외를 던지는 것 1, 정상 1 → 정상 것의 알림만, 예외 없음.
  - `test_numbers_match_main_screen`(patch 없음, `risk/tests/fixtures.py`로 자료를 만든다): 비율이 10%p 넘게 벗어난 포트폴리오 → `urgent` payload의 `current`·`applied`가 `GET /api/portfolio`의 `evaluation.allocation` 값과 같다.
- [ ] **Step 2: 구현 후 실행** — `python manage.py test alerts portfolio`
- [ ] **Step 3: 커밋** — `feat(backend): 일별 점검·급한 변화·심리 전환 알림 명령 추가`

### Task 7: Compose, 명세서, 끝에서 끝까지 확인

**Files:**
- Modify: `infra/docker-compose.yml`, `docs/spec.md`, `CLAUDE.md`

- [ ] **Step 1: Compose**
  - `redis`의 `profiles`를 `[service, realtime]`로.
  - `backend`의 `environment`에 `KAFKA_BOOTSTRAP: kafka:9092`.
  - 새 서비스 `alerts-consumer`: `image: jmc-backend:local`(build는 backend와 같게), `profiles: [realtime]`, `env_file`, `environment`는 backend와 같게, `command: ["python", "manage.py", "consume_alerts"]`, volumes는 backend의 코드·`.env` 두 줄, `restart: unless-stopped`, `depends_on`: postgres·redis healthy, kafka-init completed.
  - 확인: `docker compose -f infra/docker-compose.yml --profile realtime config --quiet`가 오류 없이 끝난다.
- [ ] **Step 2: 끝에서 끝까지** (명세서 2.6 완료 기준. 장이 닫힌 시간에)
  1. `service`·`realtime` 프로필을 올리고 backend 이미지를 다시 빌드한다(새 의존성).
  2. 테스트 계정으로 로그인해 녹화에 있는 종목을 보유로 저장하고 손절선을 현재가보다 높게 넣는다. `rule.stoploss`에 값이 나갔는지 `kafka-console-consumer`로 본다.
  3. 브라우저 개발자 도구에서 `ws://localhost:5173/ws/alerts/` 연결을 확인한다.
  4. `replay.py --date <녹화일> --speed 50`을 돌린다.
  5. 기대: WebSocket 프레임에 `stoploss`(조건이 맞으면 `surge`) 한 건이 `{id, type, payload, created_at, read_at}` 모양으로 오고, `GET /api/alerts`에 같은 `id`가 있고, `PATCH` 뒤 `read_at`이 채워진다.
  6. `python manage.py daily_alerts`를 두 번 돌려 두 번째 출력의 건수가 모두 0인지 본다.
  - 실제 응답을 명세서 예시에 쓴다(계정·이메일은 넣지 않는다).
- [ ] **Step 3: 명세서** (설계 9절)
  - 4.5: 일별 알림 세 종류 payload에 `portfolio_id`, `portfolio_name`. 설계 7절의 조건·`alert_id` 표와 심리 전환 규칙, 섞인 포트폴리오 규칙. `daily_alerts`(주말에도 날마다), `sync_stoploss`, 컨슈머의 손절선 방어와 최신부터 읽기.
  - 4.3: `GET /alerts`·`PATCH /alerts/{id}` 응답 예시(Step 2의 실제 값). `PUT /portfolio` 행의 '(5단계에 붙인다…)' 정리.
  - 4.2: 손절선 규칙의 '(5단계에 붙인다)' 정리.
  - 2.1: `realtime` 프로필 표에 `alerts-consumer`와 redis.
  - `CLAUDE.md` '현재 코드는…' 문장에 알림 앱 한 구절.
- [ ] **Step 4: 전체 테스트** — `cd backend && python manage.py test` 전부 통과.
- [ ] **Step 5: 커밋** — `feat(infra): 알림 컨슈머 서비스 추가`, `docs: 명세서에 알림 API 반영`(두 커밋)

## 이 계획 밖 (설계 2절)

- `daily_alerts`를 Airflow에 거는 일 → JMC-71 카드에 메모.
- 거래정지 문장("거래가 정지되었습니다")이 체결 없는 날에도 나가는 문제, 문장에 포트폴리오 이름·시장 넣기 → 6단계 메모(JMC-69).
- 리플레이 알림 대상 → 7단계.
