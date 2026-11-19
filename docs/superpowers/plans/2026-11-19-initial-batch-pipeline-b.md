# 초기 단계 배치 파이프라인 (B 담당분) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 서비스 DB 표를 만들고, 일봉을 매일 이어 받게 하고, 기준표·재무·이벤트·공시를 정제해 `daily_kr`·`daily_us` DAG가 매 거래일 서비스 DB까지 채우게 한다(강지환 담당 카드 JMC-25, 29, 30, 31, 32).

**Architecture:** 서비스 DB 표는 Django 마이그레이션으로만 만든다. 수집 보강은 기존 `pipelines/collect/` 스크립트에 모드를 더하는 방식이다. Spark 잡과 DAG는 A 담당분이 만든 틀(`silver.py`의 `TABLES`, `load_service_db.py`의 `LOADERS`·`LOAD_ORDER`, `pipelines/dags/common.py`)에 표와 DAG를 더하기만 한다.

**Tech Stack:** Django 5.2(LTS), psycopg 3, PostgreSQL 16, pandas, PySpark 3.5.4, Airflow 2.10.5, pytest

**Spec:** `docs/superpowers/specs/2026-11-19-initial-batch-pipeline-design.md` (설계), `docs/spec.md` 1장·2.2~2.5·3.7·4.2 (명세서), A 담당분 계획 `docs/superpowers/plans/2026-11-19-initial-batch-pipeline-a.md`(B가 기대는 인터페이스)

**범위:** 설계 문서 6절의 B1~B5만 다룬다. A1~A4(이정훈)는 A 계획서에 있다. 태스크 하나가 카드·브랜치·MR 하나다.

## Global Constraints

