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

1. **동점**: 이벤트 0건 종목이 여럿이면 모두 0점, 같은 값의 종목은 같은 점수 → Task 1 테스트.
2. **금융업과 자본 0 이하**: 금융업은 금융업끼리 재무 백분위를 매기고, 자본이 0 이하면 부채비율 백분위가 100이다 → Task 1 테스트.
3. **갈래가 빠진 종목**: ETF는 재무·이벤트가 비고 나머지 셋의 평균이 총점이다. `vol_forecast`가 없으면 `s_vol`이 비고 네 갈래로 총점을 낸다 → Task 1 테스트.
4. **짧은 이력**: 거래일 60일 미만은 `insufficient`이고 점수가 모두 비며 다른 종목의 `N`에 들어가지 않는다. 252일 미만은 `new_listing` → Task 1 테스트.
5. **DAG 순서**: `bootstrap`에만 `train`이 있고, 일일 DAG는 `silver` 뒤 `features → predict → risk_score → load_service_db` 순서다 → Task 2 테스트.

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

**Files:**
- Create: `pipelines/spark/risk_score.py`
- Modify: `pipelines/spark/load_service_db.py` (`risk_score` 함수, `LOADERS`·`LOAD_ORDER`)
- Test: `pipelines/spark/tests/test_risk_score.py`
- Modify: `docs/spec.md` 3.2(등급 경계, 재무 하위 지표 하나만 있을 때, 18개월 넘은 재무, 대상 종목·`N` 정의)

**Interfaces:**
- Consumes:
  - A1: `common.GOLD`, `common.latest_partition(spark, path, key="as_of", require=None) -> str | None`, `features.market_as_of(prices) -> str`(한 시장분 일봉에서 거래량 > 0인 행이 있는 최대 날짜), `load_service_db._gold_as_of(spark, table, market, as_of) -> str | None`(시장별 최신 `as_of`), 로더 시그니처 `(spark, market, full, as_of)`
  - A2(없어도 된다): `{GOLD}/vol_forecast/as_of={as_of}/market={m}/`, 열 `market, symbol, as_of, sigma_ann, method`
  - silver: `instrument`(`market, symbol, sector, is_etf`), `price_daily`(`market, symbol, date, close, value`), `financial_q`(`market, symbol, period_end, op_income, liabilities, equity`), `event`(`market, symbol, filed_at, event_type`)
- Produces:
  - `risk_score.price_values(prices: DataFrame, as_of: str) -> DataFrame`: `market, symbol, n_days, drawdown, liquidity` (`as_of`까지 최근 252행의 최대 낙폭은 양수 비율, `liquidity` = 최근 60행 평균 `value`의 자연로그)
  - `risk_score.financial_values(fin: DataFrame, as_of: str) -> DataFrame`: `market, symbol, debt_ratio, equity_nonpos, loss_quarters` (`period_end ≤ as_of`이고 `as_of`로부터 18개월 이내인 가장 최근 분기 기준. 그런 분기가 없으면 행 없음)
  - `risk_score.event_counts(events: DataFrame, as_of: str) -> DataFrame`: `market, symbol, dilution_365`
  - `risk_score.score(instrument, price_vals, fin_vals, event_cnt, vol: DataFrame | None, as_of: str) -> DataFrame`: 열은 설계 5.2의 `gold/risk_score`와 같은 `market, symbol, as_of, total, grade, s_vol, s_drawdown, s_liquidity, s_financial, s_event, new_listing, insufficient, method`
  - gold 경로 `{GOLD}/risk_score/as_of={as_of}/market={m}/`
  - `load_service_db.risk_score(spark, market, full, as_of) -> None`

- [ ] **Step 1: 실패하는 테스트 작성** (`tests/test_risk_score.py`)

작은 손 계산 입력을 쓴다. 한 시장 `kr`에 주식 5개(`A`~`E`), 모두 거래일 300일.

