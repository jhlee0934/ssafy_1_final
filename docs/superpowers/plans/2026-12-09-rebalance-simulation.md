# 주기별 시뮬레이션 구현 계획 (JMC-76)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 세 성향 × 시드 300만·1,000만·5,000만 원 × 점검 주기 2·6·12개월, 27개 포트폴리오를 2020년 첫 거래일부터 서비스 조정안 함수(`propose_holdings`)로 관리한 결과(평가액, 자산군 비율, 점검 기록)를 저장한다. 성과 화면(JMC-68)이 심리 지수와 같은 시간축으로 그릴 수 있게 API로 낸다.

**Architecture:**
- 세 덩어리로 나눈다.
  1. **시점별 입력**: Spark 스크립트(`model/rebalance_sim/inputs.py`)가 점검일마다 그날 이하 자료만으로 예측(HAR 재적합)·위험 점수·추천 점수·군집·후보를 서비스 배치 함수로 만들어 `data/sim/inputs/{날짜}/`에 CSV로 쓴다.
  2. **시점 고정**: 서비스 코드가 '최신 as_of'를 정하는 네 곳에 날짜 고정(`market/asof.py`의 `pinned`)을 넣는다.
  3. **실행**: Django 명령 `run_simulation`이 점검일마다 한 트랜잭션 안에서 그날 입력을 배치 표에 넣고 `propose_holdings`를 부른 뒤 롤백한다. 결과는 새 앱 `simulation`의 표에 남긴다.
- 롤백하는 이유: 서비스 DB는 위험 점수 등을 30~40일만 남기고, 예측은 지우지 않아 차트에 그대로 보인다. 과거 행을 커밋하면 서비스 화면과 배치 보관 규칙이 둘 다 흔들린다.

**Tech Stack:** PySpark(서비스 배치 함수 재사용), Django 5.2, DRF, pandas, numpy, PostgreSQL 16, Django TestCase, pytest(`model/`)

**Spec:** 설계 `docs/superpowers/specs/2026-12-08-profile-template-design.md` 2절 비목표의 시뮬레이션 요구와 4.4·4.8, 명세서 3.6(조정안)·3.8(성과), 카드 JMC-76.

## Global Constraints

- 데이터는 공식 출처로 이미 받은 것만 쓴다. KIS 주문 API는 부르지 않는다(CLAUDE.md)
- 화면·응답에 매수·매도 신호나 '저평가·고평가' 판정을 넣지 않는다. 점검 기록은 '덜기·채우기·현금으로 두기'의 사실(수량·금액·비율)만 담는다(설계 2절 반목표)
- 금액은 원 단위 정수, 비율은 0~1 소수, 날짜는 ISO 문자열(명세서 4.3 관례)
- 계산 결과 행에는 `method`를 둔다(명세서 1장). 시뮬레이션은 `sim@1`
- 미래 정보 금지: 점검일 D의 입력은 D 이하 자료만 쓴다. 재무는 분기 끝 + 90일부터 쓴다(`recommend_score.BACKTEST_LAG_DAYS`)
- 테스트 실행: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test <대상>`(postgres 컨테이너가 떠 있어야 한다), `model/`·`pipelines/spark/`는 `../.venv/Scripts/python -m pytest <경로>`
- Spark 실행: `docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -w /opt/project/model/rebalance_sim airflow-scheduler spark-submit --master spark://spark-master:7077 inputs.py ...`
- 주석은 코드만 봐서는 알 수 없는 이유만, 한글, 근거가 명세서·설계면 절 번호(CLAUDE.md '코드 주석')

## 정한 것 (카드·설계에 없던 결정)

