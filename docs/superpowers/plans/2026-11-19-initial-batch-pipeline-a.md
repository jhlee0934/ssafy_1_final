# 초기 단계 배치 파이프라인 (A 담당분) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 원천 데이터가 `bootstrap` DAG 하나로 HDFS raw → silver → PostgreSQL `batch_*` 표까지 흐르게 한다(이정훈 담당 카드 JMC-24, 26, 27, 28).

**Architecture:** 이미지 하나(`infra/airflow/Dockerfile`)를 Airflow와 Spark master·worker가 함께 써서 PySpark와 Python 버전을 같게 둔다. Airflow가 같은 컨테이너에서 수집 스크립트와 `spark-submit`을 Bash로 부른다. Spark 잡은 표마다 함수 하나를 등록하는 구조이고, 서비스 DB에는 임시 표(`stg_*`)에 쓴 뒤 SQL로 병합한다.

**Tech Stack:** Docker Compose, Airflow 2.10(LocalExecutor), PySpark 3.5, Hadoop 3.3(HDFS), PostgreSQL 16, pytest

**Spec:** `docs/superpowers/specs/2026-11-19-initial-batch-pipeline-design.md` (설계), `docs/spec.md` 1장·2.1·2.3~2.5·4.2 (명세서)

**범위:** 설계 문서 6절의 A1~A4만 다룬다. B1~B5(강지환)는 이 계획에 없다. 태스크 하나가 카드·브랜치·MR 하나다.

## Global Constraints

- 종목 식별은 `(market, symbol)`. `market`은 `kr`/`us`, 통화는 `KRW`/`USD`. 미국 클래스주는 `BRK.B` 표기로 저장한다.
- 일별 데이터의 `date`는 그 시장의 거래일(현지 날짜)이다.
- 티커 CSV는 빈 문자열을 결측으로 바꾸지 않게 읽는다(미국 티커 `NA`).
- Spark는 `batch_*` 표를 `overwrite`로 쓰지 않는다. `stg_*` 표에만 `overwrite`로 쓴다.
- 비밀값은 루트 `.env`만 쓰고 컨테이너에는 `env_file`로 넘긴다. 키와 토큰을 로그에 찍지 않는다. `.env`, `data/`는 커밋하지 않는다.
- KIS 주문·잔고 API를 호출하지 않는다. 비공식 수집 라이브러리를 쓰지 않는다.
- DAG 파일에는 수집·변환 로직을 쓰지 않는다.
- HDFS 경로: raw `/lake/raw/{market}/{source}/dt=YYYY-MM-DD/`, silver `/lake/silver/{table}/market={kr,us}/`.
- 버전(2026-11-19 Task 1에서 이미지 태그·PyPI·Maven에 있는 것을 확인했다. pyspark 3.5.4는 Airflow 2.10.5 제약 파일의 버전과 같다): `apache/airflow:2.10.5-python3.11`, `pyspark==3.5.4`, OpenJDK 17, `apache/hadoop:3.3.6`, `postgres:16`, PostgreSQL JDBC `42.7.4`.
- 작업 흐름: 태스크를 시작할 때 `notion-task-link`로 카드를 연결하고 `develop`에서 카드의 브랜치를 딴다. 커밋은 `<타입>(<영역>): <한글 요약>`. MR 전에 `/ponytail-review`, 푸시는 `CLAUDE.md`의 MR 푸시 옵션(대상 `develop`), 직후 `notion-task-finish`(리뷰).
- 모든 `docker compose` 명령은 저장소 루트에서 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch`로 시작한다. 아래에서는 `dc`로 줄여 쓴다.

## Review Focus

1. **비어 있는 일봉 파일**(10바이트 미만, 헤더도 없음): `silver`가 실패하지 않고 그 종목을 건너뛴다 → Task 2 테스트.
2. **다시 실행**: 같은 입력으로 적재를 두 번 돌려도 행 수와 `batch_instrument.id`가 그대로다 → Task 2 검증 단계.
3. **수정주가 변경**: 나중 `dt`에 같은 종목의 과거 종가가 달라져 있으면 그 종목은 새 값으로 전부 바뀐다 → Task 2 테스트(silver)와 검증 단계(DB).
4. **티커 `NA`와 클래스주**: `NA.csv`가 종목 `NA`로, `BRK_B.csv`가 `BRK.B`로 들어간다 → Task 4 테스트.
5. **거래대금 열이 없거나 빈 행**: `value = close × volume`으로 채운다 → Task 2 테스트.
6. **새 DAG는 일시정지 상태로 생긴다**(Airflow 기본값): 화면에서 실행 버튼을 눌러도 `queued`에 머문다. 수동 실행 전에 일시정지를 푼다 → Task 3 Step 6.
7. **태스크가 중간에 실패해 재시도**: `raw_upload`는 같은 `dt`를 덮어쓰고 `silver`는 전체를 다시 쓰고 적재는 병합이라, 재시도해도 결과가 한 번 돈 것과 같다 → Task 2 검증 단계(적재 두 번)와 Task 3 Step 6(실행 후 행 수).
8. **이름에 `$`가 든 미국 우선주**(`BAC$E.csv` 등 11개): 파일 경로에서 뽑은 이름이 `%24`로 바뀌지 않고 `_universe.csv`의 `BAC$E`와 맞는다 → Task 4 테스트.
9. **ETF 일봉 폴더가 없는 시장**(지금 로컬 `kr/kis_etf_daily`): `silver`가 실패하지 않고 주식만 만든다 → Task 4 테스트(`test_us_symbol_from_universe_not_filename`은 ETF 폴더 없이 돈다).

## File Structure

| 파일 | 맡는 일 | 태스크 |
| --- | --- | --- |
| `infra/docker-compose.yml` | `batch` 프로필 서비스 정의 | 1 |
| `infra/airflow/Dockerfile` | Airflow + Java + PySpark + JDBC + 수집 의존성 이미지 | 1 |
| `infra/hadoop/core-site.xml`, `hdfs-site.xml` | HDFS 설정 | 1 |
| `infra/postgres/init.sql` | Airflow 메타데이터용 데이터베이스 생성 | 1 |
| `pipelines/spark/smoke.py` | 연결 확인용 잡(HDFS 쓰기, JDBC 쓰기) | 1 |
| `pipelines/spark/common.py` | Spark 세션, 경로, JDBC 접속 정보 | 2 |
| `pipelines/spark/raw_upload.py` | 호스트 `data/raw` → HDFS raw | 2 |
| `pipelines/spark/silver.py` | raw → silver. 표마다 함수 하나 | 2, 4 |
| `pipelines/spark/load_service_db.py` | silver → `batch_*`. 표마다 함수 하나 | 2, 4 |
| `pipelines/spark/tests/` | 로컬 Spark로 도는 변환 테스트 | 2, 4 |
| `pipelines/dags/common.py` | DAG 공통 기본값과 명령 조립 | 3 |
| `pipelines/dags/bootstrap.py` | 초기 적재 DAG | 3, 4 |
| `pipelines/dags/.airflowignore` | 스케줄러가 `tests/`를 DAG 파일로 읽지 않게 한다 | 3 |
| `pipelines/dags/tests/test_bootstrap.py` | DAG 구조(순서·재시도·명령) 테스트 | 3, 4 |

---

### Task 0: 문서 올리기 (카드 없음, `docs`)

- [x] **Step 1:** `develop`에서 딴 `docs/docs-initial-pipeline-design` 브랜치에 설계 문서와 이 계획을 커밋한다(`docs/docs-spec`은 이미 병합되어 지워졌다).

```bash
git add docs/superpowers
git commit -m "docs(docs): 초기 단계 배치 파이프라인 설계와 구현 계획 추가"
```

- [x] **Step 2:** `CLAUDE.md`의 MR 푸시 옵션으로 올린다(제목 `docs(docs): 초기 단계 배치 파이프라인 설계와 구현 계획 추가`).

---

### Task 1: 배치 프로필 Compose와 Airflow 이미지 (JMC-24, `feature/infra-batch-compose`)

**Files:**
- Create: `infra/docker-compose.yml`, `infra/airflow/Dockerfile`, `infra/hadoop/core-site.xml`, `infra/hadoop/hdfs-site.xml`, `infra/postgres/init.sql`, `pipelines/spark/smoke.py`
- Modify: `.env.example`, `docs/spec.md`(6장 1단계 행), `README.md`('환경 준비'에 실행 명령)
- Delete: `infra/.gitkeep`, `pipelines/spark/.gitkeep`

**Interfaces:**
- Produces:
  - 서비스 이름과 주소: `postgres:5432`, `namenode:8020`(HDFS), `spark-master:7077`, Airflow 화면 `localhost:8080`, Spark 화면 `localhost:8081`, NameNode 화면 `localhost:9870`
  - 컨테이너 안 저장소 경로 `/opt/project`(여기에 `pipelines/`, `data/`, `.env`가 붙는다). `pipelines/collect/common.py`의 `ROOT`가 이 경로가 되어 수집 스크립트가 그대로 돈다.
  - Airflow 서비스 이름 `airflow-webserver`, `airflow-scheduler`. DAG 폴더는 `/opt/project/pipelines/dags`.
  - 환경변수(`.env`): `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`(서비스 DB 이름), `POSTGRES_HOST=postgres`, `POSTGRES_PORT=5432`
  - 컨테이너 환경변수: `SPARK_MASTER_URL=spark://spark-master:7077`, `HDFS_URL=hdfs://namenode:8020`, `JDBC_JAR=/opt/jars/postgresql-42.7.4.jar`