```python
def test_percentile_formula_and_ties(spark):
    # 원값 [1, 2, 2, 3, 4] → 점수 [0, 25, 25, 75, 100]
def test_event_zero_is_zero_score(spark):
    # dilution_365 [0, 0, 0, 1, 3] → s_event [0, 0, 0, 75, 100]
def test_liquidity_lower_is_riskier(spark):
    # liquidity가 가장 낮은 종목의 s_liquidity == 100, 가장 높은 종목 == 0
def test_drawdown_of_known_series(spark):
    # 종가 100 → 120 → 60 → 90 이면 drawdown == 0.5
def test_null_sector_is_ranked_with_non_financials(spark):
    # sector가 None인 주식은 비금융 무리에 들어간다(따로 한 무리가 되지 않는다)
def test_no_price_rows_is_insufficient(spark):
    # instrument에만 있고 일봉이 하나도 없는 종목: insufficient True, new_listing True, 점수 모두 None (플래그가 null이 아님)
def test_financial_sector_ranked_separately(spark):
    # 금융업 2개(debt_ratio 10, 20)와 비금융 3개 → 금융업의 부채비율 백분위는 [0, 100] (전체 순위와 무관)
def test_equity_nonpositive_debt_pct_is_100(spark):
    # equity <= 0 인 종목의 부채비율 백분위 == 100
def test_financial_with_only_one_submetric(spark):
    # op_income 전부 None인 종목은 loss_quarters None, s_financial == 부채비율 백분위
def test_stale_financial_is_missing(spark):
    # period_end가 as_of보다 19개월 앞선 종목은 s_financial None
def test_loss_quarters_counts_consecutive_from_latest(spark):
    # op_income 최근부터 [-1, -2, +3, -4] → loss_quarters == 2
def test_etf_has_no_financial_or_event_and_total_is_mean_of_rest(spark):
    # is_etf 종목: s_financial, s_event None, total == mean(s_vol, s_drawdown, s_liquidity)
def test_without_vol_forecast_total_uses_four(spark):
    # vol=None → 모든 종목 s_vol None, total == 나머지 갈래 평균
def test_insufficient_excluded_from_n(spark):
    # A~E(300일)에 거래일 59일 종목을 더함: 그 종목은 insufficient True, total·모든 s_* None,
    # 다른 종목의 N에 들어가지 않는다(A~E 5개로 [0,25,50,75,100])
def test_new_listing_flag(spark):
    # A~E 중 E를 거래일 200일 종목으로 바꿈: E는 new_listing True이고 점수가 있다(종목 5개 그대로)
def test_n_days_counts_only_traded_days(spark):
    # 일봉 행 70개 중 15개가 volume=0 인 종목: n_days == 55 → insufficient True
def test_grade_boundaries(spark):
    # total [0, 19.99, 20.0, 79.99, 80.0, 100] → grade [1, 1, 2, 4, 5, 5]
def test_output_columns(spark):
    # 열 이름·순서가 Produces와 같고 method == "pct5@1"
```

