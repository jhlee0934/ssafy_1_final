# 시장 심리 지수 Implementation Plan (JMC-58)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국내·미국 시장 심리(공포·탐욕) 지수를 매일 계산해 서비스 DB에 쌓고 `GET /api/market/sentiment`로 내보내며, (선택) 추천 점수 갈래 비중을 그 값으로 조정한다.

**Architecture:** 새 Spark 잡 `market_sentiment.py`가 silver 일봉에서 날짜별 시장 폭(신고가·신저가, 상승·하락 거래대금)을 Spark로 모으고, 드라이버에서 pandas로 지표·1년 백분위·지수를 계산해 `gold/market_sentiment/market={m}`에 전 기간을 덮어쓴다. `load_service_db --table market_sentiment`가 `batch_market_sentiment`에 전체 병합한다(`fx_daily`와 같은 방식, 시장당 수천 행). 일일 DAG에서는 `silver` 뒤 곁가지로 돈다. 갈래 비중 조정은 배치가 아니라 Django 요청 때 `market/recommend.py`에서 한다. 그러면 추천 배치가 지수 잡에 묶이지 않는다.

**Tech Stack:** PySpark, pandas, Django REST Framework, Airflow, PostgreSQL

**Spec:** `docs/superpowers/specs/2026-12-04-recommendation-score-design.md` 6.5(지수·비중), 9절 4번(비중 조정은 선택), 10절(VKOSPI). 명세서 `docs/spec.md` 2.4·2.5·3.9·4.2·4.3

## Global Constraints

