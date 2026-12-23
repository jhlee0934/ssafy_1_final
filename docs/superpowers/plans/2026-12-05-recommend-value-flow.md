# 추천 점수 가치 갈래·수급 지표 실험 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task (CLAUDE.md: 서브에이전트 실행 스킬은 쓰지 않는다). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 가치 갈래를 더한 네 갈래 추천 점수를 JMC-55와 같은 조건으로 백테스트해 채택 여부를 판정하고, 국내 KIS 수급 API의 과거 범위를 확인해 맞는 방식으로 수집한다.

**Architecture:** 가치 실험은 `model/recommend_value/`에 두고 서비스 함수(`recommend_score.build`, `fundamentals.anchors`·`market_caps`, `recommend_score.robust_score`, `backtest.month_ends`·`forward`·`summarize`)를 가져다 쓴다. 서비스 코드는 바꾸지 않는다. 수급은 `kis.py`에 TR 함수 둘을 더해 실측한 뒤, 결과에 따라 `pipelines/collect/kis_flow.py`와 `daily_kr` DAG 연결까지 한다.

**Tech Stack:** PySpark 3.5(`applyInPandas`), pandas, scipy, requests(KIS), Airflow 2.10, pytest(airflow-scheduler 컨테이너)

**Spec:** `docs/superpowers/specs/2026-12-05-recommend-value-flow-design.md`

## Global Constraints