- [ ] **Step 2: 실행해 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_risk_score.py -q`
Expected: FAIL (`ModuleNotFoundError: risk_score`)

- [ ] **Step 3: `risk_score.py`의 원값 함수 구현**

`price_values`: `date ≤ as_of` 행만, 종목별 최근 252행에서 `1 − close / 누적최대(close)`의 최댓값, 최근 60행 `avg(value)`의 `ln`, `n_days` = 그 종목의 `as_of`까지 **유효 거래일 수**(`close`가 있고 `volume > 0`인 행). A1 `features`가 60일 미만 종목을 거르는 기준과 같아야, 피처에서 빠져 예측이 없는 종목이 점수에서는 정상 종목으로 순위에 드는 일이 없다. `financial_values`: 종목별 `period_end ≤ as_of`인 행을 최근순으로 정렬해 첫 행의 `liabilities / equity`(`equity ≤ 0`이면 `debt_ratio` 비우고 `equity_nonpos = True`), `op_income < 0`이 첫 행부터 끊기지 않고 이어진 수(첫 행의 `op_income`이 비면 `None`). 첫 행의 `period_end`가 `add_months(as_of, -18)`보다 앞서면 그 종목은 뺀다. `event_counts`: `event_type == "dilution"`이고 `as_of − 365일 < filed_at ≤ as_of`인 건수.

- [ ] **Step 4: `risk_score.score` 구현**

대상은 `instrument`의 그 시장 종목 전부(left 조인). `n_days`는 `coalesce(n_days, 0)`으로 둔다(KIS 수집에 실패해 일봉이 없는 종목도 있고, 두 플래그는 DB에서 NOT NULL이다). `n_days < 60`이면 `insufficient`, 점수 모두 비움. `n_days < 252`면 `new_listing`. 백분위는 `insufficient`가 아니고 그 원값이 있는 종목만으로 `rank()` 창(`partitionBy market`, 위험한 쪽이 큰 순위가 되게 정렬)에서 계산하고, `N = 1`이면 0점. 재무는 `is_fin = coalesce(sector = '금융', false)`로 두고 부채비율 백분위와 연속 적자 분기 백분위를 **둘 다** `partitionBy market, is_fin`으로 매긴다(명세서 3.2 "재무 갈래를 금융업끼리"). `equity_nonpos`이면 부채비율 백분위 100. 둘의 평균, 하나만 있으면 그것. ETF는 재무·이벤트를 비운다. `total` = 값이 있는 갈래의 평균, `grade = least(5, floor(round(total, 6) / 20) + 1)`(평균의 부동소수 오차로 40이 39.999…가 되어 아래 등급으로 떨어지지 않게 반올림한다).

`main`: `--market`, `--as-of`(없으면 `features.market_as_of`. 미국 자리표시 행 날짜를 피한다). `common`은 `silver.py`처럼 `main` 안에서 import한다. `vol_forecast`는 `{GOLD}/vol_forecast/as_of={as_of}/market={m}`이 있으면 읽고 없으면 `None`. `{GOLD}/risk_score/as_of={as_of}/market={m}`에 `overwrite`, 등급별 종목 수를 찍는다.

- [ ] **Step 5: 실행해 통과 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`
Expected: 모두 passed

- [ ] **Step 6: `load_service_db.risk_score` 구현**

`_gold_as_of(spark, "risk_score", market, as_of)`가 `None`이면 `print(f"risk_score market={market} skipped: no gold")` 후 반환. 아니면 `stg_risk_score_{market}`에 쓰고 `batch_instrument`와 조인해 `INSERT … ON CONFLICT (instrument_id, as_of) DO UPDATE`로 모든 점수 열을 덮는다. 같은 트랜잭션에서 그 시장의 `as_of < 이번 as_of − 30일` 행을 지운다(명세서 2.5). `stg` 삭제. `LOADERS`에 등록하고 `LOAD_ORDER` 끝에 `"risk_score"`를 더한다. A2가 먼저 병합돼 `"vol_forecast"`가 있으면 그 뒤에 둔다.

- [ ] **Step 7: 실제 데이터로 실행**

```bash
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/risk_score.py
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/load_service_db.py --table risk_score
```

확인 쿼리:

```sql
select i.market, r.as_of, r.grade, count(*) from batch_risk_score r
join batch_instrument i on i.id = r.instrument_id group by 1, 2, 3 order by 1, 3;
select i.market, count(*) filter (where not r.insufficient and r.total is null) as no_total
from batch_risk_score r join batch_instrument i on i.id = r.instrument_id group by 1;
```

Expected: 두 시장 모두 최신 `as_of`에 등급 1~5가 고루 있고(백분위 평균이라 가운데 등급이 많다), `no_total`이 0. A2가 아직 없으면 `s_vol`이 모두 비어 있는 것이 정상이다.

- [ ] **Step 8: 명세서 3.2 수정 후 커밋**

```bash
git add pipelines/spark/risk_score.py pipelines/spark/load_service_db.py pipelines/spark/tests/test_risk_score.py docs/spec.md
git commit -m "feat(model): 종목 위험 점수와 risk_score 적재 추가"
```

---

### Task 2: DAG 연결 (B2, JMC-38, `feature/collect-forecast-dags`)

**Files:**
- Modify: `pipelines/dags/bootstrap.py`, `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py`
- Test: `pipelines/dags/tests/test_bootstrap.py`, `pipelines/dags/tests/test_daily.py`
- Modify: `docs/spec.md` 2.4(`bootstrap`이 `train`을 한 번 돈다, `publish_ref`·`index_es`는 해당 단계에서 붙인다)