| 질문 | 결정 | 이유 |
| --- | --- | --- |
| 포트폴리오 수 | 세 성향 × 시드 3 × 주기 3 = 27개(관리), 성향 × 시드 = 9개(조정 안 함 비교용) | 정훈 결정(2026-12-09). 성과 화면이 사용자 성향의 9개를 보여 줄 수 있다 |
| 시작 상태 | 시작일에 시드 전액 원화 현금. 첫 점검의 조정안이 카드 묶음·기준 채권 ETF로 채운다 | 정훈 결정. 세 시드가 같은 규칙이고 서비스 경로를 처음부터 탄다 |
| 비교 변형 | '조정 안 함'만: 첫 점검의 조정안만 반영하고 그 뒤로 그대로 든다. 화면에 내지 않고 결과 문서에만 쓴다 | 정훈 결정. 심리 지수 폭 0, 위험 기여 순 덜기는 이번에 하지 않는다 |
| 시작일·점검일 | 시작 2020-01-02. 점검일 = 시작 + 2k개월(k = 0, 1, …), 주말이면 다음 월요일, 두 시장 마지막 일봉 이하까지. 6·12개월 주기는 k가 3·6의 배수인 날 | 세 주기가 같은 날짜 격자를 써서 입력을 한 번만 만든다 |
| 시장별 기준일 | 점검일 D 이하 그 시장 마지막 거래일(features 날짜). 군집은 서비스처럼 D 이하 두 시장 공통 마지막 금요일 | 서비스와 같은 읽기(명세서 1장·3.5) |
| 점검일에 하는 일 | 매번 조정안을 부른다. `nothing_to_do`면 보유를 그대로 두고, 아니면 제안 수량(기본 카드 묶음 포함)을 그대로 반영한다 | 설계 4.8 '점검일에는 조정할 것이 있을 때만'. 사용자가 늘 기본 선택을 반영한다고 본다 |
| 점검일 사이 급한 알림 | 반영하지 않는다(점검일에만 움직인다) | 카드 범위는 점검 주기. 한계로 적는다 |
| 기준 비율 | 성향 템플릿 그대로(`TEMPLATES`) | 사용자 비율 수정은 시뮬레이션 대상이 아니다 |
| 직전 조정 비중(`prev`) | 마지막으로 반영한 조정안 응답의 `weight_after`로 낸 주식 자산군 안 비중 | 설계 4.4: 직전 비중은 그 스냅숏 날짜의 종가로 센다. 반영 직후 비중이 바로 그 값이다 |
| 조정안이 실패한 점검 | `Unavailable`·`ValidationError`면 그 점검을 `error`로 기록하고 보유를 그대로 둔 채 다음 점검으로 간다 | 한 날의 자료 문제로 27개 실행 전체가 멈추지 않게 |
| HAR 재적합 | 점검일마다 시장별로 `training_rows(feat, inst, as_of)` → `fit_har`, 학습 행이 없으면 rv20 | 서비스와 같은 방법이고, 계수에 미래가 섞이지 않는다 |
| 위험 점수 재무 | `financial_q`를 `period_end ≤ as_of − 90일`로 거른 뒤 `financial_values`에 넣는다 | 추천 점수 백테스트와 같은 공시 지연 |
| 군집 번호 | 점검일마다 새로 매긴다(앞 점검일에서 물려받지 않는다) | 조정안은 그날 안에서만 번호를 비교한다 |
| 군집 메타(`batch_cluster_meta`) | 만들지 않는다 | `propose_holdings`가 읽지 않는다 |
| 입력 파일 위치 | `data/sim/inputs/{D}/` (git 제외). Spark는 컨테이너의 `/opt/project/data`로 쓰고, Django는 호스트에서 같은 폴더를 읽는다 | 명령은 `.venv`로 호스트에서 돈다 |
| 캐시 | 명령 실행 동안 Django 캐시를 로컬 메모리 캐시로 바꾼다 | 과거 날짜 키(`vol75:…`, `wret:…`)가 Redis에 남으면 입력을 다시 만든 뒤에도 옛 값이 읽힌다 |
| 결과 저장 | `simulation` 표에 실행 하나당 한 행. 점검 기록·일별 시계열·요약은 JSON 칸 | 한 번 만들어 통째로 읽는 값이다 |
| API 권한 | 로그인 없이 호출. 목록은 관리 27개만, 조정 안 함 행은 404 | 사용자 자료가 없는 공용 예시다 |
| 지수 변형(실행 뒤 추가, 2026-12-09) | `index` 27개: 첫 점검에 주식 몫을 KODEX 200·SPY에 반씩 사고, 이후 조정안에 `cards=[]`를 넘긴다. API에는 내지 않는다 | 정훈 요청. 지수 100% 벤치마크는 비율이 달라 불공평하고, 같은 틀에서 종목 고르기의 몫만 떼어 보려면 주식 칸만 바꾼 변형이 필요하다 |
| 시험 계정(실행 뒤 추가, 2026-12-09) | `seed_simulation_users`가 실행마다 `sim-…@sim.test` 계정 하나를 만들고, 반영한 점검마다 스냅숏을 점검일 날짜로 넣는다 | 정훈 요청. 계정 하나에 포트폴리오가 하나(1:1)라 화면·성과 API로 확인하려면 실행마다 계정이 필요하다. 다중 포트폴리오는 따로 한다 |

## Review Focus

1. 시드 300만 원에서 카드 후보 대부분이 1주 가격보다 큰 금액 상한 → 0주 카드는 건너뛰고 못 채운 금액은 `unplaced`로 남아 원화 현금에 머문다. 예외 없이 점검이 끝난다 (Task 4)
2. 보유 종목이 점검일에 1년 넘게 시세가 없어 `load_assets`가 `ValidationError` → 그 점검은 `error`로 기록되고 보유는 그대로, 다음 점검은 계속된다 (Task 4)
3. 점검일이 토요일이거나 한 시장만 휴장 → 점검일은 월요일로 밀리고, 시장별 기준일은 그날 이하 마지막 거래일이다 (Task 2)
4. 명령이 중간에 실패 → 배치 표에 과거 날짜 행이 하나도 남지 않고, 이전 `simulation` 행은 새 결과가 모두 만들어진 뒤에만 바뀐다 (Task 5)
5. 시점 고정 중에 읽은 '최신 as_of'가 600초 캐시(`risk:as_of`, `cluster:as_of`, `market:recommend_as_of`, `market:score_as_of`)에 들어가 고정이 끝난 뒤 서비스 응답이 과거 날짜를 읽음 → 고정 중에는 캐시를 읽지도 쓰지도 않는다 (Task 1)

