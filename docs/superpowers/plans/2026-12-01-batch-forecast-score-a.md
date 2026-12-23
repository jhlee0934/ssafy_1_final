# 2단계 피처·변동성 예측 (A 담당분) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** silver 일봉으로 변동성 피처를 만들고, 시장별 HAR을 학습·평가해 전 종목 예측 변동성을 `batch_vol_forecast`에 싣는다(강지환 담당 카드 JMC-35, 36).

**Architecture:** 잡 하나가 파일 하나(`features.py`, `train.py`, `predict.py`)이고, 계산은 DataFrame을 받아 DataFrame을 돌려주는 순수 함수로 두어 로컬 Spark로 시험한다. `main`만 HDFS 경로를 읽고 쓴다. 적재는 `load_service_db.py`의 기존 구조(표마다 함수, `stg_*` → SQL 병합)에 `vol_forecast` 함수를 더한다.

**Tech Stack:** PySpark 3.5.4, numpy(pandas 의존성으로 이미 설치), PostgreSQL 16, pytest

**Spec:** `docs/superpowers/specs/2026-12-01-batch-forecast-score-design.md` (설계), `docs/spec.md` 2.3·2.5·3.1·4.2 (명세서), B 담당분 계획 `docs/superpowers/plans/2026-12-01-batch-forecast-score-b.md`(B가 기대는 인터페이스)

**범위:** 설계 문서 6절의 A1·A2만 다룬다. B1·B2(이정훈)는 B 계획서에 있다. 태스크 하나가 카드·브랜치·MR 하나다.

## Global Constraints

- 종목 식별은 `(market, symbol)`, `market`은 `kr`/`us`. 일별 `date`는 그 시장의 거래일.
- 결과 행에는 `method`를 둔다: 예측 `har@1`, `rv20@1`.
- 수익률 `r_t = ln(C_t / C_{t−1})`, 연환산 `sqrt(252/n × Σ r²)`. 정답 `y_t`는 `t+1 … t+20`.
- `gold/vol_forecast`의 열 `market, symbol, as_of, sigma_ann, method`는 B와의 약속이다. 바꾸려면 정훈 님과 먼저 정하고 설계 문서 5.2를 고친다.
- `pipelines/collect/`(JMC-34 범위)와 `pipelines/dags/`(B2)는 고치지 않는다.
- Spark는 `batch_*` 표를 `overwrite`로 쓰지 않는다. `stg_*`에만 `overwrite`.
- 배치 표 정의를 바꾸지 않는다. 바꿔야 하면 명세서 4.2와 마이그레이션을 같은 MR에서 고치고 정훈 님에게 알린다.
- 작업 흐름: 태스크를 시작할 때 `notion-task-link`로 카드를 연결하고 `develop`에서 카드의 브랜치를 딴다. 커밋은 `<타입>(<영역>): <한글 요약>`. MR 전에 `self-review`, 푸시는 `CLAUDE.md`의 MR 푸시 옵션(대상 `develop`), 직후 `notion-task-finish`(리뷰).
- `dc` = 저장소 루트에서 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch`.
- Spark 테스트: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`

## 태스크 순서

| 순서 | 태스크 | 선행 |
| --- | --- | --- |
| 1 | Task 1 (A1, JMC-35) 피처와 gold 바탕 | 없음. **B1이 이 태스크를 기다리므로 가장 먼저** |
| 2 | Task 2 (A2, JMC-36) HAR 학습·예측과 `vol_forecast` 적재 | Task 1 |

## Review Focus

1. **거래정지와 재개일**: 캘린더상 거래일인데 행이 없거나 거래량 0인 날과, 그 다음 재개일의 `r`이 비어 있다. 재개일의 큰 갭이 `rv20`을 부풀리지 않는다 → Task 1 테스트.
2. **정답 창의 결측**: 다음 20거래일 중 결측이 6일이면 `y_valid`가 거짓이고 학습에서 빠진다 → Task 1 테스트.
3. **최근 20거래일**: `as_of` 근처 행은 `y`가 비어 있고, 학습이 `as_of`보다 20거래일 이상 앞선 행만 쓴다 → Task 2 테스트.
4. **모델이 없거나 피처가 모자란 종목**: `current.json`이 없으면 전부 `rv20@1`, `rv60`이 비어 있는 신규 종목은 `rv20@1`, `rv20`도 없으면 행이 없다 → Task 2 테스트.
5. **gold가 없는 날의 적재**: `gold/vol_forecast`가 아직 없으면 `load_service_db`가 실패하지 않고 건너뛴다 → Task 1 테스트.

