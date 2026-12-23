# 2단계 위험 점수·DAG 연결 (B 담당분) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 종목 위험 점수 다섯 갈래와 총점·등급을 시장별로 매겨 `batch_risk_score`에 싣고, 피처·예측·점수 잡을 `bootstrap`·`daily_kr`·`daily_us` DAG에 잇는다(이정훈 담당 카드 JMC-37, 38).

**Architecture:** `risk_score.py`는 갈래별 원값을 만드는 순수 함수와 백분위·총점을 매기는 순수 함수로 나눠 로컬 Spark로 시험하고, `main`만 silver·gold를 읽고 쓴다. 적재는 `load_service_db.py`의 기존 구조에 `risk_score` 함수를 더한다. DAG는 A가 만든 잡을 `spark_submit`으로 부르는 태스크만 더한다.

**Tech Stack:** PySpark 3.5.4, PostgreSQL 16, Airflow 2.10.5, pytest

**Spec:** `docs/superpowers/specs/2026-12-01-batch-forecast-score-design.md` (설계), `docs/spec.md` 2.4·2.5·3.2·4.2 (명세서), A 담당분 계획 `docs/superpowers/plans/2026-12-01-batch-forecast-score-a.md`(B가 기대는 인터페이스)

**범위:** 설계 문서 6절의 B1·B2만 다룬다. A1·A2(강지환)는 A 계획서에 있다. 태스크 하나가 카드·브랜치·MR 하나다.

## Global Constraints