- 백테스트 조건: 2017-01~2026-08 매월 마지막 거래일(`FIRST_MONTH = "2017-01"`, `HORIZON = 60`), 상위 `TOP = 0.2`, 모집단 거래대금 백분위 ≥ `LIQUID_PCT = 50`, 재무 지연 `recommend_score.BACKTEST_LAG_DAYS`(90).
- 점수 방법은 iqr만(`robust_score(·, "iqr")`). 갈래는 균등 평균, 결측 s_earnings·s_value는 총점에서만 50.
- 업종 최소 종목 수는 `fundamentals.MIN_PEERS`(5), TTM 조건은 `fundamentals.TTM_SPAN_DAYS`(260~290일), 재무 신선도 `risk_score.STALE_MONTHS`(18).
- 판정 전에는 `pipelines/spark/` 아래 서비스 코드를 바꾸지 않는다.
- KIS는 시세 조회 TR만 부른다(`FHPST04830000`, `FHKST01010900`). 주문 API 금지. 키 값을 출력하지 않는다.
- 화면·문서 문장에 '저평가·고평가·싸다·매수·매도'를 쓰지 않는다.
- 테스트 실행: `docker compose -f infra/docker-compose.yml --env-file .env --profile batch exec -T -w /opt/project/<폴더> airflow-scheduler pytest <대상> -q` (아래에서 `dc exec -w <폴더>`로 줄여 쓴다).
- 커밋: `<타입>(<영역>): <한글 요약>` + `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- **적자·자본잠식 종목**: ep·bm이 음수로 남아 가장 낮은 점수 쪽에 놓여야 한다(비우면 안 된다). → Task 2 `test_value_values_keep_negative`.
- **같은 발행사 클래스주**(GOOG·GOOGL): 업종 중앙값을 구할 때 한 번만 센다. → Task 2 `test_sector_median_counts_issuer_once`.
- **업종 종목 5개 미만·업종 없음**: 시장 중앙값으로 빠진다. → Task 2 `test_small_sector_falls_back_to_market`.
- **공시 지연**: 기준일로부터 90일 안에 끝난 분기는 쓰지 않는다. → Task 2 `test_lagged_fin_skips_recent_quarter`.
- **세 갈래 재현**: 실험의 rec3 결과가 JMC-55 RESULT.md 값(국내 +0.78%p, 미국 +0.75%p)과 다르면 원인을 찾기 전에 판정하지 않는다. → Task 4 Step 2.

---

### Task 1: 수급 API 실측

**Files:**
- Modify: `pipelines/collect/kis.py` (끝에 함수 둘 추가)
- Create: `model/recommend_value/RESULT.md` (수급 절만 먼저)

**Interfaces:**
- Produces: `kis.kr_short_sale(code: str, start: str, end: str) -> list[dict]`, `kis.kr_investor(code: str) -> list[dict]` (응답의 일별 배열). 요청 파라미터는 KIS 공식 API 포털 스펙대로 채운다.

- [ ] **Step 1:** KIS 공식 API 포털(apiportal.koreainvestment.com)에서 두 TR의 요청 파라미터, 응답 필드, 날짜 인자 유무를 확인해 RESULT.md 수급 절에 표로 적는다.
- [ ] **Step 2:** `kis.py`에 두 함수를 더한다. 기존 `kr_daily`처럼 docstring에 '한 번에 최대 n일'을 적는다.
- [ ] **Step 3:** 실측. `cd pipelines/collect && ../../.venv/Scripts/python -c "import kis; ..."`로 005930을 호출한다. 공매도는 시작일을 2017-01-02, 2020-01-02, 1년 전으로 바꿔 가며 가장 이른 날짜를 찾고, 투자자는 반환 일수를 잰다. 호출 10회 평균 시간을 잰다.
  Expected: 두 API의 가장 이른 날짜와 1회 반환 일수, 호출 시간이 숫자로 나온다.
- [ ] **Step 4:** RESULT.md 수급 절에 실측값과 판정을 적는다: "2017년부터 가능 → 실험" 또는 "짧음 → 매일 쌓기(Task 5)". 전 종목 1회 수집 예상 시간도 적는다.
- [ ] **Step 5:** 커밋 `feat(collect): KIS 공매도·투자자별 매매 조회 함수 추가`
- [ ] **Step 6: 분기점.** 두 API가 모두 2017년부터 주면 Task 5 대신 '수급 백필 + 실험' 계획을 추가로 쓴다(사용자에게 알린다). 아니면 Task 2로 간다.

### Task 2: 가치 값과 점수 함수

**Files:**
- Create: `model/recommend_value/value.py`
- Create: `model/recommend_value/conftest.py` (`pipelines/spark/tests/conftest.py`의 `spark` 픽스처와 같은 설정, `sys.path`에 `pipelines/spark`와 `model/recommend_backtest` 추가, `HDFS_URL` 기본값)
- Test: `model/recommend_value/test_value.py`

**Interfaces:**
- Consumes: `fundamentals.TTM_SPAN_DAYS`, `fundamentals.MIN_PEERS`, `risk_score.STALE_MONTHS`, `recommend_score.robust_score`, `recommend_score.MISSING_EARNINGS`
- Produces:
  - `lagged_fin(fin: DataFrame, dates: list[str], lag_days: int) -> DataFrame` — 열 `market, symbol, as_of, ni_ttm, equity`. `period_end + lag_days ≤ as_of`인 분기만 보고, TTM은 최근 4분기(넷 다 값, 첫째·넷째 차이 `TTM_SPAN_DAYS`), 최근 분기가 `STALE_MONTHS` 안일 때만. equity는 최근 분기 값.
  - `value_values(caps: DataFrame, fin_vals: DataFrame) -> DataFrame` — 열 `market, symbol, as_of, ep, bm`. `ep = ni_ttm / issuer_cap`, `bm = equity / issuer_cap`. issuer_cap ≤ 0 또는 결측이면 비운다. 분자 부호는 그대로 둔다. (`caps`의 `date` 열은 `as_of`로 맞춰 조인한다.)
  - `score_value(pdf: pd.DataFrame) -> pd.Series` — 한 시장·한 날짜 묶음(열 `symbol, issuer, sector, ep, bm`)에서 `s_value`(0~100) 반환. 원값마다 업종 중앙값(발행사당 한 표, 값 있는 발행사 ≥ `MIN_PEERS`일 때) 또는 시장 중앙값을 빼고 `robust_score(·, "iqr")`, ep·bm 점수의 있는 것만 평균.
  - `total4(pdf: pd.DataFrame) -> pd.Series` — 열 `s_trend, s_momentum, s_earnings, s_value`에서 균등 평균. s_earnings·s_value 결측은 `MISSING_EARNINGS`(50), s_trend·s_momentum 결측이면 NaN.

- [ ] **Step 1: 실패하는 테스트 작성** (`test_value.py`)

```python
def test_lagged_fin_skips_recent_quarter(spark):
    # 분기 끝 2020-03-31·06-30·09-30·12-31, 기준일 2021-02-15, 지연 90 → 12-31 분기는 아직 못 쓴다
    # 2019-12-31~2020-09-30 넷으로 TTM이 잡혀야 한다(fixture에 2019-12-31 포함)
    out = lagged_fin(fin_df, ["2021-02-15"], 90).collect()[0]
    assert out.ni_ttm == 10 + 20 + 30 + 40   # 2019Q4..2020Q3 값
    assert out.equity == equity_2020q3

def test_value_values_keep_negative(spark):
    # ni_ttm = -50, equity = -10, issuer_cap = 1000
    r = value_values(caps_df, fin_vals_df).collect()[0]
    assert r.ep == pytest.approx(-0.05)
    assert r.bm == pytest.approx(-0.01)