## File Structure

| 파일 | 맡는 일 | 태스크 |
| --- | --- | --- |
| `pipelines/spark/common.py` | `GOLD`·`MODEL` 경로, `latest_partition` | 1 |
| `pipelines/spark/features.py` | silver 일봉 + 캘린더 → `gold/features` | 1 |
| `pipelines/spark/load_service_db.py` | `--as-of`, 로더 시그니처, `vol_forecast` 로더 | 1, 2 |
| `pipelines/spark/train.py` | HAR 적합, 워크포워드 평가, 모델 JSON | 2 |
| `pipelines/spark/predict.py` | `as_of` 피처 → `gold/vol_forecast` | 2 |
| `pipelines/spark/tests/test_features.py`, `test_common.py`, `test_har.py` | 계산 시험 | 1, 2 |
| `docs/spec.md` 2.3·3.1 | 설계 9절의 명세서 수정 | 1, 2 |

---

### Task 1: 피처와 gold 바탕 (A1, JMC-35, `feature/model-features`)

**Files:**
- Modify: `pipelines/spark/common.py`
- Create: `pipelines/spark/features.py`
- Modify: `pipelines/spark/load_service_db.py` (`main`, 기존 로더 5개의 시그니처)
- Test: `pipelines/spark/tests/test_features.py`, `pipelines/spark/tests/test_common.py`
- Modify: `docs/spec.md` 2.3(`gold/features`는 `as_of` 파티션 없이 덮어쓴다), 3.1(거래정지 판정, RV 결측 허용 25%)

**Interfaces:**
- Produces:
  - `common.GOLD: str` = `f"{HDFS_URL}/lake/gold"`, `common.MODEL: str` = `f"{HDFS_URL}/lake/model"`
  - `common.latest_partition(spark, path: str, key: str = "as_of", require: str | None = None) -> str | None`: `path` 바로 아래 `key=…` 폴더 중 가장 큰 값. `require`(예: `"market=kr"`)를 주면 그 하위 폴더가 있는 것만 본다. 쓰기를 마친 폴더(맨 아래 폴더에 `_SUCCESS`가 있는 것)만 센다. 경로가 없거나 맞는 폴더가 없으면 `None`
  - `features.market_as_of(prices: DataFrame) -> str`: 한 시장분 일봉을 받아, 그 시장 silver 일봉에서 `volume > 0`인 행이 있는 최대 `date`(`YYYY-MM-DD`). 미국 일봉을 한국 낮에 받으면 거래량 0인 자리표시 행이 마지막에 붙으므로(`pipelines/collect/CLAUDE.md`) 단순 최대 날짜를 쓰지 않는다. `features`의 격자 끝, `train`·`predict`·`risk_score`의 기본 `as_of`가 모두 이 값이다
  - `features.build(prices: DataFrame, calendar: DataFrame, as_of: str) -> DataFrame`: 입력 `prices`는 한 시장분 silver `price_daily`의 열(`market, symbol, date, close, volume` 사용), `calendar`는 `market, date`(date는 문자열 `YYYY-MM-DD` 또는 date). 출력 열 `market, symbol, date, r, rv5, rv20, rv60, y, y_valid`. `as_of`는 격자의 끝이고 `main`이 `market_as_of(prices)`를 넘긴다(계산 함수는 HDFS·`common`에 기대지 않는다)
  - gold 경로: `{GOLD}/features/market={m}/` (덮어쓰기)
  - `load_service_db` 로더 시그니처 `(spark, market: str, full: bool, as_of: str | None) -> None`, `main`의 `--as-of YYYY-MM-DD`
  - `load_service_db._gold_as_of(spark, table: str, market: str, as_of: str | None) -> str | None`: `as_of`를 줬으면 그 날짜의 `market={market}/_SUCCESS`가 있을 때 그대로, 없으면 `None`(다른 날짜로 바꾸지 않는다). `as_of`가 없으면 `latest_partition(spark, f"{GOLD}/{table}", require=f"market={market}")`. 두 시장의 최신 거래일은 흔히 하루씩 달라서, 시장을 가리지 않고 최신 `as_of`를 고르면 한 시장이 조용히 건너뛰어진다. 맞는 경로가 없으면 `None`

