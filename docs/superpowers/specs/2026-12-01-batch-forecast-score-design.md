# 2단계 뒷부분 설계: 피처·변동성 예측·위험 점수

작성 2026-12-01 · 근거 `docs/spec.md` 1장, 2.3~2.5, 3.1, 3.2, 4.2, 6장 · 앞 단계 `docs/superpowers/specs/2026-11-19-initial-batch-pipeline-design.md` · 상태: 승인(2026-12-01) · 구현 계획 `docs/superpowers/plans/2026-12-01-batch-forecast-score-a.md`(A 담당분), `docs/superpowers/plans/2026-12-01-batch-forecast-score-b.md`(B 담당분)

## 1. 의도

초기 단계가 원천 → HDFS raw → silver → 서비스 DB 경로를 세웠다. 이번에는 그 위에 종목 단위 위험 계산을 얹어, 서비스 DB에 두 시장의 예측 변동성과 위험 점수가 매일 들어오게 한다. 3단계의 포트폴리오 위험도(`risk/calc.py`)와 화면은 모두 이 두 표를 읽으므로 이것이 명세서 6장 2단계의 마지막 조각이다.

명세서 6장은 "2단계에서 `har`만으로도 서비스 전체가 돌아가게" 하라고 한다. LightGBM과 다른 기준선 비교는 `model/`의 병행 ML 몫이고, 여기서는 그것이 나중에 `method`만 바꿔 끼울 수 있는 자리를 만든다.

## 2. 목표와 범위

**목표 (완료 기준)**

1. `bootstrap` DAG를 수동으로 한 번 돌리면 silver 뒤로 `features` → `train` → `predict` → `risk_score` → `load_service_db`가 이어서 돌고, 서비스 DB에 두 시장의 `batch_vol_forecast`와 `batch_risk_score`가 silver 일봉의 최신 거래일(`as_of`)로 들어 있다(명세서 2.5 완료 기준에서 `batch_cluster`를 뺀 것. 군집은 4단계).
2. `daily_kr`, `daily_us` DAG가 silver 뒤로 `features` → `predict` → `risk_score` → `load_service_db`를 돌아 그날 `as_of`의 행을 더한다.
3. `gold/model_eval`에 시장별 `rv20`과 `har`의 워크포워드 QLIKE·RMSE가 시험 연도별로 남는다.
4. 위험 점수가 있는 종목(`insufficient`가 아닌 종목)은 `total`과 `grade`가 비어 있지 않다.

**이번 단계에서 만드는 것**

| 층 | 표·파일 |
| --- | --- |
| gold | `features`, `vol_forecast`, `risk_score`, `model_eval` |
| 모델 | `/lake/model/{market}/har/` (계수 JSON) |
| 서비스 DB 적재 | `batch_vol_forecast`, `batch_risk_score` (표는 초기 단계 마이그레이션에 이미 있다) |

**비목표 (다음 단계)**

- LightGBM, EWMA, GARCH, SHAR, HAR-RV-J와 그 비교(병행 ML, `model/`). DM 검정과 채택 판정도 그때 붙인다.
- LightGBM 전용 피처(시장 지수·VIX·환율·업종·공시 피처). `features`에는 HAR과 rv20에 필요한 열만 만든다.
- `fundamentals`, `cluster`, `cluster_candidates`, `publish_ref`, `index_es` 잡
- `monthly_train` DAG(6단계). 이번에는 `train`을 `bootstrap`에서만 돌린다.
- 위험 점수 하락 갈래의 예비 후보(MES, 하락 비중, CVaR) 채택 절차(`model/`)
- 분위수 예측(확장)
- 과거 `as_of`의 예측·점수 소급. `bootstrap`은 최신 `as_of` 하루치만 만들고, 이력은 그 뒤 매일 쌓인다. 명세서 5장 화면에 예측 변동성 추이 차트가 없어서다.

**하지 말 것**