def test_value_values_blank_on_missing_cap(spark):
    assert value_values(caps_no_issuer_cap, fin_vals_df).collect()[0].ep is None

def test_sector_median_counts_issuer_once():
    # 업종 A: 발행사 5개, 그중 하나가 클래스주 2개(같은 ep). 중앙값은 발행사 5개 기준
    s = score_value(pdf_with_class_shares)
    assert s["GOOG"] == s["GOOGL"]
    assert s.loc[median_issuer_symbol] == pytest.approx(50, abs=1e-6)

def test_small_sector_falls_back_to_market():
    # 업종 B는 3종목 → 시장 중앙값을 뺀다. 업종 B의 시장 중앙값 종목이 50점
    s = score_value(pdf_small_sector)
    assert s.loc[market_median_symbol] == pytest.approx(50, abs=1e-6)

def test_total4_missing_fill_and_require_price():
    df = pd.DataFrame({"s_trend": [60, None], "s_momentum": [80, 70], "s_earnings": [None, 50], "s_value": [20, 50]})
    t = total4(df)
    assert t[0] == pytest.approx((60 + 80 + 50 + 20) / 4)
    assert pd.isna(t[1])
```

- [ ] **Step 2:** `dc exec -w /opt/project/model/recommend_value pytest test_value.py -q` → FAIL(`value` 모듈 없음)
- [ ] **Step 3:** `value.py`에 위 네 함수를 구현한다. 모듈 docstring에 설계 문서 6.1을 가리키고, `ep`가 적자를 비우지 않는 이유를 주석 한 줄로 남긴다.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `feat(model): 추천 점수 가치 갈래 값·점수 함수 추가`

### Task 3: 실험 실행 스크립트

**Files:**
- Create: `model/recommend_value/experiment.py`
- Test: `model/recommend_value/test_value.py` (요약 함수 테스트 추가)

**Interfaces:**
- Consumes: Task 2의 네 함수, `recommend_score.build(inst, prices, fin, dates, lag_days, "iqr")`의 `s_trend, s_momentum, s_earnings, total, value60`, `fundamentals.anchors(shares, prices, market)`·`market_caps(anchors, prices, instrument, dates)`, `backtest.month_ends`·`forward`·`summarize`·`FWD_SCHEMA`
- Produces:
  - CLI: `spark-submit experiment.py [--market kr]`, `python experiment.py --summary`
  - `out/samples_{market}.csv` — 열 `market, symbol, as_of, value60, fwd_ret60, fwd_mdd60, total, total4, s_value, s_momentum`
  - `report(samples: pd.DataFrame) -> dict[str, pd.DataFrame]` — 키 `overall`(시장 × rec3/rec4, `summarize` 열), `periods`(시장 × 방법 × `2017-2021`/`2022-2026`), `corr`(시장별 같은 날 s_value·s_momentum 스피어만 상관의 월 평균). rec3는 `total`, rec4는 `total4`를 `summarize`의 `total` 자리에 넣어 `method` 열로 구분한다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_report_splits_methods_and_periods():
    # 2019-01-31, 2023-01-31 두 달, 종목 10개. rec4에서만 상위 20%의 수익률이 높게 만든 표본
    r = report(samples)
    o = r["overall"].set_index("method")
    assert set(o.index) == {"rec3", "rec4"}
    assert o.loc["rec4", "diff_ret"] > o.loc["rec3", "diff_ret"]
    assert set(r["periods"]["period"]) == {"2017-2021", "2022-2026"}
    assert r["corr"].iloc[0]["corr"] == pytest.approx(-1.0)   # fixture에서 s_value = 100 − s_momentum
```

- [ ] **Step 2:** `dc exec -w /opt/project/model/recommend_value pytest test_value.py -q` → FAIL(`report` 없음)
- [ ] **Step 3:** `experiment.py` 구현. `main`은 `backtest.main` 구조를 따른다: `cloudpickle.register_pickle_by_value`로 `recommend_score`와 `value`를 등록, 시장마다 silver `price_daily`·`instrument`·`financial_q`·`share_count`를 읽고, `rs.build(..., BACKTEST_LAG_DAYS, "iqr")`·`lagged_fin`·`market_caps`→`value_values`를 조인한 뒤 `groupBy("market","as_of").applyInPandas`로 `score_value`·`total4`를 붙이고, `forward`와 조인해 CSV로 쓴다. `instrument`의 `sector`, `coalesce(issuer_id, symbol)`를 `issuer`로 넘긴다. `--summary`는 CSV만 읽어 `report`를 출력하고 `out/report_*.csv`로 쓴다.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `feat(model): 가치 갈래 네 갈래 백테스트 실행 스크립트 추가`

