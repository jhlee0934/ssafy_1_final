# 추천 점수 배치와 발표용 백테스트 구현 계획 (JMC-55)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국내·미국 보통주마다 추천 점수(추세·이평선, 모멘텀, 실적 세 갈래)를 매일 계산해 서비스 DB에 쌓고, 2017~2026 월별 백테스트로 '추천 상위 종목이 이후 어땠나'를 숫자로 남긴다.

**Architecture:** 새 Spark 잡 `recommend_score.py`가 silver 일봉·재무를 읽어 `gold/recommend_score`에 쓴다.
- 가격 갈래는 종목마다 pandas 함수(`applyInPandas`)로 계산한다. EMA가 재귀식이라 Spark 창 함수로는 깔끔하지 않기 때문이다.
- 표준점수는 시장·날짜마다 pandas 함수로 매긴다. Φ에 scipy를 쓴다.
- 모든 계산 함수가 날짜 목록을 받는다. 그래서 일일 배치(날짜 하나)와 백테스트(월말 약 118개)가 같은 함수를 쓴다.
- 적재와 DAG는 fundamentals와 같은 곁가지 모양으로 붙인다.

**Tech Stack:** PySpark 3.5.4(pyarrow 16 포함), pandas 2.2, scipy 1.15, Django(Postgres), Airflow 2.10

**Spec:** `docs/superpowers/specs/2026-12-04-recommendation-score-design.md`. 6.2 갈래·표준점수, 6.1 추천용 위험 점수는 배치에 저장하지 않음, 6.7 백테스트, 8절 빌더 재량을 함께 읽는다.

## Global Constraints

- 데이터는 silver(공식 출처에서 받은 것)만 쓴다. 새 수집은 없다.
- 서비스 문구·키 이름에 매수·매도·저평가·고평가를 쓰지 않는다. 상황 키는 사실을 가리킨다(예: `ma_breakout`).
- 갈래 점수: 같은 시장 안에서 Q1 − 1.5×IQR, Q3 + 1.5×IQR로 자른다. z = (값 − 중앙값) ÷ IQR, 점수 = Φ(z) × 100. z = 0이면 50점이다.
- 실적 = (최근 4분기 영업이익 합 − 1년 전 4분기 합) ÷ 최근 4분기 매출 합, 그리고 영업이익률(최근 4분기 합 기준). 전년 적자여도 계산한다.
- 모멘텀 = 21거래일 전 종가 ÷ 252거래일 전 종가 − 1 (12-1).
- EMA 전환: 최근 20거래일 평균 거래량 ≥ 최근 60거래일 평균의 1.5배.
- 총점은 갈래 균등 평균이다. 공포·탐욕 비중(6.5)은 이 카드 범위 밖이다.
- 대상은 ETF가 아닌 종목 가운데 유효 거래일(거래량 > 0)이 `features.MIN_TRADING_DAYS`(60) 이상인 종목이다.
- 백테스트 재무 지연: 분기 끝 + 90일부터 쓸 수 있다고 본다(설계 6.7). 일일 배치는 지연 0이다.
- 코드 주석은 한글, 이유만, 근거 절 번호를 단다(CLAUDE.md '코드 주석').
- 커밋: `<타입>(<영역>): <한글 요약>` + `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. 영역은 `model`, `backend`, `docs` 중 하나다.
- 테스트 실행(배치 컨테이너): `docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 pytest tests/<파일> -q`. 컨테이너가 없으면 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch up -d`.

## Review Focus