- 종목 식별은 `(market, symbol)`. `market`은 `kr`/`us`, 통화는 `KRW`/`USD`. 미국 클래스주는 `BRK.B` 표기로 저장한다.
- 일별 데이터의 `date`는 그 시장의 거래일(현지 날짜)이다. 시각은 UTC로 저장한다.
- 티커 CSV는 `keep_default_na=False`로 읽는다(미국 티커 `NA`).
- Spark는 `batch_*` 표를 `overwrite`로 쓰지 않는다. `stg_*` 표에만 `overwrite`로 쓴다.
- 비밀값은 루트 `.env`만 쓴다. 키와 토큰을 로그에 찍지 않는다. `.env`, `data/`는 커밋하지 않는다.
- KIS는 시세 조회 TR(`FHKST03010100`, `HHDFS76240000`)만 쓴다. 주문·잔고 API를 호출하지 않는다. 비공식 수집 라이브러리를 쓰지 않는다.
- DAG 파일에는 수집·변환 로직을 쓰지 않는다. 수집은 `pipelines/collect/` 스크립트를 부르기만 한다.
- 배치 표의 표 이름·열 이름은 명세서 4.2가 기준이다. 바꾸면 명세서와 마이그레이션을 같은 MR에서 고치고 정훈 님에게 알린다.
- 작업 흐름: 태스크를 시작할 때 `notion-task-link`로 카드를 연결하고 `develop`에서 카드의 브랜치를 딴다. 커밋은 `<타입>(<영역>): <한글 요약>`. MR 전에 `/ponytail-review`, 푸시는 `CLAUDE.md`의 MR 푸시 옵션(대상 `develop`), 직후 `notion-task-finish`(리뷰).
- 모든 `docker compose` 명령은 저장소 루트에서 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch`로 시작한다. 아래에서는 `dc`로 줄여 쓴다.
- 환경 준비: 각 태스크를 시작하기 전에 `.env`, `.venv`, `data/raw`가 있는지 확인한다. 없으면 README '환경 준비'를 따른다.

## 태스크 순서

| 순서 | 태스크 | 선행 |
| --- | --- | --- |
| 1 | Task 1 (B1, JMC-25) Django 뼈대와 배치 표 | 없음. **A2가 이 태스크를 기다리므로 가장 먼저** |
| 2 | Task 2 (B3, JMC-30) ETF 분류표·업종 매핑표·캘린더 | 없음. Task 3의 `kr_etf`가 분류표를 읽으므로 Task 3보다 먼저 |
| 3 | Task 3 (B2, JMC-29) KIS 일봉 증분 갱신과 국내 ETF | Task 2 |
| 4 | Task 4 (B4, JMC-31) 재무·이벤트·공시 silver와 공시·캘린더 적재 | A3(`bootstrap` DAG), Task 2. 캘린더 적재는 A4의 `raw_upload --ref`도 필요 |
| 5 | Task 5 (B5, JMC-32) `daily_kr`, `daily_us` DAG | A3, Task 2, Task 3 |

## Review Focus

1. **Spark가 SQL로 넣는 행**: Django 모델의 `default`는 DB 기본값이 아니다. 키가 아닌 열을 빼고 `INSERT`해도 실패하지 않고 불리언은 정한 값이 들어간다 → Task 1 테스트.
2. **수정주가 변경**: 증분 갱신에서 겹치는 구간의 종가가 하나라도 다르면 그 종목은 2016년부터 다시 받는다 → Task 3 테스트.
3. **새 상장 종목과 빈 파일**: `update`가 파일이 없는 유니버스 종목은 처음부터 받고, 유니버스에서 빠진 종목은 건드리지 않는다 → Task 3 테스트.
4. **휴장일과 Airflow 실행 날짜**: 18:30에 도는 `daily_kr`은 그날, 08:00 KST에 도는 `daily_us`는 미국 전날을 거래일로 본다. 휴장일이면 뒤 태스크가 모두 건너뛰어진다 → Task 5 테스트.
5. **국내 이벤트 걸러내기**: `events_dilution`의 `listed & ~is_correction` 행만 남고, `event_type`이 명세서 2.3의 자체 분류 값이다 → Task 4 테스트.
6. **4분기 재무**: 손익 계정의 4분기 값은 연간 값에서 1~3분기를 빼서 만든다(재무상태표 계정은 빼지 않는다) → Task 4 테스트.

## File Structure

| 파일 | 맡는 일 | 태스크 |
| --- | --- | --- |
| `backend/manage.py`, `backend/config/{settings,urls,asgi,wsgi}.py` | Django 프로젝트 뼈대 | 1 |
| `backend/requirements.txt` | Django·psycopg 의존성 | 1 |
| `backend/market/models.py`, `backend/market/migrations/` | 배치 표 10개 | 1 |
| `backend/market/tests.py` | Spark 계약(표 이름, 유일 제약, DB 기본값) 테스트 | 1 |
| `backend/accounts/models.py`, `backend/accounts/migrations/` | 사용자 모델 | 1 |
| `pipelines/collect/etf_category.csv` | ETF 분류표 | 2 |
| `pipelines/collect/sector_map.csv` | 업종 매핑표 | 2 |
| `pipelines/collect/make_calendar.py` | 일봉 날짜 + 손으로 적은 휴장일로 캘린더 생성 | 2 |
| `pipelines/collect/calendar_kr.csv`, `calendar_us.csv` | 거래일 캘린더 | 2 |
| `pipelines/collect/kis_prices.py` | `update`, `kr_etf` 모드 | 3 |
| `pipelines/collect/tests/test_kis_update.py` | 증분 병합 판단 테스트 | 3 |
| `pipelines/spark/silver.py` | `financial_q`, `event`, `disclosure` 함수 추가 | 4 |
| `pipelines/spark/load_service_db.py` | `disclosure`, `calendar` 로더 추가 | 4 |
| `pipelines/spark/tests/test_silver_fin.py` | 재무·이벤트·공시 변환 테스트 | 4 |
| `pipelines/collect/us_sec.py` | `daily` 모드(공시 이력 zip만) | 5 |
| `pipelines/dags/common.py` | `is_trading_day()` 추가 | 5 |
| `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py` | 일일 DAG | 5 |
| `pipelines/dags/tests/test_trading_day.py` | 휴장일·실행 날짜 판단 테스트 | 5 |

---

### Task 1: Django 뼈대와 배치 표 마이그레이션 (B1, JMC-25, `feature/backend-batch-tables`)

**Files:**
- Create: `backend/manage.py`, `backend/config/__init__.py`, `settings.py`, `urls.py`, `asgi.py`, `wsgi.py`, `backend/requirements.txt`, `backend/market/`(앱), `backend/accounts/`(앱)
- Modify: `.env.example`(`DJANGO_SECRET_KEY`), `README.md`('환경 준비'에 마이그레이션 명령)
- Delete: `backend/.gitkeep`

**Interfaces:**
- Produces (A2·A4·Task 4가 쓴다):
  - 표 이름은 `Meta.db_table`로 명세서 4.2와 같게 고정한다(Django 기본값 `market_batchinstrument`를 쓰지 않는다).
  - 외래키 열 이름은 `instrument_id`(필드 이름 `instrument`).
  - 모든 표의 기본키는 `id bigint`(BigAutoField).
  - 유일 제약: `batch_instrument(market, symbol)`, `batch_price_daily(instrument_id, date)`, `batch_fx_daily(date)`, `batch_vol_forecast`·`batch_risk_score`·`batch_fundamentals`·`batch_cluster`의 `(instrument_id, as_of)`, `batch_cluster_candidate(cluster_id, as_of, instrument_id)`, `batch_disclosure(source_id)`(Task 4에서 `(instrument_id, source_id)`로 바꾼다), `batch_calendar(market, date)`.
- 열과 형:

| 표 | NOT NULL 열 | 비워 둘 수 있는 열 | DB 기본값(`db_default`) |
| --- | --- | --- | --- |
| `batch_instrument` | market(2), symbol(20), currency(3) | name, exchange, sector, asset_class, risk_bucket, listed_at | is_etf=false, leveraged=false, active=true |
| `batch_price_daily` | instrument, date, close | open, high, low, volume(bigint), value | |
| `batch_fx_daily` | date, usdkrw | | |
| `batch_vol_forecast` | instrument, as_of, sigma_ann, method | | |
| `batch_risk_score` | instrument, as_of, method | total, grade(smallint), s_vol, s_drawdown, s_liquidity, s_financial, s_event | new_listing=false, insufficient=false |
| `batch_fundamentals` | instrument, as_of | per, pbr, per_sector_pct, per_5y_pct, pbr_sector_pct, pbr_5y_pct, op_income_yoy, ma200_gap, ma200_days(int) | |
| `batch_cluster` | instrument, as_of, cluster_id(int), method | cluster_name | |
| `batch_cluster_candidate` | cluster_id(int), as_of, instrument, rank(smallint) | | |
| `batch_disclosure` | instrument, filed_at(timestamptz), form, title, source_id | event_type, url | |
| `batch_calendar` | market, date, open_utc, close_utc(timestamptz) | | |

  - 가격·지표는 `FloatField`(double precision). Spark silver의 double과 그대로 맞는다.
  - 외래키는 `on_delete=PROTECT`. 종목은 지우지 않고 `active=false`로 둔다.
  - 사용자 모델: `accounts.User(AbstractUser)`. `username`을 없애고 `email`(유일)을 `USERNAME_FIELD`로, `REQUIRED_FIELDS = []`, email로 만드는 `UserManager`. `settings.AUTH_USER_MODEL = "accounts.User"`. nickname·risk_profile·user_key는 가입 기능을 만드는 단계(명세서 6장 3단계)에서 더한다.
  - 설정: DB 접속 정보는 `POSTGRES_*`. 환경변수가 있으면 그 값을, 없으면 루트 `.env`를 읽는다(`pipelines/collect/common.py`의 `load_env()`처럼 직접 파싱, 새 의존성 없음). `TIME_ZONE = "UTC"`, `USE_TZ = True`, `LANGUAGE_CODE = "ko-kr"`. `SECRET_KEY`는 `DJANGO_SECRET_KEY`.
  - 호스트에서 실행할 때는 `POSTGRES_HOST=localhost`를 앞에 붙인다(`.env`의 `postgres`는 컨테이너 안 주소).

- [ ] **Step 1: 준비**

`.env`에 `POSTGRES_*`가 채워져 있는지 확인한다. Docker Desktop을 켜고 postgres만 띄운다.
Run: `dc up -d postgres` 후 `dc ps postgres`
Expected: `healthy`.

- [ ] **Step 2: 뼈대와 의존성**

`backend/requirements.txt`에 `Django>=5.2,<5.3`, `psycopg[binary]>=3.2,<3.3`. 설치는 루트 `.venv`에 한다.
Run: `.venv/Scripts/pip install -r backend/requirements.txt` 후 `cd backend && ../.venv/Scripts/django-admin startproject config .` 그리고 `../.venv/Scripts/python manage.py startapp market`, `startapp accounts`
`settings.py`를 위 Interfaces대로 고친다. `.env.example`에 `DJANGO_SECRET_KEY=`를 값 없이 더한다.

- [ ] **Step 3: 실패하는 테스트 작성 (`market/tests.py`)**

```python
from django.db import IntegrityError, connection, transaction
from django.test import TestCase