- [ ] **Step 1: 실패하는 피처 테스트 작성** (`tests/test_features.py`)

입력은 한 종목 `kr/000001`, 캘린더 거래일 `d0 … d99`(100일), 종가는 매일 1%씩 오른다(`C_k = 100 × 1.01^k`). 이 경우 `r = ln 1.01`로 일정하므로 `rv_n = sqrt(252) × ln 1.01`이다.

```python
R = math.log(1.01); RV = math.sqrt(252) * R

def test_constant_return_gives_closed_form_rv(spark): ...
    # d60 행: rv5, rv20, rv60 모두 RV (abs 1e-9), y == RV, y_valid is True
def test_first_rows_have_no_r_and_short_window_rv_empty(spark): ...
    # d0의 r은 None, d3의 rv5는 None(유효 r 3개 < 5×0.75), d4의 rv5는 RV
def test_missing_row_and_resume_day_are_null(spark): ...
    # d50 행을 빼면 d50 행은 없고(또는 r None), d51의 r도 None. d70의 rv20은 유효 19개로 계산돼 RV
def test_zero_volume_day_is_suspended(spark): ...
    # d50의 volume=0 이면 d50, d51의 r이 None
def test_y_valid_false_when_more_than_5_missing(spark): ...
    # 재개일도 결측이 되므로 행 k개를 빼면 결측은 k+1일이다.
    # d61~d65(5개) 행을 빼면 결측 6일(d61~d66) → d60의 y_valid is False. d61~d64(4개)만 빼면 결측 5일 → True
def test_less_than_60_trading_days_has_no_rows(spark): ...
    # 59일치만 있는 종목은 결과에 행이 없다
def test_y_empty_in_last_20_days(spark): ...
    # 마지막 20거래일(d80~d99)의 y는 None, y_valid is False (앞쪽 격자 행이 20개 미만)
def test_grid_stops_at_last_traded_date(spark): ...
    # 캘린더가 d0~d119이고 일봉이 d0~d99뿐이면 결과의 최대 date는 d99. d79의 y는 RV(앞쪽 20행 d80~d99가 다 있음)
def test_placeholder_row_is_not_the_grid_end(spark): ...
    # d100에 volume=0 행이 하나 더 있어도 build(prices, cal, market_as_of(prices))의 최대 date는 d99
```

- [ ] **Step 2: 실행해 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_features.py -q`
Expected: FAIL (`ModuleNotFoundError: features`)

- [ ] **Step 3: `features.market_as_of`, `features.build(prices, calendar, as_of) -> DataFrame` 구현**

종목별로 상장 첫날(그 종목 첫 행)부터 `as_of`까지의 캘린더 거래일 격자를 만들고 일봉을 왼쪽 조인한다. 캘린더는 2027-06-30까지 있어 끝을 자르지 않으면 미래 날짜가 격자에 들어가 정답 창이 짧은 행이 `y_valid`가 된다. 그날 행이 없거나 `volume = 0`이면 `close`를 비운다. `r`은 그날과 직전 격자일 `close`가 모두 있을 때만 계산한다(재개일은 직전 격자일 `close`가 비어 있어 자연히 빈다). `RV_n`은 직전 `n`행 창(`rowsBetween(-(n-1), 0)`)의 `count(r)`이 `ceil(0.75n)` 이상일 때 `sqrt(252 / count × sum(r²))`. `y`는 앞쪽 격자 행이 정확히 20개일 때만(`count(*)` over `rowsBetween(1, 20)` == 20) 그 창의 `sqrt(252 / count(r) × sum(r²))`, 아니면 비운다. `y_valid = y가 있고 count(r) >= 15`(결측 5일 이하). 유효 거래일(`close`가 있는 날)이 60일 미만인 종목은 뺀다. 결과에 격자만 있고 일봉이 없는 날의 행은 남기지 않는다.

`main`: `--market`(없으면 두 시장). silver `price_daily/market={m}`과 `{RAW}/ref/dt=*/calendar_{m}.csv`(가장 최근 dt, `silver._latest_csv` 재사용)를 읽어 `{GOLD}/features/market={m}`에 `overwrite`로 쓰고 행 수를 찍는다.

- [ ] **Step 4: 실행해 통과 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_features.py -q`
Expected: 9 passed