---

### Task 1: 시점 고정 (`market/asof.py`)

**Files:**
- Create: `backend/market/asof.py`
- Modify: `backend/risk/data.py` (`latest_as_of`), `backend/market/queries.py` (`_latest_as_of`), `backend/market/tree.py` (`cluster_as_of`), `backend/market/sentiment.py` (`latest_sentiment`)
- Test: `backend/market/test_asof.py`

**Interfaces:**
- Produces:
  - `pinned(day: date) -> ContextManager[None]`: `contextvars.ContextVar`로 날짜를 고정한다. 중첩하면 안쪽이 이기고, 나가면 앞 값으로 돌아간다
  - `pinned_day() -> date | None`
  - 고정 중 동작
    - `latest_as_of()`: 시장별 `Max(VolForecast.as_of)` 중 `as_of ≤ day`
    - `_latest_as_of(model, key, market)`: 같은 방식이다. `score_as_of`·`recommend_as_of`·`fundamentals_as_of`가 모두 따라온다
    - `cluster_as_of()`: 두 시장 공통 `cluster@2` 날짜 중 `≤ day`의 최댓값
    - `latest_sentiment()`: `date ≤ day`인 시장별 마지막 행
  - 넷 다 고정 중에는 캐시를 읽지도 쓰지도 않는다

- [ ] **Step 1: 실패하는 테스트 작성** — 두 날짜(D1 < D2)에 행을 만든다. 종목·예측은 `risk.tests.fixtures.make_instrument`, 점수·추천은 `market.fixtures`의 도우미를 쓴다.

```python
def test_pinned_reads_on_or_before(self):
    with pinned(D1):
        assert latest_as_of() == {"kr": D1, "us": D1}
        assert recommend_as_of() == {"kr": D1, "us": D1}
        assert cluster_as_of() == {"kr": F1, "us": F1}      # F1: D1 이하 공통 금요일
        assert latest_sentiment()["kr"].date == D1
    assert latest_as_of() == {"kr": D2, "us": D2}

def test_pinned_does_not_touch_cache(self):
    with pinned(D1):
        latest_as_of(); cluster_as_of(); recommend_as_of(); score_as_of()
    for key in ("risk:as_of", "cluster:as_of", "market:recommend_as_of", "market:score_as_of"):
        assert cache.get(key) is None

def test_pinned_before_any_rows_is_empty(self):
    with pinned(D0):  # 모든 행보다 앞
        assert latest_as_of() == {} and cluster_as_of() == {} and latest_sentiment() == {}
```

- [ ] **Step 2: 실패 확인** — Run: `... manage.py test market.test_asof` / Expected: ImportError(`market.asof`)
- [ ] **Step 3: 구현** — `pinned`는 `contextlib.contextmanager`와 `ContextVar.set/reset`으로 만든다. 네 함수는 맨 앞에서 `day = pinned_day()`을 보고, 값이 있으면 `filter(as_of__lte=day)`(심리 지수는 `date__lte`)를 더한 집계를 캐시 없이 바로 돌려준다. 각 분기 위에 주석 한 줄: 시뮬레이션이 과거 시점으로 서비스 함수를 부를 때 쓰고, 캐시에 넣으면 서비스가 과거 날짜를 읽는다
- [ ] **Step 4: 통과 확인** — `market.test_asof`와 기존 `risk market` 테스트 전체 OK
- [ ] **Step 5: 커밋** — `feat(backend): 서비스 기준일을 과거 날짜로 고정하는 pinned 추가`

### Task 2: 시점별 입력 생성 (`model/rebalance_sim/inputs.py`)

**Files:**
- Create: `model/rebalance_sim/inputs.py`, `model/rebalance_sim/test_inputs.py`
- Modify: `pipelines/spark/cluster.py`: `main`의 계산부를 `cluster_at`로 뺀다
- Test: `model/rebalance_sim/test_inputs.py`, 기존 `pipelines/spark/tests/test_cluster.py`

**Interfaces:**
- Consumes (서비스 배치 함수, `sys.path`에 `pipelines/spark`를 넣어 가져온다. `model/recommend_backtest/backtest.py`와 같은 방식)
  - `train.training_rows`, `train.fit_har`, `predict.predict`
  - `risk_score.price_values`, `financial_values`, `event_counts`, `score`
  - `recommend_score.build(..., lag_days=BACKTEST_LAG_DAYS, caps=…, fy=…)`
  - `fundamentals.anchors`, `market_caps`
  - `cluster_candidates.candidates`