- [ ] **Step 1: 준비와 버전 확인**

Docker Desktop을 켜고 메모리 8GB 이상을 준다. `.env`와 `data/raw`가 있는지 확인한다(없으면 README '환경 준비'). Global Constraints의 이미지 태그 넷을 `docker pull`로 확인한다. 없는 태그는 같은 마이너의 가장 가까운 패치로 바꾸고 Global Constraints를 고친다.

- [ ] **Step 2: `infra/airflow/Dockerfile`**

`apache/airflow:2.10.5-python3.11`에서 시작한다. root로 `openjdk-17-jre-headless`를 설치하고 JDBC jar를 `/opt/jars/`에 받는다. airflow 사용자로 `pyspark==3.5.4`, 루트 `requirements.txt`, `pytest`를 설치한다(Airflow 제약 파일을 써서 Airflow 의존성을 깨지 않게 한다). `JAVA_HOME`을 지정한다.

- [ ] **Step 3: `infra/docker-compose.yml`과 설정 파일**

서비스 일곱 개, 모두 `profiles: [batch]`이고 postgres만 `[service, batch]`다.

| 서비스 | 이미지 | 요점 |
| --- | --- | --- |
| `postgres` | `postgres:16` | 볼륨 `pgdata`, `init.sql`로 데이터베이스 `airflow`를 만든다. 헬스체크 `pg_isready` |
| `namenode`, `datanode` | `apache/hadoop:3.3.6` | `infra/hadoop/*.xml`을 붙인다. `fs.defaultFS=hdfs://namenode:8020`, `dfs.replication=1`, `dfs.permissions.enabled=false`. 데이터는 Docker 볼륨 `nn`, `dn`. namenode는 처음 뜰 때만 포맷한다 |
| `spark-master`, `spark-worker` | Dockerfile 이미지 | `spark-class org.apache.spark.deploy.master.Master` / `…worker.Worker spark://spark-master:7077`. 워커 메모리 2g, 코어 2. `/opt/project/pipelines`를 읽기 전용으로 붙인다 |
| `airflow-webserver`, `airflow-scheduler` | Dockerfile 이미지 | LocalExecutor, 메타데이터 DB는 `postgres`의 `airflow` 데이터베이스. `env_file: ../.env`. 저장소의 `pipelines/`, `data/`, `.env`를 `/opt/project` 아래에 붙인다(`.env`는 읽기 전용). 예제 DAG는 끈다 |

