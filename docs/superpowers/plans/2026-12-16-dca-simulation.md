# 적립식 시뮬레이션과 성과 탭 드롭다운 Implementation Plan (JMC-90)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 종목·시작 월·방식(매월 1주, 매월 정액)을 고르면 "그때부터 매월 샀다면"의 평가액·낸 돈·변동성·최대 낙폭을 요청 때 계산해 성과 화면 세 번째 탭에 보여 주고, 두 번째 탭의 시뮬레이션 표를 드롭다운 두 개와 결과 한 줄로 줄인다.

**Architecture:** 매월 매수를 수량 이력(`History`)으로 만들어 기존 `risk/performance.py`의 `valuation`·`benchmark_line`·`stats`·`drawdown_periods`에 그대로 넣는다. 매수 하나는 스냅숏 하나라서 `flows`가 그달 낸 돈이 되고, 시간가중 지수 `index`가 변동성·최대 낙폭을 준다. 적재하지 않고 `GET /api/simulations/dca`가 요청 때 계산한다. 화면은 `DcaSection.vue` 하나와 `performance.js`의 순수 함수로 나눈다.

**Tech Stack:** Django 5.2, DRF, pandas, numpy, PostgreSQL 16, Django TestCase, Vue 3, ECharts(`ValueChart.vue`), `node --test`

**Spec:** `docs/spec.md` 3.8(성과와 벤치마크), 4.3(REST API), 5.2(화면 `/portfolio/performance`), 5.5(표현 규칙). 카드 JMC-90(노션). 이 계획이 명세에 새로 넣는 내용은 Task 5가 3.8·4.3·5.2에 적는다.

## Global Constraints