| 상황 | 기대 동작 | 테스트 위치 |
|---|---|---|
| 상장 1년 미만 종목(252거래일 미만) | 모멘텀과 총점은 비우고, 추세·실적 갈래 점수는 낸다(추천 순위에 들지 않는다) | Task 4 `test_total_without_momentum` |
| 같은 값이 절반 넘게 몰린 갈래(IQR = 0, 예: 영업이익률이 모두 0인 작은 시장 표본) | 0으로 나누지 않고 순위 백분위로 대신한다 | Task 3 `test_iqr_zero_falls_back_to_rank` |
| 거래정지로 거래량 0인 행이 낀 일봉 | 이평선·모멘텀 창에서 그 행을 세지 않는다 | Task 1 `test_zero_volume_rows_skipped` |
| 매출이 0 이하이거나 4분기가 다 차지 않은 재무(분기 누락) | 실적 갈래를 비운다. 1년에 걸친 '4분기'를 TTM으로 쓰지 않는다 | Task 2 `test_gap_in_quarters_is_not_ttm`, `test_nonpositive_revenue_is_null` |
| 백테스트 날짜 기준으로 아직 공시되지 않은 분기 | 쓰지 않는다(분기 끝 + 90일 전) | Task 2 `test_lag_hides_unfiled_quarter` |

---

## File Structure

| 파일 | 하는 일 |
|---|---|
| Create `pipelines/spark/recommend_score.py` | 가격 신호(pandas), 실적 값(Spark), 표준점수(pandas), 조립·상황 키, main |
| Create `pipelines/spark/tests/test_recommend_score.py` | 위 함수의 단위 테스트 |
| Modify `backend/market/models.py` + Create `backend/market/migrations/0007_recommend_score.py` | `RecommendScore` 모델(`batch_recommend_score`) |
| Modify `pipelines/spark/load_service_db.py` | `recommend_score` 로더(곁가지, LOAD_ORDER에 넣지 않음) |
| Modify `pipelines/dags/daily_kr.py`, `daily_us.py`, `bootstrap.py` + 각 테스트 | 곁가지 태스크 둘(`recommend_score`, `load_recommend_score`) |
| Create `model/recommend_backtest/backtest.py`, `test_backtest.py`, `RESULT.md` | 월별 표본 생성(Spark)과 요약(pandas) |
| Modify `docs/spec.md` | 3.9 추천 점수 새 절, 2.4·2.5·4.2 표 갱신 |
| Modify 설계 문서 | 8절에 '1번 덩어리에서 정한 것' 추가 |

---

### Task 1: 가격 신호 (추세·이평선, 모멘텀, 상황 플래그)

**Files:**
- Create: `pipelines/spark/recommend_score.py`
- Test: `pipelines/spark/tests/test_recommend_score.py`

**Interfaces:**
- Produces: `price_signals(pdf: pd.DataFrame, dates: list[date]) -> pd.DataFrame`
  - 입력: 한 종목의 일봉. 열은 `market, symbol, date, close, volume, value`이다.
  - 출력: `dates` 가운데 그 종목의 유효 거래일과 같은 날짜만 한 행씩이다. 백테스트는 월말 거래일을 넘긴다.
  - 출력 열은 `PRICE_OUT` 순서를 따른다.
- Produces: `price_values(prices: DataFrame, dates: list[str]) -> DataFrame`
  - `groupBy("market","symbol").applyInPandas(...)`로 감싼다.
  - 스키마 상수 `PRICE_SCHEMA`를 쓴다.
- 상수:
  - `PRICE_OUT = ["market","symbol","as_of","n_days","gap20","gap60","slope60","momentum","value60","ema","aligned","breakout","breakdown"]`
  - `MA_SHORT=20`, `MA_LONG=60`, `SLOPE_DAYS=20`, `ALIGN=(5,20,60,120)`, `MOM_SKIP=21`, `MOM_DAYS=252`
  - `SURGE_RATIO=1.5`, `CROSS_DAYS=10`

정의(모두 거래량 > 0인 행만 센다):
- `gap20 = close / MA20 − 1`, `gap60 = close / MA60 − 1`, `slope60 = MA60(t) / MA60(t−20) − 1`
- `ema = mean(volume, 20) ≥ 1.5 × mean(volume, 60)`
  - True면 위 세 값의 MA를 EMA로 바꾼다: `ewm(span=n, adjust=False)`.
  - 60행이 안 되면 False다.