Airflow DB 초기화와 관리자 계정 생성은 한 번만 도는 `airflow-init` 서비스로 둔다. 관리자 비밀번호는 `.env`의 `AIRFLOW_ADMIN_PASSWORD`에서 읽는다. `.env.example`에 새 항목을 값 없이 더한다.

- [ ] **Step 4: 띄우고 헬스체크 확인**

Run: `dc up -d --build` 후 `dc ps`
Expected: 일곱 서비스가 모두 `healthy` 또는 `running`, `airflow-init`은 `exited (0)`.

- [ ] **Step 5: 수집 스크립트 실행 확인**

Run: `dc exec airflow-scheduler python /opt/project/pipelines/collect/kr_ecos.py`
Expected: `ECOS usdkrw: … 행` 로그가 나오고 호스트 `data/raw/kr/ecos/_meta.json`의 `collected_at`이 지금 시각이다.

- [ ] **Step 6: `pipelines/spark/smoke.py`**

`SPARK_MASTER_URL`로 세션을 만들고, 3행짜리 DataFrame을 `{HDFS_URL}/tmp/smoke`에 Parquet으로 쓴 뒤 다시 읽어 행 수를 찍고, 같은 DataFrame을 JDBC로 `stg_smoke` 표에 `overwrite`로 쓴다. 인자 없음.

- [ ] **Step 7: 연결 확인**

Run: `dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/smoke.py`
Expected: 출력에 `rows=3`. `dc exec postgres psql -U $POSTGRES_USER -d $POSTGRES_DB -c "select count(*) from stg_smoke"`가 3.

- [ ] **Step 8: 명세서와 README 고치기**

`docs/spec.md` 6장의 1단계 행을 "`infra/` Compose(`batch` 프로필과 postgres), Django 뼈대와 `batch_*` 마이그레이션 / `batch` 프로필이 뜬다"로 바꾸고, 가입·로그인과 나머지 프로필은 3단계와 5단계 행으로 옮긴다. README '환경 준비'에 띄우는 명령과 화면 주소 세 개를 더한다.

- [ ] **Step 9: 커밋과 MR**

```bash
git add infra pipelines/spark/smoke.py .env.example docs/spec.md README.md
git commit -m "feat(infra): 배치 프로필 Compose와 Airflow 이미지 추가"
```

---

### Task 2: 국내 일봉 한 줄기 적재 (JMC-26, `feature/collect-kr-price-pipeline`)

**선행:** Task 1과 B1(JMC-25, Django 배치 표)이 `develop`에 있다.

**Files:**
- Create: `pipelines/spark/common.py`, `pipelines/spark/raw_upload.py`, `pipelines/spark/silver.py`, `pipelines/spark/load_service_db.py`, `pipelines/spark/tests/conftest.py`, `pipelines/spark/tests/test_silver.py`
- Modify: `docs/spec.md`(1장 서비스 DB 계약에 `stg_*` 예외 한 줄)
- Delete: `pipelines/spark/smoke.py`(Task 1의 확인용)

**Interfaces:**
- Consumes:
  - Task 1의 주소와 환경변수.
  - B1의 표: `batch_instrument(id, market, symbol, currency, name, exchange, sector, is_etf, asset_class, risk_bucket, leveraged, listed_at, active)`에 `(market, symbol)` 유일 제약, `batch_price_daily(id, instrument_id, date, open, high, low, close, volume, value)`에 `(instrument_id, date)` 유일 제약. **시작 전에 B1의 마이그레이션에서 표 이름과 외래키 열 이름(`instrument_id`)을 확인하고, 다르면 이 계획의 이름을 B1에 맞춘다.**
  - 원천: `data/raw/kr/kis_daily/{6자리코드}.csv`(KIS 응답 그대로. 열 `stck_bsop_date, stck_oprc, stck_hgpr, stck_lwpr, stck_clpr, acml_vol, acml_tr_pbmn` 등. 종목코드는 파일 이름에만 있다), `data/raw/kr/kis_daily/_universe.csv`(열 `stock_code, corp_code, corp_name, market, induty_code`. `market`은 `KOSPI`/`KOSDAQ`).
- Produces:
  - `pipelines/spark/common.py`: `get_spark(app: str) -> SparkSession`, `RAW: str`, `SILVER: str`(각각 `{HDFS_URL}/lake/raw`, `{HDFS_URL}/lake/silver`), `jdbc_url() -> str`, `jdbc_props() -> dict`, `pg_connect()`(psycopg2 연결).
  - `raw_upload.py --market {kr,us} --dt YYYY-MM-DD [--changed-since ISO시각]`: `/opt/project/data/raw/{market}/` 아래 파일을 `{RAW}/{market}/{source}/dt={dt}/`로 올린다. `--changed-since`가 있으면 수정 시각이 그 뒤인 파일만. `_`로 시작하는 파일도 올린다. `.zip`과 `.log`는 빼고 올린다.
  - `silver.py [--table 이름] [--market kr|us]`: 등록된 표를 만든다. 등록은 `TABLES: dict[str, Callable[[SparkSession, str, str], DataFrame]]`이고 함수 시그니처는 `(spark, raw_root, market) -> DataFrame`. 결과는 `{SILVER}/{table}/market={market}/`에 `overwrite`.
  - silver `price_daily` 열: `market, symbol, date(date), open, high, low, close(double), volume(long), value(double)`.
  - silver `instrument` 열: `market, symbol, currency, name, exchange, sector, is_etf, asset_class, risk_bucket, leveraged, issuer_id, listed_at`. 이 태스크에서는 국내 보통주만, `sector`는 null, `is_etf=false`, `asset_class='equity'`, `risk_bucket='risky'`, `leveraged=false`, `issuer_id=corp_code`.
  - `load_service_db.py [--table 이름] [--market kr|us] [--full]`: 등록은 `LOADERS: dict[str, Callable[[SparkSession, str, bool], None]]`, 시그니처 `(spark, market, full) -> None`. `LOAD_ORDER = ["instrument", "price_daily"]` 순서로 돈다.

