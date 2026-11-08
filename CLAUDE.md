# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트

포트폴리오 리밸런싱·추천 사이트(SSAFY 파이널). 주가 대신 **변동성 예측으로 포트폴리오 위험을 평가**한다. 계획된 스택은 Vue, Django(Channels), Kafka, Flink, Spark, Elasticsearch, Airflow, Kibana, HDFS이고, 전체 그림은 `docs/architecture.html`에 있다. 현재 코드는 `pipelines/collect/`의 데이터 수집 스크립트뿐이다. `backend/`, `frontend/`, `infra/`는 아직 없다. 진행 상황과 결정 사항은 `HANDOFF.md`, 출처별 출력 표는 `pipelines/collect/README.md`에 정리돼 있다.

작업 브랜치는 `feature/data-collection`이다. master에 직접 푸시하지 않는다. 원격 저장소는 GitLab(lab.ssafy.com)이다.

## 실행

테스트·린트·빌드 설정은 없다. 수집 스크립트는 저장소 루트의 `.venv`로 실행한다.

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # pandas, requests만 필요
cd pipelines/collect
export PYTHONIOENCODING=utf-8      # Windows 콘솔(cp949)에서 한글 로그가 깨지지 않게
../../.venv/Scripts/python kr_ecos.py
../../.venv/Scripts/python kr_dart.py {corps|disclosures|financials|events|all}
../../.venv/Scripts/python us_symbols.py
../../.venv/Scripts/python us_fred.py
../../.venv/Scripts/python us_sec.py all
../../.venv/Scripts/python kis_prices.py {kr|us_etf|us|all|retry}   # 국내 약 4~5시간, 미국 약 6~10시간
```

긴 작업은 백그라운드로 돌리고 `>> ../../data/raw/kis_*.log` 같은 로그 파일에 남긴다. 모든 스크립트는 **이어받기**를 지원한다. 같은 명령을 다시 실행하면 이미 받은 파일·조각은 건너뛴다.

## 수집 구조

- 스크립트는 출처별로 하나씩이다. 나중에 Airflow DAG 태스크로 옮기기 위해서다. 공통 기능은 `common.py`에 있다.
  - `load_env()`: 루트 `.env`를 직접 파싱한다(python-dotenv 미사용).
  - `raw_dir(market, source)`: `data/raw/{kr|us}/{source}/`를 돌려준다.
  - `session()`: 재시도가 붙은 requests 세션.
  - `RateLimiter`: 스레드 안전.
  - `write_meta()`: 각 폴더의 `_meta.json`에 키를 병합한다.
- 출력은 전부 `data/raw/` 아래로 간다. git에서 제외되며, 종목별 CSV이거나 큰 표는 `.csv.gz`다. `_`로 시작하는 파일은 메타 파일이다(`_meta.json`, `_universe.csv`, `_failed.csv`).
- 스크립트 사이 의존 순서:
  - `kr_dart.py corps`가 만든 `company_info.csv`(corp_cls Y=코스피, K=코스닥)가 국내 KIS 유니버스가 된다.
  - `us_symbols.py`의 `universe.csv`와 `us_sec.py`의 `facts_major.csv.gz`(Assets)가 미국 KIS 유니버스와 수집 순서를 정한다.
- `kis.py`가 KIS 클라이언트다.
  - 토큰은 `data/.kis_token.json`에 24시간 캐시된다.
  - 시세 조회 TR만 쓴다: 국내 `FHKST03010100`, 해외 `HHDFS76240000`.
- `kis_prices.py`는 스레드 8개로 돌린다. 실패 종목은 `_failed.csv`에 바로 기록된다.
  - `us` 단계가 끝나면 `retry("kr")`, `retry("us")`가 자동으로 실행된다.
  - retry 대상은 "유니버스 중 파일이 없는 종목"이다.

## 지켜야 할 규칙과 함정

- **데이터 출처는 공식 API·공개 파일만** 쓴다: KRX, DART, ECOS, KIS, SEC EDGAR, Nasdaq Trader, FRED, 공공데이터포털. yfinance·pykrx·FinanceDataReader 같은 비공식 수집은 쓰지 않는다.
- **KIS는 실전 앱키**다(`KIS_IS_PAPER=false`). 시세 조회만 하고 주문 API는 절대 호출하지 않는다.
- `.env`, `data/`, `.kis_token.json`은 커밋하지 않는다. 키 값을 출력하지 않는다.
- `SEC_USER_AGENT`는 SEC 규정에 따라 "이름 이메일" 형식이다.
- KIS 한도 초과 응답:
  - **HTTP 500 + `EGW00201`**로 돌아온다. urllib3의 상태코드 재시도를 끄고 `kis.get()`에서 직접 재시도한다.
  - 설정은 초당 10회지만 실제로는 초당 약 4회에서 막힌다.
  - `OPSQ1002 SESSION FULL`도 일시 오류다.
- 티커 CSV는 `keep_default_na=False`로 읽는다. 그러지 않으면 미국 티커 `NA`가 결측값이 된다.
- KIS 미국 심볼에서 클래스주는 `/`로 쓴다(`BRK/B`). 파일명에서는 `/`와 `.`을 `_`로 바꾼다.
- DART 공시:
  - 정정·첨부 공시(`[기재정정]` 등)와 비상장 제출사가 섞여 있다.
  - 위험 이벤트는 `events_dilution.csv`의 `listed & ~is_correction` 행만 쓴다.
  - DART 재무는 2015년 Q1~Q3를 API에서 제공하지 않는다.
- SEC 공모 이벤트는 424B1·424B4·424B5만 센다. 424B2(은행 구조화채권)는 제외한다.
- 유니버스는 국내·미국 모두 **현재 상장 종목 기준**이다(생존 편향).

## 막혀 있는 것

- **KRX OPEN API:** 서비스별 이용 승인을 기다리는 중이다(401 `Unauthorized API Call`).
- **네이버 뉴스:** 검색 API가 NCP NAVER API HUB로 옮겨졌다.
  - 엔드포인트: `https://naverapihub.apigw.ntruss.com/search/v1/news`
  - 헤더: `X-NCP-APIGW-API-KEY-ID` / `X-NCP-APIGW-API-KEY`
  - 키는 아직 발급하지 않았다.