- `aligned`: SMA5 > SMA20 > SMA60 > SMA120. 120행 미만이면 False다.
- `breakout`: 오늘 close > MA60이고, 직전 10행 안에 close ≤ MA60인 날이 있었다. MA60은 ema에 따라 고른 쪽이다.
- `breakdown`: breakout의 반대다.
- `momentum = close(t−21) / close(t−252) − 1`. 253행 미만이면 NaN이다.
- `value60`: 최근 60행 거래대금 평균이다. 백테스트에서 유동성 거르기에 쓴다.
- `n_days`: as_of까지의 유효 거래일 수다.
- 창이 차지 않은 값(행 수 < n)은 NaN이다.

- [ ] **Step 1: 실패하는 테스트 작성** (`pd.bdate_range`로 만든 합성 일봉)
  - `test_gap_and_slope_on_linear_prices`: close = 100 + i(300행)
    - `gap20 == pytest.approx(close/mean(last20)-1)`
    - `slope60 > 0`
    - `ema is False`(거래량 일정)
  - `test_volume_surge_switches_to_ema`: 마지막 20행 거래량 2배
    - `ema is True`
    - `gap20 == approx(close/ewm20-1)`이고 SMA 기준 값과 다르다.
  - `test_momentum_12_1`: 253행, close[-22]=120, close[-253]=100이면 `momentum == approx(0.2)`
  - `test_short_history_has_no_momentum`: 200행이면 `momentum` NaN, `gap60`은 값이 있다.
  - `test_breakout_and_breakdown`
    - 250행 동안 하락하다가 마지막 3행에 MA60 위로 급등: `breakout True`, `breakdown False`
    - 반대 경우는 그 반대다.
  - `test_aligned`: 단조 증가 300행이면 `aligned True`, 단조 감소면 False다.
  - `test_zero_volume_rows_skipped`
    - 300행 가운데 마지막 직전 30행이 거래량 0이고 같은 종가다.
    - 결과 `n_days == 270`이다.
    - `gap20`은 거래량 > 0인 행만으로 계산한 값과 같다.
  - `test_only_requested_dates`
    - `dates`에 거래일 둘과 휴일 하나를 넘기면 거래일 두 행만 나온다.
    - 휴일 다음 날을 거래일로 바꿔 주지 않는다.
  - `test_price_values_spark_wrapper(spark)`
    - 두 종목 Spark DataFrame을 넣으면 `PRICE_OUT` 열로 종목당 한 행이 나온다.
    - `as_of`는 date 형이다.

- [ ] **Step 2: 실패 확인**: `docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 pytest tests/test_recommend_score.py -q` → ImportError

- [ ] **Step 3: `price_signals`·`price_values` 구현**: pandas `rolling`·`ewm`을 쓴다. 모듈 docstring에 risk_score.py처럼 실행 명령과 gold 경로를 적는다.

- [ ] **Step 4: 통과 확인**: 같은 명령 → 전부 PASS

- [ ] **Step 5: 커밋**: `feat(model): 추천 점수 가격 신호(추세·모멘텀·EMA 전환) 추가`

---

### Task 2: 실적 값 (TTM 차이 ÷ 매출, 영업이익률, 공시 지연)

**Files:**
- Modify: `pipelines/spark/recommend_score.py`
- Test: `pipelines/spark/tests/test_recommend_score.py`

**Interfaces:**
- Consumes: silver `financial_q`. 열은 `market, symbol, period_end, revenue, op_income, …`이다.
- Produces: `ttm(fin: DataFrame) -> DataFrame`
  - 분기 행마다 `market, symbol, period_end, op_ttm, rev_ttm, op_ttm_prev`를 낸다.
  - TTM은 그 분기와 앞 3개 분기의 합이다. 4개가 다 있고, 첫·넷째 분기 끝 차이가 `fundamentals.TTM_SPAN_DAYS`(260~290일) 안이어야 한다.
  - `op_ttm_prev`는 끝 날짜가 `fundamentals.YOY_DAYS`(350~380일) 앞선 분기 행의 `op_ttm`이다.