- 데이터 출처는 DB의 `PriceDaily`·`FxDaily`만 쓴다. 외부 호출 없음.
- 화면 문구는 매수·매도 신호나 판정어를 내지 않는다. 새 문장은 모두 `src/copy.js`에 두고 `BANNED_WORDS` 테스트를 통과한다(명세 5.5).
- 금액은 원화 정수와 천 단위 구분, 비율은 소수 첫째 자리(명세 5.5). 등락은 부호로 가른다(빼기는 U+2212).
- 주인공 숫자는 `.hero` 클래스 하나만, 이 탭에서는 평가액(사용자 결정 2026-12-16).
- 한계 안내를 결과 바로 아래 항상 표시: 현재 상장 종목만(생존 편향), 배당 미반영, 수수료·세금 없음, 과거 결과이며 앞으로의 수익을 뜻하지 않음.
- 계산 응답에 `method` 판(`dca@1`)을 싣는다(명세 1 공통 규약).
- 코드 주석은 이유만, 한글, 명세 절 번호를 적는다(CLAUDE.md).
- 테스트 실행: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test <대상>`(postgres 컨테이너가 떠 있어야 한다), 프론트는 `cd frontend && npm test`.

## 정한 것 (사용자 결정 2026-12-16)

| 항목 | 결정 |
| --- | --- |
| 놓을 자리 | 성과 화면 세 번째 탭 '매월 샀다면'. 탭 안에 종목 검색창 |
| 문구 수위 | 평가액을 주인공 숫자로, 아래 캡션에 낸 돈·낸 돈 대비·기간 |
| 월 정액의 끝수 | 정수 주만 사고 남은 돈은 원화 현금으로 다음 달에 이월. 현금도 평가액에 넣는다 |
| 벤치마크 | 같은 날 같은 금액을 벤치마크(KODEX 200·SPY, 화면 위 선택을 따름)에 넣었을 때를 함께 낸다 |

계획에서 정한 규칙:

- 매수일은 그 종목의 일봉 달력에서 매달 첫 거래일이고 그날 종가(원화 환산)로 산다. 시작 월보다 상장이 늦으면 첫 시세가 있는 달부터 계산하고 응답 `start`가 실제 첫 매수일이다.
- 월 1주는 매달 1주씩 늘리고 현금은 없다. 낸 돈은 그날 원화 종가다.
- 월 정액은 `amount` 원을 매달 넣는다. `floor((amount + 이월 현금) ÷ 원화 종가)`주를 사고 나머지는 현금으로 남는다. 한 주보다 비싸면 그달은 0주이고 전액 이월된다.
- 미국 종목은 그날 환율로 원화 환산한 종가로 산다(`load_prices_krw`와 같다). 원화 금액으로 넣는다.
- 성과 요약의 `gain`은 `평가액 ÷ 낸 돈 − 1`(돈 가중 단순 비율), `volatility`·`max_drawdown`은 시간가중 지수(3.8과 같은 함수)로 낸다.

## Review Focus

1. **상장이 시작 월보다 늦은 종목**(예: 2016-01을 고른 2021년 상장 종목): 오류 없이 첫 시세 달부터 계산하고 화면 캡션이 실제 시작일을 보여야 한다. → Task 1 `test_starts_at_first_listed_month`, Task 2 `test_late_listing_reports_real_start`.
2. **월 정액이 한 주 값보다 적은 경우**(30만 원으로 100만 원짜리 종목): 첫 달 0주·현금 30만 원, 몇 달 뒤 처음 사게 되고, 평가액이 0이어도 지수 계산이 0으로 나누지 않아야 한다. → Task 1 `test_amount_below_price_carries_cash`.
3. **벤치마크가 첫 매수일에 시세가 없음**(미국 종목에 KODEX 200, 시작이 2016-01이고 벤치마크 자료가 늦게 시작): NaN이 응답에 실려 500이 되지 않고 503 `NO_BENCHMARK`. → Task 2 `test_benchmark_missing_503`.
4. **고른 달 뒤로 시세가 없음**(이번 달이나 미래 달, 상장폐지 뒤 달): 400 `fields.start`. → Task 2 `test_start_without_prices_400`.
5. **빠르게 바꾸는 입력**(종목·방식·금액을 연달아 바꿈): 늦게 온 응답이 새 선택을 덮지 않는다(`latest()` 패턴). → Task 3 Step 3의 watch 구현, 수동 확인 Task 5 Step 3.

---

## File Structure

| 파일 | 책임 |
| --- | --- |
| Create `backend/simulation/dca.py` | 순수 함수: 원화 종가 열로 매월 매수 이력(`History`)을 만든다. DB를 읽지 않는다 |
| Create `backend/simulation/tests/test_dca.py` | `dca.py` 단위 테스트 |
| Modify `backend/simulation/views.py` | `dca` 뷰: 입력 검사, 가격 읽기, 성과 함수 호출, 응답 |
| Modify `backend/config/urls.py` | `api/simulations/dca` 경로(`<int:pk>` 앞에 둔다) |
| Modify `backend/simulation/tests/test_api.py` | `DcaApiTests` |
| Modify `frontend/src/performance.js` | `simChoices`, `pickSim`, `dcaQuery`, `monthOptions` 순수 함수 |
| Modify `frontend/src/performance.test.js` | 위 함수 테스트 |
| Modify `frontend/src/copy.js`, `frontend/src/copy.test.js` | 적립식·드롭다운 문구와 판정어 검사 |
| Modify `frontend/src/components/performance/MetricsTable.vue` | 첫 행 이름을 바꾸는 선택 prop `returnLabel` |
| Create `frontend/src/components/performance/DcaSection.vue` | 세 번째 탭 내용 |
| Modify `frontend/src/views/PerformanceView.vue` | 탭 셋째 추가 |
| Modify `frontend/src/components/performance/SimulationSection.vue` | 표를 드롭다운 두 개와 결과 한 줄로 |
| Modify `docs/spec.md` | 3.8·4.3·5.2 |

---

### Task 1: 매월 매수 이력 함수

**Files:**
- Create: `backend/simulation/dca.py`
- Test: `backend/simulation/tests/test_dca.py`

**Interfaces:**
- Consumes: `risk.performance.History`(`list[tuple[pd.Timestamp, dict[str, float]]]`), `risk.performance.valuation`
- Produces:
  - `MODES = ("share", "amount")`
  - `buy_days(close_krw: pd.Series, start: pd.Timestamp) -> pd.DatetimeIndex` — `start` 이상이고 종가 > 0인 날 중 달마다 첫날
  - `dca_history(close_krw: pd.Series, start: pd.Timestamp, mode: str, key: str, amount_krw: int | None = None) -> History` — 매수일마다 `{key: 누적 주식 수, "cash:KRW": 이월 현금}`. `share` 모드는 `cash:KRW`를 0으로 둔다(가격표 열을 두 모드가 같게 쓰려고)

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# backend/simulation/tests/test_dca.py
import pandas as pd
from django.test import SimpleTestCase

from risk.performance import valuation
from simulation.dca import buy_days, dca_history

KEY = "kr:005930"
DAYS = pd.bdate_range("2026-01-01", "2026-04-30")


def closes(values=None, index=DAYS):
    return pd.Series(values if values is not None else [1000.0] * len(index), index=index)


class DcaTests(SimpleTestCase):
    def test_buy_days_first_trading_day_each_month(self):
        got = buy_days(closes(), pd.Timestamp("2026-01-01"))
        assert list(got.strftime("%Y-%m-%d")) == ["2026-01-01", "2026-02-02", "2026-03-02", "2026-04-01"]

    def test_starts_at_first_listed_month(self):
        late = closes(index=pd.bdate_range("2026-03-10", "2026-04-30"))
        got = buy_days(late, pd.Timestamp("2026-01-01"))
        assert list(got.strftime("%Y-%m-%d")) == ["2026-03-10", "2026-04-01"]

    def test_buy_days_skip_zero_price(self):
        s = closes()
        s[pd.Timestamp("2026-02-02")] = 0.0
        assert pd.Timestamp("2026-02-03") in buy_days(s, pd.Timestamp("2026-01-01"))

    def test_share_mode_adds_one_each_month(self):
        h = dca_history(closes(), pd.Timestamp("2026-01-01"), "share", KEY)
        assert [q[KEY] for _, q in h] == [1, 2, 3, 4]
        assert all(q["cash:KRW"] == 0 for _, q in h)

    def test_amount_mode_integer_shares_and_carry(self):
        # 2,500원씩, 1,000원짜리: 2주 + 500 → 3주(500+2500=3000) + 0 → ...
        h = dca_history(closes(), pd.Timestamp("2026-01-01"), "amount", KEY, amount_krw=2500)
        assert [(q[KEY], q["cash:KRW"]) for _, q in h] == [(2, 500), (5, 0), (7, 500), (10, 0)]

    def test_amount_below_price_carries_cash(self):
        h = dca_history(closes([3000.0] * len(DAYS)), pd.Timestamp("2026-01-01"), "amount", KEY, amount_krw=1000)
        assert [(q[KEY], q["cash:KRW"]) for _, q in h] == [(0, 1000), (0, 2000), (1, 0), (1, 1000)]
        prices = pd.DataFrame({KEY: [3000.0] * len(DAYS), "cash:KRW": 1.0}, index=DAYS)
        v = valuation(h, prices)
        assert v.flows[h[0][0]] == 1000 and v.index.notna().all()

    def test_flows_equal_paid_amount(self):
        h = dca_history(closes(), pd.Timestamp("2026-01-01"), "amount", KEY, amount_krw=2500)
        prices = pd.DataFrame({KEY: 1000.0, "cash:KRW": 1.0}, index=DAYS)
        v = valuation(h, prices)
        assert v.flows[v.flows != 0].tolist() == [2500.0] * 4
```