- [x] **Step 1: 원천 헤더 확인**

Run: `head -2 data/raw/kr/kis_daily/005930.csv data/raw/kr/kis_daily/_universe.csv`
Expected: 위 Consumes의 열 이름이 보인다. 다르면 이 태스크의 열 이름을 실제 헤더에 맞춘다.

- [x] **Step 2: `common.py`와 `raw_upload.py`**

`raw_upload.py`는 `master("local[1]")` 세션의 JVM에서 Hadoop `FileSystem.copyFromLocalFile`을 불러 올린다(Airflow 이미지에 `hdfs` 명령이 없고, Spark 워커는 호스트 `data/`를 보지 못한다). 같은 `dt`에 다시 올리면 덮어쓴다.

- [x] **Step 3: raw 적재 확인**

Run: `dc exec airflow-scheduler spark-submit /opt/project/pipelines/spark/raw_upload.py --market kr --dt 2026-11-19`
Expected: 올린 파일 수가 출력되고, NameNode 화면(`localhost:9870`)의 `/lake/raw/kr/kis_daily/dt=2026-11-19/`에 `005930.csv`와 `_universe.csv`가 있다.

- [x] **Step 4: 실패하는 테스트 작성 (`tests/test_silver.py`)**

`conftest.py`에 `spark` 픽스처(`local[1]`, 세션 범위)와, 임시 폴더에 `kr/kis_daily/dt=…/` 구조로 CSV를 써 주는 `write_raw(tmp_path, market, source, dt, name, text)` 도우미를 둔다. `raw_root`는 `file://` 경로다.

```python
HDR = "stck_bsop_date,stck_clpr,stck_oprc,stck_hgpr,stck_lwpr,acml_vol,acml_tr_pbmn\n"

def test_price_daily_renames_and_types(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv",
              HDR + "20261117,70000,69000,71000,68000,100,7000000\n")
    rows = silver.price_daily(spark, raw_root(tmp_path), "kr").collect()
    assert len(rows) == 1
    r = rows[0]
    assert (r.market, r.symbol, str(r.date)) == ("kr", "005930", "2026-11-17")
    assert (r.open, r.high, r.low, r.close, r.volume, r.value) == (69000.0, 71000.0, 68000.0, 70000.0, 100, 7000000.0)

def test_price_daily_keeps_latest_dt(spark, tmp_path):  # Review Focus 3
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-17", "005930.csv", HDR + "20261117,70000,1,1,1,100,1\n")
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,35000,1,1,1,200,1\n")
    rows = silver.price_daily(spark, raw_root(tmp_path), "kr").collect()
    assert [(r.close, r.volume) for r in rows] == [(35000.0, 200)]

def test_price_daily_skips_empty_file(spark, tmp_path):  # Review Focus 1
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,70000,1,1,1,100,1\n")
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "000020.csv", "\n")
    assert {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "kr").collect()} == {"005930"}

def test_price_daily_fills_missing_value(spark, tmp_path):  # Review Focus 5
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,70000,1,1,1,100,\n")
    assert silver.price_daily(spark, raw_root(tmp_path), "kr").collect()[0].value == 7000000.0

def test_instrument_kr_from_universe(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,market,induty_code\n005930,00126380,삼성전자,KOSPI,264\n")
    r = silver.instrument(spark, raw_root(tmp_path), "kr").collect()[0]
    assert (r.market, r.symbol, r.currency, r.name, r.exchange, r.issuer_id) == ("kr", "005930", "KRW", "삼성전자", "KOSPI", "00126380")
    assert (r.is_etf, r.asset_class, r.risk_bucket, r.leveraged) == (False, "equity", "risky", False)
```

