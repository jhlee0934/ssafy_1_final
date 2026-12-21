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
../../.venv/Scripts/python kis_flow.py {backfill|update}  # 국내 수급(공매도·투자자별 매매). 백필 실측 약 8.5시간(공매도 2시간, 투자자 6.5시간), update는 최근 14일
../../.venv/Scripts/python kis_quotes.py {kr|us|all}   # 현재가 스냅샷(상장주식수·시가총액·PER·PBR 현재값)
../../.venv/Scripts/python kr_fsc.py [YYYYMM]          # 국내 일별 상장주식수·시가총액(공공데이터포털), 기본 2020-01부터
../../.venv/Scripts/python news_naver.py {hot|all}      # 네이버 뉴스. hot은 서비스 DB(POSTGRES_*)에서 보유·관심 종목을 읽는다
../../.venv/Scripts/python etf_holdings.py {kr|us|all}  # ETF 구성종목·비중(etf_category.csv의 ETF). 날짜 폴더 스냅샷, 같은 날은 덮어쓴다. monthly_etf DAG가 월말에 부른다
```

`kis_quotes.py`·`kis_flow.py`·`kis_prices.py`를 동시에 돌리면 프로세스끼리 KIS 한도를 나눠 써서 둘 다 느려진다. 하나씩 돌린다.

긴 작업은 백그라운드로 돌리고 `>> ../../data/raw/kis_*.log` 같은 로그 파일에 남긴다. 모든 스크립트는 **이어받기**를 지원하지만 건너뛰는 기준이 다르다.
- `kis_prices.py`: 백필 모드는 종목 파일이 있으면 통째로 건너뛴다. 최신 일자는 `update` 모드로 붙인다. `update`는 마지막 날짜 30일 전부터 다시 받아, 그 앞의 겹치는 종가가 같으면 마지막 날 이후를 새 값으로 바꾸고, 다르면(수정주가 변경) 그 종목을 2016년부터 다시 받는다. 파일이 없거나 빈 종목은 처음부터 받고, 유니버스에서 빠진 종목 파일은 건드리지 않는다.
- `kr_dart.py`: 공시는 최근 7일에 걸친 분기 조각을, 재무는 최근 2개 연도를 항상 다시 받는다.
- `us_sec.py`: 벌크 zip은 크기가 같으면 다시 받지 않는다.
- `kr_fsc.py`: 지난 달 파일이 그 달 마지막 거래일까지 들어 있으면 건너뛴다. 월말이 빠진 파일(공개가 다음 영업일이라 월말 직후에 받은 경우)과 이번 달은 다시 받는다.
- `kis_flow.py`: 백필은 종목 파일이 있으면 건너뛴다. `update`는 종목별 마지막 날짜 14일 전부터 다시 받아 겹치는 날을 새 값으로 바꾼다(투자자 값은 장 종료 뒤 확정, 공매도는 보고 지연으로 며칠 뒤 고쳐질 수 있다).
- `kis_quotes.py`: 이어받기 없음. 실행한 날짜 파일을 통째로 다시 쓴다.
- `etf_holdings.py`: 이어받기 없음. 실행한 날짜 폴더(`etf_holdings/YYYYMMDD/`)를 통째로 다시 쓴다.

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
- `kis.py`는 KIS 클라이언트다. 토큰은 `data/.kis_token.json`에 24시간 캐시. 시세 조회 TR만 쓴다: 일봉 국내 `FHKST03010100`·해외 `HHDFS76240000`, 현재가 국내 `FHKST01010100`·해외 `HHDFS76200200`, 국내 ETF 구성종목 `FHKST121600C0`, 국내 수급 공매도 일별추이 `FHPST04830000`·투자자매매동향 일별 `FHPTJ04160001`. 실시간은 접속키 `/oauth2/Approval`과 국내 체결가 `H0STCNT0` 구독만 쓴다(`pipelines/stream/kis_ws.py`).
- 상장주식수는 출처가 셋이다(명세서 2.2): 국내 과거 `kr_fsc.py`, 미국 과거 `facts_major.csv.gz`의 `dei:EntityCommonStockSharesOutstanding`, 두 시장 현재 `kis_quotes.py`.
- `kis_prices.py`는 스레드 8개. 실패 종목은 `_failed.csv`에 바로 기록되고, `us` 단계 뒤 `retry("kr")`, `retry("us")`가 자동 실행된다(대상: 유니버스 중 파일이 없는 종목).

## 함정

- KIS 미국 일봉을 장이 열리기 전(한국 낮)에 받으면 아직 열리지 않은 날의 **자리표시 행**(시가~종가가 전날 종가, 거래량 0)이 마지막 행으로 온다. 백업 데이터(11/09)의 미국 ETF 마지막 행이 이렇다. `update`는 마지막 저장 행을 비교에서 빼고 덮어써서 이 행 때문에 종목 전체를 다시 받지 않는다. 지금은 `drop_unfinished`가 그날 `close_utc` 전인 봉(이 행과 국내 장중 미완성 봉)을 받을 때 버린다(명세서 2.4).
- KIS 한도 초과는 **HTTP 500 + `EGW00201`**로 온다. urllib3 상태코드 재시도를 끄고 `kis.get()`에서 직접 재시도한다. 설정은 초당 10회지만 실제로는 약 4회에서 막힌다. `OPSQ1002 SESSION FULL`도 일시 오류다.
- 티커 CSV는 `keep_default_na=False`로 읽는다. 아니면 미국 티커 `NA`가 결측값이 된다.
- KIS 미국 클래스주는 `/`로 쓴다(`BRK/B`). 파일명에서는 `/`와 `.`을 `_`로 바꾼다.
- `SEC_USER_AGENT`는 SEC 규정상 "이름 이메일" 형식이다.
- DART 공시에는 정정·첨부 공시와 비상장 제출사가 섞여 있다. 위험 이벤트는 `events_dilution.csv`의 `listed & ~is_correction` 행만 쓴다. DART 재무는 2015년 Q1~Q3를 제공하지 않는다. 2026 Q3 재무는 11/17 이후 다시 받아야 한다.
- SEC 공모 이벤트는 424B1·424B4·424B5만 센다(424B2 구조화채권 제외). `submissions`는 recent 블록 한계로 대형사는 2015년까지 안 채워질 수 있다.
- 미국 수집 순서는 SEC Assets 큰 순서다. 일본·한국 기업은 자산 단위가 달라 앞쪽에 몰리지만 순서에만 영향이 있다.
- SEC `dei` 상장주식수는 유니버스의 약 78%만 있다. 클래스가 나뉜 회사(GOOGL·BRK 등)는 클래스별 차원 값이라 companyfacts에 들어오지 않는다. KIS `shar`는 클래스별 주수라 회사 시가총액은 클래스를 더해야 한다.
- KIS 현재가는 없는 종목·거래정지 종목에 오류 대신 0이나 빈 값을 준다. `_meta.json`의 `no_shares`로 확인한다.
- SHY·IEF ETF는 KIS에 2017-08-02부터만 있다(어느 거래소 코드로도 그 전 값이 없다). AGG·BIL은 2016년부터 있다.
- KIS 공매도 일별추이는 기간을 받지만 최근 쪽 100행만 준다(140 달력일씩 끊어 받는다). 투자자매매동향(일별)은 기준일부터 과거 30행이고, **그날 날짜는 15:40(KST) 전에 넣으면 `OPSQ2001 TIME LIMIT`으로 거절**한다. 공매도 전면 금지 기간(2020-03-16~2021-05-02, 2023-11-06~2025-03-30)에도 시장조성자 몫이 있어 0이 아니다.
- KIS 공매도 **거래량** 비중(`ssts_vol_rlim`)은 액면분할 전 구간이 수십 분의 1로 찍힌다(수정 거래량에 수정 전 공매도 수량을 나눈 값. 삼성전자 2018-05 분할 전 0.03~0.11%, 같은 날 거래대금 비중 1.5~5.5%). 비중은 거래대금 비중(`ssts_tr_pbmn_rlim`)을 쓴다. 거래정지일은 두 API 모두 빈 값이 아니라 0인 행으로 온다.
- KIS ETF 구성종목(`FHKST121600C0`)은 **국내 상장 종목만, 비중 상위 30개까지** 주고 연속조회가 없다. 해외주식은 오지 않아 TIGER 미국S&P500·나스닥100은 빈 파일이다. 전체 구성은 KRX PDF가 필요하다. 대상은 분류표의 주식 ETF(`asset_class=equity`)이고 주식이 없는 인버스(`INVERSE`)는 뺀다.
- SEC N-PORT는 40-Act 투자회사만 낸다. SPY(UIT)는 `company_tickers_mf.json`에 없어 건너뛴다. `pctVal`에는 증권대여 담보 재투자(`assetCat=STIV`)와 파생상품이 섞여 합이 100%를 넘을 수 있다(IWM 112%). 분기 말 3개월째 보고만 공개돼 기준일이 2~3개월 전이다.
- 레버리지 ETF의 `weight_pct`는 노출 비율이 아니다. N-PORT 스왑(`assetCat=DE`)은 평가손익만 잡혀 TQQQ 합이 약 99%이고, KODEX 레버리지는 선물이 빠져 주식 비중만 온다. 노출은 `etf_category.csv`의 `leveraged`로 따로 다룬다.
- SMH ETF는 1,736일치뿐이라 반도체 지표는 SOXX를 쓴다. FRED 하이일드 스프레드는 최근 3년, S&P500은 최근 10년만 제공한다.

## API 키 상태

`.env` 항목은 `.env.example`을 따른다. `KIS_ACCOUNT_NO`는 비워 둔다.
- 동작: `DART_API_KEY`, `ECOS_API_KEY`, `FRED_API_KEY`, `DATA_GO_KR_KEY`, `SEC_USER_AGENT`, `KIS_APP_KEY`/`KIS_APP_SECRET`(실전)
- `DATA_GO_KR_KEY`는 서비스마다 활용신청을 따로 한다. 신청하지 않은 서비스는 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`로 온다. `kr_fsc.py`는 '금융위원회_주식시세정보' 신청이 필요하다
- `KRX_API`: 키는 유효하지만 서비스별 이용 승인 대기(401 `Unauthorized API Call`)
- `NAVER_CLIENT_ID/SECRET`: NAVER API HUB 키로 동작(12/08 재발급, 결제수단 등록 필요). 옛 개발자센터 키는 검색 권한이 없어 024가 온다.
  - 엔드포인트 `GET https://naverapihub.apigw.ntruss.com/search/v1/news`, 헤더 `X-NCP-APIGW-API-KEY-ID` / `X-NCP-APIGW-API-KEY`
  - 하루 25,000회 한도: 보유·관심 종목은 1시간마다(`hourly_news`), 국내 전체·미국 상위 300은 01시 하루 1회. `news_naver.py`는 한 회차 3,500회가 넘으면 부르기 전에 멈춘다