BATCH_TABLES = {
    "batch_instrument", "batch_price_daily", "batch_fx_daily", "batch_vol_forecast", "batch_risk_score",
    "batch_fundamentals", "batch_cluster", "batch_cluster_candidate", "batch_disclosure", "batch_calendar",
}


def sql(q, params=()):
    with connection.cursor() as c:
        c.execute(q, params)
        return c.fetchall() if c.description else None


class BatchContractTests(TestCase):
    def test_all_batch_tables_exist(self):
        assert BATCH_TABLES <= set(connection.introspection.table_names())

    def test_spark_style_insert_gets_db_defaults(self):  # Review Focus 1
        row = sql("insert into batch_instrument (market, symbol, currency) values ('kr', '005930', 'KRW') "
                  "returning active, is_etf, leveraged")
        assert row == [(True, False, False)]

    def test_instrument_key_unique(self):
        sql("insert into batch_instrument (market, symbol, currency) values ('us', 'NA', 'USD')")
        with self.assertRaises(IntegrityError), transaction.atomic():
            sql("insert into batch_instrument (market, symbol, currency) values ('us', 'NA', 'USD')")

    def test_price_daily_key_unique_and_fk_column(self):
        (iid,), = sql("insert into batch_instrument (market, symbol, currency) values ('kr', '000660', 'KRW') returning id")
        q = "insert into batch_price_daily (instrument_id, date, close) values (%s, '2026-11-18', 1.0)"
        sql(q, [iid])
        with self.assertRaises(IntegrityError), transaction.atomic():
            sql(q, [iid])
```

- [ ] **Step 4: 실패 확인**

Run: `cd backend && POSTGRES_HOST=localhost ../.venv/Scripts/python manage.py test market`
Expected: FAIL (표가 없다).

- [ ] **Step 5: 모델 작성과 마이그레이션 생성**

`market/models.py`에 위 표 10개, `accounts/models.py`에 사용자 모델을 쓴다. 유일 제약은 `Meta.constraints`의 `UniqueConstraint`로 이름을 붙인다(예: `uq_instrument_market_symbol`).
Run: `POSTGRES_HOST=localhost ../.venv/Scripts/python manage.py makemigrations accounts market`
Expected: `accounts/migrations/0001_initial.py`, `market/migrations/0001_initial.py`가 생긴다. 사용자 모델은 첫 `migrate` 전에 있어야 한다.

- [ ] **Step 6: 통과 확인**

Run: Step 4와 같은 명령
Expected: `Ran 4 tests ... OK`.

- [ ] **Step 7: 실제 DB에 적용**

Run: `POSTGRES_HOST=localhost ../.venv/Scripts/python manage.py migrate` 후 `dc exec postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "\dt batch_*"`
Expected: 표 10개. `\d batch_price_daily`에 `instrument_id`와 유일 제약이 보인다. `manage.py makemigrations --check`가 "No changes detected".

- [ ] **Step 8: README 고치고 커밋·MR**

README '환경 준비'에 4단계 뒤로 `pip install -r backend/requirements.txt`와 `cd backend && POSTGRES_HOST=localhost ../.venv/Scripts/python manage.py migrate`를 더한다. MR을 올린 뒤 정훈 님에게 A2를 시작해도 된다고 알린다.

```bash
git add backend .env.example README.md
git commit -m "feat(backend): Django 뼈대와 배치 표 마이그레이션 추가"
```

---

### Task 2: ETF 분류표·업종 매핑표·거래일 캘린더 (B3, JMC-30, `feature/collect-reference-tables`)

**Files:**
- Create: `pipelines/collect/etf_category.csv`, `pipelines/collect/sector_map.csv`, `pipelines/collect/make_calendar.py`, `pipelines/collect/calendar_kr.csv`, `pipelines/collect/calendar_us.csv`
- Modify: `pipelines/collect/README.md`(기준표 세 가지 설명)

**Interfaces:**
- Produces (A4, Task 3, Task 4, Task 5가 쓴다):
  - `etf_category.csv` 열 `market, symbol, name, asset_class, risk_bucket, leveraged`. `leveraged`는 `true`/`false`. 값은 명세서 3.7.
  - `sector_map.csv` 열 `market, code_prefix, sector`. `code_prefix`는 2~5자리 문자열(`01`처럼 앞의 0 유지)이고 가장 긴 접두어가 이긴다. 기본은 2자리, 2자리 안에 업종이 섞인 곳만 더 긴 행을 둔다. 금융업은 `sector == '금융'`. 코드로 나눌 수 없는 종목은 `sector_override.csv`(`market, symbol, sector, name`)가 먼저다(지주회사 `64992` 중 금융지주).
  - `calendar_{kr,us}.csv` 열 `market, date, open_utc, close_utc`. 거래일만 행이 있다(휴장일은 행이 없다). 시각은 ISO 8601 UTC(`2026-11-18T00:00:00Z`).
- Consumes: `data/raw/kr/dart/company_info.csv`(`induty_code`), `data/raw/us/sec/company_profile.csv`(`sic`), `data/raw/kr/kis_daily/005930.csv`(`stck_bsop_date`), `data/raw/us/kis_etf_daily/SPY.csv`(`xymd`).

- [ ] **Step 1: `etf_category.csv`**

미국 12개(`kis_prices.US_ETF`)와 국내 1차 목록(명세서 7장: KODEX 200과 대표 채권·머니마켓 ETF).

| market | symbol | asset_class | risk_bucket | leveraged |
| --- | --- | --- | --- | --- |
| us | SPY, QQQ, IWM, SOXX, SMH, XLK, XLF, XLE, XLV, EWY | equity | risky | false |
| us | TLT | bond | risky(장기채) | false |
| us | GLD | commodity | risky | false |
| kr | 069500 KODEX 200 | equity | risky | false |
| kr | 114260 KODEX 국고채3년 | bond | safe | false |
| kr | 153130 KODEX 단기채권 | bond | safe | false |
| kr | 148070 KIWOOM 국고채10년(옛 KOSEF) | bond | risky(장기채) | false |
| kr | 357870 TIGER CD금리투자KIS(합성) | cash | safe | false |

국내 종목코드와 이름은 운용사·KRX 공시 화면에서 확인한다. 틀린 코드는 같은 성격의 다른 ETF로 바꾸고 이 표도 고친다.

- [ ] **Step 2: `sector_map.csv`**

자체 업종 이름(15개 안팎, 예: 반도체·전자, IT·소프트웨어, 통신, 금융, 부동산, 헬스케어, 소재·화학, 에너지, 산업재, 자동차·운송장비, 운송, 필수소비재, 경기소비재, 유틸리티, 건설)을 정하고, 국내 KSIC 대분류 2자리와 미국 SIC 2자리를 각각 이 이름에 매핑한다.

Run: (확인용, 커밋하지 않는다)
```bash
cd pipelines/collect && ../../.venv/Scripts/python -c "
import pandas as pd
m = pd.read_csv('sector_map.csv', dtype=str)
kr = pd.read_csv('../../data/raw/kr/kis_daily/_universe.csv', dtype=str, keep_default_na=False)
us = pd.read_csv('../../data/raw/us/sec/company_profile.csv', dtype=str, keep_default_na=False)
for mk, codes in (('kr', kr['induty_code']), ('us', us['sic'])):
    have = set(m[m.market == mk].code_prefix)
    miss = sorted({c[:2] for c in codes if c[:2] and c[:2] not in have})
    print(mk, 'missing', miss)"