- 데이터는 이미 모은 공식 출처만 쓴다: FRED(`SP500`, `VIXCLS`, `BAMLH0A0HYM2`, `DGS10`), ECOS(`kospi`, `ktb10y`), silver `price_daily`. 새 수집은 없다. 풋/콜 비율과 feargreed.co.kr은 쓰지 않는다.
- VKOSPI는 없으므로 국내 변동성 지표는 KOSPI 20일 실현 변동성으로 대신한다. 국내 하이일드 지표는 없다.
- 지표마다 **최근 1년(252거래일) 백분위**로 0~100. 백분위 식은 명세서 3.2와 같은 `(최소 순위 − 1) ÷ (N − 1) × 100`이고, 창 안의 값끼리 비교한다.
- 구간(CNN과 같은 다섯 단계): 극단적 공포 0~25, 공포 25~45, 중립 45~55, 탐욕 55~75, 극단적 탐욕 75~100.
- 비중 F는 최근 5일 평균. F < 50: t = (50 − F)/50 → 추세 1, 모멘텀 1 − 0.5t, 실적 1 + t. F > 50: t = (F − 50)/50 → 추세 1 − 0.5t, 모멘텀 1, 실적 1 + t.
- 화면 문구는 매수·매도 신호를 내지 않는다. API는 구간 **키**만 내고 한글 이름은 프론트 `copy.js`(6단계)가 붙인다.
- 테스트 실행: Spark·DAG 테스트는 `docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 pytest tests/<파일> -q`(DAG는 `-w /opt/project/pipelines/dags`), Django는 `docker compose -f infra/docker-compose.yml --env-file .env exec backend python manage.py test market -v1`. 컨테이너가 없으면 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch up -d`.

## 내가 정한 것 (설계에 없어 이 계획서가 정함, 리뷰에서 고칠 수 있음)

| 항목 | 정한 값 | 이유 |
|---|---|---|
| 날짜 축 | 그 시장 일봉에서 거래가 있는 보통주가 있는 날 | 지표 셋이 일봉에서 나온다. 거시 계열은 그날 이하 가장 최근 값(7일 안)을 쓴다 |
| 52주 신고가·신저가 | 종가가 그 종목의 직전 252 유효 거래일(오늘 포함) 최대·최소와 같으면 신고가·신저가. 값 = (신고가 수 − 신저가 수) ÷ 252일 이력이 있는 오늘 거래 종목 수 | CNN의 net new highs를 시장 크기에 무관하게 |
| 상승·하락 거래대금 | 종목마다 오늘 종가와 직전 유효 거래일 종가를 비교해 거래대금(`value`)을 상승·하락으로 나누고, 시장 합을 20거래일 합으로 묶어 (상승 − 하락) ÷ (상승 + 하락) | 주식 수는 종목마다 단위가 달라 거래대금으로. 하루치는 출렁임이 커서 안전자산 지표와 같은 20일로 묶는다 |
| 변동성 | 미국 VIX ÷ VIX 50일 평균 − 1. 국내는 KOSPI 일간 로그수익률 20일 표준편차 × √252를 같은 식으로. 높을수록 공포라 점수를 뒤집는다(100 − 백분위) | 설계 6.5 |
| 하이일드 | 스프레드 수준. 높을수록 공포라 뒤집는다 | CNN은 투자등급과의 차이를 쓰지만 FRED에 있는 계열은 이것 하나다 |
| 채권 수익률 | 10년 금리로 근사: 20일 채권 수익률 = y(t−20)/100 × 20/252 − 8 × (y(t) − y(t−20))/100. 지표 = 지수 20일 수익률 − 채권 20일 수익률 | 금리만 있고 채권 가격이 없다. 8은 10년물 수정 듀레이션 근사 |
| 백분위 창 | 252행, 최소 126행. 그보다 짧으면 그 지표 점수를 비운다 | 이력 초반을 비우되 반년이면 쓴다 |
| 지수 F(`score`) | 그날 값이 있는 지표 점수의 평균. 지표가 3개 미만이면 비운다 | 원천 하나가 늦어도 지수가 끊기지 않게 |
| `score_5d` | `score`의 5행 평균, 5행이 다 있어야 한다 | 설계 6.5 |
| 구간 경계 | [0,25) extreme_fear, [25,45) fear, [45,55) neutral, [55,75) greed, [75,100] extreme_greed. `score_5d`로 정한다 | 화면의 구간과 비중이 같은 값을 보게 |
| `method` | `sent@1` | 다른 배치처럼 바뀌면 올린다 |
| 비중 조정 위치 | Django 요청 때. DB의 `total`은 균등 그대로 두고 응답의 `total`을 다시 계산한다 | 추천 배치가 지수 잡 실패에 묶이지 않는다. 지수가 없으면 균등 |
| bootstrap DAG | 붙이지 않는다 | 일일 잡이 매번 전 기간을 다시 계산하므로 다음 회차에 채워진다 |

## Review Focus

1. **거시 계열이 며칠 늦게 들어오는 날**(FRED 휴일, ECOS 지연): 7일 안의 마지막 값을 쓰고, 그보다 오래되면 그 지표만 비운 채 지수가 나와야 한다 → Task 1 `test_macro_stale_drops_indicator_only`
2. **국내에는 하이일드가 없음**: `s_junk`가 늘 null이고 지수는 나머지 다섯으로 나와야 한다 → Task 1 `test_kr_has_no_junk`
3. **거래정지(거래량 0) 행**: 신고가·상승 비교에서 빠져야 한다. 같은 종가가 이어져 신고가로 잡히면 안 된다 → Task 1 `test_breadth_skips_zero_volume`
4. **한 시장만 지수가 있음**: API가 503을 내지 않고 없는 시장만 `null`로 내야 한다 → Task 3 `test_one_market_missing`
5. **지수가 아직 없을 때 추천 응답**: 비중이 모두 1이고 `total`이 DB 값과 같아야 한다 → Task 4 `test_no_sentiment_equal_weights`

---

### Task 1: 지수 계산 함수

**Files:**
- Create: `pipelines/spark/market_sentiment.py`
- Test: `pipelines/spark/tests/test_market_sentiment.py`

**Interfaces:**
- Produces:
  - `SERIES: dict[str, dict[str, str | None]]` = `{"us": {"index": "SP500", "vol": "VIXCLS", "junk": "BAMLH0A0HYM2", "bond": "DGS10"}, "kr": {"index": "kospi", "vol": None, "junk": None, "bond": "ktb10y"}}`
  - `INDICATORS = ["momentum", "strength", "breadth", "volatility", "junk", "safe_haven"]`. 출력 열은 `s_<지표>`
  - `OUT_COLS = ["market", "date", "score", "score_5d", "s_momentum", "s_strength", "s_breadth", "s_volatility", "s_junk", "s_safe_haven", "method"]`, `METHOD = "sent@1"`
  - `breadth_daily(prices: DataFrame, instrument: DataFrame) -> DataFrame`: Spark. ETF가 아닌 종목의 유효 거래일(`volume > 0`, `close` 있음)만으로 날짜마다 `date, n_active, n_high, n_low, up_value, down_value`
  - `rolling_pct(x: pd.Series, window: int = 252, min_periods: int = 126) -> pd.Series`: 0~100, 결측은 결측
  - `sentiment(breadth: pd.DataFrame, macro: pd.DataFrame, market: str) -> pd.DataFrame`: `breadth`는 위 열, `macro`는 silver `macro_daily` 형태(`series, date, value`). 반환은 `OUT_COLS`, 날짜 오름차순, `score`가 있는 행만

- [ ] **Step 1: 실패하는 테스트 작성** (`test_market_sentiment.py`. pandas 함수는 Spark 없이, `breadth_daily`만 `spark` 픽스처)
  - `test_rolling_pct_matches_spec_formula`: `x = pd.Series(range(300), dtype=float)` → `rolling_pct(x).iloc[-1] == 100.0`, `x[::-1]`이면 `0.0`, 처음 125행은 NaN, 126번째(인덱스 125)는 값이 있다. 동점: 창이 `[1, 2, 2]`(window=3, min_periods=3)이면 마지막 값 `(2 − 1)/(3 − 1) × 100 == 50.0`
  - `test_breadth_counts_highs_lows_and_value`: 종목 A는 260일 동안 오르기만 하고 B는 내리기만 하는 일봉, 거래대금 각 100 → 마지막 날 `n_active == 2, n_high == 1, n_low == 1, up_value == 100, down_value == 100`. 252일이 안 된 날은 `n_active`에 넣지 않는다
  - `test_breadth_skips_zero_volume`: A가 마지막 날 `volume = 0`(종가는 전날과 같음) → 그날 A는 `n_active`·`n_high`·`up_value`·`down_value` 어디에도 없다
  - `test_breadth_excludes_etf`: `is_etf = True` 종목은 세지 않는다
  - `test_sentiment_greed_when_everything_rises`: 400일 동안 지수·종목이 꾸준히 오르고 VIX·스프레드가 내리고 금리는 그대로인 합성 `us` 입력 → 마지막 행 `score > 75`, 모든 `s_*`가 50보다 크다. 거꾸로 만든 입력은 `score < 25`
  - `test_inverted_indicators`: 다른 입력은 그대로 두고 VIX만 계속 오르게 하면 마지막 `s_volatility == 0.0`
  - `test_kr_has_no_junk`: `kr` 입력(kospi·ktb10y만) → `s_junk`가 모두 NaN, 마지막 `score`는 다른 다섯 `s_*`의 평균
  - `test_macro_stale_drops_indicator_only`: VIX 계열이 마지막 10일 비어 있으면 그 10일의 `s_volatility`는 NaN이고 `score`는 있다(마지막 7일 안에 값이 없는 날부터)
  - `test_score_needs_three_indicators`: 일봉 지표만 있고 거시 계열이 모두 없으면(지표 2개) 행이 없다
  - `test_score_5d_is_five_row_mean`: 마지막 `score_5d == score.tail(5).mean()`, `score`가 있는 첫 4행의 `score_5d`는 NaN
  - `test_safe_haven_bond_return`: 금리가 20일 동안 3.0 → 4.0으로 오르고 지수가 그대로면 지표 원값 = `0 − (0.03 × 20/252 − 8 × 0.01)`. 원값을 확인할 수 있게 `_safe_haven(index: pd.Series, yld: pd.Series) -> pd.Series`를 따로 두고 시험한다

- [ ] **Step 2: 실패 확인**: `docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 pytest tests/test_market_sentiment.py -q` → ImportError

- [ ] **Step 3: 구현**
  - `breadth_daily`: 종목 창 `Window.partitionBy("symbol").orderBy("date")`에서 `rowsBetween(-251, 0)`의 `max/min(close)`·`count`, `lag(close)`. `count == 252`인 행만 `n_active`·신고가·신저가에 넣고, 상승·하락은 `lag`가 있는 모든 유효 행. 날짜별로 `groupBy("date")` 집계
  - `sentiment`: 날짜 축은 `breadth.date`. 거시 계열은 `pd.merge_asof(direction="backward", tolerance=pd.Timedelta("7D"))`로 붙인다. 원값을 만든 뒤(설계 6.5와 '내가 정한 것' 표), `rolling_pct`로 점수를 내고 `volatility`·`junk`는 `100 − 점수`. 그 시장에 없는 계열(`None`)은 지표를 NaN으로
  - 모듈 독스트링에 실행법과 출력 경로를 적는다. 근거 주석은 '내가 정한 것' 표의 이유를 한 줄씩(듀레이션 8, 거래대금 20일, 7일 허용)

- [ ] **Step 4: 통과 확인**: Step 2 명령 → PASS

- [ ] **Step 5: 커밋**: `git add pipelines/spark/market_sentiment.py pipelines/spark/tests/test_market_sentiment.py && git commit -m "feat(model): 시장 심리 지수 계산 함수 추가"`

### Task 2: 배치 실행·서비스 DB 적재·DAG 연결

**Files:**
- Modify: `pipelines/spark/market_sentiment.py` (`main` 추가)
- Modify: `backend/market/models.py`, Create: `backend/market/migrations/0008_market_sentiment.py`
- Modify: `pipelines/spark/load_service_db.py`
- Modify: `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py`, `pipelines/dags/tests/test_daily.py`
- Modify: `docs/spec.md` 2.4(`daily_kr` 곁가지 문장), 2.5(잡 표에 한 줄, `load_service_db` 설명에 `market_sentiment`), 4.2(배치 표에 한 줄)

**Interfaces:**
- Consumes: Task 1의 `breadth_daily`, `sentiment`, `OUT_COLS`
- Produces:
  - gold `{GOLD}/market_sentiment/market={market}/` (전 기간, 매번 덮어쓴다)
  - 모델 `MarketSentiment`(`db_table = "batch_market_sentiment"`): `market` CharField(2), `date` DateField, `score`·`score_5d`·`s_momentum`·`s_strength`·`s_breadth`·`s_volatility`·`s_junk`·`s_safe_haven` FloatField(null=True), `method` CharField(30). `UniqueConstraint(fields=["market", "date"], name="uq_market_sentiment_market_date")`
  - 로더 `market_sentiment(spark, market, full, as_of)`, `LOADERS`에 등록하되 `LOAD_ORDER`에는 넣지 않는다(`--table`로만)

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_daily.py`: 두 DAG의 곁가지 표에 `"market_sentiment": {"silver"}`, `"load_market_sentiment": {"market_sentiment"}`를 더하고 `SIDE_LOADS`에 `load_market_sentiment`를 더한다
  - Django `backend/market/test_sentiment.py`의 `test_unique_market_date`: 같은 `(market, date)` 두 행 → `IntegrityError`