### Task 4: 실험 실행과 판정

**Files:**
- Modify: `model/recommend_value/RESULT.md` (가치 절)

- [ ] **Step 1:** 실행. `dc exec -w /opt/project/model/recommend_value airflow-scheduler spark-submit --master spark://spark-master:7077 experiment.py` (백그라운드, 로그는 `out/run.log`).
  Expected: 시장마다 `months=116` 줄과 rows 수 출력.
- [ ] **Step 2: 재현 확인.** `report`의 rec3 `diff_ret`이 국내 0.0078, 미국 0.0075(±0.0001)인지 본다. 다르면 멈추고 원인(모집단·조인 누락)을 찾는다.
- [ ] **Step 3:** RESULT.md 가치 절을 JMC-55 RESULT.md 틀(질문·방법·결과·해석·한계·발표 문장)로 쓴다. 결과 표에 설계 4절 기준 셋을 행으로 두고 각각 충족/미충족을 적는다. 한계에 2017~2019 국내 시가총액 추정(설계 3절)을 넣고, 필요하면 2020년 이후만 본 표를 덧붙인다. 금융업 비중 변화(설계 9절)를 한 줄 적는다.
- [ ] **Step 4:** 커밋 `docs(model): 가치 갈래 백테스트 결과 추가`
- [ ] **Step 5:** 결과를 사용자에게 보고하고, 정훈과 상의할 요약(기준 충족 여부, 제안)을 노션 카드 진행 메모에 남긴다.

### Task 5: 수급 백필·매일 갱신 수집 (Task 1 판정: 2017년부터 가능, 12/05 개정)

**Files:**
- Create: `pipelines/collect/kis_flow.py`
- Test: `pipelines/collect/tests/test_kis_flow.py`
- Modify: `pipelines/dags/daily_kr.py` (곁가지 태스크 `kis_flow`, `kis_update` 뒤)
- Modify: `pipelines/collect/README.md`(출력 표), `pipelines/collect/CLAUDE.md`(실행 줄·TR 목록·이어받기 기준), 명세서 2장 수집 표

**Interfaces:**
- Consumes: `kis.kr_short_sale(code, start, end)`(최대 100행), `kis.kr_investor_daily(code, day)`(기준일부터 과거 30행), `common.raw_dir("kr", "kis_flow")`, `common.RateLimiter`, 국내 유니버스(`company_info.csv`의 `corp_cls` Y·K)
- Produces:
  - `data/raw/kr/kis_flow/short_sale/{code}.csv.gz` — 열 `date, ssts_cntg_qty, ssts_vol_rlim, ssts_tr_pbmn, ssts_tr_pbmn_rlim, acml_vol, acml_tr_pbmn`
  - `data/raw/kr/kis_flow/investor/{code}.csv.gz` — 열 `date, frgn_ntby_qty, orgn_ntby_qty, prsn_ntby_qty, frgn_ntby_tr_pbmn, orgn_ntby_tr_pbmn, prsn_ntby_tr_pbmn, acml_tr_pbmn`
  - `merge(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame` — 날짜로 합치고 겹치면 new를 남긴다, 날짜 오름차순
  - CLI: `kis_flow.py backfill` (파일 없는 종목만 2016-12-01부터, 이어받기), `kis_flow.py update` (종목별 마지막 날짜 10거래일 전부터 다시 받아 merge)

- [ ] **Step 1: 실패하는 테스트 작성** (`test_kis_flow.py`)

```python
def test_merge_appends_and_new_wins_on_overlap():
    old = frame(["2026-12-01", "2026-12-02", "2026-12-03"], [1, 2, 3])
    new = frame(["2026-12-03", "2026-12-04"], [30, 4])
    out = merge(old, new)
    assert out["date"].tolist() == ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert out["value"].tolist() == [1, 2, 30, 4]

def test_merge_empty_old_takes_new():
    assert merge(frame([], []), frame(["2026-12-04"], [4]))["value"].tolist() == [4]

def test_short_windows_cover_range_in_100_day_chunks():
    # 백필 창은 140 달력일(100거래일 안쪽)씩 끊고 끝이 end를 넘지 않는다
    w = short_windows("2016-12-01", "2017-12-31")
    assert w[0][0] == "20161201" and w[-1][1] == "20171231"
    assert all((pd.Timestamp(b) - pd.Timestamp(a)).days < 140 for a, b in w)
```