- [ ] **Step 5: `latest_partition` 테스트 작성** (`tests/test_common.py`)

```python
def test_latest_partition_picks_max(spark, tmp_path):
    # tmp/vol_forecast/as_of=2026-11-28/, as_of=2026-12-01/ 생성 → "2026-12-01"
def test_latest_partition_missing_path_is_none(spark, tmp_path):
    # 없는 경로 → None
def test_latest_partition_requires_market(spark, tmp_path):
    # as_of=2026-12-01/market=kr/, as_of=2026-11-28/market=us/ 생성
    # require="market=us" → "2026-11-28", require="market=kr" → "2026-12-01"
def test_market_as_of_skips_zero_volume(spark):  # tests/test_features.py에 둔다
    # 11-27 volume 100, 11-28 volume 0(자리표시) → "2026-11-27"
```

- [ ] **Step 6: `common.GOLD`, `common.MODEL`, `common.latest_partition` 구현**

Hadoop FileSystem `listStatus`로 하위 폴더 이름을 읽는다(`silver._fs`와 같은 방식). 새 잡(`features.py`, `train.py`, `predict.py`)은 `silver.py`처럼 `common`을 `main` 안에서 import한다(`common.py`는 import할 때 `os.environ["HDFS_URL"]`을 읽어서, 계산 함수 모듈이 맨 위에서 import하면 그 함수 테스트도 환경변수에 묶인다). `test_common.py`는 `common`을 직접 import하므로 `conftest.py` 맨 위에 `os.environ.setdefault("HDFS_URL", "file:///tmp")`를 넣는다.

- [ ] **Step 7: `load_service_db.py`의 `--as-of`와 시그니처 변경**

`main`에 `p.add_argument("--as-of")`를 더하고 `LOADERS[table](spark, market, args.full, args.as_of)`로 부른다. 기존 로더 5개는 `as_of: str | None` 인자를 받기만 한다. `_gold_as_of`를 위 인터페이스대로 둔다(gold 로더가 아직 없어 호출하는 곳은 Task 2와 B1에서 생긴다).

- [ ] **Step 8: 전체 Spark 테스트 통과 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`
Expected: 기존 테스트 포함 모두 passed

- [ ] **Step 9: 실제 데이터로 실행**

Run: `dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 /opt/project/pipelines/spark/features.py`
Expected: `features market=kr rows=…`, `features market=us rows=…`가 찍히고, 두 수의 합이 silver `price_daily` 행 수보다 약간 적다(60일 미만 종목 제외). 걸린 시간을 MR 설명에 적는다.

- [ ] **Step 10: 명세서 2.3·3.1 수정 후 커밋**

```bash
git add pipelines/spark/common.py pipelines/spark/features.py pipelines/spark/load_service_db.py pipelines/spark/tests docs/spec.md
git commit -m "feat(model): 변동성 피처 생성과 gold 경로 추가"
```

---

### Task 2: HAR 학습·예측과 `vol_forecast` 적재 (A2, JMC-36, `feature/model-har-forecast`)

**Files:**
- Create: `pipelines/spark/train.py`, `pipelines/spark/predict.py`
- Modify: `pipelines/spark/load_service_db.py` (`vol_forecast` 함수, `LOADERS`·`LOAD_ORDER`)
- Test: `pipelines/spark/tests/test_har.py`
- Modify: `docs/spec.md` 3.1(HAR 예측값에 편의 보정을 하지 않는다, 레버리지·인버스 ETF는 학습에서 뺀다)

**Interfaces:**
- Consumes: `features.build`의 출력 열, `common.GOLD`·`MODEL`·`latest_partition`, `load_service_db._gold_as_of`
- Produces:
  - `train.fit_har(df: DataFrame) -> list[float]`: 입력 열 `rv5, rv20, rv60, y`(모두 양수), 반환 `[b0, b1, b2, b3]`
  - `train.qlike(df: DataFrame, y: str, yhat: str) -> float`, `train.rmse(df, y, yhat) -> float`
  - `train.walk_forward(rows: DataFrame, first_test_year: int = 2019, gap: int = 20) -> list[dict]`: 입력은 `training_rows`의 출력. 원소 `{"method", "test_year", "train_end", "n", "qlike", "rmse"}`, `method`는 `har@1`·`rv20@1`, `train_end`는 그 시험 연도 학습 표본의 마지막 `date`(문자열)
  - `train.training_rows(feat: DataFrame, instrument: DataFrame, cutoff: str) -> DataFrame`: `y_valid`, `rv5·rv20·rv60·y`가 모두 0보다 큰 행(종가가 며칠 같으면 0이 나오고 `log(0)`은 null이라 `XᵀX`가 깨진다), `leveraged`가 아닌 종목, `date`가 `cutoff`보다 20거래일 이상 앞선 행. 거래일은 그 시장 `features`의 고유 날짜로 센다
  - 모델 파일 `{MODEL}/{market}/har/current.json` = `{"b": [b0,b1,b2,b3], "trained_through": "YYYY-MM-DD", "method": "har@1"}`
  - `gold/model_eval/market={m}/` 열 `market, method, test_year, train_end, n, qlike, qlike_med, rmse, trained_at` (덮어쓰기)
  - `predict.predict(feat_day: DataFrame, coef: list[float] | None, as_of: str) -> DataFrame`: 출력 열 `market, symbol, as_of, sigma_ann, method` (**B와의 약속**)
  - `gold/vol_forecast/as_of={as_of}/market={m}/`
  - `load_service_db.vol_forecast(spark, market, full, as_of) -> None`

- [ ] **Step 1: 실패하는 테스트 작성** (`tests/test_har.py`)

```python
def test_fit_har_recovers_known_coefficients(spark):
    # ln y = 0.1 + 0.2 ln rv5 + 0.3 ln rv20 + 0.4 ln rv60 를 오차 없이 만족하는 행 50개 → 계수 abs 1e-6