- [ ] **Step 2: 실패 확인**: DAG 테스트(`pytest tests -q`)와 Django 테스트 → FAIL

- [ ] **Step 3: 구현**
  - `main()`: `--market`, `--as-of`(주면 일봉·거시를 그날 이하로 자른다). silver `price_daily`·`instrument`·`macro_daily`(`market={m}`, `SERIES[m]`의 계열만)를 읽어 `breadth_daily(...).toPandas()` → `sentiment(...)` → `spark.createDataFrame(...).write.mode("overwrite")`. 0행이면 쓰지 않고 `skipped`를 출력한다(`recommend_score.main`과 같다). `common`은 main 안에서 import한다
  - 모델과 `makemigrations market`
  - 로더: gold `market={m}`이 없으면 `skipped: no gold`. 있으면 `stg_market_sentiment_{m}`에 쓰고 `INSERT … ON CONFLICT (market, date) DO UPDATE`로 전체 병합한 뒤 stg를 지운다(`fx_daily`와 같은 이유: 수천 행이라 매번 전체를 병합하고 원천 정정도 따라간다)
  - DAG: 두 파일에 `market_sentiment = BashOperator(task_id="market_sentiment", bash_command=spark_submit("market_sentiment.py", "--market", m))`, `load_market_sentiment`(`load_service_db.py --market m --table market_sentiment`), `silver >> market_sentiment >> load_market_sentiment`. 주석: 부가 기능이라 곁가지, `batch_instrument`와 조인하지 않아 `load_service_db`를 기다리지 않는다
  - 명세서 2.4·2.5·4.2 문장(위 Files)

