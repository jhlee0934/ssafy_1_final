# 성과·벤치마크 API 구현 계획 (JMC-59)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 저장 스냅숏으로 평가액 시계열·시간가중수익률·벤치마크 선·하락 구간·요약값을 주는 `GET /portfolio/performance`와, 보유 목록의 벤치마크 비교표를 주는 `POST /portfolio/benchmark`를 만든다.

**Architecture:** 계산은 DB를 읽지 않는 순수 함수(`risk/performance.py`)에 두어 JMC-76 시뮬레이션이 그대로 부른다. DB 읽기(스냅숏 → 보유 이력, 일별 원화 가격표)는 `risk/performance_data.py`, 뷰는 `risk/performance_views.py`에 둔다. 뷰를 `risk/views.py`에 넣지 않는 이유: 같은 묶음의 JMC-75(정훈)가 그 파일을 크게 고쳐 취합 때 충돌이 난다.

**Tech Stack:** Django 5.2, DRF, pandas, numpy, PostgreSQL 16, Django TestCase

**Spec:** `docs/spec.md` 3.8(성과와 벤치마크), 4.3(REST API). 카드 JMC-59 완료 조건.

## Global Constraints

- 금액은 원 단위 정수, 비율은 소수(0.152). 응답 날짜는 ISO 문자열(명세서 4.3 관례)
- 미국 자산의 원화 가격 = 달러 종가 × 같은 날(없으면 직전) `usdkrw`. 두 시장의 거래일이 다르면 직전 종가를 쓴다(3.8)
- 수익률은 시간가중. 스냅숏 시점의 `V⁺ − V⁻`는 입출금으로 본다(3.8)
- 하락 구간 기준은 −5%(3.8)
- 벤치마크 선택지는 SPY·KODEX 200, 기준 통화 원화(3.8)
- 주식의 기대수익률·매수·매도 판정을 응답에 넣지 않는다(CLAUDE.md)
- 테스트 실행: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test <대상>` (postgres 컨테이너가 떠 있어야 한다)
- 주석은 코드만 봐서는 알 수 없는 이유만, 한글, 근거가 명세서면 절 번호(CLAUDE.md '코드 주석')

## 정한 것 (명세서에 없던 결정)

| 질문 | 결정 | 이유 |
| --- | --- | --- |
| 스냅숏 적용일 | `taken_at`을 Asia/Seoul로 바꾼 날짜 이상인 첫 달력일. 그런 날이 없으면(종가가 아직 없는 오늘 저장) 마지막 달력일 | 서버는 UTC라 아침 저장이 전날로 잡힌다. 마지막 종가일 뒤 저장도 지금 보유를 보여 줘야 한다 |
| 같은 날 스냅숏 여러 개 | 마지막 것만 쓰고 `from_proposal`은 그날 하나라도 참이면 참 | 하루 종가 하나로는 중간 상태를 평가할 수 없다 |
| 달력 | 보유했던 종목과 벤치마크 일봉 날짜의 합집합, 첫 적용일부터 마지막 종가일까지 | 두 시장 거래일을 모두 담고 직전 값으로 채운다 |
| 첫 스냅숏 이전 | 시계열에 넣지 않는다. `from`이 그보다 앞서면 첫 적용일로 당긴다 | 보유를 모른다 |
| 현금 | 원화 현금 가격 1, 달러 현금 가격 `usdkrw` | 3.4와 같다 |
| 벤치마크 키 | `kodex200`(기본) → (`kr`, `069500`), `spy` → (`us`, `SPY`) | 원화 사용자 기본은 국내 지수 |
| 권한 | 두 API 모두 로그인 필요(비로그인 403) | 성과 화면이 로그인 경로다 |
| 오른쪽 끝 가격 범위 | 마지막 스냅숏 보유로 evaluate와 같은 `price_range_krw`. 배치가 없거나 평가 불가면 `null` | 3.3을 다시 계산하지 않는다 |

## Review Focus

1. 오늘 저장했는데 종가는 지난 금요일까지만 있음 → 마지막 달력일에 적용되어 시계열이 비지 않고 최신 보유가 반영된다 (Task 2)
2. 같은 날 두 번 저장 → 마지막 보유만 적용되고 입출금은 그날 순액 하나다 (Task 2)
3. 한국 시각 오전 8시 30분 저장(UTC로는 전날 23:30) → 적용일은 한국 날짜다 (Task 2)
4. 국내 휴장일에 미국만 거래 → 국내 종목은 직전 종가로 채워지고 평가액이 0으로 떨어지지 않는다 (Task 2)
5. 스냅숏은 있는데 `from`이 마지막 날보다 뒤이거나 종가가 하나도 없음 → 500이 아니라 빈 시계열 200 (Task 3)

---

### Task 1: 순수 성과 계산 (`risk/performance.py`)

**Files:**
- Create: `backend/risk/performance.py`
- Test: `backend/risk/tests/test_performance.py`

**Interfaces:**
- Produces:
  - 자산 키 규칙: 종목 `"kr:005930"`, `"us:SPY"`, 현금 `"cash:KRW"`, `"cash:USD"`. `asset_key(row: dict) -> str`(스냅숏·요청 행 모양을 받는다)
  - `History = list[tuple[pd.Timestamp, dict[str, float]]]` — (적용일, {자산 키: 수량}), 적용일 오름차순, 날짜 중복 없음
  - `@dataclass Valuation: value: pd.Series` (각 날 스냅숏 적용 뒤 평가액 V⁺), `flows: pd.Series` (적용일의 V⁺ − V⁻, 첫날은 V⁺, 나머지 0), `index: pd.Series` (시간가중 지수, 첫날 1.0)
  - `valuation(history: History, prices_krw: pd.DataFrame) -> Valuation` — `prices_krw`는 날짜 인덱스 × 자산 키 열, 결측 없음(데이터 층이 채운다). 첫 적용일 이전 행은 무시
  - `benchmark_line(v: Valuation, bench_krw: pd.Series) -> pd.Series` — 첫날 `v.value` 첫 값에서 출발, `B_t = B_{t−1} × bench_t / bench_{t−1} + flows_t`
  - `drawdown_periods(index: pd.Series, threshold: float = -0.05) -> list[dict]` — `{"start", "end", "depth"}`, 낙폭 `< threshold`인 연속 구간, 끝나지 않았으면 `end`는 마지막 날
  - `stats(index: pd.Series) -> dict` — `{"return": index[-1] − 1, "volatility": 일별 로그수익률 표준편차 × √252 (수익률 2개 미만이면 None), "max_drawdown": min(index ÷ cummax − 1)}`

- [ ] **Step 1: 실패하는 테스트 작성** — 손계산 사례(날짜 3개, A 종가 100·110·99, 벤치마크 50·55·55, 1일 {A: 10}, 2일 {A: 20})

```python
def test_twr_with_deposit(self):
    v = valuation([(D1, {"kr:A": 10}), (D2, {"kr:A": 20})], prices({"kr:A": [100, 110, 99]}))
    assert list(v.value) == [1000, 2200, 1980]
    assert list(v.flows) == [1000, 1100, 0]
    assert np.allclose(v.index, [1.0, 1.1, 0.99])