```
Expected: `kr missing []`, `us missing []`.

- [ ] **Step 3: `make_calendar.py`와 캘린더 생성**

`make_calendar.py`는 과거 거래일을 대표 종목 일봉 날짜에서 뽑고(국내 `005930`, 미국 `SPY`), 마지막 일봉 다음 날부터 `2027-06-30`까지는 평일에서 손으로 적은 휴장일을 뺀다. 장 시간은 국내 09:00~15:30 KST, 미국 09:30~16:00 America/New_York이고 `zoneinfo`로 UTC로 바꾼다(미국 서머타임 자동 반영). 예외(국내 연초 첫 거래일·수능일 10:00 개장, 미국 조기 폐장 13:00)는 휴장일 목록 옆에 `{날짜: (개장, 폐장)}`으로 손으로 적는다. 휴장일과 예외는 KRX·NYSE가 공지한 표에서 옮긴다.

Run: `cd pipelines/collect && ../../.venv/Scripts/python make_calendar.py`
Expected: 두 CSV가 생긴다. `calendar_us.csv`에 `2026-11-26`(추수감사절) 행이 없고 `2026-11-27`의 `close_utc`가 `18:00:00Z`다. `calendar_kr.csv`에 `2026-12-25`, `2026-12-31` 행이 없다. 2026-11 국내 행의 `open_utc`가 `00:00:00Z`다.

- [ ] **Step 4: README 고치고 커밋·MR**

`pipelines/collect/README.md`에 기준표 세 가지와 `make_calendar.py` 실행 시점(휴장일 표를 고칠 때, 일봉을 크게 다시 받은 뒤)을 적는다.

```bash
git add pipelines/collect/etf_category.csv pipelines/collect/sector_map.csv pipelines/collect/make_calendar.py pipelines/collect/calendar_*.csv pipelines/collect/README.md
git commit -m "feat(collect): ETF 분류표·업종 매핑표·거래일 캘린더 추가"
```

---

### Task 3: KIS 일봉 증분 갱신과 국내 ETF 모드 (B2, JMC-29, `feature/collect-kis-update`)

**선행:** Task 2(`etf_category.csv`)가 `develop`에 있다.

**Files:**
- Modify: `pipelines/collect/kis_prices.py`, `pipelines/collect/CLAUDE.md`('이어받기'의 `kis_prices.py` 설명과 실행 예), `pipelines/collect/README.md`
- Create: `pipelines/collect/tests/test_kis_update.py`

**Interfaces:**
- Produces (Task 5가 부른다):
  - `python kis_prices.py kr_etf`: `etf_category.csv`의 `market == 'kr'` 종목을 `data/raw/kr/kis_etf_daily/{코드}.csv`로 받는다(이미 받은 종목은 건너뛰기, `us_etf`와 같은 구조). `all`에도 들어간다.
  - `python kis_prices.py update {kr|kr_etf|us|us_etf}...`: 인자로 준 대상만 증분 갱신한다.
  - `merge_update(old, new, date_col, close_col) -> pd.DataFrame | None`: 겹치는 날짜의 종가가 모두 같으면 새 날짜만 붙인 표를, 하나라도 다르면 `None`(전체 다시 받기)을 돌려준다. 종가는 `float`으로 바꿔 비교한다(국내 `stck_bsop_date`/`stck_clpr`, 미국 `xymd`/`clos`).
- 증분 규칙(명세서 2.2):
  - 국내: 파일의 마지막 날짜 30일 전부터 오늘까지 `kis.kr_daily` 한 번.
  - 미국: `kis.us_daily(symbol, excd, "")` 한 번(최근 100거래일이 와서 30일을 덮는다).
  - `merge_update`가 `None`이면 `kr_one`/`us_one`으로 2016년부터 다시 받는다.
  - 유니버스(`kr`·`us`는 `kr_universe()`/`us_universe()`를 다시 만들어 `_universe.csv` 갱신, ETF는 `etf_category.csv`·`US_ETF`)에 있는데 파일이 없거나 빈 파일(10바이트 미만)이면 처음부터 받는다. 유니버스에서 빠진 종목 파일은 건드리지 않는다.
  - 병렬·실패 기록은 기존 `run_parallel`과 `_failed.csv`를 그대로 쓴다.
  - `_meta.json`에 `updated_at`, `appended`, `refetched`, `new`, `failed`를 더한다(`write_meta`).
- 예상 시간: 실제 한도(초당 약 4회) 기준 국내 약 10분, 미국 약 25분.

- [ ] **Step 1: 원천 헤더 확인**

Run: `head -2 data/raw/kr/kis_daily/005930.csv data/raw/us/kis_etf_daily/SPY.csv`
Expected: `stck_bsop_date, stck_clpr`, `xymd, clos`가 보인다. 다르면 이 태스크의 열 이름을 고친다.

- [ ] **Step 2: 실패하는 테스트 작성 (`tests/test_kis_update.py`)**

```python
import pandas as pd
import pytest

from kis_prices import merge_update

K = dict(date_col="stck_bsop_date", close_col="stck_clpr")


def df(rows):
    return pd.DataFrame(rows, columns=["stck_bsop_date", "stck_clpr"], dtype=str)


def test_appends_only_new_dates():
    old = df([("20261116", "100"), ("20261117", "101")])
    new = df([("20261117", "101"), ("20261118", "102")])
    got = merge_update(old, new, **K)
    assert list(got["stck_bsop_date"]) == ["20261116", "20261117", "20261118"]


def test_changed_close_in_overlap_means_refetch():  # Review Focus 2
    old = df([("20261116", "100"), ("20261117", "101")])
    new = df([("20261116", "50"), ("20261117", "50.5"), ("20261118", "51")])
    assert merge_update(old, new, **K) is None


def test_same_value_different_format_is_not_a_change():
    old = pd.DataFrame({"xymd": ["20261117"], "clos": ["123.4500"]})
    new = pd.DataFrame({"xymd": ["20261117", "20261118"], "clos": ["123.45", "124"]})
    assert len(merge_update(old, new, date_col="xymd", close_col="clos")) == 2