- [ ] **Step 2: 실패 확인**

Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test simulation.tests.test_dca`
Expected: `ModuleNotFoundError: No module named 'simulation.dca'`

- [ ] **Step 3: `backend/simulation/dca.py`에 `MODES`, `buy_days`, `dca_history` 구현**

`buy_days`는 `close_krw[(index >= start) & (close_krw > 0)]`를 `index.to_period("M")`로 묶어 첫 날짜를 고른다. `dca_history`는 매수일을 돌며 모드별로 누적 수량과 현금을 갱신해 `(day, {key: n, "cash:KRW": cash})`를 쌓는다. 수량은 `int`, 현금은 `float`. 모르는 `mode`는 `ValueError`(뷰가 먼저 걸러 여기까지 오지 않는다).

- [ ] **Step 4: 통과 확인**

Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test simulation.tests.test_dca`
Expected: `Ran 7 tests ... OK`

- [ ] **Step 5: 커밋**

```bash
git add backend/simulation/dca.py backend/simulation/tests/test_dca.py
git commit -m "feat(backend): 적립식 매월 매수 이력 계산 추가"
```

---

### Task 2: 적립식 API `GET /api/simulations/dca`

**Files:**
- Modify: `backend/simulation/views.py`
- Modify: `backend/config/urls.py`
- Test: `backend/simulation/tests/test_api.py`