- [x] **Step 5: 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`
Expected: FAIL (`silver` 모듈 없음).

- [x] **Step 6: `silver.py` 구현**

`price_daily(spark, raw_root, market)`과 `instrument(spark, raw_root, market)`을 쓰고 `TABLES`에 등록한다. 종목코드는 `input_file_name()`의 파일 이름에서, `dt`는 경로에서 뽑는다. `_`로 시작하는 파일은 시세로 읽지 않는다. 모든 열을 문자열로 읽은 뒤 형을 바꾼다. 같은 `(market, symbol, date)`는 `dt`가 가장 큰 행만 남긴다. `instrument`는 가장 최근 `dt`의 `_universe.csv`만 쓰고, `listed_at`은 null로 둔다.

- [x] **Step 7: 통과 확인**

Run: Step 5와 같은 명령
Expected: `5 passed`.

- [x] **Step 8: 클러스터에서 silver 실행**

Run: `dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 /opt/project/pipelines/spark/silver.py --market kr`
Expected: `price_daily` 행 수와 `instrument` 행 수가 출력된다. `instrument` 행 수가 `_universe.csv`의 줄 수 − 1과 같다.

- [x] **Step 9: `load_service_db.py` 구현**

공통 절차: silver를 읽어 `stg_{table}`에 JDBC `overwrite`로 쓰고, `pg_connect()`로 병합 SQL을 한 트랜잭션에서 실행한 뒤 `stg_{table}`을 지운다.

- `instrument`: `(market, symbol)` 충돌 시 나머지 열을 갱신하는 `INSERT … ON CONFLICT DO UPDATE`, `active = true`. 그 시장의 `batch_instrument` 중 이번 `stg`에 없는 행은 `active = false`(지우지 않는다).
- `price_daily`:
  - `--full`: silver 전체를 `stg`에 쓴다.
  - 기본(증분): `batch_price_daily`에서 그 시장의 최대 `date`를 읽어 그 45일 전부터의 행만 `stg`에 쓴다. 표가 비어 있으면 `--full`과 같게 돈다.
  - 병합: ① `stg`와 `batch`가 겹치는 `(instrument_id, date)` 중 `close`가 다른 종목을 찾는다. ② 그런 종목이 있으면 그 종목들의 `batch` 행을 모두 지우고, 증분이었다면 그 종목들의 전체 이력을 silver에서 다시 `stg`에 더한다. ③ `stg`를 `batch_instrument`와 조인해 `ON CONFLICT (instrument_id, date) DO NOTHING`으로 넣는다.
  - 끝에 넣은 행 수와 다시 넣은 종목 수를 출력한다.

- [x] **Step 10: 적재와 다시 실행 확인** (Review Focus 2, 3)

Run: `dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/load_service_db.py --market kr --full`
Expected: `select count(*) from batch_price_daily`가 Step 8의 `price_daily` 행 수와 같다.

같은 명령을 `--full` 없이 한 번 더 돌린다.
Expected: 넣은 행 0, 다시 넣은 종목 0. `select count(*), min(id), max(id) from batch_instrument`가 처음과 같다.

수정주가 확인: `update batch_price_daily set close = close * 2 where instrument_id = (select id from batch_instrument where symbol = '005930')`을 실행한 뒤 `--full` 없이 다시 돌린다.
Expected: 다시 넣은 종목 1. 삼성전자의 행 수와 최신 종가가 silver와 같다.

- [x] **Step 11: 명세서 고치고 커밋·MR**

`docs/spec.md` 1장 '서비스 DB 계약'에 "Spark는 적재할 때 임시 표 `stg_*`를 만들었다가 지운다. 이 표는 마이그레이션 대상이 아니다"를 더한다.

```bash
git add pipelines/spark docs/spec.md
git commit -m "feat(collect): 국내 일봉 raw→silver→서비스 DB 적재 추가"
```

---

### Task 3: bootstrap DAG (JMC-27, `feature/collect-bootstrap-dag`)

**Files:**
- Create: `pipelines/dags/common.py`, `pipelines/dags/bootstrap.py`, `pipelines/dags/.airflowignore`, `pipelines/dags/tests/test_bootstrap.py`
- Modify: `docs/spec.md`(2.4에 실패 기록 주석), `FOR_HUMAN.md`(디렉토리 구조의 `dags/` 줄에서 "← 빈 폴더" 삭제)
- Delete: `pipelines/dags/.gitkeep`

**Interfaces:**
- Consumes: Task 2의 실행 명령 그대로. `raw_upload.py --market {kr,us} --dt YYYY-MM-DD`(`--master` 없이. 스크립트가 직접 `local[1]` 세션을 연다), `silver.py --market kr`, `load_service_db.py --market kr --full`(이 둘은 `--master`와 `--jars` 필요).
- Produces (`pipelines/dags/common.py`. B5의 `daily_kr`·`daily_us`가 같이 쓴다. B 계획서 Task 5가 이 이름과 시그니처를 그대로 가져다 쓴다):
  - `DEFAULT_ARGS = {"retries": 2, "retry_delay": timedelta(minutes=5)}`
  - `MARKETS = ("kr", "us")`
  - `spark_submit(job: str, *args: str, local: bool = False) -> str`: `spark-submit` 명령 문자열. 잡 경로는 `/opt/project/pipelines/spark/{job}`. `local=True`면 `--master`를 붙이지 않는다(`raw_upload.py`용). 그 밖에는 `--master $SPARK_MASTER_URL --jars $JDBC_JAR`를 붙인다. `$…`는 Bash가 태스크 실행 때 푼다(컨테이너 환경변수).
  - `collect(script: str, *args: str) -> str`: `cd /opt/project/pipelines/collect && python {script} {args}` 명령 문자열. `bootstrap`은 쓰지 않고 B5가 쓴다.

**정해 둔 것:**
- `BashOperator`에 `env`를 주지 않는다. 주지 않아야 컨테이너 환경변수(`.env`에서 온 `POSTGRES_*`, `HDFS_URL`, `SPARK_MASTER_URL`, `JDBC_JAR`)를 그대로 물려받는다.
- DAG 파일은 `from common import …`로 가져온다. Airflow가 DAG 폴더를 `sys.path`에 넣는다.
- `.airflowignore`는 한 줄 `tests/`. 없으면 스케줄러가 테스트 파일을 DAG 파일로 읽고, `DagBag`이 테스트 안에서 자기 자신을 다시 읽는다.

- [ ] **Step 1: 실패하는 테스트 작성** (`pipelines/dags/tests/test_bootstrap.py`)

`DagBag(dag_folder=<pipelines/dags>, include_examples=False)`를 모듈 픽스처로 한 번 읽는다. `common`을 가져오려고 `pipelines/dags`를 `sys.path` 앞에 넣는다.

```python
def test_no_import_errors(bag):
    assert bag.import_errors == {}

def test_bootstrap_order(bag):
    dag = bag.dags["bootstrap"]
    assert dag.schedule_interval is None and dag.catchup is False
    assert {t.task_id for t in dag.roots} == {"raw_upload_kr", "raw_upload_us"}
    assert dag.get_task("silver").upstream_task_ids == {"raw_upload_kr", "raw_upload_us"}
    assert dag.get_task("load_service_db").upstream_task_ids == {"silver"}
    assert len(dag.tasks) == 4

def test_bootstrap_retries(bag):
    assert all(t.retries == 2 for t in bag.dags["bootstrap"].tasks)

def test_bootstrap_commands(bag):
    dag = bag.dags["bootstrap"]
    assert dag.get_task("raw_upload_kr").bash_command == \
        "spark-submit /opt/project/pipelines/spark/raw_upload.py --market kr --dt {{ logical_date.in_timezone('Asia/Seoul') | ds }}"
    assert dag.get_task("load_service_db").bash_command == (
        "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR "
        "/opt/project/pipelines/spark/load_service_db.py --market kr --full")

def test_collect_command():
    assert collect("kr_ecos.py", "daily") == "cd /opt/project/pipelines/collect && python kr_ecos.py daily"
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
Expected: FAIL (`common` 모듈 없음).