def test_no_new_rows_returns_old_unchanged():
    old = df([("20261117", "101")])
    assert merge_update(old, df([("20261117", "101")]), **K).equals(old)
```

Run 위치는 `pipelines/collect`(스크립트가 `import kis`처럼 같은 폴더 모듈을 부르므로 `tests/conftest.py`에서 상위 폴더를 `sys.path`에 넣는다).

- [ ] **Step 3: 실패 확인**

Run: `cd pipelines/collect && ../../.venv/Scripts/python -m pytest tests -q` (루트 `.venv`에 `pytest`가 없으면 `dc exec -w /opt/project/pipelines/collect airflow-scheduler pytest tests -q`)
Expected: FAIL (`merge_update` 없음).

- [ ] **Step 4: 구현**

`merge_update`, `kr_etf()`, `update(targets)`를 쓴다. 파일 첫머리 사용법 설명에 두 모드를 더한다. 주문·잔고 경로를 부르는 코드가 없는지 `grep -n "trading\|order" pipelines/collect/kis*.py`로 확인한다.

- [ ] **Step 5: 통과 확인**

Run: Step 3과 같은 명령
Expected: `4 passed`.

- [ ] **Step 6: 실제 실행 확인** (Review Focus 2, 3)

Run: `cd pipelines/collect && ../../.venv/Scripts/python kis_prices.py kr_etf` 후 `../../.venv/Scripts/python kis_prices.py update kr_etf us_etf`
Expected: `data/raw/kr/kis_etf_daily/069500.csv`가 있다. 두 번째 명령 로그에 `appended`·`refetched` 수가 나오고, `SPY.csv`의 마지막 날짜가 미국 최근 거래일이다.

Run: `../../.venv/Scripts/python kis_prices.py update kr us` (백그라운드, `>> ../../data/raw/kis_update.log`)
Expected: 국내·미국 `_meta.json`의 `updated_at`이 지금이고 `failed`가 0에 가깝다. `005930.csv`의 마지막 날짜가 국내 최근 거래일이다.

수정주가 확인: `005930.csv`의 마지막에서 10번째 행 종가를 손으로 바꾼 뒤 `update kr`을 다시 돌린다.
Expected: 로그에 `005930` 다시 받기 1건, 파일의 그 행이 원래 값으로 돌아온다.

- [ ] **Step 7: 문서 고치고 커밋·MR**

`pipelines/collect/CLAUDE.md`의 "`kis_prices.py`: 종목 파일이 있으면 통째로 건너뛴다…(증분 갱신 모드 없음)"을 `update` 모드 설명으로 바꾸고, 실행 예에 `kr_etf`, `update`를 더한다.

```bash
git add pipelines/collect/kis_prices.py pipelines/collect/tests pipelines/collect/CLAUDE.md pipelines/collect/README.md
git commit -m "feat(collect): KIS 일봉 증분 갱신과 국내 ETF 모드 추가"
```

---

### Task 4: 재무·이벤트·공시 silver와 공시·캘린더 적재 (B4, JMC-31, `feature/collect-silver-fin-disclosure`)

**선행:** A3(`bootstrap` DAG)와 Task 2가 `develop`에 있다. 캘린더 적재는 A4의 `raw_upload.py --ref`(기준표를 `{RAW}/ref/dt=…/`에 올린다)가 필요하다. A4가 아직이면 Step 1~7을 먼저 하고, A4가 합쳐진 뒤 `git pull --rebase origin develop`으로 받아 Step 8~9를 한다.

**Files:**
- Modify: `pipelines/spark/silver.py`, `pipelines/spark/load_service_db.py`
- Create: `pipelines/spark/tests/test_silver_fin.py`

**Interfaces:**
- Consumes:
  - A2·A4의 `silver.TABLES`(시그니처 `(spark, raw_root, market) -> DataFrame`), `load_service_db.LOADERS`(시그니처 `(spark, market, full) -> None`), `LOAD_ORDER`, `common.py`의 `RAW`, `SILVER`, `jdbc_url()`, `jdbc_props()`, `pg_connect()`, 테스트 도우미 `write_raw`, `write_ref`, `raw_root`. **시작 전에 `develop`의 실제 이름을 확인하고 다르면 이 계획을 맞춘다.**
  - 원천(raw `dt` 폴더 아래 같은 이름):
    - 국내 `kr/dart/financials_major.csv.gz`(DART `fnlttMultiAcnt` 응답 열: `bsns_year, corp_code, stock_code, reprt_code, fs_div, account_nm, thstrm_amount` 등), `kr/dart/events_dilution.csv`(`rcept_dt, corp_code, stock_code, etype, report_nm, rcept_no, is_correction, listed`), `kr/dart/disclosures_AB.csv.gz`(`corp_code, stock_code, corp_cls, report_nm, rcept_no, rcept_dt`)
    - 미국 `us/sec/facts_major.csv.gz`(`cik, taxonomy, concept, unit, start, end, val, fp, form, filed`), `us/sec/events.csv`, `us/sec/filings.csv.gz`(`cik, form, filing_date, accession, items, primary_doc`), `us/kis_daily/_universe.csv`(`cik → symbol`)
    - 기준표 `ref/calendar_{kr,us}.csv`
- Produces:
  - silver `financial_q`: `market, symbol, period_end(date), revenue, op_income, net_income, assets, liabilities, equity(double)`. 손익 세 계정은 **분기(3개월) 값**, 재무상태표 세 계정은 분기 말 잔액.
    - 국내: 통화 `KRW`만(국내 상장 외국 기업 24곳은 빠진다). 분기 단위로 연결(`CFS`)이 있으면 연결, 없으면 별도(`OFS`). 계정 `매출액→revenue, 영업이익→op_income, 당기순이익(손실)→net_income, 자산총계→assets, 부채총계→liabilities, 자본총계→equity`. 금액은 쉼표를 떼고 `-`는 결측. 분기 말은 `thstrm_dt`의 끝 날짜(12월 결산이 아닌 회사가 약 1.7%). 분기·반기 보고서의 `thstrm_amount`는 3개월 값이고(삼성전자 2023으로 확인), 4분기 손익은 연간 − (1~3분기 합), 세 분기가 다 있을 때만. 보고서 하나의 금액 전체가 1,000배·100만 배인 원천 오류(약 30건)는 자산총계가 회사 중앙값과 10^2.5배 넘게 차이 나면 1,000의 거듭제곱으로 되돌린다.
    - 미국: 단위 `USD`만. 계정 우선순위 `revenue = Revenues > RevenueFromContractWithCustomerExcludingAssessedTax > SalesRevenueNet > ifrs Revenue`, `op_income = OperatingIncomeLoss > ifrs ProfitLossFromOperatingActivities`, `net_income = NetIncomeLoss > ifrs ProfitLoss`, `assets = Assets`, `liabilities = Liabilities`, `equity = StockholdersEquity > ifrs Equity`. 손익은 기간 80~100일 행을 분기로, 350~380일 행을 연간으로 본다. 같은 `(cik, concept, start, end)`은 `filed`가 가장 늦은 값. 4분기 = 연간 − 같은 회계연도 1~3분기인데, 연간만 나중에 고쳐 내는 회사가 있어(HPQ 2014 분사 반영) **최초 공시 값끼리** 뺀다. 한 CIK에 티커가 여럿이면 티커마다 행을 만든다.
    - 알려진 한계: 4분기 손익은 사업보고서·10-K가 연간을 재분류(중단영업 등)하면 음수가 될 수 있다(국내 182행, 미국은 원천 음수 포함 359행, 각 0.2%).
  - silver `event`: `market, symbol, filed_at(date), event_type, source_id, title`.
    - 국내: `listed == True & is_correction == False`만. `etype`(rights_offering, cb, bw, eb) → `dilution`. `source_id = rcept_no`, `title = report_nm`.
    - 미국: `offering`, `unregistered_equity` → `dilution`, `non_reliance_restatement` → `restatement`, 나머지(`shelf`, `delisting_notice`, `bankruptcy`, `auditor_change`, `late_filing`)는 그대로. `source_id = accession`, `title = form + ' ' + items`.
  - silver `disclosure`: `market, symbol, filed_at(date), form, title, source_id, url`.
    - 국내: `corp_cls in (Y, K)`이고 `stock_code`가 있는 행. `form`은 `report_nm`에서 앞의 `[…]`와 뒤의 `(…)`를 뗀 이름, `title = report_nm`, `source_id = rcept_no`, `url = https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}`.
    - 미국: `source_id = accession`, `url = https://www.sec.gov/Archives/edgar/data/{cik 앞의 0 제거}/{accession에서 - 제거}/{primary_doc}`, `title = form + ' ' + items`.
    - 두 시장의 `source_id` 형식이 달라(국내 14자리 숫자, 미국 `0000000000-YY-NNNNNN`) 겹치지 않는다. 미국은 한 CIK의 티커마다 같은 `source_id`가 들어가므로 `batch_disclosure`의 키를 `(instrument, source_id)`로 바꾼다(마이그레이션 `0002`, 명세서 4.2).
  - 로더 `disclosure`: silver `disclosure`에 `event`의 `event_type`을 `(symbol, source_id)`로 붙이고, `batch_instrument`와 조인(없는 종목은 버린다), `filed_at`은 그 시장 현지 날짜 00:00을 UTC로 바꾼다. `ON CONFLICT (instrument_id, source_id) DO UPDATE`. `--full`이 아니면 최근 45일만 다시 넣는다.
  - 로더 `calendar`: 가장 최근 `dt`의 `ref/calendar_{market}.csv`를 `batch_calendar`에 `ON CONFLICT (market, date) DO UPDATE`.
  - `LOAD_ORDER` 뒤에 `"disclosure", "calendar"`를 붙인다. `financial_q`와 `event`는 silver에서 멈춘다(설계 2절).