- 종목 식별은 `(market, symbol)`, `market`은 `kr`/`us`. 일별 `date`는 그 시장의 거래일.
- 위험 점수 `method = "pct5@1"`.
- 백분위 = `(최소 순위 − 1) ÷ (N − 1) × 100`, 같은 시장 안에서. 등급: 0~20 → 1, 20~40 → 2, 40~60 → 3, 60~80 → 4, 80~100 → 5, 경계값은 위 등급(20.0 → 2, 100 → 5).
- `gold/vol_forecast`의 열 `market, symbol, as_of, sigma_ann, method`는 A와의 약속이다. 읽기만 하고, 바꿔야 하면 지환 님과 먼저 정한다.
- 화면 문구나 판정을 만들지 않는다. 숫자와 플래그만 쓴다.
- `pipelines/collect/`는 고치지 않는다. `common.py`와 `load_service_db.py`의 `main`·시그니처는 A1이 바꾼 것을 그대로 쓴다.
- Spark는 `batch_*` 표를 `overwrite`로 쓰지 않는다. `stg_*`에만 `overwrite`.
- 배치 표 정의를 바꾸지 않는다. 바꿔야 하면 명세서 4.2와 마이그레이션을 같은 MR에서 고치고 지환 님에게 알린다.
- 작업 흐름: 태스크를 시작할 때 `notion-task-link`로 카드를 연결하고 `develop`에서 카드의 브랜치를 딴다. 커밋은 `<타입>(<영역>): <한글 요약>`. MR 전에 `self-review`, 푸시는 `CLAUDE.md`의 MR 푸시 옵션(대상 `develop`), 직후 `notion-task-finish`(리뷰).
- `dc` = 저장소 루트에서 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch`.
- 테스트: Spark `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`, DAG `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`

## 태스크 순서

| 순서 | 태스크 | 선행 |
| --- | --- | --- |
| 1 | Task 1 (B1, JMC-37) 위험 점수와 `risk_score` 적재 | A1(JMC-35). A2와는 동시에 진행하고 먼저 병합해도 된다 |
| 2 | Task 2 (B2, JMC-38) DAG 연결 | A2(JMC-36), Task 1 |

JMC-34(상장주식수)와는 의존이 없다.

## Review Focus

1. **`as_of` 뒤의 자료**: 미국 일봉 끝의 자리표시 행(거래량 0), `as_of` 뒤에 낸 공시, `as_of` 뒤 분기 재무가 점수에 섞이지 않는다 → Task 1 `test_rows_after_as_of_are_ignored`, `test_event_counts_window_and_type`, `test_financial_uses_latest_quarter_up_to_as_of`.
2. **거래대금 0·거래정지 종목**: 최근 60일 거래대금이 0인 종목은 유동성 갈래에서 빠지지 않고 가장 위험한 쪽이다 → Task 1 `test_zero_value_liquidity_is_lowest_not_null`.
3. **동점과 자본 0 이하 여럿**: 같은 값은 같은 점수, 이벤트 0건은 0점, 자본 0 이하 종목은 여럿이어도 모두 100점이고 다른 종목의 `N`에 든다 → Task 1 `test_pct_formula_and_ties`, `test_event_zero_is_zero_score`, `test_equity_nonpositive_is_100_and_counted_in_n`.
4. **갈래가 빠진 종목**: ETF·재무 없는 주식·`vol_forecast` 없음은 있는 갈래만으로 총점, `insufficient`는 점수가 모두 비고 `N`에서 빠진다, 유니버스 밖 일봉은 결과와 `N`에 없다 → Task 1 해당 테스트.
5. **같은 날 다시 돌리기**: 점수 잡과 적재를 두 번 돌려도 행이 늘지 않고, 30일 지난 `as_of`만 그 시장에서 지워진다 → Task 1 Step 10. DAG 순서는 Task 2 Step 1의 테스트가 맡는다.

## File Structure

| 파일 | 맡는 일 | 태스크 |
| --- | --- | --- |
| `pipelines/spark/risk_score.py` | 갈래 원값, 백분위·총점·등급, `gold/risk_score` | 1 |
| `pipelines/spark/load_service_db.py` | `risk_score` 로더 | 1 |
| `pipelines/spark/tests/test_risk_score.py` | 계산 시험 | 1 |
| `pipelines/dags/bootstrap.py`, `daily_kr.py`, `daily_us.py` | 태스크 연결 | 2 |
| `pipelines/dags/tests/test_bootstrap.py`, `test_daily.py` | 순서 시험 | 2 |
| `docs/spec.md` 2.4·3.2 | 설계 9절의 명세서 수정 | 1, 2 |

---

### Task 1: 위험 점수와 `risk_score` 적재 (B1, JMC-37, `feature/model-risk-score`)

> **12/01 구현 뒤 변경(사용자 결정):** 실제 데이터에서 주식의 62~79%가 이벤트 0건이라 0점에 몰려 2등급이 최빈이었다. 그래서 ① 이벤트 갈래를 총점에서 빼고 `s_event`를 비운다(검증 뒤 페널티 항으로 넣는 일은 백로그 카드), ② 총점은 변동·하락·유동성·재무 네 갈래 평균, ③ 연속 영업적자 분기 수만 동점에 평균 순위, ④ ETF 재무는 계속 비운다, ⑤ `method = "pct4@1"`. 아래 본문의 `event_counts`·이벤트 시험·`pct5@1`은 이 변경 전 내용이다. 지운 `event_counts` 코드는 JMC-39 카드에 옮겨 두었다(MR은 squash 병합이라 브랜치 커밋이 남지 않는다).

**시작 전 상태 (12/01 확인):** A1(JMC-35)은 `develop`에 병합됐다(`be4cd4d`). 아래 Consumes의 이름·열은 `origin/develop` 코드에서 확인한 것이다. A2(JMC-36)는 아직이라 `gold/vol_forecast`가 없고, 이 태스크는 그 상태로 끝까지 돈다. 시작할 때 `notion-task-link`로 JMC-37을 연결하고 `develop`에서 `feature/model-risk-score`를 딴다.

**Files:**
- Create: `pipelines/spark/risk_score.py`
- Modify: `pipelines/spark/load_service_db.py` (`risk_score` 함수, `LOADERS`·`LOAD_ORDER`)
- Test: `pipelines/spark/tests/test_risk_score.py`
- Modify: `docs/spec.md` 3.2

**Interfaces:**
- Consumes:
  - `common`: `GOLD`, `SILVER`, `get_spark(app)`. `silver.MARKETS`. `features.market_as_of(prices) -> str`, `features.MIN_TRADING_DAYS`(= 60. `insufficient` 기준으로 그대로 import해 피처와 같은 값을 쓴다)
  - `load_service_db`: `_gold_as_of(spark, table, market, as_of) -> str | None`, `_stage(df, stg)`, `pg_connect()`, `LOADERS`, `LOAD_ORDER`, 로더 시그니처 `(spark, market, full, as_of)`
  - A2(없어도 된다): `{GOLD}/vol_forecast/as_of={as_of}/market={m}/`, 열 `market, symbol, as_of, sigma_ann, method`
  - silver 열: `instrument`(`market, symbol, sector, is_etf`. ETF의 `sector`는 null, 금융업은 두 시장 모두 `'금융'` — `pipelines/collect/sector_map.csv`), `price_daily`(`market, symbol, date, close, volume, value`), `financial_q`(`market, symbol, period_end, op_income, liabilities, equity`), `event`(`market, symbol, filed_at, event_type, source_id`)
- Produces (`risk_score.py`):
  - `price_values(prices: DataFrame, as_of: str) -> DataFrame`: `market, symbol, n_days, drawdown, liquidity`
  - `financial_values(fin: DataFrame, as_of: str) -> DataFrame`: `market, symbol, debt_ratio, equity_nonpos, loss_quarters`
  - `event_counts(events: DataFrame, as_of: str) -> DataFrame`: `market, symbol, dilution_365`
  - `pct(raw: Column, *groups: str) -> Column`: 백분위 0~100. `raw`가 null이면 null이고 `N`에 들지 않는다. `N = 1`이면 0
  - `grade_of(total: Column) -> Column`: 1~5, `total`이 null이면 null
  - `score(instrument, price_vals, fin_vals, event_cnt, vol: DataFrame | None, as_of: str) -> DataFrame`: 열은 `OUT_COLS`
  - `OUT_COLS = ["market", "symbol", "as_of", "total", "grade", "s_vol", "s_drawdown", "s_liquidity", "s_financial", "s_event", "new_listing", "insufficient", "method"]`, `METHOD = "pct5@1"`
  - gold 경로 `{GOLD}/risk_score/as_of={as_of}/market={m}/`
  - `load_service_db.risk_score(spark, market, full, as_of) -> None`

- [ ] **Step 1: 원값 함수의 실패하는 테스트 작성** (`tests/test_risk_score.py`)

시험 입력은 손으로 만든 몇 행짜리 DataFrame이다. `as_of = "2026-11-30"`.

```python
def test_drawdown_of_known_series(spark):
    # 종가 100 → 120 → 60 → 90: drawdown == 0.5