**Interfaces:**
- Consumes: `features.py`, `train.py`, `predict.py`(A), `risk_score.py`(Task 1)의 `--market` 인자, `common.spark_submit(job, *args, local=False) -> str`
- Produces: 태스크 id `features`, `train`(bootstrap만), `predict`, `risk_score`

- [ ] **Step 1: 실패하는 테스트로 바꾸기**

`test_daily.py`의 `ORDER`를 바꾼다.

```python
ORDER = {
    "daily_kr": ["trading_day", "kis_update", "kr_ecos", "kr_dart", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db"],
    "daily_us": ["trading_day", "kis_update", "us_fred", "us_sec", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db"],
}
```

`test_bootstrap.py`의 `test_bootstrap_order`를 바꾼다.

```python
    assert dag.get_task("features").upstream_task_ids == {"silver"}
    assert dag.get_task("train").upstream_task_ids == {"features"}
    assert dag.get_task("predict").upstream_task_ids == {"train"}
    assert dag.get_task("risk_score").upstream_task_ids == {"predict"}
    assert dag.get_task("load_service_db").upstream_task_ids == {"risk_score"}
    assert len(dag.tasks) == 9
```

- [ ] **Step 2: 실행해 실패 확인**

Run: `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
Expected: FAIL (태스크 수와 순서가 다름)

- [ ] **Step 3: DAG 세 개에 태스크 연결**

`bootstrap`: `silver >> features >> train >> predict >> risk_score >> load`. 잡은 시장 인자 없이 부른다(두 시장을 한 번에 돈다). `daily_kr`·`daily_us`: `silver >> features >> predict >> risk_score >> load`, 각 잡에 `"--market", "kr"`(또는 `"us"`). 모두 `spark_submit(...)`으로 부르고 클러스터 모드(`local=False`)다.

- [ ] **Step 4: 실행해 통과 확인**

Run: `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
Expected: 모두 passed

- [ ] **Step 5: 실제 실행으로 설계 완료 기준 확인**

Run: `dc exec airflow-scheduler airflow dags test bootstrap 2026-12-02`
그 뒤 `dc exec airflow-scheduler airflow dags test daily_kr <다음 거래일 18:30 KST의 UTC 시각>`

확인 쿼리:

```sql
select i.market, max(v.as_of) from batch_vol_forecast v join batch_instrument i on i.id = v.instrument_id group by 1;
select i.market, max(r.as_of) from batch_risk_score r join batch_instrument i on i.id = r.instrument_id group by 1;
select i.market, max(p.date) from batch_price_daily p join batch_instrument i on i.id = p.instrument_id group by 1;
```

Expected: 시장마다 세 날짜가 같다(설계 2절 목표 1·2).

- [ ] **Step 6: 명세서 2.4 수정 후 커밋**

```bash
git add pipelines/dags docs/spec.md
git commit -m "feat(collect): bootstrap·daily DAG에 피처·예측·위험 점수 태스크 추가"
```

---

## 내가 정한 것 (사용자가 따로 고르지 않은 부분)

- 브랜치 이름: `feature/model-risk-score`, `feature/collect-forecast-dags`.
- 원값 함수와 점수 함수를 나눠 순수 함수로 둔다. 갈래마다 손 계산 시험을 하기 위해서다.
- 최대 낙폭은 양수 비율(0.5 = 50% 하락)로 둔다. 클수록 위험이라 순위 방향이 다른 갈래와 같다.
- 원값이 있는 종목이 하나뿐인 갈래는 0점.
- 실제 실행의 `bootstrap` 날짜(`2026-12-02`)는 예시다. 실행하는 날로 바꾼다.

## 이 계획에 없는 것

- A1·A2(피처, HAR 학습·예측). 강지환 담당이고 A 계획서에 있다.
- 하락 갈래의 예비 후보(MES, 하락 비중, CVaR) 채택 절차(`model/`).
- `monthly_train`·`monthly_cluster` DAG, `publish_ref`, `index_es`.
