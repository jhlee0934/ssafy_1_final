# 데이터 수집 스크립트

공식 API·공개 파일만 사용한다(크롤링·비공식 라이브러리 없음). 결과는 `data/raw/{market}/{source}/`에 저장되며 `.gitignore`로 커밋에서 제외된다. 각 폴더의 `_meta.json`에 수집 시각·범위·건수가 남는다.

나중에 Airflow DAG의 태스크로 그대로 옮길 수 있도록 출처별 스크립트로 나눴다.

## 실행

```bash
cd pipelines/collect
python kr_ecos.py            # 한국은행: 금리·환율·KOSPI/KOSDAQ 지수
python kr_dart.py all        # DART: 기업목록·개황, 공시 목록, 분기 재무 (약 30분, 이어받기 지원)
python us_symbols.py         # 미국 종목 마스터 (Nasdaq Trader + SEC CIK)
python us_fred.py            # FRED: 미국 금리·VIX·환율·지수
python us_sec.py all         # SEC EDGAR 벌크: 재무·공시 이력 (zip 약 3GB)
python kis_prices.py all     # KIS 일봉 백필: 국내·국내 ETF·미국 ETF·미국 (2016~, 국내 약 9시간·미국 약 5.5시간)
python kis_prices.py update  # KIS 일봉 증분 갱신 (국내 약 10분·미국 약 25분). 대상만 고르려면 update kr us_etf처럼 쓴다
python kis_flow.py backfill  # KIS 국내 수급(공매도·투자자별 매매) 2016-12부터 (실측 약 8.5시간, 이어받기)
python kis_flow.py update    # 최근 14일을 다시 받아 합친다(손으로만 돌린다. 서비스에 쓰지 않아 DAG에서 뺐다)
python kis_quotes.py all     # KIS 현재가 스냅샷: 상장주식수·시가총액·PER·PBR 현재값 (국내 약 5분·미국 약 10분)
python etf_holdings.py all    # ETF 구성종목·비중: 국내 KIS(상위 30종목), 미국 SEC N-PORT (약 1분)
python kr_fsc.py             # 공공데이터포털 주식시세정보: 국내 일별 상장주식수·시가총액 (2020~, 거래일당 1회 호출)
python shrink_logos.py       # 받아 둔 종목 로고를 화면용으로 줄인다(data/serve/logos). 먼저 pip install "pillow>=11,<13" resvg-py numpy scipy
                            # ETF를 새로 넣으면 data/raw/{kr,us}/etf_logos/<ETF 이름에 든 브랜드>.png도 둔다(이미 있는 브랜드면 그대로)
python news_naver.py hot     # NAVER API HUB 뉴스: 보유·관심 종목(서비스 DB). all은 국내 전체 + 미국 상위 300 (약 2,900회)
```

필요한 `.env` 값: `ECOS_API_KEY`, `DART_API_KEY`, `SEC_USER_AGENT`(“이름 이메일” 형식, SEC 규정), KIS는 `KIS_APP_KEY`·`KIS_APP_SECRET`(시세 조회만 한다), `kr_fsc.py`는 `DATA_GO_KR_KEY`(data.go.kr에서 '금융위원회_주식시세정보' 활용신청 필요), `news_naver.py`는 `NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET`(NAVER API HUB, 결제수단 등록 필요)과 서비스 DB 접속값 `POSTGRES_*`.

## 출처별 내용

| 시장 | 스크립트 | 출처 | 주요 출력 | 제안서에서 쓰이는 곳 |
|---|---|---|---|---|
| KR | `kr_ecos.py` | 한국은행 ECOS | `base_rate`, `cd91`, `ktb3y`, `ktb10y`, `usdkrw`, `kospi`, `kosdaq` | 현금 기대수익률, 샤프, 원화 환산, 시장 지수 |
| KR | `kr_dart.py` | DART Open API | `company_info.csv`(시장·업종), `disclosures_AB.csv.gz`, `events_dilution.csv`, `financials_major.csv.gz` | 종목 마스터, 이벤트 갈래, 재무 갈래, PER 계산 |
| KR | (복사) | 공공데이터포털 관세청 | `customs/hs8542_*.csv` | 반도체 업황 지표 |
| KR | `kr_fsc.py` | 공공데이터포털 금융위원회_주식시세정보 | `fsc_stock/YYYYMM.csv.gz` (일별 `lstgStCnt` 상장주식수, `mrktTotAmt` 시가총액, 원천 필드 그대로) | PER·PBR 시가총액과 5년 범위 |
| KR | `kis_flow.py` | KIS 공매도 일별추이(`FHPST04830000`)·종목별 투자자매매동향 일별(`FHPTJ04160001`) | `kis_flow/short_sale/{code}.csv`(공매도 수량·거래량 비중·거래대금·거래대금 비중), `kis_flow/investor/{code}.csv`(외국인·기관계·개인 순매수 수량·대금(백만 원), 거래대금(원)), 2016-12-01부터 | 추천 점수 수급 갈래 실험(JMC-56, `model/recommend_value/RESULT.md`) |
| KR·US | `kis_quotes.py` | KIS 현재가 시세 | `kis_quote/quote_YYYYMMDD.csv` (국내 `lstn_stcn`·`hts_avls`(억원), 미국 `shar`·`tomv`, PER·PBR·EPS·BPS) | 상장주식수 현재값. 미국 클래스주처럼 `dei`가 없는 종목을 메운다 |
| KR·US | `etf_holdings.py` | KIS ETF 구성종목시세(`FHKST121600C0`), SEC EDGAR N-PORT(NPORT-P) | `etf_holdings/{YYYYMMDD}/{ETF}.csv` 월말 스냅샷 (국내 `code, name, weight_pct, cu_shares, cu_value`, 미국 `name, cusip, isin, ticker, assetCat, valUSD, weight_pct` 등). 날짜 폴더의 `_meta.json`에 국내 전체 구성 수·비중 합, 미국 기준일·공시번호 | ETF를 보유 종목으로 펼친 분산·위험 계산 재료 |
| KR·US | `news_naver.py` | NAVER API HUB 뉴스 검색 | `news/{YYYYMMDDTHHMM}.csv.gz` (`doc_id, market, symbol, title, description, link, originallink, published_at`, 본문 없음). 검색어와 거르기 이름은 `news_alias.csv` | 종목 뉴스, 피드, 관심도 랭킹(`news` 색인) |
| US | `us_symbols.py` | Nasdaq Trader, SEC | `universe.csv` (보통주 후보 + CIK, 시장·통화 필드 포함) | 미국 종목 마스터 |
| US | `us_fred.py` | FRED API (`FRED_API_KEY`) | `DFF`, `DGS3MO`, `DGS10`, `VIXCLS`, `DEXKOUS`, `SP500` 등 | 현금 기대수익률, 시장 피처, 지수 |
| US | `us_sec.py` | SEC EDGAR 벌크 | `facts_major.csv.gz`, `company_profile.csv`(SIC 업종), `filings.csv.gz`, `events.csv` | 재무 갈래, 이벤트 갈래(증자·상장폐지 경고 등), 과거 상장주식수(`dei:EntityCommonStockSharesOutstanding`, 클래스가 나뉜 회사는 빠짐). CIK가 바뀐 회사의 옛 CIK 재무도 받는다(`sec_cik_alias.csv`, 새 CIK가 유니버스에 있을 때) |