- Produces: `earnings_values(ttm_df: DataFrame, dates: list[str], lag_days: int = 0) -> DataFrame`
  - 출력 열: `market, symbol, as_of, growth, margin`
  - 날짜 d마다 `period_end + lag_days ≤ d`이고 `period_end ≥ d − STALE_MONTHS`(risk_score의 18개월)인 가장 최근 분기를 쓴다.
  - `growth = (op_ttm − op_ttm_prev) / rev_ttm`, `margin = op_ttm / rev_ttm`. `rev_ttm ≤ 0`이면 둘 다 null이다.
- 상수: `BACKTEST_LAG_DAYS = 90`(설계 6.7 근거 주석)

- [ ] **Step 1: 실패하는 테스트 작성** (8개 분기 합성 재무)
  - `test_growth_and_margin`: 분기 영업이익 앞 4개 5씩, 뒤 4개 10씩, 매출 100씩이면 `growth == approx((40-20)/400)`, `margin == approx(0.1)`이다.
  - `test_prior_loss_still_counts`: 앞 4개 −5씩이면 `growth == approx((40+20)/400)`이다. 증가율과 달리 비우지 않는다.
  - `test_nonpositive_revenue_is_null`: 매출 합 0이면 둘 다 None이다.
  - `test_gap_in_quarters_is_not_ttm`: 최근 4개 가운데 한 분기가 빠져 1년에 걸치면 `growth`·`margin` None이다.
  - `test_lag_hides_unfiled_quarter`
    - 마지막 분기 끝이 2025-12-31, d=2026-02-15, lag 90이면 2025-09-30 분기 기준 값이다.
    - lag 0이면 2025-12-31 분기 기준 값이다.
  - `test_stale_financials_dropped`: 마지막 분기가 d보다 19개월 전이면 행이 없다.

- [ ] **Step 2: 실패 확인**: 같은 명령 → 새 테스트 FAIL

- [ ] **Step 3: 구현**: Spark 창 함수로 짠다(`fundamentals.financial_values`와 같은 crossJoin(dates) 방식). `TTM_SPAN_DAYS`·`YOY_DAYS`·`STALE_MONTHS`는 import해서 다시 정의하지 않는다.

- [ ] **Step 4: 통과 확인** → PASS

- [ ] **Step 5: 커밋**: `feat(model): 추천 점수 실적 값(TTM 차이·이익률·공시 지연) 추가`

---

### Task 3: 사분위수 표준점수

**Files:**
- Modify: `pipelines/spark/recommend_score.py`
- Test: `pipelines/spark/tests/test_recommend_score.py`

**Interfaces:**
- Produces: `robust_score(x: pd.Series, method: str = "iqr") -> pd.Series` (0~100, NaN 유지)
  - `"iqr"`: 설계 6.2의 네 단계를 따른다. IQR이 0이면 그 열만 `"rank"`로 대신한다(설계 8절, 정훈의 판단).
  - `"rank"`: 평균 순위 백분위 `(rank−1)/(n−1)×100`이다. 값이 하나면 50이다. 백테스트 비교용이다.