def test_drawdown_uses_last_252_rows(spark):
    # 첫 행 종가 200, 나머지 299행 100: 전체로는 0.5지만 최근 252행만 보므로 drawdown == 0.0
def test_rows_after_as_of_are_ignored(spark):
    # 100, 100 다음에 as_of+1일 자리표시 행(종가 50, volume 0): drawdown == 0.0, n_days == 2
def test_n_days_counts_only_traded_days(spark):
    # 일봉 70행 중 15행이 volume 0: n_days == 55
def test_zero_value_liquidity_is_lowest_not_null(spark):
    # 최근 60행 value가 모두 0인 종목: liquidity == 0.0(null 아님), value가 있는 다른 종목보다 작다
def test_financial_uses_latest_quarter_up_to_as_of(spark):
    # 2026-09-30(부채 200, 자본 100), 2026-06-30(부채 50, 자본 100), 2026-12-31(as_of 뒤): debt_ratio == 2.0
def test_equity_nonpositive_flag(spark):
    # 최근 분기 자본 0: debt_ratio None, equity_nonpos True
def test_loss_quarters_counts_consecutive_from_latest(spark):
    # op_income 최근부터 [-1, -2, +3, -4]: loss_quarters == 2
def test_loss_quarters_null_when_latest_op_income_missing(spark):
    # 최근 분기 op_income None: loss_quarters None, debt_ratio는 그대로 계산
def test_stale_financial_is_dropped(spark):
    # 최근 분기 period_end가 2025-04-30(19개월 전): 그 종목은 결과에 행이 없다
def test_event_counts_window_and_type(spark):
    # dilution filed_at: as_of−365일(제외), as_of−364일, as_of, as_of+1일(제외), 그리고 restatement 1건(제외): dilution_365 == 2
def test_event_counts_one_filing_once(spark):
    # 같은 source_id가 event_type만 다르게 두 행(둘 다 dilution으로 매핑된 경우): dilution_365 == 1
```

- [ ] **Step 2: 실행해 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_risk_score.py -q`
Expected: FAIL (`ModuleNotFoundError: risk_score`)

- [ ] **Step 3: 원값 함수 구현**

- `price_values`: `date ≤ as_of`이고 `close`가 있는 행만. 창은 종목별 최근 252행·60행이다(거래량 0인 행도 행으로 센다. 그날 종가는 전날 종가라 낙폭에 영향이 없고, 거래대금 0은 유동성이 없는 날로 들어가야 한다). `drawdown` = 최근 252행에서 `1 − close / 누적최대(close)`의 최댓값. `liquidity` = 최근 60행 `avg(value)`의 `log1p`. `n_days` = `volume > 0`인 행 수(피처의 유효 거래일과 같은 기준).
- `financial_values`: `period_end ≤ as_of`인 행을 종목별 최근순으로 놓고 첫 행 기준. 첫 행의 `period_end < add_months(as_of, -18)`이면 그 종목은 뺀다. `equity ≤ 0`이면 `debt_ratio = None`, `equity_nonpos = True`. `loss_quarters` = 첫 행부터 `op_income < 0`이 끊기지 않고 이어진 행 수(첫 행 `op_income`이 null이면 null).
- `event_counts`: `event_type == "dilution"`이고 `date_sub(as_of, 365) < filed_at ≤ as_of`인 `countDistinct(source_id)`.