- [ ] **Step 1: 원천 헤더 확인**

Run: `head -2 data/raw/kr/dart/events_dilution.csv data/raw/us/sec/events.csv` 와 `zcat data/raw/kr/dart/financials_major.csv.gz | head -3`, `zcat data/raw/us/sec/filings.csv.gz | head -2`
Expected: Interfaces의 열 이름이 보인다. 다르면 맞춘다. 국내 반기·3분기 보고서의 손익 `thstrm_amount`가 3개월 값인지 누적 값인지 삼성전자 한 해치로 확인하고, 누적이면 분기 값을 차분으로 만든다(Produces 문장도 고친다).

- [ ] **Step 2: 실패하는 테스트 작성 (`tests/test_silver_fin.py`)**

```python
from conftest import raw_root, write_raw
import silver

EV_KR = "rcept_dt,corp_code,corp_name,stock_code,corp_cls,etype,report_nm,rcept_no,is_correction,listed\n"


def test_event_kr_keeps_listed_originals_only(spark, tmp_path):  # Review Focus 5
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "events_dilution.csv", EV_KR
              + "20261110,001,A,005930,Y,cb,전환사채권발행결정,20261110000001,False,True\n"
              + "20261111,001,A,005930,Y,cb,[기재정정]전환사채권발행결정,20261111000002,True,True\n"
              + "20261112,002,B,,E,rights_offering,유상증자결정,20261112000003,False,False\n")
    rows = silver.event(spark, raw_root(tmp_path), "kr").collect()
    assert [(r.symbol, r.event_type, r.source_id) for r in rows] == [("005930", "dilution", "20261110000001")]


def test_event_us_type_mapping(spark, tmp_path):
    write_raw(tmp_path, "us", "kis_daily", "2026-11-18", "_universe.csv",
              "market,currency,symbol,name,exchange,is_adr,cik,sec_exchange,assets,excd\nUS,USD,AAPL,Apple,NASDAQ,False,0000320193,Nasdaq,1,NAS\n")
    write_raw(tmp_path, "us", "sec", "2026-11-18", "events.csv",
              "cik,form,filing_date,report_date,accession,items,primary_doc,etype\n"
              "0000320193,8-K,2026-11-10,,0000320193-26-000001,4.02,a.htm,non_reliance_restatement\n"
              "0000320193,424B5,2026-11-11,,0000320193-26-000002,,b.htm,offering\n")
    got = {r.source_id: r.event_type for r in silver.event(spark, raw_root(tmp_path), "us").collect()}
    assert got == {"0000320193-26-000001": "restatement", "0000320193-26-000002": "dilution"}


def test_financial_q_kr_q4_is_fy_minus_quarters(spark, tmp_path):  # Review Focus 6
    hdr = "bsns_year,corp_code,stock_code,reprt_code,fs_div,account_nm,thstrm_amount\n"
    body = "".join(f"2025,001,005930,{rc},CFS,{acc},{v}\n" for rc, acc, v in [
        ("11013", "매출액", "10"), ("11012", "매출액", "20"), ("11014", "매출액", "30"), ("11011", "매출액", "100"),
        ("11014", "자산총계", "500"), ("11011", "자산총계", "600"),
    ])
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "financials_major.csv", hdr + body)
    rows = {str(r.period_end): r for r in silver.financial_q(spark, raw_root(tmp_path), "kr").collect()}
    assert rows["2025-12-31"].revenue == 40.0
    assert rows["2025-12-31"].assets == 600.0


def test_disclosure_kr_url_and_form(spark, tmp_path):
    write_raw(tmp_path, "kr", "dart", "2026-11-18", "disclosures_AB.csv",
              "corp_code,corp_name,stock_code,corp_cls,report_nm,rcept_no,flr_nm,rcept_dt,rm\n"
              "001,A,005930,Y,[기재정정]분기보고서 (2026.09),20261114000123,A,20261114,\n")
    r = silver.disclosure(spark, raw_root(tmp_path), "kr").collect()[0]
    assert (r.form, r.source_id) == ("분기보고서", "20261114000123")
    assert r.url == "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261114000123"
```