- Produces: `SUB_COLS = ["gap20","gap60","slope60","momentum","growth","margin"]`

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_median_scores_50`: `robust_score(pd.Series([1,2,3,4,5]))[2] == approx(50)`
  - `test_outlier_clipped`
    - `[1,2,3,4,1000]`의 1000점이 Q3 + 1.5×IQR 위치의 점수와 같다. 그 점수는 `norm.cdf((q3+1.5*iqr-med)/iqr)*100`이다.
    - 1000을 2000으로 바꿔도 점수가 같다.
  - `test_iqr_zero_falls_back_to_rank`: `[0,0,0,0,0,1]` → 예외 없이 마지막이 100, 나머지가 같은 값이다.
  - `test_nan_kept`: NaN 위치는 NaN이고 다른 값의 점수에 영향이 없다(NaN을 뺀 계열과 같다).
  - `test_rank_method`: `robust_score(pd.Series([10,20,30]),"rank").tolist() == [0,50,100]`

- [ ] **Step 2: 실패 확인** → FAIL

- [ ] **Step 3: 구현**: `scipy.stats.norm.cdf`를 쓴다. 분위수는 `Series.quantile`(linear)로 구한다.

- [ ] **Step 4: 통과 확인** → PASS

- [ ] **Step 5: 커밋**: `feat(model): 추천 점수 사분위수 표준점수 추가`

---

### Task 4: 조립, 상황 키, 잡 main

**Files:**
- Modify: `pipelines/spark/recommend_score.py`
- Test: `pipelines/spark/tests/test_recommend_score.py`

**Interfaces:**
- Consumes:
  - Task 1의 `price_values`, Task 2의 `ttm`·`earnings_values`, Task 3의 `robust_score`·`SUB_COLS`
  - `features.MIN_TRADING_DAYS`, `features.market_as_of`
- Produces: `build(instrument, prices, fin, dates: list[str], lag_days: int = 0, method: str = "iqr") -> DataFrame`
  - 대상은 ETF가 아니고 `n_days ≥ MIN_TRADING_DAYS`인 종목이다.
  - `groupBy("market","as_of").applyInPandas`로 `SUB_COLS`를 각각 `robust_score`한다. 표준화 모집단은 그 시장·날짜의 대상 종목 전부다.
  - 갈래 점수:
    - `s_trend` = s_gap20·s_gap60·s_slope60 평균(있는 것만)
    - `s_momentum` = s_momentum
    - `s_earnings` = s_growth·s_margin 평균(있는 것만)
  - `total`: 있는 갈래의 균등 평균이다. `s_trend`나 `s_momentum` 가운데 하나라도 없으면 null이다. 실적만 없으면 두 갈래 평균이다(금융업 등 영업이익이 없는 회사 때문).
  - `situations`: 쉼표로 이은 문자열이고, 없으면 null이다. 순서는 아래 목록 순서다.
    - `ma_aligned` = aligned
    - `ma_breakout` = breakout이고 ema 아님
    - `ma_breakout_volume` = breakout이고 ema
    - `ma_breakdown` = breakdown
    - `momentum_12_1_high` = s_momentum ≥ 80
    - `earnings_growth` = growth > 0이고 s_growth ≥ 70
  - 출력 열 `OUT_COLS`
    - 기본 열: `market, symbol, as_of, total, s_trend, s_momentum, s_earnings, ema, situations, method`
    - 백테스트 전용 열: `value60, growth`. main은 쓰기 전에 `OUT_COLS`만 고른다.
  - `METHOD = "rec3@1"`
- Produces: `main()`
  - 인자: `--market`, `--as-of`. 기본 as_of는 `market_as_of(prices)`다.
  - 일봉은 `as_of − 550일`부터만 읽는다. 252거래일 모멘텀 창과 여유를 더한 값이고, 주석에 이유를 남긴다.
  - `{GOLD}/recommend_score/as_of=…/market=…`에 overwrite한다.
  - 로그 줄: `recommend_score market= as_of= rows= total= ema= situations=` (각 개수)

- [ ] **Step 1: 실패하는 테스트 작성** (종목 6개 내외, 300거래일 합성 데이터)
  - `test_etf_and_short_history_excluded`: ETF 하나, 40거래일 종목 하나가 결과에 없다.
  - `test_total_is_equal_mean`: 세 갈래가 다 있는 종목의 `total == approx(mean(s_trend,s_momentum,s_earnings))`
  - `test_total_without_earnings`: 재무가 없는 종목은 `total == approx(mean(s_trend,s_momentum))`
  - `test_total_without_momentum`: 200거래일 종목은 `s_momentum` None, `total` None이고 `s_trend`는 값이 있다.
  - `test_situations_keys`
    - 급등 종목(거래량 2배 + MA60 돌파): `situations`에 `ma_breakout_volume`이 있고 `ma_breakout`은 없다.
    - 키에 `buy`·`sell`이 들어가지 않는다.
  - `test_same_function_for_many_dates`: `dates` 두 개를 넣으면 종목당 두 행이고, 날짜마다 따로 표준화된다(한 날짜만 넣은 결과와 같다).

- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: `build`·`main` 구현**
- [ ] **Step 4: 통과 확인**: `pytest tests/test_recommend_score.py tests/test_risk_score.py tests/test_fundamentals.py -q` → PASS(기존 테스트 회귀 없음)
- [ ] **Step 5: 커밋**: `feat(model): 추천 점수 배치 잡과 상황 키 추가`

---

### Task 5: 서비스 DB 모델과 적재

**Files:**
- Modify: `backend/market/models.py` (Fundamentals 다음에 추가)
- Create: `backend/market/migrations/0007_recommend_score.py` (`makemigrations market -n recommend_score`로 만든다)
- Modify: `pipelines/spark/load_service_db.py`
- Test: `backend/market/tests.py`, `pipelines/spark/tests/test_load_risk_score.py`(같은 `_merge_as_of`를 쓰는지만 확인하고, 새 테스트는 필요할 때만)

**Interfaces:**
- Produces `RecommendScore`
  - 필드:
    - `instrument` FK(PROTECT, db_index=False)
    - `as_of` Date
    - `total`·`s_trend`·`s_momentum`·`s_earnings` Float(null)
    - `ema` Boolean(db_default=False)
    - `situations` CharField(200, null). 쉼표 구분이고, API가 나눈다.
    - `method` CharField(30)
  - `db_table="batch_recommend_score"`, UniqueConstraint(instrument, as_of) 이름 `uq_recommend_score_instrument_as_of`
- Produces:
  - `RECOMMEND_SCORE_COLS = ["total","s_trend","s_momentum","s_earnings","ema","situations","method"]`
  - 로더 `recommend_score(spark, market, full, as_of)` → `_load_as_of(spark, "recommend_score", RECOMMEND_SCORE_COLS, market, as_of)`
  - `LOADERS`에 등록한다. `LOAD_ORDER`에는 넣지 않고, fundamentals 주석 옆에 곁가지라고 한 줄 적는다.

- [ ] **Step 1: 실패하는 테스트 작성**: `backend/market/tests.py`에 `test_recommend_score_unique_per_day`를 추가한다. 같은 instrument·as_of 두 번째 create가 `IntegrityError`를 낸다.
- [ ] **Step 2: 실패 확인**: `docker compose -f infra/docker-compose.yml --env-file .env exec backend python manage.py test market -v1` → 모델 없음 FAIL
- [ ] **Step 3: 모델·마이그레이션·로더 구현**
- [ ] **Step 4: 통과 확인**
  - 같은 명령 → PASS
  - `python manage.py makemigrations --check --dry-run` → "No changes detected"
- [ ] **Step 5: 커밋**
  - `feat(backend): 추천 점수 서비스 DB 모델 추가`
  - `feat(model): 추천 점수 서비스 DB 적재 추가` (로더는 따로 커밋)

---

### Task 6: DAG 곁가지

**Files:**
- Modify: `pipelines/dags/daily_kr.py`, `daily_us.py`, `bootstrap.py`
- Test: `pipelines/dags/tests/test_daily.py`, `test_bootstrap.py`

**Interfaces:**
- 태스크
  - `recommend_score`: `spark_submit("recommend_score.py", "--market", m)`. bootstrap은 `--market` 없이 부른다.
  - `load_recommend_score`: `spark_submit("load_service_db.py", "--market", m, "--table", "recommend_score")`
- 의존
  - `jobs[-1] >> recommend_score`
  - `[load, recommend_score] >> load_recommend_score`
  - fundamentals와 같은 모양이다. 추천 점수는 부가 기능이라 실패해도 위험 점수 적재를 막지 않는다는 주석을 단다.

- [ ] **Step 1: 테스트 수정**
  - `test_daily.py`
    - `REC_SIDE = {"recommend_score": {"risk_score"}, "load_recommend_score": {"load_service_db", "recommend_score"}}`를 `SIDE` 두 시장에 합친다.
    - 곁가지 하류 허용 집합을 `{"load_fundamentals", "load_recommend_score"}`로 바꾼다.
    - `load_recommend_score.bash_command`가 `--table recommend_score`로 끝나는지 확인한다.
  - `test_bootstrap.py`: 같은 두 upstream을 assert하고, `--market` 없는 job 목록에 `recommend_score`를 더한다.
- [ ] **Step 2: 실패 확인**: `docker exec -w /opt/project/pipelines/dags jmc-airflow-scheduler-1 pytest tests -q` → FAIL
- [ ] **Step 3: DAG 세 개 수정**
- [ ] **Step 4: 통과 확인** → 같은 명령 PASS
- [ ] **Step 5: 커밋**: `feat(model): 추천 점수 배치를 일일·부트스트랩 DAG 곁가지로 연결`

---

### Task 7: 실제 데이터로 한 번 돌려 보기 (코드 변경 없음, 결과만 기록)

- [ ] **Step 1**: `docker exec jmc-airflow-scheduler-1 spark-submit --master spark://spark-master:7077 /opt/project/pipelines/spark/recommend_score.py`
  - 기대: 시장마다 로그 한 줄이 나온다.
  - `rows`는 대략 kr 2,000~2,600, us 4,000~5,500(ETF 제외 보통주)이다.
  - `total`은 rows의 90% 이상이다.