- [ ] **Step 4: 통과 확인**: DAG·Django 테스트 PASS. Task 1 테스트도 다시 PASS

- [ ] **Step 5: 실데이터 실행**:
  - `docker compose -f infra/docker-compose.yml --env-file .env exec backend python manage.py migrate market`
  - `docker exec jmc-airflow-scheduler-1 spark-submit --master spark://spark-master:7077 /opt/project/pipelines/spark/market_sentiment.py` → 시장마다 `rows=` 출력
  - `docker exec jmc-airflow-scheduler-1 spark-submit --master spark://spark-master:7077 --jars $JDBC_JAR /opt/project/pipelines/spark/load_service_db.py --table market_sentiment` → `upserted=`
  - psql로 `SELECT market, max(date), count(*) FROM batch_market_sentiment GROUP BY 1` → 두 시장 최신 거래일. 최근 값이 상식에 맞는지(급락일 근처가 공포 구간인지) 한두 날을 눈으로 확인하고, 결과를 카드 진행 메모에 적는다

- [ ] **Step 6: 커밋**: 배치·모델·로더·DAG·명세서를 한 커밋으로. `feat(model): 시장 심리 지수 배치와 서비스 DB 적재 추가`

### Task 3: 지수 API와 명세서

**Files:**
- Modify: `backend/market/views.py` (`market_sentiment` 뷰), `backend/config/urls.py`
- Test: `backend/market/test_sentiment.py`
- Modify: `docs/spec.md` 새 절 **3.10 시장 심리 지수**(계산·지표 표·'내가 정한 것'의 값·구간 경계·생존 편향 한계: 시장 폭 지표는 현재 상장 종목만 센다), 4.3 표에 한 줄과 응답 예시