- 정훈 님이 작업 중인 JMC-34(`feature/collect-etf-shares`)의 범위를 건드리지 않는다: `pipelines/collect/` 전체(`etf_category.csv`, `kis_prices.py` 포함). 이번 잡들은 silver만 읽는다.
- 배치 표 정의를 바꾸지 않는다. 바꿔야 하면 명세서 4.2와 마이그레이션을 같은 MR에서 고치고 상대에게 알린다.
- Spark가 배치 표를 `overwrite`로 쓰지 않는다(초기 단계와 같다).
- 화면용 문구나 판정을 만들지 않는다. 숫자와 `method`만 쓴다(명세서 1장 표현 원칙).

## 3. 제약

- 일봉 silver는 두 시장 합쳐 약 2천만 행이다. `features`는 매일 전 기간을 다시 계산한다(명세서 2.5).
- 정답값 `y_t`는 `t` 다음 20거래일을 쓴다. 그래서 최근 20거래일 행은 정답이 없고, 학습은 `as_of` 기준 20거래일 앞까지만 쓴다.
- 유니버스는 현재 상장 종목뿐이다(생존 편향). `model_eval`을 해석할 때 함께 적는다.
- 개발 PC 두 대(Windows + Docker Desktop)에서 `batch` 프로필로 돈다. 클러스터는 Spark 워커 1개다.
- 작업 하나 = 노션 카드 하나 = 브랜치 하나 = MR 하나. 한 브랜치는 한 사람만 쓴다.

## 4. 접근안

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| 1. 잡 단위로 나누기 | A는 예측 줄기(`features` → `train` → `predict` → 적재), B는 점수와 연결(`risk_score` → 적재 → DAG). 둘을 잇는 약속은 `gold/vol_forecast`의 열 하나 | 위험 점수 다섯 갈래 중 예측이 필요한 것은 가격 변동 하나라, 두 사람이 처음부터 동시에 진행한다 | 끝까지 이어 보는 시점이 마지막 DAG 연결이다 |
| 2. 한 줄기 먼저 | 한 사람이 rv20 예측 → 가격 변동 갈래만 있는 점수 → 적재 → `bootstrap`까지 얇게 뚫은 뒤 나눈다(초기 단계 방식) | 끝까지 이어진 결과를 일찍 본다 | 한 줄기가 뚫릴 때까지 다른 사람이 기다린다. Airflow → Spark → HDFS → DB 경로는 초기 단계에서 이미 검증해 얻는 것이 작다 |
| 3. 시장별로 나누기 | 한 사람이 `kr`, 한 사람이 `us`의 전 과정 | 서로 기다리지 않는다 | 같은 계산식을 두 번 짜고 같은 파일을 동시에 고친다 |

**선택: 1안.** 사용자가 골랐다. 마지막 연결 때 터질 위험은, 둘 사이의 약속(5.2의 `gold/vol_forecast` 열)을 이 문서에 고정하고 B가 그 모양의 시험 데이터로 먼저 검증하는 것으로 줄인다.

## 5. 구성

### 5.1 데이터 흐름

```
silver/price_daily ─┬─ features.py → gold/features (전 기간, 매일 덮어씀)
                    │       ├─ train.py   → /lake/model/{market}/har/  + gold/model_eval
                    │       └─ predict.py → gold/vol_forecast/as_of=…
                    │                               │
silver/instrument ──┤                               ▼
silver/financial_q ─┼──────────────────── risk_score.py → gold/risk_score/as_of=…
silver/event ───────┘                               │
                     load_service_db.py ◀───────────┘  → batch_vol_forecast, batch_risk_score
```

- 모든 잡은 기존 잡과 같이 `--market`(없으면 두 시장)을 받는다. `train`, `predict`, `risk_score`는 `--as-of`도 받고, 없으면 그 시장 silver 일봉에서 **거래량이 0보다 큰 행이 있는 최신 날짜**다. 미국 일봉을 한국 낮에 받으면 거래량 0인 자리표시 행이 마지막에 붙기 때문이다(`pipelines/collect/CLAUDE.md`). `features`의 날짜 격자도 이 날짜에서 끝난다.
- 레이크 경로 상수 `GOLD = {HDFS_URL}/lake/gold`, `MODEL = {HDFS_URL}/lake/model`을 `pipelines/spark/common.py`에 더한다(A1이 더한다).

### 5.2 gold 표