- [ ] **Step 3: `common.py`, `bootstrap.py`, `.airflowignore` 작성**

`bootstrap`: `dag_id="bootstrap"`, `schedule=None`, `catchup=False`, `start_date=datetime(2026, 11, 1)`, 태그 `batch`, `default_args=DEFAULT_ARGS`. 태스크는 모두 `BashOperator`이고 순서는 `raw_upload_kr`, `raw_upload_us`(나란히, `for m in MARKETS`로 만든다) → `silver` → `load_service_db`. 이 태스크 시점에는 `silver`와 `load_service_db`에 `--market kr`을 붙인다. 미국 silver는 Task 4에서 생기므로 그때 뗀다(이유를 한 줄 주석으로 남긴다). `pipelines/dags/.gitkeep`은 지운다.

- [ ] **Step 4: 테스트 통과 확인**

Run: Step 2와 같은 명령
Expected: `5 passed`.

- [ ] **Step 5: 스케줄러가 읽는지 확인**

Run: `dc exec airflow-scheduler airflow dags list-import-errors` 와 `dc exec airflow-scheduler airflow dags list`
Expected: 첫 명령은 오류 없음. 두 번째 결과에 `bootstrap`이 있고, `test_bootstrap` 같은 테스트 파일 이름은 없다.

- [ ] **Step 6: 화면에서 수동 실행** (완료 조건 1·2)

`dc exec airflow-scheduler airflow dags unpause bootstrap`으로 일시정지를 푼 뒤, Airflow 화면(`localhost:8080`)에서 `bootstrap`의 실행 버튼(Trigger DAG)을 누른다. raw 전체 업로드라 오래 걸린다.
Expected: Grid 화면에서 네 태스크가 모두 초록(success). 끝나면 `select count(*) from batch_price_daily`가 silver `price_daily`의 국내 행 수와 같다. 실행일이 Task 2와 같은 `dt`이면 Task 2의 행 수에서 늘지 않는다. 태스크 하나의 Details에서 `retries`가 2다(완료 조건 3).

- [ ] **Step 7: 문서 고치고 커밋·MR**

`docs/spec.md` 2.4의 "실패하면 2.7의 `pipeline-log` 색인에 기록한다" 뒤에 "(Elasticsearch를 붙이기 전에는 Airflow 로그만 쓴다)"를 더한다. `FOR_HUMAN.md`의 `dags/` 줄에서 "← 빈 폴더"를 지운다.

```bash
git add pipelines/dags docs/spec.md FOR_HUMAN.md
git commit -m "feat(collect): bootstrap DAG 추가"
```

---

### Task 4: 미국 일봉·환율·거시·종목 표 확장 (JMC-28, `feature/collect-silver-us-macro`)

**선행:** Task 3과 B3(JMC-30, 분류표·매핑표)이 `develop`에 있다.

**Files:**
- Modify: `pipelines/spark/silver.py`, `pipelines/spark/load_service_db.py`, `pipelines/spark/raw_upload.py`, `pipelines/spark/tests/test_silver.py`, `pipelines/spark/tests/conftest.py`, `pipelines/dags/bootstrap.py`, `pipelines/dags/tests/test_bootstrap.py`, `docs/spec.md`

**Interfaces:**
- Consumes:
  - B1의 `batch_fx_daily(date, usdkrw)`.
  - B3의 `pipelines/collect/etf_category.csv`(열 `market, symbol, name, asset_class, risk_bucket, leveraged`), `pipelines/collect/sector_map.csv`(열 `market, code_prefix, sector`), `pipelines/collect/sector_override.csv`(열 `market, symbol, sector, name`).
  - 원천: `data/raw/us/kis_daily/{파일이름}.csv`와 `data/raw/us/kis_etf_daily/{티커}.csv`(열 `xymd, open, high, low, clos, tvol, tamt` 등), `data/raw/us/kis_daily/_universe.csv`(열 `market, currency, symbol, name, exchange, is_adr, cik, sec_exchange, assets, excd`), `data/raw/us/sec/company_profile.csv`(열 `cik, sic` 등), `data/raw/kr/ecos/{계열}.csv`와 `data/raw/us/fred/{계열}.csv`(열 `date, value`).
- Produces:
  - silver `macro_daily` 열: `series, date, value`. `series`는 파일 이름 그대로(`usdkrw`, `kospi`, `VIXCLS` 등). `market` 파티션은 ECOS가 `kr`, FRED가 `us`.
  - `raw_upload.py --ref --dt YYYY-MM-DD`: `pipelines/collect/*.csv`(분류표, 매핑표, 캘린더)를 `{RAW}/ref/dt={dt}/`로 올린다.
  - `LOAD_ORDER = ["instrument", "price_daily", "fx_daily"]`. B4가 뒤에 `disclosure`, `calendar`를 붙인다.
  - `--market`을 주지 않으면 `silver.py`와 `load_service_db.py`가 두 시장을 차례로 돈다.

- [x] **Step 1: 원천 헤더 확인**

Run: `head -2 data/raw/us/kis_daily/AAPL.csv data/raw/us/kis_daily/_universe.csv data/raw/us/sec/company_profile.csv data/raw/kr/ecos/usdkrw.csv`
Expected: Consumes의 열 이름이 보인다. 다르면 실제 헤더에 맞춘다.

- [x] **Step 2: 실패하는 테스트 추가**

