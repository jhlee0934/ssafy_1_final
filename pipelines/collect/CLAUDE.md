# pipelines/collect

출처별 출력 표는 같은 폴더의 `README.md`에 있다.

## 실행

테스트·린트 설정은 없다. 시스템 Python이 아니라 저장소 루트의 `.venv`로 실행한다.

```bash
cd pipelines/collect
export PYTHONIOENCODING=utf-8      # Windows 콘솔(cp949)에서 한글 로그가 깨지지 않게
../../.venv/Scripts/python kr_ecos.py
../../.venv/Scripts/python kr_dart.py {corps|disclosures|financials|events|all}
../../.venv/Scripts/python us_symbols.py
../../.venv/Scripts/python us_fred.py
../../.venv/Scripts/python us_sec.py all
../../.venv/Scripts/python us_sec.py daily    # 공시 이력 zip만 다시 받고 filings·events를 만든다(daily_us DAG)
../../.venv/Scripts/python kis_prices.py {kr|kr_etf|us_etf|us|all|retry}   # 백필. 실측 국내 약 9시간, 미국 약 5.5시간
../../.venv/Scripts/python kis_prices.py update [kr] [kr_etf] [us] [us_etf]  # 증분 갱신. 국내 약 10분, 미국 약 25분
```

긴 작업은 백그라운드로 돌리고 `>> ../../data/raw/kis_*.log` 같은 로그 파일에 남긴다. 모든 스크립트는 **이어받기**를 지원하지만 건너뛰는 기준이 다르다.
- `kis_prices.py`: 백필 모드는 종목 파일이 있으면 통째로 건너뛴다. 최신 일자는 `update` 모드로 붙인다. `update`는 마지막 날짜 30일 전부터 다시 받아, 그 앞의 겹치는 종가가 같으면 마지막 날 이후를 새 값으로 바꾸고, 다르면(수정주가 변경) 그 종목을 2016년부터 다시 받는다. 파일이 없거나 빈 종목은 처음부터 받고, 유니버스에서 빠진 종목 파일은 건드리지 않는다.
- `kr_dart.py`: 공시는 최근 7일에 걸친 분기 조각을, 재무는 최근 2개 연도를 항상 다시 받는다.
- `us_sec.py`: 벌크 zip은 크기가 같으면 다시 받지 않는다.

관세청 HS8542(`data/raw/kr/customs/`)는 공공데이터포털 파일을 복사해 둔 것이고 만드는 스크립트는 없다.

## 구조

- 스크립트는 출처별로 하나씩이다(나중에 Airflow 태스크로 옮기기 위해). 공통 기능은 `common.py`:
  - `load_env()`: 루트 `.env`를 직접 파싱(python-dotenv 미사용)
  - `raw_dir(market, source)`: `data/raw/{kr|us}/{source}/`
  - `session()`: 재시도가 붙은 requests 세션 / `RateLimiter`: 스레드 안전 / `write_meta()`: `_meta.json`에 키 병합
- 출력은 전부 `data/raw/` 아래. 큰 표는 `.csv.gz`, `_`로 시작하는 파일은 메타(`_meta.json`, `_universe.csv`, `_failed.csv`).
- 의존 순서:
  - `kr_dart.py corps`의 `company_info.csv`(corp_cls Y=코스피, K=코스닥)가 국내 KIS 유니버스다.
  - `us_symbols.py`의 `universe.csv`와 `us_sec.py`의 `facts_major.csv.gz`(Assets)가 미국 KIS 유니버스와 수집 순서를 정한다.
- `kis.py`는 KIS 클라이언트다. 토큰은 `data/.kis_token.json`에 24시간 캐시. 시세 조회 TR만 쓴다: 국내 `FHKST03010100`, 해외 `HHDFS76240000`.
- `kis_prices.py`는 스레드 8개. 실패 종목은 `_failed.csv`에 바로 기록되고, `us` 단계 뒤 `retry("kr")`, `retry("us")`가 자동 실행된다(대상: 유니버스 중 파일이 없는 종목).

## 함정

- KIS 미국 일봉을 장이 열리기 전(한국 낮)에 받으면 아직 열리지 않은 날의 **자리표시 행**(시가~종가가 전날 종가, 거래량 0)이 마지막 행으로 온다. 백업 데이터(11/09)의 미국 ETF 마지막 행이 이렇다. `update`는 마지막 저장 행을 비교에서 빼고 덮어써서 이 행 때문에 종목 전체를 다시 받지 않는다.
- KIS 한도 초과는 **HTTP 500 + `EGW00201`**로 온다. urllib3 상태코드 재시도를 끄고 `kis.get()`에서 직접 재시도한다. 설정은 초당 10회지만 실제로는 약 4회에서 막힌다. `OPSQ1002 SESSION FULL`도 일시 오류다.
- 티커 CSV는 `keep_default_na=False`로 읽는다. 아니면 미국 티커 `NA`가 결측값이 된다.
- KIS 미국 클래스주는 `/`로 쓴다(`BRK/B`). 파일명에서는 `/`와 `.`을 `_`로 바꾼다.
- `SEC_USER_AGENT`는 SEC 규정상 "이름 이메일" 형식이다.
- DART 공시에는 정정·첨부 공시와 비상장 제출사가 섞여 있다. 위험 이벤트는 `events_dilution.csv`의 `listed & ~is_correction` 행만 쓴다. DART 재무는 2015년 Q1~Q3를 제공하지 않는다. 2026 Q3 재무는 11/17 이후 다시 받아야 한다.
- SEC 공모 이벤트는 424B1·424B4·424B5만 센다(424B2 구조화채권 제외). `submissions`는 recent 블록 한계로 대형사는 2015년까지 안 채워질 수 있다.
- 미국 수집 순서는 SEC Assets 큰 순서다. 일본·한국 기업은 자산 단위가 달라 앞쪽에 몰리지만 순서에만 영향이 있다.
- SMH ETF는 1,736일치뿐이라 반도체 지표는 SOXX를 쓴다. FRED 하이일드 스프레드는 최근 3년, S&P500은 최근 10년만 제공한다.

## API 키 상태

`.env` 항목은 `.env.example`을 따른다. `KIS_ACCOUNT_NO`는 비워 둔다.
- 동작: `DART_API_KEY`, `ECOS_API_KEY`, `DATA_GO_KR_KEY`, `SEC_USER_AGENT`, `KIS_APP_KEY`/`KIS_APP_SECRET`(실전)
- `KRX_API`: 키는 유효하지만 서비스별 이용 승인 대기(401 `Unauthorized API Call`)
- `NAVER_CLIENT_ID/SECRET`: 개발자센터 키라 검색 권한이 없다(024). 검색 API가 NAVER API HUB로 옮겨져 재발급이 필요하다.
  - 엔드포인트 `GET https://naverapihub.apigw.ntruss.com/search/v1/news`, 헤더 `X-NCP-APIGW-API-KEY-ID` / `X-NCP-APIGW-API-KEY`
  - 하루 25,000회 한도: 보유·관심 종목은 1시간마다, 나머지는 하루 1~2회