**Interfaces:**
- Consumes: Task 2의 `MarketSentiment`
- Produces:
  - `ZONES = [(25, "extreme_fear"), (45, "fear"), (55, "neutral"), (75, "greed")]`, 나머지는 `"extreme_greed"`. `zone(score_5d: float | None) -> str | None`. 다른 응답이 같은 값을 쓰도록 `backend/market/sentiment.py`에 둔다
  - `latest_sentiment() -> dict[str, MarketSentiment]`: 시장마다 가장 최근 `date`의 행(`backend/market/sentiment.py`)
  - `GET /api/market/sentiment` (로그인 없이):
    ```json
    {"kr": {"date": "2026-12-04", "score": 38.2, "score_5d": 41.0, "zone": "fear",
            "indicators": [{"key": "momentum", "score": 20.0}, {"key": "strength", "score": 35.5},
                           {"key": "breadth", "score": 44.1}, {"key": "volatility", "score": 30.0},
                           {"key": "junk", "score": null}, {"key": "safe_haven", "score": 61.2}],
            "method": "sent@1"},
     "us": {...}}
    ```
    시장에 행이 없으면 그 시장은 `null`, 둘 다 없으면 503 `{"detail": ...}`

- [ ] **Step 1: 실패하는 테스트 작성** (`test_sentiment.py`)
  - `test_zone_boundaries`: `zone(24.9) == "extreme_fear"`, `zone(25) == "fear"`, `zone(45) == "neutral"`, `zone(55) == "greed"`, `zone(75) == "extreme_greed"`, `zone(None) is None`
  - `test_latest_per_market`: kr 두 날짜, us 한 날짜 → 각 시장의 최신 행만 나오고 `indicators` 순서가 `INDICATORS`와 같다
  - `test_one_market_missing`: kr만 있으면 200, `us is None`
  - `test_no_rows_503`
  - `test_anonymous_allowed`