```python
# 명세서 3.2 원값은 ln(평균 거래대금)이지만 백분위는 순위만 쓰므로 log1p와 결과가 같다. ln(0)이 null이 되어
# 거래대금이 0인(가장 위험한) 종목이 유동성 갈래에서 빠지는 것을 막는다.
```

- [ ] **Step 4: 실행해 통과 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_risk_score.py -q`
Expected: 12 passed

- [ ] **Step 5: 점수 함수의 실패하는 테스트 추가**

점수 시험은 silver 모양이 아니라 원값 DataFrame(`price_vals`, `fin_vals`, `event_cnt`)을 직접 만들어 `score`에 넣는다. 기본 입력은 `kr` 비금융 주식 `A`~`E`, 모두 `n_days = 300`.

```python
def test_pct_formula_and_ties(spark):
    # raw [1, 2, 2, 3, 4, None] → [0, 25, 25, 75, 100, None] (None은 N에 들지 않는다)
def test_pct_single_value_is_zero(spark):
    # 값이 하나뿐인 무리: 0
def test_grade_boundaries(spark):
    # total [0, 19.99, 20.0, 40 - 1e-9, 79.99, 80.0, 100, None] → [1, 1, 2, 3, 4, 5, 5, None]
    # 40 - 1e-9: 갈래 평균의 부동소수 오차가 아래 등급으로 떨어지지 않는지
def test_event_zero_is_zero_score(spark):
    # dilution_365 [0, 0, 0, 1, 3] → s_event [0, 0, 0, 75, 100]
def test_liquidity_lower_is_riskier(spark):
    # liquidity가 가장 낮은 종목 s_liquidity == 100, 가장 높은 종목 == 0
def test_financial_sector_ranked_separately(spark):
    # 금융 2개(debt_ratio 10, 20) + 비금융 3개(1, 2, 3): 금융의 부채비율 백분위 [0, 100], 비금융 [0, 50, 100]
    # loss_quarters도 같은 무리로 나뉜다
def test_null_sector_is_ranked_with_non_financials(spark):
    # sector None인 주식이 비금융 무리의 N에 들어간다
def test_equity_nonpositive_is_100_and_counted_in_n(spark):
    # debt_ratio [1, 2, 3] + equity_nonpos 2개, loss_quarters 모두 None → s_financial [0, 25, 50, 100, 100]
def test_financial_with_only_one_submetric(spark):
    # loss_quarters가 None인 종목: s_financial == 부채비율 백분위
def test_stock_without_financial(spark):
    # fin_vals에 행이 없는 주식: s_financial None, total == 나머지 갈래 평균
def test_etf_has_no_financial_or_event(spark):
    # is_etf 종목(fin·event 행이 있어도): s_financial, s_event None, total == mean(s_vol, s_drawdown, s_liquidity)
def test_without_vol_forecast_total_uses_four(spark):
    # vol=None: 모든 s_vol None, total == 나머지 네 갈래 평균
def test_vol_forecast_ranked(spark):
    # sigma_ann [0.1, 0.2, 0.3, 0.4, 0.5] → s_vol [0, 25, 50, 75, 100]
def test_insufficient_excluded_from_n(spark):
    # A~E에 n_days 59 종목 F를 더함: F는 insufficient True, total·모든 s_* None, new_listing True,
    # A~E의 s_drawdown은 F가 없을 때와 같다([0, 25, 50, 75, 100])
def test_no_price_rows_is_insufficient(spark):
    # instrument에만 있는 종목: insufficient True, new_listing True(둘 다 null 아님), 점수 모두 None
def test_new_listing_flag(spark):
    # E의 n_days 200: E는 new_listing True, insufficient False, 점수가 있다
def test_symbol_not_in_instrument_is_dropped(spark):
    # price_vals에만 있는 Z(상장폐지 옛 파일): 결과에 없고 A~E의 N에도 들지 않는다
def test_output_columns(spark):
    # df.columns == OUT_COLS, method == "pct5@1", as_of == 입력 as_of(date 형)
```

- [ ] **Step 6: 실행해 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_risk_score.py -q`
Expected: 새 테스트 19개 FAIL (`AttributeError: module 'risk_score' has no attribute 'score'` 등). 구현하면서 `test_stock_without_event_rows_scores_zero`(이벤트 행이 없는 주식은 0점)를 더해 19개가 됐다