- Produces
  - `cluster.cluster_at(spark, day: date, prev_rows: list) -> tuple[date, pd.DataFrame, pd.DataFrame, dict]`
    - 돌려주는 것: (군집 as_of 금요일, members(ETF 행 포함, 열 `market, symbol, cluster_id, cluster_name, role, parent_id, parent_name`), nodes, stats)
    - `main`은 이것을 불러 지금과 같은 gold·dry-run 출력을 낸다. '더 늦은 gold' 검사와 `prev_numbers`는 `main`에 남긴다
  - `check_days(start: date, end: date, months: int = 2) -> list[date]`: 시작 + k × months개월, 주말이면 다음 월요일, `end` 이하. 개월 더하기는 시작일에서 매번 새로 한다(`allocation.next_check_date`와 같은 이유)
  - `on_or_before(days: list[date], d: date) -> date | None`
  - 출력: `--out` 아래 `{D}/` 폴더에 CSV 다섯 개와 `manifest.json`
    - `vol_forecast.csv`: `market, symbol, as_of, sigma_ann, method`
    - `risk_score.csv`: `risk_score.OUT_COLS`
    - `recommend_score.csv`: `recommend_score.OUT_COLS`
    - `cluster.csv`: `market, symbol, as_of, cluster_id, cluster_name, method, role, parent_id, parent_name`
    - `cluster_candidate.csv`: `market, symbol, as_of, cluster_id, rank`
    - `manifest.json`: `{"day": "2020-01-02", "as_of": {"kr": "...", "us": "..."}, "cluster_as_of": "...", "har": {"kr": [b…] | null, "us": …}}`
  - CLI 인자
    - `--out`(기본 `/opt/project/data/sim/inputs`)
    - `--days 2020-01-02,2020-03-02`(검증용 일부만)
    - `manifest.json`이 이미 있는 날은 건너뛴다(긴 실행을 이어서 돌린다)

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_check_days_grid_and_weekend():
    days = check_days(date(2020, 1, 2), date(2020, 12, 31))
    assert days[:3] == [date(2020, 1, 2), date(2020, 3, 2), date(2020, 5, 4)]   # 5/2 토요일 → 5/4
    assert days[-1] == date(2020, 11, 2) and len(days) == 6

def test_check_days_month_end_does_not_shrink():
    assert check_days(date(2020, 8, 31), date(2021, 3, 1), 6) == [date(2020, 8, 31), date(2021, 3, 1)]  # 2/28 일요일 → 3/1

def test_on_or_before():
    ds = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)]
    assert on_or_before(ds, date(2020, 1, 5)) == date(2020, 1, 3)
    assert on_or_before(ds, date(2020, 1, 1)) is None
```

- [ ] **Step 2: 실패 확인** — Run: `../.venv/Scripts/python -m pytest model/rebalance_sim/test_inputs.py` / Expected: ImportError
- [ ] **Step 3: `check_days`·`on_or_before` 구현** (`dateutil.relativedelta`)
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: `cluster_at` 추출**
  - `main`의 시가총액·잔차·트리·ETF 배정 부분을 옮긴다. 출력 모양은 바꾸지 않는다
  - Run: `../.venv/Scripts/python -m pytest pipelines/spark/tests/test_cluster.py pipelines/spark/tests/test_cluster_tree.py` / Expected: 모두 통과
- [ ] **Step 6: `main` 구현** — 날짜마다 아래 순서. 시장별 `as_of_m = on_or_before(features 날짜, D)`이다
  1. `coef = fit_har(training_rows(feat, inst, as_of_m))`. 학습 행이 없으면 `None`
  2. `vol = predict(feat_day, coef, as_of_m)`
  3. 위험 점수: `score(inst, price_values(prices, as_of_m), financial_values(fin_lagged, as_of_m), vol, as_of_m, event_counts(events, as_of_m))`
  4. 추천 점수: `build(inst, recent, fin, [as_of_m], lag_days=BACKTEST_LAG_DAYS, caps=(kr만), fy=financial_fy)`. `recent`는 `recommend_score.main`과 같은 550일 창이다
  5. 군집: `cluster_at(spark, D, [])`
  6. 후보: 두 시장 군집과 두 시장 3번 점수로 `candidates(...)`
  7. 모두 `toPandas().to_csv(index=False)`로 쓰고 `manifest.json`은 마지막에 쓴다. 중간에 죽은 날은 다음 실행에서 다시 만든다
  - 기본 날짜: `check_days(date(2020, 1, 2), min(두 시장 마지막 일봉))`
- [ ] **Step 7: 두 날만 돌려 확인**
  - Run: Spark 실행 명령 + `inputs.py --days 2020-01-02,2020-03-02`
  - Expected: 두 폴더에 CSV 다섯 개와 manifest가 생긴다
  - `vol_forecast.csv` 행 수가 그날 서비스 유니버스 규모(국내 약 2,500, 미국 수천)이다
  - `cluster_candidate.csv`가 비지 않는다
  - `manifest.har.kr`가 null이 아니다
- [ ] **Step 8: 커밋** — `feat(model): 시뮬레이션 점검일별 입력 생성과 cluster_at 분리 추가`

### Task 3: `simulation` 앱과 입력 적재

**Files:**
- Create: `backend/simulation/__init__.py`, `apps.py`, `models.py`, `migrations/0001_initial.py`, `inputs.py`, `tests/__init__.py`, `tests/test_inputs.py`
- Modify: `backend/config/settings.py` (`INSTALLED_APPS`에 `"simulation"`)

**Interfaces:**
- Consumes: Task 1 `pinned`, Task 2 출력 폴더 모양
- Produces:
  - 모델 `Simulation`(`db_table = "simulation"`)
    - 열: `risk_profile` Char(10), `seed_krw` BigInteger, `check_months` SmallInteger(조정 안 함은 0), `variant` Char(10)(`managed` / `hold`), `start` Date, `end` Date, `method` Char(60), `checks` JSON, `series` JSON, `summary` JSON, `created_at` auto
    - 유일: (`risk_profile`, `seed_krw`, `check_months`, `variant`)
  - `read_manifest(folder: Path) -> dict`: `day`·`as_of` 값을 `date`로 바꿔 돌려준다
  - `load_day(folder: Path) -> dict[str, int]`
    - CSV 다섯 개를 `VolForecast`, `RiskScore`, `RecommendScore`, `Cluster`, `ClusterCandidate`에 `bulk_create`한다
    - `(market, symbol)` → `Instrument`로 잇고, 없는 종목은 건너뛰어 표마다 넣은 수를 돌려준다
    - CSV의 빈 칸은 `None`, 불리언 열은 `"True"/"False"`를 읽는다
    - 트랜잭션은 부르는 쪽이 잡는다

- [ ] **Step 1: 실패하는 테스트 작성** — 임시 폴더에 종목 2개(국내 1, 미국 1)짜리 CSV 다섯 개와 manifest를 쓰는 도우미를 테스트 파일에 둔다

```python
def test_load_day_then_pinned_reads_it(self):
    counts = load_day(folder)
    assert counts == {"vol_forecast": 2, "risk_score": 2, "recommend_score": 2, "cluster": 2, "cluster_candidate": 2}
    with pinned(read_manifest(folder)["day"]):
        assert latest_as_of() == {"kr": KR_AS_OF, "us": US_AS_OF}
        assert cluster_as_of() == {"kr": FRIDAY, "us": FRIDAY}