**Interfaces:**
- Consumes: Task 1 `MODES`, `buy_days`, `dca_history`; `risk.performance.valuation`, `benchmark_line`, `drawdown_periods`; `risk.performance_data.BENCHMARKS`, `KST`, `load_prices_krw`; `risk.performance_views._benchmark`, `_stats`, `_iso`, `NO_BENCHMARK`
- Produces: `simulation.views.dca(request)`; 경로 `api/simulations/dca`. 응답(로그인 없이 호출):

```json
{"market": "kr", "symbol": "005930", "name": "삼성전자", "mode": "amount", "amount_krw": 300000,
 "start": "2020-01-02", "as_of": "2026-12-15", "benchmark": "kodex200", "method": "dca@1", "buys": 84,
 "series": [{"date": "2020-01-02", "value_krw": 300000, "paid_krw": 300000, "benchmark_krw": 300000, "index": 1.0}],
 "drawdowns": [{"start": "2020-02-24", "end": "2020-06-03", "depth": -0.21}],
 "summary": {
   "portfolio": {"final_krw": 41200000, "paid_krw": 25200000, "gain": 0.6349, "volatility": 0.27, "max_drawdown": -0.33,
                 "shares": 612, "cash_krw": 41300},
   "benchmark": {"final_krw": 36100000, "paid_krw": 25200000, "gain": 0.4325, "volatility": 0.19, "max_drawdown": -0.36}}}
```

입력 검사(모두 400 `fields`, 메시지는 아래 그대로):
- `market`·`symbol` 없음 → `{"symbol": ["종목을 골라 주세요."]}`. 종목 표에 없으면 404.
- `mode`가 `share / amount` 밖 → `{"mode": ["share, amount 중 하나여야 합니다."]}`
- `start`가 `YYYY-MM` 아님 → `{"start": ["YYYY-MM 형식이어야 합니다."]}`. 그 달 첫날 이후로 그 종목 시세가 없으면 → `{"start": ["고른 달부터는 이 종목의 시세가 없습니다."]}`
- `mode=amount`에서 `amount`가 정수 아님이거나 10,000 미만·100,000,000 초과 → `{"amount": ["1만 원 이상 1억 원 이하의 정수여야 합니다."]}`. `mode=share`면 `amount`를 무시하고 응답 `amount_krw`는 `null`.
- `benchmark`는 `_benchmark`가 검사(성과 API와 같다).

계산 순서: 종목 가격은 `load_prices_krw([key, "cash:KRW"], start_day, today_kst)`(달력이 그 종목 거래일이 된다) → `dca_history` → `valuation`. 벤치마크는 `load_prices_krw([bench], start_day, today_kst)[bench]`를 종목 달력에 `reindex(union).ffill().reindex(days)`로 맞춘다(시뮬레이션 상세와 같은 방식). 첫 매수일 벤치마크 값이 0·NaN이면 503 `{"detail": NO_BENCHMARK}`. `paid_krw`는 `flows`의 누적합, `gain`은 `final ÷ paid − 1`. 벤치마크 요약의 `volatility`·`max_drawdown`은 `_stats(bench / bench.iloc[0])`, `final_krw`는 `benchmark_line` 마지막 값. `index`는 소수 6자리, 금액은 반올림 정수, 비율은 `_stats`처럼 4자리.

- [ ] **Step 1: 실패하는 테스트 작성** — `backend/simulation/tests/test_api.py` 끝에 추가

