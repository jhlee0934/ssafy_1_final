# 포트폴리오 리밸런싱·추천 사이트 명세서

작성 2026-11-18 · 근거 문서 `docs/proposal.md`(개정 2026-11-18)

제안서가 "무엇을 왜"를 정했다면, 이 문서는 "어떻게"를 정한다. 제안서의 「명세서에서 정할 것」은 모두 여기서 값을 정했다. **초기값**이라고 적은 숫자는 `model/` 백테스트로 바꿀 수 있고, 바꾸면 이 문서를 고친다. 제안서에 나오는 '과제 명세서'는 SSAFY 요구사항이며 이 문서와 다르다.

| 대분류 | 내용 | 코드 위치 |
| --- | --- | --- |
| 1. 공통 규약 | 식별자, 시각, 통화, 방법 기록, 서비스 DB 계약 | 전 영역 |
| 2. 데이터 파이프라인 | 인프라, 수집, HDFS, Airflow, Spark, Kafka·Flink, 검색·로그 | `infra/`, `pipelines/` |
| 3. 위험 모델 | 변동성 예측, 위험 점수, 포트폴리오 계산, 군집, 조정안의 계산식 | `model/` → `pipelines/spark/`, `backend/` |
| 4. 백엔드 | Django 앱, 데이터 모델, REST API, WebSocket | `backend/` |
| 5. 프론트엔드 | 화면, 컴포넌트, 표현 규칙 | `frontend/` |
| 6. 구현 순서 | 단계와 완료 기준 | — |
| 7. 확인이 필요한 것 | 구현 전에 사람이 확인할 항목 | — |

## 0. 이 문서에서 정한 기준값

| 항목 | 값 | 근거 절 |
| --- | --- | --- |
| 예측 대상 | 향후 20거래일 실현 변동성(연환산), 종가 로그수익률 기준 | 3.1 |
| ML 채택 기준 | 시장별로 QLIKE 평균이 최선 기준선보다 낮고 DM 단측 검정 p < 0.05 | 3.1 |
| 가격 범위 | 현재가 중심 대칭, 90% 범위 | 3.3 |
| 예상 월 손실 | 95%, 20거래일, 정규 가정 | 3.4 |
| 손실이 난 달의 평균 손실 | 20거래일, 평균 0인 정규 가정 | 3.4 |
| 투자성향(초기값) | 자산 비율 템플릿 주식·채권·현금 30/50/20, 55/30/15, 75/15/10. 목표 변동성 = 시장 몫 × 지수 예측 변동성(069500·SPY) × 배수(국내 0.6 / 1.0 / 1.3, 미국은 × 1.25), 국내 항 상한 15 / 25 / 35%, 두 시장 항은 지수 상관으로 합친다. 종목 위험 점수 상한 60 / 70 / 80, 자산 위험 기여 한도 20 / 30 / 40%, 군집 한도 40 / 50 / 60% (안정·중립·공격) | 3.6 |
| 자산 비율 | 허용 폭 ±5%p(경계 포함), 시장 심리 지수로 주식 비율을 최대 ±10%p 움직임, 점검 주기 2 / 6 / 12개월(기본 6) | 3.6 |
| 위험 분류 | 2단계(안전/위험). 장기채·하이일드 ETF는 위험 | 3.7 |
| 위험 점수 | 같은 시장 백분위, 네 갈래 균등 + 희석성 공시 페널티(검증해 정한 값), 20점 단위 5등급 | 3.2 |
| 편상관 군집 | 국내·미국 합동, 주간 수익률 104주, 시장별 √시가총액 가중 시장 수익률의 잔차 상관, Ward 55개 + 재분할 + 의미 검사, 상위 군집 Ward 20개(`cluster@2`), 상위 이름은 변동성·시장·업종·규모, 최상위(스타일) 묶음 Ward 4개 | 3.5 |
| 큐레이션 | 거른 후보 중 (시장, 스타일 묶음)마다 원화 시가총액이 가장 큰 종목, 시장마다 4장·모두 8장(대표가 보유 종목이면 그 칸은 없음). 수량은 투자성향 기준선 안 최대 비중(카드 상한 10/15/20%), 목표를 넘은 포트폴리오는 σ_p를 가장 낮추는 비중. 조정안 안에서는 채울 금액을 위험 기여가 같아지는 비중(ERC)으로 나눈 카드 묶음 | 3.5 |
| 수익률 계산 | 시간가중수익률(스냅숏 구간 연결) | 3.8 |
| 벤치마크 | SPY, KODEX 200(069500). 기본값은 국내 비중 50% 이상이면 KODEX 200. 기준 통화는 원화 | 3.8 |
| 급변 알림 | 당일 등락률 절대값 ≥ 2.5 × 일일 예측 변동성(초기값), 종목·방향별 하루 1회 | 2.6 |

---

## 1. 공통 규약

- **종목 식별**: `(market, symbol)`. `market`은 `kr` / `us`, `symbol`은 국내 6자리 종목코드, 미국 티커(클래스주는 `BRK.B` 표기로 저장, KIS 호출 때만 `/`로 바꾼다). 모든 표와 Kafka 메시지에 `market`과 `currency`(`KRW` / `USD`)를 넣는다.
- **시각**: 저장은 UTC. 일별 데이터의 `date`는 해당 시장의 거래일(현지 날짜)이다. 화면에서만 KST로 바꾼다.
- **방법 기록**: 계산 결과가 들어가는 모든 행에 `method` 문자열을 둔다(예: `har@1`, `lgbm@3`, `sym_normal@1`, `pcorr_hc@1`). 방법을 바꾸면 이름이나 번호를 바꾼다. 화면의 '계산 방법' 툴팁은 이 값을 코드마다 문장으로 바꿔 보여 주고, 모르는 코드는 뺀다(`copy.js`의 `methodText`).
- **기준일**: 배치 결과는 `as_of`(그 계산에 쓴 마지막 거래일)를 가진다. 서비스는 시장별 최신 `as_of`를 읽는다. 예외: 합동 군집(`cluster@2`)은 두 시장 최신이 다르면 두 시장에 다 있는 가장 최근 `as_of`를 읽는다(3.5, 두 시장이 `g-` 번호를 함께 쓴다). `GET /clusters/tree`도 같은 날을 읽어 `evaluate`와 번호가 맞는다.
- **서비스 DB 계약**: PostgreSQL. 표는 Django 마이그레이션으로만 만든다. Spark는 `batch_*` 표에 JDBC로 쓰기만 하고, Django는 `batch_*` 표를 읽기만 한다. 사용자 표는 Django만 쓴다. Spark는 적재할 때 임시 표 `stg_*`를 만들었다가 지운다. 이 표는 마이그레이션 대상이 아니다.
- **비밀값**: 전부 루트 `.env`. 컨테이너에는 `env_file`로 넘긴다. 로그에 키와 토큰을 찍지 않는다.
- **표현 원칙**: 매수·매도, 저평가·고평가, "안전합니다" 같은 판정 문구를 API 응답과 화면 어디에도 넣지 않는다. API는 숫자와 사실만 주고 문장은 프론트가 만든다. 예외는 AI 문장 API(4.3 news-summary·news-briefing·commentary, 4.6 diagnosis·성과 요약)이고, 서버가 금지어(권유형·판정, 4.3 news-summary)에 걸린 줄을 빼고 준다.

---

## 2. 데이터 파이프라인

### 2.1 인프라 (`infra/`)

`infra/docker-compose.yml` 하나에 프로필 셋을 둔다. 고정한 버전: Airflow 2.10.5(Python 3.11), PySpark 3.5.4, OpenJDK 17, Hadoop 3.3.6, PostgreSQL 16, PostgreSQL JDBC 42.7.4, Kafka 3.9.0(`apache/kafka`), Flink 1.20.1(PyFlink 같은 버전, Kafka 커넥터 3.3.0-1.20). `batch`·`service`·`realtime` 프로필이 정의돼 있다.

| 프로필 | 서비스 | 비고 |
| --- | --- | --- |
| `service` | postgres, redis, backend(Django ASGI), frontend(Vite 개발 서버 또는 nginx 정적 파일), elasticsearch, kibana, kibana-init(대시보드를 불러오고 종료) | redis는 Channels 레이어와 Django 캐시. Kibana는 개발자용이라 `127.0.0.1:5601`에만 열고 운영 오버레이에서도 바깥에 내보내지 않는다 |
| `batch` | airflow(webserver, scheduler), namenode, datanode, spark(master, worker 1) | postgres는 `batch`에도 속해 함께 뜬다. 색인 적재에는 `service`의 elasticsearch가 떠 있어야 한다 |
| `realtime` | kafka(KRaft, 브로커 1), kafka-init(토픽 생성 후 종료), flink-jobmanager, flink-taskmanager, flink-alert-job(알림 잡이 없으면 제출하고 끝난다), 프로듀서 kis-ws·dart-poll, alerts-consumer(`manage.py consume_alerts`, 백엔드 이미지, 4.5), es-sink(2.7, ES가 없으면 커밋하지 않고 다시 시도) | postgres와 redis도 함께 뜬다(kis-ws가 보유·관심 종목을 읽고, alerts-consumer가 알림을 저장하고 채널 레이어로 보낸다). Kafka는 컨테이너끼리 `kafka:9092`, 호스트에서 `127.0.0.1:9094`(`localhost`는 IPv6로 먼저 붙으려다 실패한다). Flink 화면은 호스트 8082(8081은 spark-master). Flink 이미지는 `infra/flink/Dockerfile`(PyFlink와 Kafka 커넥터를 더한다). 프로듀서는 Airflow 이미지를 그대로 쓴다 |

- backend는 뜰 때 `migrate`를 적용하고 daphne로 호스트 8001번(컨테이너 8000, 호스트 8000은 Windows가 예약하는 경우가 있다)을, frontend는 Vite 개발 서버로 5173번을 연다. 둘 다 코드 폴더를 붙여 고치면 바로 반영된다(frontend는 Windows 바인드 마운트라 폴링).
- Elasticsearch 이미지는 nori 플러그인을 설치한 것을 `infra/elasticsearch/Dockerfile`로 만든다. Kibana는 같은 버전. 개발용 단일 노드이고 보안(인증·TLS)을 꺼서 9200번을 `127.0.0.1`에만 연다. 색인 매핑은 `infra/elasticsearch/*.json`이고(2.7), airflow와 backend에 읽기 전용으로 붙인다. 접속 주소는 환경변수 `ELASTICSEARCH_URL`(컨테이너 안 `http://elasticsearch:9200`)이다.
- 이 PC를 서버로 공개할 때는 `infra/docker-compose.prod.yml`을 덧씌운다. frontend를 빌드한 정적 파일과 nginx 이미지(`infra/frontend/`)로 바꿔 `/api`·`/ws`를 backend로 넘기고 호스트 `127.0.0.1:8090`에만 연다. backend는 코드 마운트 없이 이미지의 코드로 돌며 운영 설정(`DJANGO_DEBUG=0`, 허용 호스트·CSRF 출처 `DEPLOY_HOST`, 보안 쿠키, `NUM_PROXIES=1`)을 받는다. `flink-alert-job`은 한 번 제출하고 끝나지 않고 5분마다 잡이 있는지 확인해 없으면 다시 올린다(잡매니저 재시작 대비). 바깥 입구는 Cloudflare 터널 컨테이너 `tunnel` 하나다(README '배포').
- Kafka 토픽은 `infra/kafka/create-topics.sh`로 만든다(2.6의 표).
- Airflow와 Spark master·worker는 같은 이미지(`infra/airflow/Dockerfile`)를 쓴다. 드라이버와 워커의 PySpark·Python 버전을 맞추기 위해서다.
- 저장소는 컨테이너의 `/opt/project`에 붙인다. airflow에는 `pipelines/`, `data/`(수집 스크립트가 쓰므로 읽기·쓰기), `.env`(읽기 전용)를, spark에는 `pipelines/`만 읽기 전용으로 붙인다. 이미 받은 원천(약 4.7GB)은 airflow 컨테이너에서 HDFS로 올린다.
- Airflow는 LocalExecutor이고 메타데이터는 같은 postgres 인스턴스의 `airflow` 데이터베이스에 둔다. HDFS 데이터는 Docker 볼륨에 둔다.
- 완료 기준: `docker compose --profile <이름> up`으로 프로필별로 뜨고, 각 서비스의 헬스체크가 통과한다.

### 2.2 수집 (`pipelines/collect/`)

기존 스크립트는 그대로 쓰고 아래만 더한다. 출력 위치와 `_meta.json` 규칙은 지금과 같다.

| 작업 | 파일 | 구현 |
| --- | --- | --- |
| 일봉 증분 갱신 | `kis_prices.py`에 `update` 모드 | 종목 파일의 마지막 날짜에서 30일 전부터 오늘까지 다시 받는다. 겹치는 구간의 종가가 기존 값과 하나라도 다르면(분할 등 수정주가 변경) 그 종목은 2016년부터 다시 받는다. 아니면 새 날짜만 붙인다. 저장된 마지막 행은 장중·장 전에 받은 확정 전 값일 수 있어 비교에서 빼고 새 값으로 덮어쓴다 |
| ETF 일봉 | `kis_prices.py`의 `kr_etf`·`us_etf` 모드 | 목록은 `etf_category.csv`의 시장별 행이다. 미국 ETF의 KIS 거래소 코드는 `us_symbols.py`가 받은 Nasdaq Trader 파일(`nasdaqlisted.csv`·`otherlisted.csv`)에서 찾고, 없거나 ETF가 아니거나 KIS가 받지 않는 거래소(Cboe BZX·IEX)면 수집 전에 멈춘다. 출력 `data/raw/{kr,us}/kis_etf_daily/` |
| ETF 분류표 | `pipelines/collect/etf_category.csv` (git에 넣는다) | 열: `market, symbol, name, asset_class, risk_bucket, leveraged, broad`. `broad = true`는 한 나라·지역 시장 전체를 따르는 주식 ETF(그 레버리지·인버스 포함)이고 군집 배정에서 뺀다(3.5). 2026-12 기준 국내 26개·미국 35개(시장 지수, 업종·테마, 채권, 원자재, 머니마켓)를 손으로 채운다. 국내 코드는 KIS 종목명(`hts_kor_isnm`)과 대조해 적는다 |
| 업종 매핑표 | `pipelines/collect/sector_map.csv` (git에 넣는다) | 열: `market, code_prefix, sector`. 국내는 DART `induty_code`(KSIC), 미국은 SIC를 같은 자체 업종 15개에 매핑한다. 기본은 앞 2자리이고, 2자리 안에 업종이 섞인 곳만 더 긴 행을 더해 **가장 긴 접두어**가 이긴다(예: 미국 `35`→산업재, `357`→반도체·전자). 코드로 나눌 수 없는 종목은 `sector_override.csv`(`market, symbol, sector, name`. `name`은 사람이 알아보기 위한 열)가 먼저다(예: 지주회사 `64992`는 산업재, 그중 금융지주는 금융, 제약 지주는 헬스케어). 금융업 여부는 `sector == '금융'`으로 판단한다 |
| 거래일 캘린더 | `pipelines/collect/calendar_{kr,us}.csv` (git에 넣는다) | 과거 거래일은 일봉 날짜에서 뽑는다. 프로젝트 기간의 휴장일과 장 시간만 손으로 적는다 |
| 뉴스 | `news_naver.py` | NAVER API HUB 뉴스 검색(`pipelines/collect/CLAUDE.md`의 엔드포인트). 종목명으로 검색해 `title, description, link, originallink, pubDate`만 저장한다. 본문은 받지 않는다. 문서 ID는 `link`의 SHA-1. 모드 `hot`(보유·관심 종목, 서비스 DB)·`all`(국내 전체 + 미국 총자산 상위 300 + 보유·관심). 검색어는 별칭 표(`pipelines/collect/news_alias.csv`, `market, symbol, query, aliases`)에 있으면 그 `query`(국내는 기사에서 쓰는 이름 SK하이닉스·현대차, 미국은 한글명 애플·엔비디아), 없으면 종목명에서 법인 표기(국내 `(주)`·`㈜`·`주식회사`, 미국 Inc·Corp·Co·Ltd·Holdings·Group·plc 등과 나스닥 종목 마스터의 증권 종류 Common Stock·ADS·Class X·`(The)`)를 뗀 것, 종목당 `display=100, sort=date` 1회. 국내 주식의 검색어·거르기 이름은 종목명이 아니라 법인명(`_universe.csv`의 `corp_name`)에서 만든다(`hot`과 `index_es.py`의 `news`(제목 일치 표시)·`news_prune`이 읽는 서비스 DB 이름도 국내 주식은 법인명으로 바꿔 쓴다). 네이버 검색은 검색어를 형태소로 쪼개 맞추므로(서울평가정보 → '정보') 제목·설명에 `query`·`aliases`(`|`로 나눔)·법인 표기를 뗀 종목명 중 하나도 없는 기사는 저장하지 않는다. 국내 종목은 DART 이름 앞의 한글 약자를 영문으로 바꾼 이름(피아이첨단소재 → PI첨단소재, 에이치엘비 → HLB)도 비교에 쓴다. 이 이름은 검색어로는 쓰지 않는다. 비교는 대소문자와 공백을 무시하고, 거른 건수는 `_meta.json`의 `dropped`에 남긴다. 이 규칙 전에 색인된 기사는 `index_es.py news_prune --apply`로 같은 규칙을 적용해 지운다(12/14 18,878건 삭제, 영문 약자 비교를 더한 뒤 그중 255건 복구). raw는 거르기 전 기사를 담고 있으므로 손으로 다시 색인했으면 `news_prune --apply`를 다시 돌린다. 숲·대상처럼 흔한 낱말과 같은 종목명은 이 규칙으로 걸러지지 않는다. 한 회차가 3,500회를 넘으면 부르기 전에 멈추고, 절반 넘게 실패하면 실패로 끝낸다. 출력은 회차마다 `news/{YYYYMMDDTHHMM}.csv.gz`(컨테이너 시각, UTC). 별칭 표는 국내 약칭이 흔한 종목과 미국 총자산 상위 300 중 국내 기사가 나오는 종목, 보유가 많은 미국 ETF(티커)를 담는다. 네이버 뉴스는 국내 언론이라 별칭이 없는 미국 종목은 영문명으로 찾아 기사가 거의 없다 |
| 국내 수급 | `kis_flow.py` (JMC-56) | KIS 공매도 일별추이(`FHPST04830000`)와 종목별 투자자매매동향 일별(`FHPTJ04160001`). 국내 KIS 유니버스, 2016-12-01부터. `backfill`은 파일 없는 종목만, `update`는 마지막 날짜 14일 전부터 다시 받아 겹치는 날을 새 값으로 바꾼다. 손으로만 돌린다: 수급 갈래는 실험(`model/recommend_value/RESULT.md`)에서 기준 2를 넘지 못해 추천 점수에 넣지 않기로 했고(2026-12-06), 2026-12-07 `daily_kr`의 매일 수집도 뺐다. 실험 재료라 HDFS raw에도 올리지 않는다(`raw_upload.py` `SKIP_SOURCES`) |
| ETF 구성종목 | `etf_holdings.py` | `etf_category.csv`의 주식 ETF(`asset_class=equity`, 주식이 없는 인버스 114800·252670·SQQQ 제외)마다 구성종목과 순자산 대비 비중(`weight_pct`, %)을 받은 날짜별 스냅샷 `etf_holdings/{YYYYMMDD}/{ETF}.csv`로 쌓는다(국내 구성은 과거를 다시 받을 수 없다). 국내는 KIS ETF 구성종목시세(`FHKST121600C0`)로 국내 상장 종목만, 비중 상위 30개까지다(해외주식 ETF는 빈 파일, `_meta.json`에 전체 구성 수와 받은 비중 합). 미국은 SEC N-PORT(NPORT-P) 최신 기준일의 보유 종목 전체이고, 시리즈 ID(`company_tickers_mf.json`)로 EDGAR 전문검색에서 공시를 찾는다. N-PORT를 내지 않는 SPY(UIT)는 `_meta.json`의 `skipped`에 남긴다. ETF가 하나라도 실패하면 메타를 남기고 실패로 끝나 재시도된다. 아직 읽는 Spark 잡이 없어 HDFS raw에는 올리지 않는다(`raw_upload.py`의 `SKIP_SOURCES`). `monthly_etf`가 매월 부른다 |
| 상장주식수 | `kr_fsc.py`, `kis_quotes.py`, `us_sec.py`(기존 `dei`) | PER·PBR의 시가총액 계산에 필요하다. 국내 과거값은 공공데이터포털 금융위원회_주식시세정보(`kr_fsc.py`, 2020년부터 일별 `lstgStCnt`·`mrktTotAmt`. 그날의 실제 주식수·시가총액이라 수정주가와 섞이지 않는다). 미국 과거값은 `facts_major.csv.gz`의 `dei:EntityCommonStockSharesOutstanding`(분기, 유니버스의 약 78%. 클래스가 나뉜 회사는 차원 값이라 빠진다). 두 시장의 현재값은 KIS 현재가 스냅샷(`kis_quotes.py`, 국내 `lstn_stcn`, 미국 `shar`는 클래스별 주수)으로 메운다. 스냅샷은 가격이 속한 거래일(캘린더 `close_utc` 기준으로 받은 시각 전에 마감한 마지막 거래일)을 `session_date` 열로 남기고, 그 시장 장중에는 현재가가 종가가 아니라 돌지 않는다(`all`이면 장중인 시장만 건너뛰고 실패로 끝낸다). 모든 스냅샷 파일에 `session_date` 열이 있어야 한다 |
| 종목 로고 | `shrink_logos.py` | 공식 출처 원칙의 예외다. 회사 홈페이지와 제3자 사이트(FMP 등)에서 받아 둔 `data/raw/{kr,us}/logos/`를 화면 장식으로만 쓰고 계산에는 쓰지 않는다. 128px 정사각형 webp로 줄여 `data/serve/logos/{kr,us}/<symbol>.webp`에 둔다(파일 이름의 밑줄은 심볼의 점으로 되돌린다: `BRK_B` → `BRK.B`). 흰 배경과 검은 배경을 지우고(가장자리에서 이어진 곳만), 화면이 어두워 로고의 검은 부분은 명도를 뒤집어 밝게 바꾼다(사용자 요청 2026-12-23). 색 바탕이라 배경이 곧 로고인 것은 모서리만 둥글린다. 서로 무관한 회사들이 같은 그림을 쓰는 기본 아이콘(워드프레스 등)은 뺀다(`PLACEHOLDERS`). 로고를 새로 받았을 때만 손으로 돌린다. ETF는 종목별 로고가 없어 운용사 브랜드 로고를 쓴다: 운용사 공식 홈페이지에서 받은 `data/raw/{kr,us}/etf_logos/<브랜드>.png`의 파일 이름이 `etf_category.csv`의 ETF 이름에 들어 있으면 그 심볼로 만든다(`KODEX.png` → `069500.webp`). 맞는 브랜드가 없는 ETF는 실행 결과에 찍힌다. 종목 지도는 밝은 별빛 위라 색을 바꾸지 않은 그림을 `data/serve/logos/cut/{kr,us}/`에 따로 둔다. 거기서 흰 글자라 지우면 알아보기 어려운 로고는 지우지 않고 가장자리만 서서히 사라지게 한다 |

뉴스 호출 예산(하루 25,000회): 보유·관심 종목은 1시간마다, 국내 나머지 종목은 하루 1회, 미국은 총자산 상위 300종목만 하루 1회.

### 2.3 데이터 레이크 (HDFS)

| 층 | 경로 | 내용 |
| --- | --- | --- |
| raw | `/lake/raw/{market}/{source}/dt=YYYY-MM-DD/` | 수집 스크립트 출력 그대로(csv, csv.gz). 그날 받은 파일만 올린다 |
| raw(참조표) | `/lake/raw/ref/dt=YYYY-MM-DD/` | git에 있는 `pipelines/collect/*.csv`(분류표, 매핑표, 캘린더). 몇 KB라 매번 전부 올린다. silver는 가장 최근 `dt`를 읽는다 |
| silver | `/lake/silver/{table}/market={kr,us}/` | 정제한 Parquet. 열 이름 통일 |
| gold | `/lake/gold/{table}/as_of=YYYY-MM-DD/market={kr,us}/` | 피처, 예측, 점수, 군집. 서비스 DB에 싣기 직전 형태. 적재가 시장별 최신 `as_of`를 고르도록 `as_of=` 아래에 `market=` 폴더를 둔다. 예외: `features`와 `model_eval`은 매일 전 기간을 다시 계산하므로 `as_of` 없이 `/lake/gold/{table}/market={kr,us}/` 한 벌을 덮어쓴다. 군집 일치도(3.5의 8번)는 `model_eval`이 아니라 `cluster_eval`에 `as_of`별로 둔다(`train.py`가 `model_eval/market=…`을 통째로 덮어쓴다) |
| tick | `/lake/tick/market={kr,us}/dt=YYYY-MM-DD/` | 녹화한 틱(jsonl.gz). `tick_archive`가 그날 파일 하나를 `raw_upload.py --market kr --tick`으로 올린다(미국은 아직 녹화하지 않는다) |

silver 표:

| 표 | 열 | 원천 |
| --- | --- | --- |
| `instrument` | market, symbol, currency, name, exchange, sector, is_etf, asset_class, risk_bucket, leveraged, issuer_id(국내 corp_code, 미국 cik), legal_name(국내 주식의 DART 법인명, 그 밖은 null. 검색 색인만 쓰고 DB에는 싣지 않는다, 2.7), listed_at | KIS 일봉의 `_universe.csv`(국내 `induty_code`, 미국 `cik`. 국내 `name`은 DART 기업개황의 종목명 `stock_name`, 없으면 법인명 `corp_name`), SEC `company_profile.csv`(SIC), `etf_category.csv`(ETF 행), `sector_map.csv`, `sector_override.csv` |
| `price_daily` | market, symbol, date, open, high, low, close, volume, value | KIS 일봉(`kis_daily`, `kis_etf_daily`). 국내 `stck_*` 열과 미국 `xymd` 등 열을 같은 이름으로 바꾼다. `value`(거래대금)가 없으면 `close × volume`. 미국 종목은 파일 이름(`BRK_B`)을 `_universe.csv`의 티커(`BRK.B`)와 맞춰 되돌리고, 유니버스에 없는 주식 파일은 뺀다(ETF는 파일 이름이 티커) |
| `macro_daily` | series, date, value | `market=kr`은 ECOS(`usdkrw`, `kospi`, `kosdaq`, 금리), `market=us`는 FRED. `series`는 원천 파일 이름 그대로 |
| `financial_q` | market, symbol, period_end, revenue, op_income, net_income, assets, liabilities, equity | DART `financials_major`, SEC `facts_major`. 계정 이름을 이 여섯 개에 매핑한다. 손익은 분기(3개월) 값이고 4분기는 연간 − 1~3분기. 통화는 국내 KRW, 미국 USD만 남긴다. 미국 계정은 태그 우선순위로 고른다: 매출 `Revenues` → `RevenueFromContractWithCustomerExcludingAssessedTax` → `SalesRevenueNet` → `ifrs-full:Revenue` → `RevenueFromContractWithCustomerIncludingAssessedTax` → `RevenuesNetOfInterestExpense`(은행), 영업이익 `OperatingIncomeLoss` → `ifrs-full:ProfitLossFromOperatingActivities` → 세전이익 `IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest` → `IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments`(은행·보험·일부 제약·에너지는 영업이익 태그가 없다. 세전이익이라 영업이익보다 이자·영업외 손익만큼 다르다). CIK가 바뀐 회사는 `pipelines/collect/sec_cik_alias.csv`(`cik, old_cik, note`)의 옛 CIK 값을 새 CIK의 계정별 첫 기간보다 이른 기간에만 쓴다 |
| `financial_fy` | market, symbol, period_end, revenue, op_income, net_income | 미국만(국내는 빈 표). SEC `facts_major`의 연간(기간 350~380일) 손익, 같은 기간은 가장 늦게 낸 값, 계정 우선순위·CIK 별칭은 `financial_q`와 같다. 분기 손익을 내지 않는 20-F 발행사의 추천 실적 갈래(3.9)가 쓴다 |
| `event` | market, symbol, filed_at, event_type, source_id, title | DART `events_dilution`(`listed & ~is_correction`만), SEC `events.csv` |
| `disclosure` | market, symbol, filed_at, form, title, source_id, url | DART `disclosures_AB`, SEC `filings` |
| `news` | doc_id, market, symbol, title, description, link, published_at | `news_naver.py` |
| `share_count` | market, symbol, date, shares, market_cap, source | 상장주식수 관측치. `fsc`(국내 `fsc_stock`의 `lstgStCnt`·`mrktTotAmt`, 일별), `kis_quote`(두 시장 현재가 스냅샷 `lstn_stcn`·`shar`, 날짜는 `session_date`(모든 스냅샷 파일에 열이 있어야 한다), 값이 빈 행만 파일 이름), `dei`(미국 `facts_major`의 `dei:EntityCommonStockSharesOutstanding`, 날짜는 `end`, 같은 `end`는 가장 늦은 `filed`). `dei`는 회사 전체 주식수라 유니버스 티커가 하나인 CIK에만 붙인다. `market_cap`은 그날의 실제 시가총액으로 `fsc`는 `mrktTotAmt`, `kis_quote`는 주식수 × 그 거래일 실제 종가(국내 `stck_prpr`, 미국 `last`. 가격이 0이면 비운다), `dei`는 비운다. 주식수가 비거나 0인 행은 뺀다 |

`event_type`은 자체 분류다: `dilution`(국내 유상증자·CB·BW·EB, 미국 `offering`·`unregistered_equity`), `shelf`, `delisting_notice`, `bankruptcy`, `restatement`, `auditor_change`, `late_filing`. 위험 점수의 희석성 공시 페널티(3.2)는 `dilution`만 센다.

### 2.4 Airflow DAG (`pipelines/dags/`)

DAG는 `pipelines/collect/` 스크립트와 `spark-submit`을 부르기만 한다. 시장을 파라미터로 받는 DAG는 `market`별로 한 번씩 만든다.

| DAG | 일정(KST) | 태스크 순서 |
| --- | --- | --- |
| `daily_kr` | 평일 18:30 | `kis_prices update(kr, kr_etf)` → `kr_ecos` → `kr_dart disclosures, events` → HDFS raw 적재(바뀐 파일, 곁가지 `kr_fsc`가 연휴 앞에 바꾼 파일을 놓치지 않게 14일을 되돌아본다) → `silver` → `features` → `predict` → `risk_score` → `load_service_db`. 곁가지: `kr_dart` 뒤 `kr_fsc`(7일 전이 속한 달부터. 하루 늦게 올라오는 지난달 마지막 거래일을 다음 달 초에 받는다. 받은 파일은 다음 회차가 올린다), `risk_score` 뒤 `fundamentals` → (`load_service_db`도 끝나면) `load_fundamentals`(`load_service_db --table fundamentals`), 같은 모양으로 `recommend_score` → `load_recommend_score`(3.9), `risk_score` 뒤 `market_sentiment` → `load_market_sentiment`(3.10. 종목 표와 조인하지 않아 `load_service_db`를 기다리지 않는다. `silver` 바로 뒤에 두면 본 체인과 Spark 자원을 다툰다), `load_service_db` 뒤 `publish_ref`(`gold/vol_forecast` → `ref.instrument`. `realtime` 프로필의 kafka가 꺼져 있으면 실패하지만 본 체인과 `index_es`를 막지 않는다). 곁가지가 실패해도 본 체인은 돈다 |
| `daily_us` | 화~토 08:00 | `kis_prices update(us, us_etf)` → `us_fred` → `us_sec`(공시·이벤트, `daily` 모드) → 이하 `daily_kr`과 같고 끝에 `index_es`를 더한다(`kr_fsc` 곁가지는 없다). `load_service_db` 뒤 곁가지 `sec_publish`가 새로 적재된 공시를 `disclosure.new`로 보낸다(2.6) |
| `monthly_etf` | 매월 마지막 거래일 19:00 | `month_end`(국내 캘린더로 그달 마지막 거래일인지) → `etf_holdings kr`, `etf_holdings us`(나란히). 지수 정기변경이 반영된 뒤 받으려고 월말에 둔다. 월말은 cron으로 못 정해 평일 19:00(`daily_kr`의 KIS 일봉 갱신과 겹치지 않게)에 깨어나 거른다. 손으로 누른 회차는 월말이 아니어도 돈다. 미국 N-PORT는 2~3개월 늦은 최신 공개분이다 |
| `monthly_cluster` | 매월 첫 일 10:00 | `cluster`(두 시장) → `cluster_candidates` → `load_cluster`(`load_service_db --table cluster`). cron은 `0 10 * * 0#1`(일·요일을 함께 쓰면 OR가 된다). 토요일은 `daily_us`가 silver를 덮어쓰는 중이라(08:00 시작, 3시간 넘게 걸린다) 일간 DAG가 없는 일요일에 둔다 |
| `monthly_train` | 매월 첫 일 13:00 | `train`(두 시장). 검증 지표 기록과 채택(3.1)은 `train.py` 안에서 한다. cron은 `0 13 * * 0#1`. 토요일은 `daily_us`가 silver를 덮어쓰는 중이라 `monthly_cluster`처럼 일요일에 두고, 같은 날 10:00 군집이 끝날 시간을 둔다. 새 계수는 다음 일간 `predict`부터 쓰인다 |
| `quarterly_fin` | 분기 공시 마감 다음 주 일 18:00 | `filing_week`(국내 정기보고서 마감 다음 주 4/1~7, 5/16~22, 8/15~21, 11/15~21인지. 미국 10-K·10-Q는 그보다 앞서 공개된다) → `kr_dart financials`, `us_sec all`(나란히. 재무만 받는 모드가 없어 공시 이력 zip도 함께 받는다. silver부터는 두 시장이 다 올라와야 돈다) → 시장마다 `kis_quotes` → `raw_upload`(이번 회차가 깨어난 뒤 바뀐 파일만. Clear로 다시 돌려도 기준 시각이 바뀌지 않는다) → `silver` → `fundamentals` → `load_service_db --table fundamentals`. 매주 일요일에 깨어나 거르고(7일 창마다 일요일이 하나), 손으로 누른 회차는 언제든 돈다. 일요일인 까닭: `kis_quotes`는 장중이면 멈추고, 평일 저녁은 `daily_kr`이 silver를 덮어쓴다 |
| `hourly_news` | 매시 5분(주말 포함) | `news_naver hot` → `index_es news`(지난 색인 뒤에 쓰인 파일, 최근 24시간 안. 기준은 `data/raw/_news_indexed.json`. 서비스 DB 종목 이름으로 `title_hit`도 채운다). 01시(KST) 실행분은 `news_naver all`. 겹쳐 돌지 않게 동시 실행 1회 |
| `tick_archive` | 평일 17:00 | 국내 휴장일이면 건너뛰고, `kis_ws`가 그날 남긴 녹화 파일을 HDFS `tick`으로 올린다(2.3). 파일이 없으면 올릴 것 없이 끝난다 |
| `bootstrap` | 수동 1회 | 호스트 `data/raw` 전체를 HDFS raw로 올리고 `silver` → `features` → `train` → `predict` → `risk_score` → `load_service_db` → `index_es`를 한 번 돈다(`fundamentals` → `load_fundamentals`와 `recommend_score` → `load_recommend_score`는 `daily_kr`처럼 곁가지, `risk_score` 뒤 `cluster` → `cluster_candidates` → (`load_service_db`도 끝나면) `load_cluster`도 곁가지). 처음 계수도 `monthly_train`과 같은 채택 기준(3.1)을 거친다 |

- `index_es`는 `--market` 없이 두 시장을 함께 색인한다(2.7의 별칭 하나에 두 시장이 들어간다). 색인은 하루 한 번 `daily_us`에서만 돈다: 거래대금 순위·상장 종목은 하루 사이에 크게 바뀌지 않고, 두 DAG가 같은 별칭을 동시에 색인하면 한쪽 정리 단계가 다른 쪽 새 색인을 지울 수 있다. 그래서 국내 거래대금 순위는 다음 날 아침에 반영되고, 미국 휴장일이거나 `daily_us`가 중간에 실패하면 그만큼 더 늦어진다. 새 색인 문서가 이전 색인보다 10% 넘게 적으면 실패하는데, 의도한 감소면 별칭과 그 색인을 지운 뒤 다시 돌린다. `bootstrap`·`daily_us`는 `service` 프로필의 elasticsearch가 떠 있어야 한다.
- 모든 태스크는 재시도 2회(`cluster`만 0회: 더 늦은 분할 안전장치·의미 검사 통과 0개처럼 다시 돌려도 같은 실패이고, driver 메모리 4g로 돈다), 실패하면 2.7의 `pipeline-log` 색인에 기록한다(Elasticsearch를 붙이기 전에는 Airflow 로그만 쓴다).
- 휴장일에는 `calendar_*.csv`를 보고 건너뛴다(ShortCircuit).
- `features`·`train`·`predict`·`risk_score`의 기본 `as_of`는 거래량이 있는 마지막 날이다. 미완성 봉은 받을 때 거른다: `kis_prices.py`는 받는 시각이 그날 캘린더 `close_utc` 전이면 그날 봉(미국 장 전 자리표시 행 포함)을 저장하지 않는다. 그래서 장중에 받은 raw를 언제 계산해도 그날은 `as_of`가 되지 않는다. 이 규칙 전에 장중에 받아 둔 봉은 다음 `update`가 뺀다.
- `daily_kr`과 `daily_us`는 각각 한 번에 한 회차만 돈다(`max_active_runs=1`). 앞 회차가 끝나야 다음 회차를 만들고, 그사이 여러 회차가 밀렸으면 `catchup=False`라 가장 최근 회차만 돌고 중간 회차는 건너뛴다. 스케줄러가 꺼져 있다 켜지면 보통 꺼지기 전에 잡아 둔 다음 회차가 먼저 돌고, 끝나면 가장 최근 회차가 돈다.
- 두 DAG의 모든 태스크는 슬롯 1개짜리 pool `daily_batch`를 함께 써서, 둘이 같이 밀려도 태스크가 하나씩만 돈다(메모리). pool은 `airflow-init`이 만들고, 없으면 태스크가 시작되지 않는다.
- raw 적재 `dt`는 KST 날짜다. 일일 DAG의 정기 실행은 회차가 끝나는 날, 손으로 돌린 실행과 `bootstrap`은 실행한 날이다. 그래서 같은 날 `bootstrap` 뒤에 손으로 돌려도 `dt`가 앞서지 않고, silver의 '최근 `dt`가 이긴다'가 지켜진다. 반대로 더 늦은 날 손으로 돌린 뒤에 앞선 정기 회차를 clear해 다시 돌리면 새 파일이 앞선 `dt`에 올라가 silver에서 빠진다. 이때는 clear 대신 다시 손으로 실행한다.

### 2.5 Spark 배치 (`pipelines/spark/`)

PySpark. 잡 하나가 파일 하나이고, 인자는 `--market`, `--as-of`다. 계산식은 3장을 따른다.

| 잡 | 입력 → 출력 | 구현 |
| --- | --- | --- |
| `silver.py` | raw → silver | 열 이름 통일, 형 변환, 중복 제거(일봉 `(market, symbol, date)`, 이벤트 `(symbol, source_id, event_type)`, 공시 `(symbol, source_id)`. 같은 키는 가장 최근 `dt`). 티커 CSV는 빈 문자열을 결측으로 바꾸지 않게 읽는다(`NA` 티커) |
| `features.py` | silver → `gold/features` | 종목별 윈도 함수로 3.1의 피처를 만든다. 전 기간을 다시 계산한다(일 1회, 약 1,500만 행) |
| `train.py` | `gold/features` → 모델 파일(`/lake/model/{market}/{method}/`)과 검증표 | 드라이버에서 LightGBM 네이티브로 시장별 학습. HAR은 같은 피처로 OLS. 3.1의 워크포워드 지표를 `gold/model_eval`에 쓰고, 채택 판정(`qlike_har, qlike_rv20, dm, p, adopted, trained_through, trained_at`)을 `/lake/model/{market}/har/last_eval.json`에 남긴다. 채택되면 `current.json`을 쓰고, 못 넘으면 지운다 |
| `predict.py` | `as_of` 날짜의 피처 → `gold/vol_forecast` | `current` 모델로 전 종목 예측. 모델이 없으면 HAR, 그것도 없으면 직전 20일 실현 변동성 |
| `risk_score.py` | 예측·시세·재무 → `gold/risk_score` | 3.2 |
| `fundamentals.py` | 재무·시세·상장주식수 → `gold/fundamentals` | PER, PBR, 업종 내·5년 내 백분위, 영업이익 전년 동기 대비 증가율, 200일선 이격과 지속 기간. 정의는 표 아래 |
| `recommend_score.py` | 시세·재무 → `gold/recommend_score` | 3.9. 가격 신호는 종목마다 pandas 함수(`applyInPandas`), 표준점수는 시장·날짜마다 pandas 함수로 매긴다. 일봉은 `as_of` 전 550일만 읽는다 |
| `market_sentiment.py` | 시세·거시 → `gold/market_sentiment` | 3.10. 신고가·신저가와 상승·하락 거래대금만 Spark로 날짜별로 모으고, 지표·백분위는 드라이버의 pandas로 계산한다. 매번 전 기간을 다시 써서 `--as-of`는 그날 이하 자료로 자르기만 한다 |
| `cluster.py` | 252거래일 수익률 → `gold/cluster`, `gold/cluster_eval` | 3.5. 종목 수 × 종목 수 잔차 상관은 Spark로 잔차를 만든 뒤 드라이버에서 numpy·scipy로 군집한다 |
| `cluster_candidates.py` | 군집·점수 → `gold/cluster_candidate` | 3.5의 후보 조건. 출력 `as_of`는 군집 `as_of`이고 위험 점수는 그 시장 최신 `as_of`를 쓴다 |
| `load_service_db.py` | gold·silver → PostgreSQL `batch_*` | 4.2의 표. `price_daily`는 새 날짜만 추가(수정주가가 바뀐 종목은 그 종목 행을 지우고 다시 넣는다), `disclosure`는 `(instrument, source_id)`로 병합(증분은 최근 45일과 아직 공시가 없는 종목, 한 공시에 이벤트 유형이 여럿이면 `dilution`), `instrument`·`disclosure`는 내용이 바뀐 행만 고치고 `updated_at`을 올린다(4.2), `calendar`는 가장 최근 `ref` 기준표로 병합, `fundamentals`·`recommend_score`·`market_sentiment`는 `--table`로만(DAG 곁가지. `market_sentiment`는 gold 전 기간을 `(market, date)`로 병합하고 그 시장에서 gold에 없는 날짜 행은 지운다. gold가 비면 지우지 않는다), `cluster`는 `--table cluster`로만 `batch_cluster`와 같은 `as_of`의 `batch_cluster_candidate`·`batch_cluster_meta`를 한 트랜잭션에 넣는다(후보는 그 시장의 같은 `as_of` 행을, 트리 노드는 그 `as_of` 행을 지우고 다시 넣는다. 트리 노드가 없거나 후보가 그 `as_of` 군집의 핵심 소속이 아니면 적재 전에 멈춘다. 군집 세 표는 40일보다 오래된 `as_of`를 지운다: 월 1회라 기준일 간격이 35일일 때도 한 시장만 적재되면 두 시장 공통 기준일(1장)이 남아야 한다), 나머지는 `as_of` 단위로 추가하고 30일보다 오래된 `as_of`는 지운다(`risk_score`·`fundamentals`·`recommend_score`는 같은 `as_of`를 다시 넣을 때 그날 gold에 없는 종목의 행도 지운다)(예측값은 차트에 쓰므로 남긴다) |
| `publish_ref.py` | `vol_forecast` → Kafka `ref.instrument` | 종목별 `sigma_ann`을 실시간 경로에 넘긴다 |
| `index_es.py` | silver → Elasticsearch | 2.7. 두 시장 문서를 드라이버로 모아 파이썬 클라이언트로 새 색인 `instrument-<UTC 시각>`에 넣고, 건수가 맞으면 별칭 `instrument`를 옮긴 뒤 이전 색인을 지운다. 0건이거나 건수가 다르거나 이전 색인보다 10% 넘게 줄었으면(급감은 새 색인을 만들기 전에 본다) 별칭을 그대로 두고 실패한다. `disclosure`는 서비스 DB에서 바뀐 공시만 넣는다(2.7) |

`model/rebalance_sim/inputs.py`는 서비스 배치가 아니다. 주기별 시뮬레이션(3.8)의 점검일마다 위 잡과 같은 함수(`train.training_rows`·`fit_har`, `predict.predict`, `risk_score.score`, `recommend_score.build`, `cluster.cluster_at`, `cluster_candidates.candidates`)로 그날 이하 자료만 써서 입력을 만들고 `data/sim/inputs/{점검일}/`에 CSV로 쓴다(`vol_forecast`, `risk_score`, `recommend_score`, `cluster`(원화 시가총액 `cap_krw` 포함), `cluster_meta`(스타일 묶음까지의 트리 노드), `cluster_candidate`). gold·모델 파일은 건드리지 않는다. `--refresh-cluster`는 이미 만든 날의 군집 파일 셋만 다시 쓰고 옛 두 파일을 `*.jmc76.csv`로 남긴다.

`fundamentals.py`의 정의:

- **시가총액**: 기준점 `(날짜, 시가총액)`에서 수정종가 비율로 잇는다. `d`의 값 = 기준점 시가총액 × `close(d) ÷ close(기준점)`이고, 기준점은 `d` 이전 가장 가까운 것, 없으면 이후 가장 가까운 것. `d` 이전 마지막 종가가 365일보다 오래되면(장기 거래정지) 비운다(4.3 상세의 종가 규칙과 같다). 기준점은 `share_count`의 `market_cap`(`fsc`·스냅샷, 그날의 실제 값. 같은 날 둘이면 `fsc`, 0 이하는 없는 것으로 본다)이고, 미국 `dei`는 분할을 보정한 주식수 × 수정종가 × 단위 비율(실제 시가총액이 있는 가장 최근 관측의 `market_cap ÷ (주식수 × 수정종가)`. 마지막 관측 뒤 분할로 일봉이 다시 수정돼도 단위가 맞는다). KIS 일봉이 수정주가라 비율은 분할을 지나도 맞다. 다만 일부 역분할은 수정주가에 빠져 있어(JMC-54), 기준점과 `d` 사이에 하루 종가가 3배 넘게 오르내린 날(`|ln(close_t ÷ close_t−1)| ≥ ln 3`)이 있으면 그 기준점은 쓰지 않는다. 앞 기준점이 막히면 뒤 기준점을 쓰고, 둘 다 막히면 비운다. 한계: 마지막 스냅샷 뒤의 `dei`와 그사이 분할이 겹치면 단위가 어긋나고, 2배·3배 안팎(±5%)의 증자는 분할로 본다.
- **미국 분할 감지**: 종목별 주식수 관측치를 날짜순으로 놓고 이웃한 두 값의 비율 `r`이 정수 `n ≥ 2`에서 `n`의 5% 안이면 `n:1` 분할, `1/r`이 그러면 `1:n` 병합으로 보고, 각 관측치에 그 뒤의 배수를 곱해 현재 단위로 바꾼다. 3:2 같은 정수가 아닌 분할은 증자와 구별할 수 없어 보정하지 않는다. `dei`(회사 전체 보통주)와 스냅샷 `shar`(상장 클래스)가 이웃하면 비상장 클래스가 있는 회사는 두 값의 차이가 분할로 잡힐 수 있다. 같은 출처끼리만 비교하면 마지막 `dei`와 스냅샷 사이의 실제 분할을 놓쳐 단위 비율이 틀어지므로 섞어 비교하고 이 한계를 둔다(클래스가 나뉜 회사의 `dei`는 차원 값이라 대부분 빠진다).
- **PER·PBR**: 시가총액은 같은 `issuer_id`인 유니버스 종목의 합이다(재무가 회사 전체 값이다). 그중 하나라도 시가총액이 없으면 비운다. 유니버스 밖 클래스(미국 비상장 클래스, 국내 우선주. 삼성전자는 약 10%)는 빠져 그런 회사의 PER·PBR은 낮게 나온다. 분모는 국내 `당기순이익(손실)`·`자본총계`(비지배지분 포함), 미국 `NetIncomeLoss`·`StockholdersEquity`(지배주주 몫)라 비지배지분이 큰 국내 지주사는 PER·PBR이 낮게 나온다. PER = 시가총액 ÷ TTM 순이익(`period_end ≤ d`인 최근 4개 분기 합. 넷 다 값이 있고 첫째·넷째 분기 끝 차이가 245~290일(12·12·12·16주 달력의 252일 포함)이고 최근 분기가 18개월 안일 때만). TTM ≤ 0이면 비운다. PBR = 시가총액 ÷ 최근 분기 자본, 자본 ≤ 0이면 비운다. 공시 지연은 반영하지 않는다(3.2와 같다).
- **업종 내 백분위**: `as_of`에 같은 시장·업종에서 값이 있는 종목끼리 3.2의 식. 같은 `issuer_id`의 클래스주(GOOG·GOOGL)는 값이 같아 한 표로 센다. 업종이 없거나 5개 미만이면 비운다.
- **5년 내 백분위**: `as_of`와 그 전 60개월의 각 월 마지막 거래일에서 PER·PBR을 같은 방법으로 구하고, 그 종목 표본 안에서 `as_of` 값의 3.2 백분위. 값이 있는 표본이 24개 미만이면 비운다.
- **영업이익 증가율**: (최근 분기 − 끝 날짜가 350~380일 앞선 분기) ÷ 앞선 분기. 앞선 분기가 없거나 0 이하이면, 또는 최근 분기가 18개월보다 오래되면 비운다.
- **200일선**: 일봉 행 기준 200행 평균. `ma200_gap = close ÷ ma200 − 1`(`as_of` 이전 마지막 행), `ma200_days`는 지금과 같은 쪽(`close ≥ ma200`이면 위)에 연속으로 있던 행 수(오늘 포함). 200행이 안 되거나 마지막 행이 `as_of`보다 365일 넘게 앞서면 둘 다 비운다. ETF도 계산한다.

완료 기준: `bootstrap` DAG가 끝난 뒤 서비스 DB에 두 시장의 `batch_vol_forecast`, `batch_risk_score`, `batch_fundamentals`, `batch_cluster`가 최신 거래일로 들어 있다.

### 2.6 실시간 경로 (`pipelines/stream/`, `pipelines/flink/`)

**토픽** (키는 모두 `"{market}:{symbol}"`, 값은 JSON)

| 토픽 | 만드는 쪽 | 값 | 설정 |
| --- | --- | --- | --- |
| `price.tick` | `kis_ws.py`, `replay.py` | `market, currency, symbol, ts, price, volume, prev_close, replay` | 보존 1일 |
| `disclosure.new` | `dart_poll.py`, `sec_publish.py`(`daily_us`) | `market, symbol, source_id, form, title, event_type, filed_at, url` | 보존 7일 |
| `ref.instrument` | `publish_ref.py` | `market, symbol, sigma_ann, as_of` | compact |
| `rule.stoploss` | Django | `market, symbol, user_key, stop_price`(해제는 `null`) | compact, 키에 `:{user_key}`를 덧붙인다 |
| `alert.event` | Flink | `alert_id, type(surge/stoploss), market, currency, symbol, user_key, ts, price, day_return, sigma_daily, multiple, rv_intraday, stop_price, replay` | 보존 7일 |
| `price.stat` | Flink | `market, symbol, ts, price, day_return, rv_intraday` (5분마다) | 보존 1일 |
| `user.event` | Django | `id, user_key, event, market, symbol, doc_id, ts`(`id`는 `feed_userevent` 행 id) | 보존 7일 |

**프로듀서** (`pipelines/stream/`, 상시 실행)

- `kis_ws.py`: KIS WebSocket 국내 실시간 체결가를 구독해 `price.tick`으로 보낸다. 접속키 발급과 시세 구독만 하고 주문·잔고 API는 호출하지 않는다. 구독 대상은 서비스 DB의 보유·관심 국내 종목 중 상장 중(`active`)인 것(보유자 수 순)이고 세션 한도를 넘으면 자른다. 5분마다 목록을 다시 읽어 바뀐 만큼만 구독을 고친다. 받은 틱은 `data/tick/kr/YYYYMMDD.jsonl.gz`에도 그대로 붙인다(녹화). 한 줄은 `price.tick` 값 그대로이고, `ts`는 받은 시각이 아니라 체결 시각(KST `HHMMSS`를 그날 날짜에 붙여 UTC로)이다. 구독은 40종목까지(7장), 순서는 보유자 수 → 관심 등록자 수 → 종목코드. 접속은 캘린더 장 시간 앞뒤 10분에만 하고, 끊기면 1초부터 두 배씩 최대 60초 쉬고 다시 붙어 전부 다시 구독한다. `--list`는 구독할 종목만 찍는다.
- `dart_poll.py`: 장중 10분마다 DART 공시 목록을 받아, 처음 보는 접수번호만 `disclosure.new`로 보낸다. 본 접수번호는 `data/stream/dart_seen.txt`에 두고 접수일(앞 8자리)이 7일보다 오래되면 지운다. 조회 구간은 직전 거래일부터 오늘까지다(장 마감 뒤·금요일 저녁 공시를 다음 거래일 첫 조회에서 받는다). seen 파일이 없으면(첫 실행) 받은 목록을 본 것으로만 적고 보내지 않는다. 값은 배치가 `batch_disclosure`에 넣는 값과 같다: 유형 A·B, 코스피·코스닥 상장사, `form`은 제목 앞 `[...]`과 끝 `(...)`을 뗀 이름, `filed_at`은 접수일 KST 0시, `event_type`은 `kr_dart.py`의 희석성 판별 함수(`dilution_etype`·`is_correction`)로 희석성 원공시면 `dilution`, 아니면 `null`. `--once`는 시간과 관계없이 한 번만 돈다.
- `sec_publish.py`(상시 실행이 아니라 `daily_us`의 `load_service_db` 뒤 곁가지로 하루 한 번): SEC 공시는 하루 한 번 벌크 zip으로만 받아 폴링하지 않는다. 지난 회차에 본 `batch_disclosure.id`(`data/stream/sec_last_id.txt`)보다 큰 미국 행을 읽어 `disclosure.new`로 보낸다. 값은 그 행 그대로라 배치 값과 같다. 새로 편입된 종목은 과거 공시 전체가 새 id로 들어오므로 `filed_at`이 7일 안인 행만 보내고 기준 id는 끝까지 올린다. 은행 구조화 채권·상품 공시 `424B2`·`424B3`는 미국 공시 대부분을 차지하고(JPM은 주 400건 넘게) 희석성 이벤트가 없어 보내지 않는다. `FWP`는 수집 대상 양식이 아니지만 공시 색인과 같은 목록으로 함께 거른다. 이벤트가 붙은 행은 양식과 관계없이 보낸다. 기준 파일이 없거나(첫 실행) 기준 id가 DB 끝 id보다 크면(DB를 새로 만듦) 지금 끝 id만 적고 보내지 않는다. Kafka 전송이 실패하면 기준 id를 남기고 태스크를 실패시킨다(다음 회차가 다시 보낸다).
- `replay.py`: 녹화 파일 하나를 읽어 원래 간격의 `1/배속`으로 다시 보낸다. `ts`는 현재 시각으로 바꾸고 `replay: true`를 넣는다. 인자: `--date YYYY-MM-DD`, `--speed`(기본 10). 녹화 중 죽어 gzip 끝이 잘린 파일은 잘린 곳 앞까지만 보낸다. 컨테이너에서는 `run --rm --entrypoint python kis-ws replay.py …`, 호스트에서는 `127.0.0.1:9094`로 붙는다.
- 미국 장중 감시는 확장이다. 구조는 같고 `market`만 다르다.

**Flink 잡** (`pipelines/flink/alert_job.py`, PyFlink DataStream)

1. `price.tick`을 종목 키로 묶는다. 이벤트 시각은 `ts`, 워터마크 지연 5초.
2. `ref.instrument`와 `rule.stoploss`를 하나의 제어 스트림으로 합쳐 같은 키로 `connect`한다(`KeyedCoProcessFunction`).
3. 종목별 상태: `sigma_daily = sigma_ann / √252`, 손절선 맵(`user_key → stop_price`), 오늘 보낸 알림 표시, 5분 구간의 첫·마지막 가격, 당일 `Σ r₅²`.
4. 틱마다:
   - `day_return = price / prev_close − 1`
   - **급변**: `|day_return| ≥ 2.5 × sigma_daily`이고 오늘 같은 방향으로 보낸 적이 없으면 `alert.event(type=surge, user_key=null)`. `multiple = |day_return| / sigma_daily`
   - **손절선**: 손절선 맵에서 `price ≤ stop_price`이고 오늘 그 사용자에게 보낸 적이 없으면 `alert.event(type=stoploss, user_key=…)`
5. 5분 텀블링 윈도가 닫힐 때 `r₅ = ln(끝가격 / 첫가격)`을 누적해 `rv_intraday = √Σ r₅²`를 갱신하고 `price.stat`으로 보낸다.
6. 시장 날짜가 바뀌면 '오늘 보낸 알림'과 당일 누적을 지운다.
7. `sigma_daily`가 아직 없는 종목은 급변을 판단하지 않는다.

잡의 세부 규칙(`pipelines/flink/alert_logic.py`가 판정, `alert_job.py`가 Flink 연결):

- `alert_id`는 `surge:{market}:{symbol}:{day}:{up|down}`, `stoploss:{market}:{symbol}:{day}:{user_key}`(리플레이면 끝에 `:replay`)이고 `day`는 시장 날짜(`kr` Asia/Seoul, `us` America/New_York)의 `YYYY-MM-DD`다.
- 체크포인트를 켜지 않는다. 잡이 다시 뜨면 `ref.instrument`·`rule.stoploss`(compact)는 처음부터 읽어 σ와 손절선을 복구하고 `price.tick`은 최신부터 읽는다. '오늘 보낸 알림'이 사라져 같은 알림이 다시 나갈 수 있지만 `alert_id`가 같아 컨슈머가 한 번만 저장한다(4.5). 재시작 전략은 exponential-delay다(10초에서 시작해 최대 2분, 10분 동안 멀쩡하면 간격을 처음으로 되돌린다, 횟수 제한 없음). fixed-delay는 횟수가 잡 수명 동안 쌓여 며칠에 걸친 열 번째 실패에서 멈춘다. 손절선 해제는 `stop_price: null`로 보낸다. 제어 토픽의 값 없는 레코드(tombstone)와 형식이 틀린 값은 건너뛴다(처음부터 다시 읽을 때 같은 레코드에서 잡이 거듭 죽지 않게).
- 리플레이 틱(`replay: true`)의 알림은 실제 틱과 따로 센다. '오늘 보낸 알림' 표시와 `alert_id` 끝에 `:replay`를 붙이고 값의 `replay`를 `true`로 낸다. 리플레이는 `ts`를 지금 시각으로 바꾸므로, 같이 세면 장 시작 전 시연이 그날 실제 알림을 막고 실제 알림이 그날 시연을 막는다. 시연 알림을 누구에게 보낼지는 알림 컨슈머(4.5)가 `replay`로 정한다. 같은 날 시연을 되풀이하면 두 번째부터는 나가지 않는다(7단계에서 정한다).
- 제어 스트림은 10초 조용하면 유휴로 빠진다. 두 입력의 워터마크는 작은 쪽을 따르므로 이렇게 하지 않으면 5분 구간 타이머가 돌지 않는다.
- 5분 구간은 틱이 다음 구간에 오거나 구간 끝 타이머가 돌 때 닫힌다. 이미 닫힌 구간보다 이른 틱은 `rv_intraday`에 넣지 않지만 알림 판정은 한다.
- `alert.event`는 표의 필드를 항상 모두 담고, 해당 없거나 모르면 `null`이다(급변의 `user_key`·`stop_price`, σ가 없을 때 `sigma_daily`·`multiple`, `prev_close`가 없을 때 `day_return`·`multiple`). 손절선은 σ가 없어도 판단한다.
- `realtime` 프로필을 올리면 `flink-alert-job`이 잡(`alert_job`)을 제출한다. 이미 돌고 있으면 두 번 올리지 않는다.
- `alert.event` 값 예시(2026-12-09 녹화 리플레이, 확인용으로 σ를 작게·손절선을 높게 넣은 값): `{"market": "kr", "currency": "KRW", "symbol": "005930", "ts": "2026-12-09T09:11:27Z", "price": 182300.0, "day_return": -0.025133689839572204, "sigma_daily": 0.000629940788348712, "multiple": 39.89849570696337, "rv_intraday": 0.0, "replay": true, "alert_id": "stoploss:kr:005930:2026-12-09:review-check:replay", "type": "stoploss", "user_key": "review-check", "stop_price": 999999999.0}`

신규 공시 알림은 Flink를 거치지 않고 Django 컨슈머가 `disclosure.new`를 직접 읽는다(4.5).

완료 기준: 장이 닫힌 시간에 `replay.py`를 돌리면 브라우저에 급변·손절선 알림이 뜬다.

### 2.7 검색·로그 (Elasticsearch, Kibana)

| 색인 | 문서 | 쓰는 쪽 | 매핑 요점 |
| --- | --- | --- | --- |
| `instrument` | 종목 1개 | `index_es.py` | 매핑은 `infra/elasticsearch/instrument.json`. `name`: nori 분석 + edge n-gram 하위 필드, `legal_name`: 국내 주식의 DART 법인명(검색 전용, 응답에는 없다)에 `name`과 같은 분석·하위 필드, `name_chosung`: `name`과 `legal_name`의 초성 배열(색인할 때 파이썬으로 만든다, 한글이 없는 이름은 빼고 둘 다 없으면 비운다)에 edge n-gram, `symbol`: keyword + edge n-gram, `value_rank`(거래대금 순위, 정렬 보조). 접두어·초성은 공백을 지우고 소문자로 맞춘다. 초성은 이름 맨 앞부터만 맞는다(`ㅎㅇㄴㅅ`으로는 SK하이닉스가 나오지 않는다). 국내 `name`은 DART 종목명(`SK하이닉스`, `NAVER`)이고, 법인명에 붙는 `(주)`·`㈜`·`주식회사`는 `legal_name`의 검색 분석과 초성에서 뺀다(두 이름 모두 앞뒤 공백을 지운다). 종목명에 한글이 없는 종목(`NAVER`)은 `네이버`·`ㄴㅇㅂ`이 `legal_name`으로만 맞는다. 같은 그룹이 종목명은 라틴(SK하이닉스), 법인명은 한글 음역(에스케이하이닉스)으로 갈리므로, `name.alias`·`legal_name.alias` 하위 필드는 그룹 이름 19개(sk·lg·kt·cj·gs·ls·kb·hd·hdc·hl·dl·dn·nh·kcc·kg·sd·sm·yg·jyp)를 한글 음역으로 바꿔 색인·검색한다(음역은 단어 경계를 보지 않아 Skyworks 같은 미국 종목명에도 걸리므로 이 두 필드는 국내 종목에만 맞춘다). 검색은 별칭 `instrument`를 읽는다 |
| `news` | 기사 1건 | `index_es.py news` | 매핑 `infra/elasticsearch/news.json`. `title`, `description`: nori. `market`, `symbol`, `doc_id`: keyword. `published_at`: date. `title_hit`: boolean(제목에 그 종목의 비교 이름이 있는지, 2.2 규칙을 제목에만 적용. 색인할 때 넣고(색인은 문서를 통째로 바꾼다), 칸이 생기기 전 기사는 회차마다 칸이 없는 것만 채운다. 매핑에 칸이 늘면 기존 색인에 더한다. 서비스 DB 종목 이름 표가 비면 채우지 않고 멈춘다. 시장 브리핑만 쓴다). 별칭 없이 한 색인에 덮어쓰고(`_id` = `market:symbol:doc_id`, 한 기사가 두 종목에 걸리면 종목마다 문서), 매 회차 30일 지난 기사를 지운다 |
| `disclosure` | 공시 1건 | `index_es.py disclosure`, `es_sink.py` | 매핑 `infra/elasticsearch/disclosure.json`. `title`: nori. `market`, `symbol`, `event_type`, `form`, `source_id`: keyword. `filed_at`: date. 서비스 DB `batch_disclosure` 최근 1년(위험과 관계없는 `424B2`·`424B3`·`FWP`는 뺀다. 희석성 공모 `424B1`·`424B4`·`424B5`는 남긴다)을 `daily_us`의 `load_service_db` 뒤 곁가지 `index_disclosure`가 변경분만 넣는다(표 아래. `_id` = `market:symbol:source_id`) |
| `user-event` | 활동 1건 | `es_sink.py` | 매핑 `infra/elasticsearch/user-event.json`. 전부 keyword·date. `_id` = 메시지의 `id`(Kafka 오프셋은 볼륨을 지우면 0부터 다시 시작해 옛 문서를 덮으므로 쓰지 않는다) |
| `alert-event` | 알림 1건 | `es_sink.py` | 매핑 `alert-event.json`. keyword·date·숫자, `replay` boolean. `_id` = `alert_id` |
| `price-stat` | 5분 통계 1건 | `es_sink.py` | 매핑 `price-stat.json`. keyword·date·숫자. `_id` = `market:symbol:ts` |
| `pipeline-log` | 태스크 실행 1건 | Airflow 콜백(`pipelines/dags/pipeline_log.py`, `DEFAULT_ARGS`에 성공·실패·재시도 셋) | 매핑 `pipeline-log.json`. `dag, task, market, status, rows, seconds, error, ts`. `status`는 `success`/`failed`/`up_for_retry`, `market`은 DAG 이름이 `_kr`/`_us`로 끝날 때만, `rows`는 태스크 출력 마지막 줄에 `rows=N`이 있을 때만(BashOperator라 행 수를 따로 받지 못한다). 기록 실패는 경고만 남기고 태스크 결과를 바꾸지 않는다(ES 클라이언트는 재시도하지 않고 5초에 끊는다) |

- `instrument`의 `value_rank`: 시장별 기준일(거래량 있는 마지막 날) 전 365일 안, 거래량 > 0인 최근 20거래일 평균 거래대금의 시장 안 순위(1이 가장 크다). 이 기간에 일봉이 없는 종목은 evaluate가 받지 않으므로(4.3) 색인하지 않는다. 검색 점수는 가장 잘 맞은 필드 하나의 가중치다(종목코드·티커 일치 10, 코드·이름(종목명·법인명) 접두어·초성·그룹 음역(국내 종목만) 4, 이름 형태소 1. `dis_max` + `constant_score`). 맞은 필드 수나 길이·빈도로 점수가 갈리지 않으므로 점수가 같으면 `value_rank`가 순서를 정한다. 한 시장이라도 문서가 0건이면 색인 잡은 별칭을 옮기지 않고 실패한다.
- `disclosure` 변경분 색인: `updated_at`(4.2)이 지난 회차의 시작점 이후인 공시만 같은 `_id`로 덮어쓰고, 1년이 지난 공시를 색인에서 지운다. 시작점은 색인 매핑의 `_meta.db_since`에 두고 색인이 끝난 뒤에만 옮긴다(실패한 회차의 변경분은 다음 회차가 넣는다). 값은 문서를 읽기 전에 열려 있던 가장 오래된 DB 트랜잭션의 시작 시각이다: `updated_at`은 적재 트랜잭션의 시작 시각이라, `now()`를 쓰면 색인할 때 커밋 전이던 적재의 행을 놓친다. 별칭이나 시작점이 없거나, 매핑 파일·빼는 양식·기간이 바뀌었거나(`_meta.rules`), `--full`이면 전체를 새 색인으로 만들고 별칭을 옮긴다. 끝나면 같은 조건으로 DB와 색인 건수를 세어, 다르면 그 자리에서 전체를 새로 만든다(약 10초). `es_sink`가 넣은 유니버스 밖 회사의 공시나 DB에서 지운 공시가 이때 빠진다. 그래도 다르면(새로 만드는 사이 `es_sink`가 넣은 공시) 경고만 남긴다. `instrument`는 매일 전체를 새로 만든다: 거래대금 순위가 날마다 바뀌고, 순위와 법인명은 `batch_instrument`에 없어 `updated_at`으로 잡히지 않는다.
- `pipelines/stream/es_sink.py`는 `user.event`, `alert.event`, `disclosure.new`, `price.stat`을 읽어 색인에 넣는 컨슈머 하나다(그룹 `es-sink`, 처음엔 가장 오래된 것부터). 묶어서 넣은 뒤에 오프셋을 커밋하고, 위 `_id` 규칙이라 다시 읽어도 문서가 늘지 않는다. 형식이 틀린 메시지(`id` 없는 `user.event`, 문자열·정수가 아닌 `_id` 포함)는 건수와 토픽을 로그에 남기고 넘어간다. 색인이 거부한 문서 중 매핑 오류 같은 4xx는 건수와 앞 5건을 남기고 넘어가고, 429·5xx(다시 넣으면 들어간다)가 하나라도 있으면 커밋하지 않고 다시 읽는다. Kafka 오류 메시지는 따로 세어 남기고, 오류만 받은 묶음은 커밋하지 않는다. 공시를 뺀 문서에 싱크가 넣은 시각 `indexed_at`을 더한다(공시 매핑은 strict이고 배치 문서와 모양이 같아야 한다). 공시는 별칭 `disclosure`에 같은 `_id`로 없을 때만 넣고(`create`, 이미 있으면 넘어간다. 배치가 넣은 문서를 뒤늦은 메시지가 덮으면 변경분 색인이 되돌리지 못한다), 그 공시가 DB에 실리면 배치 색인이 덮는다. `user-event`·`alert-event`·`price-stat`은 같은 매핑의 색인 템플릿을 등록하고(색인이 지워진 뒤 bulk가 자동 생성해도 매핑이 붙는다) 없으면 만든다. 보존 정리는 하지 않는다. `disclosure` 별칭이 아직 없으면(배치 `index_disclosure`가 한 번도 돌지 않음) 공시는 넣지 않는다. 넣으면 ES가 같은 이름의 일반 색인을 만들어 배치 색인이 매일 실패한다.
- Kibana 대시보드 넷: 수집 실패율(`pipeline-log`의 DAG별 결과 비율(재시도 `up_for_retry`는 뺀다)·실패 수·실행 시간·최근 실패 목록), 처리 지연(`alert-event`의 런타임 필드 `lag_seconds = indexed_at − ts`, 시간별 중앙값·최댓값과 유형별 중앙값), 급변·손절선 감지 건수(유형별, 실제·리플레이별. Flink 감지 건수라 급변은 종목·날·방향마다 1건(보유자 수와 무관), 손절선은 사용자마다 1건이다. 손절선이 지워져 Django가 버린 건도 들어가고, 공시·점검일·급한 변화·심리 전환 알림은 이 색인을 거치지 않는다), 사용자 활동(이벤트별, 많이 연 종목 상위 10). 시간 필드는 모두 `ts`, 기본 기간은 최근 7일. `infra/kibana/build_dashboards.py`가 Kibana API로 만들고 내보낸 `infra/kibana/dashboards.ndjson`을 `kibana-init`이 뜰 때마다 덮어써 불러온다(대시보드는 ES의 `.kibana` 색인에 있어, 화면에서 고친 것은 다음 불러오기에 덮인다).
- **단계별 대조**(SSAFY 과제 F1311): `GET /api/pipeline/status`와 `manage.py pipeline_status`(같은 내용을 표로)가 단계마다 `items: [{name, market, count, latest_at}]`과 `error`(그 단계 저장소를 못 읽으면 예외 종류, 아니면 `null`. 원인은 서버 로그에 남긴다. ES·WebHDFS 연결 장애는 경고 한 줄, DB 오류·404가 아닌 HTTP 오류·그 밖의 예외는 트레이스)를 준다. 저장소는 살아 있는데 색인·폴더가 아직 없으면 `error`가 아니라 `count`·`latest_at`이 `null`인 항목이다. `latest_at`은 기준일이면 `YYYY-MM-DD`, 시각이면 UTC 초 단위 ISO 8601이다. 요청 때 센다(로컬 실데이터 약 9초). Kibana가 시간에 따른 추이(실패율·지연)를 본다면 이것은 지금 각 단계에 몇 건이 있고 언제 갱신됐는지의 단면이다.
  - `collect`: `pipeline-log`의 DAG 항목(`count`는 최근 24시간 성공한 태스크 실행 수, `latest_at`은 마지막 성공, `failed_24h`는 재시도를 뺀 실패 수, `market`은 DAG 이름이 `_kr`·`_us`로 끝날 때 그 시장)과 그 아래 `rows`를 남기는 태스크 항목(`dag/task`, `kind: "rows"`, 마지막 성공의 `rows`. 표 출력은 들여 쓴다). `rows`는 태스크마다 뜻이 달라(수집 파일 행, silver 표 전체 행, 예측 건수) 더하지 않는다. 정기 DAG(`market/pipeline_status.py`의 `SCHEDULED_DAGS`, bootstrap 제외)는 기록이 없어도 `null`로 나와 안 돈 DAG가 보인다.
  - `hdfs`: `/lake`의 `raw`·`tick`·`silver`·`gold`·`model` 층마다 WebHDFS(`WEBHDFS_URL`, compose 안에서는 `http://namenode:9870`) 파일 수·`bytes`와 가장 최근에 파티션이 생기거나 덮어쓰인 시각. HDFS 폴더 시각은 바로 아래 항목이 생기거나 지워질 때만 바뀌어 층 폴더 자체는 처음 만든 때에 머문다. 그래서 2.3 배치에서 파티션 바로 위 폴더(raw·model은 두 단계 아래 `{market}/{source}`·`{market}/{method}`, gold도 두 단계 아래 `{table}/as_of=…`(`as_of`가 없는 features·market_sentiment·model_eval은 `{table}/market=…`. 두 시장이 같은 `as_of`를 쓰면 뒤 시장의 `market=`은 `as_of=` 폴더 시각만 바꾼다), tick·silver는 한 단계 아래)까지 내려가 수정 시각의 최댓값을 쓴다. 파티션 안 파일만 다시 쓴 경우는 반영되지 않는다. 없는 층은 `null`.
  - `service_db`: `batch_*` 표 13개의 행 수와 기준 필드(`date`·`as_of`·`filed_at`)의 최댓값. 종목에 연결된 표와 `batch_market_sentiment`는 한 시장만 멈춰도 보이게 시장별 항목으로 나누고, 행이 없는 시장은 0건이다. `batch_instrument`(기준일 없음)와 `batch_calendar`(앞으로의 거래일이 들어 있어 최댓값이 늘 달력의 끝)는 건수만. `batch_disclosure_index_scope`는 `batch_disclosure`를 `disclosure` 색인과 같은 조건(최근 1년, `424B2`·`424B3`·`FWP` 제외)으로 두 시장을 합쳐 센 값이다. `search_index`의 `disclosure`와는 이 항목을 대조한다(전체 행은 색인의 약 10배다). 색인은 `daily_us`가 다시 만들 때의 1년 창을 담고 이 항목은 요청 시각의 1년 창이라, 그 사이에는 정상이어도 수백 건 차이가 날 수 있다.
  - `search_index`: `instrument`·`news`·`disclosure` 문서 수(1만 건 넘어도 정확히)와 `news.published_at`·`disclosure.filed_at` 최댓값. 없는 색인은 `null`.
  - `results`: 변동성 예측·위험 점수·추천 점수의 시장별 최신 기준일과 그날 건수.
  - `gaps`: 시장별로 최신 기준일에 활성 종목인데 변동성 예측(`vol_forecast_missing`)·위험 점수(`risk_score_missing`)가 없는 수와 위험 총점이 빈 수(`risk_score_total_null`). 0이 아니어도 고장은 아니다(이력이 모자라 RV 피처가 비는 종목은 예측하지 않는다, 3.1). 그 시장에 기준일이 없으면 `null`.

---

## 3. 위험 모델

실험은 `model/`에서 하고, 채택한 것만 `pipelines/spark/`(종목 단위 배치)와 `backend/`(포트폴리오 단위 계산)로 옮긴다. 포트폴리오 계산식은 `backend/risk/calc.py` 한 곳에만 둔다.

### 3.1 변동성 예측

- 수익률 `r_t = ln(C_t / C_{t−1})`, 수정주가 종가.
- 정답값(연환산): 

$$
y_t = \sqrt{\frac{252}{20}\sum_{i=1}^{20} r_{t+i}^2}
$$

- 대상: 거래일 60일 이상인 종목. 거래정지일은 수익률 0으로 채우지 않고 결측으로 둔다(재개일의 갭이 가짜 점프가 되지 않게). 정답 창 20일 중 결측이 5일을 넘는 행은 학습과 평가에서 뺀다.
- 거래정지일: `ref`의 시장 캘린더상 거래일인데 그 종목의 일봉 행이 없거나 거래량이 0인 날. 그다음 재개일의 수익률도 결측으로 둔다(직전 종가가 정지 전 날짜라 여러 날 변동이 한 날에 몰린다). 거래일 수는 거래정지일을 뺀 유효 거래일로 센다.
- `RV_n`(n = 5, 20, 60)은 최근 n거래일 창에서 결측이 아닌 수익률 `n_valid`개로 `sqrt(252 / n_valid × Σ r²)`를 낸다. `n_valid`가 n의 75%보다 적으면 비운다. 정답 `y_t`도 같은 식이고, 앞쪽 20거래일이 모두 있고 그중 결측이 5일 이하일 때만 만든다(그렇지 않으면 `y`를 비우고 `y_valid`는 거짓). 시장 캘린더가 `as_of`보다 먼저 끝나면 피처 계산을 실패시킨다(새 거래일이 조용히 빠지지 않게).

| 방법 | `method` | 구현 |
| --- | --- | --- |
| 직전 실현 변동성 | `rv20` | 최근 20일로 같은 식 |
| EWMA | `ewma` | λ = 0.94 |
| GARCH(1,1), GJR-GARCH | `garch`, `gjr` | `arch` 패키지. 종목별 적합이라 시장별 거래대금 상위 300종목 표본으로만 비교한다 |
| HAR | `har` | `ln y`를 `ln RV₅, ln RV₂₀, ln RV₆₀`에 회귀. 시장별 전 종목 합동 OLS. 예측값은 `exp(ŷ)`로 내고 로그 정규 편의 보정은 하지 않는다(`har@1`. 보정이 필요하면 `har@2`로 바꾼다). 학습·평가 표본은 `y_valid`이고 `RV₅·RV₂₀·RV₆₀·y`가 모두 0보다 큰 행이며, 레버리지·인버스 ETF(`leveraged = true`)는 하루 변동을 배로 키워 합동 회귀를 끌고 가므로 뺀다. 예측은 세 RV가 모두 0보다 크면 `har@1`, 아니면 `RV₂₀ > 0`일 때 `rv20@1`, 둘 다 아니면 내지 않는다 |
| SHAR | `shar` | HAR의 가장 짧은 항을 하락일 분산 `RS⁻`와 상승일 분산 `RS⁺`로 나눈 것 |
| HAR-RV-J | `harj` | HAR에 점프 성분을 더한 것. 점프 정의 셋(BV 방식, 3σ 임계값 방식, 전일 종가~당일 시가 갭 방식)을 각각 비교하고 HAR보다 나은 정의만 남긴다 |
| LightGBM | `lgbm` | 정답 `ln y`, 시장별 전 종목 합동 학습 |

LightGBM 피처(모두 `t` 시점까지의 값만 쓴다):

- 변동성: `RV₅, RV₂₀, RV₆₀`, Parkinson 20일, EWMA, `RV₅ / RV₆₀`
- 레버리지 효과: 5일·20일 수익률, `RS⁻`와 `RS⁺`(20일·60일), 하락 비중 `RS⁻ ÷ RV`, 60일 고점 대비 낙폭
- 점프: HAR-RV-J 비교에서 남은 정의의 점프 비중(60일)
- 거래: 거래대금 20일 평균의 로그, 거래대금 5일 ÷ 60일
- 시장: 시장 지수(국내 KOSPI, 미국 SPY)의 `RV₂₀`, VIX, 원/달러 `RV₂₀`
- 업황: 종목 업종의 평균 `RV₂₀`, SOXX `RV₂₀`
- 공시: 최근 20일 희석성 이벤트 유무, 분기 실적 공시까지 남은 거래일(20일 넘으면 20)
- 뉴스 언급량은 키 발급 뒤에 붙인다

검증:

- 워크포워드. 학습은 2016년부터 확장 창, 시험은 2019년부터 한 해씩. 학습 끝과 시험 시작 사이에 20거래일을 비운다(정답 창이 겹치므로).
- 지표: `QLIKE = mean(y²/ŷ² − ln(y²/ŷ²) − 1)`, RMSE. QLIKE는 평균과 함께 중앙값(`qlike_med`)도 `gold/model_eval`에 남긴다. 예측이 0에 가까운 몇 행(거래가 거의 없는 종목의 `RV₂₀`)이 평균을 지배할 수 있어서다.
- 날짜별 횡단면 평균 손실의 차이 시계열에 Diebold-Mariano 검정(Newey-West, 시차 20).
- **채택 기준**: 시장별로 QLIKE 평균이 최선 기준선보다 낮고 DM 단측 p < 0.05. 통과하지 못하면 그 시장은 최선 기준선을 서비스에 쓴다. 지금 `train.py`의 기준선은 `rv20` 하나다. 평가(`gold/model_eval`의 `n`과 지표, 채택 판정)는 `RV₅·RV₂₀·RV₆₀`이 모두 0.01(연 1%) 이상인 시험 행만 두 방법 모두에서 본다. 거래가 거의 없는 종목의 RV≈1e-6 행은 손실 하나가 1e10 수준이라 그날 손실 차를 지배하고 DM 검정의 분산을 키운다(미국 `rv20`의 연 QLIKE 평균이 2021·2025·2026에 3만~80만, 2026-12-02 2단계 점검). `RV₂₀`이면 기준선이, `RV₅`·`RV₆₀`이면 HAR 예측이 0에 가까워진다. 더 올리지 않는 까닭은 단기채·머니마켓 ETF의 연 몇 % 변동성이 정상이어서다. 빠지는 행은 기준선이 가장 나쁜 행이라 판정은 HAR에 보수적이다. 학습은 이 행도 쓴다. QLIKE 평균은 시험 연도들(2019년~)의 그 행 전체 평균이고, DM 검정은 시험 기간 날짜별 `d_t = L_har − L_rv20`(횡단면 평균)에 Newey-West(Bartlett, 시차 20) 장기분산으로 `DM = mean(d) / sqrt(LRV/T)`, 단측 p = Φ(DM)이다(`d`가 모두 같으면 p = 1). 못 넘으면 지난 모델도 남기지 않고 `current.json`을 지워 `predict`가 `rv20`으로 낸다(2026-12-22 결정).
- 해석할 때 생존 편향(현재 상장 종목만)을 함께 적는다.
- 분위수 예측(LightGBM `objective='quantile'`, 10·50·90%)은 확장이다. 넣을 때는 분위수가 뒤집히지 않게 예측 뒤 정렬하고, 시장별·변동성 구간별 커버리지와 구간 폭을 기록한다. 점수는 그때도 중앙값으로 매긴다.

### 3.2 종목 위험 점수

| 갈래 | 원값 | 방향 |
| --- | --- | --- |
| 가격 변동 | 예측 변동성 `ŷ` | 높을수록 위험 |
| 하락 | 최근 252 유효 거래일 최대 낙폭 | 클수록 위험 |
| 유동성 | 최근 60거래일 평균 거래대금의 로그(`ln(1 + x)`. 거래대금 0도 값이 있어 가장 위험한 쪽이 된다) | 낮을수록 위험 |
| 재무 | 부채비율(부채 ÷ 자본) 백분위와 연속 영업적자 분기 수 백분위의 평균 | 높을수록 위험 |

- 희석성 공시(`dilution`)는 갈래 평균에 넣지 않고 총점에 더하는 페널티 항으로 넣는다. 대부분 종목이 0건이라 평균 갈래로 넣으면 0점에 몰려 총점이 아래로 쏠렸다. 건수는 `as_of`까지 최근 365일의 공시 수(`source_id` 기준)이고, 주식만 받는다(ETF·`insufficient`는 `s_event`를 비운다).

| 시장 | 0건 | 1건 | 2건 이상 |
| --- | --- | --- | --- |
| `kr` | 0 | 7.4 | 17.3 |
| `us` | 0 | 10.5 | 11.8 |

값은 `model/dilution`에서 검증해 정했다(`RESULT.md`): 같은 총점대 안에서 공시가 있던 종목의 이후 60거래일 최대 낙폭이 2017~2026년 모든 해에 더 컸고(국내 1.9~4.6%p, 미국 3.5~6.0%p), 네 갈래를 통제한 회귀에서도 유의했다. 페널티 = 그 낙폭 차이 ÷ 총점 1점당 낙폭(앞 기간 2017~2021), 뒤 기간에서 총점과 이후 낙폭의 순위 상관이 나빠지지 않음을 확인했다. `suspended`인 시점은 이후 낙폭을 관측할 수 없을 수 있어(거래정지가 이어지면 0으로 잡힌다) 표본에서 뺀다. 값을 바꾸면 같은 절차로 다시 정한다(`@2`에서 하락 창을 유효 거래일로 바꾸고 거래정지 시점을 표본에서 빼며 다시 정했다. `@1` 값은 kr 7.4·13.5, us 10.5·11.9. 국내 2건 이상이 오른 것은 정지 중이던 희석 공시 종목의 '이후 낙폭 0'이 표본에서 빠졌기 때문이다).

- 모든 원값은 `as_of`까지의 자료로만 만든다. 하락 창은 유효 거래일(거래량이 0보다 큰 날)로 센다. 행 기준이면 장기 정지 종목의 창이 같은 종가의 거래량 0 행으로 채워져 낙폭이 0이 된다. 유동성 창은 일봉 행 기준이고 거래량 0인 행도 센다(거래대금 0은 유동성이 없는 날이다).
- 순위 대상은 `batch_instrument`의 현재 유니버스로, 주식과 ETF(레버리지 포함)를 한 순위에 넣는다. 유니버스 밖 일봉은 쓰지 않는다. `as_of`에 거래량 있는 일봉이 없는 종목(거래정지, 그날 체결 없음)도 그날까지의 자료로 점수를 내고 `suspended`를 참으로 둔다.
- 갈래 점수 = 같은 시장(`kr` / `us`) 종목 중 백분위: `(최소 순위 − 1) ÷ (N − 1) × 100`. `N`은 그 갈래에 값이 있는 종목 수이고 `insufficient` 종목은 넣지 않는다. 같은 값은 같은 점수를 받는다. 값이 있는 종목이 하나뿐이면 0점.
- 예외: 연속 영업적자 분기 수는 동점에 평균 순위(`(최소 순위 + 최대 순위) ÷ 2`)를 쓴다. 흑자 기업이 모두 0분기로 동점이라 최소 순위면 0점에 몰려 재무 갈래가 아래로 쏠린다.
- 금융업(`sector = '금융'`)은 재무 갈래의 두 하위 지표 모두 금융업끼리의 백분위로 계산한다. 업종이 비어 있으면 비금융으로 본다. 자본이 0 이하면 부채비율 백분위를 100으로 두고, 그 종목은 다른 종목의 부채비율 `N`에 든다.
- 재무는 `period_end ≤ as_of`인 가장 최근 분기를 쓴다. 그 분기가 `as_of`보다 18개월 넘게 앞서거나 재무 자료가 없는 주식은 재무 갈래를 비운다. 두 하위 지표 중 하나만 있으면(미국 금융사는 영업이익이 대개 비어 있다) 있는 것으로 낸다. 연속 영업적자는 영업이익이 빈 분기에서 끊는다.
- 총점 = min(100, 네 갈래 중 값이 있는 갈래의 평균(균등 가중) + 희석성 공시 페널티). 없는 갈래는 빼고 나눈다. ETF는 재무 갈래가 없다(지어낼 근거가 없고, ETF의 위험은 가격 갈래에 드러난다). 예측 변동성이 아직 없으면 가격 변동 갈래를 비운다. `method = "pct4+dil@2"`(`@1`은 하락 창을 일봉 행으로 셌다).
- 등급: 0~20 매우 낮음, 20~40 낮음, 40~60 보통, 60~80 높음, 80~100 매우 높음. 경계값은 위 등급으로 올린다(20.0은 낮음).
- 표시 플래그: `new_listing`(거래일 252일 미만, 가용 기간으로 계산), `insufficient`(60일 미만, 점수 없음. 일봉이 하나도 없는 종목도 든다), `suspended`(`as_of`에 거래량 있는 일봉이 없음. 거래정지 외에 그날 체결이 없던 저유동 종목도 든다. 화면 문구는 3단계에서 정한다). 거래일은 3.1 피처와 같은 유효 거래일(종가가 있고 거래량이 0보다 큰 날)로 센다.
- 예비 후보는 모두 하락 갈래의 후보다. 가격 변동 갈래는 대칭인 변동성 그대로 둔다.

| 후보 | 계산 | 주의 |
| --- | --- | --- |
| MES | 최근 5년 중 시장 지수(국내 KOSPI, 미국 SPY) 수익률이 하위 5%였던 날의 종목 수익률 평균 | 상장 5년 미만은 표본이 적다(`new_listing`). 평소 베타와 꼬리 베타(`MES ÷ 시장 ES`)가 다른 종목이 적으면 베타와 같은 정보다 |
| 하락 비중 | 최근 252거래일 `RS⁻ ÷ RV` | 하방 반변동성 `σ⁻` 자체는 변동성과 거의 같아 점수에 쓰지 않고 모델 피처로만 쓴다 |
| 역사적 CVaR | 최근 252거래일 일수익률 하위 5%의 평균 | 종목 고유의 꼬리라 분산된 포트폴리오에서는 MES보다 의미가 작다 |

- 채택 절차(`model/`): ① 가격 변동 갈래와의 순위 상관이 0.8을 넘으면 탈락, ② 변동성을 통제한 뒤에도 "이후 60거래일 최대 낙폭"과 "이후 시장 급락일의 하락폭"을 더 설명하면 하락 갈래의 지표를 바꾼다. 갈래끼리도 순위 상관이 0.8을 넘으면 하나를 빼되, 빼서 총점과 이후 60거래일 최대 낙폭의 순위 상관이 떨어지면 둘 다 남기고 그 수치를 여기에 적는다.
- 갈래 간 상관(`model/branch_corr`, 2017-03 ~ 2026-09 분기 말 39개 시점, 과거 시점의 가격 변동은 그날 피처에 현재 HAR 계수를 넣은 예측): 미국은 가격 변동–하락 스피어만 상관이 평균 0.82(0.56~0.88)이고 39개 중 28개 시점, 2021년 2분기부터는 모든 시점이 0.8을 넘는다. 그래도 둘 다 남긴다. 2022~2026 분기 말 18개에서 총점과 이후 60거래일 최대 낙폭의 순위 상관이 네 갈래 0.68, 하락을 빼면 0.56, 가격 변동을 빼면 0.55로 떨어진다(`model/dilution` 표본). 두 갈래를 함께 두어 가격 정보가 총점의 절반이 되는 편이 이후 낙폭을 더 잘 설명한다. 이후 낙폭도 가격 지표라 가격 비중이 큰 총점에 유리한 잣대라는 점은 감안한다. 국내는 평균 0.47(최대 0.67)이고, 나머지 쌍은 두 시장 모두 절댓값 0.66 이하다.

### 3.3 가격 범위

$$
\text{범위} = P_0 \cdot \exp\!\left(\pm\, 1.645\,\hat\sigma\sqrt{20/252}\right)
$$

`P₀`는 최신 종가, `σ̂`는 예측 변동성. 기본 `method`는 `sym_normal`. 포트폴리오 평가액에도 같은 식을 `σ_p`로 적용한다. 검증은 과거 구간의 커버리지(목표 90%)로 하고 `gold/model_eval`에 함께 남긴다.

### 3.4 포트폴리오 예상 변동성 (Django, 요청마다 계산)

입력은 보유 목록(종목·수량, 현금 통화별 금액)이다. 종목 수 × 종목 수 공분산을 미리 저장하지 않고, 보유한 자산끼리만 요청 시점에 계산한다.

1. **원화 평가액과 비중**: 미국 자산과 달러 현금은 미국 기준일(`as_of.us`, 미국 종가의 날짜) 이하 가장 최근 `usdkrw`로 환산한다. 미국 예측이 아직 없으면 가장 최근 `usdkrw`. 아래 2·4번의 원/달러 수익률과 변동성도 같은 날까지의 환율로 계산한다. `w_i = 평가액_i ÷ 합계`.
2. **원화 주간 수익률**: 최근 156주의 주간(금요일 종가 기준) 로그수익률. 미국 자산은 달러 수익률에 원/달러 수익률을 더한다. 달러 현금의 수익률은 원/달러 수익률이다. 원화 현금은 계산에서 빼고 변동성 0으로 둔다. 주간 수익률을 쓰는 이유는 두 시장의 장 마감 시각이 달라 일별 상관이 낮게 나오기 때문이다.
3. **상관 행렬 `R`**: 위 수익률의 표본 상관을 Ledoit-Wolf로 축소한다(`sklearn.covariance.LedoitWolf`). 이력이 52주 미만인 자산은 다른 자산과의 상관을 같은 시장 평균 상관(초기값 0.3)으로 채운다.
4. **자산 변동성 `σ_i`**(연환산): 주식·ETF는 `batch_vol_forecast`의 `ŷ_i`. 미국 자산은 `ŷ_i × (원화 주간 수익률 표준편차 ÷ 달러 주간 수익률 표준편차)`로 환율 변동을 얹는다. 달러 현금은 원/달러 60일 실현 변동성. 예측값이 없는 자산은 같은 시장 예측 변동성의 75백분위를 쓰고 응답에 `fallback: true`를 넣는다.
5. **공분산** `Σ = D R D`, `D = diag(σ)`.
6. 지표:

$$
\sigma_p = \sqrt{w^\top \Sigma w},\qquad
RC_i = \frac{w_i(\Sigma w)_i}{\sigma_p},\qquad
\text{위험 기여 비율}_i = \frac{RC_i}{\sigma_p}
$$

   - 예상 월 손실(원) = `1.645 × σ_p × √(20/252) × 평가액`(`monthly_loss_krw`)
   - 손실이 난 달의 평균 손실(원) = `√(2/π) × σ_p × √(20/252) × 평가액`(`monthly_avg_loss_krw`). 주 화면의 큰 숫자다. 95% 값은 평소 체감보다 커서 작은 글자로 옮겼다(사용자 피드백 2026-12-23). 기대수익률을 0으로 두므로 전체 달의 평균·중앙값은 0이라 손실이 난 달로 한정한다
   - 실효 종목 수 = `1 ÷ Σ w_i²`, 실효 군집 수 = 군집 비중으로 같은 식, 분산 효과 = `1 − σ_p ÷ Σ w_i σ_i`
   - 예상 월 손실의 비교 후보(`method: hist_std`): 1.645 대신, 현재 비중으로 다시 만든 과거 포트폴리오 수익률을 예측 변동성으로 나눈 값의 5% 분위수를 쓴다. `model/`에서 실제 초과율(손실이 예상값을 넘은 달의 비율)이 5%에 더 가까운 쪽을 쓴다. 기본은 정규 가정이다
   - 트리맵 색 값 = `위험 기여 비율_i ÷ w_i`
   - 군집 위험 기여 비율 = 같은 묶음에 속한 자산의 위험 기여 비율 합(3.5)

주간 수익률 배열은 `(market, symbol, as_of)`를 키로 Django 캐시에 넣는다. 목표 응답 시간은 자산 30개에서 300ms 이내.

### 3.5 편상관 군집과 큐레이션

**군집** (`cluster.py`, 월 1회, 국내·미국 합동. 자주 다시 나누면 묶음 이름이 계속 바뀐다. 설계 `docs/superpowers/specs/2026-12-04-joint-cluster-design.md`)

1. 대상과 창: 기준일 `as_of`는 두 시장 모두 일봉이 있는 마지막 금요일이고 두 시장이 같은 값을 쓴다. `as_of`까지 105주(월~금)의 주말 종가(그 주 마지막 거래일, 거래량·종가가 0보다 큰 날)로 주간 로그수익률 104개를 만든다. 직전 주에 거래가 없으면 그 주 수익률은 비운다(여러 주치가 한 주로 들어가지 않게). 대상은 두 시장 보통주(ETF 제외) 중 수익률이 83주(80%) 이상인 종목이다. 미국은 업종 코드(SIC)가 빈 종목도 뺀다: SEC가 SIC를 주지 않는 투자회사(폐쇄형 펀드·BDC, 2026-12 기준 380종목)라 업종 lift를 낼 수 없고 채권·대출 바구니라 주식 군집에 잡음이 된다. 기준일은 두 시장 마지막 데이터 날짜 중 이른 쪽 이하의 가장 최근 금요일이라, 금요일이 휴장인 주는 그 주를 건너뛰고 앞 주 금요일이 된다(월 1회라 한 주 차이는 무시한다). 국내 원주가 있는 미국 상장주(ADR, 참조표 `pipelines/collect/adr_kr.csv`)는 원주와 서로를 끌어당겨 가짜 '시장을 넘는 군집'을 만들어 뺀다. 참조표가 비면 제외가 조용히 꺼지므로 배치를 멈춘다(업종 묶음을 쓴다).
2. 잔차: 시장마다 대상 종목 수익률을 비중 ∝ √(`as_of` 시가총액)으로 가중평균한 시장 수익률에 회귀한다(그 주에 수익률이 없는 종목은 빼고 남은 비중으로 나누고, 시가총액을 모르는 종목은 비중 0). 비중은 창 안에서 고정한다(미국 과거 시가총액 오류를 피한다). 계수는 그 종목이 수익률을 가진 주로 추정하고, 빈 주의 잔차는 0이다.
3. 후보 군집: 두 시장 잔차를 한 행렬로 모아 상관 `ρ`를 구하고 t 검정(자유도 `104 − 3`, 5%)에서 유의하지 않은 계수는 0으로 둔다. 거리 `√(2(1 − ρ))`로 Ward 군집을 55개로 자른다. 응집도(0으로 바꾸기 전 상관의 평균)가 0.1 미만이고 20종목 이상인 군집은 그 종목만으로 `max(2, round(크기 / 40))`개로 다시 나누고, 2번까지 되풀이한다.
4. 의미 검사(의미 우선): 2종목 이상 군집마다 둘 중 하나를 넘으면 남기고, 못 넘은 군집은 해체한다. 업종형은 세부 업종 lift ≥ 4이고 응집도 ≥ 0.2, 테마형은 응집도 ≥ 0.18이고 대형주(자기 시장 원화 시가총액 상위 300위) 3종목 이상이다. lift는 같은 시장 안 두 종목이 세부 업종(국내 KSIC·미국 SIC 앞 3자리)을 공유하는 비율 ÷ 대상 전체의 그 비율이고 두 시장 쌍을 합쳐 센다. 세부 업종이 없는 종목이 절반을 넘는 군집은 테마형 기준만 본다. 남는 군집이 하나도 없으면 배치를 실패시킨다(빈 채로 적재하면 Django가 지난 군집을 최신으로 읽는다). 남은 군집의 종목이 핵심 소속(`core`)이다. 2026-12-01 `cluster@1`(시장별 일간)은 의미 없는 잡음 군집이 이름에 대형주를 달고 나왔다. 2026-11-27 사람 판정(잡음 군집 33개, 의미 군집 46개)에 대해 기준값 243칸 격자를 돌려(`model/cluster_eval/calibrate.py`) 잡음 통과 9%, 의미 보존 76%인 칸을 골랐다. 시작값(3, 0.15, 0.2, 2, 200)은 잡음 통과 15%였다. 잡음 통과 5% 이하와 보존 85% 이상을 함께 넘는 칸은 없었다(잡음 5% 이하에서 보존은 최대 67%, 보존 최대 83%에서 잡음 18%). 목표에 못 미친 채로 이 칸을 채택한다. 사람 판정을 LLM 판정으로 넓혀 다시 맞추는 일은 API 키가 생기면 한다.
5. 약한 소속·중심 종목·상위 군집: 핵심 소속이 아닌 대상 종목은 남은 군집마다 핵심 종목과의 평균 상관(원래 `ρ`)이 가장 높은 군집에, 그 값이 0.15 이상이면 약한 소속(`weak`)으로 붙인다. 군집의 업종은 핵심 종목의 원화 시가총액(ECOS `usdkrw`의 `as_of` 이하 마지막 값) 합이 가장 큰 업종이다(종목 수로 세면 국내 '산업재'처럼 넓은 업종이 자주 이겨, 2026-12-04에 하위 49개 중 16개가 중심 종목 업종과 어긋났다. 시가총액을 하나도 모르면 종목 수로 센다). 중심 종목(`hub`)은 그 업종 핵심 종목 중 원화 시가총액 상위 5개 가운데 다른 핵심 종목(군집 전체)과 평균 상관이 가장 높은 종목이다(같으면 시가총액, 종목 코드 순. 업종이 모두 없으면 전체 핵심 종목에서 고른다). 중심 종목은 매달 새로 고르고 직전 중심 종목을 유지하는 규칙을 두지 않는다(2026-12-04 결정: 월간 검증에서 번호를 물려받은 군집의 63%가 중심 종목이 바뀌어 이름도 함께 바뀌지만, 그달 군집을 가장 잘 대표하는 종목을 보여 주는 쪽을 택했다). 하위 군집끼리 `1 − (핵심 종목 쌍 평균 상관)` 거리로 Ward 연결 군집을 20개로 잘라 상위 군집을 만든다(2018~2026 108개월 검증에서 평균 연결 12개는 가장 큰 상위 군집이 30%를 넘은 달이 62개월, 최고 58%였고 Ward 20개는 0개월, 최고 30%였다. 대신 하위 하나뿐인 상위가 월 평균 4.4개다). 하위 군집은 상위 하나에 통째로 속하고, 상위 중심 종목은 하위 중심 종목 중 시가총액이 가장 큰 종목이다. ID는 하위 `"g-{번호}"`, 상위 `"gp-{번호}"`이고 시장 구분이 없다. 하위 이름은 `"{업종} · {중심 종목}, {같은 업종 핵심 종목 중 나머지 원화 시가총액 상위 2개}"`이고(업종이 없으면 종목 이름만), 종목 이름에서 증권 종류·ADR·법인 꼬리를 떼며(미국 종목은 영문 짧은 이름, 2026-12-14 결정) 100자에서 자른다. 상위 이름은 종목명 없이 성격으로 짓는다(종목명을 넣으면 '금융 · Coca-Cola'처럼 업종과 어긋났다. 2026-12-14 결정): `"{변동성} {시장} {업종1[/업종2]} {규모}"`. 변동성은 상위 핵심 종목의 104주 연환산 변동성 중앙값이 대상 전체 종목 변동성의 2/3 분위보다 크면 `고변동`, 1/3 분위보다 작으면 `저변동`(묶음끼리가 아니라 대상 전체와 비교한다). 시장은 핵심 종목의 80% 이상이 한 시장이면 `국내`·`미국`. 업종은 하위와 같은 시가총액 합 기준 1위와 절반 이상인 2위이고, 업종 이름에 `·`가 있어 `/`로 잇는다. 규모는 대형주(4번의 자기 시장 상위 300위) 비율이 50% 이상이면 `대형주`, 10% 이하면 `중소형주`. 빈 말은 빼고, 모두 비면 `여러 업종`이다. 이름이 겹치면 업종을 3개까지 붙이고, 그래도 겹치면 상위 번호 순으로 ` 1`, ` 2`를 붙인다(100자 안). 최상위(스타일) 묶음: 상위 군집끼리 같은 거리(`1 − 핵심 종목 쌍 평균 상관`)로 Ward 연결 군집을 4개(`K_STYLE`)로 잘라 지도의 첫 화면에 쓴다(고정 업종표로 상위를 나누면 2026-12-04에 15·3·2·0개로 쏠렸다). 이름은 `"{변동성} {시장} {업종1[/업종2]}"`이고 변동성·시장 말은 상위 이름과 같은 규칙이다. 업종은 그 묶음 핵심 종목의 원화 시가총액 비율이 핵심 종목 전체 비율의 1.2배(`STYLE_LIFT`) 이상이고 묶음 안에서 5%(`STYLE_SHARE`) 이상인 것을 쏠림(`비율 × ln(비율 ÷ 전체 비율)`) 순으로 2개까지 쓴다(없으면 비율 1위 하나). 겹치면 상위 이름처럼 업종을 3개까지 붙이고 그래도 겹치면 번호를 붙인다. 2026-12-14에는 업종을 `성장·기술`·`경기 민감`·`경기 방어`·`금리 민감` 4종 고정표로 바꿔 불렀으나, 금융이 61%인 묶음도 `경기 민감`으로만 보여 무엇이 든 묶음인지 알 수 없어 실제 구성으로 바꿨다(사용자 요청 2026-12-23). 4개는 3개와 비교해 골랐다: 3개면 상위 20개 중 13개가 한 묶음(경기 민감 58%·성장 36%)에 몰렸다. 가치·배당·고성장은 쓰지 않는다(배당 데이터가 없고 가치·성장은 판정 문구로 읽힌다). ID는 `"gs-{번호}"`이고 크기 순으로 매기며 물려받지 않는다(화면 표시용이고 다른 계산이 ID를 쓰지 않는다). 트리 노드(`kind = style`)로만 남고 상위 노드의 `parent_id`가 그 ID다. 소속표(`batch_cluster`)에는 넣지 않는다. 소속 종목마다 그 묶음을 얼마나 대표하는지(`fit`)를 남긴다: 핵심 종목은 같은 군집 다른 핵심 종목과의 평균 상관(중심 종목을 고르는 값), 약한 소속은 그 군집 핵심 종목과의 평균 상관(붙을 때 잰 값), ETF는 배정 때 잰 평균 상관이다. 군집 탐색 화면(5.2 `/clusters`)을 위해 소속 종목마다 원화 시가총액(`cap_krw`, ETF는 비움)도 남기고, 하위 군집마다 두 가지를 더 남긴다: `links`는 원화 시가총액 상위 20개 핵심 종목 사이에서 종목마다 잔차 상관이 가장 큰 상대 2개 중 0.3 이상인 쌍(0.3은 핵심 종목 평균 대표성 0.32쯤이라 군집 안에서도 유난히 같이 움직이는 쌍만 남는다), `near`는 핵심 종목 평균 상관(상위 군집 거리와 같은 값)이 0보다 큰 다른 하위 군집 최대 5개다.
   - ETF 배정: 트리를 다 만든 뒤 업종·테마 주식 ETF(`is_etf`이고 `asset_class = equity`이고 분류표 `broad`가 참이 아닌 ETF, 수익률 83주 이상)를 붙인다. ETF 잔차는 같은 창의 주간 수익률을 그 시장 대상 주식의 √시가총액 가중 시장 수익률(2번)에 회귀해 만든다. 남은 하위 군집마다 핵심 소속(`hub`·`core`)과의 평균 상관이 가장 높은 군집에, 그 값이 0.25(`MIN_ETF_CORR`) 이상이면 `role = "etf"`로 붙인다. 상관이 음수인 군집에는 붙이지 않는다(인버스 ETF는 군집과 반대로 움직이는 헤지라 집중 위험이 아니다). 시장 전체 지수 ETF(`broad`)는 시장을 뺀 잔차가 작아 어느 군집에 붙든 근거가 약해 붙이지 않는다. 붙은 ETF는 번호 물려받기(8번)·중심 종목·이름·상위 군집·`gold/cluster_eval` 통계·후보에 넣지 않고 묶음 계산(3.6, 4.3)에만 쓴다(2026-12-08 결정). 하한은 약한 소속 하한과 같은 0.15로 시작했으나, 2026-12-04 군집에서 XLY(경기소비재)가 소재·화학 군집에 0.24로 붙어 그것만 빠지는 0.25로 올렸다(나머지 22개는 0.27 이상, XLC는 0.14로 원래 미달). 국내 반도체 ETF는 반도체 장비주 군집(업종 다수결 이름은 산업재)에 붙고, 삼성전자·SK하이닉스는 미국 반도체 군집의 약한 소속이라 같은 군집이 아니다.
6. 군집에 들지 못한 주식은 업종을, 군집에 붙지 않은 ETF와 현금은 `asset_class`를 묶음으로 쓴다. 단 시장 전체 지수 ETF(3.6 한도 문단의 목록)는 `asset-index` 묶음이다. 업종도 없는 주식은 종목 하나가 한 묶음(`"{market}-solo-{종목코드}"`, 이름은 종목명)이다: 업종 없는 종목끼리 묶으면 상관없는 종목이 집중 위험으로 잡힌다. 이 대체 묶음은 배치가 아니라 Django가 요청 때 붙이고 `method`에 `sector_fallback`을 붙인다(4.3). 트리 노드에는 같은 ID(`"{market}-sector-{업종}"`)의 업종 가지로 남긴다.
7. 비교 실험(`model/cluster_eval`): 무작위·업종 분산·군집 분산 포트폴리오의 사후 변동성·낙폭·급락일 동반 하락을 시장마다 비교한다. 2026-12-04 `cluster@1`(시장별 일간, 2018-01~2026-11, 107개월, 10종목) 실행에서는 두 시장 모두 군집 분산이 업종 분산보다 낫지 않았다(국내 변동성 +1.40%p·분산 비율 같음, 미국 −0.29%p였지만 고른 종목이 덜 위험해서였고 분산 비율은 더 높음. `model/cluster_eval/RESULT.md`). 그래도 묶음 기준을 업종으로 바꾸지 않는다(설계 판단: 군집은 업종이 놓치는 동조 위험을 보여 주는 것이 목적이고, 그 실행의 군집에는 의미 없는 잡음 군집이 섞여 있어 의미 검사를 더한 `cluster@2`로 바꿨다). 실험은 설정 값을 고르는 근거이고 서비스와 같은 함수(`cluster_tree.py`)를 쓴다. 실험에서는 미국 과거 시가총액 대신 창 평균 거래대금을 쓴다. `cluster@2` 월간 검증(2018-01~2026-11, 108개월)에서는 하위 ARI 국내 0.84·미국 0.75, 대형주 100위 중 군집에 든 비율 0.82, 가장 큰 하위 군집 8.6%, 가장 큰 상위 군집 29.9%, 시장을 넘는 군집 최소 3개로 설계 5.7의 목표를 모두 넘었다. 분산 효과는 여전히 업종보다 낫지 않았다(10종목 변동성 국내 +1.84%p, 미국 +3.53%p, 대부분 고변동 종목을 더 담는 구성 효과). 중심 종목은 달마다 63%가 바뀐다. 분산 효과가 업종보다 낫지 않으므로 화면은 군집 한도를 분산 효과가 아니라 '같이 움직이는 종목 묶음에 비중이 몰림'으로 설명한다(5장 6번).
8. 안정성: 번호는 직전 `cluster@2`(as_of가 더 이른 가장 최근 것)에서 핵심 소속 종목의 겹침으로 물려받는다(겹친 수가 큰 짝부터, 짝이 없으면 쓰지 않은 가장 작은 번호). 약한 소속은 경계에서 흔들려 넣지 않는다. 하위·상위 군집 각각의 일치도(Adjusted Rand Index, 두 실행에 모두 핵심 소속인 종목)를 `gold/cluster_eval`(`as_of=…/market=all`, 한 실행 한 행)에 덮는 비율·통과·해체·재분할 수·시장을 넘는 군집 수와 함께 남긴다. `cluster@1`에서 넘어가는 첫 달은 물려받지 않는다.

**후보** (`cluster_candidates.py`): 두 시장을 함께 읽어 군집마다 핵심 소속 종목 중 거래대금 백분위 50 이상인 종목을 모두 저장하고, `rank`는 위험 점수 낮은 순이다. 큐레이션이 시가총액으로 다시 줄 세우므로 자르지 않는다(위험 점수 낮은 10개만 담으면 위험이 낮은 방어주 쪽에서만 고르게 된다. 설계 2026-12-04 6.3 거르기 1번). 거래대금 백분위는 위험 점수의 유동성 갈래로 대신한다(`s_liquidity ≤ 50`, 3.2의 60일 평균 거래대금 백분위를 뒤집은 값). 총점이 빈 종목과 `suspended` 종목(정지 전 거래대금으로 조건을 통과해도 지금 담을 수 없다)은 빼고, 같은 점수는 종목 코드 순이고 시장을 가리지 않는다(위험 점수가 시장마다 백분위라 비교할 수 있다고 본다). 쓸 때는 종목의 시장대로 나눈다.

**큐레이션** (Django, 요청 시. 거르기는 설계 `docs/superpowers/specs/2026-12-04-recommendation-score-design.md` 6.3, 고르기와 카드 묶음은 설계 `docs/superpowers/specs/2026-12-15-curation-leader-ivol-design.md` 4.1·4.2)

거르기
1. 보유 위험 기여가 군집 한도(3.6)의 절반 이상인 하위 군집(`g-`)의 후보는 뺀다. 보유 종목은 빼지 않고 2·3번 거르기와 관계없이 대표를 정할 때만 넣어 본다(5번). 후보 표(`batch_cluster_candidate`: 핵심 소속, 거래대금, 거래정지 조건)에 없는 보유 종목도 같은 기준일의 군집 행에서 읽어 넣는다. 그보다 작게 걸친 하위 군집은 빼지 않는다(1주만 있어도 그 군집의 후보가 모두 막힌다). 상위 군집(`gp-`) 전체는 빼지 않는다.
2. `suspended`·`insufficient` 종목, 위험 점수 총점이나 추천 점수 총점(3.9)이 없는 종목은 뺀다. 상황 키에 `ma_breakdown`(3.9)이 있는 종목도 뺀다(하락 전환 문구는 보유 종목용이라 추천 카드의 근거가 될 수 없다).
3. 추천용 위험 점수 `0.25·s_drawdown + 0.25·s_liquidity + 0.5·s_financial + s_event`(100에서 자름)가 투자성향 상한(3.6, 60/70/80)을 넘으면 뺀다. 가격 변동(`s_vol`)은 `σ_p`에 이미 들어 있어 넣지 않는다. 값이 없는 갈래는 3.2 총점처럼 남은 갈래 비중으로 나누고, 세 갈래가 모두 비면 뺀다.

고르기
4. 가지는 스타일 묶음(`gs-`, 3.5의 5번 군집 트리 맨 위 4개)이고, 후보의 상위 군집이 속한 스타일을 `ClusterMeta`에서 찾는다. 스타일 행이 없는 기준일(옛 군집 자료)은 상위 군집을 가지로 본다. 칸은 (시장, 가지)다.
5. 칸마다 남은 후보를 원화 시가총액(`Cluster.cap_krw`) 내림차순 → 종목 코드로 줄 세운다. 시가총액이 없는 후보는 빠진다. 칸의 1등(대표)이 보유 종목이면 그 칸은 카드를 내지 않는다(빼고 2등을 올리면 점검마다 2등, 3등이 차례로 나온다. 보유 대표가 2·3번에 걸린 날, 다음 군집 계산에서 약한 소속이 되어 후보 표에서 빠진 날도 같다). 아니면 보유하지 않은 앞 3개가 그 칸의 후보다. 시장마다 대표가 큰 4칸만 쓰고, 국내 1칸, 미국 1칸, 국내 2칸 순으로 번갈아 줄 세운다(같은 요청은 같은 카드). 추천 점수는 순서에 쓰지 않고 2번의 `ma_breakdown` 거르기와 카드 표시에만 쓴다(설계 4.4).
6. 그 순서대로 칸마다 처음 담기는 후보 하나를 카드로 하고, 8장이 차면 멈춘다. 수량이 0주이거나 기준선을 못 지키는 후보는 같은 칸의 다음 후보를 본다. 줄 선 후보는 많아야 24개(2시장 × 4칸 × 3개)라 시세·수익률을 처음 부를 때 한 번에 읽는다. 시세가 없는 후보와, 환율이 없을 때의 미국 후보는 건너뛴다.

수량 (카드마다 '이 종목만 넣었을 때')
7. 돈은 원화 현금에서 먼저 쓰고 모자란 몫은 새로 넣는 돈으로 본다. 비중 `w`가 되는 금액은 `w × 합계 ≤ 원화 현금`이면 `w × 합계`, 아니면 `w × (합계 − 원화 현금) ÷ (1 − w)`다.
8. 목표는 3.6의 계산값(시장 몫 × 지수 예측 변동성 × 성향 배수)이다. `σ_before ≤ 목표 × 0.95`이면 3.6 기준선(넣은 뒤 `σ_p ≤ 목표 × 0.95`, 군집 위험 기여 ≤ 군집 한도, 넣은 뒤 행이 5개 이상이면 자산 위험 기여 ≤ 자산 한도)을 지키는 최대 비중을 카드 상한(3.6) 안에서 이분 탐색으로 찾는다. 넣기 전부터 한도를 넘은 자산·군집은 넣은 뒤 그 값이 커지지 않으면 통과로 본다(아니면 집중 경고가 있는 포트폴리오에 카드가 하나도 안 나온다). 넣은 뒤 위험 자산 묶음(현금 묶음 제외, 후보 포함)이 2개 이하면 어느 묶음이든 위험의 절반 가까이를 차지해 군집·자산 한도를 지킬 수 없으므로 `σ_p` 기준선만 본다(원화 현금만 있다가 작은 종목 하나를 더 넣은 포트폴리오에서 카드가 끊기던 것을 막는다).
9. `σ_before > 목표 × 0.95`(`over_target`)이면 카드 상한 안에서 `σ_p`를 가장 낮추는 비중을 쓰고(원화 현금을 다 쓰는 비중에서 `σ_p`가 꺾이므로 그 앞뒤를 따로 찾는다), 넣은 뒤 `σ_p`가 `σ_before`보다 0.1%p 이상 낮아지는 카드만 남긴다(화면이 예상 변동성을 소수 첫째 자리로 써서 그보다 작게 줄면 '38.3% → 38.3%'로 보인다). 0.95를 판정선으로 둔 것은 0.95~1.0배 사이 포트폴리오에서 기준선 탐색이 거의 모두 0주가 되기 때문이다.
10. 주식 수 = 내림(금액 ÷ 원화 환산 종가). 그 수량으로 다시 계산해 기준선을 넘으면(군집·자산 위험 기여는 비중에 단조가 아니다) 그 후보는 뺀다. 카드의 `sigma_after`는 그 수량 기준이다.

응답에는 후보 종목, 묶음·가지, 위험 점수, 추천 점수(4.3), 수량과 금액, `sigma_before`·`sigma_after`를 넣는다(4.3). 근거 문장은 `situations`로 프론트가 `rationale.js`에서 찾는다(5.5).

**조정안 안의 카드 묶음**(3.6 1단계, `views._bundle_cards`·`curation.split`·`curation.bundle_card`): 같은 후보·같은 고르기(4~6번)로 최대 8장을 고르되, 수량 규칙이 다르다. 총액을 고정하고 돈은 원화 현금에서만 쓴다(새 돈 없음). 변동성 목표 제약은 없다(4단계에서 경고만 한다).
- 고르기는 카드를 넣기 전 장부에서 그 후보 하나를 담을 수 있는지(`bundle_card`)와, 앞 칸 카드의 한 주 값을 떼고 남은 채울 금액으로 한 주를 살 수 있는지로 본다. 못 사면 같은 칸의 다음 후보를 본다. 그래서 금액 나누기에서 고른 카드는 모두 한 주 이상을 받는다(그 뒤 누적 한도에 걸려 빠지는 카드는 아래 단락대로다).
- 금액 나누기(`erc_weights`·`split`): 채울 금액 `F`를 카드끼리 위험 기여 `w_i (Σw)_i`가 같아지는 비중(ERC)으로 나눈다. Σ는 카드의 예측 변동성(연율)과 카드끼리 주간 원화 수익률 상관(3.4와 같은 읽기)으로 만들고, Spinu(2013)의 `min ½xᵀΣx − (1/n)Σ ln x_i`를 풀어 합 1로 맞춘다. 카드가 한 장이거나 Σ가 양정치가 아니거나 풀리지 않으면 예측 변동성의 역수에 비례한다(두 장이면 ERC와 역수 비중은 같다). 1/σ는 상관을 보지 않아 서로 닮은 카드에 위험이 몰린다(JMC-93 2차 실험 V2, `model/multifactor_erc/RESULT.md` 6.1). 카드 한 장의 목표는 카드 상한 × 총액을 넘지 않고, 상한에 걸린 몫은 나머지 카드에 다시 나눈다. 살 수 있으면 카드마다 한 주를 먼저 주고(몫보다 비싼 대표도 담긴다), 한 주 값이 비싼 카드부터 목표까지 내림한 정수 주를 더한다(반올림하면 앞 카드가 목표보다 올려 잡아 뒤 카드의 한 주 값을 써 버린다). 남은 돈은 살 수 있는 카드 중 목표에 가장 모자란 카드에 한 주씩 더한다.
- 사용자가 `cards`로 고른 경우는 다시 고르지 않는다. 한 주씩 다 살 돈이 없으면 0주가 된 카드는 빠진다.
- 그 수량을 고른 순서대로 담으며 군집·자산 한도를 앞서 담은 카드를 넣은 상태에서 누적으로 검사한다(8번의 '넣기 전부터 넘은 한도'·'위험 묶음 2개 이하' 규칙은 같다). 한도에 걸려 덜 담긴 금액은 카드끼리 다시 나누지 않는다.
- 담은 카드만큼 채울 금액이 줄고, 남은 금액은 가진 주식을 같은 비율로 늘려 채운다.

### 3.6 투자성향 기준선과 조정안

설계 `docs/superpowers/specs/2026-12-08-profile-template-design.md`(4.1~4.4).

| 투자성향 | 템플릿(주식/채권/현금) | 변동성 배수(국내, 미국은 × 1.25) | 국내 목표 상한 | 자산 위험 기여 한도 | 군집 위험 기여 한도 | 종목 위험 점수 상한 | 카드 상한 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 안정형 | 30 / 50 / 20 | 0.6 | 15% | 20% | 40% | 60 | 10% |
| 중립형 | 55 / 30 / 15 | 1.0 | 25% | 30% | 50% | 70 | 15% |
| 공격형 | 75 / 15 / 10 | 1.3 | 35% | 40% | 60% | 80 | 20% |

모두 초기값이고 `backend/risk/profiles.py`의 상수 한 곳에 둔다. 자산이 5개 미만이면 자산 한도 경고는 내지 않는다(한도를 지킬 수 없으므로). **시장 전체 지수 ETF**(`etf_category.csv`의 `broad`가 참이고 레버리지·인버스가 아닌 12개: 국내 `069500`·`229200`·`360750`·`133690`, 미국 `SPY`·`QQQ`·`IWM`·`EWY`·`VOO`·`VTI`·`EFA`·`EEM`, `profiles.BROAD_INDEX`)는 대체 묶음 `asset-index`이고 자산 한도·군집 한도 판정에서 뺀다. 시장 전체에 나눠 담아 그 자체가 분산이기 때문이다. σ_p, 위험 기여 표시, 자산군 비율, 목표 변동성 경고에는 그대로 넣는다. 레버리지(σ가 지수의 몇 배)와 인버스(하락에 거는 상품)는 이 근거가 맞지 않아 한도를 그대로 본다. 운영 백엔드에는 분류표가 없어 상수로 두고, 분류표와 같은지 테스트로 맞춘다. evaluate 경고, 조정안 2단계, 카드 한도 검사가 같은 판정(`calc.limit_view`)을 쓴다. 조정안은 응답 행 수로 세어, 붙인 카드·기준 채권 ETF·새 원화 현금 행까지 5개가 되면 자산 한도도 본다(그 행으로 evaluate를 부를 때와 같게). 큐레이션(3.5)도 같은 기준선(목표 × 0.95, 군집·자산 한도)으로 수량을 정하고, 카드 한 장의 비중은 카드 상한을 넘지 않는다.

**기준 비율**: 3자산군(3.7) 비율이다. 사용자가 '내 정보'에서 저장한 비율(세 값 0~100 정수, 합 100)이 있고 요청 성향이 저장 성향과 같으면 그것을, 아니면 성향 템플릿을 쓴다. 성향을 바꾸면 저장 비율은 지워진다.

**적용 비율**(시장 심리 지수로 움직이기, 설계 4.2): `F_m`은 시장 m의 3.10 `score_5d`이고, 시장 몫은 가진 주식·채권의 시장별 평가액 비율(없으면 반반)이다. 지수가 없거나 그 시장 최신 추천 `as_of`보다 10일 넘게 늦은 시장은 Δ = 0이다. 응답 `sentiment.score`는 `F_m`을 시장 몫으로 가중 평균한 값(없는 시장은 50)이다.

```
Δ_m = −(F_m − 50) / 50 × 10%p
Δ_kr = min(Δ_kr, 0)                        # 국내는 탐욕 쪽만
Δ_us = Δ_us × min(1, 평소σ ÷ 현재σ)          # 현재σ = SPY 20일 실현 σ, 평소σ = 직전 252거래일 20일 σ 중앙값
주식 적용 = clamp(주식 기준 + Σ_m 시장 몫_m × Δ_m, 0, 1)
```

SPY 이력이 모자라면 미국 Δ를 누르지 않는다. 평소·현재σ는 미국 몫이 있고 미국 지수가 있을 때만 읽고 하루 캐시한다.

움직인 몫은 현금이 받는다. 현금이 0 아래로 가면 남은 몫은 채권에서 가져온다(탐욕이면 주식을 줄이고, 공포면 늘린다).

**목표 변동성** = `√(a² + b² + 2ρab)`. `a = 국내 몫 × min(지수σ_kr × 배수, 국내 목표 상한)`(위기 때 국내 지수 σ가 치솟아 목표가 함께 오르면 경고가 꺼지므로), `b = 미국 몫 × 지수σ_us × 배수 × 1.25`, `ρ` = 두 지수의 주간 원화 수익률 상관(보유 자산과 같은 156주, 겹친 주가 52주 미만이면 1). 한 시장만 가지면 그 시장 항 하나다. σ_p에는 시장 사이 분산 효과가 있으니 목표도 두 지수를 섞은 포트폴리오의 σ로 맞춘다(설계 4.3, 근거 `docs/superpowers/specs/2026-12-08-mixed-portfolio-warning-study.md`). 지수는 국내 KODEX 200(`kr/069500`), 미국 SPY(`us/SPY`)의 그날 예측 변동성이고 보유 자산과 같은 읽기(3.4의 4번, 미국은 원화 기준)다. 몫이 0인 시장의 지수는 읽지 않는다. 지수 ETF가 없거나 읽을 수 없으면 503이다. 배수 근거: 2017~2026년 매월 말 무작위 포트폴리오 4,760개 시뮬레이션에서 배수 0.6 / 1.0 / 1.3이면 국내 경고 비율 15 / 24 / 약 28%, 같은 배수로 미국은 43 / 48 / 약 53%라 미국 배수를 1.25배 키웠다(설계 4.3).

**경고**: `σ_p > 목표`, 자산의 위험 기여 비율 > 자산 한도, 군집 위험 기여 비율 > 군집 한도, 자산군 비율이 적용 비율에서 5%p 넘게 벗어남(`allocation_off`, 정확히 5%p는 허용 폭 안).

**조정안**은 언제든 부를 수 있고 아래 네 단계다. 바꿀 것도 경고도 없으면 `nothing_to_do: true`다.

1. **비율 맞추기**: 총액 고정. 차이가 ±5%p 안인 자산군은 건드리지 않는다. 단 현금이 5%p 넘게 모자라면 주식·채권 중 적용 비율을 넘는 쪽을 폭 안이어도 적용 비율까지 덜어 현금을 채운다(아니면 조정안이 현금 `allocation_off`를 풀지 못한다).
   - 넘치는 주식은 덜어 원화 현금으로 옮긴다. 마지막 `from_proposal` 스냅숏이 있으면 그 날짜 종가(미국은 그날 환율)로 낸 주식 자산군 안 비중을 직전 비중으로 보고, 지금 비중이 직전보다 커진 종목부터(커진 폭 큰 순) `직전 비중 × (덜기 전 주식 합 − 덜 금액)`까지 되돌린다. 남은 덜 금액은 주식 전체(스냅숏 뒤에 산 종목 포함)에서 평가액 비례로 던다. 스냅숏이 없으면 양의 위험 기여에 비례해 덜고, 종목 평가액을 넘는 몫은 남은 종목에 같은 방식으로 다시 나눈다(위험 기여가 모두 0이면 평가액 비례).
   - 넘치는 채권은 평가액 비례로 던다. 현금은 덜지 않는다.
   - 쓸 돈 = 판 돈 + `min(원화 현금, max(0, 현금군 − 적용 현금 비율 × 총액))`(현금군은 판 돈을 더하기 전, 달러 현금·머니마켓 ETF는 쓰지 않는다). 모자란 자산군의 필요 금액 합이 쓸 돈보다 크면 비례로 줄이고, 못 채운 금액은 `unplaced`(`no_krw_cash`)로 알린다.
   - 주식이 모자라면 채울 금액 S를 **채우기 모드**(요청 `fill_mode`, 4.3)대로 담는다. 근거는 JMC-93 V4다: 소액 정수 매수는 지수 ETF 100%가, 금액이 넉넉하면 지수 70% + 카드 30%가 위험 대비 수익률이 가장 높았다.
     - `core`: S 전부를 지수 ETF(국내 `069500`, 미국 `SPY`)에 가진 주식의 시장별 평가액 비율대로 담고, 가진 주식이 없으면 반반으로 나눈다. 채권은 세지 않는다: 적용 비율·목표 변동성의 시장 몫처럼 채권까지 세면, 기본 국내 채권만 담은 처음 구성(5.3)에서 주식 몫이 모두 KODEX 200으로 갔다. 이미 가진 지수 ETF면 그 행을 늘리고 새 행을 만들지 않는다. 미국 몫은 SPY에 정수 주만큼만 담고, 남는 자투리(SPY 한 주 값보다 작으면 미국 몫 전부, SPY를 읽을 수 없으면(환율 없음 등) 전부)는 국내 상장 `360750`(TIGER 미국S&P500)으로 담는다. 정수 주로 맞출 때 자투리가 원화 현금에 남지 않게 하려는 것이다(SPY 1.37주어치면 0.37주가 남아 소액 포트폴리오의 주식 비율이 10%p 넘게 모자랐다). 자투리가 `360750` 한 주 값보다 작거나 `360750`을 붙일 수 없으면 자투리는 SPY에 두어 정수 주 반올림(4.3)에 맡긴다. `360750`은 채권 기준 ETF 뒤에 붙인다. SPY와 거의 같은 열이라 먼저 붙이면 뒤에 붙는 채권 ETF의 상관행렬이 양의 준정부호를 벗어나 빠질 수 있다. 지수 ETF를 나눌 때는 이 행을 미국으로 센다(국내로 세면 돈을 더 넣을 때마다 국내로 기운다). 적용 비율·목표 변동성의 시장 몫에서는 국내 상장이라 국내로 센다(한계). 지수 ETF를 읽을 수 없는 금액은 원화 현금에 남기고 `unplaced`에 쓴다.
     - `hybrid`: S의 70%를 `core`처럼 지수 ETF에 먼저 담고, 30%를 카드 묶음(3.5, ERC 비중)으로 담는다. 카드로 다 못 담은 금액은 지수 ETF에 더한다. SPY 정수 주 밖 자투리도 카드를 고르는 동안은 나중에 담을 자리(`360750`, 안 되면 SPY)에 든 것으로 본다. 지수를 먼저 담는 까닭은 카드의 묶음·자산 한도를 지수 몫까지 든 구성으로 보기 위해서다(채권·현금만 있는 구성에 카드를 먼저 담으면 카드가 위험을 거의 다 차지해 한도에 걸리고, 카드 몫이 지수 ETF로 넘어갔다).
     - `stock`: 카드 묶음에 S 전부를 담고, 남은 금액은 가진 주식(아래 3번 위험 종목 제외)을 평가액 비례로 늘린다.
     - `auto`(기본): S의 30%로 `hybrid`와 같은 카드 묶음을 돌려 카드가 2장 이상 담기면 `hybrid`, 아니면 `core`다. 세 성향이 같은 규칙이다. 요청에 `cards`가 있으면 사용자가 카드를 고른 것이라 `hybrid`다(화면이 `auto`로 받은 카드 중 하나를 빼고 다시 부를 때 남은 카드까지 사라지지 않게).
   - 서버 함수의 기본 모드는 `stock`이라 성과 시뮬레이션(3.8)은 이전 결과 그대로다. 채권이 모자라면 가진 채권 ETF(위험 종목 제외)를 늘리고, 채권이 없으면 기준 채권 ETF(국내 `kr/114260`, 미국 `us/AGG`)를 시장 몫대로 붙인다. 늘릴 곳이 없으면 그 금액은 원화 현금에 남기고 `unplaced`에 쓴다.
2. **집중 완화**: 1 결과에서 시작한다. 한도를 가장 크게 넘는 자산 또는 군집의 비중을 5% 줄이고(상대), 줄인 몫은 **같은 자산군**의 다른 자산(원화 현금 제외)에 비중 비례로 나눈다. 단 3번의 위험 종목과, 자산 위험 기여가 자산 한도의 90% 이상(자산 한도를 볼 때만)이거나 소속 묶음이 군집 한도의 90% 이상인 자산은 받지 않는다(받으면 새로 한도를 넘거나 경고하는 종목을 늘린다. JMC-93 2차 실험 V1). 시장 전체 지수 ETF(`asset-index`)는 한도 대상이 아니라 줄일 대상이 아니고 90% 규칙으로 빠지지도 않는다. 그래서 다른 주식이 모두 빠지면 지수 ETF가 받는다(2단계가 지수 ETF를 새로 사지는 않는다). 같은 자산군에 다른 자산은 있는데 이 규칙으로 모두 빠지면(비중 0인 자산만 남아도 같다) 원화 현금으로 보내되, 그 자산군 비율과 현금군 비율이 적용 비율(3.6 1번)에서 허용 폭(5%p)보다 1%p 안쪽에 남는 데까지만 보낸다. 1%p는 뒤이어 정수 주로 맞출 때 한 행이 반 주까지 움직이는 여유이고, 1에서 폭 안으로 못 맞춘 자산군은 시작보다 더 밀지 않는다(끝까지 보내면 건전 1 + 위험 1 + 채권 보유에서 중립형 주식 55%가 31%가 되어 1에서 맞춘 비율을 되돌리고, 아예 막으면 폭 안의 1~2%p 이동으로 풀리던 초과까지 남는다). 같은 자산군에 다른 자산이 아예 없으면 원화 현금으로 보낸다. 현금군(원화·달러 현금, 머니마켓 ETF)은 줄이지 않는다(달러 현금을 줄여 원화로 보내면 환전 제안이 된다). 모든 한도 안에 들거나, 50회를 돌거나, 한 회차를 돌려도 최대 초과량이 줄지 않으면 멈춘다. 위험 묶음(현금 묶음 제외)이 2개 이하면 같은 자산군 안에서 한도를 맞출 수 없고 현금으로 보내면 1에서 맞춘 비율만 되돌리므로 건너뛴다(3.5 8번과 같은 이유).
3. **위험 종목 경고**: 보유 종목 중 큐레이션 거르기(3.5 2·3번) 기준에 걸리는 것(`suspended`, `insufficient`, 추천용 위험 점수 > 상한)을 이유와 함께 붙인다. 수량은 바꾸지 않는다. 점수를 모르면 위험 종목으로 보지 않는다.
4. **변동성 점검**: 조정 뒤 `σ_p > 목표`면 강제로 줄이지 않고 경고하며 위험 기여 상위 3개를 짚는다.

**내 종목 유지 절충안**(요청 `preserve_holdings`, 처음 구성 화면 5.3): `fill_mode`와 상관없이 `core`로 채워 새 개별 종목을 넣지 않는다. 1·2단계 결과에서 가진 주식의 감축은 원래 던 금액의 절반까지만 하고 한 주는 남긴다(3번의 위험 종목은 이 제한에서 뺀다). 가진 개별 종목은 늘리지 않는다: 집중 완화가 옮겨 담은 몫을 그대로 두면 고른 종목을 더 사게 되고 변동성이 오를 수 있다. 되돌린 금액은 늘어난 칸(지수·채권·현금)에서 비례로 빼고, 막은 금액이 남으면 원화 현금에 둔다(`proposal.preserve`).

**추가 투자**(요청 `new_money_krw`, 5.3, 설계 `docs/superpowers/specs/2026-12-23-new-money-design.md`): 아직 보유 목록에 없는 새 돈 X만 나눠 담고 기존 행은 하나도 줄이지 않는다(사용자 결정 2026-12-23). 자산군 몫은 `X × 기준 비율`(`base_allocation`, 없으면 내 기준 비율)이다. 지금 보유에서 모자란 만큼으로 나누지 않는 까닭: 주식이 이미 많으면 주식 몫이 0이 되어 고를 칸이 없다. 심리로 옮긴 적용 비율과 5%p 허용 폭도 보지 않는다. 주식·채권 몫은 1단계의 채우기 모드·기준 채권 규칙으로 담고 현금 몫은 원화 현금에 둔다. 덜기와 2단계 집중 완화는 하지 않는다. 거래 단위 맞추기는 늘어난 금액에만 한다(전체를 다시 맞추면 반올림이 원래 있던 원화 현금을 쓴다). 화면은 이 계산을 자동 담기에만 쓴다: 남은 주식 예산을 X로, 비율을 주식 100으로 보낸다.

응답은 자산별 `현재 → 제안` 수량·비중·원화 차이, 기준·적용·조정 전후 비율, 자산군별 들어간 금액, 고른 카드 묶음과 바꿔 넣을 후보, 위험 종목, 남은 경고, 조정 전후의 `σ_p`·예상 월 손실·손실이 난 달의 평균 손실·최대 위험 기여 비율이다(4.3). 종목별 기대수익률은 쓰지 않는다.

### 3.7 자산 분류

- `asset_class`: `equity / bond / commodity / cash / other`
- `risk_bucket`: `safe / risky` 2단계. 화면에는 "안전(변동성이 낮은 편)"으로 쓴다.

| 자산 | asset_class | risk_bucket |
| --- | --- | --- |
| 주식, 주식 ETF | equity | risky |
| 단기채·중기 국채 ETF | bond | safe |
| 장기채(만기 10년 이상)·하이일드 ETF | bond | risky |
| 원자재·선물 ETF | commodity | risky |
| 레버리지·인버스 ETF | 기초자산대로 | risky (`leveraged = true`) |
| 머니마켓 ETF, 원화 현금 | cash | safe |
| 달러 현금 | cash | safe (단, 변동성은 3.4의 환율 변동성) |

분류는 `etf_category.csv`가 초기값이다. `safe`로 분류했더라도 예측 변동성이 10%를 넘으면 화면에 경고를 붙인다. 사용자가 분류를 직접 바꾸는 기능은 확장이다.

입력 4구역은 저장하지 않고 종목 속성에서 만든다: 주식(`is_etf = false`), 채권(ETF이고 `bond`), ETF(나머지 ETF), 현금.

자산 비율(3.6)은 입력 구역이 아니라 안에 든 자산 기준 3자산군으로 센다(`risk/allocation.asset_group`). ETF는 그릇이라 주식 ETF와 채권 ETF를 따로 센다.

| 자산군 | 들어가는 것 (`asset_class`) |
| --- | --- |
| 주식 | 개별 주식, 주식 ETF(`equity`), 원자재 ETF(`commodity`), 그 밖(`other`) |
| 채권 | 채권 ETF(`bond`) |
| 현금 | 원화 현금, 달러 현금, 머니마켓 ETF(`cash`) |

### 3.8 성과와 벤치마크

**보유 이력**: 포트폴리오를 저장할 때마다 스냅숏(시각, 자산별 수량, 현금)을 남긴다.

**평가액 시계열** `V_t`: 스냅숏 사이 구간은 수량이 고정이라고 보고, 일별 종가와 환율로 매일의 원화 평가액을 계산한다. 두 시장의 거래일이 다르면 직전 종가를 쓴다.

- 달력은 보유했던 종목과 벤치마크 일봉 날짜의 합집합이다. 원화 현금은 1, 달러 현금은 그날(없으면 직전) `usdkrw`로 평가한다. 시작일 이전까지 거슬러도 시세가 한 번도 없는 종목만 0으로 본다(거래정지 종목은 1년 안의 마지막 종가).
- 스냅숏 적용일은 저장 시각을 한국 시각(Asia/Seoul)으로 바꾼 날짜 이상인 첫 달력일이다. 서버 시각이 UTC라 한국 아침 저장이 전날로 잡히지 않게 한다. 그런 날이 없으면(종가가 아직 없는 날 저장) 마지막 달력일에 적용한다.
- 같은 날 스냅숏이 여럿이면 마지막 것만 쓴다(하루 종가 하나로는 중간 상태를 평가할 수 없다). 그날 하나라도 `from_proposal`이면 참으로 본다.
- 첫 스냅숏 이전은 보유를 몰라 시계열에 넣지 않는다. 계산은 `risk/performance.py`의 순수 함수이고 주기별 시뮬레이션(JMC-76)도 같은 함수를 쓴다.

**수익률(입출금 제외)**: 시간가중수익률. 스냅숏 `k`가 적용되기 직전 평가액을 `V⁻`, 직후를 `V⁺`라 하면 구간 수익률은 `V⁻_{k+1} ÷ V⁺_k − 1`이고 구간을 곱해 연결한다. 스냅숏 시점의 `V⁺ − V⁻`는 입출금으로 본다.

**성과 보기의 차트**는 고점 대비 낙폭 하나다(사용자 결정 2026-12-23, 화면은 5.2). 낙폭은 `지수_t ÷ max(지수_{≤t}) − 1`이고, 포트폴리오는 입출금을 뺀 시간가중 지수, 벤치마크는 원화 가격 비율로 낸다. 그래서 가장 깊은 점이 요약의 최대 낙폭과 같다. 조회 시작일에서 지수가 1.0으로 다시 출발하므로 고점도 그날부터 센다.

**평가액 차트에 겹치는 선** (시뮬레이션·적립식 화면)

- 벤치마크: 첫날 평가액에서 시작해 벤치마크 수익률로 움직이고, 스냅숏 시점마다 같은 입출금액을 더한다.
- 고점 대비 하락 구간: `V_t ÷ max(V_{≤t}) − 1`이 −5% 아래인 구간을 음영으로 표시한다. 입출금은 뺀 지수(시간가중)로 계산한다.
- "조정하지 않았다면" 선은 확장이다. 조정안을 적용한 스냅숏에 `from_proposal = true`만 남겨 둔다.

**함께 내는 값**: 기간 수익률, 실현 변동성(일별, 연환산), 최대 낙폭을 포트폴리오와 벤치마크 모두. 실현 변동성은 투자성향 목표 변동성(3.6의 `target_sigma`)과 견준다. 목표는 시장 지수의 지금 예측 변동성으로 정해져 날마다 움직이므로, 지난 기간의 기준이 아니라 '지금 시장으로 정한 값'이라고 화면에 밝힌다.

연환산의 √252와 아래 비교표의 '최근 252거래일'은 위 합친 달력의 행 수로 센다. 국내·미국이 섞이거나 국내 포트폴리오에 SPY를 고르면 달력이 1년에 약 260행을 넘어, 휴장일의 0 수익률로 변동성이 조금 낮게 나오고 252행은 1년보다 조금 짧다. 차이가 작아 시장별 달력으로 나누지 않는다.

**벤치마크 비교** (기준 통화 원화, 선택지 SPY·KODEX 200. 2026-12-23 성과 보기에서 표를 내려 지금은 API만 있다)

| 지표 | 계산 |
| --- | --- |
| 예측 변동성 비율 | `σ_p ÷ σ_벤치마크`. 벤치마크도 3.4의 4번과 같은 방식으로 원화 변동성을 구한다 |
| 베타 | 3.4의 주간 원화 수익률로 `Cov(r_p, r_b) ÷ Var(r_b)`. `r_p`는 현재 비중을 과거에 적용한 수익률 |
| 상관계수 | 같은 수익률의 상관 |
| 최대 낙폭 | 최근 252거래일, 현재 비중 고정 |
| 주식 비중 | `asset_class = equity`인 자산의 비중 합. 항상 같이 표시한다 |

상장 이력이 짧은 자산이 있으면 모든 자산이 있는 공통 구간만 쓰고, 그 구간의 시작일을 응답에 넣는다. 원화 현금은 주간 수익률을 0으로 둔다. 최대 낙폭은 공통 구간 안의 마지막 252거래일 일별 원화 수익률에 현재 비중을 곱해 낸다.

**주기별 시뮬레이션**(JMC-76, 계획 `docs/superpowers/plans/2026-12-09-rebalance-simulation.md`): 2020-01-02부터 서비스 조정안(3.6)을 따랐다면 어땠는지 보여 준다.

- 대상: 세 성향 × 시드 300만·1,000만·5,000만 원 × 점검 주기 2·6·12개월 = 27개. 비교용 두 변형은 결과 문서에만 쓴다(API는 관리 행만 낸다).
  - '조정 안 함'(`hold`, 9개): 첫 점검만 반영하고 그대로 든다.
  - '지수'(`index`, 27개): 첫 점검에 성향 템플릿의 주식 몫을 KODEX 200·SPY에 반씩 사고, 그 뒤로는 관리와 같이 조정안을 따르되 카드를 고르지 않는다(`cards=[]`). 모자란 주식 몫은 조정안 규칙대로 가진 지수 ETF를 같은 비율로 늘려 채운다. 같은 틀에서 종목 고르기의 몫을 떼어 보려는 비교다.
- 시작일에 시드 전액이 원화 현금이고, 기준 비율은 성향 템플릿이다. 점검일은 시작일 + 2k개월(주말이면 다음 월요일)이고 6·12개월 주기는 그중 3·6번째마다 점검한다. 점검일마다 조정안을 부르고, `nothing_to_do`가 아니면 제안 수량(기본 카드 묶음 포함)을 그대로 반영한다. 조정안이 `Unavailable`·`ValidationError`이면 그 점검을 오류로 남기고 보유를 그대로 둔다. 점검일 사이 급한 알림은 반영하지 않는다.
- 미래 정보를 막으려고 점검일 D의 배치 결과를 D 이하 자료로 다시 만든다(2.5 아래 `inputs.py`). HAR은 D까지의 자료로 다시 적합하고, 재무는 분기 끝 + 90일부터 쓴다. 군집 번호는 점검일마다 새로 매긴다.
- Django 명령 `run_simulation`이 점검일마다 그날 입력을 배치 표에 넣고, '최신 as_of' 읽기를 D 이하로 고정(`market.asof.pinned`)한 채 조정안을 부른 뒤 입력을 롤백한다. 실행 동안은 프로세스 안 캐시를 써서 서비스 캐시에 과거 값이 남지 않는다.
- 평가액·지수·요약은 위 성과 계산과 같은 함수로 낸다(입출금 없음). 결과와 한계(생존 편향, 배당 미반영 등)는 `model/rebalance_sim/RESULT.md`.
- 로컬 확인용으로 `manage.py seed_simulation_users`가 저장된 실행마다 시험 계정(`sim-{성향}-{시드 백만 원}m-{주기}mo@sim.test`, 지수 변형은 `…-{주기}mo-idx@`, 조정 안 함은 `…-hold@`, 비밀번호는 `.env`의 `SIM_TEST_PASSWORD`)을 만든다. `DJANGO_DEBUG=1`일 때만 돈다. 이 검사는 명령을 돌린 쪽의 설정만 본다. 공개 사이트(2.1)는 같은 DB를 써서 여기서 만든 계정으로 공개 사이트에도 로그인할 수 있으므로, 비밀번호는 추측하기 어려운 값으로 정한다(아래 `seed_demo_account`도 같다). 마지막 반영 뒤 보유를 포트폴리오에, 첫 점검과 반영한 점검마다의 보유를 점검일 날짜의 스냅숏(`from_proposal`)으로 넣어 포트폴리오 화면과 성과 API(위)가 시뮬레이션과 같은 값을 낸다. 다시 돌리면 `sim-…@sim.test` 계정을 지우고 새로 만든다.
- `run_simulation`의 채우기 모드 기본은 `stock`이다. `--fill-mode auto`는 서비스 API 기본과 같은 모드로 돌리고 `method`를 `sim@1+auto`로 적는다(지수 변형은 늘 `stock`). `stock`이 아닌 모드는 저장된 `sim@1` 행을 덮어쓰지 않게 `--output` 없이는 멈춘다. `--output <파일>`은 `simulation` 표를 바꾸지 않고 결과를 JSON으로만 쓴다.
- 발표용으로 `manage.py seed_demo_account --input <파일>`이 그 JSON에서 고른 조합(기본 중립형·3,000만 원·2개월)을 `simul@sim.test`에 넣는다. `--from 2022-01-03`을 주면 그날부터의 이력만 넣고, 그 전 마지막 보유를 시작일 스냅숏으로 옮긴다(성과 API의 `from=`과 같은 값). 관리한 포트폴리오가 첫째, 같은 조건의 '조정 안 함'이 둘째다. 계정은 지우지 않고 다시 쓰며, 다른 포트폴리오가 있으면 `--replace` 없이는 멈춘다. 고른 근거는 `RESULT.md` 끝 절.

**적립식 시뮬레이션**(JMC-90, 계획 `docs/superpowers/plans/2026-12-16-dca-simulation.md`): 종목과 시작 월을 고르면 "그때부터 매월 샀다면"을 요청 때 계산한다. 적재하지 않는다.

- 방식은 둘이다. 매월 1주(`share`)는 매달 1주씩 늘린다. 매월 정액(`amount`, 1만~1억 원)은 `floor((금액 + 이월 현금) ÷ 원화 종가)`주를 사고 남은 돈을 원화 현금으로 다음 달에 넘긴다. 국내 주식은 소수점 매수가 안 되기 때문이다. 현금도 평가액에 넣는다.
- 매수일은 그 종목 일봉 달력에서 매달 첫 거래일(종가 > 0)이고 그날 종가로 산다. 미국 종목은 그날 환율로 원화 환산한 종가다. 시작 월보다 상장이 늦으면 첫 시세가 있는 달부터 계산하고 실제 첫 매수일을 응답 `start`로 알린다.
- 매수 하나를 스냅숏 하나로 보고 위 성과 함수(`valuation`·`benchmark_line`·`drawdown_periods`·`stats`)에 넣는다(`simulation/dca.py`). 그날 입출금(`flows`)이 지불액이고, 벤치마크 선은 같은 날 같은 금액을 벤치마크에 넣었을 때다.
- 지불액 대비(`gain`)는 `평가액 ÷ 지불액 − 1`이다. 화면은 매월 1주를 기본으로 열고 '평가액 / 지불액'으로 쓴다(사용자 결정 2026-12-23). 실현 변동성·최대 낙폭은 입출금을 뺀 시간가중 지수로 낸다.
- 한계: 현재 상장 종목만 고를 수 있고(생존 편향), 배당·수수료·세금은 넣지 않는다. 과거 결과이며 앞으로의 수익을 뜻하지 않는다는 문장을 결과 아래 늘 둔다.

### 3.9 추천 점수

위험 점수(3.2)와 별도로, 큐레이션 거르기(`ma_breakdown`)와 카드 표시에 쓰는 점수다. 카드를 고르는 순서는 시가총액이다(3.5, JMC-89). 설계와 근거 이론은 `docs/superpowers/specs/2026-12-04-recommendation-score-design.md` 6.2에 있다. 매수·매도 신호가 아니다. 화면은 점수 대신 상황 키에 맞는 사실 문장을 보여 준다.

- **대상**: ETF가 아니고, `as_of`에 거래가 있으며, 유효 거래일(거래량 > 0)이 60일 이상인 종목. ETF는 실적 갈래가 없고 레버리지 ETF가 추세 상위를 채워 뺀다.
- **갈래 원값** (창은 모두 유효 거래일로 센다. 가치는 국내만)
  - 추세·이평선: `gap20 = close ÷ MA20 − 1`, `gap60 = close ÷ MA60 − 1`, `slope60 = MA60(t) ÷ MA60(t−20) − 1`. 최근 20일 평균 거래량이 60일 평균의 1.5배 이상이면 단순 평균 대신 EMA(`span = n`)를 쓴다(`ema = true`).
  - 모멘텀: `close(t−21) ÷ close(t−252) − 1`(12-1). 253거래일 미만이면 비운다.
  - 실적: `growth = (최근 4분기 영업이익 합 − 1년 전 4분기 합) ÷ 최근 4분기 매출 합`, `margin = 최근 4분기 영업이익 합 ÷ 매출 합`. 4분기 합은 PER의 TTM과 같은 조건(넷 다 값이 있고 첫째·넷째 분기 끝 차이 245~290일(12·12·12·16주 달력의 252일 포함)), 1년 전은 끝 날짜가 350~380일 앞선 분기, 매출 합 ≤ 0이면 비운다. 전년 적자여도 계산한다. 최근 분기가 18개월보다 오래되면 비운다.
  - 가치(국내만): `ep = 최근 4분기 순이익 합 ÷ 발행사 시가총액`, `bm = 최근 분기 자본 ÷ 발행사 시가총액`(시가총액은 2.5 PER과 같은 발행사 합). PER과 달리 적자·자본잠식도 비우지 않는다(비우면 가장 비싼 종목이 모집단에서 빠져 점수가 위로 쏠린다). 같은 업종에 값이 있는 발행사가 5개 이상이면 업종 중앙값을, 아니면 시장 중앙값을 뺀 편차로 표준점수를 매긴다(클래스주는 발행사당 한 번 센다). 미국은 백테스트에서 설계 4절 기준 2를 넘지 못해(`model/recommend_value/RESULT.md`) 2026-12-06에 국내만 쓰기로 했다. 가격 수준을 '싸다'로 판정해 보여 주지 않고, 화면은 가치 갈래 점수를 문장으로 내지 않는다.
- **표준점수**: 원값마다 같은 시장·같은 날 대상 종목 안에서 중앙값과 IQR(Q3 − Q1)을 구해 Q1 − 1.5×IQR·Q3 + 1.5×IQR로 자르고, `z = (값 − 중앙값) ÷ IQR`, 점수 = `Φ(z) × 100`(z = 0이면 50). IQR이 0이면 그 원값만 3.2의 순위 백분위(동점은 평균 순위)로 대신한다.
- **갈래 점수**: `s_trend` = gap20·gap60·slope60 점수 평균, `s_momentum` = 모멘텀 점수, `s_earnings` = growth·margin 점수 평균(있는 것만), `s_value` = ep·bm 편차 점수 평균(있는 것만, 미국은 늘 비어 있다).
- **총점**: 갈래 균등 평균(국내 네 갈래 `rec4@1`, 미국 세 갈래 `rec3@1`). `s_trend`나 `s_momentum`이 없으면 비운다. `s_earnings`·`s_value`가 없으면 총점에서만 50으로 둔다(빼면 실적을 모르는 종목이 실적이 나쁜 종목보다 앞선다. 2026-12 기준 미국은 57%가 실적 갈래가 비어 있다). 배치는 균등 총점을 저장하고, 응답(목록·상세·큐레이션 순서)은 그 시장 3.10 지수의 `score_5d`를 F로 갈래 비중을 바꿔 총점을 다시 낸다(설계 6.5): F < 50이면 t = (50 − F)/50로 추세 1·모멘텀 1 − 0.5t·실적 1 + t, F > 50이면 t = (F − 50)/50로 추세 1 − 0.5t·모멘텀 1·실적 1 + t, 총점 = Σ 비중 × 갈래 점수 ÷ Σ 비중(실적이 없으면 50). 가치 갈래 비중은 늘 1이고(설계 6.5 비중표는 가치 없이 검증했다), 실적이 빈 종목은 실적 비중도 F와 관계없이 1이다(모르는 값 50에 비중 2를 곱하면 그 종목 총점이 중앙값 쪽으로 끌린다). 지수가 없거나 그 시장 최신 추천 `as_of`보다 10일 넘게 늦은 시장은 균등이고 배치 총점을 그대로 쓴다(곁가지가 계속 실패해도 몇 주 전 F로 줄 세우지 않게). 비중은 응답 `branches[].weight`에 싣는다.
- **상황 키** (`situations`, 이 순서로 쉼표로 잇는다)

| 키 | 조건 |
| --- | --- |
| `ma_aligned` | SMA5 > SMA20 > SMA60 > SMA120 |
| `ma_breakout` | 오늘 종가가 MA60 위이고 직전 10거래일 안에 MA60 이하였다. `ema = false` |
| `ma_breakout_volume` | 같은 조건이고 `ema = true`(MA60은 EMA60) |
| `ma_breakdown` | 오늘 종가가 MA60 아래이고 직전 10거래일 안에 MA60 이상이었다. `ema = true`인 날은 EMA60 기준이라 단순 60일 평균 위에 있을 수 있다. 화면 문장은 `ema`로 갈래를 나눈다 |
| `momentum_12_1_high` | `s_momentum ≥ 80` |
| `earnings_growth` | `growth > 0`이고 growth 점수 ≥ 70 |

- **연간 대체**: 4분기 합을 한 번도 만들 수 없는 종목(분기 손익을 내지 않는 20-F 발행사)은 `financial_fy`의 연간 영업이익·매출을 4분기 합으로, 350~380일 앞선 연간 영업이익을 1년 전 값으로 쓴다. 18개월 기준과 지연은 분기와 같다.
- **재무 시점**: 서비스 배치는 그날까지 공시된 재무만 갖고 있어 지연을 두지 않는다. 그래서 `--as-of`로 과거 날짜를 다시 돌리면 그날 아직 공시되지 않은 분기가 섞여 원래 실행과 달라진다. 백테스트는 과거 시점을 재현하므로 분기 끝 + 90일부터 쓴다(silver 재무에 공시일이 없어 두 시장의 법정 기한을 모두 덮는 값).
- **백테스트**: 2017~2026년 매월(116개월) 총점 상위 20%의 이후 60거래일 수익률이 거래대금 상위 절반 평균보다 국내 +0.78%p, 미국 +0.75%p 높았다. 국내는 2017~2021년에 오히려 뒤졌고 최대 낙폭이 1.9%p 컸다. 그래서 큐레이션은 점수만으로 고르지 않고 위험 기준으로 먼저 거른다. 표준점수와 순위 백분위의 차이는 작았다. 자세한 내용과 한계(생존 편향)는 `model/recommend_backtest/RESULT.md`에 있다.

### 3.10 시장 심리 지수

시장 전체의 공포·탐욕 정도를 0~100(높을수록 탐욕)으로 나타낸다. 설계와 근거는 `docs/superpowers/specs/2026-12-04-recommendation-score-design.md` 6.5에 있다. CNN 지수의 구조를 따르고 이미 모은 공식 데이터로 국내·미국을 따로 계산한다(`market_sentiment.py`, `method = sent@1`).

- **날짜 축**: 그 시장 일봉에서 ETF가 아닌 종목의 유효 거래일(거래량 > 0)이 있는 날. 거시 계열은 그날 이하 가장 최근 값을 7일 안에서 쓰고, 더 오래되면 그 지표만 비운다(FRED·ECOS 휴일이 시장과 다르다).
- **지표** (원값)

| 지표 | 원값 | 미국 | 국내 |
| --- | --- | --- | --- |
| `momentum` | 지수 ÷ 125일 평균 − 1 | S&P 500 (FRED `SP500`) | KOSPI (ECOS `kospi`) |
| `strength` | (52주 신고가 수 − 신저가 수) ÷ 252일 이력이 있는 그날 거래 종목 수. 종가가 직전 252 유효 거래일(오늘 포함) 최대·최소와 같으면 신고가·신저가 | KIS 일봉 | KIS 일봉 |
| `breadth` | 20거래일 합으로 (상승 종목 거래대금 − 하락 종목 거래대금) ÷ 둘의 합. 상승·하락은 직전 유효 거래일 종가와 비교 | KIS 일봉 | KIS 일봉 |
| `volatility` | 변동성 ÷ 50일 평균 − 1. 높을수록 공포라 점수를 뒤집는다 | VIX (`VIXCLS`) | KOSPI 일간 로그수익률 20일 표준편차 × √252 (VKOSPI 미수집) |
| `junk` | 하이일드 스프레드 수준. 뒤집는다 | `BAMLH0A0HYM2` (FRED가 최근 3년만 줘서 2023-12 전은 비어 있다) | 없음 |
| `safe_haven` | 지수 20일 수익률 − 채권 20일 수익률. 채권은 10년 금리 `y`(%)로 `y(t−20)/100 × 20/252 − 8 × (y(t) − y(t−20))/100`(8은 10년물 수정 듀레이션 근사) | `DGS10` | `ktb10y` |

- **지표 점수** (`s_<지표>`): 최근 252거래일 안에서 오늘 원값의 백분위 `(최소 순위 − 1) ÷ (N − 1) × 100`(3.2의 식을 시간 축에). 값이 126개 미만이면 비운다. `volatility`·`junk`는 `100 − 백분위`.
- **지수** (`score`): 그날 있는 지표 점수의 평균. 3개 미만이면 그날 행을 만들지 않는다. `score_5d`는 `score`의 최근 5행 평균(5행이 안 차면 비운다).
- **구간** (`zone`, `score_5d` 기준. 경계값은 위 구간): `extreme_fear` 0~25, `fear` 25~45, `neutral` 45~55, `greed` 55~75, `extreme_greed` 75~100. 한글 이름(극단적 공포·공포·중립·탐욕·극단적 탐욕)은 프론트가 붙인다.
- **한계**: `strength`·`breadth`는 현재 상장 종목만 세어(1장 생존 편향) 과거 값이 실제보다 탐욕 쪽으로 기운다. 풋/콜 비율은 허용 출처가 아니어서 뺐다.
- **원천이 늦을 때**: 국내는 지수 계열이 KOSPI 하나라 KOSPI가 7일 넘게 늦으면 `momentum`·`volatility`·`safe_haven`이 함께 비고 남은 지표가 2개라 그날 행이 없다. API는 있는 가장 최근 행을 주므로 화면은 그 날짜의 지수를 보여 준다(지표 최소 수를 낮추면 일봉 지표 둘만으로 지수가 나와 성격이 바뀐다). 3.9의 갈래 비중은 지수가 오래되면 균등이다.
- 매일 전 기간을 다시 계산해 덮어쓴다. 원천이 늦어 빠진 날짜는 서비스 표에서도 지운다(2.5 `load_service_db.py`).

---

## 4. 백엔드 (`backend/`)

### 4.1 구성

- Django + Django REST Framework + Channels(ASGI, daphne). Python 의존성은 `backend/requirements.txt`에 둔다.
- 인증은 Django 세션 쿠키와 CSRF 토큰. 개발 중에는 Vite 프록시로 같은 출처를 만든다. 운영(2.1의 prod 덧씌우기)에서는 nginx가 같은 출처를 만들고, 실제 접속 IP(`CF-Connecting-IP`)를 `X-Forwarded-For` 한 값으로 넘겨 로그인 시도 제한을 사람마다 센다. WebSocket도 같은 세션으로 인증한다(`AuthMiddlewareStack`).
- 앱:

| 앱 | 맡는 일 |
| --- | --- |
| `accounts` | 회원가입, 로그인·로그아웃, 정보 수정, 탈퇴, 투자성향 |
| `market` | 종목, 시세, 배치 결과 조회, 종목 대시보드, 검색, 관심 종목 |
| `portfolio` | 보유 자산, CSV, 스냅숏, 성과 |
| `risk` | 3.4~3.8 계산(`calc.py`), 조정안, 큐레이션, 벤치마크. 모델은 없고 함수만 있다 |
| `feed` | 개인화 뉴스·공시, 관심도 랭킹, 활동 로그 발행 |
| `alerts` | 알림 저장, Kafka 컨슈머, WebSocket |

- `risk/calc.py`의 함수는 DB를 읽지 않고 배열을 받아 숫자를 돌려준다. 손으로 계산할 수 있는 자산 2~3개짜리 예제로 단위 테스트를 둔다(상관 1일 때 `σ_p = Σ w_i σ_i`, 원화 현금 100%일 때 0, 위험 기여의 합 = `σ_p`, 1단계 조정 뒤 `σ_p = 목표`).

### 4.2 데이터 모델

**배치 표** (Spark가 쓰고 Django는 읽기만 한다)

| 표 | 주요 열 | 키 |
| --- | --- | --- |
| `batch_instrument` | market, symbol, currency, name, exchange, sector, is_etf, asset_class, risk_bucket, leveraged, listed_at, active, updated_at | (market, symbol). `updated_at`은 내용(`active` 포함)이 바뀐 때이고, 같은 내용을 다시 적재하면 그대로다 |
| `batch_price_daily` | instrument, date, open, high, low, close, volume, value | (instrument, date) |
| `batch_fx_daily` | date, usdkrw (ECOS `usdkrw`) | date |
| `batch_vol_forecast` | instrument, as_of, sigma_ann, method | (instrument, as_of) |
| `batch_risk_score` | instrument, as_of, total, grade, s_vol, s_drawdown, s_liquidity, s_financial, s_event(희석성 공시 페널티 점수, ETF·insufficient는 비움), new_listing, insufficient, suspended, method | (instrument, as_of) |
| `batch_fundamentals` | instrument, as_of, per, pbr, per_sector_pct, per_5y_pct, pbr_sector_pct, pbr_5y_pct, op_income_yoy, ma200_gap, ma200_days | (instrument, as_of) |
| `batch_recommend_score` | instrument, as_of, total, s_trend, s_momentum, s_earnings, s_value(국내만), ema, situations(쉼표로 이은 상황 키), method (3.9) | (instrument, as_of) |
| `batch_market_sentiment` | market, date, score, score_5d, s_momentum, s_strength, s_breadth, s_volatility, s_junk, s_safe_haven, method (3.10) | (market, date) |
| `batch_cluster` | instrument, as_of, cluster_id, cluster_name, method, role(`hub / core / weak / etf`, 기본 `core`), parent_id, parent_name, fit(3.5의 5번 대표성), cap_krw(원화 시가총액, ETF는 null). 두 열 전에 적재한 행은 null이다. `cluster@2`이면 ID `"g-{번호}"`, 상위 `"gp-{번호}"`, 이름은 3.5의 5번 형식. 옛 방식 `cluster@1`(시장별 일간) 행은 2026-12-07 4단계 종합 점검 때 지웠다. 의미 검사(3.5의 4번)를 통과한 군집의 핵심·약한 소속과 3.5 ETF 배정으로 붙은 ETF만 넣는다 | (instrument, as_of) |
| `batch_cluster_meta` | as_of, node_id, kind(`style / parent / industry / theme / sector`. 상위 행의 `parent_id`는 스타일 ID), parent_id, name, hub(`"kr:005930"`), cohesion, lift, size_kr, size_us, top(원화 시가총액 순 `"kr:005930,us:MU"`: 하위는 핵심 소속 최대 20개, 업종 가지는 5개, 상위는 하위 중심 종목), links(하위만, `"0-3:0.512,…"`, 번호는 top 순서), near(하위만, `"g-5:0.210,…"`). links·near는 3.5의 5번. 트리 노드마다 한 행이고 시장을 넘어 as_of마다 통째로 바꾼다. DB에 시가총액이 없어 정렬을 배치가 적어 둔다 | (as_of, node_id) |
| `batch_cluster_candidate` | cluster_id, as_of, instrument, rank(군집마다 1부터, 위험 점수 낮은 순) | (cluster_id, as_of, instrument) |
| `batch_disclosure` | instrument, filed_at, form, title, event_type, source_id, url, updated_at | (instrument, source_id). 미국은 한 CIK의 티커마다 같은 공시가 들어간다. `updated_at`은 `batch_instrument`와 같고 변경분 색인(2.7)의 기준이다 |
| `batch_calendar` | market, date, open_utc, close_utc | (market, date) |

적자 기업은 `per`을 비워 둔다.

**사용자 표**

| 표 | 주요 열 |
| --- | --- |
| `User` (AbstractUser 확장) | email(로그인 ID), nickname, risk_profile(`stable / neutral / aggressive`), user_key(가명 ID, 가입 때 `HMAC-SHA256(SECRET_KEY, 소문자 email)` 앞 32자. API 응답에 내보내지 않는다). email은 소문자로 저장한다. 자산 비율(3.6): stock_pct, bond_pct, cash_pct(0~100 정수, 셋 다 비거나 합 100. 비면 성향 템플릿), check_months(점검 주기 `2 / 6 / 12`, 기본 6), check_base_date(점검 기준일, 기본 가입일. 조정안을 반영해 저장하면 그날로 바뀐다. 기준일은 계정에 하나라 어느 포트폴리오에서 반영하든 계정 전체의 점검 주기가 다시 시작된다) |
| `Watchlist` | user, instrument, created_at. (user, instrument) 유일 |
| `Portfolio` | user(1:N), name(30자, 기본 `기본 포트폴리오`), updated_at. (user, name) 유일, 개수 제한은 없다. 투자성향·자산 비율·점검 주기는 포트폴리오가 아니라 `User`에 하나다 |
| `Holding` | portfolio, instrument(현금이면 null), cash_currency(현금일 때 `KRW / USD`), quantity(현금이면 금액), avg_price, stop_price(null 가능). instrument와 cash_currency 중 정확히 하나, 한 포트폴리오에 같은 종목·같은 통화는 한 행 |
| `PortfolioSnapshot` | portfolio, taken_at, items(JSON: 자산별 수량과 현금), from_proposal |
| `Alert` | user, type(`surge / stoploss / disclosure / checkup / urgent / sentiment`), alert_id, instrument, payload(JSON), created_at, read_at. (user, alert_id) 유일 |

**시뮬레이션 표** (3.8 주기별 시뮬레이션. `run_simulation`이 쓰고 API는 읽기만 한다)

| 표 | 주요 열 | 키 |
| --- | --- | --- |
| `simulation` | risk_profile, seed_krw, check_months(조정 안 함은 0), variant(`managed / hold / index`), start, end, method(`sim@1`), checks(JSON: 점검일마다 날짜·기준일·반영 여부·오류·단계·자산군 비율(`base / applied / before / after`)·심리 지수·시장 몫·목표 변동성·예상 변동성 전후·거래(`diff_krw ≠ 0`인 행)·카드·남은 경고 종류·못 채운 금액·점검 뒤 보유), series(JSON: 날마다 `date, value_krw, index, stock, bond, cash`), summary(JSON: `return, volatility, max_drawdown, final_krw, checks, applied, errors`), created_at | (risk_profile, seed_krw, check_months, variant) |

- 탈퇴하면 사용자와 딸린 행을 모두 지우고, 그 사용자의 손절선 해제 메시지를 `rule.stoploss`로 보낸다.
- 손절선은 포트폴리오가 여럿이어도 `rule.stoploss` 키(`market:symbol:user_key`)를 바꾸지 않는다. 같은 종목이 여러 포트폴리오에 있으면 그 사용자의 모든 포트폴리오 손절선 중 **가장 높은 값 하나**를 보내고, 남은 손절선이 없으면 해제(`stop_price: null`)를 보낸다. 보유 저장(`PUT /portfolio`)과 포트폴리오 지우기(`DELETE /portfolios/{id}`) 뒤 값이 달라진 종목만 다시 계산해 보낸다(커밋 뒤에). Kafka가 꺼져 있으면 기록만 하고 저장은 그대로 된다. `python manage.py sync_stoploss`는 지금 DB의 손절선을 전부 다시 보낸다(Kafka를 새로 만들었거나 꺼진 동안 저장이 있었을 때). 꺼진 동안 해제된 손절선은 다시 보내도 지워지지 않으므로 알림 컨슈머가 막는다(4.5).
- LLM 키를 넣을 열은 만들지 않는다(뉴스 요약·브리핑·종목 해설·포트폴리오 진단은 서버 `.env`의 키 하나를 쓴다, 4.3 news-summary, 4.6).

### 4.3 REST API

접두사 `/api`. 목록은 페이지 단위(`?page`, 기본 50건). 오류는 `{"detail": "..."}`. 입력 검증 오류는 `fields`에 필드별 메시지를 더한다(`{"detail": "...", "fields": {"email": ["..."]}}`).

| 메서드·경로 | 설명 |
| --- | --- |
| `GET /health` | DB·Redis 상태. 로그인 없이 호출, 하나라도 실패면 503 |
| `GET /pipeline/status` | 파이프라인 단계별 건수·최신 시각(2.7 '단계별 대조'). 관리자(`is_staff`)만, 아니면 403. 저장소 하나가 꺼져도 그 단계만 `error`이고 200 |
| `GET /csrf` | CSRF 쿠키 발급. 프론트가 첫 쓰기 요청 전에 부른다 |
| `POST /auth/signup` | email, password, nickname, risk_profile |
| `POST /auth/login`, `POST /auth/logout` | 세션. 로그인 실패는 어느 쪽이 틀렸는지 밝히지 않는다. 로그인은 IP마다 분당 10회까지(넘으면 429), 가입·로그인도 CSRF 토큰을 확인한다 |
| `GET / PATCH / DELETE /auth/me` | 조회, 수정(닉네임·비밀번호·투자성향·기준 비율·점검 주기), 탈퇴. 비밀번호 변경과 탈퇴는 `current_password`를 함께 받아 확인한다. 응답은 `email, nickname, risk_profile, allocation`(적용 전 기준 비율, 정수 %: `{"stock": 55, "bond": 30, "cash": 15}`), `allocation_custom`(저장 비율이면 true), `check_months`, `check_base_date`, `next_check_date`(기준일 + k × 주기 중 오늘 이상인 가장 이른 날). `PATCH`의 `allocation`은 세 값(합 100)이나 `null`(템플릿으로 되돌리기)이다. `allocation` 없이 성향만 바꾸면 저장 비율을 지운다 |
| `GET /instruments` | `market, zone(stock / bond / etf, 3.7의 입력 구역이고 자동완성 `zone`과 같은 기준), sector, grade(1~5), watch(참이면 로그인 사용자의 즐겨찾기만, 비로그인 403), sort(score / value / attention), order(asc / desc)`. 로그인 없이 호출. 대상은 시장별 최신 점수 `as_of`의 현재 상장 종목. 행마다 `market, symbol, name, currency, sector, is_etf`, 총점·등급·네 갈래 점수·희석성 공시 페널티(`s_event`, 3.2), `flags`(참인 `new_listing / insufficient / suspended`), `recommend`(3.9 추천 점수, 상세와 같은 모양, 없으면 `null`), `value_krw`(`sort=value`의 키와 같은 원화 당일 거래대금, 반올림 정수, 없으면 `null`). 응답 `{count, next, previous, results, as_of: {kr, us}, method}`(`method`는 필터에 맞는 행이 없어도 그 `as_of`의 방법). 정렬 기본은 `score`·`desc`, `value`는 그 `as_of` 당일 거래대금(미국은 미국 점수 `as_of` 이하 가장 최근 `usdkrw`로 원화 환산해 상세 화면의 `fx`와 같은 환율을 쓴다, 환율이 없으면 미국 행은 값 없음). 값이 없는 행은 순서와 상관없이 맨 뒤, 같은 값은 `market, symbol` 순. `attention`은 관심도 랭킹(4.4)의 비율 순이고 랭킹에 없는 종목은 값 없음, 뉴스 검색 서버가 꺼져 있으면 모두 값 없음(200). 점수가 아직 없으면 503 |
| `GET /instruments/search?q=&zone=` | Elasticsearch 자동완성. 한글, 초성, 종목코드, 티커. 로그인 없이 호출. `zone`(선택)은 `stock / bond / etf`(3.7의 입력 구역). 최대 10건 `[{market, symbol, name, currency, exchange, is_etf, asset_class, highlight}]`, 점수 다음 `value_rank`(2.7) 순. `highlight`는 화면 이름(`shortName`)을 HTML 이스케이프한 뒤 검색어와 맞은 자리만 `<em>`으로 감싼 문자열이다. 맞은 자리는 ES가 `name`(형태소) 필드에서 강조한 위치를 화면 이름으로 옮겨 정하고(낱말을 이름에서 다시 찾지 않는다), 그것이 없으면 이름이 검색어로 시작할 때(공백 무시) 그 접두어로 정한다. 초성·코드·법인명으로만 맞으면 `null`이고, 화면은 그때 이름을 글자로 그린다. 빈 검색어는 `[]`, 50자 초과와 다른 `zone`은 400 `fields`, ES에 닿지 않거나(5xx·429 포함) 색인이 없으면 503 |
| `POST /instruments/quotes` | 마지막 종가의 원화 환산. 요청 `{"items": [{"market", "symbol"}]}`(1~100개), 응답 `{as_of, usdkrw, items: [{market, symbol, name, currency, is_etf, asset_class, price, price_krw}]}`(요청 순서). 없는 종목과 시세가 없는 종목은 오류 대신 뺀다. 로그인 없이 호출, 배치 결과가 없으면 503. 처음 구성 화면(5.3)의 장바구니·채권 기본값에 쓴다 |
| `GET /instruments/{market}/{symbol}` | 대시보드 한 번에: `{instrument, score, forecast, fundamentals, fx, as_of, method, recommend, sector_stats, cluster, cluster_reason}`. 로그인 없이 호출, `symbol`은 대소문자를 가리지 않는다. `instrument`는 `batch_instrument` 열, `score`는 목록 행의 점수 열과 `flags`(없으면 `null`), `forecast`는 `{sigma_ann, method, as_of, price_range: [lo, hi], price, range_method}`(예측이 없으면 `sigma_ann`·`method`·`price_range`가 `null`, `price`는 기준일 전 365일 안의 최신 종가이고 없으면 `null`, `last_trade`는 기준일 이하에서 거래량이 0보다 큰 마지막 날이고 없으면 `null`. 거래정지 중에도 KIS 일봉은 거래량 0인 기준가 행을 매일 주므로 마지막 일봉 날짜와 다를 수 있다), `fundamentals`는 그 시장 최신 `batch_fundamentals` 행과 그 `as_of`(없으면 `null`). `fx`는 미국 종목의 원화 환산용 `{usdkrw, date}`(점수 `as_of` 이하 가장 최근 환율, 국내이거나 환율이 없으면 `null`). `as_of`·`method`는 위험 점수의 것. `recommend`는 그 시장 최신 추천 `as_of`의 3.9 추천 점수(아래 예시, ETF·대상 밖이면 `null`). `sector_stats`는 5.4 업종 지표 `{sector, peers, op_income_yoy_median, op_income_yoy_n, sigma_ann_median, sigma_ann_n, as_of}`: 같은 시장·같은 업종에서 점수 `as_of`에 점수가 있는 현재 상장 주식(ETF 제외, 목록과 같은 대상) 수와, 최신 `batch_fundamentals`의 영업이익 증가율·점수 `as_of`의 예측 변동성 중앙값, 그리고 각 중앙값에 들어간 값 개수(`_n`). 영업이익 증가율은 전년 영업이익이 0 이하면 비어 있으므로 그 중앙값은 값이 있는(전년 흑자) 종목만으로 낸다. 값이 있는 종목이 5개 미만인 중앙값은 `null`(개수는 그대로 준다), 종목이 ETF이거나 업종이 없으면 `sector_stats`가 `null`. 시장·`as_of`마다 한 번 모아 캐시한다. `cluster`는 지도(`GET /clusters/tree`)와 같은 군집 기준일에 이 종목이 든 하위 묶음 `{id, name, parent_id, role, fit, cap, in_map}`이다(예: `{"id": "g-52", "name": "금융 · …", "parent_id": "gp-3", "role": "weak", "fit": 0.26, "cap": 143009126400.0, "in_map": false}`). 트리 `members`는 묶음마다 대표 종목뿐이라(2026-12-18 기준 소속 4,995종목 중 992종목), 그 밖 소속 종목은 화면이 `role`·`fit`·`cap`(원화 시가총액)으로 점 자리를 계산한다. `in_map`은 그 종목이 트리 `members`에 있는지이고, ETF 소속(`role: etf`)은 트리 `size`·`members`에서 빠지므로 늘 `false`다(묶음 단추는 그대로 쓴다). 트리에 전체 소속을 싣지 않은 것은 로그인 없는 첫 화면이 받는 트리가 약 222KB에서 0.7MB 안팎으로 늘기 때문이다(nginx가 압축하지 않는다). `cluster`가 `null`이면 `cluster_reason`이 까닭이다: `sector`(군집에 못 든 업종 있는 주식. 3.5의 6번 대체 묶음처럼 업종으로 묶인다. 신규 상장·이력 부족 종목도 들어, 지도 `fallback`의 그 업종 가지에 없거나 가지 자체가 없을 수 있다), `outside`(ETF·채권·현금·업종 없는 주식), `no_clusters`(두 시장 공통 군집 기준일이 없음). `cluster`가 있으면 `cluster_reason`은 `null`. 없는 종목·유니버스 밖 종목은 404 |
| `GET /logos/{market}/{symbol}` | 종목 로고(webp, 2.2의 `shrink_logos.py` 출력). 로그인 없이 호출, 심볼은 대소문자를 가리지 않는다. `?cut=1`이면 종목 지도용 그림. 화면은 그림을 다시 만들 때 올리는 버전(`logo.js`의 `LOGO_VERSION`)을 `v`로 붙인다. 없으면 본문 없는 404. 둘 다 하루 캐시한다(`Cache-Control: public`). backend에는 `data/serve/logos`만 읽기 전용으로 붙인다 |
| `GET /instruments/{market}/{symbol}/prices?from=` | 일봉과 200일 이동평균 `[{date, close, ma200}]`(날짜 오름차순). `from` 기본은 마지막 일봉 − 365일. `ma200`은 그 종목 일봉 행 기준 200행 평균이고 `from` 앞 행도 창에 들어간다. 200행이 안 되면 `null` |
| `GET /instruments/{market}/{symbol}/disclosures`, `/news` | 최근 20건. 공시는 `[{filed_at, form, title, event_type, url}]`(`filed_at` 내림차순). `/news`는 `[{title, description, url, published_at, doc_id}]`(`published_at` 내림차순, `url`은 원문 링크가 있으면 원문, 없으면 네이버 링크). 뉴스 검색 서버가 꺼져 있으면 503 `{"detail": "뉴스 검색 서버에 연결할 수 없습니다."}` |
| `GET /instruments/{market}/{symbol}/digest` | 뉴스·공시 요약 숫자(아래). 로그인 없이 호출. 저장하지 않고 요청 때 센다(응답만 종목마다 1분 캐시, 뉴스 검색 서버가 꺼진 응답은 캐시하지 않는다. digest에는 LLM 요약을 넣지 않는다: AI 문장 요약은 로그인한 사람만 부르는 news-summary로 따로 준다). 뉴스 검색 서버가 꺼지면 `news`만 `null`이고 200 |
| `GET /instruments/{market}/{symbol}/news-summary` | AI 뉴스 요약(아래). 로그인 필요(아니면 403). 요청 때 만들고 종목마다 한 시간에 한 번만 Claude를 부른다. 못 만든 경우도 200이고 `summary`가 `null`, `reason`으로 까닭을 준다. 없는 종목은 404 |
| `GET /instruments/{market}/{symbol}/commentary` | AI 종목 해설(아래). 로그인 필요(아니면 403). 상세를 열 때 만들고 그 종목 점수 기준일마다 한 번. 점수 기준일이 없으면 503, 없는 종목 404 |
| `GET /news/briefing?market=kr\|us` | 시장 AI 뉴스 브리핑(아래). 로그인 없이 호출(시장마다 한 시간에 한 번만 만들어 호출 수가 성공 기준 하루 48번으로 정해져 있다). 못 만든 경우도 200이고 `summary`가 `null`. `market`이 `kr`·`us`가 아니면 400 |
| `GET /news/topics?scope=market\|mine` | 워드 클라우드의 토픽 낱말(아래, 계산은 4.4). `market`(기본)은 로그인 없이 호출, `mine`(보유·즐겨찾기 종목)은 로그인 필요. 낱말을 못 내도 200이고 `results`가 빈 배열. `scope`가 둘이 아니면 400 `fields`, ES가 꺼지면 503 |
| `GET /news/topics/articles?scope=&word=` | 토픽 낱말 하나가 제목에 든 기사(아래). `scope`와 로그인 규칙은 news/topics와 같다. `word`는 news/topics가 준 `text` 그대로(대소문자는 가리지 않는다). 지금 회차의 낱말이 아니면 404, ES가 꺼지면 503 |
| `GET / POST / DELETE /watchlist` | 즐겨찾기(화면 이름. 종목의 '관심도'와 헷갈리지 않게 API 이름 watchlist와 다르게 부른다). 로그인 필요(비로그인 403). `POST`·`DELETE`는 본문 `{market, symbol}`이고 바뀐 뒤 전체 목록 `[{market, symbol, name}]`(넣은 순서)을 준다. 새로 넣으면 201, 이미 있으면 200, 없는 종목 `DELETE`도 200. 없는 종목은 400 `fields.symbol`(`DELETE`는 상장폐지 종목도 찾는다). 동시에 같은 종목을 넣어도 한 행. 한 사람 100개까지 |
| `GET /clusters/tree` | 두 시장 군집이 다 있는 최신 `as_of`(1장 기준일)의 군집 트리(아래). 로그인 없이 호출, 10분 캐시(키에 `as_of`). 트리 노드가 없으면 503 |
| `GET /market/sentiment` | 시장마다 가장 최근 날짜의 3.10 시장 심리 지수(아래). 로그인 없이 호출. 한 시장만 있으면 다른 시장은 `null`, 둘 다 없으면 503 |
| `GET / POST /portfolios`, `PATCH / DELETE /portfolios/{id}` | 포트폴리오 목록(만든 순서 `[{id, name, updated_at}]`)·만들기(본문 `{name}`, 201)·이름 바꾸기·지우기(204, 보유와 스냅숏도 함께 지운다). 로그인 필요. 이름은 앞뒤 공백을 지우고 1~30자, 같은 이름은 400 `fields.name`. 남의 포트폴리오 id는 404 |
| `GET /portfolio` | 저장된 보유 자산과 평가 결과. 로그인 필요 |
| `PUT /portfolio` | 보유 자산 전체를 바꿔 저장하고 스냅숏을 남긴다(빈 목록이면 전부 지운다). 손절선이 바뀌면 `rule.stoploss` 발행(4.2 손절선 규칙). `from_proposal` 표시 가능 |
| `POST /portfolio/import-csv` | multipart `file`을 읽어 행 목록과 행별 오류만 돌려준다. 저장하지 않고 파일도 남기지 않는다 |
| `POST /portfolio/evaluate` | 저장하지 않은 보유 목록을 받아 3.4의 결과를 준다(주 화면의 실시간 재계산) |
| `POST /portfolio/proposal` | 보유 목록(과 고른 카드)을 받아 3.6의 조정안을 준다 |
| `GET /portfolio/diagnosis?portfolio=` | 저장한 포트폴리오의 AI 진단(4.6). 로그인 필요. 남의 포트폴리오 id는 404, 배치 결과가 없으면 503 |
| `GET /portfolio/allocation-preview?risk_profile=&stock=&bond=&cash=` | 저장 전 비율로 적용 비율·목표 변동성을 미리 본다(3.6). 로그인 없이 호출, 세 비율은 함께 주거나 모두 뺀다(빼면 저장 비율 또는 템플릿). 시장 몫은 저장 포트폴리오로, 없으면 반반. 응답 `{applied, target_sigma, sentiment, market_share}` |
| `POST /portfolio/curation` | 보유 목록을 받아 3.5의 큐레이션을 준다. 주 화면은 쓰지 않는다(카드 묶음은 조정안 `cards`, 5.3의 8번) |
| `GET /portfolio/performance?benchmark=&from=` | 3.8의 시계열과 요약값(아래). 로그인 필요 |
| `GET /portfolio/performance/summary?benchmark=&from=` | 같은 조건의 AI 성과 요약(4.6). 로그인 필요 |
| `POST /portfolio/benchmark` | 보유 목록과 벤치마크를 받아 3.8의 비교표를 준다(아래). 로그인 필요 |
| `GET /simulations?risk_profile=` | 3.8 주기별 시뮬레이션 목록. 로그인 없이 호출, 페이지 없이 전부(최대 27행). 관리(`managed`) 행만, 성향(stable, neutral, aggressive) → 시드 → 주기 순. `risk_profile`은 선택이고 모르는 값은 400 `fields`. 응답 `{results: [{id, risk_profile, seed_krw, check_months, start, end, summary}], method: "sim@1"}` |
| `GET /simulations/{id}?benchmark=` | 시뮬레이션 하나의 시계열·점검 기록·심리 지수(아래). 로그인 없이 호출. 없는 id와 조정 안 함 행은 404, `benchmark`는 성과 API와 같다 |
| `GET /simulations/dca?market=&symbol=&start=&mode=&amount=&benchmark=` | 3.8 적립식 시뮬레이션(아래). 로그인 없이 호출, 요청 때 계산. `start`는 `YYYY-MM`, `mode`는 `share / amount`, `amount`는 `amount`일 때만 1만~1억 원 정수. 종목이 없으면 400 `fields.symbol`, 형식이 틀리면 400 `fields`(`mode`·`start`·`amount`), 고른 달부터 그 종목 시세가 없으면 400 `fields.start`, 종목 표에 없으면 404, 첫 매수일에 벤치마크 시세가 없으면 503 |
| `GET /feed` | 개인화 뉴스·공시(4.4). 로그인 필요. 응답 `{results: [{type: news / disclosure, market, symbol, name, title, description, url, published_at, doc_id, score, symbols: [{market, symbol, name}]}], fallback, summary, method: "feed@1"}`(`summary`는 4.4 피드 요약, 보유·즐겨찾기가 없으면 `null`). 최대 30건. ES가 꺼지면 503 |
| `GET /ranking/attention` | 관심도 랭킹(4.4). 로그인 없이 호출 가능. 응답 `{results: [{market, symbol, name, count_24h, ratio}], as_of, method: "attention@1"}`(`as_of`는 집계 창의 끝, KST ISO). ES가 꺼지면 503 |
| `POST /events` | 활동 로그. 로그인 필요. 본문 `{event: open_news / open_disclosure, market, symbol, doc_id?}` → 201 `{}`, 없는 종목·모르는 event는 400 `fields`. `feed_userevent` 표에 저장하고, 커밋 뒤 서버가 `user_key`와 행 `id`를 붙여 `user.event`(2.6)로도 보낸다. 보내기 실패는 응답을 바꾸지 않는다(Kafka가 없는 `service` 프로필에서도 201). 피드의 누른 횟수(4.4)는 표에서 센다 |
| `GET /alerts`, `PATCH /alerts/{id}` | 알림 내역, 읽음 처리. `GET`은 로그인 사용자의 최근 알림 배열 `[{id, type, payload, created_at, read_at}]`(`created_at` 내림차순, 최대 50건). 한 건의 모양은 WebSocket 메시지와 같다(4.5). `PATCH`는 본문 없이 `read_at`을 지금으로 채우고 그 한 건을 돌려준다(이미 읽은 건은 처음 읽은 시각 그대로, 남의 알림은 404) |

`GET /instruments/{market}/{symbol}/digest` 응답:

```json
{"news": {"count_24h": 12, "count_7d": 30, "ratio": 3.0, "latest_at": "2026-12-15T09:02:00+09:00",
          "stories": [{"title": "…", "url": "…", "doc_id": "…", "market": "kr", "symbol": "000660", "count": 17,
                       "symbols": [{"market": "kr", "symbol": "000660"}]}]},
 "disclosures": {"days": 30, "count": 4, "latest": {"filed_at": "...", "title": "분기보고서"},
                 "events": [{"event_type": "dilution", "count": 2, "latest": {"filed_at": "...", "title": "유상증자결정"}}]},
 "as_of": "2026-12-15T01:00:00+09:00", "method": "digest@1"}
```

- 뉴스 건수의 창 끝(`as_of`)은 관심도 랭킹과 같은 직전 01시 회차라 배수가 랭킹과 같다. `count_7d`는 `as_of`까지 7일. `ratio`는 랭킹과 같은 계산이고, 최근 24시간 5건 미만이거나 직전 7일이 7건 미만이면 `null`(수집을 막 시작한 종목은 직전 7일이 0에 가까워 배수가 수백 배로 튄다). `latest_at`은 창과 무관한 가장 최근 기사 시각.
- 공시는 지금부터 30일. `events`는 `event_type`(2장 자체 분류)이 있는 것만 종류별 건수와 가장 최근 건.

`GET /instruments/{market}/{symbol}/news-summary` 응답(설계 `docs/superpowers/specs/2026-12-21-news-llm-summary-design.md`):

```json
{"summary": "- …\n- …\n- …", "reason": null, "count": 42, "from": "…", "to": "…",
 "generated_at": "2026-12-21T09:05:00+09:00", "model": "…", "method": "news-summary@1", "min_count": 5,
 "sources": [{"title": "…", "url": "https://…", "doc_id": "…", "count": 7}, {"title": "…", "url": "https://…", "doc_id": "…", "count": 1}]}
```

- `summary`는 많이 다뤄진 소식 세 개까지 `- `로 시작하는 한 줄 한 문장(50자 안쪽)씩이고, 화면은 줄마다 목록 항목으로 그린다(2026-12-21 바뀜: 한 문단은 읽기 어려웠다).
- 입력은 창 끝까지 24시간 기사(최신 300건)를 4.3 `stories` 규칙으로 묶은 대표 제목과 기사 수, 묶음에 들지 않은 최근 기사 8건의 제목·설명뿐이다(태그·HTML 엔티티는 지운다). 서로 다른 기사가 5건 미만이면 부르지 않는다(`reason: "few_articles"`).
- `sources`는 요약의 근거 기사다(SSAFY 과제 F1308). 프롬프트에 넣은 기사를 넣은 순서 그대로 준다: 묶음마다 대표 기사 하나(`count`는 같은 이야기 기사 수), 이어서 묶음에 들지 않은 최근 기사(`count` 1). `title`은 태그·HTML 엔티티를 지운 제목, `url`은 원문 링크, `doc_id`는 기사 ID다. `summary`가 `null`이면 `[]`이다. 화면은 요약 아래에 '근거 기사 n건'으로 접어 두고 링크는 새 탭으로 연다. 종목 요약의 근거 링크를 누르면 다른 기사 링크처럼 `open_news`(그 종목, `doc_id`)를 남긴다. 브리핑 근거는 한 종목에 묶이지 않아 남기지 않는다.
- **매시 HH:20**에 새 회차가 시작하고, 창은 그 시각 정각까지 24시간이다(`hourly_news`가 매시 05분에 돌아 받고 색인할 시간을 둔다. 2026-12-21 바뀜: 전에는 02시 경계로 하루 한 번). 응답 `from`·`to`가 창이다. 캐시 키는 종목과 창 끝 시각이고 다음 회차에 사라진다. 같은 종목을 동시에 열면 한 요청만 부르고 나머지는 최대 8초 기다린다.
- 하루 호출 상한(`NEWS_SUMMARY_DAILY_LIMIT`, 기본 1000, news-briefing·commentary·diagnosis와 함께 센다. commentary·diagnosis는 그 70%까지만 써서 대체 문장이 없는 news-summary·news-briefing 몫을 남기고, 막힌 시도는 세지 않는다)을 넘으면 `reason: "daily_limit"`이다. 하루는 **02시 KST**부터 센다. `few_articles`는 Claude를 부르지 않아 1시간만 캐시한다. 한 사용자는 시간당 60번까지 부른다(넘으면 429, 상한을 한 계정이 다 쓰지 못하게). 이미 캐시된 요약을 받는 요청은 세지 않는다.
- 프롬프트는 1장 표현 원칙(매수·매도 권유, 저평가·고평가 판정, 목표가, 전망 금지)을 넣고, 응답의 줄마다 금지어(`feed/summary.py`의 `BANNED`: 권유형('매수하세요'·'매수 추천'·'매도 의견'·'사야'·'매수해야'·'비중을 줄이세요' 등), 저평가·고평가, 목표가·목표주가, '주가 전망'·'반등할 것' 같은 주가 전망 표현. '매수'·'매도'·'추천' 낱말 하나만으로는 막지 않아 '순매수'·'공개매수'는 통과한다, 2026-12-22)를 검사해 걸린 줄만 뺀다. 남는 줄이 없거나 400자를 넘거나 길이 한도에서 잘렸으면 버린다. 금지어·길이로 버린 결과는 같은 기사로 다시 불러도 대개 또 걸려 `reason: "unavailable"`로 그 회차 동안 캐시한다. 시간 초과(15초)·오류·키나 모델이 비었음·뉴스 검색 서버 꺼짐은 `reason: "unavailable"`이고 캐시하지 않으며, 그 종목은 10분 동안 다시 부르지 않는다(Claude 호출 실패는 하루 상한에서 되돌린다). 같은 회차의 동시 요청은 기사 조회 전에 잠금으로 막는다.
- 설정은 `.env`의 `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`(코드에 기본 모델이 없다. 운영은 `claude-haiku-5-5`, 생각 끔·effort low, 재시도 없음. 생각 끄기를 받지 않는 모델(Sonnet 5.5·Opus 5.5 등)로 바꾸면 늘 `unavailable`이다), `NEWS_SUMMARY_DAILY_LIMIT`. 2026-12-22 OpenAI에서 바꿨다. 키는 응답·로그에 남기지 않는다.

`GET /news/briefing?market=kr|us` 응답(설계 `docs/superpowers/specs/2026-12-21-market-briefing-design.md`):

```json
{"summary": "- …\n- …\n- …", "reason": null, "count": 467, "from": "2026-12-20T14:00:00+09:00",
 "to": "2026-12-21T14:00:00+09:00", "generated_at": "…", "model": "…", "method": "news-briefing@1", "min_count": 20,
 "market": "kr", "capped": false, "sources": [{"title": "…", "url": "https://…", "doc_id": "…", "count": 25}]}
```

- 창은 news-summary와 같다(매시 HH:20 회차, 그 시각 정각까지 24시간). 그 시장 기사 중 제목에 종목 이름이 있는 것(`title_hit`. 설명에만 이름이 스친 국내 기사가 미국 칸에 오르지 않게 한다. 최신 3,000건, 제목만. 3,000건에서 잘렸으면 `capped: true`이고 출처 줄이 '최근 기사(24시간 중 일부)'라고 쓴다)를 `stories` 규칙으로 묶어 기사가 많은 이야기 8개의 대표 제목·기사 수·관련 종목 이름(최대 3개)만 보낸다. 대표 제목이 금지어에 걸리는 이야기(증권사 목표가·투자 의견 기사 등)는 빼고 다음 이야기로 채운다. 서로 다른 기사가 20건 미만이거나 묶인 이야기가 없으면 부르지 않는다(`reason: "few_articles"`).
- 회차, 동시 요청 잠금, 하루 호출 상한(news-summary와 함께 센다), 금지어·잘림·실패 처리, 캐시는 news-summary와 같다. 요약은 많이 다뤄진 이야기 세 개까지 `- `로 시작하는 한 줄 한 문장(50자 안쪽)씩 시키고(화면은 줄마다 목록 항목으로 그린다), 글자 상한은 250자, 응답 토큰은 250이다. `sources`는 프롬프트에 넣은 이야기마다 대표 기사 하나(`count`는 그 이야기 기사 수)이고 나머지 규칙은 news-summary와 같다.

`GET /news/topics` 응답:

```json
{"results": [{"text": "수소전기", "count": 52, "prev": 5}, {"text": "HBM4", "count": 5, "prev": 3}],
 "count": 899, "reason": null, "scope": "market", "from": "2026-12-21T10:00:00+09:00",
 "to": "2026-12-22T10:00:00+09:00", "capped": false, "method": "news-topics@1"}
```

- `results`는 기사 많은 순 최대 45개다. `text`는 기사 제목에 쓰인 표기 그대로, `count`는 그 낱말이 제목에 든 오늘(창 안) 기사 수, `prev`는 평소 구간(창 끝에서 3일을 띄운 그 앞 30일, 4.4)에 그 낱말이 제목에 든 기사 수(색인 전체)다. 화면은 `count`로 글자 크기를 정하고 낱말의 뜻을 풀이하지 않는다.
- 응답의 `count`는 창 안의 서로 다른 기사 수다. `reason`은 낱말을 낼 수 없는 까닭이고 지금은 `few_background`(평소 구간 기사가 1,000건 미만이라 평소 비율을 믿을 수 없다) 하나다. 기사가 적어 낱말이 없을 때는 `reason` 없이 `results`만 빈다.
- 창은 news/briefing과 같다(매시 HH:20 회차, 그 시각 정각까지 24시간). `market`은 브리핑과 같은 기사(국내·미국을 합쳐, 제목에 종목 이름이 있는 것, 시장마다 최신 3,000건), `mine`은 보유(모든 포트폴리오) ∪ 즐겨찾기 종목의 기사 중 제목에 종목 이름이 있는 것(최신 1,000행)을 쓴다. `mine`의 `count`·낱말별 `count`는 내 종목 기사로 세고, 낱말을 고르는 기준은 시장 전체다(4.4). 그 건수에서 잘렸으면 `capped: true`. 보유·즐겨찾기가 없으면 `results`가 빈다.
- 회차마다 처음 부를 때 만들어 다음 회차까지 캐시한다. `mine`의 캐시 키는 사용자가 아니라 종목 구성이라 보유·즐겨찾기를 바꾸면 바로 새로 만든다. ES 오류는 캐시하지 않는다.

`GET /news/topics/articles` 응답:

```json
{"results": [{"title": "…", "url": "…", "published_at": "…", "doc_id": "…",
              "symbols": [{"market": "kr", "symbol": "005380", "name": "현대자동차"}]}],
 "word": "수소전기", "scope": "market", "to": "2026-12-22T10:00:00+09:00"}
```

- news/topics가 그 낱말을 센 바로 그 기사들이다(최신순 최대 30건, 같은 회차 캐시에서 꺼낸다). 그래서 `count`가 30 이하면 건수가 같다. `symbols`는 그 기사가 걸린 종목 모두다. 회차가 바뀌어 낱말이 구름에서 빠졌으면 404이고 화면은 news/topics를 다시 받는다.

`GET /instruments/{market}/{symbol}/commentary` 응답(설계 `docs/superpowers/specs/2026-12-22-ai-commentary-diagnosis-design.md`):

```json
{"lines": ["위험 점수 대부분이 가격이 크게 출렁이는 데서 나오고, 재무나 유동성 쪽 부담은 크지 않은 편입니다.",
           "같은 업종 안에서도 출렁임이 큰 축이라 업황 소식에 더 민감하게 움직일 수 있습니다.",
           "최근 한 달 사이 희석성 공시가 있어 주식 수가 늘어나는 점도 함께 볼 부분입니다."],
 "source": "llm", "reason": null, "as_of": "2026-12-19", "generated_at": "2026-12-22T09:12:03+09:00",
 "model": "…", "method": "commentary@2"}
```

- 서버가 사실 글을 만들어 LLM에 주고, LLM은 화면에 이미 보이는 점수·비율을 다시 읽지 않고 그 숫자가 뜻하는 위험의 성격(어느 갈래가 점수를 끌어올리는지, 업종 안에서 어떤 편인지, 공시·기사·추세가 무엇을 더하는지)을 옆에서 짚어 주는 존댓말로 해석한다(2026-12-22 사용자 결정, 사실 글에 없는 사실·이름·원인은 쓰지 않는다). 종목 이름은 화면과 같은 짧은 이름이다(`market/names.py`, `frontend/src/stocks.js`의 `shortName`과 같은 규칙). 사실은 그 종목 점수 기준일(`as_of`)의 값을 서버가 말로 푼 것이다. 숫자를 주면 그대로 읽어서(2026-12-22 실제 호출로 확인) 숫자는 넣지 않는다: 등급 이름, 네 갈래의 위험 수준('유동성 위험 낮음'처럼 '위험'을 붙인다. 70 이상 높음·40 이상 중간·그 밖 낮음), 희석성 공시 페널티(`s_event`, 3.2)가 있으면 '최근 한 해 희석성 공시로 위험 점수에 페널티가 더해짐'(페널티는 0~100 갈래가 아니라 수준으로 읽지 않는다), 거래정지 여부, 예측 변동성과 같은 업종 중앙값의 비(1.3배 이상 '훨씬 크게', 1.05배 넘게 '조금 더 크게', 0.95배 이상 '비슷하게', 0.75배 넘게 '조금 덜', 그 밖 '훨씬 덜'. 업종 중앙값이 없으면 화면 변동성 단계 경계로 잔잔한 편·보통·큰 편), 200일 이동평균 대비 위치(20% 이상 크게·5% 이상 조금·그 밖 살짝, 며칠째·몇 주째·몇 달째·한 해 넘게), 최근 한 달 주의 공시 종류(여러 건이면 '여러 건', `digest`와 같다), 기사량(`digest`와 같은 01시 회차 창의 평소 대비 배수를 '평소보다 크게 많음'(2배 이상)·'다소 많음'·'평소 수준'·'적음'으로. 해설은 점수 기준일마다 바뀌고 창은 02시에 먼저 넘어가므로 'n월 n일 01시까지 24시간'처럼 창 끝을 적는다. 매시 바뀌는 대표 제목은 넣지 않는다, 무슨 소식인지는 news-summary가 맡는다)다. 숫자 검사가 사실 글에 없는 숫자가 든 줄을 빼므로 문장에는 이름 속 숫자('200일 이동평균', 'KODEX 200')와 창 끝 날짜만 남는다. 문장은 '~습니다'로 끝낸다. PER·PBR 백분위는 판정으로 읽혀 넣지 않는다.
- `lines`는 세 줄 안쪽 한 줄 한 문장(90자 안쪽을 부탁하고, 세 줄 합쳐 450자를 넘으면 버린다)이고 화면은 이어 붙여 한 문단으로 보여 줘도 된다. LLM 답의 줄마다 금지어(news-summary와 같은 `BANNED`)와 숫자를 검사해 걸린 줄만 뺀다. 숫자 검사는 줄의 숫자가 모두 사실 글에 있어야 통과이고, 줄 숫자의 자릿수로 반올림해 같으면 같은 숫자다(12.34 → 12.3). 단위 환산은 같게 보지 않는다.
- `source`는 `llm` 또는 `rule`이다. 키·모델이 비었거나 10분 쉼·Claude 호출 실패·하루 상한이면 같은 사실로 만든 고정 문장(`rule`: 점수에서 가장 큰 몫(갈래 값÷값이 있는 갈래 수와 희석성 공시 페널티 중 큰 것, 총점이 갈래 평균+페널티라서), 사실 글과 같은 경계의 업종 비교(업종 중앙값이 없으면 잔잔한 편·보통·큰 편), 최근 한 달 주의 공시나 '평소 수준'이 아닌 기사량·200일선 위아래 중 하나)을 주고 10분만 캐시해, 풀리면 LLM 문장으로 바뀐다. LLM 답의 모든 줄이 걸렸으면 고정 문장을 그 기준일 동안 캐시한다.
- 캐시 키는 종목과 점수 기준일이다. 국내는 18:30 배치, 미국은 08:00 배치 뒤 처음 연 사람이 새로 만든다. 주말·휴장일에는 앞 거래일 해설이 이어진다. 그 기준일 점수가 없거나 총점이 비면(신규 상장·자료 부족·일부 ETF) 부르지 않고 `lines: null`, `reason: "no_score"`(1시간 캐시).
- 하루 호출 상한과 잠금·쉼은 news-summary와 함께 쓴다. 한 사용자는 새로 만드는 요청을 시간당 60번까지 부른다(캐시 적중은 세지 않는다). 해설은 다음 점수 기준일까지 캐시되므로 '최근 24시간'이 든 줄은 뺀다(프롬프트로도 사실 글의 기간 표기를 그대로 쓰게 한다).

- `stories`: 지금부터 24시간 기사(최신 300건)의 제목을 비슷한 것끼리 묶어, 기사가 2건 이상인 묶음을 많은 순으로 3개. 낱말(한글·영문·숫자 2자 이상)이 2개 이상 겹치고 겹친 수가 짧은 제목 낱말 수의 절반 이상이면 같은 묶음이다. 한 종목 제목의 30%(그리고 5번)를 넘게 나오는 낱말(그 종목 이름 등)은 그 종목 기사에서 묶는 근거로 쓰지 않는다(종목마다 센다). 한 기사가 여러 종목에 색인돼도(`doc_id`가 같음) 1건으로 센다. 대표는 묶음의 가장 최근 기사이고 제목은 원문 그대로이며, `market`·`symbol`은 그 기사의 종목, `symbols`는 묶음에 든 종목(기사 많은 순)이다. 응답은 종목마다 1분 캐시한다(뉴스 검색 서버가 꺼진 응답은 캐시하지 않는다). 건수가 0인데 `latest_at`이 `as_of` 뒤면 화면은 '그 뒤 새 기사가 있습니다'로 쓴다. LLM 요약 대신 고른 방법이고, 낱말 빈도(`significant_text`)는 조사·숫자가 섞여 쓰지 않았다(2026-12-15).
- 화면 문장은 이 숫자를 옮긴 사실만 쓴다(기사 내용을 해석하지 않는다).

`GET /market/sentiment` 응답(`indicators`는 늘 이 여섯 개, 이 순서. 국내 `junk`는 `null`):

```json
{"kr": {"date": "2026-12-04", "score": 38.2, "score_5d": 41.0, "zone": "fear",
        "indicators": [{"key": "momentum", "score": 20.0}, {"key": "strength", "score": 35.5},
                       {"key": "breadth", "score": 44.1}, {"key": "volatility", "score": 30.0},
                       {"key": "junk", "score": null}, {"key": "safe_haven", "score": 61.2}],
        "method": "sent@1"},
 "us": null}
```

`GET /instruments/{market}/{symbol}`의 `recommend`(국내, 위·미국, 아래):

```json
"recommend": {"total": 68.1, "branches": [{"key": "trend", "score": 80.0, "weight": 1.0},
  {"key": "momentum", "score": 65.0, "weight": 1.0}, {"key": "earnings", "score": null, "weight": 1.0},
  {"key": "value", "score": 77.4, "weight": 1.0}], "situations": ["ma_breakout"], "ema": false,
  "as_of": "2026-12-01", "method": "rec4@1"}
"recommend": {"total": 72.5, "branches": [{"key": "trend", "score": 80.0, "weight": 1.0},
  {"key": "momentum", "score": 65.0, "weight": 1.0}, {"key": "earnings", "score": null, "weight": 1.0}], "situations": ["ma_breakout", "earnings_growth"], "ema": false,
  "as_of": "2026-12-01", "method": "rec3@1"}
```

- `branches`는 `trend`(s_trend), `momentum`(s_momentum), `earnings`(s_earnings), `value`(s_value) 순서의 목록이다. 미국 종목은 가치 갈래를 싣지 않아 셋이다(화면은 `copy.js`의 `US_BRANCHES_NOTE`). 값이 없는 갈래는 `score: null`로 남긴다.
- `situations`는 3.9 상황 키의 목록(없으면 `[]`)이고 화면 문장은 `rationale.js`에서 찾는다(5.5). 추천 배치는 위험 점수와 따로 돌아 `as_of`가 다를 수 있다.

`GET /clusters/tree` 응답:

```json
{"as_of": "2026-12-04", "method": "cluster@2",
 "styles": [{"id": "gs-1", "name": "고변동 반도체·전자/에너지", "size": 400, "parents": ["gp-1"]}],
 "parents": [{"id": "gp-1", "name": "고변동 국내 반도체·전자 대형주", "hub": {"market": "kr", "symbol": "005930", "name": "삼성전자"}, "size": 120,
   "style": "gs-1",
   "children": [{"id": "g-3", "name": "반도체 · …", "hub": {"market": "kr", "symbol": "005930", "name": "삼성전자"},
     "size": 40, "cohesion": 0.31, "kind": "industry", "markets": {"kr": 12, "us": 28}, "score": 41.5, "score_n": 38,
     "sigma": 0.452, "sigma_n": 38, "change_1d": -0.012, "change_1d_n": 38,
     "members": [{"market": "kr", "symbol": "005930", "name": "삼성전자", "role": "hub", "fit": 0.41, "cap": 4.2e14, "price_krw": 71000}],
     "links": [{"a": 0, "b": 3, "corr": 0.512}], "near": [{"id": "g-5", "corr": 0.21}]}]}],
 "fallback": [{"id": "kr-sector-금융", "market": "kr", "sector": "금융", "size": 30,
   "top": [{"market": "kr", "symbol": "105560", "name": "KB금융"}]}]}
```

- `styles`는 3.5의 5번 최상위(스타일) 묶음이고 `size`는 소속 상위의 합, `parents`는 소속 상위 ID(크기 순)다. 스타일 행이 없는 `as_of`면 `[]`이고 상위의 `style`은 `null`이다. `size`는 핵심·약한 소속을 합한 종목 수이고 상위는 하위의 합이다. 상위·하위·업종 가지 모두 `size` 내림차순, 같으면 `id` 순. `members`는 핵심 소속을 원화 시가총액 순으로 최대 20개이고 `fit`은 3.5의 5번 대표성, `cap`은 원화 시가총액, `price_krw`는 한 주의 마지막 종가를 원화로 바꾼 값이다(둘 다 없으면 `null`). `links`의 `a`·`b`는 `members` 번호이고 `near`는 비슷한 다른 하위 군집이다(3.5의 5번, 없으면 빈 목록). `fallback`은 군집에 못 든 종목의 업종 가지로 `top`이 시가총액 상위 5개다. 보유 종목 표시는 화면이 `evaluate` 결과와 맞춘다.
- `score`는 하위 군집의 핵심·약한 소속(ETF 제외) 중 시장별 최신 종목 위험 점수가 있는 종목의 중앙값이고 `score_n`은 그 수다. 하나도 없으면 `null`·0이다. `sigma`는 같은 소속의 예측 변동성(연율, 점수와 같은 시장별 `as_of`) 중앙값, `change_1d`는 시장별 점수 `as_of`와 그 시장의 앞 거래일 종가로 낸 등락률의 중앙값(두 날 중 하나라도 종가가 없는 종목은 뺀다)이고 `_n`은 각각 값이 있는 종목 수다. 군집 탐색 화면(5.2 `/clusters`)은 묶음 원을 `sigma`의 고정 5단계(30% 미만 / 30~40 / 40~50 / 50~65 / 65% 이상, 경계값은 위 단계) 색으로 칠한다. 상대 등분이 아니라 고정 경계라 달이 바뀌어도 같은 색이 같은 변동성이다(2026-12 하위 묶음 52개는 23~79%).

`POST /portfolio/evaluate` 요청과 응답:

```json
{"holdings": [{"market": "kr", "symbol": "005930", "quantity": 10},
              {"cash_currency": "KRW", "quantity": 1000000}],
 "risk_profile": "neutral"}
```

```json
{"as_of": {"kr": "2026-11-17", "us": "2026-11-16"}, "method": "lgbm@1+lw@1+cluster@2+sector_fallback",
 "total_krw": 1730000, "sigma_p": 0.152, "monthly_loss_krw": 122000, "monthly_avg_loss_krw": 59000,
 "price_range_krw": [1612000, 1856000], "effective_n": 1.95, "diversification": 0.0,
 "profile": {"target_sigma": 0.14, "asset_limit": 0.30, "cluster_limit": 0.50},
 "warnings": [{"type": "sigma_over_target"}, {"type": "cluster_over_limit", "cluster_id": "g-7"},
              {"type": "allocation_off", "group": "stock", "current": 0.42, "applied": 0.61}],
 "allocation": {"base": {"stock": 0.55, "bond": 0.30, "cash": 0.15},
                "applied": {"stock": 0.61, "bond": 0.30, "cash": 0.09},
                "current": {"stock": 0.42, "bond": 0.0, "cash": 0.58},
                "sentiment": {"score": 21.3, "zone": "extreme_fear", "markets": {"kr": 21.3, "us": null}},
                "market_share": {"kr": 1.0, "us": 0.0}},
 "assets": [{"market": "kr", "symbol": "005930", "name": "삼성전자", "value_krw": 730000,
             "weight": 0.42, "sigma": 0.36, "risk_share": 1.0, "color_ratio": 2.38,
             "cluster_id": "g-7", "role": "hub", "score": 38, "fallback": false}],
 "clusters": [{"cluster_id": "g-7", "name": "반도체 · …", "weight": 0.42, "risk_share": 1.0,
               "hub": {"market": "kr", "symbol": "005930", "name": "삼성전자"},
               "parent_id": "gp-2", "parent_name": "반도체 · …"}]}
```

- 로그인 없이 호출한다. `risk_profile`(선택)이 없으면 로그인 사용자의 값, 비로그인이면 `neutral`. IP마다 분당 300회까지(넘으면 429). 주 화면은 200ms 디바운스라 입력 간격이 200ms를 넘으면 입력마다 부르므로, 1분 내내 고쳐도 닿지 않는 값이다.
- `assets[]`에는 위 예시 외에 `currency`, `asset_class`, `risk_bucket`, `price`(최신 종가, 현지 통화), `quantity`가 있다. 종목 행에는 `trend_down`도 있다: 최신 추천 점수의 상황 키에 `ma_breakdown`(3.9)이 있으면 `{"ema": bool}`, 아니면 `null`(설계 6.6, 주 화면은 경고 칸 아래 '보유 종목 하락 전환'에 사실 문장으로 단다). 종목 행의 `risky`는 3.6 3번의 위험 종목이면 이유 코드 목록(조정안 `risky[].reasons`와 같은 함수), 아니면 `null`이다(편집 서랍이 조정안 전에 경고한다). 현금 행은 `market`·`symbol`·`name`·`price`·`score` 대신 `cash_currency`를 가진다. 금액(`*_krw`)은 원 단위 정수다.
- 군집(3.5)이 생기기 전에는 6번 대체 묶음을 쓴다. 업종이 있는 주식은 `"{market}-sector-{업종}"`(이름은 업종명), ETF·현금은 `"asset-{asset_class}"`, 시장 전체 지수 ETF는 `"asset-index"`(이름은 `null`, 화면이 붙인다). 이때 `method`에 `sector_fallback`이 붙는다.
- 입력 오류는 400이고 `fields.holdings`의 같은 자리에 그 행의 오류를 둔다: `{"detail": "...", "fields": {"holdings": [{}, {"symbol": ["없는 종목입니다."]}]}}`. 같은 자산이 두 번 있으면 두 번째 행에 `symbol`(현금은 `cash_currency`) 오류를 둔다. 시장 기준일 전 1년 안에 종가가 없는 종목도 그 행의 `symbol` 오류(`시세가 없는 종목입니다.`)다. 목록 전체의 오류(목록이 아님, 빈 목록, 100행 초과)는 행 검사보다 먼저 하고 `{"holdings": ["..."]}`로 준다. 수량은 0보다 크고 10¹⁵ 이하인 유한한 수다. 수량이 아주 작아 평가액 합계가 0이 되면 `{"holdings": ["평가액 합계가 0입니다. 수량을 확인해 주세요."]}`.
- `warnings`의 자산·군집 한도는 `asset-index` 묶음(3.6 시장 전체 지수 ETF)을 보지 않는다. `clusters[]`에는 그 묶음도 위험 기여와 함께 나온다. `asset_over_limit`은 종목이면 `market`·`symbol`, 현금(달러 현금은 환율 변동성이 있다)이면 `cash_currency`를 가진다. `allocation_off`는 자산군(`stock / bond / cash`)과 현재·적용 비율을 가진다.
- `profile.target_sigma`는 3.6의 계산값(시장 몫 × 지수 예측 변동성 × 배수)이다. `allocation`은 기준 비율(`base`), 적용 비율(`applied`), 지금 비율(`current`), 심리 지수(`sentiment.score`는 시장 몫으로 섞은 F, `zone`은 3.10 구간, `markets`는 시장별 `score_5d`이고 없거나 오래되면 `null`), 시장 몫이다. 지수 ETF(069500·SPY)를 읽을 수 없으면 503이다.
- 보유한 시장의 예측이나 환율이 아직 없으면 503 `{"detail": "배치 결과가 아직 없습니다."}`.
- 묶음(`cluster_id`)은 `batch_cluster`에서 두 시장에 다 있는 가장 최근 `cluster@2` `as_of`에서 읽고(두 시장이 `g-` 번호를 함께 써서, 한 시장만 적재된 날을 쓰면 다른 실행의 같은 번호가 한 묶음이 된다), 그 표에 없는 자산은 위의 대체 묶음을 쓴다. 그런 공통일이 없으면 모든 자산이 대체 묶음이다. 군집 트리(`/api/clusters/tree`)·proposal·curation도 같은 날을 쓴다(10분 캐시 하나를 함께 읽는다). 약한 소속과 군집에 붙은 ETF도 같은 묶음이다. `assets[].role`은 `hub / core / weak / etf`(대체 묶음·현금은 `null`), `clusters[]`의 `hub`(보유 여부와 상관없는 그 군집의 중심 종목)·`parent_id`·`parent_name`은 대체 묶음이면 `null`이다. 비중 한도와 조정안은 하위 군집 기준이다(상위 군집은 커서 경고가 지나치게 잦아진다). `method`에는 군집을 쓴 자산이 있으면 그 표의 `method`(예: `cluster@2`)를, 대체 묶음을 쓴 자산이 있으면 `sector_fallback`을 붙인다. proposal·curation도 같은 방법으로 묶어 세 응답의 `cluster_id`가 서로 맞는다.
- 실효 군집 수(3.4)는 응답에 넣지 않는다. 필요하면 화면이 `clusters[].weight`로 `1 ÷ Σ w²`를 계산한다.

`POST /portfolio/proposal` 요청과 응답(3.6). 요청은 evaluate에 `cards`(선택, 최대 8개 `[{"market", "symbol"}]`)와 `fill_mode`(선택, `auto`(기본) / `core` / `hybrid` / `stock`, 3.6 1번)를 더한다. 그 밖의 `fill_mode`는 400 `fields.fill_mode`다. `core`면 `cards`를 검사하지도 쓰지도 않는다(후보에 없는 카드여도 400이 아니다). `base_allocation`(선택, `{"stock", "bond", "cash"}` 0~100 정수, 합 100)은 저장된 기준 비율 대신 이번 계산에만 쓰고, `preserve_holdings`(선택, 기본 `false`)는 내 종목 유지 절충안이다(3.6). `new_money_krw`(선택, 1~10¹⁵ 정수)는 추가 투자다(3.6). 범위 밖이거나 `preserve_holdings`와 함께 오면 400 `fields.new_money_krw`다. 입력 오류, 503은 evaluate와 같고, 후보를 읽어 1초 안팎 들어 요청 한도는 큐레이션과 같은 IP마다 분당 10회다.

```json
{"holdings": [{"market": "kr", "symbol": "005930", "quantity": 60}, {"cash_currency": "KRW", "quantity": 1000000}],
 "risk_profile": "neutral", "cards": [{"market": "us", "symbol": "ED"}], "fill_mode": "hybrid"}
```

```json
{"as_of": {"kr": "2026-12-03", "us": "2026-12-02"}, "method": "har@1+lw@1+cluster@2+sector_fallback+rec3@1+erc@1",
 "steps": ["allocation", "concentration"], "nothing_to_do": false, "unresolved": false, "remaining": [],
 "allocation": {"base": {"stock": 0.55, "bond": 0.30, "cash": 0.15}, "applied": {"stock": 0.61, "bond": 0.30, "cash": 0.09},
                "before": {"stock": 0.975, "bond": 0.0, "cash": 0.025}, "after": {"stock": 0.573, "bond": 0.297, "cash": 0.13},
                "sentiment": {"score": 21.3, "zone": "extreme_fear", "markets": {"kr": 21.3, "us": null}},
                "market_share": {"kr": 0.6, "us": 0.4}},
 "target_sigma": 0.448,
 "fill": {"stock": 0, "bond": 11704015, "cash": 4124018}, "fill_mode": null,
 "cards": [{"market": "us", "symbol": "ED", "name": "Consolidated Edison", "cluster_id": "g-12", "cluster_name": "유틸리티 · ED, …",
            "style_name": "저변동 경기소비재/필수소비재", "score": 31.0, "grade": 2, "recommend": {"total": 78.4, "...": "..."}, "price": 98.5,
            "quantity": 8, "amount_krw": 1103200}],
 "alternatives": [{"market": "kr", "symbol": "017670", "cluster_id": "g-30", "cluster_name": "통신 · …", "style_name": "저변동 경기소비재/필수소비재",
                   "score": 28.0, "grade": 2, "recommend": {"total": 70.1, "...": "..."}}],
 "unplaced": [{"group": "stock", "amount_krw": 150000, "reason": "no_growable"}],
 "risky": [{"market": "kr", "symbol": "000000", "name": "…", "reasons": ["rec_risk_over_cap"], "rec_risk_score": 84.0}],
 "before": {"sigma_p": 0.39, "monthly_loss_krw": 7111651, "monthly_avg_loss_krw": 3449410, "max_risk_share": 0.907},
 "after":  {"sigma_p": 0.144, "monthly_loss_krw": 2628559, "monthly_avg_loss_krw": 1274947, "max_risk_share": 0.47},
 "assets": [{"market": "kr", "symbol": "005930", "name": "삼성전자", "currency": "KRW",
             "weight_before": 0.12, "weight_after": 0.04, "quantity_before": 60, "quantity_after": 19, "diff_krw": -8089300},
            {"cash_currency": "KRW", "currency": "KRW", "weight_before": 0.025, "weight_after": 0.13,
             "quantity_before": 1000000, "quantity_after": 5124018, "diff_krw": 4124018},
            {"market": "kr", "symbol": "114260", "name": "KODEX 국고채3년", "currency": "KRW",
             "weight_before": 0.0, "weight_after": 0.21, "quantity_before": 0, "quantity_after": 134, "diff_krw": 8401800}]}
```

- `steps`는 실제로 돈 단계다: 1단계에서 금액이 움직였으면 `allocation`, 2단계가 돌았으면 `concentration`. 둘 다 없으면 `steps: []`이고 `after`는 `before`와 같다. `nothing_to_do`는 `steps`·`risky`·`remaining`이 모두 비었을 때 `true`다.
- `new_money_krw`를 보냈으면 `steps`는 `["new_money"]`이다. `before`와 `weight_before`는 새 돈을 넣기 전 총액, `after`·`weight_after`는 새 돈을 더한 총액 기준이고, `diff_krw`의 합은 새 돈과 같다(행마다 반올림 1원 안).
- `allocation`의 `before`·`after`는 조정 전후 3자산군 비율이다. `target_sigma`는 3.6의 계산값이다. `fill`은 자산군별로 조정 뒤 늘어난 금액(줄었으면 0)이다.
- `fill_mode`는 1단계가 실제로 쓴 채우기 모드(`core` / `hybrid` / `stock`, `auto`를 푼 결과)이고, 주식이 모자라지 않아 채울 것이 없으면 `null`이다. `core`면 `cards`·`alternatives`는 빈 목록이다. 지수 ETF·360750도 `assets` 끝 새 행(가진 행이면 그 행)으로 들어가고, 새 행이면 대체 묶음이라 `method`에 `sector_fallback`이 붙는다.
- `cards`는 1단계의 카드 묶음(3.5 끝 단락)이고 `quantity`·`amount_krw`는 거래 단위로 맞춘 뒤의 최종 수량이다. 카드를 담았으면 `method` 끝에 카드 묶음 비중 방법 `erc@1`(3.5)을 붙인다. 요청에 `cards`가 없으면 서버가 고르고, 있으면 그 순서대로 담고(빈 목록이면 카드 없이 보유 주식을 늘린다), 지금 후보 목록(3.5 거르기)에 없는 카드는 400 `fields.cards[i].symbol`이다. 담은 카드는 `assets` 끝에 `quantity_before: 0`인 행으로 들어간다. `alternatives`는 담지 않은 후보 앞 8개(수익률을 읽지 않아 이름·가격이 없다)로, 화면이 카드를 바꿔 넣을 때 `cards`에 실어 다시 부른다.
- `unplaced`는 채우지 못한 금액이다. `reason: "no_growable"`은 늘릴 보유 주식·채권이 없거나 모두 위험 종목이라, 또는 기준 채권 ETF를 읽을 수 없어 원화 현금에 남긴 금액이고, `"no_krw_cash"`는 쓸 원화가 모자라 처음부터 채울 수 없던 금액이다(달러 현금은 환전을 제안하지 않아 쓰지 않는다). 기준 채권 ETF도 `assets` 끝 새 행으로 들어가고 대체 묶음이라 `method`에 `sector_fallback`이 붙는다.
- `risky`는 3.6 3번의 위험 종목이다. `reasons`는 `suspended`, `insufficient`, `rec_risk_over_cap` 중 걸린 것이고, `rec_risk_score`는 추천용 위험 점수(3.5 3번, 없으면 `null`)다. 화면 문구는 총점과 비교하지 않고 이유로 쓴다.
- `remaining`은 조정 뒤에도 남은 경고이고 evaluate `warnings`와 같은 모양이다(`allocation_off` 포함). `sigma_over_target`에는 `top`(위험 기여 상위 3개, 종목은 `market`·`symbol`, 현금은 `cash_currency`)이 붙는다. 비어 있지 않으면 `unresolved: true`.
- 종목 행은 evaluate처럼 `is_etf`·`asset_class`도 가진다(편집 표가 새 행의 입력 구역을 정한다). '편집 표에 반영'은 표에 없던 카드·기준 채권·원화 현금 행을 끝에 더한다.
- `quantity_after`는 행마다 거래 단위로 맞추고, 남는 금액은 원화 현금에 더한다. `quantity_before`가 정수인 주식·ETF는 1주, 소수인 행(미국 소수점 주식 등)은 사용자가 소수로 거래하는 종목이라 소수 6자리, 달러 현금은 0.01달러가 단위다(달러 현금은 1·2단계가 건드리지 않는다). 소수 행과 달러 현금은 내리고, 정수 주식은 반올림한다(0.5주 이상 남으면 한 주 더). 내리기만 하면 비싼 주식의 자투리가 모두 원화 현금으로 가 1단계에서 맞춘 비율이 허용 폭 밖으로 밀린다(1주 130만 원짜리 1.98주 → 1주면 3%p). 단 그 한 주 값을 남은 원화 현금으로 낼 수 있을 때만 올려 원화 현금이 음수가 되지 않게 하고, 돈이 모자라면 내림이면 0주가 될 행 → 모자란 금액이 큰 행 순서로 올린다. 0주가 된 보유 행도 `quantity_after: 0`으로 남기고, 붙인 카드·기준 채권 행은 0주면 내지 않는다. 수량은 정수면 정수로 낸다. `quantity_before`는 요청 값을 자르지 않고 그대로 낸다. `after`는 거래 단위로 맞춘 수량으로 다시 계산한 값이다. 원화 현금 행이 없었으면 돈이 남을 때 새 행을 넣는다.
- `max_risk_share`는 자산과 묶음의 위험 기여 비율 중 가장 큰 값이다. 금액은 원 단위 정수다.
- 2단계의 '가장 크게 넘는' 대상은 초과량(위험 기여 − 한도)이 가장 큰 자산 또는 묶음이고, 같으면 자산이 먼저(목록 순서)다. 현금군은 줄이지 않는다(원화 현금은 위험 기여가 0이고, 달러 현금을 줄이면 환전 제안이 된다). 한도·목표 판정은 evaluate `warnings`와 같은 함수와 같은 1e-9 허용 오차를 쓰고 '넘는다'(`>`)로 판정한다.
- 자산 한도의 '5개'는 응답 행 수로 센다(붙인 카드·기준 채권·새 원화 현금 행 포함, 3.6).
- 로그인 사용자는 기준 비율(3.6)과 마지막 `from_proposal` 스냅숏(1단계 덜기 순서)을 쓴다. 비로그인은 성향 템플릿과 위험 기여 순 덜기다.

`POST /portfolio/curation` 응답(3.5 큐레이션). 요청, 입력 오류, 503은 evaluate와 같고, 요청 한도는 IP마다 분당 10회다.

```json
{"as_of": {"kr": "2026-12-03", "us": "2026-12-02"}, "method": "har@1+lw@1+cluster@2+rec3@1",
 "sigma_before": 0.152, "over_target": true, "empty_reason": null,
 "items": [{"market": "us", "symbol": "ED", "name": "Consolidated Edison", "currency": "USD",
            "cluster_id": "g-12", "cluster_name": "유틸리티 · ED, …", "parent_id": "gp-4", "parent_name": "유틸리티 · ED",
            "style_name": "저변동 경기소비재/필수소비재", "score": 31.0, "grade": 2,
            "recommend": {"total": 78.4, "branches": [{"key": "trend", "score": 81.2, "weight": 1.0},
                          {"key": "momentum", "score": 74.0, "weight": 1.0}, {"key": "earnings", "score": null, "weight": 1.0}], "situations": ["ma_breakout_volume"], "ema": true,
                          "as_of": "2026-12-02", "method": "rec3@1"},
            "price": 98.5, "quantity": 8, "amount_krw": 1103200, "cash_used_krw": 1000000, "new_money_krw": 103200,
            "weight": 0.118, "sigma_after": 0.141}]}
```

- `items`는 3.5 고르기 순서(시장마다 대표가 큰 칸부터 국내·미국 번갈아)이고 최대 8개다. 대표가 보유 종목인 칸은 없고, 0주이거나 기준선을 못 지키는 후보는 같은 칸의 다음 후보로 넘어가므로 8개보다 적을 수 있고, 맞는 후보가 없거나 `batch_cluster`가 비어 있으면 `[]`다. `[]`일 때만 `empty_reason`이 `"none_found"`이고, 카드가 있으면 `null`이다(남은 현금을 어디에 둘지는 조정안의 비율 맞추기가 정해서, 예전의 "현금 먼저" 사유는 없앴다). 문구는 `copy.js`의 `EMPTY_REASON`.
- `style_name`은 카드가 속한 가지(3.5의 4번)의 이름이다. 스타일 행이 없는 기준일에는 상위 군집 이름, 그것도 없으면 하위 군집 이름이다. `parent_id`·`parent_name`은 상위 군집이 없으면 `null`. `over_target`은 `sigma_before > 목표 × 0.95`.
- `score`·`grade`는 균등 위험 점수(3.2, 표시용)이고 `recommend`는 종목 상세와 같은 모양이다.
- `price`는 최신 종가(현지 통화). `amount_krw`는 `quantity` × 원화 환산 종가, 그중 `cash_used_krw`는 원화 현금에서 쓰는 몫, `new_money_krw`는 새로 넣는 돈이다(원 단위 정수). `weight`와 `sigma_after`는 그 수량을 넣은 뒤의 후보 비중과 `σ_p`다. '넣어 보기'는 원화 현금 행에서 `cash_used_krw`만큼 줄이고 이 수량으로 행을 더한다.

- 포트폴리오 고르기: `GET`·`PUT /portfolio`, `GET /portfolio/performance`(와 `/summary`), `POST /portfolio/proposal`(직전 `from_proposal` 스냅숏), `GET /portfolio/allocation-preview`(시장 몫)는 `?portfolio={id}`로 대상을 고른다. 빼면 가장 먼저 만든 포트폴리오다. 숫자가 아니면 400 `fields.portfolio`, 없거나 남의 것이면 404. 하나도 없을 때 id 없이 `PUT`하면 `기본 포트폴리오`를 만든다. `GET /feed`는 고르지 않고 모든 포트폴리오의 보유를 합친다(같은 종목은 평가액을 더한다).
- `GET`·`PUT /portfolio` 응답: `{"id", "name", "updated_at", "holdings": [...], "evaluation"}`. 종목 행은 `market, symbol, name, currency, is_etf, asset_class, quantity, avg_price, stop_price`, 현금 행은 `cash_currency, quantity`. `evaluation`은 `POST /portfolio/evaluate` 응답과 같고, 저장한 것이 없거나 배치 결과가 없거나 저장한 종목을 평가할 수 없으면(시세 없음) `null`이다. 포트폴리오가 없으면 `id`·`name`·`updated_at`이 `null`.
- `PUT /portfolio` 요청: `{"holdings": [...], "from_proposal": false}`. 행 검사는 evaluate와 같고(빈 목록은 허용, 100행까지), 종목 행에 `avg_price`·`stop_price`(선택, null 가능, 0 이상 10¹⁵ 이하)를 더한다. 현금 행에는 둘을 넣을 수 없다. 없는 종목은 그 행의 `symbol` 오류. 스냅숏의 `items`는 검증한 `holdings` 그대로다.
- CSV 1차 형식은 자체 템플릿이다: `market,symbol,quantity,avg_price` (현금은 `market`에 `cash`, `symbol`에 통화, `avg_price` 열은 선택). 표준 `csv` 모듈로 읽고 필요한 열만 쓴다(열 이름은 대소문자·앞뒤 공백 무시). 인코딩은 UTF-8(BOM 허용)을 먼저, 안 되면 CP949. 응답은 `{"rows": [{"line", ...GET의 종목·현금 행(stop_price 없음)}], "errors": [{"line", "message"}]}`이고 `line`은 파일 줄 번호(헤더가 1)다. 1MB 초과, 데이터 100줄 초과, 필수 열 없음, 해석할 수 없는 파일은 400 `fields.file`. 증권사별 형식은 확장이다.
- 계산 결과를 주는 응답에는 항상 `as_of`와 `method`를 넣는다.

`GET /portfolio/performance` 응답(3.8):

```json
{"benchmark": "kodex200", "from": "2026-03-02", "as_of": "2026-12-04", "method": "twr@1",
 "series": [{"date": "2026-03-02", "value_krw": 10000000, "benchmark_krw": 10000000, "index": 1.0, "usdkrw": 1462.3,
             "drawdown": 0.0, "benchmark_drawdown": 0.0}],
 "snapshots": [{"date": "2026-03-02", "flow_krw": 10000000, "from_proposal": false}],
 "drawdowns": [{"start": "2026-04-07", "end": "2026-04-21", "depth": -0.081}],
 "summary": {"portfolio": {"return": 0.052, "volatility": 0.184, "max_drawdown": -0.081},
             "benchmark": {"return": 0.031, "volatility": 0.162, "max_drawdown": -0.074}},
 "price_range_krw": [9800000, 11200000], "target_sigma": 0.215}
```

- `benchmark`는 `kodex200`(기본, 국내 `069500`)이나 `spy`(미국 `SPY`, 원화 환산). 그 밖은 400 `fields.benchmark`. `from`은 `YYYY-MM-DD`(형식 오류는 400 `fields.from`)이고, 첫 적용일보다 앞서면 첫 적용일로 당긴다. `from` 앞의 스냅숏은 그날 보유로 모여 지수가 `from`에서 1.0으로 다시 출발한다.
- `series`는 달력일마다 그날 스냅숏을 적용한 뒤의 평가액(`value_krw`), 같은 입출금을 넣은 벤치마크 선(`benchmark_krw`), 시간가중 지수(`index`), 그날(없으면 직전) 환율(`usdkrw`, 2주 안에 환율이 없으면 `null`), 고점 대비 낙폭(`drawdown`·`benchmark_drawdown`, 0 이하, 소수 넷째 자리, 3.8)이다. `usdkrw`는 화면이 금액만 달러로 바꿔 보이는 데 쓰고, 수익률·변동성·낙폭은 원화 기준 그대로다. `snapshots`는 적용일과 그날 입출금(`flow_krw`, 첫날은 그날 평가액), `drawdowns`는 지수가 고점 대비 −5% 아래인 구간(끝나지 않았으면 `end`는 마지막 날)이다.
- `summary.benchmark`는 벤치마크 원화 가격 비율로 낸다(입출금 없는 시간가중과 같다). 수익률이 2개 미만이면 `volatility`는 `null`.
- `price_range_krw`는 마지막 스냅숏 보유의 3.3 가격 범위(evaluate의 `price_range_krw`와 같은 값)이고 배치가 없거나 평가할 수 없으면 `null`.
- `target_sigma`는 같은 보유와 저장된 투자성향의 목표 변동성이다(evaluate의 `profile.target_sigma`와 같은 값, 소수 넷째 자리). 평가할 수 없거나 지수 ETF 예측이 없으면 `null`이고 화면은 변동성 관리 상태를 숨긴다.
- 스냅숏이 없거나 `from`이 마지막 종가일보다 뒤면 `series`·`snapshots`·`drawdowns`는 `[]`, `summary`·`price_range_krw`·`target_sigma`는 `null`이고 200이다. 첫 저장이 마지막 종가일보다 뒤면(배치 뒤 오늘 저장) 마지막 종가일 하나로 보여 준다.

`POST /portfolio/benchmark` 요청은 `{"holdings": [...], "benchmark": "kodex200"}`(행 검사와 503은 evaluate와 같다). 응답(3.8):

```json
{"benchmark": "spy", "as_of": {"kr": "2026-12-04", "us": "2026-12-04"}, "method": "har@1+lw@1+bench@1",
 "common_start": "2023-12-15",
 "sigma_ratio": 1.3132, "beta": 0.9096, "correlation": 0.7186,
 "max_drawdown": {"portfolio": -0.2143, "benchmark": -0.2051},
 "equity_weight": {"portfolio": 0.5713, "benchmark": 1.0}}
```

- `method`는 보유와 벤치마크의 예측 방법에 `lw@1+bench@1`을 붙인 것이다. 현금만 있거나 공통 구간이 2주 미만이면 `beta`·`correlation`은 `null`이다. 성과 응답의 `method`는 `twr@1`이다. `sigma_ratio`는 evaluate와 같은 `σ_p`를 벤치마크의 원화 예측 변동성으로 나눈 값이고, 그 변동성이 0이면 `null`이다. 벤치마크 ETF가 종목 표에 없거나 시세가 없으면 성과·비교 API 모두 503 `{"detail": "벤치마크 시세가 아직 없습니다."}`이다(성과는 시계열 첫날에 벤치마크 종가가 없을 때). 벤치마크 둘은 모두 주식 ETF라 `equity_weight.benchmark`는 1.0이다.

`GET /simulations/{id}` 응답(3.8):

```json
{"id": 21, "risk_profile": "neutral", "seed_krw": 10000000, "check_months": 2, "start": "2020-01-02",
 "end": "2026-12-08", "benchmark": "kodex200", "method": "sim@1",
 "series": [{"date": "2020-01-02", "value_krw": 10000000, "index": 1.0, "stock": 0.4996, "bond": 0.3002,
             "cash": 0.2003, "benchmark_krw": 10000000}],
 "checks": [{"date": "2020-01-02", "as_of": {"kr": "2020-01-02", "us": "2020-01-02"}, "applied": true, "error": null,
             "steps": ["allocation", "concentration"], "nothing_to_do": false,
             "allocation": {"base": {"stock": 0.55, "bond": 0.3, "cash": 0.15}, "applied": {"stock": 0.503, "bond": 0.3, "cash": 0.197},
                            "before": {"stock": 0.0, "bond": 0.0, "cash": 1.0}, "after": {"stock": 0.4996, "bond": 0.3002, "cash": 0.2003}},
             "sentiment": {"zone": "greed", "score": 73.48, "markets": {"kr": 73.78, "us": 73.18}}, "market_share": {"kr": 0.5, "us": 0.5},
             "target_sigma": 0.1124, "sigma": {"before": 0.0, "after": 0.0832},
             "trades": [{"market": "us", "symbol": "CG", "name": "The Carlyle Group Inc. - Common Stock", "cash_currency": null,
                         "quantity_before": 0, "quantity_after": 58, "diff_krw": 1719336}],
             "cards": [{"market": "us", "symbol": "CG", "name": "The Carlyle Group Inc. - Common Stock"}],
             "remaining": ["asset_over_limit", "asset_over_limit"],
             "unplaced": [{"group": "stock", "amount_krw": 5732, "reason": "no_growable"}]}],
 "sentiment": [{"date": "2020-01-02", "kr": 73.78, "us": 73.18}],
 "drawdowns": [{"start": "2022-04-21", "end": "2024-07-09", "depth": -0.2362}],
 "summary": {"portfolio": {"return": 0.546, "volatility": 0.1566, "max_drawdown": -0.2362, "final_krw": 15460300,
                           "checks": 42, "applied": 21, "errors": 0},
             "benchmark": {"return": 2.2438, "volatility": 0.3047, "max_drawdown": -0.5053}}}
```

- `series`는 저장한 시계열에 `benchmark_krw`(첫날 평가액을 벤치마크로만 들고 있었을 때. 벤치마크가 쉰 날은 직전 종가)를 더한 것이다. `stock / bond / cash`는 그날 평가액 중 자산군(3.7) 비율이다.
- `checks`는 저장한 점검 기록에서 점검 뒤 보유(`holdings`)를 뺀 것이다. 거래는 매수·매도 신호가 아니라 조정안을 그대로 따랐을 때의 수량·금액 변화다.
- `sentiment`는 기간 안 3.10 `score_5d`를 날짜로 합친 것이고 그날 없는 시장은 `null`이다. 화면이 평가액과 같은 시간축에 그린다.
- `drawdowns`는 저장 `index`로, `summary.benchmark`는 벤치마크 원화 가격 비율로 낸다(성과 API와 같다).

`GET /simulations/dca` 응답(3.8):

```json
{"market": "kr", "symbol": "005930", "name": "삼성전자", "mode": "amount", "amount_krw": 300000,
 "start": "2016-01-04", "as_of": "2026-12-08", "benchmark": "kodex200", "method": "dca@1", "buys": 132,
 "series": [{"date": "2016-01-04", "value_krw": 300000, "paid_krw": 300000, "benchmark_krw": 300000, "index": 1.0}],
 "drawdowns": [{"start": "2016-01-14", "end": "2016-01-18", "depth": -0.0654}],
 "summary": {"portfolio": {"final_krw": 132312920, "paid_krw": 39600000, "gain": 2.3412, "volatility": 0.3499,
                           "max_drawdown": -0.5289, "shares": 707, "cash_krw": 174620},
             "benchmark": {"final_krw": 110186423, "paid_krw": 39600000, "gain": 1.7825, "volatility": 0.2611,
                           "max_drawdown": -0.5053}}}
```

- `mode`가 `share`면 `amount_krw`는 `null`이고 `cash_krw`는 0이다. `buys`는 매수한 달 수다.
- `series.paid_krw`는 그날까지 지불액, `benchmark_krw`는 같은 날 같은 금액을 벤치마크에 넣었을 때의 평가액이다(벤치마크가 쉰 날은 직전 종가). `index`는 입출금을 뺀 시간가중 지수다.
- `summary.benchmark`의 `volatility`·`max_drawdown`은 벤치마크 원화 가격 비율로 낸다(성과 API와 같다). `method`는 `dca@1`이고 매수일·끝수 규칙이 바뀌면 판을 올린다.

`GET /alerts` 응답(4.5). 한 건의 모양을 보이려고 두 계정의 알림을 한 배열에 모았다: 첫 건은 2026-12-09 녹화 리플레이(확인용으로 손절선을 높게 넣은 값), 둘째 건은 `daily_alerts`가 만든 것이다. 실제 응답은 `created_at` 내림차순이다. `PATCH /alerts/{id}`는 그 한 건에 `read_at`(`"2026-12-10T02:01:57.209998Z"` 꼴)이 채워져 온다:

```json
[
  {
    "id": 1,
    "type": "stoploss",
    "payload": {"market": "kr", "symbol": "005930", "name": "삼성전자", "currency": "KRW", "price": 182300.0, "stop_price": 999999999.0},
    "created_at": "2026-12-10T02:01:38.839201Z",
    "read_at": null
  },
  {
    "id": 26,
    "type": "urgent",
    "payload": {"reason": "allocation", "group": "bond", "current": 0.11918801550818385, "applied": 0.3, "portfolio_id": 113, "portfolio_name": "공격 1,000만 조정 안 함"},
    "created_at": "2026-12-10T02:02:16.817864Z",
    "read_at": null
  }
]
```

### 4.4 추천

**개인화 뉴스·공시** (`GET /feed`): `news`와 `disclosure` 색인에 `function_score` 질의를 한 번씩 보낸다.

- 대상: 보유 ∪ 관심 ∪ 최근 30일에 누른 종목.
- 종목 가중치: 보유 비중(0~1, 모든 포트폴리오 합산) + 관심 종목이면 0.1 + 최근 30일에 그 종목 문서를 누른 횟수 × 0.05(최대 0.25). 보유 비중은 최근 종가(1년 안)와 최근 `usdkrw`로 낸 원화 평가액 ÷ (보유 + 현금) 합계이고, 시세나 환율이 없는 종목은 뺀다. 누른 횟수는 지금 `feed_userevent`에서 세고(10분 캐시), `user-event` 색인(2.6)이 생기면 그것으로 바꾼다.
- 최신성: 발행 시각에 가우스 감쇠(뉴스 척도 3일, 공시 7일).
- 최종 점수 = 종목 가중치 × 최신성. 같은 종목·종류 안에서 같은 제목은 하나만 보여 준다(공시 제목은 양식 이름이라 종목끼리 겹친다). 한 기사(같은 원문 링크)가 여러 종목에 걸리면 점수가 가장 높은 종목 자리에 한 항목으로 합치고 종목은 `symbols`에 모은다. 종목마다 자르기 전에 합친다.
- 종목·종류(뉴스·공시)마다 상위 5건까지(ES `collapse`), 합쳐서 30건. 같은 날 기사끼리는 감쇠 차이가 작아, 자르지 않으면 비중이 가장 큰 종목이 피드를 다 채운다.
- 대상이 없으면(현금만 있는 경우 포함) 관심도 랭킹 상위 종목을 같은 가중치 1로 두고 `fallback: true`.
- 피드 요약(`summary`): 보유 ∪ 즐겨찾기 종목(누른 종목은 빼고)만 본다. `busy`는 그중 관심도와 같은 기준(24시간 5건 이상, digest의 직전 7일 7건 이상)으로 평소보다 기사가 많은(배수 1 초과) 종목을 배수 순으로 3개, `events`는 최근 7일(`event_days`)에 `event_type`이 있는 공시가 나온 종목을 종목마다 가장 최근 건 하나씩 3개. 대체 목록이거나, 대체 목록이 아니어도 보유·즐겨찾기가 없으면(누른 종목만 있음) `null`(랭킹과 같은 말이다). `stories`는 그 종목들의 지금부터 24시간 기사(최신 1000건)를 4.3 `stories`와 같은 규칙으로 함께 묶은 이야기 최대 3개이고, 이야기마다 든 종목(`symbols`, 기사 많은 순, 이름 포함)을 붙인다. `as_of`는 `busy` 건수 창의 끝(직전 01시)이다. `busy`는 랭킹에 없는 직전 7일 7건 문턱이 더 있어, 관심도 랭킹에 있는 종목이 `busy`에는 없을 수 있다. 요약 질의가 실패하면 `summary`만 `null`이고 목록은 그대로 준다. `busy` 종목의 AI 요약은 피드 응답에 넣지 않고 화면이 news-summary를 종목마다 따로 부른다(최대 3개, 목록을 기다리게 하지 않는다).

**관심도 랭킹** (`GET /ranking/attention`): `news` 색인에서 종목별 `최근 24시간 기사 수 ÷ 직전 7일 일평균`. 최근 24시간 5건 이상인 종목만, 상위 10개, 10분 캐시. 직전 7일이 0건이면 일평균을 1/7로 본다. 창의 끝은 지금이 아니라 직전 01시(KST) 전체 수집 회차다(02시부터 그날 회차를 쓴다). 보유·관심 밖 종목은 하루 한 번만 받으므로, 끝을 지금으로 두면 그 종목들의 24시간 건수가 하루 동안 줄어 랭킹이 보유·관심 종목으로 치우친다. 값은 "평소의 N배"로만 쓴다. 수집을 시작한 첫 주는 직전 7일 기록이 모자라 비율이 크게 나온다(종목당 1회 최대 100건이라 `count_24h`도 100에서 막힐 수 있다). 매시 받는 보유·관심 종목은 하루 100건을 넘길 수 있어, 기사가 아주 많은 종목이 새로 보유·관심 종목이 되면 100건에서 막혀 있던 직전 7일보다 크게 튈 수 있다. `as_of`는 집계 창의 끝(직전 01시 회차)이다.

**토픽 낱말** (`GET /news/topics`, `feed/topics.py`): 워드 클라우드로 그날 뉴스의 토픽을 읽게 하는 낱말이다. 낱말 빈도를 그대로 세면 '최대·돌파·내년' 같은 보도 상투어와 형태소 토막('의사랑'의 '사랑', '삼전닉스'의 '닉스')이 크게 떠서(2026-12-22 실제 기사로 견줌, `docs/mockups/2026-12-22-news-viz/`) 아래 순서로 고른다.

1. **낱말**: 창 안 기사 제목을 nori(쪼개지 않는 토크나이저, `_analyze`)로 분석해 붙어 있는 토큰을 한 어절로 잇고, 뒤에 붙은 조사·어미만 떼어(명사·외국어·숫자·한자로 끝나게) 낱말로 쓴다. 명사·외국어 바로 뒤의 명사 접미사는 낱말의 일부로 남기되('초박형', '상용화'), 덧붙기만 하는 접미사(`LOOSE_SUFFIX`: 들·용·적 등)는 뗀다. 사전에 없는 이름은 nori가 문장마다 다르게 잘못 자르므로('엔/조사+비디아') 앞과 가운데는 품사를 보지 않는다. nori가 낱말의 끝 글자를 잘못 떼는 두 경우는 붙여 둔다. ① 명사 뒤 어절 끝의 관형사·접두사('동서울변환'+'소', '상'+'폐'): 이 품사는 어절 끝에 올 수 없다(어미가 관형사로 태깅되는 '한'은 뗀다: '투자한'). ② 명사 뒤 한 글자 조사('인허'+'가', '공매'+'도'): 그 글자까지 붙인 어절만 따로 분석해 사전의 한 낱말(일반·고유 명사 토큰 하나)로 나오면 붙여 둔다('삼성전자가'는 따로 분석해도 낱말+조사라 뗀다). 조사를 뗀 말이 2번의 금지어·상투어면 붙이지 않는다(사전에 '붕괴도' 같은 표제어가 있어 금지어가 걸러지지 않는다). 조사로만 쓰이는 글자(`ONLY_PARTICLE`: 의·이·은·는·을·를 등)는 따로 분석하지 않고 뗀다(사전에 '대전의'·'이상이' 같은 표제어가 있어 조사가 붙은 낱말이 생긴다). 글자(한글·영문)가 2자 미만이거나 숫자에 짧은 단위만 붙은 것(5290선, 12억)은 버린다. 대소문자만 다른 표기는 한 낱말이고 가장 많이 쓰인 표기로 보인다.
2. **빼는 낱말**: 주가 방향·매매·추천으로 읽힐 말(`BAN_PARTS`: 매수·매도·급등·급락·상승·하락·반등·랠리·강세·약세·수혜주·투자의견 등, 이 말이 든 '순매수'·'산타랠리' 같은 낱말 포함, `BAN_WORDS`: 사자·팔자·호조·탈환·안착·붕괴), 보도 상투어·시점 말(`STOP`: 예고·전망·출시·최대·내년·창사 등 30개), 그 기사가 걸린 종목의 이름에 든 말과 그 종목의 별칭. 별칭은 종목 표에 없어('현대차', '엔비디아') 이렇게 가린다: 그 종목의 오늘 기사 30% 넘게(5건 초과) 나온 낱말 가운데, 그 종목의 평소 구간 기사(제목에 종목 이름이 있는 것, 최신 100건) 제목에도 30% 넘게 나오던 말이 별칭이다. 평소 제목은 받아 와서 띄어쓰기를 뺀 원문에 그 낱말이 드는지로 센다(`match_phrase`로 세면 색인 분석기가 '엔비디아'를 문맥마다 다르게 잘라 6건 중 1건만 셌다). 오늘만 많은 말은 그날 그 종목의 사건이라 남긴다(오늘 기사만 보고 뺐더니 신화인터텍 66건 중 63건에 나온 '편광필름'이 빠졌다). 평소 구간 기사가 5건 미만인 종목(수집을 막 시작한 종목)은 오늘 기사로 가린다: 제목에 종목 이름이 없는 기사(별칭으로 걸린 기사. 이름은 낱말과 띄어쓰기를 뺀 원문 둘 다로 찾는다)의 절반 넘게(5건 초과) 나온 말이 별칭이다.
3. **평소와 견주기**: 창 안 3건 이상에 나온 낱말을 기사 많은 순 600개까지 보고, `오늘 그 낱말이 든 이야기 비율 ÷ 평소 구간에 그 낱말이 든 기사 비율`이 5배 미만이면 뺀다. 평소 구간은 창 끝에서 3일을 띄운 그 앞 30일이다(`TOPIC_GAP_DAYS`, 2번의 종목별 평소도 같다). 오늘 창 바로 앞까지 붙이면 회차가 한 시간만 넘어가도 이야기의 첫 기사들이 평소로 세어진다(12/22 10시에 나온 '편광필름'이 11시 회차에 빠졌다). 사흘 넘게 이어지는 이야기는 평소가 된다. 이야기는 4.3 `stories` 규칙으로 묶은 제목 묶음이고 묶이지 않은 기사는 저마다 한 이야기다(같은 보도자료 수십 건이 그 제목의 '출시'를 부풀리지 않게 오늘 쪽은 이야기로 센다). 평소 건수는 범위와 상관없이 색인 전체에서 `match_phrase`로 세고, 0으로 나누지 않게 건수에 0.5건을, 전체 기사 수에 1건을 더한다. 평소 구간 기사가 1,000건 미만이면 낱말을 내지 않는다(`few_background`). 이 판정은 **시장 전체 기사로 한 번만** 한다. `mine`은 같은 회차의 시장 판정을 통과한 낱말 가운데 내 종목 기사 3건 이상에 나온 것만 쓴다(내 종목 기사만으로 비율을 재면 분모가 작아 3건만 나와도 어느 낱말이든 5배를 넘는다). 그래서 `mine`의 낱말은 시장 전체에서도 평소보다 많이 나온 낱말이고, 시장 쪽이 `few_background`면 `mine`도 같다.
4. **같은 토픽 묶기**: 기사 많은 순으로 보며, 이미 본 낱말 어느 하나와 기사나 이야기가 60% 이상 겹치고(겹친 수 ÷ 적은 쪽 수) 그 토픽에서 고른 낱말 모두와 이야기를 하나 이상 나누면 같은 토픽으로 보고 토픽마다 2개까지만 남긴다(큰 보도자료 하나의 낱말이 구름을 다 채우지 않게. 매체마다 제목 낱말이 달라 기사만으로는 덜 겹치므로 이야기로도 보고, 밀려난 낱말도 토픽에 남겨 다음 낱말을 잇는다. 고른 낱말 모두와 이야기를 나눠야 하는 까닭: 공통 낱말 하나('당뇨병')로 한 회사의 다른 이야기(출시와 임상 승인)가 한 토픽이 되면 둘째 이야기가 통째로 밀려난다). 이미 고른 낱말의 일부이거나 그것을 품은 낱말('정비사업'과 '도시정비사업')이 같은 종목 기사에 있으면 같은 말로 보고 뺀다(낱말이 어절 단위라 두 낱말의 기사는 겹치지 않아 종목으로 본다). 남은 낱말 45개까지가 응답이다.

값은 "기사 n건"으로만 쓰고 낱말에 좋고 나쁨을 붙이지 않는다. 2배 기준에서는 '출시·최대·내년'이 남아 5배로 정했다(12/22 자료). 기사 수로 크기를 정하므로 보도자료가 많은 회사의 토픽이 크게 보이는 것은 그대로다.

### 4.5 실시간 알림

- 채널 레이어는 Redis. 로그인한 브라우저는 `ws/alerts/`에 붙고 `user_{id}` 그룹에 들어간다.
- `python manage.py consume_alerts`(별도 프로세스)가 `alert.event`와 `disclosure.new`를 읽는다.

| 받은 것 | 받는 사람 | 처리 |
| --- | --- | --- |
| `alert.event` `surge` | 그 종목을 보유한 사용자 | `Alert` 저장 후 그룹으로 전송 |
| `alert.event` `stoploss` | `user_key`의 사용자 | 같음 |
| `disclosure.new` | 그 종목을 보유했거나 관심 등록한 사용자 | `batch_disclosure`에도 넣고(이미 있으면 무시) 알림 전송. `alert_id`는 `disclosure:{market}:{source_id}` |

- '보유'는 그 사용자의 어느 포트폴리오에든 있으면 보유다. `stoploss`는 `user_key`의 사용자가 없거나 그 사용자에게 이 종목의 손절선이 더는 없으면 버린다(Kafka가 꺼진 동안 지운 손절선의 해제가 Flink에 못 갔을 때의 방어, 4.2).
- 컨슈머 그룹은 `django-alerts`다. 메시지마다 처리한 뒤 커밋하고, 처음 뜰 때는 최신부터 읽는다(일주일 치 지난 공시를 한꺼번에 알리지 않게). 파티션을 처음 배정받으면 그 자리를 바로 커밋해, 첫 메시지가 컨슈머가 내려가 있는 사이에 와도 다시 떠서 읽는다. 형식이 틀린 메시지, 서비스 DB에 없는 종목, DB가 값을 받아들이지 않는 메시지(열 길이 초과, DB로 보낼 수 없는 글자 등 다시 읽어도 똑같이 실패하는 것)는 기록하고 건너뛴다. 기록에는 종류·시장·종목·공시 번호만 남기고 `user_key`가 든 값과 `alert_id`는 남기지 않는다. DB 장애 같은 그 밖의 오류가 나면 커밋하지 않고 끝나고, Compose가 다시 띄워 그 메시지부터 읽는다. 한 메시지의 알림은 한 트랜잭션으로 저장한다.
- 한 사용자에게 같은 `alert_id`는 한 번만 저장한다(급변·공시 알림은 같은 `alert_id`가 여러 사용자에게 간다). 미국 공시는 한 CIK의 티커(BRK.A·BRK.B)가 접수번호를 같이 쓰므로 둘 다 가진 사용자는 한 번만 받는다. 접속해 있지 않던 사용자는 다음 접속 때 `GET /alerts`로 받는다.
- `alert.event`의 `replay: true`(리플레이 시연, 2.6) 알림을 누구에게 보낼지는 아직 정하지 않았다(7단계 리플레이 시연에서 정한다). 정하기 전에는 위 표대로 보내므로, 시연한 종목을 보유한 실제 사용자에게도 녹화된 날의 가격으로 알림이 간다.
- 공시 알림은 `batch_disclosure`에 행이 이미 있어도 보낸다. 미국 공시(`sec_publish`)는 적재된 행을 보내고, 국내 장 마감 뒤 공시는 `daily_kr`이 다음 날 `dart_poll`보다 먼저 적재한다. 넣은 행이 새것인지로 알림을 거르면 이 둘이 빠지므로 중복은 `alert_id`로만 거른다.
- 알림 본문은 사실만 담는다: 종목, 현재가, 등락률, "평소 하루 변동의 N배", 손절선 가격, 공시 제목과 링크.
- 서버는 문장을 만들지 않는다. WebSocket 메시지와 `GET /alerts`의 한 건은 `{id, type, payload, created_at, read_at}`이고(`id`는 사용자별 `Alert` 행의 pk다. 여러 사용자에게 같이 붙는 `alert_id`가 아니다. `PATCH /alerts/{id}`와 프론트의 중복 걸러내기가 이 값을 쓴다), 문장은 프론트 `copy.js`의 `alertText`가 만든다(5.5: 문장 틀은 한 곳). `type`별 `payload`:

| type | payload |
| --- | --- |
| `surge` | `market, symbol, name, currency, price, day_return, multiple` |
| `stoploss` | `market, symbol, name, currency, price, stop_price` |
| `disclosure` | `market, symbol, name, title, url, form` |
| `checkup` | `reasons`(`allocation / risky / concentration` 중 해당하는 것), `next_check`, `portfolio_id`, `portfolio_name` |
| `urgent` | `reason`(`suspended`면 `market, symbol, name`, `allocation`이면 `group`(`stock / bond / cash`), `current`, `applied`), `portfolio_id`, `portfolio_name` |
| `sentiment` | `market, zone`(3.10 구간 키), `score, stock_from, stock_to, cash_krw`(이번 기준으로 채울 자리면 양수, 현금으로 둘 몫이면 음수, 없으면 0), `portfolio_id`, `portfolio_name` |

**일별 알림** (`python manage.py daily_alerts`, 설계 `docs/superpowers/specs/2026-12-10-alerts-api-design.md` 7절)

일별 배치가 서비스 DB를 채운 뒤, 주말·휴일에도 날마다 돌린다(평가는 가장 최근 기준일 값으로 된다. Airflow에 거는 일은 7단계 DAG 일정 정리에서 한다). Flink를 거치지 않고 포트폴리오마다 주 화면과 같은 계산(`evaluate_holdings`, `risky_holdings`)으로 판정해, 알림의 숫자가 `GET /portfolio`의 `evaluation`과 같다. 계정에 포트폴리오가 여러 개면 따로 점검하고 payload에 `portfolio_id`·`portfolio_name`을 싣는다. 보유가 없거나 평가할 수 없는 포트폴리오는 건너뛴다. 같은 날 다시 돌려도 `alert_id`가 같아 새로 가지 않는다.

- 지난 점검일 `D` = 점검 기준일 + k × 주기(k ≥ 1) 중 오늘 이하인 가장 늦은 날(첫 주기에는 없음). 오늘이 `D`면 점검일이다. 점검 주기 시작 `P` = `D`, 없으면 점검 기준일.

| type | 조건 | `alert_id` |
| --- | --- | --- |
| `checkup` | 오늘이 점검일이고 `reasons`가 비지 않음. `allocation`은 `allocation_off` 경고, `concentration`은 자산·군집 한도 경고, `risky`는 위험 종목(3.6의 3번)이 있을 때다. `σ_p > 목표`만으로는 보내지 않는다. `next_check`는 `D` 다음 점검일 | `checkup:{portfolio_id}:{D}` |
| `urgent` 비율 | 오늘이 점검일이 아니고 자산군 비율이 적용 비율에서 10%p 넘게 벗어남(정확히 10%p는 안) | `urgent:allocation:{portfolio_id}:{group}:{P}` |
| `urgent` 거래정지 | 보유 종목이 위험 종목(3.6의 3번)의 `suspended`에 걸림. 정지 시작일은 그 종목의 최신 `batch_risk_score`부터 `suspended`가 이어진 구간의 첫 기준일이고, 찾지 못하면 보내지 않는다 | `urgent:suspended:{portfolio_id}:{market}:{symbol}:{정지 시작일}` |
| `sentiment` | 그 시장의 심리 전환이 최신 행의 날짜에 일어났고 포트폴리오에 그 시장의 주식·채권이 있음 | `sentiment:{portfolio_id}:{market}:{zone}:{날짜}` |

- `checkup`은 점검일 당일에만 판정한다. 그날 명령이 안 돌면 그 주기의 `checkup`은 나가지 않고, 그 사이 큰 이탈과 거래정지는 `urgent`가 알린다. 점검일 당일의 비율 이탈은 `checkup`이 알리므로 `urgent` 비율은 보내지 않는다.
- 비율 `urgent`는 같은 주기 안에서 한 번이고 `P`가 바뀌면(다음 점검일이 지남, 점검 주기 변경, 조정안 반영) 여전히 벗어나 있을 때 다시 간다. 거래정지는 정지 한 번에 한 번이고 풀렸다가 다시 걸리면 다시 알린다. `suspended`는 그날 체결이 없던 종목에도 켜지므로(3.2) 거래가 드문 종목에는 '거래정지' 문장이 사실과 다를 수 있다(문장은 6단계에서 고친다).
- **심리 전환**(시장별, `score_5d`가 있는 최근 60행의 3.10 구간): 쪽은 공포 쪽(`extreme_fear`·`fear`), 탐욕 쪽(`greed`·`extreme_greed`)이고 중립은 쪽이 없다. 최신 행의 구간이 극단 구간이고 바로 앞 행과 다르면 전환이다(극단 진입). 또는 최신 5행이 모두 같은 쪽이고 6번째 앞 행은 그 쪽이 아니며 그 앞에서 가장 가까운 '쪽 있는' 행이 반대쪽이면 전환이다(쪽 전환 5거래일째. 중립을 건너 같은 쪽으로 돌아온 것은 전환이 아니다). 추천 기준일보다 10일 넘게 늦은 시장(3.6 적용 비율이 빼는 시장)은 보지 않는다. 최신 행만 보므로 명령을 거른 날의 전환은 알리지 않는다.
- `sentiment`의 `zone`·`score`는 전환이 일어난 그 시장의 값이고, `stock_from`은 기준 주식 비율, `stock_to`는 주 화면의 적용 주식 비율(두 시장을 보유 몫으로 섞은 값), `cash_krw` = round((`stock_to` − `stock_from`) × 총액)이다. 비율이 움직인 방향이 구간의 쪽과 반대면(다른 시장이 반대쪽인 섞인 포트폴리오) `stock_to`를 `stock_from`과 같게, `cash_krw`를 0으로 보내 프론트가 구간 문장만 쓰게 한다.

- `alert.event`(2.6)에는 `name`이 없다. `surge`·`stoploss`의 `name`은 `consume_alerts`가 `Instrument`에서 채워 저장한다(빠지면 `alertText`가 기본 문장만 보인다). 나머지 필드는 `alert.event`와 이름이 같다.

- 실시간 시세 화면은 만들지 않는다. 장중 가격은 자기 보유 종목의 알림 안에서만 보인다(7장의 약관 확인).

### 4.6 LLM 진단 (확장)

`GET /portfolio/diagnosis?portfolio=`: 저장한 포트폴리오를 서버가 읽어(`pick_portfolio`, id를 빼면 첫 포트폴리오) 평가(`evaluate_holdings`)와 조정안(`propose_holdings`, proposal API 기본과 같은 `fill_mode: auto`·서버가 고른 카드)을 계산하고, 평가 결과로 만든 사실 글을 LLM에 주어 진단 문장을 받는다(설계 `docs/superpowers/specs/2026-12-22-ai-commentary-diagnosis-design.md`). 개발 단계에서는 사용자 키(BYOK)를 쓰지 않고 서버 `.env`의 `ANTHROPIC_API_KEY`를 쓴다(2026-12-22 사용자 결정). 편집 중 저장하지 않은 상태는 진단하지 않는다.

```json
{"lines": ["전체 출렁임은 설정하신 기준 안에 있지만, 속을 보면 반도체·전자 묶음이 함께 움직이며 위험 대부분을 안고 있습니다.",
           "특히 삼성전자 한 종목의 위험 몫이 커서 업황 변동에 계좌 전체가 민감할 수 있는 구조입니다.",
           "조정안은 주식 쪽 쏠림을 덜고 채권과 현금으로 완충을 늘리는 방향으로 짜여 있습니다."],
 "source": "llm", "reason": null, "as_of": {"kr": "2026-12-19", "us": "2026-12-18"}, "portfolio": 3,
 "generated_at": "2026-12-22T09:12:03+09:00", "model": "…", "method": "diagnosis@2"}
```

- 2026-12-22 사용자 결정: 화면에 이미 보이는 숫자를 문장으로 다시 읽지 않고, 위험이 어디에 어떻게 쌓였는지와 조정안의 큰 방향을 옆에서 브리핑하듯 해석한다. 종목별 비중 변화는 문장으로 나열하지 않는다(조정안의 트리맵 변화와 전·후 지표 요약은 화면 후속 작업이 조정안 API의 `assets`·`before`·`after`로 그린다).
- LLM에 주는 사실은 평가·조정안 값을 서버가 말로 푼 것이고 숫자는 넣지 않는다(숫자를 주면 그대로 읽는다, 2026-12-22 실제 호출로 확인): 전체 출렁임(`sigma_p`÷`profile.target_sigma`가 1.05 넘으면 '기준을 넘음', 1 넘으면 '살짝 넘음', 0.95 이상 '거의 닿음', 그 밖 '여유 있음'), 주식·채권·현금의 지금 비율(`allocation.current`)과 기준 비율(`allocation.applied`)의 차(10%p 이상 '많이', 3%p 이상 '조금' 높음·낮음, 그 밖 '비슷'), 위험 기여 상위 3개 자산과 상위 3개 묶음의 몫(80% 이상 '거의 전부', 50% 이상 '절반 넘게', 30% 이상 '상당 부분', 15% 이상 '눈에 띄는 몫', 그 밖 '일부')과 묶음의 한도 초과 여부·대표 종목, `warnings` 종류, 조정안의 방향(`nothing_to_do`, 1%p 넘게 움직인 자산군의 높임·낮춤, 조정 전후 예상 변동성·월간 손실의 변화(30% 이상 줄면 '크게 줄어듦', 5% 이상 '조금 줄어듦', 그 밖 '비슷'·'늘어남'), 위험 종목 이름, 조정 뒤에도 남는 초과 종류)다. 문장은 '전체 출렁임 → 쏠림 또는 자산군 차이 → 조정안 방향' 순서로 세 문장, '~습니다'로 끝낸다. 이름은 화면과 같은 짧은 이름이다(종목은 `shortName`, 묶음은 '업종 · 대표 종목' 이름의 업종 부분, 대체 묶음 `asset-*`은 `copy.js`의 `GROUP_NAMES`, 이름이 겹치면 업종 대체 묶음에 '(국내)'·'(미국)'을 붙인다, `market/names.py`).
- 조정안은 '조정안은 ~하는 방향으로 짜여 있습니다'처럼 조정안을 주어로만 쓰고, 사용자에게 사고팔거나 늘리고 줄이라고 권하지 않는다(1장 표현 원칙). 걸린 줄은 금지어 검사로 빠진다.
- `lines` 처리(세 줄 안쪽, 글자 한도, 줄마다 금지어·숫자 검사, `source`, 규칙 문장과 10분 캐시)는 4.3 commentary와 같다. 규칙 문장은 전체 출렁임이 기준 안·밖인지, 위험이 가장 많이 몰린 묶음(없으면 자산), 조정안의 방향(자산군 비율이 1%p 넘게 움직인 쪽을 '낮추고/높이는 방향', 자산군이 그대로면 '종목 사이에 위험을 나누는 방향', 바꿀 수량(`steps`)이 없는데 위험 종목·남는 초과가 있어 `nothing_to_do`가 거짓이면 '조정안은 수량을 바꾸지 않고 주의할 점만 짚습니다', `nothing_to_do`면 '조정안에는 지금 바꿀 것이 없습니다') 세 줄이다. 이 경우 사실 글도 '조정안: 수량 변화 없음'과 위험 종목·남는 초과만 넘긴다. 조정 전 변동성·손실이 0(원화 현금만)이면 조정 뒤 값이 있으면 '늘어남'이다.
- 캐시 키는 보유(종목·수량, 현금 통화·금액), 투자성향, 기준 비율, 평가·조정안이 읽는 기준일(예측 `risk.data.latest_as_of`, 추천 점수 `recommend_as_of`, 묶음 `cluster_as_of`), 두 시장 심리 지수 날짜, 마지막 조정안 반영 기록이다. 조정안 계산이 이것을 모두 읽으므로 하나라도 바뀌면 새로 만들어, 진단이 말하는 방향이 같은 화면의 조정안 API와 맞는다. 키 앞에 `method`가 붙어 문장 방식이 바뀌면 예전 결과를 다시 쓰지 않는다. 캐시 확인은 평가·조정안 계산보다 먼저 한다.
- 보유가 없으면 `reason: "empty"`, 저장해 둔 종목의 시세가 끊겨 평가가 행 오류를 내면 `reason: "invalid_holdings"`(둘 다 `lines`가 `null`).
- 하루 호출 상한과 잠금·쉼은 news-summary와 함께 쓴다. 한 사용자는 새로 만드는 요청을 시간당 30번까지 부른다(캐시 적중은 세지 않는다).

`GET /portfolio/performance/summary?portfolio=&benchmark=&from=`: 성과 API와 같은 조건을 받아 같은 값으로 AI 성과 요약을 준다(`risk/performance_summary.py`). 핵심 한 줄(`lead`)과 풀이 두세 줄(`lines`)이다.

```json
{"lead": "낙폭과 출렁임 모두 비교 지수의 절반에 못 미쳤습니다.",
 "lines": ["하락 구간 세 곳 모두에서 낙폭은 비교 지수보다 작았고, 앞의 두 구간은 고점 가까이 돌아왔습니다.",
           "출렁임은 중립형 목표 기준보다 여유가 있었지만, 기간 수익률은 비교 지수보다 낮았습니다."],
 "source": "llm", "reason": null, "from": "2022-01-03", "as_of": "2026-12-08", "whole": true, "benchmark": "kodex200", "portfolio": 3,
 "generated_at": "2026-12-23T09:12:03+09:00", "model": "…", "method": "perf-summary@1"}
```

- 사실은 성과 응답을 서버가 말로 푼 것이다: 조회 기간(해·달), 비교 지수, 최대 낙폭·변동성의 크기 비교(절반도 안 됨, 더 작음, 비슷함, 더 큼. 비가 0.9~1.1이거나 차가 0.5%p 안이면 비슷함), 목표 변동성과의 비교, 기간 수익률의 방향과 지수보다 높고 낮음, 깊은 하락 구간 셋까지(달, 지수와의 비교, 이어지는지, 그 안에 반영한 조정안의 달), 조정안 반영 횟수(첫 스냅숏 제외). 비율 숫자는 넣지 않고, 지수보다 못한 점도 그대로 넘긴다.
- 자산 비중은 사실에 없으므로 현금·채권의 역할을 말하지 않는다. 조정하지 않았을 때의 값도 없으므로 조정안이 낙폭을 줄였다고 단정하지 않고 언제 몇 번 반영했는지만 쓴다. '잘 됐다', '감당할 만하다' 같은 평가도 쓰지 않는다.
- 금지어·숫자 검사, 규칙 문장과 10분 캐시, 상한·잠금·쉼은 진단과 같다. 조정 효과를 단정하는 '덕분'이 든 줄도 뺀다. 검사를 통과한 줄이 셋보다 적거나 첫 줄(핵심)이 빠지면 규칙 문장을 쓴다.
- 캐시 키는 포트폴리오와 수정 시각, 마지막 스냅숏, `from`, `benchmark`, 두 벤치마크(국내·미국)의 마지막 종가일, 투자성향·기준 비율·예측 기준일·심리 지수 날짜(목표 변동성의 재료)다. `from`이 첫 스냅숏 날짜와 같거나 앞서면 전체와 같은 구간이므로 전체와 같은 키를 쓰고 `whole`을 참으로 준다. 화면의 기간 꼬리표는 `whole`이면 고른 기간 대신 해로 쓴다.
- 저장 이력이 없으면 `reason: "empty"`, 평가액이 하루치면 `"short_history"`(둘 다 `lead`·`lines`가 `null`). 400·404·503은 성과 API와 같다. 새로 만드는 요청은 한 사용자가 시간당 60번까지다.

---

## 5. 프론트엔드 (`frontend/`)

이 장은 화면마다 무엇이 보여야 하는지를 정한다. 배치와 모양은 6단계(프론트 완성)에서 다듬으며, 그때 바뀐 모양은 이 장에 되돌려 적는다.

### 5.1 구성

- Vue 3(`<script setup>`) + Vite + Vue Router + Pinia. 차트는 ECharts(`vue-echarts`) 하나로 트리맵·선·막대를 모두 그린다.
- API 호출은 `src/api.js`의 `fetch` 래퍼 하나(CSRF 헤더, 오류 처리).
- 스토어: `auth`(사용자·투자성향), `portfolio`(편집 중인 보유 목록과 평가 결과), `builder`(저장 전 처음 구성, 5.3의 0.1), `alerts`(WebSocket 연결과 알림 목록).
- 화면 작업에는 interfaces 스킬을 쓴다.

### 5.2 화면

| 경로 | 화면 | 주요 내용 |
| --- | --- | --- |
| `/` | (없음) | 첫 화면은 두지 않는다. `/login`으로 보내고, 로그인한 사람은 거기서 `/portfolio`로 간다. 서비스 소개는 로그인·가입 화면 왼쪽에 있다 |
| `/signup`, `/login` | 가입·로그인 | 로그인 없이 보이는 화면은 이 둘뿐이다(`meta.guestOnly`). 머리 띠 없이 화면을 다 쓰는 `AuthStage`: 종목 묶음 지도와 같은 하늘(성운·별, 5.5 예외)과 로고의 물결·'파고(波高): 파도의 높이' 이름표 위에, 왼쪽은 서비스 소개(로고, 한 줄 소개, 지키는 원칙 세 줄), 오른쪽은 유리 카드의 폼(48rem 아래는 한 열). 가입 때 투자성향 3택(각각 시장 지수에 견준 변동 폭을 쉬운 말로 설명하고 고정 %는 쓰지 않는다, 3.6). 비밀번호 칸 아래에 `AUTH_PASSWORD_VALIDATORS`와 같은 규칙 한 줄. 로그인 폼 아래에 "파고의 모든 화면은 로그인한 뒤에 보입니다." |
| `/me` | 내 정보 | 넓은 화면(56rem부터)은 카드 두 열(왼쪽 기본 정보·자산 비율과 점검, 오른쪽 비밀번호·탈퇴·로그아웃), 좁으면 한 열. 기준 비율은 입력 칸 아래 비율 막대로도 보인다. 닉네임·비밀번호·투자성향 수정, 기준 비율 세 칸(합 100)·템플릿으로 되돌리기·점검 주기와 적용 비율·목표 변동성 미리 보기(설계 4.6. 시장 심리는 국내·미국 지수와 섞은 비중을 함께 쓴다), 탈퇴 |
| `/portfolio` | **주 화면**: 포트폴리오 편집 | 5.3 |
| `/portfolio/performance` | 포트폴리오 탭의 성과 보기 | `/portfolio`와 같은 라우트다(`PORTFOLIO_PATH`, 선택 매개변수 한 줄, JMC-112). 라우트를 나누면 토글할 때 화면이 새로 만들어져 저장하지 않은 편집이 사라진다. '트리맵 \| 성과' 토글로 오간다. '매월 샀다면'(적립식)은 종목 상세로 옮겼고(5.4, JMC-111) 옛 주소 `?tab=dca&market=…&symbol=…`는 그 종목 상세 `/stocks/{market}/{symbol}`로 보낸다. 구성은 낙폭과 변동성에 집중한다(사용자 결정 2026-12-23, 목업 `docs/mockups/2026-12-23-performance-redesign/performance-calm.html`). 1280×900에서 스크롤 없이 들어온다. 왼쪽 칸(`PerformancePanel`): 주인공 숫자는 최대 낙폭이고 같은 줄 오른쪽에 연 변동성(파랑)·기간 수익률, 그 아래 기간(전체·3년·1년·6개월)과 비교 지수(KODEX 200·S&P 500, 늘 하나를 고른다), 고점 대비 낙폭 차트(`DrawdownChart`: 내 포트폴리오 파란 실선, 벤치마크 회색 점선, 둘 다 0%까지 옅게 채움. 첫 스냅숏을 뺀 `from_proposal` 날은 파란 점과 옅은 세로 점선, 툴팁에 날짜·두 낙폭·'조정 반영'. 기간을 바꾸면 선을 갈아 끼우지 않고 보이는 구간을 650ms 동안 확대·축소하며, 움직임 줄이기 설정에서도 움직인다. 비교 지수를 바꾸면 바로 바뀐다, 사용자 요청 2026-12-23). 오른쪽 칸: AI 성과 요약(`PerformanceSummary`, 4.6)과 변동성 관리 상태(`VolatilityState`: 고른 기간의 실현 변동성을 투자성향 목표 `target_sigma` 기준선과 견준 막대 하나, '안정 범위 안'·'기준 상회', 목표가 지금 시장으로 정한 값이라는 한 줄). 평가액이 하루치뿐이면 평가액을 주인공 숫자로 두고 기간 단추를 끄며 이틀째부터 보인다는 안내를, 이력이 없으면 빈 상태 문구를 보인다. 성과는 저장본으로 계산하므로 저장하지 않은 변경이 있으면 '성과는 저장본 기준입니다. 저장하지 않은 변경 n건은 …'과 저장·'트리맵에서 변경 보기' 단추를 둔다. 데이터는 성과 보기를 열 때만 받고, 포트폴리오·저장본·벤치마크·기간이 그대로면 토글로 다녀와도 다시 받지 않는다(`usePerformance.js`). '이 방식대로 했다면' 화면은 JMC-112에서 내렸다(API와 부품은 남아 있다). 그 화면의 정의: '2020년부터 이 서비스로 관리했다면' 내 성향 시뮬레이션 9개(시드 3 × 주기 3) 중 하나를 시작 금액·점검 주기 드롭다운 둘로 고르고, 그 아래 결과 한 줄(마지막 평가액·수익률·실현 변동성·최대 낙폭·조정안 반영 횟수), 고른 시뮬레이션의 평가액·벤치마크 차트와 같은 시간축의 심리 지수, 반영한 점검일 표시, 자산군 비율 변화, 점검 기록. 한계(생존 편향·배당 미반영)를 함께 쓴다. |
| `/stocks` | 종목 탭 | **종목 탭**(JMC-111: 종목 목록·종목 대시보드·종목 묶음 세 화면을 합쳤다. 라우트 한 줄 `/stocks/:market?/:symbol?`이라 목록 ↔ 상세를 오가도 지도가 다시 만들어지지 않는다. `meta.bleed`, 화면 `StocksView.vue`). 화면을 다 쓰는 어두운 묶음 지도(표 아래 '종목 탭의 묶음 지도')가 배경이고, 오른쪽 유리 패널(폭 400px)이 목록 ↔ 종목 상세(5.4)로 바뀐다. 휴대폰(48rem 아래)은 지도가 위, 패널이 아래 시트(높이 목록 58%·상세 64%·넓게 100%, 접기 없음)다. 판 높이는 창에서 머리 띠를 뺀 전부(최소 480px)라 페이지가 따로 스크롤되지 않는다. 지도 왼쪽 아래에 범례(제목 줄에 묶음 기준일, 변동성 단계 다섯·'변동성 없음'(지도와 같은 `--map-none`)·내 종목이 든 묶음·고른 종목·묶음)를 둔다: 지도의 묶음 색은 변동성 단계, 목록의 점 색은 종목 위험 등급으로 같은 다섯 색이라 늘 곁에 둔다(넓게 편 동안과 휴대폰에서는 감춘다). 상태는 주소에 둔다: `c`(고른 묶음), `wide=1`(표로 넓게), `mine=1`(내 종목), `watch=1`(즐겨찾기)과 목록 조건(시장·유형·업종·등급·정렬·쪽). 상세로 갈 때 조건을 그대로 싣고 가 '목록' 단추와 뒤로 가기로 보던 목록에 돌아온다. **목록 상태**: 머리에 종목 수와 '표로 넓게'/'좁게', 종목 검색(자동완성. 목록 API에 이름 검색이 없어 목록을 거르지 않고, 고르면 바로 그 종목 상세를 연다), 범위(전체·내 종목·즐겨찾기)와 정렬 상자(거래대금 높은 순·위험 점수 높은 순·위험 점수 낮은 순·관심도 높은 순), '묶음 고르기' 상자(키보드·화면 낭독기로 묶음을 고르는 유일한 길이고 묶음 이름은 `스타일 › 상위`). 본문은 압축 행(맨 왼쪽에 로고 28px, 없으면 자리만 비운다. 넓은 표도 같고, 보유 종목은 '표시' 열에 '보유'를 쓴다. 짧은 이름과 '보유' 칩, 시장·코드·업종, 오른쪽에 등급 점·등급 이름·점수, 점수가 없으면 '점수 없음')과 '이전·다음' 쪽 이동, 기준일이다. '내 종목'은 지금 포트폴리오의 평가 결과(`evaluate`의 `assets` 종목 행, 점수는 그 행의 `score`)이고, 평가 결과가 없으면(평가 실패, 평가할 수 없는 종목이 든 저장본) 편집 표의 종목 행을 점수 없이 보인다. 보유를 받지 못했으면 그 오류 문장을, 정말 없으면 '포트폴리오에 담은 종목이 없습니다.'를 쓴다. 목록 위에 접힌 '내 묶음별 위험 기여'(띠는 묶음 위험 기여의 실제 비율이고 남는 자리는 회색 '이 지도에 없는 자산(채권·현금·묶음 밖 종목)'과 그 몫, 줄을 누르면 그 묶음을 고른다. 위험 기여가 포트폴리오마다 따로라 지금 고른 포트폴리오 이름을 밝히고 여러 포트폴리오를 합치지 않는다). 행에 마우스를 올리면 그 종목이 든 묶음에 점선 궤도를 띄운다(트리 대표 종목만 묶음을 안다). **묶음을 골랐을 때**(지도의 원·고르기 상자·위험 기여 줄·상세의 묶음 줄. 주소 `?c=`, 달마다 다시 나뉘어 없는 묶음이면 고르지 않은 상태): 지도가 그 묶음으로 확대되고 목록 자리에 묶음 칸이 온다. 묶음 이름과 상위 묶음, 중심 종목, 시장별 종목 수, '소속 종목 중앙값'(제목 옆에 묶음 기준일 `tree.as_of`) 아래 예측 변동성(연)·어제 등락·위험 점수 세 칸(칸마다 값을 굵게, 그 아래에 단계·등급 이름과 값이 있는 종목 수), 내 위험 기여(내 종목이 든 묶음이면 '내 위험 중 이 묶음 몫'이 주인공 숫자), 소속 종목(트리 `members`, 시가총액 상위 20. 목록 API에 묶음 필터가 없어 등급·점수는 없다)과 골라 담기(JMC-107: 행마다 고르기 칸, 보유 종목은 고를 수 없음, '고른 n개 포트폴리오에 담기'를 누르면 지금 포트폴리오의 주 화면으로 가서 수량 빈칸 행으로 더한다. 종목 상세 '넣어 보기'와 같은 흐름이고 저장은 사용자가 따로 한다. 다른 묶음을 고르면 고른 것을 비운다), 목록 밖 내 종목, 내 묶음이면 접힌 '분산 후보'(`POST /portfolio/curation`의 다른 묶음 종목 최대 3개를 보유가 바뀔 때만 다시 받음. 늦게 온 옛 보유의 응답은 버리고, 내 종목이 없는 묶음에서는 숨긴다), '묶음 풀기'. 묶음을 고른 동안은 '표로 넓게'를 감추고 주소에 `wide=1`이 남아 있어도 넓게 펴지 않는다(대표 종목 스무 개뿐이라 펼 표가 없고, 넓은 패널이 방금 확대한 지도를 가린다). 묶음을 풀면 넓은 표로 돌아간다. 고른 묶음을 다시 누르면 그 묶음으로 다시 확대한다. **빈 곳 누르기**: 지도에서 묶음·영역·종목 점·확대 단추 상자가 아닌 곳을 누르면 고른 묶음과 고른 종목이 풀리고 전체 목록·전체 보기로 돌아간다(끌어서 옮긴 뒤 손을 뗀 것은 누르기로 치지 않는다). **종목을 골랐을 때**(목록 행·지도의 종목 점·검색·묶음 칸의 종목 이름. 주소 `/stocks/{market}/{symbol}`): 패널이 상세가 되고 지도가 그 별로 다가간다. 배율은 `max(빈자리 짧은 변 × 0.44 ÷ 묶음 반지름, (130 + 6)px ÷ 묶음 반지름)`이고(130px은 종목 이름이 보이기 시작하는 묶음 반지름), 가운데는 빈자리 짧은 변 × 0.44가 130px 이상이면 묶음 중심에서 별 쪽으로 60% 옮긴 곳, 아니면(휴대폰처럼 빈자리가 좁으면) 별이다(`clusters.js`의 `starFocus`. 사용자 결정 2026-12-22: 묶음 전체가 보이는 배율보다 조금만 당긴다). 고른 별은 깊이로 흐려지거나 번지지 않고, 둘레에 점선 궤도(반지름의 1.3배 + 8px, 점선이 천천히 돈다, 움직임 줄이기면 멈춤)를 두르며, 이름을 궤도 밖(18px 아래)에 굵게 쓴다(묶음이 작아도, 다른 이름과 겹쳐도 쓴다). 트리 대표 종목은 상세 응답을 기다리지 않고 다가간다. 대표 종목 밖 소속 종목(4.3 `cluster.in_map: false`)은 응답의 `role`·`fit`·`cap`으로 점을 끼워 넣는다(`guestSpot`: 크기는 대표 종목과 같은 식이되 가장 큰 점을 넘지 않고, 가운데에서의 거리는 대표성 `fit` 0.5 이상이면 0.45r·0이면 0.85r, 방향은 종목 키로 정한 24방향 가운데 대표 종목 점과 가장 떨어진 곳이다. 대표 종목 자리는 바꾸지 않는다: 다시 배치하면 종목을 고를 때마다 묶음 그림이 바뀐다). 묶음이 없는 종목(`cluster: null`)은 가짜 별을 만들지 않는다. 업종이 있으면 같은 업종 묶음 가운데 그 시장 종목이 가장 많은 것으로 다가가고(`clusters.js sectorCluster`, 사용자 요청 2026-12-23) 상세 안내에 그렇다고 밝히며, 업종이 없는 ETF·채권은 전체 보기로 둔다. 상세에서 지도의 묶음을 누르면 그 묶음을 고른 목록으로 간다. 종목을 연달아 고르면 마지막 종목의 응답만 패널과 별에 쓴다. 트리(`GET /clusters/tree`)를 못 받아도 목록과 상세는 쓰고 지도 자리에 까닭을 쓴다. **표로 넓게**(`wide=1`. 패널 폭 100% − 48px(양옆 24px만 남긴다). 지도는 움직이지 않고 확대 단추·범례를 감춘다): 지금 표의 조건과 열을 그대로 보인다. 조건에 맞는 종목이 0건이어도 필터는 남긴다(표만 빈 문장으로 바뀐다. 필터가 함께 사라지면 조건을 되돌릴 곳이 없다). 시장·유형(전체·주식·ETF·채권, `zone`)·업종·등급 필터, 범위 '즐겨찾기'(`watch=1`, 0건이면 별로 담는 방법 안내. 상세에서 별을 바꾸고 목록으로 돌아오면 다시 받는다. 목록을 보는 중에는 다시 받지 않아 별을 누른 행이 손 아래에서 사라지지 않는다), 행마다 종목 이름 앞 즐겨찾기 별(누르면 바로 담기·빼기), 필터 옆 정렬 단추나 표 머리(종목 위험 점수·거래대금·관심도)를 눌러 정렬(처음에는 거래대금 높은 순. API 기본값이 score라 요청에 늘 `sort`를 싣는다. 주소에 `sort` 없이 `order`만 있으면 기본 정렬이 위험 점수이던 때의 링크라 위험 점수 순으로 연다(`stocks.js`의 `sortOf`·`orderOf`, 화면 표시와 요청이 같은 값을 쓴다). 둘은 같은 상태를 쓴다. 종목 위험 점수는 같은 기준을 다시 누르면 순서를 뒤집고, 거래대금·관심도는 높은 순만 둔다(거래대금 낮은 순은 거래가 거의 없는 종목만, 관심도는 상위 10만 값이 있어 뜻이 없다. 예전 낮은 순 주소는 높은 순으로 연다). 조건은 주소에 남아 뒤로 가기로 돌아간다), 행마다 네 갈래 작은 막대(열 머리 '세부 요인'과 그 아래 요인 이름 '변동·하락·유동성·재무'를 막대와 같은 4칸으로 한 번만, 막대에 올리면 요인 이름·점수·등급 툴팁)·원화 거래대금(열이 넓어지지 않게 억·조 단위로 줄이고 원 단위 값은 툴팁, 5.5 금액 규칙의 예외)·관심도 배수(관심도 랭킹 상위 10만 값이 있고 나머지는 '-'에 "관심도 상위 10에 들지 않음" 툴팁), 위쪽에 시장 심리 한 줄(`GET /market/sentiment`. 시장마다 3.10 구간 이름과 `score_5d` 반올림, 기준일. 없는 시장은 '아직 없음', 503이면 줄째 숨긴다. 주 화면 비율 점검 위에도 같은 줄을 둔다. 비율 점검의 기준 출처 줄은 보유 시장 비중으로 섞은 값(3.6)이라 숫자가 다를 수 있어 '보유 시장 비중으로 섞은'을 붙인다)과 관심도 랭킹 상위 10. 관심도 열과 랭킹은 `GET /ranking/attention` 한 번으로 채우고, 검색 서버가 꺼지면 랭킹을 숨기고 열은 '-' 표 아래에 접힌 '업종 묶음'(군집에 못 든 종목의 업종 가지 표, 지도 읽는 법과 묶음 설명 글). 좁은 목록도 같은 조건·정렬·쪽을 쓴다. 보유 표시는 고른 포트폴리오의 `evaluate` 결과로 맞춘다 |
| `/stocks/:market/:symbol` | 종목 탭의 상세 상태 | 위 `/stocks`와 같은 화면이다. 주소를 직접 열어도 상세가 뜨고 지도가 그 별로 다가간다. 패널 내용은 5.4 |
| `/clusters` | (옛 주소) | `/stocks`로 보낸다(`?c=`는 그대로 넘겨 그 묶음을 고른 상태로 연다). 종목 묶음 화면은 종목 탭이 되었다(JMC-111) |
| `/feed` | 뉴스·공시 | 개인화 목록. 넓은 화면은 두 단: 왼쪽 24rem은 요약(안에서 따로 스크롤하지 않는다. 창보다 길면 페이지와 함께 끝까지 올라간 뒤 머문다), 오른쪽은 원문 목록. 원문 목록의 한 항목에는 그 기사가 걸린 종목(`symbols`)을 모두 붙이고, SEC 공시는 양식 코드 옆에 짧은 설명을 쓴다('10-K 연간 보고서', `secFormText`). 좁으면 요약이 먼저인 한 열이다. 왼쪽 맨 위에 '시장 뉴스 브리핑' 칸(`MarketBriefing`): 국내·미국 순으로 시장마다 4.3 news-briefing 요약(소식마다 한 항목인 글머리 목록)과 작은 회색 출처 줄 '기사 n건 기준 · MM/DD HH시까지 24시간 · AI 요약, 원문을 확인하세요'. 시장마다 따로 받아 피드 응답이 실패해도 보이고, 만드는 동안 '요약 만드는 중…', 요약이 없으면 까닭('MM/DD HH시까지 24시간 기사가 n건이라 요약하지 않았습니다. 20건 이상이면 요약합니다.' / '많이 다뤄진 이야기가 없어 요약하지 않았습니다.' / 하루 상한 / '지금은 브리핑을 만들 수 없습니다.'). 그 아래 '오늘 내 종목 요약' 칸(목록보다 먼저, 본문 크기 굵게)에 피드 요약(4.4 `summary`) 한두 줄: '기사가 평소보다 많은 종목: 이름 n.n배, …', '최근 7일 주의 공시: 이름 공시 종류(MM/DD), …', '내 종목 뉴스에서 많이 다뤄진 이야기' 다음에 'AI 뉴스 요약' 칸(제목 아래 '기사가 평소보다 많은 내 종목만 요약합니다.')을 늘 두고 `busy` 종목(최대 3개)마다 한 단락(종목 이름 링크 아래 소식마다 한 항목인 글머리 목록, 작은 회색 출처 줄 '기사 n건 기준 · MM/DD HH시까지 24시간 · AI 요약, 원문을 확인하세요'. 만드는 동안 '요약 만드는 중…', 요약이 없으면 종목 대시보드와 같은 까닭 문장. `busy`가 비면 '기사가 평소보다 많은 내 종목이 없어 요약하지 않았습니다.'). 많이 다뤄진 이야기는 '내 종목 뉴스에서 많이 다뤄진 이야기 (최근 24시간)' 대표 제목 최대 3개와 '종목·종목 등 · 기사 n건'. 요약 줄과 이야기가 모두 없으면 '보유·즐겨찾기 종목에 최근 n일 주의 공시가 난 곳이 없습니다.' 한 줄을 둔다(기간은 `event_days`. 기사가 평소보다 많은 종목이 없다는 말은 AI 요약 칸이 하므로 되풀이하지 않는다). AI 요약 칸의 '기사 부족'은 매시 회차까지 24시간을 세고 `busy`는 01시 회차까지 세므로, `busy` 종목도 저녁에는 기사 부족으로 나올 수 있다. `summary`가 null이면(대체 목록, 보유·즐겨찾기 없이 열어 본 종목만 있음, 요약 질의 실패) 칸째 없다. 요약을 내지 못했는데 '없다'고 쓰면 틀린 안심을 주기 때문이다. 오른쪽 단 '원문 기사·공시 · 관련도 순'에 종류 탭(전체·뉴스·공시)과 목록을 둔다. 탭은 받은 목록을 화면에서만 거르고 요약 칸은 거르지 않는다. 행에 `topic`이 하나라도 있으면 목록을 주제 묶음(실적·재무, 증자·자금 조달, 지배구조·경영, 업황·시장, 기타, 분류 전)으로 나누고 왼쪽에 주제와 건수(0건 포함)를 둔다(2차 개편, 휴대폰은 위에 한 줄). 지금 응답에는 `topic`이 없어 주제 목록 없이 한 목록으로 둔다(0건 주제만 늘어선 목록은 읽을 것이 없다). 화면에서 제목 낱말로 짐작해 나누지 않는다. `fallback`이면 관심도 높은 종목의 소식이라는 안내를 붙인다. 제목을 누르면 `POST /events`를 기다리지 않고 보내고 원문 링크를 새 창으로 연다(원문 문서가 없어 `url`이 null인 미국 공시는 종목 대시보드로 보내고 기록하지 않는다). 공시 시각은 접수일 KST 0시라 상대 시각 없이 '오늘'·`M월 D일`로만 쓰고, 뉴스는 하루 안이면 'n시간 전'. 503이면 "뉴스 검색 서버에 연결할 수 없습니다." 워드 클라우드(4.3 news/topics, 낱말을 누르면 news/topics/articles의 기사 목록)는 API만 있고 화면에는 아직 없다(뉴스 탭 개편 때 붙인다, JMC-106) |
| `/alerts` | (없음) | 알림 내역 화면은 머리 띠의 알림 서랍으로 옮겼다(아래 공통). 옛 주소는 `/portfolio`로 보낸다 |

**종목 탭의 묶음 지도**(`ClusterZoomMap.vue`. 2차 개편에서 만든 종목 묶음 화면의 지도를 그대로 쓴다. 화면 폭을 다 쓰는 어두운 판, `--map-*` 토큰): 군집·종목이 정해진 주소로 바로 들어오면 전체에서 그 자리로 다가가고, 목록에서 종목에 마우스를 올리면 그 묶음에 궤도·퍼지는 고리와 밝은 이름표를 띄운다. 트리를 받는 동안은 같은 하늘(`SkyBackdrop.vue`)만 둔다. 처음 열리면 묶음이 1.3초에 걸쳐 저마다 다른 때에 1.8초씩 서서히 밝아지고 이름이 뒤따르며, 그동안 끌거나 확대해도 끊지 않는다. 지도는 3단으로 확대된다(JMC-91): 전체 맞춤 배율의 1.8배(`STYLE_ZOOM`) 미만에서는 스타일 묶음(3.5의 5번) 3~4개의 테두리와 이름, 4배(`PARENT_ZOOM`) 미만에서는 상위 묶음, 그 위에서 하위 묶음과 종목이 보인다. 닫힌 영역 안 하위 묶음은 이름 없이 발광 성운 덩어리로만 비치고, 영역을 누르면 다음 단계 배율 이상으로 그 영역에 맞춰 확대되고 목록은 그 영역의 하위 묶음별 대표 종목으로 걸러진다(주소 `c=gs-…`·`c=gp-…`). 전체 보기에서 '확대' 단추는 내 위험 기여가 가장 큰 묶음의 스타일(없으면 종목이 가장 많은 스타일)로 다가간다. 고른 하위 묶음이 든 스타일·상위는 배율과 상관없이 열린다. 하위 원은 상위마다, 상위는 스타일마다 모아 놓고(가장 큰 원이 영역의 원점), 스타일 영역은 사분면에 하나씩 놓는다(사용자 결정 2026-12-22: 중심이 대각선 위 `±(r + 4)`라 원이 축을 넘지 않고, 맞은편 두 쌍의 `near` 상관 합이 가장 작은 배치를 골라 비슷한 스타일끼리 옆 칸이며, 가장 큰 스타일이 왼쪽 위. 스타일이 둘이면 위쪽 두 칸, 셋이면 한 칸이 빈다). 스타일 행이 없는 트리면 스타일 단계 없이 상위부터 보인다. 고르기 상자의 묶음 이름은 `스타일 › 상위`다. 묶음은 변동성 단계 색(등급 색 5개를 그대로 쓴다) 방사형 그라데이션의 반투명 영역이고 줌아웃에서는 하나의 발광 성운 덩어리로 보이며, 화면 반지름 48px부터 104px까지 덩어리가 옅어지며 소속 종목 점과 선이 연속으로 맺힌다(3차 VFX 개편). 더 확대해 종목 점의 화면 반지름이 10px을 넘으면 점 가운데에 종목 로고와 시장 국기가 서서히 나타나 16px에서 다 나타난다(`logo.js`의 `dotLogo`: 지름은 점 반지름의 1.6배, 최대 80px. 배경을 지운 그림(2.2의 `cut`, 4.3의 `?cut=1`)을 쓰고, 뒤쪽 점이라도 로고는 흐리지 않는다. 둘레에 변동성 단계 색이 남는다. 고른 종목은 점이 작아도 24px 이상으로 보이고, 로고가 없으면 점만 둔다, 사용자 요청 2026-12-23). 덩어리일 때 내 종목은 확대했을 때와 같은 자리(`hazeSpots`)에 크기를 화면 px로 고정한 흰 십자 별로 빛나고, 스타일 넷만 보이는 전체 보기에서도 보인다(사용자 요청 2026-12-23). 대표 종목 밖 내 종목도 끼워 넣어(`guestSpot`) 줌아웃·줌인 모두에서 보인다. 흰빛은 내 종목(처음 구성 중이면 장바구니에 담은 종목, 평소에는 지금 포트폴리오)에만 쓰고 범례에 흰 별로 적는다(사용자 요청 2026-12-23). 종목 점 자리 계산(묶음당 중앙 4ms·최대 15ms)은 지도를 연 뒤 쉬는 틈에 채우고, 채우기 전에만 해바라기 배치를 쓴다. 내 종목이 든 묶음은 빛나는 테두리와 퍼지는 고리, 가운데에 위험 기여 숫자. 고른 묶음은 도는 점선 궤도(종목을 고른 동안은 묶음 궤도 대신 그 별에 궤도를 두른다). 별 반짝임·고리·궤도는 움직임 줄이기 설정이면 멈춘다. 묶음은 윤곽선 없이 가운데 0.2에서 가장자리 0으로 사라지는 면이라 안의 종목이 비친다(내 묶음은 둘레의 빛과 고리로 가른다). 확대한 종목 점은 입체 구가 아니라 가운데가 짙고 반지름 1.3배까지 퍼져 사라지는 구름 같은 방사형 면으로 그린다. 묶음 이름과 숫자는 모든 원 위의 맨 위 층에 그리고, 크게 본 묶음의 이름은 원 바로 위 바깥에 둔다(안쪽에 두면 종목 점과 이름을 가렸다). 종목 이름은 내 종목, 큰 점 순으로 자리를 잡고 겹치는 이름은 감춘다(사용자 피드백 2026-12-11). 입체감(JMC-102, 사용자 피드백 2026-12-21): 하위 묶음은 묶음 id로 정해지는 고정 깊이(−1~1)를, 종목 점은 묶음을 공으로 보고 그 표면에 놓은 깊이를 가진다(사용자 결정 2026-12-22: 평면 자리는 그대로 두고 깊이만 `±√(1 − (중심 거리 ÷ 0.95r)²)`라 테두리는 0, 가운데는 앞이나 뒤 끝. 앞뒤는 `시장:종목코드`로 고정하고 중심 종목은 앞. 종목마다 따로 뽑던 깊이는 이웃 점이 제각각 움직여 점 구름처럼 보였다). 패널이 가리지 않은 빈자리 가운데(천구 시선과 같은 자리)에서 먼 것일수록 깊이만큼 벌어져 그려져, 고른 묶음은 정면에서 보이다가 옆으로 끌면 앞면과 뒷면 점이 반대로 미끄러져 공이 도는 것처럼 보인다(원근 이동 `P + S·d·(P − C)`, 세기 묶음 0.06·종목 점 몫 0.1이고 점 몫은 묶음 반지름의 12%까지, 옮긴 점 중심은 옮긴 묶음 중심에서 0.95r − 점 반지름 안, 놓은 뒤 되돌림 없음). 종목 사이 선과 이름은 옮긴 점을 따라간다. 종목 점끼리도 깊이가 보이게(사용자 피드백 2026-12-21) 가까운 점은 조금 크고(반지름 ±13%) 밝게, 먼 점은 흐리고(밝기 38%까지) z < −0.25인 먼 점은 번진 면으로 그리며(공 테두리 점은 깊이가 0 근처라 부호만으로 가르지 않는다), 먼 점부터 그려 가까운 점이 위에 겹친다(내 종목은 흐려지거나 번지지 않는다). 묶음 사이 원근(사용자 피드백 2026-12-22): 먼 묶음은 통째로 흐리게(가장 먼 묶음 55%) 그리고 먼 묶음부터 그려 가까운 묶음이 위에 겹친다. 닫힌 영역 안 흐린 묶음에도 같게 걸고, 흐린 묶음의 옮긴 중심은 자기 영역 원 안에 가둔다(영역 테두리는 깊이 이동을 받지 않는다). 원 크기는 종목 수를 뜻하므로 깊이로 바꾸지 않는다. 들여다볼수록(점이 맺히는 만큼) 흐림을 걷고, 내 묶음·고른 묶음·목록에서 마우스를 올린 묶음은 흐리지 않으며, 마우스를 올린 묶음은 위에 그린다. 선이 닿는 종목 자리에는 화면 기준 반지름 1.1~2px의 광점(묶음 색을 밝힌 색, 내 종목은 흰색)을 찍고, 내 종목에만 점 밖으로 뻗는 흰 십자 빛을 더하며, 구름 면은 빛을 더하는 섞기(`mix-blend-mode: screen`)로 겹치는 자리가 밝아지는 블룸을 낸다(사용자 피드백 2026-12-21, 점마다 블러 필터는 쓰지 않는다). 천구(사용자 요청 2026-12-22, `sky.js`): 지도는 안쪽으로 살짝 오목한 구 면에 붙어 있다. 지도 원점을 극으로 지도 거리 ÷ R을 극에서의 각으로 감고(R은 가장 바깥 영역 끝이 45°에 오는 값. 55°는 끌 때 휘는 느낌이 조금 셌다, 사용자 피드백 2026-12-23), 패널이 가리지 않은 빈자리 가운데의 지도 지점을 시선, `k`를 초점으로 읽어 입체 사영으로 그린다('전체'·고른 묶음이 그 자리에 와 시선과 맞는다. 판 가운데로 두면 휴대폰에서 아래 시트를 펼 때 지도가 부풀었다. 패널·시트가 바뀌어 화면이 옮겨 가는 동안은 그리는 시선 가운데도 함께 옮겨 첫 프레임이 튀지 않고, 그사이 끌거나 휠을 굴려도 시선 가운데는 남은 길을 마저 간다). 그래서 끌면 하늘이 돌고, 시선에서 먼 묶음일수록 부드럽게 커지며(원은 원으로 남는다), 확대해 들어가면 거의 평평해진다. 시선은 지도 끝 안에서만 돈다. '전체' 맞춤은 가장자리가 커지는 만큼 덜 확대한다. 깊이별 이동은 옮긴 자리를 다시 휜다. 사분면 경계 두 축(점선)과 극 둘레 위도 원 20·40·60°를 아주 옅게 그려 돌릴 때 휘는 선으로 곡면이 보이게 하고, 판 가장자리는 바탕색으로 어둡게 덮는다. 별 1,250개(넓게 볼 때 판에 260개쯤. 반짝이지 않는 별은 밝기 네 단계 path로 묶어 그린다)와 결 있는 성운 조각 14장(파랑·청록·회청 구름과 바탕색 먼지 띠, 처음 한 번 캔버스로 만든 그림)이 같은 구에 붙어 지도와 같은 시선으로 돈다. 별·성운의 확대는 판 전체 맞춤 배율 대비 `(k / 기준)^0.15`만 따라가 깊이 확대해도 흩어져 사라지지 않는다. 움직임 줄이기면 별·성운은 화면에 고정된다. 가만히 있어도 확대한 종목 점은 점마다 다른 박자로 반짝이고(투명도 60~100%), 둘레의 빛 번짐(점 반지름 1.9배)이 2.5~5.5초 주기로 따로 깜빡인다(내 종목은 깜빡이지 않고 빛 번짐 대신 둘레 빛). 점 자리는 움직이지 않는다(떠다님은 사용자 요청으로 뺐다, 2026-12-23). 끝없이 도는 애니메이션은 `fill-opacity`·`stroke-dashoffset`·`r`만 바꾼다: `opacity`·`transform`은 요소마다 합성 레이어를 만들어, 최대 확대에서 끌 때 화면이 깨졌다. 성운 덩어리는 묶음마다 느리게 밝기가 바뀐다. 움직임 줄이기 설정이면 깊이별 이동·배경 이동·새 애니메이션이 모두 없고 크기·밝기 차이만 남는다. 묶음 사이 간격은 `near` 상관을 전체 최소~최대로 0~1에 놓아 `0.6 + 15 × (1 − 상대 상관)^1.6`(상관이 없는 쌍은 최대 간격, 값이 하나뿐이면 near에 있는 쌍이 최소 간격). 휠로 부드럽게 확대하고(지도가 화면을 다 쓰므로. 확대해도 커서 밑 지점이 휜 그림에서 제자리에 남는다, `sky.js zoomAround`), 고른 묶음과 '전체'는 패널이 가리지 않은 빈자리(데스크톱은 오른쪽 사이드바 424px, 휴대폰은 아래 시트 높이를 뺀 곳) 가운데로 옮긴다. 업종 묶음 표와 설명 글은 '표로 넓게' 아래에 접어 둔다. 아래는 1차 화면에서 이어지는 규칙이다. 확대 지도: 줌아웃 상태에서는 하위 묶음마다 원 하나(넓이 = 소속 종목 수, 색 = 소속 종목 예측 변동성 중앙값의 단계(4.3 `sigma`), 원이 넉넉하면 '어제 ±x%'(`change_1d`, 부호와 수치만 쓰고 오르내림을 색으로 칠하지 않는다)). 가장 큰 묶음을 가운데 두고, 이미 놓인 묶음과 `near` 상관이 가장 큰 묶음부터 그 곁에 붙여 놓아 비슷하게 움직이는 묶음끼리 가깝다. 원이 화면에서 반지름 48px을 넘게 확대되면 원 안에 소속 종목(`members`, 시가총액 상위 20)을 점으로 그린다. 점 넓이는 묶음 안 최대 시가총액 대비 비율(최소 크기 있음). 중심 종목(`role: hub`)은 원 가운데에 고정하고, 나머지는 대표성(`fit`)이 높은 순으로 안쪽 자리부터 받으며 대표성만큼 가운데로 약하게 당긴다. `links`로 이은 종목끼리 가까이 놓고, 선은 상관이 높은 쌍부터 고리 없이 이은 뼈대(최대 신장 트리, 많아야 종목 수 − 1개)만 그린다(상관이 클수록 진하게. 받은 선을 다 그리면 묶음당 중앙 28개라 엉켜 보였다, 사용자 피드백 2026-12-21). 묶음이 충분히 크면 종목 이름을 적고, 점 설명에는 시가총액·대표성(`fit`)·역할·보유를 적으며, 점을 누르면 그 종목 상세가 열린다(5.2 `/stocks`). 종목 점 자리는 그 묶음을 처음 확대할 때 계산한다. 끌어서 옮기고 휠·두 손가락·＋/−/전체 단추로 확대한다(2차 개편: 지도가 화면을 다 써서 지도 위 휠은 확대, 페이지는 지도 밖에서 내린다). '전체'는 지도 원점(스타일이 있으면 사분면 축이 만나는 곳, 없으면 가장 큰 묶음)을 화면 가운데에 두고 모든 묶음이 들어오게 맞춘다. 고른 묶음을 다시 누르면 그 묶음으로 다시 확대한다. 줌아웃 원이 넉넉하면 중심 종목 이름과 변동성 단계를 글자로 적고, 단계는 원 설명과 고르기 상자에도 둔다. 고른 묶음 칸에는 '소속 종목 중앙값' 아래 예측 변동성(연)·어제 등락·위험 점수를 세 칸으로 나란히 두고, 칸마다 값을 굵게, 그 아래에 단계·등급 이름과 값이 있는 종목 수를 쓴다. 내 종목이 든 묶음은 굵은 테두리, 고른 묶음은 강조색 테두리, 내 종목 점은 고리. 원이나 고르기 상자로 고르면(주소 `?c=`, 없는 묶음이면 고르지 않은 상태) 그 묶음으로 확대하고 사이드바 목록이 묶음 칸으로 바뀐다(5.2 `/stocks`). 묶음 칸에 중심 종목·시장별 종목 수·소속 종목(시가총액 상위 20)·목록 밖 내 종목·내 위험 기여(내 종목이 든 묶음이면 '내 위험 중 이 묶음 몫'이 주인공 숫자). 변동성 예측이 있는 소속 종목이 없는 묶음은 빈 칸 회색, 가운데 단계(3, 40~50%) 원은 옅은 테두리.

공통: 로그인·가입을 뺀 모든 화면은 로그인해야 보인다. 라우터 가드(`router/guard.js`)가 `meta.guestOnly`가 아닌 경로를 지금 주소를 `next`로 실어 `/login`으로 보내고(없는 주소도 같다), 로그인하면 그 주소로 돌아간다. 로그인한 사람이 로그인·가입 화면에 오면 `/portfolio`로 보낸다. API의 '로그인 없이 호출'(4장)은 그대로다. 종목 탭의 비로그인 분기(즐겨찾기 별·'내 종목'·AI 해설의 로그인 안내)는 종목 탭 개편(JMC-111) 때 지웠다. 머리 띠는 로고(누르면 `/portfolio`), 세 탭(포트폴리오·종목·뉴스), 오른쪽에 알림 종과 '내 정보'다(로그인 확인이 끝나 경로가 정해진 뒤에 그린다). 성과 보기(`/portfolio/performance`)는 포트폴리오 탭, 종목 상세(`/stocks/{market}/{symbol}`)는 종목 탭이 켜진다. 휴대폰도 한 줄이고 30rem 아래는 로고 글자를 감춰 360px 폭에서 가로 스크롤 없이 든다. 종목 검색은 종목 탭 사이드바에 있다(머리 띠에는 없다). 알림 서랍(`AlertDrawer`): 종(읽지 않은 개수 배지, 99 넘으면 '99+'. 단추 이름은 '알림, 읽지 않음 n개')을 누르면 오른쪽에서 열리는 모달 `<dialog>`(Esc·바깥 누르기·'닫기'로 닫힘). 알림 스토어의 목록(최근 50건)을 탭 넷(전체 / 점검·변화: `checkup`·`urgent`·`sentiment` / 가격: `surge`·`stoploss` / 공시)으로 거른다. 누르면 읽음(`PATCH`, 결과를 기다리지 않음) 후 이동하고 서랍을 닫는다(같은 주소여도 닫는다): 점검·변화 알림은 `portfolio_id`의 포트폴리오를 골라 주 화면으로 가고, 누른 알림은 알림 띠(5.3) 맨 위에 남는다(그 포트폴리오가 지워졌으면 이동하지 않고 서랍 안에 "이 포트폴리오는 지워졌습니다."), 주 화면에서 다른 포트폴리오의 알림을 누르면 고르기 상자와 같이 저장하지 않은 변경을 먼저 묻고 표를 그 포트폴리오로 다시 받는다(대상만 바꾸면 앞 포트폴리오의 표가 새 포트폴리오에 저장된다). 가격 알림은 종목 대시보드, 공시는 원문 새 창(서랍은 그대로. `url`이 없으면 종목 대시보드). 필드가 빠진 알림은 읽음만 한다. '모두 읽음'은 일괄 API가 없어 읽지 않은 건마다 `PATCH`한다. 처음 받기 전·받기 실패로 다시 받는 중에는 '없음' 대신 "불러오는 중…". 시각은 1분마다 다시 쓴다. 면은 평평한 `--background`이고 종목 묶음 지도 위(`meta.bleed`)에서만 유리 패널이다(사용자 결정 2026-12-22). 토스트는 새 알림마다 오른쪽 아래에 6초 동안 뜨고 누르면 알림 서랍을 연다. 알림 스토어는 로그인하면 `GET /alerts`를 받고 `ws/alerts/`에 붙으며(끊기면 1초부터 두 배씩 최대 30초 간격으로 다시 붙음), `GET /alerts`가 실패하면 소켓을 열지 않는다. 소켓이 붙을 때마다(처음 포함) `GET /alerts`를 다시 받아 가진 목록과 `id`로 합치므로 로그인 때 두 번 부른다. 다시 받기가 실패하면 가진 목록을 그대로 둔다.

### 5.3 주 화면 `/portfolio`

배치(JMC-112, 사용자 결정 2026-12-22): 화면 폭을 다 쓴다(`meta.wide`: 폭 제한만 풀고 여백은 둔다). 머리말(템플릿·CSV·보유 종목 편집 N, 아이콘 단추. 저장은 트리맵 위 되돌리기 옆에 두고, 트리맵이 없을 때만 머리말에 보인다(사용자 피드백 2026-12-23). 저장하지 않은 변경 n) → 한 줄에 포트폴리오 고르기(투자성향 배지)와 '트리맵 | 성과' 토글 → 상태 줄 → 알림 띠 → 두 칸 → 면책 문구. 64rem 이상은 [왼쪽: 보유 종목 트리맵 → 조정안(부른 뒤에만) → '자세한 위험 분석'(기본 접힘: 시장 심리 한 줄, 한 달 뒤 평가액 범위·실효 종목 수·분산 효과·기준일, 군집별 배분) | 오른쪽 24rem: 요약 → AI 진단 요약], 그보다 좁으면 요약 → 트리맵 → AI 진단 요약 한 줄이다. 성과 보기는 왼쪽이 성과(5.2), 오른쪽이 AI 성과 요약·변동성 관리 상태이고 요약과 AI 진단 요약은 숨긴다. 좁으면 성과가 먼저다. 접기는 `SmoothFold`이고 열림 상태는 저장하지 않는다. 편집 표는 화면에 두지 않고 오른쪽 서랍(처음에는 닫힘)에서 연다.

- **알림 띠**(`PortfolioAlerts.vue`, 고르기는 `inbox.js`의 `stripAlerts`): 지금 고른 포트폴리오의 점검일·급한 변화·시장 심리 전환만 보인다. 읽지 않은 가장 새 알림 하나와 '지난 알림 n건 보기'(접힘)를 두고, 읽지 않은 것이 없으면 한 줄로 줄고, 하나도 없으면 띠를 두지 않는다. 누르면 읽음으로 하고 급한 변화는 트리맵으로, 점검일·심리 전환은 트리맵에서 조정안까지 부른다. 누른 알림은 읽음이 되어도 다른 포트폴리오를 고르거나 화면을 떠날 때까지 맨 위에 남는다(스토어 `pickedAlertId`).
- **AI 진단 요약**(`DiagnosisNote.vue`, `GET /portfolio/diagnosis`): 저장본 기준이라 포트폴리오를 바꾸거나 저장했을 때만 받는다. 아래에 저장본·기준일과 AI가 쓴 글인지 정해 둔 문장인지를 쓰고, 저장하지 않은 변경이 있으면 들어 있지 않다고 밝힌다. 받지 못하면 칸을 숨기지 않고 까닭을 쓴다.

0. **포트폴리오 고르기**: 머리 아래에 포트폴리오 선택 상자(앞의 '포트폴리오' 글자는 화면에서 빼고 화면 낭독기에만 남긴다, 사용자 피드백 2026-12-21)와 새로 만들기·이름 바꾸기·지우기. 이 셋과 머리말의 템플릿·CSV·보유 종목 편집·저장은 아이콘 단추이고(사용자 피드백 2026-12-21, `Icon.vue`), 이름은 `aria-label`과 `title`(마우스를 올리면 보임)로 단다. 보유 종목 편집은 종목 수를 아이콘 옆 숫자로 둔다. 고른 id는 `localStorage`(`portfolio.current`)에 두어 새로고침 뒤에도 잇고, 404면 첫 포트폴리오로 돌아간다. 편집·평가·저장·조정안은 고른 포트폴리오에 걸린다. 저장하지 않은 변경이 있으면 옮기기·새로 만들기 전에 확인을 받고, 지우기는 저장 기록도 사라진다는 확인을 받는다.
0.1. **처음 구성**(설계 `docs/superpowers/specs/2026-12-22-treemap-builder-flow-design.md`): 고른 포트폴리오에 저장한 자산이 없으면 투자할 금액을 받아 트리맵으로 처음 구성을 만든다. 저장 전까지 구성은 `stores/builder.js`에만 있고, 저장할 때 표(`stores/portfolio.js`)로 옮긴다. 새로고침하면 하던 구성을 되살리고(`sessionStorage`의 `builder.draft`, 평가·진단 결과는 두지 않고 다시 계산), 저장·초기화·로그아웃하면 지운다. 새로고침 때 서버에 붙지 못하면(연결 실패·5xx) 남겨 두고, 초안을 만든 계정(`owner`)이 아닌 계정이 로그인하면 지운다. 초안은 시작한 빈 포트폴리오에만 속해, 다른 포트폴리오를 열거나 그 포트폴리오에 보유를 저장해도 지운다(`keepFor`). 주 화면과 담기 화면(`/stocks?mode=builder`) 밖으로 나가거나 다른 포트폴리오를 고르거나 새로 만들 때는 '저장 / 저장 안 함 / 취소'로 묻고(`leave.js`의 `confirmBuilderLeave`), 창을 닫으려 하면 브라우저 확인 창을 띄운다.
   - **순서 안내**: 금액 입력 칸과 구성 판 위에 '금액 입력 → 비율 나누기 → 주식 칸 눌러 종목 고르기' 세 단계와 지금 단계를 보이고, 판 위에는 다음에 할 일 한 줄을 더한다(추가 투자에서는 두지 않는다). 편집 서랍에서 종목만 더하고 수량을 넣지 않은 동안에는 구성 판을 그대로 두고, 나갈 때도 만들던 구성만 묻는다(`store.blank`, `confirmSwitch`).
   - **예산**: 금액을 기준 비율(4.3 `/auth/me`)로 나누고, 자산군 경계를 끌거나 화살표(1%p, Shift는 5%p)로 바꾼다. 채권은 기본 추천 ETF(국내 `114260`, 미국 `AGG`, 변경 가능)를 예산만큼 정수 주로 담고, 담지 않은 주식 예산은 점선 빈 칸으로 보인다. 빈 칸에는 남은 금액, '종목 지도에서 고르기', '탐색하기' 단추 모양을 쓰고 좁으면 '주식 채우기'만 쓴다. 테두리는 천천히 밝아졌다 어두워진다(움직임 줄이기면 멈춘다). 현금 = 투자할 금액 − 담은 주식 − 담은 채권이라 저장하면 남은 예산이 모두 원화 현금이 된다. 끌어 정한 비율은 이 구성에만 쓰고, 체크하면 내 정보의 기준 비율로도 저장한다. '금액 고치기'는 종목·비율·채권 선택을 남기고 금액만 바꾼다(`setSeed`). 금액을 내려 담은 주식이 새 주식 몫보다 크면 수량을 비례로 줄이고 알리며, 한 주씩도 못 사면 바꾸지 않고 이유를 보인다. 금액을 올릴 때는 주식 몫을 넘겨 담았어도 수량을 그대로 둔다. 담은 종목 칸도 4번처럼 끌 수 있고, 남은 주식 예산 다음에 현금 몫을 쓴다(그만큼 주식 비율이 는다. 채권 몫은 그대로다).
   - **종목 담기**: 주식 빈 칸은 평소에 막혀 있고, 누르면 칸 안에 종목 탭과 같은 우주가 1초 동안 서서히 드러난 뒤 화면 전체로 넓어지며(`SpaceWarpOverlay.vue`, 900ms) 시선이 지도의 하늘 자리로 날아가 별이 겹친 뒤 덮개가 걷힌다(900ms). `/stocks?mode=builder`로 가고, 종목 별은 덮개가 걷힐 때부터 떠오른다(사용자 요청 2026-12-23). 움직임 줄이기면 짧게 덮였다 걷힌다. 종목 탭의 목록·묶음·상세에 담기·빼기 단추가, 아래에 장바구니(`BuilderCartBar.vue`: 예산, 수량, 균등 배분, 예산에 맞추기. 높이는 고정이고 담은 종목은 여러 줄로 놓아 넘치면 그 안에서 스크롤한다)가 생긴다. 묶음을 옮겨도 담은 종목은 그대로다. '자동 구성'은 `POST /portfolio/proposal`이 새로 고른 주식만 남은 예산에 비중대로 정수 주로 담는다(조정안 금액을 그대로 쓰지 않는 까닭: 시장 심리와 허용 폭 때문에 예산과 다르다).
   - **진단 비교**: '포트폴리오 진단하기'는 전체 조정안(`fill_mode: auto`)과 내 종목 유지 절충안(`preserve_holdings`)을 함께 부른다. 트리맵이 고른 안으로 바뀐 뒤 내 구성과 고른 안으로 갈라지고(휴대폰은 단추로 하나씩), 예상 변동성·손실이 난 달의 평균 손실·가장 큰 위험 기여의 앞뒤를 늘 보인다. 늘어난 금액의 절반 이상을 현금으로 채워 예상 변동성이 오르는 안이면 그 까닭을 한 줄로 쓴다(`riseNote`). 세 숫자는 세 안 모두 `POST /portfolio/evaluate`로 낸다. 선택은 내 구성 유지 / 절충안(처음 선택, '기본 추천' 표시, 조정 강도 0~100%, 기본 50%) / 조정안 전체 적용이고, 강도는 `portfolio.js`의 `blendProposalRows`가 두 구성 사이를 정수 주로 잇고 차액을 원화 현금이 받는다. 강도를 옮겨 다시 계산하는 동안은 저장을 막는다. 저장은 내 구성 유지와 강도 0%만 `from_proposal: false`다.
0.3. **다음 점검일**: 따로 줄을 두지 않고 트리맵 왼쪽 위 '조정안 보기' 단추 옆에 작게 쓴다(`/auth/me`의 `next_check_date`·`check_months`, 없으면 뺀다, 사용자 피드백 2026-12-21). '괜찮다·조정이 필요하다' 같은 판정 문구는 쓰지 않는다.
0.5. **비율 점검**(설계 4.8): 따로 칸을 두지 않고 자산군 트리맵(4번)의 자산군 칸 비율 느낌표로 합쳤다(사용자 피드백 2026-12-21). 설명 문구는 두지 않고(사용자 피드백 2026-12-21), 기준 비율은 자산군 칸 느낌표를 올리거나 누를 때 나타나는 가상 상자로 본다(4번). 시장 심리 전환은 알림 띠가 알린다.
1. **편집 서랍**: 머리말 '보유 종목 편집 N'으로 여는 오른쪽 서랍(`<dialog>` 모달, Esc·닫기·바깥 누르기로 닫음, 아래에 저장). 주식·채권·ETF·현금 4구역을 구역 제목과 왼쪽 색 띠(자산군 파랑 진하기, ETF는 회색)로 가르고, 행마다 이름·코드·평가액·비중·빼기와 수량·평균단가·손절선 칸을 둔다. 평가·저장에서 오류 행이 새로 생기면 서랍을 열고 그 행의 수량 칸으로 포커스(서랍이 이미 열려 있으면 입력 중인 칸에서 초점을 옮기지 않는다). 오류가 남은 채 서랍을 닫으면 다시 열지 않고 화면 위에 '보유 종목 편집에 확인할 칸이 있습니다'와 '편집 열기'(첫 오류 행으로)를 둔다. 종목 화면 '포트폴리오에 넣어 보기'로 오면 이미 있던 종목이어도 서랍을 열고 그 행의 수량 칸으로 포커스. 구역마다 검색으로 종목을 더하고(채권 구역은 채권 ETF만 나온다, 더하면 그 행의 수량 칸으로 포커스), 수량·평균단가·손절선을 고치고, 행을 지운다. 평균단가는 사용자가 유일한 입력원이라 잠그지 않는다. 저장 전까지 바뀐 칸 아래에 '저장값 → 지금값'과 그 칸만 되돌리는 '되돌리기', 새 행에 '새로 추가', 뺀 행은 그 구역에 '저장하면 빠짐'과 '되살리기'로 남긴다. 미국 종목은 평가액 옆에 달러 금액(`price × quantity`)을 함께 쓰고, `risky`인 행은 이유 문장으로 경고한다(모르는 이유 코드는 기본 문장). 저장하지 않고 화면을 나가거나 포트폴리오를 바꾸면 '저장 / 저장 안 함 / 취소' 창으로 묻고(조정안 트리맵에서 수량을 바꿔 둔 때도 같고, 이때 '저장'은 바꾼 조정안을 '이대로 저장'과 같이 저장한다), 저장이 실패하거나 저장할 수 없는 칸이 있으면 화면에 남는다. 화면의 표가 지금 고른 포트폴리오의 것이 아니면 저장하지 않는다(스토어의 `rowsId`: 다른 포트폴리오를 고른 뒤 표 받기가 실패하면 앞 포트폴리오의 표가 남는데, 그 표가 새 대상에 저장되지 않게 한다. "보유 자산을 불러오지 못해 저장하지 않았습니다. …"). 새로고침·탭 닫기는 브라우저 기본 확인 창이다. CSV 올리기 버튼과 CSV 받기(누르면 '템플릿'과 '내 포트폴리오'를 고르고, 내보낼 자산이 없으면 바로 템플릿을 받는다. 내 포트폴리오는 저장하지 않은 변경과 만들던 처음 구성까지 화면 그대로이고 손절선은 형식에 없어 빠진다). 올린 CSV의 행은 편집 표를 바꿔 끼우고(좋은 행이 없으면 그대로 둔다) 저장은 사용자가 따로 한다.
2. **실시간 재계산**: 표가 바뀌면 200ms 디바운스로 `POST /portfolio/evaluate`를 부르고, 응답이 오면 아래 영역을 모두 다시 그린다. 수량을 읽을 수 없는 행(빈칸, 0 이하)은 보내지 않고 그 행에 "수량을 넣어 주세요"(현금은 "금액을 넣어 주세요")를 띄운다. 저장 전까지는 "저장하지 않은 변경" 표시를 둔다. 늦게 도착한 이전 응답은 버린다.
3. **요약**: 맨 위 줄에 내 투자 성향(이름, 내 정보 링크, 글자색은 성향별 `--profile-stable`·`--profile-neutral`·`--profile-aggressive`)과 평가액을 큰 글자로 보인다(사용자 피드백 2026-12-21). 그 아래 주인공 숫자 손실이 난 달의 평균 손실(원화, 아래에 '평가액의 Y% · 20달 중 1달은 Z원보다 클 수 있음', Z는 95% 예상 월 손실이고 0이면 뒤 문구를 뺀다. 사용자 피드백 2026-12-23)과 그 바로 옆에 작은 글자로 예상 변동성(연)·목표 변동성(투자성향). 이 손실이 예상 변동성을 한 달로 줄여 원화로 바꾼 값이라 한 줄에 붙인다(막대는 뺐다, 사용자 피드백 2026-12-21). 예상 변동성이 목표를 넘으면 그 숫자 앞에 5번 느낌표. 한 달 뒤 평가액 범위(만 원 단위 글자와 범위 띠 위 지금 평가액 파란 점, 성과 보기와 같은 모양), 실효 종목 수·분산 효과, 기준일·계산 방법은 '자세한 위험 분석' 안에 둔다. 직전 저장 상태와의 차이는 부호(+/−)와 숫자로 쓴다.
4. **보유 종목 트리맵**: SVG로 그린다(squarified, `portfolio.js`의 `squarify`). 넓이는 비중(비중이 0인 자산은 빼고 개수를 밝힌다), 색은 종목 위험 등급(`--tile-1~5`, 현금은 `--tile-cash`). 칸은 등급 색을 띤 색유리이고, 판 뒤의 하나뿐인 백색 빛이 마우스를 따라다니며 비춘다(마우스를 누르고 있는 동안은 자리를 지킨다. 판 가장자리 100px(낮은 판은 짧은 변의 22%) 안에서 급히 어두워져 완전히 꺼지고 판을 떠나도 꺼지며, 꺼져도 유리의 등급 색은 남는다. 올린 적이 없으면 꺼져 있고, 처음 올리면 가장 가까운 변의 바깥에서 마우스 자리로 빠르게 들어온다(`lightEntry`). 손가락은 누른 자리에서 켜지고 떼도 남으며 판 밖을 누르면 꺼진다. 손가락으로 켠 빛은 가장자리에서도 어두워지지 않는다, 사용자 요청 2026-12-23). iOS 리퀴드 글래스처럼 볼록하게 말린 가장자리에서 뒤의 빛이 굴절한다(`glass.js`, WebGL: 표면 기울기 → 스넬 법칙 → 꺾인 자리의 빛. 파장별 색 번짐, 왼쪽 위·오른쪽 아래의 얇은 반사는 마우스를 따라 최대 32° 돈다). 집어 든 칸은 놓여 있을 때의 농도를 그대로 지니고, 제자리에서 멀어지면 뒤의 화면(다른 칸의 글자·로고, 맨빛, 판 밖)을 불투명 유리처럼 옅고 뿌옇게 비추며(`backdrop-filter`) 가장자리에서 휘게 한다. 누르면 칸이 최대 6px 눌렸다가 한 번 살짝 되튄다(동작 줄이기 설정이면 눌리지 않는다). WebGL이 없으면 등급 색 단색이다(사용자 요청 2026-12-23). 칸은 2px 틈으로만 나누며, 자산군 박스는 윗선 색(`--group-*`: 주식 파랑·채권 하늘·현금 회색)으로 가르고, 하위 칸은 머리글과 틈으로만 나눈다. 폭 130px·높이 110px 이상인 칸은 이름을 본문 크기로 키운다(사용자 요청 2026-12-23). 칸에는 넉넉할 때 종목명과 주 수('12주')를, 현금 칸에는 종목명 자리에 통화 기호('₩', 달러는 '$')를, 주 수 자리에 가장 큰 단위로 줄인 금액('137만', 아래는 버림, `shortMoney`, 전체 금액은 정보 창)을 쓰고(낮은 칸은 이름 옆에 자리가 있을 때만, 사용자 요청 2026-12-23. 저장본에서 바뀐 수량·금액은 저장할 때까지 '24주 → 31주'를 어두운 알약에 늘면 `--rise`, 줄면 `--fall` 색으로 쓰고 자리가 모자라면 지금 값만 쓴다. 처음 구성은 저장본이 없어 칸 크기를 처음 바꾸기 전 수량을 앞 값으로 쓴다. 넓이가 비율, 색이 등급이라 숫자·등급 글자는 뺐다, 사용자 피드백 2026-12-21), 범례 앞에 '위험 등급' 글자와 등급 이름을 둔다. 칸에 마우스를 올리면(휴대폰은 짧게 누르면) 칸 아래에 정보 창: 종목명·티커(시장)·수량·비중·위험 등급(점수)·평가액·위험 기여·예상 변동성(연)(현금은 통화이고 위험 기여·예상 변동성은 두지 않는다). 판이 창 높이를 채운 화면에서 칸 아래에 자리가 없으면 정보 창과 수량 입력 창을 칸 위, 위에도 없으면 칸 안의 이름 두 줄 바로 아래(그럴 높이도 없으면 칸 안쪽 아래)에 띄운다(`popPlace`). 브라우저 `title` 설명 창은 쓰지 않는다(느낌표 목록과 겹쳐 떴다). 자산군으로만 묶는다(사용자 피드백 2026-12-21, `assetSlice`. '자산군 | 군집 | 종목'과 '비중 | 위험 기여' 전환은 뺐고, 군집 한도 넘음은 '자세한 위험 분석'의 군집별 배분에 빨간 숫자로 남는다): 바깥 칸 주식·채권·현금(늘 셋 다)을 지금 비율(넓이 기준 값의 합)대로 한 방향으로만 나눈다(넓은 화면은 좌우, 판 폭이 480px보다 좁으면 위아래이고 판을 480px로 높인다. 판 높이는 64rem 이상에서 범례 자리를 뺀 남은 창 높이를 채우고(최소 420px), 그 아래에서는 폭의 0.54배로 260~380px이다, `mapHeight`). 지금 0인 자산군도 이름·'0.0%'·+·느낌표가 겨우 들어가는 좁은 칸으로 남긴다(좌우로 나누면 폭 46px에 셋을 위아래로 쌓고, 위아래로 나누면 높이 24px 한 줄, 사용자 피드백 2026-12-21). 0은 아니어도 아주 작은 자산군(칸을 끌고 남은 현금 몇천 원)은 비율대로면 선 하나로 줄어 이름과 단추가 경계를 벗어나므로 최소 길이(좌우 62px, 위아래 50px)를 지킨다. 좌우 최소 길이는 현금 칸에 '5,000만'이 들어가는 폭이고, 좁은 칸의 +와 느낌표는 비율 아래에 나란히 둔다. 나머지 칸이 남은 길이를 비율대로 나눈다. 종목이 하나도 없으면 빈 칸 셋을 이번 기준 비율대로 나누고, 기준 비율도 없으면 1/3씩 똑같이 나눈다. 자산군 칸 느낌표를 올리거나 누르면 실제 칸은 그대로 두고, 그 자산군 칸에만 같은 자리·크기의 가상 상자(초록 `--goal` 테두리)가 나타나 그 자산군의 이번 기준 비율(`allocation.applied`, 평가 결과가 없으면 `/auth/me`의 `allocation`) 길이로 늘고 준 뒤 '주식 목표 57.6%'를 보인다(사용자 피드백 2026-12-21: 다른 자산군 상자는 띄우지 않는다). 상자는 그 칸의 시작 자리에서 늘고 줄며, 판 끝을 넘으면 안쪽으로 당긴다. 기준이 0%이면 좁은 칸 길이다. 상자가 떠 있는 동안 그 자산군의 지금 칸 테두리는 빨강(`--danger`)이다. 끄면 지금 칸 크기로 돌아간 뒤 사라진다(`transform`·`width`·`height` 450ms, 움직임 줄이기면 없음, 사용자 피드백 2026-12-21). 기준의 출처 풀이(`allocBasisText`)는 그 상자의 `title`이다. 자산군은 백엔드 `asset_group`과 같은 규칙(`assetGroup`, ETF는 안에 든 자산, 원자재·그 밖은 주식)이다. 주식 칸은 종목이 생기면 안에 '주식'·'ETF' 하위 칸(있는 쪽만, ETF 여부는 편집 표 행의 `is_etf`)으로 감싸고 그 안을 넓이 값으로 나눈다. 칸 띠에는 이름과 지금 %, 오른쪽 끝에 + 단추를 둔다. +를 누르면 단추 아래에 추가 창(`AddAssetPop.vue`): 주식 칸은 '주식 | ETF', 채권 칸은 채권 ETF를 `/instruments/search`(구역 `stock`·`etf`·`bond`)로 찾아 고른 뒤 수량을, 현금 칸은 '원화 | 달러'를 고른 뒤 금액을 넣고 '추가'로 편집 표에 더한다(현금 칸의 +는 평가 결과가 없는 처음에만 있다. 이미 있는 자산이면 새 행 대신 그 수량으로 바꾼다, 사용자 피드백 2026-12-21). 트리맵 바로 위에 점검할 곳 수를 빨간 숫자와 느낌표 아이콘으로만 둔다(예: '4 !', 화면 낭독기와 `title`은 '점검할 곳 4개', 세는 것은 `markCount`, 0개면 두지 않는다. 판에 그린 느낌표 개수다: 항목 수로 세면 한 칸에 둘(비중 한도 + 하락 전환)이 붙거나 느낌표를 못 그리는 작은 칸(28×22 미만)이 있을 때 눈으로 센 개수와 어긋난다. 작은 칸의 항목(휴대폰에서는 모든 칸의 항목)은 칸 정보 창에 빨간 목록으로 보인다. 예상 변동성 항목은 요약 느낌표에 있어 세지 않는다, 사용자 피드백 2026-12-21). 이름과 숫자가 함께 들어가지 않는 띠는 이름만 쓴다. 칸을 누르거나(손가락은 0.5초 꾹 눌렀다 그대로 떼기, 그 전에 8px 넘게 움직이면 스크롤로 보고 취소) Enter로 칸 아래에 수량 입력 창을 연다. 입력은 편집 표의 그 행 수량을 바로 바꾸고(2번 재계산 흐름), 비중 넓이는 표의 수량 × 1주 값(`value_krw ÷ quantity`)으로 그려 응답을 기다리지 않고 입력하는 즉시 바뀐다. 창에는 '저장본 수량 → 지금 수량'(현금은 원·달러, 저장본에 없는 행은 '새로 → …')을 보인다(사용자 피드백 2026-12-21). 이 창에서 고치는 행(`inlineKey`)의 수량 오류(지우고 새로 치는 중의 빈칸)는 창 안에 보이고, 빈칸이라 재계산에서 빠진 동안에도 마지막으로 본 그 자산 행으로 칸을 지키며(0을 넣어 칸이 사라져도 창은 그 자리에 남는다), 편집 서랍을 열거나 서랍 안내 줄을 띄우지 않는다. 보낼 행이 하나도 없어져도(하나뿐인 종목을 지우는 중) 창이 열린 동안은 직전 평가 결과를 지켜 트리맵과 창이 내려가지 않게 하고, 빈칸·0인 채로 창을 닫으면 그때 결과를 지운다. 행이 없으면 결과 판(요약·트리맵·조정안)은 그리지 않는다(리뷰 2026-12-22). 창에는 '종목 화면'(종목 대시보드로)·빼기 아이콘(행을 지운다. 0을 넣으면 칸이 사라지고 0주 행은 저장이 막히므로 빼기는 이 아이콘으로 한다, 리뷰 2026-12-22)·'닫기'가 있고 Enter·Esc·창 밖 누르기로 닫는다. 칸마다 이름·비중·위험 기여·등급을 읽어 주는 이름을 단다. 같은 내용의 목록은 주 화면에 두지 않는다(편집 서랍에 있다). **칸 끌기**(설계 `docs/superpowers/specs/2026-12-23-treemap-resize-design.md`): 마우스로 종목 칸 안쪽의 변을 끌거나 초점 둔 칸에서 화살표(1주, Shift는 10주)를 누르면 수량이 정수 주로만 바뀌고, 다음 주로 넘어가기 전까지는 손을 35%만 따라 늘어나며 버티다가 넘어가는 순간 툭 붙고(240ms, 한 번만 살짝 지나침, 움직임 줄이기면 없음, 5.5의 예외, 사용자 요청 2026-12-23) '12주 · 8.4%'를 보인다. **트리맵에서는 총액이 바뀌지 않는다**(사용자 결정 2026-12-23): 새 돈은 '추가 투자'로만 들어오고, 실제 보유를 바로잡는 것은 편집 서랍·CSV로 한다. 주식을 줄인 돈은 주식 칸 끝의 점선 빈 칸(`store.freedKrw`)으로 남고, 늘리면 빈 칸을 먼저 쓴 뒤 원화 현금을 쓰며, 모자라면 멈춘다(채권을 줄인 돈은 바로 현금). 표에는 처음부터 원화 현금으로 적어 두고 화면에서만 떼어 보이므로 평가·조정안은 저장할 모습으로 계산하고, 저장하면 빈 칸은 현금이 된다(트리맵 아래에 그 금액을 알린다). 빈 칸을 누르면 0.1번과 같은 전환으로 종목 탭의 담기 화면에 가서 빈 칸 금액 안에서 담는다(사용자 피드백 2026-12-23). 돌아오면 고치던 표에 담은 종목이 들어가고 저장은 직접 누른다(`store.openSlot`·`takeSlot`). 종목 탭에서 새로고침해도 고치던 표가 남고, 다른 화면으로 나가면 저장할지 묻는다. 수량 입력 창과 + 추가도 같은 규칙이다(+는 `/instruments/quotes`의 원화 한 주 값으로 셈하고, 현금을 넘으면 담을 수 있는 수량과 '추가 투자'를 안내한다. 창을 빈칸으로 닫으면 열 때 수량으로 돌아간다). 최소 1주이고, 1주가 6px보다 작으면 여러 주씩 움직인다. 끄는 동안 줄 나눔을 고정하고 놓으면 다시 정렬한다. Esc는 끌기 전으로 되돌린다. 손가락은 0.5초 꾹 눌러 칸이 잡힌 뒤(테두리와 진동) 움직이면 끌린다: 변에서 24px(칸이 작으면 한 변의 1/3) 안을 잡았으면 크기 조절, 가운데면 아래 칸 버리기이고, 잡히기 전에 밀면 화면이 스크롤된다(`nearGrip`, 사용자 승인 2026-12-23). 현금 칸은 채권과 맞닿은 변(좌우로 나누면 왼쪽, 위아래로 나누면 위. 그 변에 막대를 보인다)만 끌고, 주식 빈 칸과만 돈을 주고받는다(`cashDrag`, `store.moveCash`): 좁히면 빈 칸이 커지고, 빈 칸을 다 받으면 더 넓어지지 않는다. 달러 현금은 환전이라 끌지 않는다. 금액은 총액의 1/10000~1/1000이 되는 10의 거듭제곱(`cashStep`, 1,900만 원이면 1만 원)으로 움직여 버티지 않고 손을 그대로 따라온다. 화살표는 그 한 칸, Shift는 10칸이며 '7,200,000원 · 30.3%'를 보인다. 처음 구성의 현금은 경계로 정한다. **칸 버리기**(사용자 요청 2026-12-23): 칸 가운데를 잡아 끌면 칸째로 손을 따라오고(손이 판을 벗어나면 절반만), 판에서 44px(창 끝까지 자리가 좁은 쪽은 그 절반) 넘게 벗어나는 순간 손끝으로 튀어나가며 빨간 '삭제하기'가 붙고 그때 놓으면 그 종목을 뺀다(판 안에서 놓거나 Esc면 그대로). 평가액은 칸 끌기와 같이 빈 칸(채권은 원화 현금)이 받고, 수량 입력 창의 빼기도 같다. 편집 서랍에서 그 종목만 되살리거나 수량을 되돌리면 끌기·버리기로 현금이 주고받은 돈도 함께 되돌린다(`restore`, 그 뒤 현금을 직접 고쳤으면 고친 값을 지킨다. 받은 현금을 다른 종목을 늘리는 데 써서 원화 현금이 모자라면 되돌리지 않고 그 행에 이유를 보인다). 현금 칸은 버리지 못하고 수량 입력 창도 열리지 않는다(총액이 바뀐다). 처음 구성에서는 담은 주식을 장바구니에서 빼고, 채권 칸은 '담지 않음'이 된다.
   - **설명**: 트리맵 아래에는 넓이·색·누르기 설명 문구를 두지 않는다(사용자 피드백 2026-12-21). 터치 기기(`pointer: coarse`)에만 꾹 누르기 안내 한 줄(`TOUCH_HINT`)을 둔다. 빠진 자산 개수만 둔다. 끌어서 비중을 바꾸는 편집(맞바꾸기·밖으로 빼기·가장자리 크기 조절)은 없앴다(사용자 피드백 2026-12-21). 수량은 트리맵 수량 입력 창이나 편집 서랍에서 고친다.
   - **종목 로고**: 칸 가운데에 종목 로고를 둔다(`logo.js`의 `logoBox`: 칸 폭·높이의 절반까지, 최대 56px. 글자 두 줄 자리(48px, 이름을 키운 칸은 58px) 위로는 올라가지 않고 16px보다 작아지면 뺀다. 로고가 없는 종목·현금은 두지 않는다, 사용자 요청 2026-12-23). 종목 상세(5.4)의 이름 왼쪽에도 36px로 둔다(없으면 자리도 비우지 않는다). 종목 목록·표·상세·트리맵의 로고 오른쪽 아래에는 시장 국기(한국·미국, `public/flags/`)를 작게 겹친다(`logo.js`의 `flagBox`. 로고가 없으면 국기도 없다, 사용자 요청 2026-12-23).
   - **조정안 단추**: 트리맵 왼쪽 위 첫 단추가 화면의 유일한 '조정안 보기'다. 조정안을 받으면 트리맵 자리가 아래 '조정안 보기' 비교로 바뀌고, 비교 왼쪽 위의 '조정안 끄기'를 누르면 조정안을 지워 트리맵 하나로 돌아온다.
   - **추가 투자**(`NewMoneyForm.vue`, 사용자 결정 2026-12-23): '조정안 보기' 옆 단추로 새로 넣을 돈(1원~1조 원)을 받아 처음 구성(0.1번)과 같은 판(`BuilderStage.vue`)을 연다. 가진 자산은 그대로 두고 새 돈만 기준 비율에서 현금을 뺀 주식:채권으로 나눈다(55:30:15면 65:35, 현금 몫은 두지 않는다. 사용자 결정 2026-12-23): 채권 몫은 채권 ETF(이미 가진 기본 채권이 있으면 그것)로, 주식 몫은 점선 빈 칸으로 남는다. 채권을 정수 주로 사고 남은 돈과 채권을 담지 않은 몫도 주식 몫이다. 빈 칸을 누르면 0.1번과 같은 전환으로 종목 탭에 가서 주식 예산 안에서 직접 담거나 자동으로 채운다(넘겨 담으면 채권이 빠지므로 막는다). 주식·채권 경계를 끌면 새 돈의 비율만 바뀐다(가진 자산 안으로는 들어가지 않는다). 이미 가진 종목을 더 담으면 한 칸으로 합쳐 '60주 → 65주'로 보이고, 가진 자산은 끌거나 버릴 수 없다. 저장하면 담지 않은 주식 몫은 원화 현금이 되고, 단가·손절선은 그대로이며 점검 기준일을 옮기지 않는다(`from_proposal: false`). 진단 비교는 가진 종목을 줄이는 안이라 두지 않는다. 저장하지 않은 변경이 있거나 평가 결과에 없는 보유 종목이 있으면(재계산 실패) 시작하지 않고, 담는 동안 저장본이 달라지거나 다른 포트폴리오를 열면 버린다(`keepFor`).
   - **변경 전·후 견주기**: 저장하지 않은 변경이 생기는 즉시(현금 칸만 끌어 주식 빈 칸을 만든 때는 되돌리기만) 그 옆에 변경 전·후 단추 하나와 되돌리기 아이콘(저장본으로 되돌리기, `store.revert`), 저장 단추가 생긴다. 단추 글자는 지금 보이는 쪽('변경 후'/'변경 전')이고, 누를 때마다 저장본(`savedResult`와 저장본 수량) 트리맵과 바꾼 트리맵을 오간다. 보기만 바꾸고 편집 표는 그대로이며, 변경 전 보기에서는 수량 입력 창과 +를 막고, 표를 고치면 바꾼 트리맵으로 돌아온다(사용자 피드백 2026-12-21).
   - **조정안 보기**(`ProposalCompare.vue`, 사용자 요청 2026-12-23): 조정안을 부르면 처음 구성의 진단 비교(0.1)와 같은 화면(`TreemapCompareStage.vue`)으로, 트리맵이 조정안으로 바뀐 뒤 왼쪽 '내 포트폴리오'와 오른쪽 '조정안'으로 갈라진다(휴대폰은 단추로 하나씩. 바꾼 안은 처음부터 불투명하게 미끄러져 빈 화면이 끼지 않는다). 올린 칸의 변경 안내 한 줄은 바꾼 안 트리맵 바로 아래에 둔다. 그동안 64rem 이상에서는 비교가 폭을 다 쓰고 요약·AI 진단 요약은 그 위에 두 칸으로 나란히 둔다. 요약의 평균 손실·예상 변동성은 조정 뒤 값(응답의 `after`, 수량을 바꿨으면 다시 평가한 값)과 지금과의 차이다. **내 포트폴리오**는 지금 표의 평가 결과이고 보기만 한다. **조정안**은 넓이가 `weight_after × 지금 총액`(`portfolio.js`의 `proposalView`. `diff_krw`를 지금 평가액에 더하면 위험 종목을 뺀 조정안에서 현금 칸이 뺀 금액만큼 작아진다, 리뷰 2026-12-22), 기준 비율은 조정안의 `allocation.applied`이고, 0주가 된 행은 빠지며 새로 붙인 카드·채권도 칸이 된다. 점수·변동성·군집은 지금 평가 행(새 카드는 카드)에서 읽는다. 두 트리맵 모두 점검 느낌표·수량 입력 창·+를 두지 않는다(조정 뒤 남는 항목은 7번 상세에 있다). 칸 정보 창에 '조정 현재 → 제안' 수량을 더한다. **조정안 고치기**: 조정안의 종목 칸은 4번의 칸 끌기·화살표·칸 버리기로 수량을 바꾸거나 뺀다. 차액은 조정안의 원화 현금이 받아 총액이 그대로이고 현금이 모자라면 멈춘다. 현금 칸은 끌거나 버리지 못한다. 바꾼 수량은 스토어 `proposalEdits`에만 두고(`editProposal`) 편집 표는 바꾸지 않으며, 7번의 영수증·지표·남은 초과와 '이대로 저장'이 바꾼 수량을 따른다(지표와 남은 초과는 200ms 디바운스로 `POST /portfolio/evaluate`, 받기 전에는 계산 중으로 보인다). 바꾸면 '처음 조정안 | 바꾼 조정안' 토글이 생겨 바꾼 것을 둔 채 오가고, 오른쪽 트리맵 제목도 보이는 쪽에 따라 '조정안'·'바꾼 조정안'이다. 성과를 보고 돌아오면 갈라지는 움직임 없이 바로 비교를 보인다. 처음 조정안을 보는 동안은 끌지 못하고, 지표·저장은 보이는 쪽을 따른다. 바꿀 것도 경고도 없으면(`nothing_to_do`) 비교로 가지 않고 '조정안 보기' 단추 아래에 '지금은 조정할 게 없어요' 팝업만 띄운다(아무 데나 누르거나 Esc로 닫는다. 카드를 직접 고르거나 위험 종목을 뺀 상태면 비교를 지킨다). 조정안을 끄거나 다시 계산하면(카드 빼기·바꾸기, 채우기 방식, 위험 종목 빼기) 바꾼 수량은 사라진다.
   - **군집 묶음**: '주식' 하위 칸(ETF가 아닌 주식) 띠 오른쪽 끝의 '묶음' 단추를 켜면 그 안을 군집(`cluster_id`, 이름은 `groupLabel`)별 칸으로 다시 나눈다(사용자 피드백 2026-12-21). 군집 칸에는 군집 한도 항목(`cluster_over_limit`) 느낌표가 붙는다. 이름이 들어가지 않는 좁은 군집 칸도 띠 자리를(위에 둘 수 없게 낮은 칸은 왼쪽에 세로로) 남겨 옅은 면과 첫 글자로 묶음임을 보이고, 폭과 높이가 모두 모자라면 글자 없는 얇은 띠만 둔다(사용자 피드백 2026-12-23). 군집 정보가 없으면 단추를 두지 않는다.
   - **변경 상세표**: 저장하지 않은 변경이 있으면 트리맵 아래에 저장본 평가와 지금 평가를 견준 표(처음에는 접혀 있고 '변경 상세표'를 눌러 펼친다, 사용자 피드백 2026-12-21)(평가액, 손실이 난 달의 평균 손실, 예상 변동성, 분산 효과, 실효 종목 수와 고친 자산의 수량·비중·위험 기여). 차이는 부호와 함께 늘어나면 빨강, 줄어들면 파랑. 저장은 머리말 저장 아이콘, 되돌리기는 트리맵 왼쪽 위 아이콘이다.
5. **점검 항목**: 따로 칸을 두지 않고 붙을 자리에 빨간 느낌표로 단다(사용자 피드백 2026-12-21, `checkPlaces`). 종목·현금 칸에는 `asset_over_limit`과 하락 전환(설계 6.6), 자산군 바깥 칸에는 `allocation_off`(느낌표 문구는 짧게 '목표 61.0%보다 19.0%p 적습니다', `allocMarkText`. 알림·조정안의 긴 문장은 그대로), `cluster_over_limit`은 군집별 배분의 빨간 숫자로 보이고 트리맵에서는 '묶음'을 켰을 때만 군집 칸 느낌표로 보이며(그래서 트리맵 위 개수도 묶음에 따라 달라진다), 요약의 예상 변동성 앞에는 `sigma_over_target`. 느낌표에 마우스를 올리면 느낌표 바로 아래에 항목이 작게 뜨고(종목 칸의 설명 창 `title`은 그동안 빼서 겹치지 않게 한다)(목록 폭이 왼쪽에 들어가면 느낌표 오른쪽 끝에 맞추고 아니면 왼쪽 끝에서 편다), 누르면 고정된다(다시 누르기·Esc·다른 칸 누르기로 닫힘). 느낌표 누르기는 종목 이동으로 번지지 않는다. 가로 28px·세로 22px보다 작은 칸은 느낌표 없이 칸 이름에 개수만 읽힌다. 문장 예: "예상 변동성 47.2%가 중립형 기준 44.8%를 넘습니다", "'반도체' 묶음의 위험 기여 58.0%가 한도 50.0%를 넘습니다", "목표 61.0%보다 19.0%p 적습니다"(자산군 칸).
6. **군집별 배분**(집중 진단): 묶음마다 이름과 그 묶음의 내 종목, 비중(회색)·위험 기여(파랑) 작은 막대 두 개와 수치. 위험 기여 내림차순, 위험 기여 막대에 투자성향 묶음 한도 점선, 한도를 넘은 수치는 빨간 글자. 시장 지수 ETF 묶음(`asset-index`, 3.6)은 한도를 보지 않아 빨간 글자로 쓰지 않고, 그 묶음이 있으면 캡션에 그렇다는 한 문장을 더한다. 군집(`g-…`)은 이름을 누르면 `/stocks?c=`(종목 탭의 묶음 걸러 보기)로, 머리에 '종목 탭 지도에서 보기'. 시장만 다른 같은 업종 대체 묶음처럼 이름이 겹치면 '반도체·전자 (국내)'처럼 시장을 붙이고, 경고·조정안 문장도 같은 이름을 쓴다(`copy.js`의 `groupLabel`). 이 목록의 이름은 업종만 짧게 쓰고(전체 이름은 `title`), 업종이 겹치는 줄은 종목 앞에 담은 종목의 시장을 붙인다('반도체·전자  미국 · Micron Technology, Inc.', `clusterRowText`). 군집 한도 문구는 '분산 효과를 높이라'가 아니라 '같이 움직이는 종목 묶음에 비중이 몰렸다'로 쓴다(3.5의 7번: 군집 분산이 업종 분산보다 변동성을 낮추지는 않았고, 군집은 업종이 놓치는 동조 위험을 보여 주는 용도다).
7. **조정안**: 트리맵 바로 아래에 둔다. 조정 뒤 모습은 비교 트리맵(4번 '조정안 보기')이 보이고, 거기서 바꾼 수량을 이 칸도 따르며, 손실 변화 한 줄·근거 말고 채우기 방식·덜기·채우기·남은 항목·위험 종목은 '조정안 상세'에 접어 둔다(사용자 피드백 2026-12-21). '이대로 저장'(바꿀 것이 있을 때만)과 다시 계산 아이콘은 비교 트리맵 위 왼쪽, '조정안 끄기' 옆에 두고, 닫기 단추는 두지 않는다('조정안 끄기'로 닫는다, 사용자 요청 2026-12-23). 버튼은 경고가 없어도 켜져 있다(바꿀 것도 경고도 없으면 "지금은 조정할 게 없어요"). 결과는 '덜기 → 채우기' 영수증 한 장이다(설계 4.8). 덜기는 금액이 준 행(종목 `현재 → 제안` 수량과 금액, 채울 때 쓴 원화 현금은 '원화 현금에서'), 채우기는 카드 묶음, 늘리는 종목·채권, '현금으로 두기'(원화 현금이 는 몫)이고 두 합계는 같다(총액 고정). 심리 지수로 적용 현금 비율이 기준보다 올라 '현금으로 두기'가 생기면 `copy.js`의 `KEEP_CASH_NOTE`(공포 구간이 되면 채울 후보를 알린다)를 붙인다. 순서는 결과부터다: 손실이 난 달의 평균 손실 변화 한 줄('지금 → 조정 뒤 (차이)', `lossChangeText`) → 채우기 방식 토글(응답 `fill_mode`가 `core`·`hybrid`일 때만, '지수 ETF로 채우기'·'지수 ETF + 종목 카드' 두 버튼. 누르면 고른 카드를 버리고 그 모드로 다시 부르고, 고른 값은 브라우저 localStorage `proposal.fillMode`에 둔다. 고른 적이 없으면 `auto`로 보낸다. `stock`은 API에만 있다) → 영수증(행마다 금액 막대, 덜기 회색·채우기 파랑, 종목 수량에 '주') → 요약 메모와 남은 초과 → 위험 종목 → '반영 안내 한 줄 → '왜 이렇게 제안했나요?'(기본 접힘: 이번 기준·지금·조정 뒤 자산군 비율 막대(주식·채권·현금을 진한 파랑→옅은 파랑), 단계 설명, 조정 전후 예상 변동성·가장 큰 위험 기여). 조정안은 그것을 계산한 표와 짝이라 표가 바뀌면 고른 카드·뺀 위험 종목과 함께 지운다. `steps`가 비면 영수증 없이 남은 초과만 보여 준다. 남은 초과에 `cluster_over_limit`이 있으면 `PROPOSAL_TO_CURATION_NOTE`(카드를 그 묶음 밖 후보로 바꿔 보라는 문장)를 붙인다. `risky`는 이유 문장(총점과 비교하지 않음)과 '빼고 다시 보기'다: 그 종목을 지금 평가액만큼 원화 현금으로 바꾼 보유 목록으로 다시 부르고 편집 표는 그대로 둔다. '이대로 저장'은 제안 수량(뺀 종목은 행을 지움)을 편집 표에 넣고 바로 `from_proposal: true`로 저장한다(사용자 피드백 2026-12-21). 0인 행(다 덜어 낸 종목·다 쓴 현금, 사용자가 0을 넣어 둔 행도)은 모두 지우고 저장한다(남기면 0주 행에 저장이 막힌다, 리뷰 2026-12-22). 그 밖의 표 오류로 저장하지 못하면 표에 넣은 상태로 남고 다음 저장이 `from_proposal: true`다. 저장하면 `/auth/me`를 다시 받아 다음 점검일을 고친다.
8. **카드 묶음**: `fill_mode`가 `hybrid`·`stock`일 때 조정안 채우기 칸 안에만 둔다(`core`는 카드가 없다)(독립 큐레이션 영역과 '넣어 보기'는 없다. 같은 종목이 두 곳에 다른 수량으로 보이지 않게, 설계 `docs/superpowers/specs/2026-12-10-main-screen-design.md`). 카드마다 종목 이름, 묶음 관계("'`style_name`' 묶음의 국내(미국) 후보 중 시가총액 상위 종목", `copy.js` `cardRelation`), 수량·금액, 추천 점수와 종목 위험 점수(균등), 갈래 근거 문장(`situations`마다 사실 → 이론, ⓘ 출처. 5.5, `RecommendReasons.vue`)과 그 아래 `RATIONALE_NOTE`. '빼기'는 그 카드를 뺀 `cards`로, '바꾸기'는 `alternatives`에서 고른 후보를 같은 자리에 넣은 `cards`로 조정안을 다시 부른다. 바꾼 카드가 그사이 후보에서 빠져 400 `fields.cards[i].symbol`이면 그 문장을 띄우고 서버가 다시 고르게 둔다.

### 5.4 종목 대시보드

배치(종목 탭 사이드바의 상세 상태, JMC-111. 5.2 `/stocks/:market/:symbol`). 세 구역이다. **머리(고정)**: '목록' 단추와 즐겨찾기 별, 짧은 이름과 '보유' 칩(지금 포트폴리오의 평가 결과에 있을 때), 시장·코드·업종·현재가, 원래 이름(짧은 이름과 다를 때), 소속 묶음 줄 '묶음: 이름'(응답 `cluster`. 누르면 목록이 그 묶음 걸러 보기(`/stocks?c=`)로 바뀐다. 지도 점이 아닌 소속 종목(`in_map: false`)도 있다. `null`이면 '지도에 없는 종목'), 거래정지 문장. **본문(스크롤)**, 이 순서: ① `cluster`가 `null`이면 점선 테두리 안내 '이 종목은 지도에 없습니다'와 까닭(`cluster_reason`: `sector` '같이 움직이는 묶음에 들지 못해 업종으로만 묶인 종목', `outside` '시장 지수 ETF·채권·업종이 없는 종목은 종목 묶음에 넣지 않습니다', `no_clusters` 군집 결과 없음) ② **AI 해설**(4.3 commentary. 만드는 동안 '해설 만드는 중…', 문장이 오면 줄마다 글머리 항목과 작은 회색 출처 줄 '위험 점수 {as_of} 기준 · AI가 쓴 글이니 아래 수치를 확인하세요'(`source: rule`이면 '정해 둔 문장으로 만든 해설입니다'). `lines`가 없거나 요청이 실패하면(횟수 제한·서버 오류) 칸을 남기고 까닭을 쓴다: `no_score`는 '위험 점수가 없는 종목이라 해설을 만들지 않았습니다.', 그 밖은 '지금은 해설을 만들 수 없습니다. 아래 수치를 확인하세요.') ③ 주인공 숫자(등급 이름을 크게, 옆에 '위험 점수 n점'과 다섯 등급 눈금, 기준일) ④ '매월 샀다면'(3.8 적립식, 아래 '칸') ⑤ 접힌 칸 여섯(`<details>`. 제목 옆에 한 줄 요약을 두어 펴지 않아도 값이 보인다): 주가와 200일선(요약은 추세 문장, 정지 중이거나 추세가 없으면 현재가) · 세부 요인('변동 86 · 하락 82 · 유동성 38 · 재무 78', 값이 없는 갈래는 '없음') · 가격 수준('PER 9.8배 · PBR 1.3배', ETF는 'ETF는 산출하지 않음', PER가 없으면 '산출하지 않음') · 업황·실적(영업이익 증가율 문장. 안에 출렁임(이 종목 예측 변동성 점과 업종 중앙값 선, `sigma_ann_n`)과 업종 지표) · 공시(요약 문장 한 줄. 안에 최근 3건, 나머지는 '모두 보기') · 뉴스(AI 요약이 센 건수 'MM/DD HH시까지 24시간 기사 n건', 그 숫자가 없으면 요약 문장. 안은 아래 뉴스 칸) ⑥ 면책 문구. **바닥(고정)**: '넣을 포트폴리오' 상자와 '포트폴리오에 넣어 보기'(보유를 받는 동안은 끈다. 종목 탭이 열리며 시작한 받기가 담아 둔 종목을 넣은 뒤 주 화면의 받기가 저장본으로 덮어 그 종목이 사라진다. 묶음 칸의 골라 담기도 같다). 주가 차트(종가 파랑, 200일선 회색 점선, 마지막 종가에서 한 달 뒤 90% 가격 범위로 벌어지는 연한 파랑 부채꼴. 정지 중에는 부채꼴 없음)는 접힌 동안 폭이 0이라 펼쳤을 때 그린다. 뉴스 칸: 맨 위에 AI 요약(소식마다 한 항목인 글머리 목록)과 작은 회색 출처 줄 '기사 n건 기준 · MM/DD HH시까지 24시간 · AI 요약, 원문을 확인하세요'(만드는 동안 '요약 만드는 중…'. 요약이 없으면 칸을 남기고 작은 회색으로 까닭을 쓴다: 기사 부족이면 'AI 요약: MM/DD HH시까지 24시간 기사가 n건이라 요약하지 않았습니다. m건 이상이면 요약합니다.'(m은 응답 `min_count`), 하루 상한이면 다음 02시 뒤에 다시 만든다는 문장, 그 밖(실패·횟수 제한)은 '지금은 요약을 만들 수 없습니다. 아래 기사 원문을 확인하세요.'), 요약 문장('MM/DD 01시까지 24시간 기사 n건, 7일 n건'. 매시 세는 AI 요약의 건수와 창 끝이 달라 몇 시까지인지 쓴다)과 그 까닭 한 줄(`DIGEST_BASIS`), '최근 24시간 많이 다뤄진 이야기' 대표 제목 최대 3개와 '같은 이야기 기사 n건', 최근 3건, 나머지는 '모두 보기'). 칸은 카드 없이 선으로 나눈다. 뉴스 카드는 따로 받아 뉴스 검색 서버가 꺼져도(503) 다른 카드는 그대로 나오고 "뉴스 검색 서버에 연결할 수 없습니다."만 쓴다. 뉴스·공시 링크를 누르면 로그인한 경우 `POST /events`(`open_news`·`open_disclosure`)를 기다리지 않고 보낸다.

칸: 위험 점수(총점·등급은 머리의 주인공 숫자, '세부 요인' 막대 넷(이름마다 용어 설명)은 갈래 점수가 속한 20점 구간의 등급 색과 'n점 등급 이름', 희석성 공시 페널티가 있으면 "최근 1년 희석성 공시 +x점"처럼 네 갈래 평균과 총점의 차이를 밝힘, 플래그) / 주가와 200일선 차트, 추세 문장("200일선보다 12% 아래, 7개월째"), 가격 범위("90% 확률 범위 61,200~74,800원") / 가격 수준(PER·PBR이 업종 안에서, 최근 5년 안에서 어디인지 위치 막대. 적자면 "산출하지 않음", 경기순환 업종 안내) / 업황·실적(영업이익 증가율, 업종 지표: 같은 업종 중앙값의 영업이익 증가율·예측 변동성과 나란히. 중앙값 옆에 값이 있는 종목 수(`_n`)와 업종 종목 수(`peers`)를 함께 쓰고, 중앙값이 `null`이면 "값이 있는 종목이 5개보다 적음", `sector_stats`가 `null`이면 업종 비교 없이 이 종목 값만) / 공시 / 뉴스. '포트폴리오에 넣어 보기' 버튼. 포트폴리오가 둘 이상이면 버튼 옆 '넣을 포트폴리오' 상자로 고르고(기본은 주 화면에서 보던 것), 누르면 그 포트폴리오를 주 화면에 열어 행을 더한다(저장은 사용자가 따로). '매월 샀다면'(3.8 적립식, `DcaFold.vue`. 성과 화면의 탭이던 것을 옮겼다)은 접힌 칸 하나다. 접힌 줄에 조건 '2020-01부터 매월 1주씩 샀다면'(정액이면 '매월 300,000원씩')과 결과 '평가액 … / 지불액 … (+x%)'를 쓰고, 받는 중·오류·한 주도 못 삼 안내도 이 줄에 쓴다. 종목을 열 때 기본 조건(2020-01, 매월 1주, 벤치마크 KODEX 200)으로 한 번 계산한다. 펴면 시작 월(2016-01부터 마지막 종가 달의 앞 달까지), 방식(매월 1주·매월 정액), 정액이면 매월 금액(10만·30만·50만·100만 원). 지불액·지불액 대비·보유 주식 수·남은 현금(있을 때)·기간·매수한 달 수, 평가액과 벤치마크(같은 날 같은 금액) 차트, 종목과 벤치마크의 지불액 대비·실현 변동성·최대 낙폭 표, 한계(생존 편향·배당·수수료·세금 미반영, 과거 결과). 정액이 한 주 값보다 적어 한 주도 못 샀으면(`shares` 0) 평가액·차트·표 대신 그렇다는 안내만 둔다(지불액 그대로라 변동성·낙폭 0이 종목 결과로 읽힌다). 차트는 펼쳤을 때 그린다.

- 추세 기간: `ma200_days`가 21 미만이면 "n거래일째", 아니면 21거래일을 한 달로 보아 "n개월째"(내림).
- 페널티 문장은 총점 − (값이 있는 갈래 평균)이 0.05점을 넘을 때만 쓴다.
- 경기순환 업종: 소재·화학, 반도체·전자, 에너지, 자동차·운송장비, 건설, 운송, 경기소비재. 이 업종이면 가격 수준 카드에 PER 위치가 경기에 따라 크게 달라질 수 있다는 안내를 붙인다.
- 미국 종목은 위험 점수 카드(목록은 미국 행이 있을 때 범례 아래)에 가격 변동–하락 두 갈래가 함께 움직인다는 안내(3.2 갈래 간 상관)를 붙인다.
- 플래그 문구: `new_listing` 상장 1년이 안 되어 있는 기간으로만 계산, `insufficient` 거래일이 60일보다 적어 점수를 내지 않음, `suspended` 기준일에 체결이 없음(거래정지 또는 거래 없음).
- 거래정지(`suspended`) 화면: 이름 아래 "거래정지 또는 거래 없음 · 마지막 체결 {`forecast.last_trade`}"(없으면 "체결 기록 없음"), 현재가 날짜는 '종가' 대신 '기준가', 추세 문장은 숨기고 가격 카드에 '감자·병합은 거래 재개 뒤 과거 가격에 반영되어 그 전까지 차트가 끊겨 보일 수 있다' 안내(KIS가 정지 중에는 수정주가를 고치지 않는다). 가격에서 나오는 세 갈래(가격 변동·하락·유동성)가 비어 있으면 '없음' 대신 '거래정지로 측정 불가'(목록 작은 막대는 '정지'). 재무 갈래가 비었거나 `insufficient`이면 정지 탓이 아니므로 '없음'.
- 미국 종목 가격은 달러와 상세 응답 `fx`로 환산한 원화를 같이 쓴다(`fx`가 없으면 달러만).
- 추천 점수 카드: 총점과 갈래(추세·모멘텀·실적) 막대, `situations`마다 사실 문장과 이론 문장(5.5). 매수·매도 신호가 아니라는 안내를 붙인다.
- 보유 종목이고 `ma_breakdown`이면(evaluate `trend_down`, 설계 6.6) 하락 전환 사실 문장을 함께 보여 준다.

### 5.5 표현 규칙

- 디자인 기준은 `src/styles.css`의 변수와 공통 클래스다. 화면은 이것을 쓰고 화면에만 있는 배치만 scoped CSS에 둔다. 본문 폭은 72rem까지이고, 라우트의 `meta.wide`(포트폴리오 탭)는 폭 제한만 풀고 `meta.bleed`(종목 탭)는 여백까지 없앤다. 차트 색은 `src/theme.js`의 `chartColors()`로 같은 변수를 읽는다. 규칙은 `src/style-rules.test.js`가 검사한다.
  - 구조는 여백 → 1px 선(`--border`·`--border-control`) → 배경 단차(`--background`·`--surface-elevated`) 순으로 나눈다. 바탕은 가장 어두운 `--surface`이고 떠 있는 면(서랍·드롭다운·토스트·툴팁)은 한 단계 밝은 `--background`에 은은한 반투명 선(`--border-control`)을 둔다(어두운 바탕에서는 그림자만으로 떠 보이지 않는다). 모서리는 트리맵·로고·우주 지도와 맞춘 다섯 반경 토큰(`--radius-xs: 4px`, `--radius-sm: 8px`, `--radius-md: 12px`, `--radius-lg: 16px`, `--radius-pill: 999px`)과 원형 점의 `50%`만 쓴다(`style-rules.test.js`가 검사). 상단 막대는 `--header-bg`에 흐린 글자 `--header-muted`, 주 버튼은 `--ink` 면 위 `--on-ink` 글자(비활성은 `--track`으로 가라앉혀 눌릴 것처럼 보이지 않게 한다), 보조 버튼은 `--surface-elevated` 면과 `--border-control` 선, 고르기 단추(`.seg`)는 `--background` 트랙 안에 고른 항목을 `--accent-soft` 면 위 `--accent-strong` 글자로 표시한다. 이름은 파고(PAGO, 波高)이고 로고는 `src/assets/pago-mark.svg`(상단 막대, 로그인·가입 화면)와 창 아이콘 `public/favicon.svg`. 글꼴은 Pretendard를 `pretendard` 패키지의 글자 범위별 woff2로 같은 출처에서 내보낸다(`main.js`, 외부 CDN 없음). 창 제목은 '화면 이름 · 파고'. 카드(`.card`)는 따로 조작하는 단위(조정안)에만 쓴다. 공통 클래스: `.page`·`.page-head` 뼈대, `.split`(주 정보 2/3 · 보조 1/3, 48rem 아래 한 줄), `.section`(`.ruled`면 위에 선), `.hero-label`·`.hero` 주인공 숫자, `.num`·`.unit` 숫자와 단위, `.notice` 안내 띠, `.empty` 빈 상태 한 줄, `.skeleton` 자리 표시, `.bar-track`·`.bar` 가로 막대, `.swatch` 색 견본, `.data-table`, `.chip`, `.seg`, `.tabs`, `.sr-only`.
  - 테마는 다크 한 벌이다(JMC-110, 사용자 결정 2026-12-22. 밝은 테마와 전환 단추는 없앴다). `styles.css`의 `:root` 한 묶음이 종목 묶음 지도와 같은 어두운 색을 모든 화면에 쓰고, `data-theme`·`prefers-color-scheme`으로 가르지 않는다(`style-rules.test.js`가 검사). 글자 토큰은 놓이는 면 위에서 대비 4.5:1 이상이다(같은 테스트). 등급·자산군 같은 데이터 색 면 위 글자는 `--on-fill-light`/`--on-fill-dark`로 고정하고, `--surface`를 글자색으로 쓰지 않는다. 차트는 `chartColors()`가 같은 변수를 읽는다.
  - 본문은 `word-break: keep-all`로 한글을 어절 단위로 줄바꿈하고, 공백 없는 긴 영문·URL은 `overflow-wrap: break-word`로 칸 안에서 끊는다.
  - 글자 크기는 다섯 단계: `--fs-sm` 0.8125rem(설명·라벨·단위), `--fs-md` 0.9375rem(본문·작은 제목), `--fs-h2` 1.125rem(칸 제목), `--fs-h1` 1.375rem(화면 제목), `--fs-lg` 3rem(주인공 숫자 전용. 예외: 주 화면 요약 맨 위 줄의 투자 성향·평가액도 이 크기다, 사용자 피드백 2026-12-21). 제목 단계 안에서의 위계는 크기보다 굵기(400/600)와 색(`--text`/`--text-muted`)으로 만든다. 주인공 숫자는 주 화면(손실이 난 달의 평균 손실, 위 예외 줄 말고)·종목 대시보드(위험 등급)·성과(최대 낙폭, 하루치면 평가액) 셋에만 있다. 성과 보기에서 주인공 숫자 옆에 나란히 읽는 두 값(연 변동성·기간 수익률)만 중간 크기 `--fs-metric` 1.625rem을 쓴다(사용자 결정 2026-12-23, `PerformancePanel.vue` 밖에서는 테스트가 막는다).
  - 색의 뜻: 파랑 `--accent` = 이 화면의 주인공(나·이 방식·지금 보는 종목)과 링크. 회색 `--compare` = 비교 기준(KODEX 200, 조정 전 '지금'). 자산군은 파랑 진하기 세 단계 `--asset-stock`·`--asset-bond`·`--asset-cash`. 오류 글자는 `--danger`. 등락은 색이 아니라 부호(+/−, 빼기는 U+2212)로 가른다.
  - 그라데이션·블러·이모지와 장식 기호·보라색을 쓰지 않는다. 그림자(`--shadow-pop`)는 떠 있는 요소(드롭다운·토스트·툴팁)에만. 움직임은 색·투명도만 200ms 이하이고, 자리·크기가 바뀌는 움직임은 `styles.css`의 공용 토큰으로만 쓴다(사용자 요청 2026-12-23): 전환 `--t-fade` 180ms·`--t-move` 300ms(고른 탭의 표시, 서랍, 패널 폭, 막대), 들어올 때만 도는 애니메이션 `--a-pop`(팝오버·토스트·대화 상자)·`--a-page`(화면 전환)·`--a-fade`, 자리 표시의 `--a-shimmer`(`.skeleton`의 선형 그라데이션 한 줄은 그라데이션 예외). 토큰은 움직임 줄이기 설정이면 0ms·none이 된다. 성과 보기 낙폭 차트의 기간 확대·축소(`DrawdownChart.vue`, 650ms)는 예외다. 요약 숫자는 값이 바뀌면 320ms 동안 이어서 바뀐다(`tween.js`). 접는 칸은 모두 `SmoothFold`를 쓴다(`<details>`를 쓰지 않는다). AI가 쓴 글은 모두 같은 칸(`AiNote`·`AiLines`: 테두리 카드, 숫자 굵게, '출처' 꼬리표)에 둔다. 성과 보기의 AI 성과 요약만 핵심 한 줄이 따로 있어 `PerformanceSummary`가 제 칸을 그린다. 처음 구성(5.3의 0.1)의 우주 전환(`SpaceWarpOverlay.vue`: 막혀 있던 빈 칸 안에 하늘이 서서히 드러난 뒤 화면 전체로 넓어짐, 한 단계 최대 1000ms), 진단 비교의 좌우 갈라짐(`TreemapCompareStage.vue`, 400ms), 종목 상세의 접는 칸(`SmoothFold.vue`, 최대 260ms), 트리맵 칸 끌기·버리기의 튕김(`HoldingsTreemap.vue`, 240ms, 5.3의 4번), 보유가 없거나 처음 구성 중일 때 종목 목록에서 위험 등급이 낮은(1~2등급) 종목에 흐르는 빛(`StockPaneList.vue`, 선형 그라데이션)은 예외이고, 움직임 줄이기 설정이면 돌지 않는다. 종목 탭의 묶음 지도(`ClusterZoomMap.vue`와 그 위에 유리 패널·범례를 두는 `StocksView.vue`. 패널 안의 목록·상세 컴포넌트는 예외가 아니다)는 예외로 방사형 그라데이션·블러(흐린 종목 점, 구름처럼 퍼지는 종목 점, 윤곽선 없이 사라지는 묶음 면, 내 묶음 둘레의 빛, 유리 패널)와 별 반짝임·고리·궤도(고른 묶음, 고른 종목의 별) 애니메이션, 깊이별 이동과 종목 점 반짝임·빛 번짐·광점·십자 빛·겹침 블룸(JMC-102), 천구 투영과 그 위의 별·결 있는 성운 조각·가장자리 어둡게(사용자 요청 2026-12-22)을 쓴다(2차 개편, 사용자 요청, 움직임 줄이기면 멈춤). 예외(사용자 결정 2026-12-22): 로그인·가입 화면(`AuthStage.vue`)은 같은 하늘(성운 방사형 그라데이션, 별 반짝임, 유리 카드의 블러)과 움직이는 파고 물결을 쓰고(움직임 줄이기면 멈춤), 알림 서랍(`AlertDrawer.vue`)은 지도 위에서만 유리 패널(블러)이다. 예외(2차 개편, 사용자 요청): 트리맵은 칸 뒤에 종목 탭과 같은 하늘(별·성운, `SkyBackdrop.vue`를 지도·빈 칸 전환과 함께 쓴다. 유리에는 비치지 않음)을 깔고, 칸은 유리 뒤 빛의 굴절(WebGL 캔버스)을 쓰고, 빛은 하나만 두어 마우스를 따라다닌다. 누르고 있는 동안은 제자리를 지키고, 유리가 비켜난 자리에서는 거리 제곱에 반비례해 꺼지는 맨빛이 보인다. 불빛은 백색이고 지나온 유리의 색으로 보인다(움직임 줄이기면 늦추지 않고 바로 옮긴다. 글자 뒤 유리를 66% 짙게 해 대비를 지킨다)(사용자 요청 2026-12-23), 배치가 바뀌면(넓이 기준·묶어 보기 전환) 칸이, 자산군 느낌표를 올리면 기준 비율 가상 상자가 새 자리·크기로 미끄러진다(`transform`·`width`·`height` 450ms, 사용자 피드백 2026-12-11·12-21). 늘어남·줄어듦은 한국 시장 관례대로 `--rise` 빨강·`--fall` 파랑을 부호와 함께 쓰고, 등급 색과 같은 칸에 두지 않는다(트리맵 아래 '바뀐 값' 표). 아이콘 글꼴·라이브러리 없이 글자("닫기", "빼기", "높은 순")로 쓴다. 예외(사용자 피드백 2026-12-21): 포트폴리오 화면의 아이콘 단추, 머리 띠의 알림 종과 점검 느낌표는 선 아이콘(`Icon.vue`, 인라인 SVG, Lucide 모양을 따름)이고 이름은 `aria-label`·`title`. 예외(사용자 요청 2026-12-15): 즐겨찾기 별(`StarButton.vue`, 인라인 SVG, 빈 별은 테두리만, 담으면 `--star` 노랑으로 차고 누를 때 한 번 커졌다 돌아온다. `transform` 320ms, 움직임 줄이기 설정이면 없음). 휴대폰 너비에서 누르는 것은 44px 이상(트리맵 자산군 단추 +·느낌표·묶음은 터치 태블릿에서도 보이는 크기는 두고 투명한 44px 누르기 영역을 칸·단추보다 먼저 그려 깐다. 겹치면 보이는 단추와 칸이 이긴다. 칸 느낌표는 영역 대신 휴대폰에서 칸 정보 창에 항목을 늘 보인다).
- 포트폴리오 전체의 위험은 '예상 변동성'(%)이라고 쓰고 '위험도'라고 쓰지 않는다. 종목 하나의 0~100점은 '종목 위험 점수'다.
- 문장 틀은 `src/copy.js` 한 곳에 모은다. 판정어(좋다, 나쁘다, 안전하다, 싸다, 비싸다, 사라, 팔아라)를 쓰지 않는다. '돈', '가진 것', '잃을 수 있는' 같은 풀어 쓴 말 대신 금융 용어(비중, 위험 기여, 손실이 난 달의 평균 손실, 보유 종목)를 쓴다. 등급 이름은 '매우 낮음~매우 높음'만 쓴다.
- 판정어·권유어 목록은 `copy.js`의 `BANNED_WORDS` 하나이고, 화면 문장 테스트가 모두 이 목록으로 검사한다. 이 목록은 손으로 쓴 화면 문장에만 쓴다. AI 문장(4.3 news-summary·news-briefing·commentary, 4.6 diagnosis·성과 요약)은 서버의 권유형 목록(`BANNED`)으로 거른 채 오고, '안전자산'·'실적이 좋아졌다' 같은 사실 서술까지 걸리는 이 목록을 다시 대지 않는다.
- 추천 근거 문장은 항상 '사실 → 이론의 해석' 순서로 보여 주고, 이론 문장만 따로 내지 않는다. 해석은 "OO는 이런 모습을 XX로 보았습니다"처럼 남의 관점으로만 쓰고 "오를 것입니다" 같은 예측형은 쓰지 않는다(`rationale.test.js`가 검사한다).
- 추천 근거 문장은 `src/rationale.js` 한 곳에 둔다. 상황 키마다 사실 문장 하나와 이론 문장 여럿을 두고, 종목·날짜로 정한 순서로 번갈아 보여 준다(새로고침해도 같다). 따옴표 인용은 원문을 확인한 것만 넣는다. 이론 문장의 ⓘ는 출처 한 줄과 "과거 경향이며 앞으로도 그렇다는 뜻은 아닙니다."다.
- 용어 설명은 `src/glossary.js`에 모으고 `<Term>` 컴포넌트가 툴팁으로 보여 준다(변동성, 위험 기여 비율, 최대 낙폭, 베타, PER, PBR, 레버리지 등).
- `<Disclaimer>`를 조정안, 큐레이션, 가격 범위가 있는 화면마다 넣는다: "투자 권유가 아닌 참고용 정보이며, 과거 데이터 기준 예측은 실제와 다를 수 있습니다."
- 계산값 옆에는 기준일(`as_of`)을 쓰고, `fallback`인 자산에는 "데이터가 부족해 시장 평균으로 계산"을 붙인다.
- 금액은 원화 정수와 천 단위 구분, 비율은 소수 첫째 자리. 미국 종목 가격은 달러와 원화 환산을 같이 쓴다.
- 미국 종목명은 증권 종류 꼬리말('- Common Stock', 'Class A Ordinary Shares' 등)을 뗀 짧은 이름으로 쓰고, 종류 이름에 붙은 클래스는 '(A)'로 남긴다. 원래 이름은 종목 대시보드 머리말과 목록 툴팁에 남긴다(`stocks.js`의 `shortName`).
- 등급 색은 다섯 단계 한 벌(`--grade-1~5`: 초록 `#32856c`·`#78bfa1` → 베이지 `#e9ddc4` → 주황 `#e89960` → 빨강 `#c04732`의 발산형)을 CSS 변수로 두고 항상 등급 이름 글자와 함께 쓴다. 보통(3)은 흰 바탕에서 옅어 `--grade-3-ring` 테두리를 함께 그린다. 트리맵 칸과 그 범례만 넓은 면이 어두운 바탕에서 튀지 않게 같은 색상 순서의 유리 색 `--tile-1~5`를 유리 바탕 `--glass`에 섞어 쓰고, 글자 뒤를 등급 색을 24% 섞은 짙은 유리로 66% 덮어 흰 글자 대비를 4.5:1 이상으로 둔다(사용자 요청 2026-12-23). 등급 색을 오류·주의 같은 상태 색으로 쓰지 않는다. 종목 위험 점수의 갈래 막대도 그 점수가 속한 20점 구간의 등급 색으로 칠하고 옆에 등급 이름을 쓴다.

---

## 6. 구현 순서와 완료 기준

| 단계 | 내용 | 완료 기준 |
| --- | --- | --- |
| 1 | `infra/` Compose(`batch` 프로필과 postgres), Django 뼈대와 `batch_*` 마이그레이션 | `batch` 프로필이 뜬다 |
| 2 | 수집 보강(증분, 국내 ETF, 분류표·매핑표·캘린더), HDFS 적재, `silver`, `features`, `rv20`·`har` 예측, 위험 점수, 서비스 DB 적재 | 서비스 DB에 두 시장의 예측과 점수가 있다 |
| 3 | `risk/calc.py`와 `evaluate`, 주 화면(편집·재계산·트리맵), 종목 목록·대시보드, 검색. Vue 뼈대, 가입·로그인, `service` 프로필의 나머지 서비스(redis, backend, frontend, elasticsearch) | 가입·로그인이 되고, 종목을 넣고 빼면 예상 변동성이 바로 바뀐다 |
| 4 진단·추천 | 군집, 집중 진단, 조정안, 추천 점수(3.9), 추천 API(3.5), 시장 심리 지수 | 한도를 넘는 포트폴리오에서 조정안과 추천 결과가 API로 나온다 |
| 5 재료 완비 | 성과·벤치마크 API(3.8), `realtime` 프로필(Kafka, Flink)·프로듀서·리플레이·Flink 잡(2.6), 알림 API와 Channels(4.5), 뉴스·피드·관심도 랭킹(4.4), 종목 대시보드의 남은 데이터 | 5장 화면에 들어갈 정보가 모두 API에서 실제 데이터로 나오고, 리플레이로 급변·손절선·공시 알림이 `alert.event`와 알림 API에 나온다 |
| 6 프론트 완성 | 5장 화면 전체를 다시 다듬는다. 한 사람이 만들고 다른 사람이 화면을 써 보며 고칠 점을 남기는 것을 반복한다 | 두 사람이 모든 화면을 서로 확인했다 |
| 7 운영·발표 | ES 싱크·Kibana(2.7), DAG 일정 정리(`monthly_train`, `quarterly_fin`의 `kis_quotes` 등), 리플레이 시연, 발표 자료 | DAG가 일정대로 돌고 Kibana 대시보드가 채워지며, 장이 닫힌 시간에 리플레이로 알림을 시연할 수 있다 |
| 병행 | `model/` 실험: LightGBM과 기준선 비교, 위험 점수 백테스트, 군집과 업종 비교 | 채택 여부를 표로 정리하고 통과한 것만 서비스로 옮긴다 |

4단계의 남은 카드와 5단계는 화면에 들어갈 **재료**를 만든다. 재료 카드는 API가 실제 데이터로 응답하고 4.3에 응답 예시 JSON이 있으면 끝난다(예시가 있으면 6단계에서 백엔드를 띄우지 않고도 화면을 고칠 수 있다). 새 화면은 만들지 않고, 이미 있는 화면이 깨지지 않게만 한다. 추천 근거 문장이나 알림 본문처럼 문장 자체가 화면에 나가면 문장 목록과 금지어 검사까지 재료다. 서비스의 질은 화면으로 판단되므로 재료를 먼저 다 갖춘 뒤 두 사람이 함께 화면을 다듬는다(설계 `docs/superpowers/specs/2026-12-05-plan-restructure-design.md`).

2단계에서 `har`만으로도 서비스 전체가 돌아가게 만든다. LightGBM은 채택 기준을 통과한 뒤 `method`만 바꿔 끼운다.

## 7. 확인이 필요한 것

| 항목 | 왜 필요한가 | 그때까지 |
| --- | --- | --- |
| KIS 실시간 시세의 약관상 표시 범위, WebSocket 세션당 구독 한도 | 4.5의 표시 범위, 2.6의 구독 수 | 알림 안에서만 보여 주고 구독은 40종목(`kis_ws.MAX_SUBS`, KIS가 안내하는 세션당 41건에서 하나 남김)으로 잡는다. 공지·약관 원문 확인은 남았다 |
| KRX 승인 | 종목 마스터·ETF 정보 보강 | DART `company_info`와 `etf_category.csv`를 쓴다 |
| 국내 ETF 목록 | 채권 구역, KODEX 200 벤치마크, ETF 군집 배정 | `etf_category.csv`에 손으로 고른 대표 ETF만 둔다(전체 지원은 확장) |
| 노션 '변동성·꼬리 위험 지표 후보'는 "현재가 ±X% 가격 띠는 보여 주지 않는다"고 하고, 제안서는 가격 범위를 필수로 둔다 | 두 문서가 어긋난다 | 더 나중에 고친 제안서를 따른다(3.3) |
| 종목 대시보드의 점프 비중 설명 카드, 포트폴리오 위기 손실(MES 합산) 표시 | 노션 문서에만 있고 제안서 범위에는 없다 | 넣지 않는다 |
| 투자성향 기준선(3.6)의 값 | 백테스트 전 임시값이다 | 초기값을 쓴다 |