def test_unknown_symbol_skipped(self):
    # CSV에 Instrument가 없는 종목 한 줄을 더한다
    assert load_day(folder)["vol_forecast"] == 2

def test_simulation_unique_key(self):
    Simulation.objects.create(**ROW)
    with self.assertRaises(IntegrityError):
        Simulation.objects.create(**ROW)
```

- [ ] **Step 2: 실패 확인** — Expected: ImportError
- [ ] **Step 3: 앱·모델·마이그레이션(`makemigrations simulation`)·`load_day` 구현** — CSV는 `pandas.read_csv(..., keep_default_na=False, na_values=[""])`로 읽는다. 미국 티커 `NA`가 결측이 되지 않게 하려는 것이다(명세서 2.5 silver와 같은 이유)
- [ ] **Step 4: 통과 확인** — `... manage.py test simulation`
- [ ] **Step 5: 커밋** — `feat(backend): 시뮬레이션 결과 표와 점검일 입력 적재 추가`

### Task 4: 점검 엔진 (`simulation/engine.py`)

**Files:**
- Create: `backend/simulation/engine.py`, `backend/simulation/tests/test_engine.py`

**Interfaces:**
- Consumes: `risk.views.propose_holdings(holdings, profile_key, base, prev)`, `risk.profiles.TEMPLATES`, `risk.allocation.asset_group`, `risk.data.Unavailable`, DRF `ValidationError`, Task 1 `pinned`
- Produces:
  - `@dataclass State`
    - 열: `profile: str`, `seed_krw: int`, `check_months: int`, `variant: str`
    - 기본값 있는 열: `holdings: list[dict]`(시작 `[{"cash_currency": "KRW", "quantity": seed_krw}]`), `prev: dict[tuple[str, str], float] | None = None`, `checks: list[dict] = []`
  - `states(profiles, seeds) -> list[State]`: 관리 `len(profiles) × len(seeds) × 3`개, 조정 안 함 `len(profiles) × len(seeds)`개
  - `due(state: State, k: int) -> bool`: 관리는 `k % (check_months // 2) == 0`, 조정 안 함은 `k == 0`
  - `apply(result: dict) -> tuple[list[dict], dict | None]` (순수 함수, 조정안 응답 → 다음 보유·prev)
    - 다음 보유: `assets` 중 `quantity_after > 0`인 행을 `{"market", "symbol", "asset_class", "quantity"}` 또는 `{"cash_currency", "quantity"}`로 바꾼다. `asset_class`는 시계열의 자산군 비율(`asset_group`)에 쓰고, `load_assets`는 모르는 키를 읽지 않는다
    - prev: 주식 자산군(`asset_group`) 행의 `weight_after`를 그 합으로 나눈 값. 주식이 없으면 `None`
  - `record(day: date, result: dict | None, error: str | None, applied: bool) -> dict`: 점검 기록 한 건. 키는 아래와 같다
    - `date`, `as_of`, `applied`, `error`, `steps`, `nothing_to_do`
    - `allocation`(`base, applied, before, after`), `sentiment`, `market_share`, `target_sigma`, `sigma`(`{"before", "after"}`, 응답 `before/after.sigma_p`)
    - `trades`: `diff_krw ≠ 0`인 행의 `market, symbol, name, cash_currency, quantity_before, quantity_after, diff_krw`
    - `cards`: `market, symbol, name`
    - `remaining`: 경고 `type` 목록
    - `unplaced`
    - `holdings`: 점검 뒤 보유. 시계열을 만드는 데 쓴다
  - `run_check(state: State, day: date) -> None`
    - `with pinned(day)`에서 `propose_holdings(state.holdings, state.profile, dict(TEMPLATES[state.profile]), state.prev)`를 부른다
    - `nothing_to_do`가 아니면 `apply`로 보유와 prev를 바꾼다
    - `Unavailable`·`ValidationError`는 `record(..., error=str(e), applied=False)`로 남긴다
    - 기록을 `state.checks`에 붙인다

- [ ] **Step 1: 실패하는 테스트 작성** — 준비물은 `risk.tests.fixtures`로 만든다. 국내·미국 주식 몇 개와 후보·군집, 지수 ETF·기준 채권 ETF(`make_index_etfs`, 114260·AGG), 환율, 심리 지수 행이다. 날짜는 `AS_OF`에 맞춘다

```python
def test_apply_from_response(self):
    holdings, prev = apply({"assets": [
        {"market": "kr", "symbol": "A", "asset_class": "equity", "quantity_after": 10, "weight_after": 0.3},
        {"market": "us", "symbol": "B", "asset_class": "equity", "quantity_after": 0, "weight_after": 0.0},
        {"market": "kr", "symbol": "114260", "asset_class": "bond", "quantity_after": 5, "weight_after": 0.5},
        {"cash_currency": "KRW", "quantity_after": 2000, "weight_after": 0.2}]})
    assert holdings == [{"market": "kr", "symbol": "A", "asset_class": "equity", "quantity": 10},
                        {"market": "kr", "symbol": "114260", "asset_class": "bond", "quantity": 5},
                        {"cash_currency": "KRW", "quantity": 2000}]
    assert prev == {("kr", "A"): 1.0}

def test_all_cash_start_fills_and_keeps_total(self):
    s = State("neutral", 10_000_000, 2, "managed")
    run_check(s, AS_OF)
    c = s.checks[0]
    assert c["applied"] and c["error"] is None
    assert any("symbol" in h for h in s.holdings)                     # 현금만 남지 않는다
    assert abs(c["allocation"]["after"]["stock"] - c["allocation"]["applied"]["stock"]) <= 0.05 + 1e-9 or c["unplaced"]

def test_second_check_same_day_does_nothing(self):
    s = State("neutral", 10_000_000, 2, "managed"); run_check(s, AS_OF); before = list(s.holdings)
    run_check(s, AS_OF)
    assert s.checks[1]["nothing_to_do"] and not s.checks[1]["applied"] and s.holdings == before

def test_small_seed_does_not_raise(self):                  # Review Focus 1
    s = State("neutral", 3_000_000, 2, "managed"); run_check(s, AS_OF)
    assert s.checks[0]["error"] is None

def test_missing_price_recorded_as_error(self):            # Review Focus 2
    s = State("neutral", 10_000_000, 2, "managed")
    s.holdings = [{"market": "kr", "symbol": "NOPRICE", "quantity": 1}, {"cash_currency": "KRW", "quantity": 1000}]
    run_check(s, AS_OF)
    assert s.checks[0]["error"] and s.holdings[0]["symbol"] == "NOPRICE"

def test_due(self):
    assert [due(State("neutral", 1, 6, "managed"), k) for k in range(7)] == [1, 0, 0, 1, 0, 0, 1]
    assert [due(State("neutral", 1, 0, "hold"), k) for k in range(3)] == [1, 0, 0]
```

- [ ] **Step 2: 실패 확인** — Expected: ImportError
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — `... manage.py test simulation.tests.test_engine`
- [ ] **Step 5: 커밋** — `feat(backend): 시뮬레이션 점검 엔진 추가`

### Task 5: 시계열과 실행 명령 (`run_simulation`)

**Files:**
- Create: `backend/simulation/series.py`, `backend/simulation/management/__init__.py`, `management/commands/__init__.py`, `management/commands/run_simulation.py`, `backend/simulation/tests/test_command.py`

**Interfaces:**
- Consumes: Task 3 `load_day`·`read_manifest`·`Simulation`, Task 4 `states`·`due`·`run_check`, `risk.performance.valuation`·`stats`·`asset_key`, `risk.performance_data.load_prices_krw`·`applied_day`
- Produces:
  - `build_series(checks: list[dict], end: date) -> tuple[list[dict], dict]`
    - history: 반영된 점검(첫 점검 포함)의 `(applied_day(date, 달력), {asset_key: 수량})`
    - 가격: `load_prices_krw(전체 키, 첫 점검일, end)`
    - 시계열 행: `{"date", "value_krw", "index", "stock", "bond", "cash"}`. 비율은 그날 보유 × 가격을 자산군으로 나눈 값이고, 자산군은 기록한 `holdings` 행에 `asset_group`을 적용해 정한다
    - 요약: `{**stats(index), "final_krw", "checks": 점검 수, "applied": 반영 수, "errors": 오류 수}`
  - 명령: `manage.py run_simulation --inputs <폴더> [--profiles stable,neutral,aggressive] [--seeds 3000000,10000000,50000000]`
    1. 실행 내내 `override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})`
    2. 폴더 안 `manifest.json`이 있는 날짜를 오름차순으로 k = 0, 1, …
       - 날마다 `with transaction.atomic(): load_day(…); 해당 state마다 run_check; transaction.set_rollback(True)`
    3. 끝나면 실행마다 `build_series`(`end` = 가격 달력 마지막 날)
    4. 한 트랜잭션에서 같은 키의 `Simulation` 행을 지우고 새로 넣는다. `method = "sim@1"`
    5. 성향·시드·주기마다 한 줄 요약을 출력한다

- [ ] **Step 1: 실패하는 테스트 작성** — Task 3의 CSV 도우미로 이틀치 입력 폴더를 만든다. Task 4의 준비물로 가격·환율도 넣는다

```python
def test_command_saves_runs_and_rolls_back_inputs(self):
    call_command("run_simulation", inputs=str(folder), profiles="neutral", seeds="10000000")
    assert Simulation.objects.count() == 4                       # 관리 3 + 조정 안 함 1
    run = Simulation.objects.get(check_months=2, variant="managed")
    assert [c["date"] for c in run.checks] == [DAY0.isoformat(), DAY1.isoformat()]
    assert run.series[0]["value_krw"] == 10_000_000 and abs(sum(run.series[-1][g] for g in GROUPS) - 1) < 1e-6
    assert not VolForecast.objects.filter(as_of__in=[KR_AS_OF0, KR_AS_OF1]).exists()   # Review Focus 4
    assert not Cluster.objects.filter(as_of=FRIDAY0).exists()

def test_rerun_replaces_rows(self):
    call_command(...); call_command(...)
    assert Simulation.objects.count() == 4

def test_failure_keeps_previous_rows(self):                     # Review Focus 4
    call_command(...)
    with mock.patch("simulation.engine.propose_holdings", side_effect=RuntimeError):
        with self.assertRaises(RuntimeError):
            call_command(...)
    assert Simulation.objects.count() == 4 and not VolForecast.objects.filter(as_of=KR_AS_OF0).exists()

def test_series_cash_only(self):
    rows, summary = build_series([check(DAY0, [{"cash_currency": "KRW", "quantity": 1000}], applied=True)], END)
    assert all(r["cash"] == 1.0 and r["value_krw"] == 1000 for r in rows) and summary["return"] == 0
```

- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — 날짜 루프는 날짜 → 그날 해당하는 state 순서다. 같은 날의 입력을 한 번만 넣으려는 것이다
- [ ] **Step 4: 통과 확인** — `... manage.py test simulation` 전체 OK
- [ ] **Step 5: 커밋** — `feat(backend): 시뮬레이션 실행 명령과 평가 시계열 추가`

### Task 6: API `GET /simulations`, `GET /simulations/{id}`

**Files:**
- Create: `backend/simulation/views.py`, `backend/simulation/tests/test_api.py`
- Modify: `backend/config/urls.py`

**Interfaces:**
- Consumes: `Simulation`, `risk.performance.benchmark_line`·`drawdown_periods`·`stats`·`Valuation`, `risk.performance_data.load_prices_krw`·`BENCHMARKS`, `risk.performance_views._benchmark`(같은 검사·기본값 `kodex200`), `market.models.MarketSentiment`
- Produces:
  - `GET /api/simulations?risk_profile=`
    - 로그인 없이 호출. `variant = managed`만, `risk_profile`은 선택이고 모르는 값은 400 `fields`
    - 응답 `{"results": [{"id", "risk_profile", "seed_krw", "check_months", "start", "end", "summary"}], "method": "sim@1"}`
    - 정렬: 성향(stable, neutral, aggressive) → 시드 → 주기
  - `GET /api/simulations/{id}?benchmark=`
    - 없는 id와 `hold` 행은 404
    - 응답 `{"id", "risk_profile", "seed_krw", "check_months", "start", "end", "benchmark", "method", "series", "checks", "sentiment", "drawdowns", "summary"}`
      - `series`: 저장 행에 `benchmark_krw`를 더한다. 첫날 평가액에서 출발하고 입출금은 없다(총액 고정)
      - `checks`: 저장 기록에서 `holdings`를 뺀 것
      - `sentiment`: `[{"date", "kr", "us"}]`. 기간 안 `MarketSentiment.score_5d`를 날짜로 합친 것이고, 없는 시장은 `null`
      - `drawdowns`: 저장 `index`로 계산한다
      - `summary`: `{"portfolio": 저장 요약, "benchmark": stats(벤치마크 지수)}`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_list_hides_hold_and_filters(self):
    r = self.client.get("/api/simulations?risk_profile=neutral")
    assert r.status_code == 200 and {x["check_months"] for x in r.json()["results"]} == {2, 6, 12}

def test_list_bad_profile(self):
    assert self.client.get("/api/simulations?risk_profile=x").status_code == 400

def test_detail_has_benchmark_and_sentiment(self):
    j = self.client.get(f"/api/simulations/{run.id}?benchmark=spy").json()
    assert j["series"][0]["benchmark_krw"] == j["series"][0]["value_krw"]
    assert j["sentiment"][0].keys() == {"date", "kr", "us"} and "holdings" not in j["checks"][0]

def test_detail_hold_is_404(self):
    assert self.client.get(f"/api/simulations/{hold.id}").status_code == 404
```

- [ ] **Step 2: 실패 확인** — Expected: 404(경로 없음)
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — `... manage.py test simulation` 전체 OK
- [ ] **Step 5: 커밋** — `feat(backend): 시뮬레이션 목록·상세 API 추가`

### Task 7: 전체 실행, 결과 문서, 명세서

**Files:**
- Create: `backend/simulation/management/commands/simulation_report.py`, `model/rebalance_sim/RESULT.md`
- Modify: `docs/spec.md`, `FOR_HUMAN.md`(디렉토리 구조에 `model/rebalance_sim`, `backend/simulation`을 넣는다)

**Interfaces:**
- Consumes: 저장된 `Simulation` 36행
- Produces: `manage.py simulation_report`가 마크다운 표 두 개를 출력한다
  - 표 1: 성향 × 시드마다 주기 2·6·12개월과 조정 안 함의 기간 수익률·실현 변동성·최대 낙폭·반영 수
  - 표 2: 성향마다 점검일의 심리 구간(`sentiment.zone`)별 반영 수와 주식 적용 비율 평균

- [ ] **Step 1: 입력 전체 생성** — Run: Spark 실행 명령 + `inputs.py`(날짜 생략). Expected: `data/sim/inputs/` 아래 날짜 폴더 약 42개, 모두 manifest가 있다
- [ ] **Step 2: 시뮬레이션 실행** — Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py run_simulation --inputs ../data/sim/inputs`
  - Expected: 36행이 저장된다
  - 요약의 `errors`가 대부분 0이다. 0이 아니면 그 날짜와 이유를 RESULT.md 한계에 적는다
  - 배치 표에 2020~2026-11 `as_of` 행이 없다: `VolForecast.objects.filter(as_of__lt="2026-11-30").count() == 0`
- [ ] **Step 3: API 확인** — Run: `GET /api/simulations?risk_profile=neutral`, 그 첫 id의 상세. Expected: 9행, 상세의 `series`가 2020-01-02부터 마지막 종가일까지, `checks`가 주기대로(2개월이면 약 42건)
- [ ] **Step 4: `simulation_report` 구현과 실행** — 출력 표를 RESULT.md에 붙인다. RESULT.md는 `model/recommend_backtest/RESULT.md`와 같은 절(질문, 방법, 결과, 해석, 한계)로 쓰고, 해석에 다음을 담는다
  - 주기별 차이
  - 관리와 조정 안 함의 차이
  - 비중 기준 덜기가 주기에 따라 어떻게 보이는지(설계 4.4의 Plyakha 인용). 변형 없이 주기 비교로만 말할 수 있는 범위를 밝힌다
  - 한계에 적을 것
    - 생존 편향(현재 상장 종목, 현재 업종·ETF 분류)
    - 시가총액 기준점의 미래 관측
    - 미국 재무 수정값
    - `features`의 60거래일 필터가 전 기간 수로 걸림
    - 점검일 사이 급한 알림 미반영
    - 배당 미반영(수정주가 종가)
    - 심리 지수의 탐욕 쪽 기울기(카드 6번)
- [ ] **Step 5: 명세서 반영**
  - 3.8 끝에 '주기별 시뮬레이션' 문단: 이 계획의 '정한 것' 표 요지, 입력 생성·롤백 방식, 한계는 RESULT.md를 가리킨다
  - 4.2 사용자 표 아래에 `simulation` 표
  - 4.3 API 표에 두 줄과 상세 응답 예시
  - 2.5 표 아래에 `model/rebalance_sim/inputs.py`는 서비스 배치가 아니라는 한 줄
- [ ] **Step 6: 커밋** — `feat(backend): 시뮬레이션 비교 리포트와 결과 문서·명세서 반영 추가`