| 표 | 경로 | 열 |
| --- | --- | --- |
| `features` | `gold/features/market={kr,us}/` | market, symbol, date, r, rv5, rv20, rv60, y, y_valid |
| `vol_forecast` | `gold/vol_forecast/as_of=YYYY-MM-DD/market={kr,us}/` | market, symbol, as_of, sigma_ann, method |
| `risk_score` | `gold/risk_score/as_of=YYYY-MM-DD/market={kr,us}/` | market, symbol, as_of, total, grade, s_vol, s_drawdown, s_liquidity, s_financial, s_event, new_listing, insufficient, method |
| `model_eval` | `gold/model_eval/market={kr,us}/` | market, method, test_year, train_end, n, qlike, qlike_med, rmse, trained_at |

- **`vol_forecast`가 A와 B의 약속이다.** 열 이름·형(sigma_ann은 연환산 소수, 예: 0.32)·경로를 바꾸려면 상대와 먼저 정하고 이 문서를 고친다.
- `features`는 명세서 2.3의 `gold/{table}/as_of=…`를 따르지 않는다. 매일 전 기간을 다시 계산하는 2천만 행을 날짜마다 복사하면 HDFS가 빠르게 찬다. silver처럼 시장별 한 벌을 덮어쓴다(9절).

### 5.3 피처 (`features.py`, A1)

- `r_t = ln(C_t / C_{t−1})`. `C_{t−1}`은 그 종목의 직전 거래일 종가다. 직전 거래일은 `ref`의 `calendar_{market}.csv`로 정한다.
- **거래정지 처리(명세서 3.1)**: 캘린더상 거래일인데 그 종목의 행이 없거나 `volume = 0`이면 거래정지일로 보고 `r`을 비운다. 재개일의 `r`도 비운다(직전 종가가 정지 전 날짜라 여러 날 변동이 한 날에 몰린다).
- `RV_n = sqrt(252 / n_valid × Σ r²)`, 창은 그 종목의 최근 `n`거래일(`n` = 5, 20, 60), `n_valid`는 창 안의 비어 있지 않은 `r` 수. `n_valid`가 `n`의 75%보다 적으면 비운다.
- `y_t`는 `t+1 … t+20`에 같은 식이고, 앞쪽 거래일이 20일 모두 격자 안에 있을 때만 만든다. `y_valid`는 그 창의 결측이 5일 이하일 때 참(명세서 3.1). 거래일 60일 미만 종목은 행을 만들지 않는다.

### 5.4 학습과 예측 (`train.py`, `predict.py`, A2)

- **HAR**: `ln y = b0 + b1·ln RV5 + b2·ln RV20 + b3·ln RV60`. 시장별 전 종목 합동 OLS. 2천만 행을 드라이버로 모으지 않도록, Spark에서 `XᵀX`(4×4)와 `Xᵀy`를 집계하고 드라이버에서 numpy로 푼다.
- **학습 표본**: `y_valid`이고 네 값이 모두 0보다 큰 행(종가가 며칠 같으면 RV가 0이 되고 로그를 취할 수 없다), 날짜가 `as_of`보다 20거래일 이상 앞선 행. 레버리지·인버스 ETF(`instrument.leveraged`)는 학습과 `model_eval`에서 빼고 예측만 한다. 변동성 구조가 기초지수의 배수라 합동 계수를 끌고 간다. 나머지 ETF는 넣는다. `model/`의 비교도 이 표본 정의를 따른다.
- **워크포워드(명세서 3.1)**: 학습은 2016년부터 확장 창, 시험은 2019년부터 한 해씩. 학습 끝과 시험 시작 사이에 20거래일을 비운다. 시험 연도마다 `har`과 `rv20`(예측값 = 그날의 `rv20`)의 QLIKE·RMSE를 `model_eval`에 쓴다. HAR 예측값은 `exp(ŷ_ln)`이다(로그 정규 편의 보정은 하지 않는다. 9절).
- **모델 파일**: 전 기간으로 다시 적합한 계수를 `/lake/model/{market}/har/current.json`에 쓴다(`{"b": [...], "trained_through": "YYYY-MM-DD", "method": "har@1"}`). `current`를 고르는 채택 판정은 LightGBM이 들어올 때 붙인다.
- **예측**: `as_of` 날짜의 `features` 행으로 전 종목 `sigma_ann`을 낸다. `current.json`이 있고 세 RV가 모두 0보다 크면 `har@1`, 아니면 `rv20`이 0보다 크면 `rv20@1`, 둘 다 아니면 행을 만들지 않는다(명세서 2.5. `sigma_ann`은 DB에서 NOT NULL이다).

