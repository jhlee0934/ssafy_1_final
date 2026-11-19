# 초기 단계 설계: 배치 수집·적재 파이프라인

작성 2026-11-19 · 근거 `docs/spec.md` 1장, 2.1~2.5, 4.2, 6장 · 상태: 승인(2026-11-19) · 구현 계획 `docs/superpowers/plans/2026-11-19-initial-batch-pipeline-a.md`(A 담당분)

## 1. 의도

원천 데이터가 Airflow DAG 하나로 HDFS와 Spark를 거쳐 서비스 DB(PostgreSQL)까지 흐르게 만든다. 예측·점수·화면·실시간 경로는 모두 이 경로 위에 얹히므로 이 경로를 먼저 세운다.

명세서 6장의 1단계는 "세 프로필이 모두 뜬다"가 완료 기준이지만, 초기 단계는 배치에 필요한 것만 띄운다. Kafka, Flink, Elasticsearch, Kibana는 배치 수집·적재에 쓰이지 않기 때문이다.

## 2. 목표와 범위

**목표 (완료 기준)**

1. `docker compose --profile batch up`으로 postgres, namenode, datanode, spark(master, worker 1), airflow(webserver, scheduler)가 뜨고 헬스체크가 통과한다.
2. `bootstrap` DAG를 수동으로 한 번 돌리면 호스트 `data/raw` 전체가 HDFS raw에 올라가고, silver 표 6개가 만들어지고, 서비스 DB의 배치 표 5개가 채워진다.
3. `daily_kr`, `daily_us` DAG가 수집(증분) → HDFS raw 적재 → `silver` → `load_service_db`까지 돈다. 휴장일에는 건너뛴다.
4. 두 시장의 `batch_price_daily`에 최신 거래일 행이 있고, 행 수가 silver `price_daily`와 같다.

**초기 단계에서 만드는 표**

| 층 | 표 |
| --- | --- |
| silver | `instrument`, `price_daily`, `macro_daily`, `financial_q`, `event`, `disclosure` |
| 서비스 DB | `batch_instrument`, `batch_price_daily`, `batch_fx_daily`, `batch_disclosure`, `batch_calendar` |

`financial_q`와 `event`는 다음 단계의 위험 점수 입력이라 silver에서 멈춘다. 마이그레이션은 4.2의 배치 표 10개를 모두 만들어 두고(빈 표), 적재만 위 5개를 한다.

**비목표 (다음 단계)**

- `features`, `train`, `predict`, `risk_score`, `fundamentals`, `cluster` 잡과 그 결과 표 적재
- Kafka, Flink, 프로듀서, Elasticsearch, Kibana, `publish_ref`, `index_es`
- Django의 API·인증 화면, Vue 전체
- 뉴스 수집(키 미발급), 상장주식수(출처 미정), `monthly_*`·`quarterly_fin`·`hourly_news`·`tick_archive` DAG
- `pipeline-log` 색인 기록(초기 단계는 Airflow 자체 로그만 쓴다)

**하지 말 것**

- DAG 안에 수집 로직을 다시 쓰지 않는다. `pipelines/collect/` 스크립트를 부르기만 한다.
- KIS 주문·잔고 API를 호출하지 않는다. 키와 토큰을 로그에 찍지 않는다.
- 비공식 수집 라이브러리(yfinance, pykrx 등)를 쓰지 않는다.
- Spark가 배치 표를 `overwrite`로 쓰지 않는다(Django가 만든 표 정의와 제약이 사라진다).

## 3. 제약

- 개발 PC는 Windows + Docker Desktop이다. 셸 스크립트는 LF로 저장된다(`.gitattributes`). HDFS 데이터는 호스트 폴더가 아니라 Docker 볼륨에 둔다.
- 원천은 약 4.7GB이고 git에 없다. 두 사람 PC 모두 `.env`와 `data/raw`를 받아 두어야 한다(README '환경 준비').
- KIS 일봉은 지금 증분 갱신이 없다. 전체 재수집은 국내 약 9시간, 미국 약 5.5시간이라 일일 DAG는 `update` 모드가 생긴 뒤에만 돌릴 수 있다.
- 일봉은 종목마다 파일 하나다(수천 개). HDFS raw에는 그대로 올리고, `silver`에서 Parquet으로 합친다.
- 표는 Django 마이그레이션으로만 만든다(명세서 1장). 그래서 DB 설정에 Django 뼈대가 딸려 온다.
- 작업 하나 = 노션 카드 하나 = 브랜치 하나 = MR 하나. 한 브랜치는 한 사람만 쓴다.