테스트 도우미가 `.csv.gz`도 읽도록 silver 함수는 `financials_major.csv*`처럼 확장자를 가리지 않고 읽는다.

- [ ] **Step 3: 실패 확인**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`
Expected: 새 테스트 4개 FAIL, 기존 테스트 PASS.

- [ ] **Step 4: `silver.py`에 `financial_q`, `event`, `disclosure` 구현과 `TABLES` 등록**

다른 사람 함수는 건드리지 않는다(설계 5.4). 모든 열을 문자열로 읽은 뒤 형을 바꾸고, 같은 키가 여러 `dt`에 있으면 가장 큰 `dt`만 남긴다(A2의 규칙과 같다).

- [ ] **Step 5: 통과 확인**

Run: Step 3과 같은 명령
Expected: 모두 PASS.

- [ ] **Step 6: 클러스터에서 silver 실행**

Run: `dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 /opt/project/pipelines/spark/silver.py --table financial_q` (그리고 `--table event`, `--table disclosure`)
Expected: 시장별 행 수가 출력된다. 국내 `event` 행 수가 `events_dilution.csv`의 `listed & ~is_correction` 행 수와 같다.

- [ ] **Step 7: `load_service_db.py`에 `disclosure` 로더 추가**

A2의 공통 절차(`stg_disclosure`에 `overwrite` → 한 트랜잭션에서 병합 → `stg_` 삭제)를 따른다.

- [ ] **Step 8: `calendar` 로더 추가와 `LOAD_ORDER` 갱신**

- [ ] **Step 9: 끝까지 실행** (카드 완료 조건)

Run: `dc exec airflow-scheduler airflow dags test bootstrap 2026-11-19`
Expected: 모든 태스크 `success`. 아래 질의가 모두 참이다.

```sql
select b.market, count(*) from batch_disclosure d join batch_instrument b on b.id = d.instrument_id group by b.market;  -- kr, us 두 행
select count(*) - count(distinct (instrument_id, source_id)) from batch_disclosure;   -- 0
select count(*) from batch_disclosure where event_type = 'dilution'; -- 0보다 크다
select market, min(date), max(date), count(*) from batch_calendar group by market;  -- 두 시장, 2016년부터 2027-06-30 근처까지
```

- [ ] **Step 10: 커밋·MR**

```bash
git add pipelines/spark
git commit -m "feat(collect): 재무·이벤트·공시 silver와 공시·캘린더 적재 추가"
```

---

### Task 5: `daily_kr`, `daily_us` DAG (B5, JMC-32, `feature/collect-daily-dags`)

**선행:** A3, Task 2, Task 3이 `develop`에 있다(A4·Task 4가 있으면 두 시장 전체 표가 돌고, 없으면 국내 일봉만 돈다).

**Files:**
- Create: `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py`, `pipelines/dags/tests/test_trading_day.py`
- Modify: `pipelines/dags/common.py`(`is_trading_day` 추가), `pipelines/collect/us_sec.py`(`daily` 모드), `pipelines/collect/CLAUDE.md`(실행 예)

**Interfaces:**
- Consumes: A3의 `pipelines/dags/common.py`(`DEFAULT_ARGS`, `spark_submit(job, *args, local=False)`, `collect(script, *args)`), A2의 `raw_upload.py --market --dt --changed-since`, `silver.py --market`, `load_service_db.py --market`, Task 2의 `calendar_{kr,us}.csv`, Task 3의 `kis_prices.py update`.
- Produces:
  - `is_trading_day(market: str, when: pendulum.DateTime, calendar_dir: str = "/opt/project/pipelines/collect") -> bool`: `when`을 그 시장 시간대(`Asia/Seoul`, `America/New_York`)로 바꾼 날짜가 `calendar_{market}.csv`에 있으면 참. 그 날짜가 캘린더의 마지막 날보다 뒤면 `ValueError`를 낸다(캘린더가 끝난 뒤 매일 휴장일로 판단해 오류 없이 모든 태스크를 건너뛰는 것을 막는다. 태스크가 실패해야 `make_calendar.py`를 다시 돌릴 때인 줄 안다).
  - `us_sec.py daily`: `submissions.zip`만 다시 받고 `filings()`를 돌린다. `companyfacts.zip`(재무)은 받지 않는다. 지금 `download()`는 zip 둘을 모두 받아서, SEC가 매일 새로 만드는 벌크를 매일 약 3GB씩 받게 되기 때문이다.
- DAG:

| DAG | 일정 | 태스크 |
| --- | --- | --- |
| `daily_kr` | `30 18 * * 1-5`, 시간대 `Asia/Seoul` | `trading_day`(ShortCircuit) → `kis_update`(`update kr kr_etf`) → `kr_ecos` → `kr_dart`(`disclosures`, 끝에 `events()`가 같이 돈다) → `raw_upload` → `silver` → `load_service_db` |
| `daily_us` | `0 8 * * 2-6`, 시간대 `Asia/Seoul` | `trading_day` → `kis_update`(`update us us_etf`) → `us_fred` → `us_sec`(`daily`) → `raw_upload` → `silver` → `load_service_db` |

  - `catchup=False`, 태그 `batch`, `default_args=DEFAULT_ARGS`(재시도 2회).
  - `trading_day`는 `is_trading_day(market, data_interval_end)`. 18:30 KST 실행의 `data_interval_end`는 그날 18:30이고, 08:00 KST 실행은 뉴욕 시간으로 전날 저녁이라 미국 거래일과 맞는다.
  - `raw_upload`의 `--dt`는 `{{ data_interval_end.in_timezone('Asia/Seoul') | ds }}`, `--changed-since`는 `{{ data_interval_start.isoformat() }}`(직전 정기 실행 시각 뒤에 바뀐 파일만).
  - `silver`, `load_service_db`는 `--market kr`/`--market us`, `--full` 없이(증분).

- [ ] **Step 1: 실패하는 테스트 작성 (`tests/test_trading_day.py`)**

```python
import pendulum
import pytest