- [ ] **Step 2**: `... load_service_db.py --table recommend_score`
  - 기대: 시장마다 `upserted ≈ staged`, `unmatched` 0에 가깝다.
- [ ] **Step 3**: psql로 분포를 본다.
  - 실행: `SELECT b.market, percentile_cont(ARRAY[0.1,0.5,0.9]) WITHIN GROUP (ORDER BY total) FROM batch_recommend_score r JOIN batch_instrument b ON b.id=r.instrument_id GROUP BY 1`
  - 기대: 중앙값 40~60이고, 0이나 100 한쪽에 몰리지 않는다.
  - 상위 10개 종목 이름을 훑어보고, 레버리지 ETF나 거래정지 종목이 없는지 확인한다.
- [ ] **Step 4**: 결과 숫자를 카드 진행 메모에 한 줄로 남긴다. 이상하면 superpowers:systematic-debugging으로 넘어간다.

---

### Task 8: 발표용 백테스트

**Files:**
- Create: `model/recommend_backtest/backtest.py`, `model/recommend_backtest/test_backtest.py`, `model/recommend_backtest/RESULT.md`
- `out/`는 커밋하지 않는다. 기존 model 실험과 같다. `.gitignore`를 확인한다.

**Interfaces:**
- Consumes: `recommend_score.build(..., lag_days=BACKTEST_LAG_DAYS, method=…)`. `sys.path`에 `pipelines/spark`를 넣는다(`model/branch_corr/analyze.py`와 같은 방식).
- Produces: `month_ends(dates: list[date], first: str, last_needed_after: int) -> list[str]`
  - 2017-01부터 각 달의 마지막 유효 거래일을 낸다.
  - 뒤에 60거래일이 남지 않은 달은 뺀다.