def test_qlike_zero_when_perfect(spark):
    # y == yhat → 0.0; y=0.2, yhat=0.1 한 행 → 4 - ln 4 - 1
def test_training_rows_drop_last_20_trading_days_and_leveraged(spark):
    # 거래일 d0..d99, cutoff=d89 → 최대 date는 d69(d80 이후는 y가 원래 없어 cutoff=d99로는 필터를 검증하지 못한다). leveraged=True 종목 행은 없다. y_valid False 행도 없다
def test_training_rows_drop_zero_rv(spark):
    # rv5 == 0 인 행은 결과에 없다
def test_walk_forward_gap_and_years(spark):
    # 2016-01~2020-12 합성 피처 → test_year {2019, 2020} 각각 har@1, rv20@1 두 행.
    # 2019 행의 train_end는 2019년 첫 거래일보다 20거래일 이상 앞선다(합성 날짜 목록에서 인덱스 차 ≥ 20)
def test_predict_uses_har_then_rv20_then_drops(spark):
    # coef=[0,0,1,0](ŷ = rv20과 같음)일 때 세 RV가 있는 종목 → method "har@1".
    # rv60만 None인 종목 → "rv20@1", sigma_ann == rv20. rv20 None → 행 없음
    # rv5 == 0 인 종목 → "rv20@1"(har 안 씀). rv20 == 0 이고 rv60 None → 행 없음(sigma_ann은 NOT NULL·양수)
def test_predict_without_model_is_all_rv20(spark):
    # coef=None → 모든 행 "rv20@1"
def test_predict_output_columns_are_the_contract(spark):
    # 열 순서와 이름 == ["market","symbol","as_of","sigma_ann","method"], as_of는 date 형
```

- [ ] **Step 2: 실행해 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_har.py -q`
Expected: FAIL (`ModuleNotFoundError: train`)

- [ ] **Step 3: `train.py` 구현**

`fit_har`: `x = [1, ln rv5, ln rv20, ln rv60]`, `t = ln y`로 두고 Spark `agg`로 `XᵀX`의 10개 원소(대칭)와 `Xᵀt` 4개를 한 번에 합한 뒤 드라이버에서 `numpy.linalg.solve`. HAR 예측값은 `exp(b·x)`(편의 보정 없음). `walk_forward`: 시험 연도 `Y`마다 학습 = `date`가 `Y`년 첫 거래일보다 `gap`거래일 이상 앞선 행(2016년부터), 시험 = `Y`년 행 중 `y_valid`이고 세 RV가 있는 행. 두 방법을 같은 시험 행에서 잰다(`rv20@1`의 예측값은 그날 `rv20`). 시험 행이 없는 해는 건너뛴다. `main`: `--market`, `--as-of`(없으면 `features.market_as_of`). 표본은 `training_rows`, `walk_forward` 결과를 `model_eval`에 쓰고, 전체 표본으로 다시 적합한 계수를 `current.json`에 쓴다(JSON은 드라이버에서 Hadoop FileSystem `create`로 쓴다).