from common import is_trading_day


def cal(tmp_path, market, dates):
    (tmp_path / f"calendar_{market}.csv").write_text(
        "market,date,open_utc,close_utc\n" + "".join(f"{market},{d},x,y\n" for d in dates))
    return str(tmp_path)


def test_kr_run_at_1830_checks_same_day(tmp_path):  # Review Focus 4
    d = cal(tmp_path, "kr", ["2026-11-18", "2026-11-20"])
    assert is_trading_day("kr", pendulum.datetime(2026, 11, 18, 18, 30, tz="Asia/Seoul"), d)
    assert not is_trading_day("kr", pendulum.datetime(2026, 11, 19, 18, 30, tz="Asia/Seoul"), d)


def test_us_run_at_0800_kst_checks_previous_us_day(tmp_path):
    d = cal(tmp_path, "us", ["2026-11-25", "2026-11-27"])  # 11-26 추수감사절
    assert is_trading_day("us", pendulum.datetime(2026, 11, 26, 8, 0, tz="Asia/Seoul"), d)       # 뉴욕 11-25
    assert not is_trading_day("us", pendulum.datetime(2026, 11, 27, 8, 0, tz="Asia/Seoul"), d)   # 뉴욕 11-26


def test_date_after_calendar_end_fails(tmp_path):
    d = cal(tmp_path, "kr", ["2027-06-30"])
    with pytest.raises(ValueError):
        is_trading_day("kr", pendulum.datetime(2027, 7, 1, 18, 30, tz="Asia/Seoul"), d)
```

- [ ] **Step 2: 실패 확인**

Run: `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
Expected: FAIL (`is_trading_day` 없음).

- [ ] **Step 3: `is_trading_day` 구현, 통과 확인**

Run: Step 2와 같은 명령
Expected: `3 passed`.

- [ ] **Step 4: `us_sec.py daily` 모드**

`download()`가 받을 zip 이름 목록을 인자로 받게 하고, `daily`는 `["submissions.zip"]`로 부른 뒤 `filings()`를 부른다. 사용법 설명에 더한다.

- [ ] **Step 5: `daily_kr.py`, `daily_us.py`**

태스크는 `ShortCircuitOperator` 하나와 `BashOperator`들이다. 명령 문자열은 `collect()`, `spark_submit()`으로만 만든다.

Run: `dc exec airflow-scheduler airflow dags list-import-errors` 후 `airflow dags list`
Expected: 오류 없음. `daily_kr`, `daily_us`가 있고 `airflow dags details daily_kr`의 일정이 위 표와 같다.

- [ ] **Step 6: 거래일 실행 확인** (카드 완료 조건)

`dags test`에 주는 날짜는 논리 날짜(`data_interval_start`)이고, `data_interval_end`는 그다음 정기 실행 시각이다. 그래서 확인하려는 거래일의 **한 회차 앞** 시각을 준다.

Run: `dc exec airflow-scheduler airflow dags test daily_kr 2026-11-17T09:30:00+00:00` (논리 날짜 KST 11-17 18:30 → `data_interval_end` KST 11-18 18:30)
Expected: 모든 태스크 `success`. 아래 질의의 국내 최대 날짜가 2026-11-18이다.

```sql
select b.market, max(p.date) from batch_price_daily p join batch_instrument b on b.id = p.instrument_id group by b.market;
```

`daily_us`도 같은 방식으로 확인한다. 예: 뉴욕 11-18을 확인하려면 `data_interval_end`가 KST 11-19 08:00이어야 하므로 논리 날짜 `2026-11-17T23:00:00+00:00`(KST 11-18 08:00)을 준다.

- [ ] **Step 7: 휴장일 확인** (Review Focus 4)

Run: `dc exec airflow-scheduler airflow dags test daily_us 2026-11-25T23:00:00+00:00` (논리 날짜 KST 11-26 08:00 → `data_interval_end` KST 11-27 08:00 = 뉴욕 11-26 추수감사절)
Expected: `trading_day`가 False를 돌려주고 나머지 태스크가 모두 `skipped`.

- [ ] **Step 8: 문서 고치고 커밋·MR**

`pipelines/collect/CLAUDE.md` 실행 예에 `us_sec.py daily`를 더한다. `docs/spec.md` 2.4 표의 `daily_us` `us_sec`(공시·이벤트) 옆에 "(`daily` 모드)"를 적는다.

```bash
git add pipelines/dags pipelines/collect/us_sec.py pipelines/collect/CLAUDE.md docs/spec.md
git commit -m "feat(collect): daily_kr·daily_us DAG 추가"
```

---

## 내가 정한 것 (사용자가 따로 고르지 않은 부분)

- 사용자 모델은 로그인 ID만 email로 정하고 나머지 필드(nickname, risk_profile, user_key)는 3단계에서 더한다. 로그인 ID는 첫 마이그레이션 뒤에 바꾸기 비싸서다.
- Django 설정 패키지 이름은 `config`. `.env`는 새 의존성 없이 직접 파싱한다(`pipelines/collect/common.py`와 같은 방식).
- 가격·지표 열은 `FloatField`. 키가 아닌 열은 비워 둘 수 있게 하고 불리언은 `db_default`를 건다.
- 국내 ETF 1차 목록 5개(Task 2 Step 1의 표).
- 캘린더 기간은 `2027-06-30`까지. 과거 거래일의 대표 종목은 국내 `005930`, 미국 `SPY`.
- `batch_disclosure.filed_at`은 시각이 없는 원천이라 현지 날짜 00:00을 UTC로 바꿔 넣는다.
- `daily_us`의 `us_sec`는 공시 이력 zip만 받는 `daily` 모드로 돈다. 재무(`companyfacts.zip`)는 `quarterly_fin`(다음 단계)에서 받는다.
- 증분 테스트(`pipelines/collect/tests/`)는 순수 함수 `merge_update`만 다룬다. KIS 호출은 실제 실행으로 확인한다.

## 이 계획에 없는 것

- A1~A4(Compose, 국내·미국 일봉 적재, `bootstrap` DAG, 미국·거시·종목 표 확장). 이정훈 담당이고 A 계획서에 있다.
- 사용자 표(Watchlist, Portfolio, Holding 등), REST API, 로그인 화면, Compose의 backend 서비스.
- 뉴스 수집, 상장주식수, `batch_fundamentals` 계산, `features` 이후 태스크, `disclosure.new` Kafka 발행.