```python
DCA = "/api/simulations/dca"


class DcaApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_fx()
        make_instrument("kr", "005930", weeks=60, forecast=False, seed=1)
        make_instrument("us", "AAPL", weeks=60, forecast=False, seed=4)
        for m, s in (("kr", "069500"), ("us", "SPY")):
            make_instrument(m, s, weeks=60, forecast=False, is_etf=True, sector=None)

    def get(self, **q):
        return self.client.get(DCA, {"market": "kr", "symbol": "005930", "start": "2026-01", "mode": "amount",
                                     "amount": "300000", **q})

    def test_shape_amount_mode(self):
        r = self.get()
        body = r.json()
        assert r.status_code == 200, body
        assert body["method"] == "dca@1" and body["mode"] == "amount" and body["amount_krw"] == 300000
        assert body["start"] == "2026-01-01" and body["buys"] == 11  # 2026-01 ~ 2026-11
        last = body["series"][-1]
        assert last["paid_krw"] == 300000 * 11 == body["summary"]["portfolio"]["paid_krw"]
        assert body["series"][0]["value_krw"] == body["series"][0]["benchmark_krw"] == 300000
        p = body["summary"]["portfolio"]
        assert abs(p["gain"] - (p["final_krw"] / p["paid_krw"] - 1)) < 1e-3
        assert set(body["summary"]["benchmark"]) == {"final_krw", "paid_krw", "gain", "volatility", "max_drawdown"}

    def test_share_mode_ignores_amount(self):
        body = self.get(mode="share", amount="1").json()
        assert body["amount_krw"] is None and body["summary"]["portfolio"]["shares"] == body["buys"]
        assert body["summary"]["portfolio"]["cash_krw"] == 0

    def test_us_stock_paid_in_krw(self):
        body = self.get(market="us", symbol="AAPL", mode="share", benchmark="spy").json()
        # 1주 값은 원화 환산이라 달러 종가(100 근처)보다 훨씬 크다
        assert body["series"][0]["paid_krw"] > 10_000

    def test_late_listing_reports_real_start(self):
        body = self.get(start="2016-01").json()
        assert body["start"] == body["series"][0]["date"] > "2016-01-31"

    def test_start_without_prices_400(self):
        r = self.get(start="2027-01")
        assert r.status_code == 400 and "start" in r.json()["fields"]

    def test_bad_inputs_400(self):
        for q, field in (({"mode": "x"}, "mode"), ({"start": "2026-1-01"}, "start"), ({"amount": "9999"}, "amount"),
                         ({"amount": "abc"}, "amount"), ({"symbol": ""}, "symbol")):
            r = self.get(**q)
            assert r.status_code == 400 and field in r.json()["fields"], (q, r.json())

    def test_unknown_instrument_404(self):
        assert self.get(symbol="999999").status_code == 404

    def test_benchmark_missing_503(self):
        PriceDaily.objects.filter(instrument__symbol="069500").delete()
        assert self.get().status_code == 503
```

`make_instrument`의 일봉 끝은 `AS_OF`(2026-11-17)이고 `weeks=60`이면 300 영업일 전(2025-09 무렵)부터 있다. 400 응답의 `fields` 키는 프로젝트 예외 처리기가 붙인다(다른 API 테스트와 같다). 테스트를 돌려 `fields` 모양이 다르면 기존 400 테스트(`test_api.py`의 `risk_profile`)를 따라 맞춘다.

- [ ] **Step 2: 실패 확인**

Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test simulation.tests.test_api.DcaApiTests`
Expected: 모두 404(경로 없음)로 FAIL

- [ ] **Step 3: `simulation/views.py`에 `dca(request)` 구현, `config/urls.py`에 `path("api/simulations/dca", simulation_views.dca)`를 `<int:pk>` 줄 앞에 추가**

`@api_view(["GET"])`, `@permission_classes([AllowAny])`(가상 결과라 시뮬레이션 목록과 같다). `METHOD`와 섞이지 않게 `DCA_METHOD = "dca@1"`. 종목은 `Instrument.objects.filter(market=, symbol=).first()` 없으면 `Http404`.

- [ ] **Step 4: 통과 확인**

Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test simulation risk.tests.test_performance_api`
Expected: OK(기존 시뮬레이션·성과 테스트 포함)

- [ ] **Step 5: 응답 시간 재기(실데이터)**

postgres에 실데이터가 있는 상태에서 `backend`에서 Django 셸로 `Client().get(...)`을 세 조건(국내 `005930` 2016-01 월 정액, 미국 `AAPL` 2016-01 월 1주, 국내 ETF `069500` 2020-01)으로 각 5회 재고 중앙값을 적는다.

Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py shell -c "<time.perf_counter로 5회 잰 중앙값 출력>"`
Expected: 각 중앙값 ms. **500ms 이하면 캐시를 넣지 않는다**(카드의 '월말 가격 행렬 캐시'는 시험만 하고 결과를 MR에 적는다). 넘으면 `cProfile`로 가장 큰 칸(가격 읽기냐 `valuation` 반복이냐)을 찾아 MR에 적고, 가격 읽기면 `(key, start)` 기준 `django.core.cache` 1시간 캐시를 이 Task에 추가한다.

- [ ] **Step 6: 커밋**

```bash
git add backend/simulation/views.py backend/config/urls.py backend/simulation/tests/test_api.py
git commit -m "feat(backend): 적립식 시뮬레이션 API 추가"
```

---

### Task 3: 성과 화면 '매월 샀다면' 탭

**Files:**
- Modify: `frontend/src/performance.js`, `frontend/src/performance.test.js`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js`
- Create: `frontend/src/components/performance/DcaSection.vue`
- Modify: `frontend/src/views/PerformanceView.vue`