### 5.5 위험 점수 (`risk_score.py`, B1)

> 이 절은 처음 설계다. 이벤트 갈래는 뒤에 갈래에서 빠지고 총점에 더하는 페널티 항이 됐다(`method = "pct4+dil@1"`, `2026-12-02-dilution-penalty-design.md`). 지금 기준은 명세서 3.2다.

명세서 3.2를 그대로 따른다. 모든 원값은 `as_of`까지의 데이터로만 만든다.

| 갈래 | 원값 | 입력 |
| --- | --- | --- |
| 가격 변동 `s_vol` | `sigma_ann` | `gold/vol_forecast/as_of=…` |
| 하락 `s_drawdown` | 최근 252거래일 종가의 최대 낙폭 | silver `price_daily` |
| 유동성 `s_liquidity` | 최근 60거래일 평균 `value`의 로그. 낮을수록 위험이라 부호를 뒤집어 순위를 매긴다 | silver `price_daily` |
| 재무 `s_financial` | 부채비율 백분위와 연속 영업적자 분기 수 백분위의 평균. 금융업(`sector = '금융'`)은 두 하위 지표 모두 금융업끼리. 업종이 비어 있으면 비금융으로 본다 | silver `financial_q`, `instrument` |
| 이벤트 `s_event` | 최근 365일 `event_type = 'dilution'` 건수 | silver `event` |

- **대상 종목**: silver `instrument`(현재 유니버스)의 그 시장 종목 전부. 주식과 ETF(레버리지 포함)를 한 순위에 넣는다. 포트폴리오에 둘이 섞여 들어가므로 같은 잣대여야 한다(명세서 3.2 "같은 시장 종목 중"). `instrument`에 없는 일봉(상장폐지 종목의 옛 파일)은 뺀다. `as_of`에 일봉이 없는 종목(거래정지 중)도 그날까지의 자료로 점수를 낸다.
- 백분위 = `(최소 순위 − 1) ÷ (N − 1) × 100`, 같은 시장 안에서. `N`은 그 갈래에 값이 있는 종목 수이고 `insufficient` 종목은 넣지 않는다. 동점은 같은 점수, 이벤트 0건은 0점. Spark `rank()`가 최소 순위를 준다.
- 부채비율 = `liabilities / equity`, `period_end ≤ as_of`인 가장 최근 분기. 자본이 0 이하면 부채비율 백분위를 100으로 둔다. 연속 영업적자 분기 수 = 가장 최근 분기부터 거슬러 `op_income < 0`이 이어진 분기 수.
- 재무의 두 하위 지표 중 하나만 있으면 있는 것 하나로 재무 갈래를 낸다(미국 금융사는 `op_income`이 대개 비어 있다). 가장 최근 분기의 `period_end`가 `as_of`보다 18개월 넘게 앞서면 재무 자료가 없는 것으로 본다.
- ETF(`is_etf`)는 재무·이벤트 갈래를 비운다. 재무 자료가 없는 주식도 그 갈래만 비운다.
- 총점 = 값이 있는 갈래의 평균. 등급 `grade` = 1(0~20) … 5(80~100), 경계값은 위 등급으로 올린다(20.0은 2).
- 플래그: 거래일 60일 미만은 `insufficient`(점수 전부 비움. 일봉이 하나도 없는 종목도 여기에 든다), 252일 미만은 `new_listing`(가용 기간으로 계산). 거래일은 피처(5.3)와 같은 **유효 거래일**(종가가 있고 거래량이 0보다 큰 날)로 센다. `method = "pct5@1"`.
- **`vol_forecast`가 아직 없으면** `s_vol`을 비우고 나머지 네 갈래로 총점을 낸다. 그래서 B1은 A2보다 먼저 병합해도 된다.

### 5.6 서비스 DB 적재 (`load_service_db.py`)