## 기준표 (git에 넣는다)

수집 결과가 아니라 손으로 관리하는 표다. Spark `silver`의 종목 속성과 일일 DAG의 휴장일 판단이 이 파일을 읽는다.

| 파일 | 열 | 내용 |
|---|---|---|
| `etf_category.csv` | `market, symbol, name, asset_class, risk_bucket, leveraged, broad` | 수집하는 ETF의 자산 분류(명세서 3.7)와 시장 전체 지수 표시(`broad`, 3.5 군집 배정에서 뺀다). 미국 35개, 국내 26개. `kis_prices.py kr_etf`·`us_etf`가 목록을 여기서 읽고, 미국 거래소 코드는 `data/raw/us/symbols/`의 Nasdaq Trader 파일에서 찾는다(`us_symbols.py`를 먼저 돌린다). 형식은 `tests/test_kis_etf.py`가 검사한다 |
| `sector_map.csv` | `market, code_prefix, sector` | 국내 KSIC(`induty_code`)·미국 SIC를 자체 업종 15개에 매핑. 기본은 앞 2자리, 섞인 곳만 3~5자리 행이 있고 가장 긴 접두어가 이긴다 |
| `sector_override.csv` | `market, symbol, sector, name` | 업종 코드로는 나눌 수 없는 종목의 업종. `sector_map.csv`보다 먼저 쓴다. 지금은 지주회사(KSIC `64992`, 기본 산업재) 중 금융지주 9곳을 '금융'으로, 제약 지주 3곳을 '헬스케어'로 둔다 |
| `calendar_kr.csv`, `calendar_us.csv` | `market, date, open_utc, close_utc` | 거래일만 행이 있다. 과거는 대표 종목 일봉 날짜, 이후는 `make_calendar.py`의 휴장일 표로 만든다 |

`make_calendar.py`는 휴장일·예외 시간 표(`HOLIDAYS`, `SPECIAL`)를 고쳤을 때, 일봉을 크게 다시 받았을 때, 캘린더 끝(`END`, 지금 2027-06-30)이 다가올 때 다시 돌린다. 국내 2027년 휴장일은 KRX 공지(매년 12월)가 나오면 맞춰 본다.

```bash
python make_calendar.py
```

## 아직 받지 못한 것

| 데이터 | 막힌 이유 | 해결 |
|---|---|---|
| 국내 일별 시세·종목 기본정보 | KRX OPEN API 서비스별 이용 승인 대기 (`Unauthorized API Call`) | KRX 마이페이지에서 승인 확인 후 `kr_krx.py` 작성 |
| 국내 장중 시세, 해외 업황 지표, **미국 일별 시세** | KIS 앱키 미발급 | KIS Developers 발급 후 `kis_*.py` 작성 |

## 미국 이벤트 매핑 (국내 희석성 공시 대응)

| etype | 기준 |
|---|---|
| `offering` | 424B1·424B4·424B5 투자설명서 (424B2 구조화채권, 424B3 재매도는 제외) |
| `shelf` | S-3, S-3ASR, F-3 일괄신고 |
| `unregistered_equity` | 8-K Item 3.02 (사모 지분 발행) |
| `delisting_notice` | 8-K Item 3.01, Form 25-NSE |
| `bankruptcy` | 8-K Item 1.03 |
| `non_reliance_restatement` | 8-K Item 4.02 (재무제표 신뢰 불가·정정) |
| `auditor_change` | 8-K Item 4.01 |
| `late_filing` | NT 10-K, NT 10-Q |

SEC `submissions`의 `recent` 블록은 회사별 최근 약 1,000건(또는 1년)만 담는다. 공시가 많은 대형사는 2015년까지 다 채워지지 않을 수 있다.