**Interfaces:**
- Consumes: Task 2 응답 모양; `SearchBox`의 `select` 이벤트(`{market, symbol, name, ...}`); `ValueChart` props(`series`의 `date, value_krw, benchmark_krw`, `drawdowns`, `benchmarkLabel`, `label`); `latest()`(`portfolio.js`)
- Produces:
  - `performance.js`: `dcaQuery({market, symbol, start, mode, amount, benchmark}) -> string`(`mode === 'share'`이면 `amount`를 넣지 않는다), `monthOptions(lastDate: string, first = '2016-01') -> string[]`(첫 달부터 `lastDate`의 앞 달까지 `YYYY-MM`, 최근 달이 앞)
  - `copy.js`: `DCA_MODES = [{value: 'share', label: '매월 1주'}, {value: 'amount', label: '매월 정액'}]`, `DCA_AMOUNTS = [100000, 300000, 500000, 1000000]`, `DCA_LIMIT_NOTE`, `DCA_PICK`, `dcaCaption({paid_krw, gain, start, as_of, buys}) -> string`

문구(그대로 쓴다):
- `DCA_PICK = '종목을 고르면 매월 첫 거래일 종가로 샀다고 다시 계산합니다.'`
- `DCA_LIMIT_NOTE = '현재 상장 종목만으로 다시 계산한 결과라 그사이 상장폐지된 종목은 고를 수 없고, 배당·수수료·세금은 넣지 않았습니다. 과거 결과이며 앞으로의 수익을 뜻하지 않습니다.'`
- `dcaCaption` → `낸 돈 ${formatKrwKo(paid)} · 낸 돈 대비 ${signedPct(gain)} · ${start}부터 ${as_of}까지 ${buys}회`

- [ ] **Step 1: 실패하는 테스트 작성**

```js
// frontend/src/performance.test.js 에 추가
test('dcaQuery: 1주 방식은 금액을 빼고 보낸다', () => {
  const base = { market: 'kr', symbol: '005930', start: '2020-01', benchmark: 'kodex200' }
  assert.equal(dcaQuery({ ...base, mode: 'share', amount: 300000 }), 'market=kr&symbol=005930&start=2020-01&mode=share&benchmark=kodex200')
  assert.match(dcaQuery({ ...base, mode: 'amount', amount: 300000 }), /&amount=300000/)
})
test('monthOptions: 최근 달이 앞이고 마지막 종가 달은 빠진다', () => {
  const m = monthOptions('2026-12-15', '2026-09')
  assert.deepEqual(m, ['2026-11', '2026-10', '2026-09'])
})

// frontend/src/copy.test.js 에 추가
test('적립식 문구에 판정어가 없다', async () => {
  const c = await import('./copy.js')
  const all = [c.DCA_LIMIT_NOTE, c.DCA_PICK, ...c.DCA_MODES.map((m) => m.label),
    c.dcaCaption({ paid_krw: 3000000, gain: 0.12, start: '2020-01-02', as_of: '2026-12-15', buys: 84 })].join(' ')
  for (const w of [...c.BANNED_WORDS, ...c.MARKETING_WORDS]) assert.ok(!all.includes(w), w)
  assert.match(c.dcaCaption({ paid_krw: 3000000, gain: -0.05, start: '2020-01-02', as_of: '2026-12-15', buys: 84 }), /−5\.0%/)
})
```

- [ ] **Step 2: 실패 확인**

Run: `cd frontend && npm test`
Expected: `dcaQuery`·`monthOptions`·`dcaCaption` 없음으로 FAIL

- [ ] **Step 3: 함수·문구 구현 후 `DcaSection.vue`와 탭 추가**