```python
US_HDR = "xymd,clos,open,high,low,tvol,tamt\n"
UNI = "market,currency,symbol,name,exchange,is_adr,cik,sec_exchange,assets,excd\n"

def test_us_symbol_from_universe_not_filename(spark, tmp_path):  # Review Focus 4
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              UNI + "US,USD,BRK.B,Berkshire,NYSE,False,0001067983,NYSE,1,NYS\nUS,USD,NA,Nano Labs,NASDAQ,False,0001872302,Nasdaq,1,NAS\n")
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "BRK_B.csv", US_HDR + "20261117,500,1,1,1,10,5000\n")
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "NA.csv", US_HDR + "20261117,5,1,1,1,10,50\n")
    got = {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "us").collect()}
    assert got == {"BRK.B", "NA"}
    assert {r.symbol for r in silver.instrument(spark, raw_root(tmp_path), "us").collect()} == {"BRK.B", "NA"}

def test_us_etf_included_with_category(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv", UNI)
    write_raw(tmp_path, "us", "kis_etf_daily", "2026-11-18", "TLT.csv", US_HDR + "20261117,90,1,1,1,10,900\n")
    write_ref(tmp_path, "2026-11-18", "etf_category.csv",
              "market,symbol,name,asset_class,risk_bucket,leveraged\nus,TLT,iShares 20+ Year Treasury,bond,risky,false\n")
    r = silver.instrument(spark, raw_root(tmp_path), "us").collect()[0]
    assert (r.symbol, r.is_etf, r.asset_class, r.risk_bucket, r.leveraged, r.currency) == ("TLT", True, "bond", "risky", False, "USD")
    assert silver.price_daily(spark, raw_root(tmp_path), "us").collect()[0].symbol == "TLT"

def test_sector_mapped_by_prefix(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,market,induty_code\n005930,00126380,삼성전자,KOSPI,264\n")
    write_ref(tmp_path, "2026-11-18", "sector_map.csv", "market,code_prefix,sector\nkr,26,반도체·전자\n")
    assert silver.instrument(spark, raw_root(tmp_path), "kr").collect()[0].sector == "반도체·전자"

def test_sector_longest_prefix_wins(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              UNI + "US,USD,AAPL,Apple,NASDAQ,False,0000320193,Nasdaq,1,NAS\n")
    write_raw(tmp_path, "us", "sec", "2026-11-18", "company_profile.csv", "cik,sic\n0000320193,3571\n")
    write_ref(tmp_path, "2026-11-18", "sector_map.csv", "market,code_prefix,sector\nus,35,산업재\nus,357,반도체·전자\n")
    assert silver.instrument(spark, raw_root(tmp_path), "us").collect()[0].sector == "반도체·전자"

def test_sector_override_beats_prefix(spark, tmp_path):
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "_universe.csv",
              "stock_code,corp_code,corp_name,market,induty_code\n105560,00688996,KB금융지주,KOSPI,64992\n003550,00120021,LG,KOSPI,64992\n")
    write_ref(tmp_path, "2026-11-18", "sector_map.csv", "market,code_prefix,sector\nkr,64,금융\nkr,64992,산업재\n")
    write_ref(tmp_path, "2026-11-18", "sector_override.csv", "market,symbol,sector,name\nkr,105560,금융,KB금융지주\n")
    got = {r.symbol: r.sector for r in silver.instrument(spark, raw_root(tmp_path), "kr").collect()}
    assert got == {"105560": "금융", "003550": "산업재"}

def test_macro_daily_series_from_filename(spark, tmp_path):
    write_raw(tmp_path, "kr", "ecos", "2026-11-18", "usdkrw.csv", "date,value\n2026-11-17,1380.5\n")
    r = silver.macro_daily(spark, raw_root(tmp_path), "kr").collect()[0]
    assert (r.series, str(r.date), r.value) == ("usdkrw", "2026-11-17", 1380.5)

def test_us_symbol_with_dollar(spark, tmp_path):
    # 우선주 파일 BAC$E.csv: 경로의 '$'가 %24로 바뀌어 종목 이름이 어긋나지 않는지 본다
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              UNI + "US,USD,BAC$E,Bank of America Pref E,NYSE,False,0000070858,NYSE,1,NYS\n")
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "BAC$E.csv", US_HDR + "20261117,20,1,1,1,10,200\n")
    assert {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "us").collect()} == {"BAC$E"}

def test_kr_etf_price_included(spark, tmp_path):
    # 국내 ETF 일봉은 kis_etf_daily에 국내 주식과 같은 stck_* 열로 있다
    write_raw(tmp_path, "kr", "kis_daily", "2026-11-18", "005930.csv", HDR + "20261117,70000,1,1,1,100,1\n")
    write_raw(tmp_path, "kr", "kis_etf_daily", "2026-11-18", "069500.csv", HDR + "20261117,40000,1,1,1,100,1\n")
    assert {r.symbol for r in silver.price_daily(spark, raw_root(tmp_path), "kr").collect()} == {"005930", "069500"}
```

`write_ref`는 `conftest.py`에 더한다(`ref/dt=…/` 아래에 쓴다). `HDR`은 `test_silver.py`에 이미 있는 국내 헤더다.