- [ ] **Step 2:** `dc exec -w /opt/project/pipelines/collect airflow-scheduler pytest tests/test_kis_flow.py -q` → FAIL
- [ ] **Step 3:** `kis_flow.py` 구현. `kis_prices.py`처럼 스레드 풀 + `RateLimiter`, 실패 종목은 `_failed.csv`, `_meta.json`에 실행일·종목 수. 투자자는 기준일을 받은 행의 가장 이른 날짜 하루 전으로 옮기며 2016-12-01 이전이 나올 때까지 반복한다. update가 10거래일을 다시 받는 이유(장 종료 뒤 확정·정정 대비)를 주석으로 남긴다.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 백필 실행(백그라운드, 약 20시간 예상): `cd pipelines/collect && ../../.venv/Scripts/python kis_flow.py backfill >> ../../data/raw/kis_flow.log 2>&1`. `kis_prices.py`와 동시에 돌리지 않는다. Expected: 2,658종목 × 2파일, `_failed.csv` 비었거나 소수. 실제 걸린 시간을 CLAUDE.md에 적는다.
- [ ] **Step 6:** `daily_kr.py`에 `BashOperator(task_id="kis_flow", bash_command=collect("kis_flow.py", "update"))`를 `kis_update` 뒤 곁가지로 둔다(`kr_fsc`와 같은 방식, 실패해도 일봉 반영을 막지 않게). `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q` → PASS
- [ ] **Step 7:** README·CLAUDE.md·명세서 2장 수정
- [ ] **Step 8:** 커밋 `feat(collect): KIS 국내 수급 백필·일별 갱신 수집과 daily_kr 연결 추가`

### Task 5b: 수급 갈래 실험 (백필이 끝난 뒤)

**Files:**
- Create: `model/recommend_value/flow.py`
- Modify: `model/recommend_value/experiment.py` (`--flow` 옵션), `model/recommend_value/test_value.py`, `RESULT.md` 수급 실험 절

**Interfaces:**
- Consumes: Task 5 raw 파일(로컬 `data/raw/kr/kis_flow/`, Spark 없이 pandas로 읽는다), Task 3의 `out/samples_kr.csv`(s_* 열과 이후 수익률)
- Produces: `flow_values(investor: pd.DataFrame, short: pd.DataFrame, dates: list[str]) -> pd.DataFrame` — 열 `symbol, as_of, net_buy20, short_chg20`.
  - `net_buy20` = 기준일까지 20거래일 (외국인 + 기관계 순매수 대금 합, 백만 원 × 1e6) ÷ 같은 20일 `acml_tr_pbmn` 합
  - `short_chg20` = 최근 20거래일 `ssts_vol_rlim` 평균 − 그 앞 60거래일 평균. 20일 중 값이 10일 미만이면 비운다
  - `s_flow` = net_buy20 점수와 (−short_chg20) 점수 평균(`robust_score` iqr, 국내·같은 날)

- [ ] **Step 1: 실패하는 테스트**: `test_flow_values_units_and_window`(순매수 대금 백만 원 단위를 원으로 맞춰 net_buy20 = 0.1이 나오는 표본), `test_short_chg20_blank_when_sparse`(20일 중 9일만 값 → NaN)
- [ ] **Step 2:** `dc exec -w /opt/project/model/recommend_value airflow-scheduler pytest test_value.py -q` → FAIL
- [ ] **Step 3:** `flow.py` 구현, `experiment.py --flow`가 `out/samples_kr.csv`에 s_flow를 붙여 rec3·rec4·rec4+flow(다섯 갈래)·rec3+flow를 `report`로 비교
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 실행 후 RESULT.md 수급 실험 절: 설계 4절과 같은 기준 셋(국내만)을 표로, 공매도 금지 기간(2020-03-16~2021-05-02, 2023-11-06~2025-03-30)을 뺀 결과를 함께
- [ ] **Step 6:** 커밋 `feat(model): 국내 수급 갈래 백테스트 추가`

### Task 6: 상의와 반영 준비

- [ ] **Step 1:** RESULT.md(가치·수급)를 근거로 정훈과 상의할 내용을 정리해 사용자에게 보여 준다: 가치 채택 여부(기준 충족 표), 채택 시 상황 키 후보 `value_sector_low`, 수급 상황 키 후보, silver·배치 연결을 별도 카드로 뺄지.
- [ ] **Step 2:** 합의 결과를 노션 세션 로그(결정)에 남긴다. 반영(설계 6.3: `recommend_score.py`, 명세서 3.9, 추천 설계 비목표·6.2·6.4)이 정해지면 이 계획서에 Task 7로 추가해 이어서 한다. 기각이면 추천 설계 문서 9절 아래에 결과 한 줄과 RESULT.md 경로를 남긴다.