`DcaSection.vue` props: `benchmark: String`(부모의 벤치마크 선택). 상태: 고른 종목(`SearchBox` `@select`), `start`(기본 `'2020-01'`), `mode`(기본 `'amount'`), `amount`(기본 `300000`). 입력이 바뀌면 `watch`로 `/simulations/dca?${dcaQuery(...)}`를 부르고, `latest()`로 늦은 응답을 버리며, 실패하면 이전 결과를 지우고 `e.fields`의 첫 메시지 또는 `e.detail`을 `.form-error`로 보인다(SimulationSection의 MR !79 리뷰와 같은 이유). 시작 월은 `<select>`에 `monthOptions(결과의 as_of 또는 오늘)`. 방식은 `.seg` 단추 둘, 정액 금액은 `mode === 'amount'`일 때만 `<select>`(`formatKrwKo`로 표시).
결과: `.hero-label` "평가액 · {종목명}" → `.hero`에 `formatKrwKo(final_krw)` → `.caption`에 `dcaCaption(...)` → `ValueChart`(`benchmarkLabel`은 `${bench.label}(같은 날 같은 금액)`) → `MetricsTable`에 `{portfolio: {...p, return: p.gain}, benchmark: {...b, return: b.gain}}`을 넘기되 첫 행 이름이 '기간 수익률'이라 맞지 않으므로 `MetricsTable`에 선택 prop `returnLabel`(기본 '기간 수익률')을 더해 '낸 돈 대비'로 넘긴다 → `DCA_LIMIT_NOTE`. 종목을 고르기 전에는 `.empty`에 `DCA_PICK`.
`PerformanceView.vue`: 탭 단추 `id="tab-dca"` '매월 샀다면', 패널 `id="panel-dca"`에 `<DcaSection :benchmark="benchmark" />`. 다른 두 패널처럼 `v-if="auth.user"`와 `v-show`.

- [ ] **Step 4: 통과 확인**

Run: `cd frontend && npm test`
Expected: 모두 pass(`style-rules.test.js` 포함 — 새 컴포넌트가 `border-radius`·색 직접값을 쓰지 않는다)

- [ ] **Step 5: 커밋**

```bash
git add frontend/src/performance.js frontend/src/performance.test.js frontend/src/copy.js frontend/src/copy.test.js frontend/src/components/performance/DcaSection.vue frontend/src/components/performance/MetricsTable.vue frontend/src/views/PerformanceView.vue
git commit -m "feat(frontend): 성과 화면에 매월 샀다면 탭 추가"
```

---

### Task 4: 시뮬레이션 표를 드롭다운 두 개와 결과 한 줄로