- [ ] **Step 7: `pct`, `grade_of`, `score`, `main` 구현**

- `pct`: `rank()`가 null을 앞에 두면 순위가 밀리므로 창을 `partitionBy(*groups, raw.isNull())`로 나눈다. `N = count(raw).over(partitionBy(*groups))`.
- `grade_of`: `least(5, floor(round(total, 6) / 20) + 1)`.
- `score`: `instrument`를 기준으로 원값들을 left 조인한다(`instrument`에 없는 종목은 저절로 빠진다). `n_days = coalesce(n_days, 0)`, `insufficient = n_days < MIN_TRADING_DAYS`, `new_listing = n_days < 252`. `insufficient` 종목은 원값을 모두 null로 바꾼 뒤 백분위를 매긴다(그래야 `N`에서 빠진다). 순위 방향은 큰 값이 위험이 되게 `liquidity`만 부호를 뒤집는다. 재무: `is_fin = coalesce(sector = '금융', false)`, 두 하위 지표 모두 `pct(…, "market", "is_fin")`. 부채비율은 `equity_nonpos`를 `+∞`로 넣어 순위를 매기고(`N`에 든다) 그 종목의 백분위를 100으로 덮는다. 두 하위 백분위의 평균, 하나만 있으면 그것. ETF는 `s_financial`·`s_event`를 null로 덮는다. `total` = 값이 있는 갈래의 평균(`(합) / (null 아닌 수)`), 다섯 갈래가 모두 null이면 null.
- `main`: `--market`, `--as-of`(없으면 시장마다 `features.market_as_of(prices)`). `common`·`load_service_db`는 `main` 안에서 import한다(`features.py`와 같은 이유). `_gold_as_of(spark, "vol_forecast", m, as_of)`가 `None`이 아니면 읽고 아니면 `vol=None`. `{GOLD}/risk_score/as_of={as_of}/market={m}`에 `overwrite`하고 `risk_score market=… as_of=… grades={1: n, …} insufficient=n vol=yes|no`를 찍는다.

- [ ] **Step 8: 실행해 통과 확인 후 커밋**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`
Expected: 모두 passed(기존 시험 포함)

```bash
git add pipelines/spark/risk_score.py pipelines/spark/tests/test_risk_score.py
git commit -m "feat(model): 종목 위험 점수 계산 추가"
```

- [ ] **Step 9: `load_service_db.risk_score` 구현**

`_gold_as_of(spark, "risk_score", market, as_of)`가 `None`이면 `print(f"risk_score market={market} skipped: no gold")` 후 반환. 아니면 gold를 `stg_risk_score_{market}`에 `_stage`하고, 한 트랜잭션에서 `batch_instrument`와 `(market, symbol)`로 조인해 `INSERT … ON CONFLICT (instrument_id, as_of) DO UPDATE SET`(키를 뺀 모든 열)로 넣는다. 이어서 `DELETE FROM batch_risk_score r USING batch_instrument i WHERE i.id = r.instrument_id AND i.market = %s AND r.as_of < %s::date - 30`(명세서 2.5), `DROP TABLE stg`. `upserted=`, `deleted=`를 찍는다. `LOADERS`에 등록하고 `LOAD_ORDER` 끝에 `"risk_score"`(A2가 먼저 병합돼 `"vol_forecast"`가 있으면 그 뒤).

- [ ] **Step 10: 실제 데이터로 실행**

```bash
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/risk_score.py
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/load_service_db.py --table risk_score
```

확인 쿼리(`dc exec postgres psql …`):

```sql
select i.market, r.as_of, r.grade, count(*) from batch_risk_score r
join batch_instrument i on i.id = r.instrument_id group by 1, 2, 3 order by 1, 3;
select i.market, count(*) filter (where not r.insufficient and r.total is null) as no_total,
       count(*) filter (where r.insufficient) as insufficient, count(*) filter (where r.s_vol is not null) as with_vol