def test_benchmark_line_adds_same_flows(self):
    assert list(benchmark_line(v, series([50, 55, 55]))) == [1000, 2200, 2200]

def test_drawdown_periods(self):
    idx = series([1.0, 0.94, 0.97, 1.01, 0.9])
    assert drawdown_periods(idx) == [{"start": D[1], "end": D[1], "depth": approx(-0.06)},
                                     {"start": D[4], "end": D[4], "depth": approx(0.9 / 1.01 - 1)}]

def test_stats(self):
    s = stats(series([1.0, 1.1, 0.99]))
    assert s["return"] == approx(-0.01) and s["max_drawdown"] == approx(-0.1)
    assert stats(series([1.0]))["volatility"] is None

def test_usd_cash_and_cash_only(self):
    v = valuation([(D1, {"cash:KRW": 1000, "cash:USD": 1})], prices({"cash:KRW": [1, 1, 1], "cash:USD": [1400, 1500, 1500]}))
    assert list(v.value) == [2400, 2500, 2500] and v.index.iloc[-1] == approx(2500 / 2400)
```

- [ ] **Step 2: 실패 확인** — Run: `... manage.py test risk.tests.test_performance` / Expected: ImportError
- [ ] **Step 3: 구현** — `valuation`은 적용일마다 보유를 바꾸며 하루씩 V⁻(어제 보유 × 오늘 가격)·V⁺를 계산하고, `r_t = V⁻_t ÷ V⁺_{t−1} − 1`을 곱해 지수를 만든다. V⁺_{t−1}이 0이면(전부 팔았다가 다시 산 날) 그날 수익률은 0
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `feat(backend): 성과 계산 순수 함수 추가`

### Task 2: 스냅숏·가격 읽기 (`risk/performance_data.py`)

**Files:**
- Create: `backend/risk/performance_data.py`
- Test: `backend/risk/tests/test_performance_data.py` (픽스처는 `risk/tests/fixtures.py`의 `make_instrument`, `make_fx`)

**Interfaces:**
- Consumes: Task 1의 `asset_key`, `History`
- Produces:
  - `BENCHMARKS = {"kodex200": ("kr", "069500"), "spy": ("us", "SPY")}`
  - `@dataclass Snapshots: dates: list[date]` (한국 날짜, 오름차순, 중복 합침), `holdings: list[dict[str, float]]`, `items: list[list[dict]]` (그날 마지막 스냅숏 원본), `from_proposal: list[bool]`
  - `load_snapshots(portfolio) -> Snapshots` — 스냅숏이 없으면 빈 목록
  - `load_prices_krw(keys: list[str], start: date, end: date) -> pd.DataFrame` — 달력(위 '정한 것')을 인덱스로, 직전 값으로 채운 원화 가격표. 직전 값을 채우려고 `start − 14일`부터 읽고 잘라 낸다. 종목 시세·환율 쿼리는 각각 한 번
  - `align_history(s: Snapshots, calendar: pd.DatetimeIndex) -> History` — 적용일 규칙(위 '정한 것') 적용, 같은 달력일로 모이면 뒤 것이 이긴다

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_kst_date(self):            # 2026-12-07 23:30 UTC 저장 → 한국 날짜 12-08
def test_same_day_last_wins(self):  # 같은 날 두 번 저장 → holdings는 뒤 것, from_proposal은 하나라도 참이면 True
def test_after_last_close_goes_to_last_day(self):  # 달력 마지막 날 뒤 저장 → align_history의 마지막 적용일 = 달력 마지막 날
def test_holiday_forward_fill(self):  # kr 종목 일봉에서 하루를 지우고 us 종목은 그날 있음 → 그날 kr 열은 전날 종가, 0이 아님
def test_us_price_in_krw(self):      # us 종목 열 = 달러 종가 × 같은 날 usdkrw, "cash:USD" 열 = usdkrw
```

- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — `taken_at`은 `zoneinfo.ZoneInfo("Asia/Seoul")`로 바꾼다. 가격표에 시세가 하나도 없는 종목 열은 만들지 않는다(뷰가 그 종목을 뺀 채 계산하지 않도록, Task 3이 빈 응답으로 처리)
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `feat(backend): 성과용 스냅숏·원화 가격 읽기 추가`

### Task 3: `GET /portfolio/performance`

**Files:**
- Create: `backend/risk/performance_views.py`
- Modify: `backend/config/urls.py` (`api/portfolio/performance`)
- Test: `backend/risk/tests/test_performance_api.py`

**Interfaces:**
- Consumes: Task 1 전부, Task 2 전부, `risk.views.evaluate_holdings`(가격 범위), `risk.data.Unavailable`
- Produces: 응답

```json
{"benchmark": "kodex200", "from": "2026-03-02", "as_of": "2026-12-04",
 "series": [{"date": "2026-03-02", "value_krw": 10000000, "benchmark_krw": 10000000, "index": 1.0}],
 "snapshots": [{"date": "2026-03-02", "flow_krw": 10000000, "from_proposal": false}],
 "drawdowns": [{"start": "2026-04-07", "end": "2026-04-21", "depth": -0.081}],
 "summary": {"portfolio": {"return": 0.052, "volatility": 0.184, "max_drawdown": -0.081},
             "benchmark": {"return": 0.031, "volatility": 0.162, "max_drawdown": -0.074}},
 "price_range_krw": [9800000, 11200000]}
```