**Files:**
- Modify: `frontend/src/performance.js`, `frontend/src/performance.test.js`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js`
- Modify: `frontend/src/components/performance/SimulationSection.vue`

**Interfaces:**
- Consumes: `profileSims`(기존), `/simulations` 목록 응답의 `seed_krw`, `check_months`, `summary`
- Produces:
  - `simChoices(sims) -> {seeds: number[], months: number[]}` — 고유값 오름차순
  - `pickSim(sims, seed, months) -> object | null`
  - `simLine(summary) -> string`(`copy.js`): `마지막 평가액 ${formatKrwKo(final_krw)} · 수익률 ${signedPct(return)} · 실현 변동성 ${pctOrNa(volatility)} · 최대 낙폭 ${pctOrNa(max_drawdown)} · 조정안 반영 ${applied}/${checks}회`

- [ ] **Step 1: 실패하는 테스트 작성**

```js
// performance.test.js
const SIMS = [
  { id: 1, seed_krw: 3000000, check_months: 2 }, { id: 2, seed_krw: 3000000, check_months: 6 },
  { id: 3, seed_krw: 10000000, check_months: 2 }, { id: 4, seed_krw: 10000000, check_months: 6 },
]
test('simChoices·pickSim', () => {
  assert.deepEqual(simChoices(SIMS), { seeds: [3000000, 10000000], months: [2, 6] })
  assert.equal(pickSim(SIMS, 10000000, 6).id, 4)
  assert.equal(pickSim(SIMS, 50000000, 6), null)
})
// copy.test.js
test('시뮬레이션 결과 한 줄', async () => {
  const c = await import('./copy.js')
  const s = { final_krw: 15460300, return: 0.546, volatility: 0.1566, max_drawdown: -0.2362, applied: 21, checks: 42 }
  assert.equal(c.simLine(s), '마지막 평가액 15,460,300원 · 수익률 +54.6% · 실현 변동성 15.7% · 최대 낙폭 -23.6% · 조정안 반영 21/42회')
})
```

`formatKrwKo`는 1억 미만을 원 단위로, `pctOrNa`는 음수에 ASCII `-`를 쓴다(지표표와 같은 기존 출력). 형식 함수는 새로 만들지 않는다.

- [ ] **Step 2: 실패 확인**

Run: `cd frontend && npm test`
Expected: `simChoices`·`pickSim`·`simLine` 없음으로 FAIL

- [ ] **Step 3: 구현**

`SimulationSection.vue`: 표(`table.list`)와 `retMax`·막대 CSS를 지우고, `seed`·`months` 두 `ref`(기본 1,000만 원·6개월, 없으면 `simChoices`의 첫 값)와 `<select>` 두 개('시작 금액' `seedText`, '점검 주기' `periodText`)를 둔다. `selected`는 `computed(() => pickSim(mine, seed, months)?.id ?? null)`로 바꿔 기존 상세 `watch`가 그대로 돈다. 선택 아래 `<p>`에 `simLine(고른 행.summary)`. `simIntro`의 '행을 고르면 아래 차트가 바뀝니다.'는 '시작 금액과 점검 주기를 고르면 아래 결과가 바뀝니다.'로 고친다.

- [ ] **Step 4: 통과 확인**

Run: `cd frontend && npm test`
Expected: 모두 pass

- [ ] **Step 5: 커밋**

```bash
git add frontend/src/performance.js frontend/src/performance.test.js frontend/src/copy.js frontend/src/copy.test.js frontend/src/components/performance/SimulationSection.vue
git commit -m "refactor(frontend): 시뮬레이션 표를 드롭다운 두 개와 결과 한 줄로 수정"
```

---

### Task 5: 명세 반영과 화면 확인

**Files:**
- Modify: `docs/spec.md`

- [ ] **Step 1: 명세 수정**

- 3.8 '주기별 시뮬레이션' 다음에 **적립식 시뮬레이션**(JMC-90, 이 계획서) 단락: 위 '계획에서 정한 규칙' 다섯 줄, 요청 때 계산하고 적재하지 않음, 같은 성과 함수 사용, `gain`과 시간가중 지표의 차이, 한계 문구.
- 4.3 표에 `GET /simulations/dca?market=&symbol=&start=&mode=&amount=&benchmark=` 행(로그인 없이, 400·404·503 조건), `GET /simulations/{id}` 응답 아래에 Task 2의 응답 예시와 필드 설명.
- 5.2 `/portfolio/performance` 행: 탭 셋('내 포트폴리오'·'이 방식대로 했다면'·'매월 샀다면'), 두 번째 탭은 비교표 대신 '시작 금액·점검 주기 드롭다운과 결과 한 줄', 세 번째 탭 내용(종목 검색, 시작 월, 방식, 정액 금액, 주인공 숫자 평가액, 캡션, 차트, 지표표, 한계).

- [ ] **Step 2: 전체 테스트**

Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test simulation risk` 그리고 `cd frontend && npm test`
Expected: 둘 다 OK

- [ ] **Step 3: 화면 확인**

백엔드·프론트 개발 서버를 띄우고 성과 화면에서: 세 탭 전환, '매월 샀다면'에서 삼성전자·2020-01·매월 정액 30만 원 결과와 차트, 방식을 1주로 바꾸면 금액 상자가 사라짐, 미국 종목(AAPL)과 SPY 벤치마크, 상장이 늦은 종목을 2016-01로 골랐을 때 캡션의 시작일, 종목·금액을 빠르게 바꿔도 마지막 선택의 결과가 남음, 다크 모드. 두 번째 탭에서 드롭다운 두 개를 바꾸면 한 줄과 아래 차트가 함께 바뀜.
Expected: 위 항목이 모두 보이고 콘솔 오류 없음. 휴대폰 너비(375px)에서 드롭다운·단추가 한 줄씩 내려가 잘리지 않음.

- [ ] **Step 4: 커밋**

```bash
git add docs/spec.md
git commit -m "docs: 명세서 3.8·4.3·5.2에 적립식 시뮬레이션과 성과 탭 드롭다운 반영"
```

MR 설명에 Task 2 Step 5의 응답 시간 세 줄을 적는다.