- [x] **Step 3: 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`
Expected: 새 테스트 8개 FAIL, 기존 5개 PASS.

- [x] **Step 4: `silver.py` 확장**

- `MARKETS = ["kr", "us"]`. 시장별 열 이름은 `{"kr": 국내 stck_*, "us": xymd·clos·open·high·low·tvol·tamt}` 대응표 하나로 둔다.
- `price_daily`는 두 시장 모두 `kis_daily`와 `kis_etf_daily`를 함께 읽는다. 폴더가 없으면 그 폴더만 빼고 읽는다(Hadoop FileSystem `exists`로 확인. 지금 로컬 `data/raw/kr`에는 `kis_etf_daily`가 아직 없고, 테스트도 대부분 한 폴더만 만든다). 두 폴더가 다 없으면 지금처럼 실패한다.
- `price_daily`의 `us`: 보통주의 종목은 `_universe.csv`의 `symbol`에 `/`와 `.`을 `_`로 바꾼 값을 파일 이름과 맞춰 찾는다(파일 이름만으로는 `BRK_B`를 되돌릴 수 없다). ETF는 파일 이름이 곧 종목이다. CSV를 읽을 때 빈 문자열과 `NA`를 결측으로 바꾸지 않는다. 날짜는 `xymd`, 종가는 `clos`, 거래량 `tvol`, 거래대금 `tamt`.
- `instrument`의 `us`: `_universe.csv`의 보통주(`issuer_id=cik`, `exchange`)에 `company_profile.csv`(여러 `dt`에 있으면 가장 최근 `dt`)의 `sic`로 업종을 붙이고, `etf_category.csv`의 미국 ETF 행을 더한다. `kr`: `induty_code`로 업종을 붙이고 `etf_category.csv`의 국내 ETF 행을 더한다. 업종은 `sector_override.csv`에 `(market, symbol)`이 있으면 그 값, 없으면 `sector_map.csv`에서 코드가 `code_prefix`로 시작하는 행 중 **가장 긴 접두어**의 것이다(`code_prefix`는 2~5자리. 예: 미국 `3571`은 `35`(산업재)가 아니라 `357`(반도체·전자), 국내 지주회사 `64992`는 산업재지만 KB금융지주 등 금융지주 9곳은 override로 금융). 매핑표에 없는 코드와 SIC가 비어 있거나 `0000`인 종목은 `sector`를 null로 둔다(미국 약 410종목, 대부분 BDC·폐쇄형 펀드). ETF는 `sector`가 null이다.
- `macro_daily(spark, raw_root, market)`: `kr`은 `ecos`, `us`는 `fred` 폴더의 모든 계열을 읽는다. 같은 `(series, date)`는 최근 `dt`만.
- `ref` 폴더나 그 안의 파일(`etf_category.csv`, `sector_map.csv`, `sector_override.csv`)이 없으면 실패하지 않고 ETF 행과 업종 없이 만든다(Task 2의 테스트가 이 경우다).
- 세 함수를 `TABLES`에 등록한다.

- [x] **Step 5: 통과 확인**

Run: Step 3과 같은 명령
Expected: `13 passed`.

- [x] **Step 6: `load_service_db.py`에 `fx_daily` 추가, `raw_upload.py`에 `--ref` 추가**

`fx_daily`: silver `macro_daily`의 `series = 'usdkrw'`를 `batch_fx_daily`에 `ON CONFLICT (date) DO UPDATE`로 넣는다. 시장과 무관하므로 `market`이 `kr`일 때만 돈다.

- [x] **Step 7: `bootstrap.py`에서 `--market kr`을 떼고 `raw_upload_ref` 태스크를 더한다**

`raw_upload_ref`는 `raw_upload_kr`, `raw_upload_us`와 나란히 돈다. `tests/test_bootstrap.py`도 같이 고친다: 루트에 `raw_upload_ref`, 태스크 수 5, `load_service_db` 명령에서 `--market kr`이 빠진다. 고친 뒤 `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`가 통과한다.

- [x] **Step 8: 끝까지 실행**

Run: `dc exec airflow-scheduler airflow dags test bootstrap 2026-11-19`
Expected: 모든 태스크 `success`. 아래 질의가 모두 참이다.

```sql
select market, count(*) from batch_instrument group by market;          -- kr, us 두 행
select count(*) from batch_instrument where symbol in ('NA', 'BRK.B');  -- 2
select market, count(*) from batch_instrument where is_etf group by market;  -- kr 5, us 12 (etf_category.csv 행 수)
select b.market, max(p.date) from batch_price_daily p join batch_instrument b on b.id = p.instrument_id group by b.market;  -- 두 시장의 최신 거래일
select max(date) from batch_fx_daily;                                   -- 최근 영업일
select market, count(*) from batch_instrument where not is_etf and sector is null group by market;  -- 국내 0, 미국 약 410(SIC 없는 BDC·펀드). 더 많으면 빠진 코드를 B3 담당에게 알린다
```

`batch_price_daily`의 시장별 행 수가 silver `price_daily`의 시장별 행 수와 같다.

2026-11-19 실행 결과: 처음에는 미국 silver가 575행 많았다(지금 유니버스에 없는 옛 파일 `CO_.csv`). 리뷰 뒤 `silver`가 유니버스에 없는 미국 주식 파일을 빼도록 고쳐 두 시장 모두 행 수가 같다. 미국 종목 이름 하나가 214자라 `load_service_db`가 `name`을 200자로 자른다.

국내 ETF 일봉은 `kis_prices.py kr_etf`를 돌린 뒤에야 들어온다. 그 전에는 국내 ETF 5종목이 `batch_instrument`에만 있고 시세가 없다(완료 조건 밖).

- [x] **Step 9: 명세서 고치기**

`docs/spec.md` 2.3에 세 가지를 맞춘다: raw 표에 `ref` 행(`/lake/raw/ref/dt=YYYY-MM-DD/`, `pipelines/collect/*.csv` 분류표·매핑표·캘린더), `macro_daily`의 `market` 파티션 뜻(ECOS는 `kr`, FRED는 `us`), `instrument` 열의 `corp_code/cik`를 실제 열 이름 `issuer_id`(국내 corp_code, 미국 cik)로. 4.2 `batch_fx_daily` 행에 원천(ECOS `usdkrw`)을 적는다.

- [x] **Step 10: 커밋·MR**

작업 트리에 먼저 있던 `raw_upload.py`의 `.tmp` 건너뛰기는 따로 커밋한다.

```bash
# SKIP_SUFFIXES의 .tmp 줄만 담은 파일을 인덱스에 올려 커밋한다(git add -p는 대화형이라 못 쓴다)
git commit -m "fix(collect): raw 적재가 쓰다 멈춘 .tmp 파일을 건너뛰도록 수정"
git add pipelines/spark pipelines/dags docs/spec.md
git commit -m "feat(collect): 미국 일봉·거시·환율·종목 속성 적재 추가"
```

---

## 이 계획에 없는 것

- B1~B5(Django 표, 수집 보강, 분류표, 재무·이벤트·공시, 일일 DAG). 강지환 담당이고 설계 문서 6절에 있다.
- `listed_at`은 초기 단계에서 채우지 않는다(국내 `est_dt`는 설립일이고 상장일 출처가 없다. KRX 승인 뒤에 정한다).