- Produces: `forward(prices_pdf: pd.DataFrame, dates) -> pd.DataFrame`
  - 종목별 pandas 함수다.
  - 출력 열 `fwd_ret60`: 60번째 유효 거래일 종가 ÷ 기준일 종가 − 1
  - 출력 열 `fwd_mdd60`: 기준일 종가에서 시작한 누적 고점 대비 최대 낙폭(양수)
- Produces: `summarize(samples: pd.DataFrame) -> pd.DataFrame`
  - 시장·방법(iqr/rank)마다 다음을 낸다.
    - 상위 20%(그날 `total` 상위 20%) 평균 `fwd_ret60`·`fwd_mdd60`
    - 모집단 평균
    - 차이
    - 상위 20%가 모집단 평균을 이긴 달의 비율
  - 모집단은 그날 `value60` 백분위 50 이상이다(설계 6.7).
- main 동작
  - spark-submit으로 두 시장, 두 방법의 표본을 만든다.
  - 결과를 `out/samples_{market}_{method}.csv`와 `out/summary.csv`로 쓴다.
  - 실행 명령은 docstring에 둔다(`model/branch_corr`와 같은 형식).

- [ ] **Step 1: 실패하는 테스트 작성** (Spark 없이 pandas만)
  - `test_month_ends_drop_tail`: 2017-01~2017-06 영업일, 꼬리 60일 요구 → 마지막 3개월은 빠진다.
  - `test_forward_return_and_drawdown`
    - 종가 [100, 90, 120, 60번째 110] 패턴이면 `fwd_ret60 == approx(0.1)`이다.
    - `fwd_mdd60 == approx(0.1)`이다(100→90).
  - `test_summarize_top20_vs_all`
    - 날짜 하나, 종목 10개, total=0..9, fwd_ret60=total/100, value60 전부 같음
    - 상위 20% 평균 0.085, 모집단 0.045, 이긴 달 비율 1.0
  - `test_illiquid_excluded_from_population`: value60 하위 절반의 수익률을 크게 해도 요약이 바뀌지 않는다.