- [ ] **Step 2: 실패 확인**: Django 테스트 → FAIL

- [ ] **Step 3: 구현**: `market/sentiment.py`(`zone`, `latest_sentiment`, `payload(ms) -> dict`)와 뷰, URL `path("api/market/sentiment", market_views.market_sentiment)`는 `re_path(r"^api/", ...)`보다 앞에 둔다. 명세서 3.10·4.3

- [ ] **Step 4: 통과 확인**: `python manage.py test market -v1` 전체 PASS. 실데이터로 `curl -s localhost:8000/api/market/sentiment`이 두 시장 값을 내는지 본다

- [ ] **Step 5: 커밋**: `feat(backend): 시장 심리 지수 API 추가`

### Task 4 (선택): 추천 점수 갈래 비중 조정

시간이 남으면 한다(설계 9절 4번). 안 하면 카드의 해당 완료 조건을 '후속'으로 옮긴다.

**Files:**
- Modify: `backend/market/recommend.py`, `backend/market/views.py`(`instrument_list`·`instrument_detail`), `backend/risk/candidates.py`
- Test: `backend/market/test_recommend.py`
- Modify: `docs/spec.md` 3.9 '총점' 문단의 "아직 붙이지 않았다" 문장, 4.3 `recommend` 예시에 `weight`

**Interfaces:**
- Consumes: Task 3의 `latest_sentiment()`
- Produces:
  - `branch_weights(f: float | None) -> dict[str, float]`: 키 `trend`·`momentum`·`earnings`. `None`이면 모두 1.0
  - `current_weights() -> dict[str, dict[str, float]]`: 시장 → 비중(`latest_sentiment()`의 `score_5d`). 요청마다 한 번 부른다
  - `payload(rs: RecommendScore, weights: dict[str, float] | None = None) -> dict`: `branches[]`에 `weight`를 더하고, `total`을 다시 계산한다: 추세·모멘텀이 없으면 `None`, 실적이 없으면 50으로 두고 `Σ w·s ÷ Σ w`. 호출하는 곳은 `current_weights()[market]`를 넘긴다

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_branch_weights_anchor_points`: `branch_weights(0) == {"trend": 1, "momentum": 0.5, "earnings": 2}`, `(50)`이면 모두 1, `(100) == {"trend": 0.5, "momentum": 1, "earnings": 2}`, `(75) == {"trend": 0.75, "momentum": 1, "earnings": 1.5}`
  - `test_no_sentiment_equal_weights`: 지수 행이 없으면 `payload(rs, current_weights().get("kr"))["total"] == rs.total`(배치의 균등 총점과 같다)
  - `test_weighted_total`: `s_trend=80, s_momentum=60, s_earnings=None`, F=0 → `(1·80 + 0.5·60 + 2·50) / 3.5`
  - `test_curation_order_uses_weighted_total`: 지수가 극단적 공포일 때 실적 점수가 높은 후보가 균등이면 뒤지던 후보를 앞선다(`ranked_candidates` 순서)

- [ ] **Step 2: 실패 확인** → FAIL

- [ ] **Step 3: 구현**: 위 Interfaces. 세 호출처에서 `current_weights()`를 한 번 읽어 넘긴다. 명세서 3.9·4.3

- [ ] **Step 4: 통과 확인**: `python manage.py test market risk -v1` 전체 PASS

- [ ] **Step 5: 커밋**: `feat(backend): 시장 심리 지수로 추천 점수 갈래 비중 조정 추가`