- [ ] **Step 4: `predict.py` 구현**

`predict`: `coef`가 있고 세 RV가 모두 0보다 크면 `exp(b·x)`, `har@1`. 아니면 `rv20 > 0`이면 그대로, `rv20@1`. 둘 다 아니면 뺀다. `main`: `--market`, `--as-of`(없으면 `features.market_as_of`). features에서 `date == as_of` 행만 읽고, `current.json`이 없으면 `coef=None`. `{GOLD}/vol_forecast/as_of={as_of}/market={m}`에 `overwrite`.

- [ ] **Step 5: 실행해 통과 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`
Expected: 모두 passed

- [ ] **Step 6: `load_service_db.vol_forecast` 구현**

`_gold_as_of(spark, "vol_forecast", market, as_of)`가 `None`이면 `print(f"vol_forecast market={market} skipped: no gold")` 후 반환. 아니면 그 파티션을 `stg_vol_forecast_{market}`에 쓰고 `batch_instrument`와 조인해 `INSERT … ON CONFLICT (instrument_id, as_of) DO UPDATE SET sigma_ann = EXCLUDED.sigma_ann, method = EXCLUDED.method`, `stg` 삭제. 오래된 `as_of`는 지우지 않는다(명세서 2.5). `LOADERS`에 등록하고 `LOAD_ORDER` 끝에 `"vol_forecast"`를 더한다.

- [ ] **Step 7: 실제 데이터로 끝까지 실행**

```bash
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/train.py
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/predict.py
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/load_service_db.py --table vol_forecast
```

확인 쿼리:

```sql
select i.market, v.as_of, v.method, count(*), round(avg(v.sigma_ann)::numeric, 3)
from batch_vol_forecast v join batch_instrument i on i.id = v.instrument_id
group by 1, 2, 3 order by 1, 3;
```

Expected: 두 시장 모두 `market_as_of`(거래량이 0보다 큰 최신 날짜)의 `har@1` 행이 대부분이고, 평균 `sigma_ann`이 0.2~0.6 사이. `model_eval`의 연도별 QLIKE에서 `har@1`과 `rv20@1`을 비교한 표를 MR 설명에 붙인다(생존 편향 한 줄 포함).

- [ ] **Step 8: 명세서 3.1 수정 후 커밋**

```bash
git add pipelines/spark/train.py pipelines/spark/predict.py pipelines/spark/load_service_db.py pipelines/spark/tests/test_har.py docs/spec.md
git commit -m "feat(model): HAR 학습·예측과 vol_forecast 적재 추가"
```

MR을 올린 뒤 정훈 님에게 `gold/vol_forecast`가 실제로 생겼다고 알린다(B1의 `s_vol`이 채워진다).

---

## 내가 정한 것 (사용자가 따로 고르지 않은 부분)

- 계산 함수는 DataFrame을 받는 순수 함수로 두고, HDFS 읽기·쓰기는 `main`에만 둔다. 로컬 Spark 테스트로 식을 확인하기 위해서다.
- 브랜치 이름: `feature/model-features`, `feature/model-har-forecast`.
- 거래일 격자는 종목 첫 행 이후의 캘린더 날짜로 만든다(상장 전 날짜를 결측으로 세지 않는다).
- `train`의 기본 cutoff는 `market_as_of`(거래량이 0보다 큰 최신 날짜), 학습은 그보다 20거래일 앞까지.
- 모델 JSON은 드라이버에서 Hadoop FileSystem으로 쓴다.
- 실제 실행 확인의 기대 범위(평균 `sigma_ann` 0.2~0.6)는 상식적 범위로 잡은 것이다. 벗어나면 원인을 찾아 MR에 적는다.

## 이 계획에 없는 것

- B1·B2(위험 점수, DAG 연결). 이정훈 담당이고 B 계획서에 있다.
- LightGBM 등 다른 방법과 피처, DM 검정, 채택 판정(병행 ML).
- 과거 `as_of`의 예측 소급.
