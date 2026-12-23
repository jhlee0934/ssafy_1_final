# DAG 일정 정리 설계 (JMC-71)

## 목적

명세서 2.4의 DAG 가운데 아직 없는 `monthly_train`, `quarterly_fin`, `tick_archive`를 만들어 손으로 돌리거나 `bootstrap`에서만 도는 부분을 없앤다. 함께 명세서 3.1의 채택 기준(지금 `train.py`는 검증 결과와 상관없이 `current.json`을 덮어쓴다)을 코드로 옮긴다.

## 결정

### 1. 채택 기준 (`train.py`)

- 워크포워드 시험 행 전체(2019년~)로 HAR(`har@1`)과 기준선(`rv20@1`)의 QLIKE 평균을 낸다. `train.py`가 내는 기준선은 `rv20` 하나라 이것이 '최선 기준선'이다.
- DM 검정: 날짜마다 두 방법의 QLIKE 횡단면 평균 차 `d_t = L_har − L_rv20`를 만들고, Newey-West(Bartlett, 시차 20) 장기분산으로 `DM = mean(d) / sqrt(LRV / T)`. 단측 p = Φ(DM)(HAR이 나으면 `d`가 음수).
- 통과(`QLIKE_har < QLIKE_rv20`이고 p < 0.05)하면 `current.json`을 쓴다. **통과하지 못하면 `current.json`을 지운다**(사용자 결정 A, 2026-12-22). `predict.py`는 모델 파일이 없으면 rv20으로 낸다(이미 있는 동작).
- 판정은 `/lake/model/{market}/har/last_eval.json`(`qlike_har, qlike_rv20, dm, p, adopted, trained_through, trained_at`)에 남긴다. 연도별 지표는 지금처럼 `gold/model_eval`.
- `bootstrap`도 같은 `train.py`라 같은 기준을 탄다.

대안: 못 넘으면 지난 모델 유지(B). 명세서 3.1("통과하지 못하면 최선 기준선")과 어긋나고, 기준을 못 넘은 모델이 계속 서비스되어 고르지 않았다.

### 2. `monthly_train`

- `train`(두 시장) 한 태스크. 검증 지표 기록과 채택은 `train.py` 안에서 한다(태스크를 나누면 후보 계수를 HDFS에 한 번 더 써야 한다).
- 일정: **매월 첫 일요일 13:00 KST** (`0 13 * * 0#1`). 명세서의 '첫 토 12:00'은 `daily_us`(토 08:00, 3시간 넘게 silver를 덮어쓴다)와 겹친다. `monthly_cluster`(첫 일 10:00)를 일요일로 옮긴 것과 같은 이유이고, 군집이 끝날 시간을 둔다.
- 새 계수는 다음 일간 `predict`부터 쓰인다. 학습 직후 예측을 다시 돌리지 않는다.

### 3. `quarterly_fin`

- 순서: `filing_week`(ShortCircuit) → `kr_dart financials`, `us_sec all`(수집은 나란히. silver부터는 두 시장이 다 올라와야 돈다) → `kis_quotes kr`, `kis_quotes us` → `raw_upload kr`, `raw_upload us` → `silver`(두 시장) → `fundamentals` → `load_fundamentals`.
  - 명세서 표에는 `raw_upload`가 빠져 있지만 silver가 HDFS raw를 읽으므로 넣는다.
  - `us_sec all`은 재무 zip(companyfacts)과 공시 이력을 함께 받는다. 재무만 받는 모드가 없고 `download`가 두 zip을 다 받는다.
- 일정: 매주 **일 18:00 KST**에 깨어나 **분기 공시 마감 다음 주**(4/1~7, 5/16~22, 8/15~21, 11/15~21)에만 돈다. 7일 창마다 일요일이 하나라 분기에 한 번이다. 국내 마감(사업보고서 3/31, 분기 5/15·8/14·11/14)을 기준으로 잡았고, 미국 10-K·10-Q 마감은 그보다 앞서 이때 이미 공개돼 있다. 손으로 누른 회차는 날짜와 상관없이 돈다(`monthly_etf`와 같은 규칙).
- 처음 잡았던 월 10:00은 버렸다: `kis_quotes`는 장중이면 멈춰(현재가가 종가가 아니다) 국내 장중인 월요일 오전에는 늘 실패한다. 평일 장 마감 뒤는 `daily_kr`(18:30)이 silver를 덮어써 겹친다. 일요일은 일간 DAG가 없고, 18:00이면 같은 첫 일요일의 `monthly_cluster`(10:00)·`monthly_train`(13:00) 뒤다.

### 4. `tick_archive`

- `raw_upload.py --tick --market kr --dt YYYY-MM-DD`: `data/tick/kr/YYYYMMDD.jsonl.gz`를 `/lake/tick/market=kr/dt=YYYY-MM-DD/`로 올린다(명세서 2.3). 파일이 없으면 0개로 끝난다(성공).
- 일정: 평일 17:00 KST, 국내 휴장일은 건너뛴다. `kis_ws`는 장 마감 10분 뒤에 녹화를 닫는다(16:30 마감인 수능일은 16:40).
- 미국 틱은 아직 녹화하지 않아(`kis_ws`는 국내만) 국내만 올린다.

## 범위 밖

- HDFS `gold`·`model`이 비어 있고 일간 DAG가 일시정지된 운영 상태(2026-12-21 서버 이전 뒤 `silver`까지만 적재됨)를 되살리는 일. `bootstrap` 실행과 DAG 재개는 이 카드가 아니다.
- 기준선 `ewma`·`garch` 구현.