초기 단계 구조(표마다 함수, `LOADERS`·`LOAD_ORDER` 등록, `stg_*`에 쓴 뒤 SQL로 병합)를 그대로 쓴다. 두 함수 모두 `instrument` 뒤에 돈다.

| 함수 | 만드는 사람 | 방식(명세서 2.5) |
| --- | --- | --- |
| `vol_forecast` | A2 | 그 `as_of`의 gold를 `(instrument, as_of)`로 upsert. 오래된 `as_of`도 지우지 않는다(차트에 쓴다) |
| `risk_score` | B1 | 그 `as_of`를 upsert하고, 그 시장에서 30일보다 오래된 `as_of`는 지운다 |

`load_service_db.py`는 지금 gold를 읽는 함수가 없고, 로더 시그니처는 `(spark, market, full)`이다. A2와 B1이 동시에 고치다 부딪히지 않도록 **A1이 먼저 바탕을 깐다**.

- `main`에 `--as-of`를 더하고, 로더 시그니처를 `(spark, market, full, as_of)`로 바꾼다. 기존 다섯 로더는 `as_of`를 받기만 하고 쓰지 않는다.
- gold 표의 `as_of`를 정하는 도우미(`--as-of`가 없으면 그 표 경로에서 **그 시장 폴더가 있는** 가장 최근 `as_of=` 파티션)를 둔다. 두 시장의 최신 거래일은 흔히 하루씩 달라서, 시장을 가리지 않고 고르면 한 시장이 조용히 건너뛰어진다.
- gold 경로가 아직 없으면 그 로더는 메시지를 찍고 건너뛴다(실패시키지 않는다). B1이 A2보다 먼저 병합된 상태에서도 `daily_*`가 돌게 하기 위해서다.

A2와 B1은 그 위에 자기 함수와 등록 한 줄만 더한다.

### 5.7 DAG (`pipelines/dags/`, B2)

| DAG | 바뀐 태스크 순서 |
| --- | --- |
| `bootstrap` | … → `silver` → `features` → `train` → `predict` → `risk_score` → `load_service_db --full` |
| `daily_kr`, `daily_us` | … → `silver` → `features` → `predict` → `risk_score` → `load_service_db` (각 잡에 `--market`) |

초기 단계 설계 5.5의 "다음 단계 태스크는 `load_service_db` 앞에 끼워 넣는다"를 따른다. 명세서 2.4의 `publish_ref`, `index_es`는 이번에 붙이지 않는다.

## 6. 작업 순서와 분담

A는 강지환, B는 이정훈이다. 번호가 카드·브랜치·MR 하나다.

| 구간 | A (지환) | B (정훈) |
| --- | --- | --- |
| 앞 | A1. `features.py`, `common.py`의 `GOLD`·`MODEL`, `load_service_db.py`의 `--as-of` 바탕(5.6) (JMC-35) | (JMC-34 마무리) |
| 가운데 | A2. `train.py`, `predict.py`, `load_service_db.py`의 `vol_forecast` (JMC-36) | B1. `risk_score.py`, `load_service_db.py`의 `risk_score` (JMC-37) |
| 뒤 | | B2. `bootstrap`·`daily_kr`·`daily_us` DAG 연결 (JMC-38) |

**순서 의존**

- A2는 A1이 `develop`에 합쳐진 뒤 시작한다.
- B1은 A1이 합쳐진 뒤 시작한다(`common.py`의 `GOLD`를 쓴다). A2와는 동시에 진행하고, A2보다 먼저 병합해도 된다(5.5).
- B2는 A2와 B1이 모두 합쳐진 뒤 시작한다.
- JMC-34와는 의존이 없다.

**부딪히는 곳**

- `common.py`: A1만 고친다. B는 A1을 rebase해 쓴다.
- `load_service_db.py`: `main`과 시그니처는 A1만 고친다. A2는 `vol_forecast`, B1은 `risk_score` 함수만 더하고 `LOADERS`·`LOAD_ORDER`에 한 줄씩 넣는다. 나중에 올리는 쪽이 rebase로 맞춘다.
- `pipelines/dags/`: B2만 고친다.
- `gold/vol_forecast`의 열: 5.2가 기준이다. 바꾸면 상대에게 먼저 알린다.

**시험**