## 4. 접근안

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| 1. 한 줄기 먼저 | 국내 일봉 하나를 원천에서 DB까지 먼저 통과시키고 나머지 원천으로 넓힌다 | 컨테이너 사이 연결 문제를 일찍 만난다. 한 줄기가 뚫리면 두 사람이 표 단위로 갈라진다 | `silver.py`를 두 번 손댄다 |
| 2. 층별로 | 인프라 전부 → 수집 보강 → HDFS → silver → 적재 → DAG (명세서 6장 순서) | 파일을 한 번에 완성한다 | 원천에서 DB까지 이어지는 시점이 맨 끝이라 문제가 몰린다 |
| 3. 로컬 먼저 | Spark 로컬 모드와 로컬 Parquet으로 먼저 적재하고 HDFS·클러스터·Airflow는 나중에 붙인다 | 가장 빨리 DB에 데이터가 들어간다 | 초기 단계의 목적인 파이프라인 설정이 뒤로 밀리고 다시 검증해야 한다 |

**선택: 1안.** 사용자가 골랐다. 초기 단계의 목적이 파이프라인을 세우는 것이고, 위험이 가장 큰 부분(Airflow → Spark → HDFS·JDBC 연결)을 먼저 확인할 수 있다.

## 5. 구성

### 5.1 인프라 (`infra/`)

- `infra/docker-compose.yml` 하나. 초기 단계에는 `batch` 프로필과 postgres만 정의한다. postgres는 `service`와 `batch` 두 프로필에 모두 속하게 해서 `--profile batch`만으로 뜬다. `realtime` 프로필과 `service`의 나머지 서비스는 다음 단계에 더한다.
- `infra/airflow/Dockerfile`: Airflow 이미지에 수집 의존성(`requirements.txt`), Java, Spark 클라이언트, PostgreSQL JDBC 드라이버를 넣는다. DAG는 이 컨테이너 안에서 `python pipelines/collect/…`와 `spark-submit --master spark://…`를 Bash로 부른다.
- 붙이는 폴더: 저장소의 `pipelines/`(DAG와 잡 코드), 호스트 `data/`. `data/`는 수집 스크립트가 쓰므로 airflow에는 읽기·쓰기로, spark에는 붙이지 않는다(Spark는 HDFS만 읽는다).
- 비밀값은 루트 `.env`를 `env_file`로 넘긴다. DB 접속 정보도 `.env`에 두고 `.env.example`에 항목을 더한다.
- Airflow 메타데이터 DB는 같은 postgres 인스턴스의 별도 데이터베이스를 쓴다. 실행기는 LocalExecutor.

### 5.2 서비스 DB (`backend/`)

- Django 프로젝트 뼈대와 앱 `market`, `accounts`만 만든다.
- `market`에 4.2의 배치 표 10개 모델. `accounts`에 사용자 모델(`AbstractUser` 확장)을 필드 최소로 둔다. 사용자 모델은 첫 마이그레이션 전에 정해야 나중에 바꾸는 비용이 없다.
- `(instrument, date)` 같은 키는 유일 제약으로 건다.

### 5.3 데이터 흐름

```
data/raw (호스트)
  └─ HDFS /lake/raw/{market}/{source}/dt=YYYY-MM-DD/     수집 출력 그대로
       └─ silver.py → /lake/silver/{table}/market={kr,us}/   Parquet
            └─ load_service_db.py → PostgreSQL batch_*
```

- **raw 적재**: `bootstrap`은 `data/raw` 전체를 실행일 `dt`에 올린다. 일일 DAG는 그날 바뀐 파일만 그날 `dt`에 올린다.
- **silver**: 모든 `dt`를 읽고 `(market, symbol, date)`가 겹치면 가장 최근 `dt`의 행을 남긴다. 수정주가가 바뀌어 다시 받은 종목도 이 규칙으로 최신 값이 남는다. 표는 매번 전체를 다시 쓴다.
- **적재**: `instrument`를 먼저 넣고 나머지를 넣는다. 배치 표가 `instrument`를 외래키로 가지므로 Spark가 `(market, symbol)`을 `batch_instrument`의 id로 바꿔서 쓴다.
- **캘린더**: `calendar_{kr,us}.csv`를 `batch_calendar`에 넣고, DAG는 같은 CSV를 읽어 휴장일을 건너뛴다.

### 5.4 Spark 잡의 구조 (`pipelines/spark/`)

`silver.py`와 `load_service_db.py`는 표마다 함수 하나를 두고 목록에 등록한다. `--table` 인자로 하나만 돌릴 수 있고, 없으면 전부 돈다. 두 사람이 같은 파일에 표를 더할 때 각자 자기 함수만 건드리게 하기 위한 구조다. 공통 경로와 Spark 세션 생성은 `pipelines/spark/common.py`에 둔다.

### 5.5 DAG (`pipelines/dags/`)