- [ ] **Step 2: 실패 확인**: `docker exec -w /opt/project/model/recommend_backtest jmc-airflow-scheduler-1 pytest test_backtest.py -q` → FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 실제 실행**
  - 명령: docstring의 spark-submit 명령을 쓴다. 몇십 분 걸릴 수 있어 백그라운드로 돌린다.
  - 기대: `out/summary.csv`에 시장 2 × 방법 2 = 4행이 나온다.
- [ ] **Step 6: `RESULT.md` 작성** (`model/dilution/RESULT.md` 형식)
  - 질문, 방법(기간·모집단·재무 지연 90일·생존 편향), 표, 해석
  - 표준점수 vs 순위 백분위 가운데 무엇을 쓸지 결론
  - 발표에 쓸 한 문장
  - 결과가 나쁘면 설계 6.7대로 '비중은 그대로, 한계로 밝힘'을 적는다.
- [ ] **Step 7: 커밋**: `feat(model): 추천 점수 월별 백테스트와 결과 추가`

---

### Task 9: 명세서와 설계 문서

**Files:**
- Modify: `docs/spec.md`, `docs/superpowers/specs/2026-12-04-recommendation-score-design.md`

- [ ] **Step 1**: `docs/spec.md`에 `### 3.9 추천 점수` 절을 새로 만든다. 3.8 뒤에 두고, 절 번호는 바꾸지 않는다.
  - 내용: 목적, 대상, 세 갈래 정의(Global Constraints 값 그대로), 표준점수, 총점 규칙, 상황 키 목록, 재무 지연(서비스 0 / 백테스트 90일), 백테스트 결과 한 줄과 `model/recommend_backtest/RESULT.md` 링크
- [ ] **Step 2**: 같은 파일의 2.4 DAG 표, 2.5 Spark 잡 표, 4.2 데이터 모델 표에 `recommend_score`와 `batch_recommend_score` 행을 더한다.
- [ ] **Step 3**: 설계 문서 8절에 '1번 덩어리에서 정한 것(정훈의 판단)' 목록을 더한다.
  - 추세 갈래 = gap20·gap60·slope60 세 값의 평균이다. 정배열·돌파는 점수가 아니라 상황 키다.
  - EMA 기준 1.5배
  - TTM 사용
  - IQR 0 → 순위 백분위
  - 총점 규칙(추세·모멘텀 필수)
  - 상황 키 기준값
  - `situations`를 쉼표 문자열로 저장
  - 구현이 설계와 달라진 곳이 있으면 해당 절도 고친다.
- [ ] **Step 4**: 커밋: `docs(docs): 명세서에 추천 점수 절 추가`

---

## 범위 밖 (이 계획에서 하지 않음)

- 추천용 위험 점수, 후보 표 10개 자르기 제거, 주 화면 카드·API: 2번 덩어리(JMC-51)
- 공포·탐욕 지수와 갈래 비중: 3번 덩어리