- 기존과 같이 `pipelines/spark/tests/`에 로컬 Spark(`conftest.py`)로 작은 입력을 만들어 계산을 확인한다. 피처는 거래정지·재개일 결측, 점수는 동점·금융업·자본 0 이하·ETF를 따로 확인한다.
- B2는 기존 `pipelines/dags/tests/`에 태스크 순서 확인을 더한다.

## 7. 내가 정한 것 (사용자가 따로 고르지 않은 부분)

- `features`에는 HAR·rv20에 필요한 열만 만든다. LightGBM 피처는 병행 ML 때 같은 표에 열을 더한다.
- 거래정지일 판정: 캘린더상 거래일인데 행이 없거나 거래량 0. 재개일 수익률도 비운다.
- RV 창의 결측 허용: 창 길이의 25%까지.
- HAR은 Spark에서 `XᵀX`를 집계해 드라이버에서 푼다(Spark ML의 회귀를 쓰지 않는다. 계수 4개를 위해 파이프라인을 세울 이유가 없다).
- HAR 예측값에 로그 정규 편의 보정을 하지 않는다. QLIKE로 rv20과 비교해 보고 필요하면 `har@2`로 바꾼다.
- `features`는 `as_of` 파티션 없이 덮어쓴다.
- `train`은 이번에 `bootstrap`에서만 돈다. 그 뒤 계수는 다음 `bootstrap`이나 6단계 `monthly_train`까지 그대로다.
- 위험 점수 `method`는 `pct5@1`, 예측은 `har@1`·`rv20@1`.
- 등급 경계는 위 등급으로 올린다.
- 위험 점수 순위에 주식과 ETF(레버리지 포함)를 함께 넣고, `insufficient`는 `N`에서 뺀다. 거래정지 중인 종목도 점수를 낸다.
- 재무 하위 지표가 하나만 있으면 그것으로 갈래를 내고, 18개월 넘은 재무는 없는 것으로 본다.
- HAR 학습·평가에서 레버리지·인버스 ETF를 뺀다.
- `load_service_db.py`의 `--as-of`와 시그니처 변경을 A1이 먼저 하고, gold가 없으면 건너뛴다.
- 과거 `as_of`를 소급하지 않는다.
- 기본 `as_of`는 거래량이 0보다 큰 행이 있는 최신 날짜(미국 자리표시 행을 피한다). RV가 0인 행은 학습과 HAR 예측에 쓰지 않는다.

## 8. 만드는 사람에게 맡기는 것

- 윈도 함수의 파티션·정렬 방식과 셔플 파티션 수. 2천만 행이 워커 1개에서 도는 시간을 보고 정한다.
- 캘린더와 일봉을 맞추는 방법(종목별 상장일 이후 거래일 격자를 만들지, 직전 거래일 열만 붙일지).
- `model_eval`과 모델 JSON을 쓰는 방법(Spark로 쓸지, HDFS 클라이언트로 쓸지).
- 최대 낙폭을 계산하는 방법(누적 최대 윈도 등).
- 시험 데이터의 크기와 모양.

## 9. 명세서와 달라지는 점

구현하면서 `docs/spec.md`를 같이 고친다.

- 2.3: `gold/features`와 `gold/model_eval`은 `as_of` 파티션 없이 시장별 한 벌을 덮어쓴다는 예외, `vol_forecast`·`risk_score`는 `as_of=` 아래에 `market=` 하위 폴더를 둔다는 것(A1).
- 2.4: `bootstrap`이 `train`을 한 번 돈다는 것, 일일 DAG에서 `publish_ref`·`index_es`는 해당 단계에서 붙인다는 주석(B2).
- 3.1: 거래정지일 판정 기준과 RV 창의 결측 허용(A1), HAR 예측값의 편의 보정 여부와 레버리지·인버스 ETF를 학습·평가에서 뺀다는 것(A2).
- 3.2: 등급 경계값 처리, 재무 자료가 없는 주식은 재무 갈래를 비운다는 것, 순위 대상(주식·ETF 한 순위)과 `N`에서 `insufficient`를 뺀다는 것, 재무 하위 지표가 하나만 있을 때의 처리와 18개월 기준, `insufficient`·`new_listing`의 거래일은 유효 거래일(거래량 > 0)로 센다는 것(B1).