| DAG | 초기 단계의 태스크 |
| --- | --- |
| `bootstrap` (수동) | raw 전체 적재 → `silver` → `load_service_db` |
| `daily_kr` (평일 18:30 KST) | 휴장일 확인 → `kis_prices update(kr, kr_etf)` → `kr_ecos` → `kr_dart disclosures, events` → raw 적재 → `silver` → `load_service_db` |
| `daily_us` (화~토 08:00 KST) | 휴장일 확인 → `kis_prices update(us, us_etf)` → `us_fred` → `us_sec` → 이하 같음 |

모든 태스크는 재시도 2회. 다음 단계의 태스크(`features` 이후)는 `load_service_db` 앞에 끼워 넣는다.

## 6. 작업 순서와 분담

A는 사용자, B는 팀원이다. 번호가 MR 하나다.

| 구간 | A | B |
| --- | --- | --- |
| 앞 | A1. `infra/` Compose와 Airflow 이미지 | B1. Django 뼈대, 배치 표 마이그레이션 |
| 가운데 | A2. 국내 일봉 한 줄기: raw 적재 스크립트, `silver.py`(price_daily), `load_service_db.py`(instrument, price_daily) | B2. `kis_prices.py`의 `update`·`kr_etf` 모드 |
| | A3. `bootstrap` DAG | B3. `etf_category.csv`, `sector_map.csv`, `calendar_{kr,us}.csv` |
| 뒤 | A4. 미국 일봉, `macro_daily`·`batch_fx_daily`, `instrument` 완성(B3의 분류표·매핑표 반영) | B4. `financial_q`, `event`, `disclosure`·`batch_disclosure`, `batch_calendar` |
| | | B5. `daily_kr`, `daily_us` DAG |

**순서 의존**

- A2는 A1과 B1이 `develop`에 합쳐진 뒤 시작한다.
- A4의 `instrument` 완성과 B5의 휴장일 건너뛰기는 B3이 필요하다. B3을 B2보다 먼저 올려도 된다.
- B4·B5는 A3이 합쳐진 뒤 시작한다. B5는 B2도 필요하다.

**부딪히는 곳**

- `docker-compose.yml`: 앞 구간에는 A만 고친다. backend 서비스는 A1이 합쳐진 뒤 B가 넣는다.
- 배치 표의 열 이름: 명세서 4.2가 기준이다. 바꾸면 명세서와 마이그레이션을 같은 MR에서 고치고 상대에게 알린다.
- `silver.py`, `load_service_db.py`: 5.4의 구조로 각자 자기 함수만 더한다.

## 7. 내가 정한 것 (사용자가 따로 고르지 않은 부분)

- postgres를 두 프로필에 걸쳐 `--profile batch`만으로 뜨게 한다.
- Airflow가 수집 스크립트와 `spark-submit`을 같은 컨테이너에서 Bash로 부른다. LocalExecutor.
- Airflow 메타데이터를 서비스 DB와 같은 postgres 인스턴스의 다른 데이터베이스에 둔다.
- silver는 매번 전체를 다시 쓰고, 겹치는 행은 최근 `dt`를 남긴다.
- 배치 표 10개를 처음에 모두 만들고 적재는 5개만 한다.
- 실패 기록은 Airflow 로그만 쓴다.
- 적재 방식: Spark가 임시 표(`stg_*`)에 쓴 뒤 드라이버에서 SQL로 배치 표에 병합한다. `batch_instrument`의 id가 실행마다 바뀌지 않게 하기 위해서다. 임시 표는 "표는 Django 마이그레이션으로만 만든다"의 예외이므로 명세서 1장에 한 줄을 더한다.

## 8. 만드는 사람에게 맡기는 것

- 이미지와 라이브러리 버전. 인프라 작업을 시작할 때 Airflow, Spark, Hadoop, Java, Python, PostgreSQL JDBC가 서로 맞는지 확인하고 고정한다. Airflow 컨테이너의 PySpark와 Spark 클러스터의 버전, 드라이버와 워커의 Python 버전이 같아야 한다.
- 컨테이너 메모리 배분, 헬스체크 명령, Spark 셔플 파티션 수와 JDBC 배치 크기.
- raw 적재를 셸로 할지 파이썬으로 할지, "그날 바뀐 파일"을 가려내는 방법(수정 시각 또는 `_meta.json`).
- 원천별 열 이름 매핑의 세부(명세서 2.3의 silver 표 정의를 따른다).

## 9. 명세서와 달라지는 점

구현하면서 `docs/spec.md`를 같이 고친다.

- 6장: 1단계 완료 기준을 "`batch` 프로필과 postgres가 뜬다"로, 가입·로그인과 `realtime`·나머지 `service` 서비스는 뒤 단계로 옮긴다.
- 1장: 적재용 임시 표(`stg_*`) 예외 한 줄.
- 2.4: 실패 기록(`pipeline-log`)은 Elasticsearch가 들어온 뒤에 붙인다는 주석.