from batch_risk_score r join batch_instrument i on i.id = r.instrument_id group by 1;
```

Expected: 두 시장 모두 최신 `as_of`에 등급 1~5가 있고(백분위 평균이라 가운데 등급이 많다), `no_total = 0`, `with_vol = 0`(A2 전).

재실행·삭제 확인: 적재를 한 번 더 돌려 위 첫 쿼리의 수가 그대로인지 본다. 그다음 `insert into batch_risk_score (instrument_id, as_of, method) select instrument_id, as_of - 40, method from batch_risk_score limit 1;`로 오래된 행 하나를 만들고 적재를 다시 돌리면 출력에 `deleted=1`이 나오고 그 행이 없다. 다른 시장의 행 수는 바뀌지 않는다.

- [ ] **Step 11: 명세서 3.2 수정 후 커밋**

3.2에 더할 것(설계 9절 B1과 이 태스크의 결정): 등급 경계는 위 등급(20.0 → 2), 순위 대상은 주식·ETF를 한 순위로 하고 `insufficient`는 `N`에서 뺀다, 재무 자료가 없거나 18개월 넘은 주식은 재무 갈래를 비운다, 재무 하위 지표가 하나만 있으면 그것으로 낸다, 금융업은 두 하위 지표 모두 금융업끼리(업종 null은 비금융), 자본 0 이하 종목은 부채비율 순위의 `N`에 들고 100점, 플래그의 거래일은 유효 거래일(거래량 > 0), 이벤트는 공시 건수(같은 공시는 한 번), 거래대금이 0이어도 유동성 갈래에 들어가 가장 위험한 쪽이 된다.

```bash
git add pipelines/spark/load_service_db.py docs/spec.md
git commit -m "feat(model): risk_score 서비스 DB 적재와 명세서 3.2 기준 추가"
```

그 뒤 `self-review` → MR(대상 `develop`) → `notion-task-finish`(리뷰).

---

### Task 2: DAG 연결 (B2, JMC-38, `feature/collect-forecast-dags`)

**시작 전 상태 (12/02 확인):** A2(JMC-36, `d072e54`)와 Task 1(JMC-37, `a37a3dd`)이 `develop`에 병합됐다. 브랜치는 `origin/develop`(`97b0cd1`)에서 땄다. 지금 코드에서 확인한 것:
- `features`·`train`·`predict`·`risk_score`는 모두 `--market`(없으면 두 시장)을 받고, `--as-of`가 없으면 시장마다 `features.market_as_of`(거래량 > 0인 최신 거래일)로 같은 날을 고른다. 그래서 DAG는 `--as-of`를 넘기지 않는다.
- `load_service_db.LOAD_ORDER`가 이미 `… "vol_forecast", "risk_score"`로 끝난다. 적재 쪽은 고칠 것이 없다.
- `predict`는 `/lake/model/{market}/har/current.json`이 없으면 rv20으로 낸다. `daily_*`를 `bootstrap` 전에 돌려도 실패하지 않는다.
- `predict`는 그날 `gold/features` 행이 없으면 `ValueError`로 실패한다. 체인이 한 줄이라 `features`가 실패하면 뒤 태스크는 돌지 않는다.
- `raw_upload`는 파일 단위로 덮어쓴다(`copyFromLocalFile(overwrite=True)`). 같은 날 `bootstrap` 뒤에 `daily_*`를 돌려도 같은 `dt`의 다른 파일이 지워지지 않는다.

**Files:**
- Modify: `pipelines/dags/bootstrap.py`, `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py`
- Test: `pipelines/dags/tests/test_bootstrap.py`, `pipelines/dags/tests/test_daily.py`
- Modify: `docs/spec.md` 2.4

**Interfaces:**
- Consumes: `common.spark_submit(job, *args, local=False) -> str`(클러스터 모드면 `spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/{job} {args}`), 잡 파일 `features.py`, `train.py`, `predict.py`, `risk_score.py`의 `--market`
- Produces: 태스크 id `features`, `train`(`bootstrap`만), `predict`, `risk_score`. 5단계 `publish_ref`는 `daily_*`의 `load_service_db` 뒤에 붙고, 6단계 `monthly_train`은 같은 `train.py`를 부르는 별도 DAG다.

**Review Focus (이 태스크):** 순서 테스트만으로는 못 잡는 것.
1. `daily_*`의 잡에 `--market`이 빠짐: 오류 없이 두 시장을 다 계산해 시간이 두 배가 되고, 그날 수집하지 않은 시장의 gold까지 덮어쓴다 → `test_model_jobs_take_own_market`.
2. `bootstrap`의 잡에 `--market`이 붙음: 한 시장만 점수가 생긴다 → `test_bootstrap_model_jobs_run_both_markets`.
3. `daily_*`에 `train`이 끼어듦: 매일 학습해 계수가 바뀐다(설계 7절은 `bootstrap`에서만) → `test_model_jobs_take_own_market`의 `"train" not in dag.task_ids`.
4. 시장마다 세 날짜(일봉·예측·점수)가 어긋남 → Step 6 확인 쿼리.
5. 같은 회차를 다시 돌림(clear·재시도): 행이 늘지 않는다 → Step 6에서 `daily_kr`을 두 번 돌려 수를 비교.

- [ ] **Step 1: 실패하는 테스트로 바꾸기**

`test_daily.py`의 `ORDER`를 바꾸고 테스트 하나를 더한다.

```python
ORDER = {
    "daily_kr": ["trading_day", "kis_update", "kr_ecos", "kr_dart", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db"],
    "daily_us": ["trading_day", "kis_update", "us_fred", "us_sec", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db"],
}

@pytest.mark.parametrize("dag_id,market", [("daily_kr", "kr"), ("daily_us", "us")])
def test_model_jobs_take_own_market(bag, dag_id, market):
    dag = bag.dags[dag_id]
    for job in ("features", "predict", "risk_score"):
        assert dag.get_task(job).bash_command == (
            "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR "
            f"/opt/project/pipelines/spark/{job}.py --market {market}"
        )
    assert "train" not in dag.task_ids
```

`test_bootstrap.py`의 `test_bootstrap_order` 아래쪽을 바꾸고 테스트 하나를 더한다.

```python
    assert dag.get_task("features").upstream_task_ids == {"silver"}
    assert dag.get_task("train").upstream_task_ids == {"features"}
    assert dag.get_task("predict").upstream_task_ids == {"train"}
    assert dag.get_task("risk_score").upstream_task_ids == {"predict"}
    assert dag.get_task("load_service_db").upstream_task_ids == {"risk_score"}
    assert len(dag.tasks) == 9

def test_bootstrap_model_jobs_run_both_markets(bag):
    dag = bag.dags["bootstrap"]
    for job in ("features", "train", "predict", "risk_score"):
        assert dag.get_task(job).bash_command == (
            f"spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/{job}.py"
        )
```

기존 `test_bootstrap_commands`(`load_service_db --full`)와 `test_raw_upload_dt_and_changed_since`(daily는 `--full` 없음)는 그대로 둔다.

- [ ] **Step 2: 실행해 실패 확인**

Run: `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
Expected: FAIL. `test_chain_and_retries` 2개, `test_bootstrap_order`, 새 테스트 3개(`TaskNotFound` 등)

- [ ] **Step 3: DAG 세 개에 태스크 연결**

- `bootstrap.py`: `silver >> features >> train >> predict >> risk_score >> load`. 잡은 시장 인자 없이 부른다(두 시장을 한 번에 돈다).
- `daily_kr.py`·`daily_us.py`: `silver >> features >> predict >> risk_score >> load`, 각 잡에 `"--market", "kr"`(또는 `"us"`).
- 모두 `spark_submit(f"{job}.py", ...)`, 클러스터 모드(`local=False`). 잡 세 개(`bootstrap`은 네 개)는 튜플을 도는 리스트 컴프리헨션으로 만들고 `airflow.models.baseoperator.chain(silver, *jobs, load)`로 잇는다.
- 모듈 독스트링의 흐름(`… → silver → 서비스 DB`)에 새 단계를 넣는다.
- 이유 주석 한 줄씩: `bootstrap`의 잡 위에 `# 학습은 여기서 한 번만 돈다. 매월 재학습은 6단계 monthly_train이 맡는다(설계 7절)`, `daily_*`의 잡 위에 `# train은 돌지 않는다: 계수는 bootstrap이나 monthly_train에서만 바뀐다(설계 7절)`.

- [ ] **Step 4: 실행해 통과 확인**

Run: `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
Expected: 모두 passed(기존 `test_trading_day.py` 포함)

- [ ] **Step 5: 커밋**

```bash
git add pipelines/dags
git commit -m "feat(collect): bootstrap·daily DAG에 피처·예측·위험 점수 태스크 추가"
```

- [ ] **Step 6: 실제 실행으로 설계 완료 기준 확인**

`bootstrap`은 raw 전체 업로드·피처 전 기간·학습까지 돌아 오래 걸린다. 백그라운드로 돌리고 끝난 뒤 로그를 본다.

Run: `dc exec airflow-scheduler airflow dags test bootstrap`
Expected: 9개 태스크 success. 로그에 `train market=kr … b=[…]`, `train market=us …`, `predict market=… model=yes`, `risk_score market=… vol=yes`, `vol_forecast market=… upserted=…`, `risk_score market=… upserted=… deleted=…`가 두 시장 모두 있다.

확인 쿼리(`dc exec postgres psql …`):

```sql
select i.market, max(p.date) from batch_price_daily p join batch_instrument i on i.id = p.instrument_id group by 1;
select i.market, max(v.as_of) from batch_vol_forecast v join batch_instrument i on i.id = v.instrument_id group by 1;
select i.market, max(r.as_of) from batch_risk_score r join batch_instrument i on i.id = r.instrument_id group by 1;
select i.market, r.as_of, count(*), count(*) filter (where r.s_vol is not null) as with_vol
from batch_risk_score r join batch_instrument i on i.id = r.instrument_id group by 1, 2 order by 1, 2;
```

Expected: 시장마다 세 날짜가 같다(설계 2절 목표 1). 단, 미국 일봉 끝에 거래량 0인 자리표시 행이 있으면 `batch_price_daily`의 최신 날짜만 하루 뒤일 수 있다. 그때는 `max(p.date) filter (where p.volume > 0)`로 비교한다. 최신 `as_of`의 `with_vol`은 0보다 크다(Task 1 확인 때는 0이었다).

그다음 `daily_kr`과 `daily_us`를 날짜 없이 한 번씩 돌린다. 손으로 돌린 실행처럼 거래일은 직전 정기 회차의 끝, raw `dt`는 오늘(KST)이 되어 `bootstrap`의 `dt`보다 앞서지 않는다(명세서 2.4). 정기 시각을 날짜로 주면 `dt`가 그 회차 날짜라 오늘 `bootstrap` 뒤에서는 앞선 `dt`에 올라가 silver에서 가려진다(12/02 실행에서 확인).

Run: `dc exec airflow-scheduler airflow dags test daily_kr` → 같은 명령으로 `daily_us`
Expected: 11개 태스크 success(그날이 휴장일이면 `trading_day` 뒤가 모두 skipped. 그러면 날짜를 직전 거래일로 바꾼다). 위 확인 쿼리의 세 날짜가 시장마다 여전히 같다.

재실행 확인: `daily_kr`을 한 번 더 돌리고 마지막 쿼리의 `count(*)`가 그대로인지 본다.

- [ ] **Step 7: 명세서 2.4 수정 후 커밋**

2.4 표에서 바꿀 것(설계 9절 B2):
- `bootstrap` 행: "호스트 `data/raw` 전체를 HDFS raw로 올리고 `silver` → `features` → `train` → `predict` → `risk_score` → `load_service_db`를 한 번 돈다. 학습은 `monthly_train`을 붙이기 전까지 여기서만 돈다".
- 표 아래 줄 하나: "`daily_*`의 `publish_ref`는 5단계, `index_es`는 Elasticsearch를 붙일 때 더한다. 지금은 `load_service_db`에서 끝난다".

```bash
git add docs/spec.md docs/superpowers/plans/2026-12-01-batch-forecast-score-b.md
git commit -m "docs(docs): 명세서 2.4에 bootstrap 학습과 아직 없는 태스크 명시"
```

그 뒤 `self-review` → MR(대상 `develop`) → `notion-task-finish`(리뷰).

---

## 내가 정한 것 (사용자가 따로 고르지 않은 부분)

- 브랜치 이름: `feature/model-risk-score`, `feature/collect-forecast-dags`.
- 원값 함수와 점수 함수를 나눠 순수 함수로 둔다. 갈래마다 손 계산 시험을 하기 위해서다.
- 최대 낙폭은 양수 비율(0.5 = 50% 하락)로 둔다. 클수록 위험이라 순위 방향이 다른 갈래와 같다.
- 원값이 있는 종목이 하나뿐인 갈래는 0점.
- (12/01 Task 1 보강) 낙폭·유동성 창은 거래량 0인 행도 센다. 유동성 원값은 `log1p`(순위가 `ln`과 같고 거래대금 0을 null로 만들지 않는다). 이벤트는 `source_id` 기준 공시 건수. 자본 0 이하 종목은 부채비율 순위의 `N`에 든다. `risk_score.main`은 `vol_forecast` 유무를 `load_service_db._gold_as_of`로 본다.
- (12/02 Task 2 보강) DAG는 `--as-of`를 넘기지 않고 각 잡의 기본값(시장별 최신 유효 거래일)에 맡긴다. 잡마다 같은 `market_as_of`를 써서 날짜가 저절로 맞는다. 명세서 2.4 수정은 DAG 커밋과 나눠 `docs` 커밋으로 둔다.

## 이 계획에 없는 것

- A1·A2(피처, HAR 학습·예측). 강지환 담당이고 A 계획서에 있다.
- 하락 갈래의 예비 후보(MES, 하락 비중, CVaR) 채택 절차(`model/`).
- `monthly_train`·`monthly_cluster` DAG, `publish_ref`, `index_es`.