- 쿼리: `benchmark`(`kodex200`/`spy`, 그 밖은 400 `fields.benchmark`), `from`(ISO 날짜, 형식 오류는 400 `fields.from`). `from` 이후로 자른 뒤 `index`·`benchmark_krw`·요약은 잘린 첫날을 기준으로 다시 낸다(지수 첫날 1.0)
- 스냅숏이 없거나 자른 결과가 비면 `series: []`, `snapshots: []`, `drawdowns: []`, `summary: null`, `price_range_krw: null`, 200

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_requires_login(self):        # 비로그인 403
def test_shape_and_values(self):      # 스냅숏 2개(두 번째는 from_proposal) → 위 키 모양, series 길이 = 달력 길이, snapshots[1]["from_proposal"] is True
def test_no_snapshot(self):           # 200, series == [], summary is None
def test_from_after_last_day(self):   # 200, series == []
def test_bad_benchmark(self):         # ?benchmark=nasdaq → 400, "benchmark" in body["fields"]
def test_spy_in_krw(self):            # ?benchmark=spy → benchmark_krw가 SPY 달러 종가 × 환율 비율로 움직인다
```

- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — 뷰는 읽기 → `align_history` → `valuation`/`benchmark_line`/`drawdown_periods`/`stats` → 반올림만 한다. 가격 범위는 마지막 스냅숏 `items`로 `evaluate_holdings(..., request.user.risk_profile)`을 부르고 `Unavailable`·`ValidationError`면 `null`
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `feat(backend): 성과 조회 API 추가`

### Task 4: `POST /portfolio/benchmark`

**Files:**
- Modify: `backend/risk/performance.py` (`compare` 추가), `backend/risk/performance_views.py`, `backend/config/urls.py`
- Test: `backend/risk/tests/test_performance.py`(compare), `backend/risk/tests/test_performance_api.py`

**Interfaces:**
- Consumes: `risk.views._prepare`(보유의 비중·σ_p·주간 원화 수익률 `meta["returns"]`), `risk.calc.portfolio_risk`, `risk.data.load_assets`(벤치마크 한 줄로 부르면 원화 σ가 나온다, 3.4의 4번), Task 2의 `load_prices_krw`, `BENCHMARKS`
- Produces:
  - `compare(weights: np.ndarray, weekly: pd.DataFrame, bench_weekly: pd.Series, daily_krw: pd.DataFrame, bench_daily: pd.Series) -> dict` — `{"beta", "correlation", "max_drawdown": {"portfolio", "benchmark"}, "common_start"}`. 주간 표는 현금 열(전부 결측)을 0으로 채운 뒤 모든 열에 값이 있는 행만 쓰고(3.8 공통 구간), 일별 낙폭은 공통 구간 마지막 252거래일, 비중 고정
  - 요청 `{"holdings": [...], "benchmark": "kodex200"}`(행 검사는 evaluate와 같다, `EvaluateSerializer` 재사용). 응답

```json
{"benchmark": "kodex200", "as_of": {"kr": "2026-12-04", "us": "2026-12-03"}, "common_start": "2023-12-08",
 "sigma_ratio": 1.21, "beta": 1.05, "correlation": 0.88,
 "max_drawdown": {"portfolio": -0.124, "benchmark": -0.097},
 "equity_weight": {"portfolio": 0.72, "benchmark": 1.0}}
```

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_compare_self_is_one(self):     # 보유 = 벤치마크 자신 한 종목 → beta·correlation ≈ 1, 두 낙폭 같음
def test_common_start(self):            # 이력이 짧은 종목 하나 → common_start = 그 종목 첫 주
def test_api_shape(self):               # 로그인, KODEX 200 픽스처 + 국내 종목 + 원화 현금 → 위 키, equity_weight.portfolio < 1
def test_api_503(self):                 # 예측이 없는 시장 → 503 {"detail": "배치 결과가 아직 없습니다."}
```

- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — `sigma_ratio = σ_p ÷ σ_벤치마크`, `equity_weight`는 `asset_class == "equity"` 비중 합(벤치마크 두 개 모두 주식 ETF라 1.0)
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `feat(backend): 벤치마크 비교 API 추가`

### Task 5: 명세서와 전체 확인

**Files:**
- Modify: `docs/spec.md` 3.8(위 '정한 것' 표의 적용일·같은 날·첫 스냅숏 이전·벤치마크 키), 4.3(표의 두 줄 설명 보강과 Task 3·4 응답 예시 JSON, 쿼리·오류 규칙)

- [ ] **Step 1: 명세서 고치기**
- [ ] **Step 2: 전체 테스트** — Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test` / Expected: 모두 OK
- [ ] **Step 3: 실제 데이터 확인** — service 프로필에서 로그인 후 `curl -b cookies http://localhost:8001/api/portfolio/performance?benchmark=spy`가 200이고 `series`가 비지 않는다(지금 스냅숏은 모두 12-08이라 마지막 달력일 하나), `POST /api/portfolio/benchmark`가 200
- [ ] **Step 4: 커밋** — `docs(docs): 명세서 3.8·4.3에 성과 API 규칙과 응답 예시 추가`
