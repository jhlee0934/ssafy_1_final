<div align="center">

<img src="frontend/src/assets/pago-mark.svg" alt="파고 로고" width="72" height="72" />

# 파고 PAGO

**주가 대신 변동성을 예측해, 포트폴리오 위험을 등급·비율·원화 금액으로 보여 줍니다.**

파고(波高)는 파도의 높이라는 뜻입니다.

[서비스](https://pago.dpdns.org) · [아키텍처](docs/architecture.html) · [명세서](docs/spec.md) · [제안서](docs/proposal.md) · [실행](#실행)

</div>

![포트폴리오 화면: 보유 종목 트리맵과 손실이 난 달의 평균 손실, AI 진단 요약](docs/images/portfolio.png)

SSAFY 최종 관통 프로젝트(2인: 강지환, 이정훈)입니다.

## 무엇을 하나

코스피·코스닥과 미국 상장 보통주·ETF를 한 포트폴리오로 묶어 **향후 20거래일 변동성**을 예측하고, 그 예측으로 아래 네 단계를 되풀이합니다(발표에서 DiVER라고 부른 흐름).

| 단계 | 사용자가 받는 것 | 계산하는 곳 |
| --- | --- | --- |
| **진단** | 손실이 난 달의 평균 손실(원), 20달 중 1달은 넘을 수 있는 손실, 자산·종목 묶음별 위험 기여 | Django가 요청마다 계산(Ledoit-Wolf 축소 상관, 명세서 3.4) |
| **조정** | 네 단계 조정안: 비율 맞추기 → 집중 완화 → 위험 종목 경고 → 변동성 점검. 내 종목을 지키는 절충안과 나란히 비교해 사용자가 골라 저장 | `backend/risk` (명세서 3.6) |
| **지켜보기** | 장중 급변(당일 등락이 평소 하루 변동의 2.5배 이상), 손절선 도달, 보유·관심 종목의 새 공시 | Kafka → Flink → WebSocket (명세서 2.6, 4.5) |
| **정기 점검** | 점검일, 급한 변화, 시장 심리 전환 알림 | `daily_alerts` |

### 원칙

| 항목 | 내용 |
| --- | --- |
| 가격 | 현재가를 중심으로 한 20거래일 90% 범위로 표시 |
| 문구 | 위험은 등급·비율·원화 금액으로 표시. 매수·매도 신호와 저평가·고평가 판정은 화면과 API에 없음. AI 문장은 서버가 줄마다 금지어를 검사(명세서 4.3) |
| 데이터 출처 | 공식 API와 공개 파일: KIS, DART, ECOS, SEC EDGAR, Nasdaq Trader, FRED, 공공데이터포털, NAVER 뉴스 검색. 종목 로고만 회사 홈페이지와 제3자 사이트에서 받음(화면 표시용) |
| KIS | 시세 조회 전용. 주문·잔고 API 미사용 |
| 방법 채택 | 미리 정한 기준을 넘은 방법만 서비스에 반영. 실험 결과는 [`model/`](model/) |

## 화면

가입·로그인을 뺀 모든 화면은 로그인이 필요합니다.

| 경로 | 화면 | 내용 |
| --- | --- | --- |
| `/portfolio` | 포트폴리오 | 넓이는 비중, 색은 위험 5등급인 트리맵. 수량을 고치면 200ms 뒤 위험이 다시 계산됩니다. 자산이 없으면 금액 입력 → 비율 나누기 → 종목 고르기 순서로 처음 구성을 만들고, 조정안과 내 구성을 나란히 비교합니다 |
| `/portfolio/performance` | 성과 | 최대 낙폭, 연 변동성, 기간 수익률. KODEX 200·S&P 500과 고점 대비 낙폭 비교 |
| `/stocks` | 종목 | 한·미 종목을 같이 움직이는 묶음(편상관 군집)으로 그린 지도, 목록, 한글·초성·코드 검색 |
| `/stocks/:market/:symbol` | 종목 상세 | 위험 점수(네 갈래 + 희석성 공시 페널티), 20거래일 가격 범위, PER·PBR 백분위, 200일선, 뉴스 요약, 매월 샀다면(적립식) |
| `/feed` | 뉴스·공시 | 보유 비중·즐겨찾기·최근 누른 종목으로 가중한 개인화 피드와 시장 브리핑 |
| 머리 띠 서랍 | 알림 | 급변·손절선·공시·점검 알림. 접속 중이면 WebSocket으로, 아니면 다음 접속 때 받습니다 |

| 성과: 고점 대비 낙폭을 지수와 겹쳐 본다 | 종목: 같이 움직이는 묶음으로 그린 지도 |
| --- | --- |
| ![성과 화면](docs/images/performance.png) | ![종목 지도 화면](docs/images/stocks.png) |
| **종목 상세: 위험 등급과 같은 묶음의 종목** | **로그인** |
| ![종목 상세 화면](docs/images/stock-detail.png) | ![로그인 화면](docs/images/login.png) |

2026-12-23에 로컬 개발 서버에서 찍었습니다. 화면의 포트폴리오는 아래 [검증](#검증) 절의 시연 사례를 2022-01-03 이력부터 넣은 테스트 계정이라, 성과 화면의 숫자는 그날부터 센 값입니다. 화면별 동작은 [명세서 5장](docs/spec.md)에 있습니다.

## 들어 있는 데이터

2026-12-23, 개발 PC의 서비스 DB와 HDFS 기준입니다.

| 항목 | 값 |
| --- | --- |
| 종목 | 국내 주식 2,588 · ETF 26, 미국 주식 5,606 · ETF 35 |
| 일봉 | 1,562만 행 (2016-01-04 ~ 2026-12-22) |
| 공시 | 116만 건 (DART, SEC EDGAR) |
| HDFS 레이크 | 9.4GB (raw 8.3GB, silver 0.5GB, gold 0.6GB) |

유니버스는 **현재 상장 종목**입니다. 상장폐지 종목이 빠져 있어(생존 편향) 아래 검증 수치는 실제보다 좋게 나옵니다.

## 검증

채택 기준과 방법, 한계는 각 결과 문서에 있습니다.

| 물은 것 | 결과 | 서비스 반영 | 문서 |
| --- | --- | --- | --- |
| 희석성 공시(유상증자·CB·BW 등)가 있던 종목이 그 뒤 더 빠지나 | 국내 79,387행·미국 134,356행(종목 × 분기 말)에서 세 판정 모두 통과. 1건 / 2건 이상일 때 국내 +7.4 / +17.3점, 미국 +10.5 / +11.8점 | 위험 점수에 페널티로 더함 | [dilution](model/dilution/RESULT.md) |
| 위험 점수 네 갈래가 서로 겹치나 | 미국은 가격 변동–하락 순위 상관이 평균 0.82. 그래도 하나를 빼면 이후 낙폭을 덜 설명함 | 네 갈래 유지 | [branch_corr](model/branch_corr/RESULT.md) |
| 한·미 합동 군집이 달마다 비슷하게 묶이나 | 108개월. 월간 ARI 국내 0.843·미국 0.750, 가장 큰 상위 군집 29.9% 이하. 목표 6개 모두 통과 | 쏠림을 보여 주는 묶음 기준 | [cluster_eval](model/cluster_eval/RESULT.md) |
| 군집으로 나누면 업종으로 나눌 때보다 덜 흔들리나 | 두 시장 모두 업종으로 나눌 때보다 변동성이 낮지 않음 | 군집은 업종이 놓치는 동조(국내 반도체와 미국 메모리 등)를 보여 주는 용도로 사용 | [cluster_eval](model/cluster_eval/RESULT.md) |
| 조정안을 6.9년 따랐다면 | 성향 3 × 금액 3 × 점검 주기 3 = 27개 실행 모두 KODEX 200·SPY보다 변동성과 최대 낙폭이 작음. 수익률은 27개 모두 KODEX 200보다 낮음(아래) | 조정안 규칙 | [rebalance_sim](model/rebalance_sim/RESULT.md) |
| 카드로 종목을 고르는 것이 지수 ETF보다 나은가 | 첫 규칙: 27개 중 26개에서 지수 ETF 쪽이 수익률이 높고 변동성이 낮음. 바꾼 규칙: 24개에서 카드 쪽 수익률이 높음 | 카드 규칙 변경. 모자란 주식은 지수 ETF를 먼저 채움(`fill_mode: auto`) | [rebalance_sim](model/rebalance_sim/RESULT.md) |

**변동성 예측**은 HAR-RV가 최근 20일 실현 변동성(`rv20`)보다 QLIKE 평균이 낮고 Diebold-Mariano 단측 검정 p < 0.05일 때만 그 시장에 씁니다. 넘지 못하면 계수를 지우고 `rv20`으로 냅니다(명세서 3.1, [`train.py`](pipelines/spark/train.py)). 2026-12-22 기준일의 서비스 DB 예측은 두 시장 모두 `rv20@1`입니다.

### 조정안 시뮬레이션 (2020-01-02 ~ 2026-12-08)

| | 연 변동성 | 최대 낙폭 | 기간 수익률 |
| --- | ---: | ---: | ---: |
| 파고 조정안 27개 실행, 열마다 가장 나쁜 값 | 16.1% | −22.8% | +41.6% |
| SPY (원화) | 21.1% | −30.0% | +177.3% |
| KODEX 200 | 30.5% | −50.5% | +224.4% |

발표 계정에 넣은 시연 사례(중립형, 3,000만 원, 2개월 점검)입니다. 후보 30개 중 하나를 골랐습니다.

| | 기간 수익률 | 연 변동성 | 최대 낙폭 |
| --- | ---: | ---: | ---: |
| 파고 조정안 (15회 반영) | +100.4% | 10.5% | −19.9% |
| 같은 구성으로 시작해 그대로 보유 | +112.1% | 13.0% | −26.6% |

한계:

- 시연 사례와 KODEX 200의 낙폭 차이 30.6%p 중 23.9%p는 채권·현금 비중에서, 6.7%p는 조정에서 나왔습니다.
- 27개 중 2개는 조정 없이 보유한 쪽보다 낙폭이 깊었습니다(안정 5,000만·2개월, 공격 300만·2개월).
- 거래 비용·세금·환전 비용·배당 미반영. 시작일은 2020-01-02 하나입니다.
- 27개 실행은 커밋 `b5c1239` 기준입니다. 그 뒤 고친 카드 규칙 결함 하나는 반영되지 않았습니다.

## 구조

하루 단위 배치 경로와 장중 실시간 경로가 Django에서 만납니다. 자세한 그림은 [docs/architecture.html](docs/architecture.html)입니다.

```mermaid
flowchart LR
    SRC["공식 API · 공개 파일"]

    subgraph BATCH["배치 (하루 단위)"]
        AF["Airflow<br/>DAG 9개"] --> HD["HDFS<br/>raw → silver → gold"] --> SP["Spark<br/>피처 · 예측 · 위험 점수 · 군집"]
    end

    subgraph RT["실시간 (장중)"]
        PR["프로듀서<br/>KIS 체결가 · DART 공시"] --> KF["Kafka"]
        KF --> FL["Flink<br/>급변 · 손절선 감지"] --> KF
    end

    subgraph SVC["서비스"]
        PG[("PostgreSQL")]
        ES[("Elasticsearch")]
        DJ["Django + Channels"]
        VU["Vue 3"]
        KB["Kibana"]
    end

    SRC --> AF
    SRC --> PR
    SP --> PG
    SP --> ES
    SP -. "종목별 예측 변동성" .-> KF
    KF -- "알림 · 새 공시" --> DJ
    DJ -. "손절선" .-> KF
    KF -- "es-sink" --> ES
    PG --- DJ
    ES --- DJ
    ES --- KB
    DJ -- "REST · WebSocket" --> VU
```

| 영역 | 쓰는 것 |
| --- | --- |
| 프론트엔드 | Vue 3.5, Vite 6.3, Pinia 3, Vue Router 4.5, ECharts 5.6 |
| 백엔드 | Python 3.11, Django 5.2, DRF 3.16, Channels 4.2(Daphne), numpy·scipy·scikit-learn |
| 배치 | Airflow 2.10.5, PySpark 3.5.4, Hadoop HDFS 3.3.6 |
| 실시간 | Kafka 3.9.0(KRaft), PyFlink 1.20.1 |
| 저장·검색 | PostgreSQL 16, Redis 7, Elasticsearch 8.17.4(nori), Kibana 8.17.4 |
| AI 문장 | Claude API(`ANTHROPIC_MODEL`로 지정). 실패하거나 하루 상한을 넘으면 정해 둔 문장이나 까닭을 대신 보여 줍니다 |
| 배포 | Docker Compose 프로필 3개, Nginx 1.27, Cloudflare Tunnel |

<details>
<summary><strong>Airflow DAG 9개</strong></summary>

| DAG | 일정(KST) | 하는 일 |
| --- | --- | --- |
| `daily_kr` | 평일 18:30 | 국내 일봉·ECOS·DART 수집 → HDFS → silver → 피처 → 예측 → 위험 점수 → 서비스 DB. 끝에 종목별 예측 변동성을 Kafka로 보냄 |
| `daily_us` | 화~토 08:00 | 미국 일봉·FRED·SEC로 같은 흐름. 끝에 두 시장 Elasticsearch 색인과 새 SEC 공시 전송 |
| `hourly_news` | 매시 05분 | 보유·관심 종목 뉴스 수집과 색인. 01시 회차는 나머지 종목까지 |
| `monthly_cluster` | 매월 첫 일요일 10:00 | 한·미 합동 군집과 분산 후보 |
| `monthly_train` | 매월 첫 일요일 13:00 | 변동성 모델 재학습과 채택 판정 |
| `monthly_etf` | 매월 마지막 거래일 19:00 | ETF 구성종목 |
| `quarterly_fin` | 분기 공시 마감 다음 주 일요일 18:00 | 분기 재무와 상장주식수 → PER·PBR |
| `tick_archive` | 평일 17:00 | 그날 녹화한 체결 틱을 HDFS로 |
| `bootstrap` | 수동 1회 | `data/raw` 전체를 올리고 학습부터 색인까지 한 번에 |

태스크 순서와 일정을 그렇게 잡은 까닭은 [명세서 2.4](docs/spec.md)에 있습니다.

</details>

## 실행

### 준비

- Docker Desktop(메모리 8GB 이상)과 Python 3.11
- 팀원에게 `.env`와 `data/raw` 백업 zip을 받습니다. `.env` 항목은 [.env.example](.env.example)에 있습니다.
- zip은 **저장소 루트의 `data/` 아래에** 풉니다. zip 안이 `raw/...` 구조라 루트에 바로 풀면 스크립트가 찾지 못합니다.

### 띄우기

저장소 루트에서 실행합니다. `.env`에 `DJANGO_SECRET_KEY`가 없으면 backend가 뜨지 않습니다.

```bash
# 서비스: PostgreSQL, Redis, Django, Vue, Elasticsearch, Kibana
docker compose -f infra/docker-compose.yml --env-file .env --profile service up -d --build

# 배치: Airflow, HDFS, Spark
docker compose -f infra/docker-compose.yml --env-file .env --profile batch up -d --build
```

두 프로필이 뜨면 Airflow(http://localhost:8080)에서 `bootstrap` DAG를 한 번 실행합니다. 끝나면 http://localhost:5173 에서 가입해 씁니다.

실시간 알림까지 보려면 `realtime`을 더합니다. Flink 알림 잡은 자동으로 제출됩니다.

```bash
docker compose -f infra/docker-compose.yml --env-file .env --profile realtime up -d --build
```

내릴 때는 `up -d --build`를 `down`으로 바꿉니다. `down -v`는 DB와 HDFS 볼륨까지 지웁니다.

| 프로필 | 화면 | 주소 |
| --- | --- | --- |
| `service` | 웹 화면 (Vite 개발 서버) | http://localhost:5173 |
| `service` | API 상태 | http://localhost:8001/api/health |
| `service` | Kibana 개발자 대시보드 4개 | http://127.0.0.1:5601 |
| `batch` | Airflow (계정 `admin`, 비밀번호 `AIRFLOW_ADMIN_PASSWORD`) | http://localhost:8080 |
| `batch` | Spark master | http://localhost:8081 |
| `batch` | HDFS NameNode | http://localhost:9870 |
| `realtime` | Flink | http://127.0.0.1:8082 |

### 장이 닫힌 시간에 실시간 경로 보기

녹화한 체결 틱(`data/tick/kr/YYYYMMDD.jsonl.gz`)을 60배속으로 Kafka에 다시 보냅니다. Flink 감지와 화면 알림이 장중과 같은 경로로 동작합니다.

```bash
docker compose -f infra/docker-compose.yml --env-file .env --profile realtime run --rm --entrypoint python kis-ws replay.py --date 2026-12-09 --speed 60
```

<details>
<summary><strong>문제 해결과 운영 작업</strong></summary>

**검색 API가 503("검색 색인이 아직 없습니다")일 때.** 종목 검색은 Elasticsearch 색인 `instrument`를 읽고, 색인은 `bootstrap`과 매일 `daily_us`가 만듭니다. `bootstrap` 때 `service` 프로필이 내려가 있어 `index_es`만 실패했다면 두 프로필을 함께 띄우고 다시 만듭니다(Airflow에서 그 태스크만 Clear해도 됩니다).

```bash
docker exec jmc-airflow-scheduler-1 sh -c 'spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/index_es.py'
```

**종목 로고가 비어 보일 때.** 로고는 `data/serve/logos`에서 내보냅니다. 만드는 법은 [pipelines/collect/README.md](pipelines/collect/README.md)의 `shrink_logos.py`입니다.

**`batch`만 띄울 때의 DB 마이그레이션.** `service` 프로필은 backend가 뜰 때 마이그레이션을 적용합니다. `batch`만 쓸 때는 호스트에서 직접 돌립니다. `.env`의 `POSTGRES_HOST=postgres`는 컨테이너 안 주소라 `127.0.0.1`로 덮어씁니다(`localhost`는 Windows에서 IPv6를 먼저 시도해 접속이 멈춥니다).

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt -r backend/requirements.txt
cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py migrate
```

**군집 결과 백업본 적재.** 다시 계산하지 않으려면 팀원에게 `data/cluster.zip`을 받아 `data/` 아래에 풀면 `data/cluster/{기준일}/`이 생깁니다. `batch` 프로필과 postgres가 떠 있어야 합니다. HDFS에 같은 기준일이 있으면 먼저 지워 다른 실행의 파일이 섞이지 않게 합니다.

```bash
D=2026-12-04
docker cp data/cluster/$D jmc-namenode-1:/tmp/gold
docker exec jmc-namenode-1 sh -c "for t in cluster cluster_meta cluster_eval cluster_candidate; do hdfs dfs -rm -r -f -skipTrash /lake/gold/\$t/as_of=$D; hdfs dfs -mkdir -p /lake/gold/\$t && hdfs dfs -put /tmp/gold/\$t/as_of=$D /lake/gold/\$t/; done; rm -r /tmp/gold"
docker exec jmc-airflow-scheduler-1 sh -c "spark-submit --master \$SPARK_MASTER_URL --jars \$JDBC_JAR /opt/project/pipelines/spark/load_service_db.py --table cluster --as-of $D"
```

**Kibana 대시보드 수정.** `kibana-init`이 뜰 때 `infra/kibana/dashboards.ndjson`을 불러옵니다. `infra/kibana/build_dashboards.py`를 고쳐 다시 돌립니다(명세서 2.7).

</details>

## 테스트

2026-12-23 실행 결과입니다.

| 영역 | 명령 | 결과 |
| --- | --- | --- |
| 백엔드 | `docker exec jmc-backend-1 python manage.py test` | 926개 통과 (건너뜀 3) |
| 프론트엔드 | `cd frontend && npm test` | 384개 통과 |
| 파이프라인 | 폴더마다 `docker exec -w /opt/project/<폴더> jmc-airflow-scheduler-1 python -m pytest -q` | 518개 통과 (collect 58, spark 307, dags 72, stream 62, flink 19) |
| 검증 실험 | 위와 같이 `model/` 아래 폴더마다 | 74개 통과 |

모두 1,902개입니다. 파이프라인은 폴더마다 `common.py`가 따로 있어 한 번에 모아 돌리면 이름이 겹칩니다. `pipelines/collect`, `spark`, `dags`, `stream`, `flink`와 `model/` 아래 폴더를 하나씩 돌립니다.

## 배포

개발 PC에서 돌린 서비스를 Cloudflare Tunnel로 `https://pago.dpdns.org`에 공개합니다(공유기 포트 포워딩 없음). PC가 켜져 있고 서비스가 떠 있을 때 접속됩니다.

```text
방문자 → Cloudflare(HTTPS) → 터널 → frontend(nginx: 화면 파일, /api·/ws 전달) → backend(daphne)
```

`.env`에 `DEPLOY_HOST=pago.dpdns.org`와 `CLOUDFLARE_TUNNEL_TOKEN`을 넣고, 운영 덧씌우기 파일을 함께 주어 띄웁니다.

```bash
docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file .env --profile service --profile realtime up -d --build
```

- 이 PC에서는 http://localhost:8090 으로 확인합니다.
- backend 코드는 이미지에 들어갑니다. 고친 코드를 공개 주소에 반영하려면 `--build`로 다시 띄웁니다.
- 터널에는 화면·`/api`·`/ws`만 연결합니다.
- Airflow(8080)·HDFS(9870)·Spark(8081) 화면은 모든 인터페이스에 열려 있어, `batch` 프로필을 함께 띄우면 같은 공유기 안에서는 접속됩니다.

<details>
<summary><strong>처음 한 번 설정한 것</strong></summary>

- **도메인**: DigitalPlat FreeDomain에서 `pago.dpdns.org`를 무료로 받았습니다(만료 2027-12-11, 대시보드에서 연장). 네임서버는 Cloudflare(`ganz`·`rachel.ns.cloudflare.com`)로 넘겼습니다.
- **Cloudflare**: 무료 요금제로 존을 추가하고, Networking → Tunnels에서 터널 `pago-local`을 만들어 `pago.dpdns.org` → `http://frontend:80` 라우트를 넣었습니다. SSL/TLS → Edge Certificates에서 'Always Use HTTPS'를 켰습니다. 터널 토큰은 같은 화면에서 받고, 비밀값이라 공유하지 않습니다.
- **PC를 서버로 둘 때**: 전원 연결 시 절전 '안 함', 덮개를 닫아도 '아무것도 안 함'. Docker Desktop의 'Start Docker Desktop when you sign in'을 켭니다. 모든 서비스에 `restart: unless-stopped`가 있어 Docker가 뜨면 사이트도 다시 뜹니다. 재부팅 뒤에는 Windows에 로그인할 때까지 사이트가 내려가 있습니다.

</details>

## 저장소

```text
backend/        Django: accounts, market, portfolio, risk, feed, alerts, simulation
frontend/       Vue 3: 포트폴리오 트리맵, 종목 지도와 상세, 뉴스·공시, 알림
pipelines/
  collect/      출처별 수집 스크립트
  dags/         Airflow DAG (수집 스크립트와 spark-submit을 부르기만 한다)
  spark/        배치: silver, 피처, 학습·예측, 위험 점수, 군집, 서비스 DB 적재, ES 색인
  stream/       Kafka 프로듀서(KIS 체결가, DART·SEC 새 공시, 틱 리플레이)와 ES 싱크
  flink/        급변·손절선 감지 잡
model/          검증 실험과 결과 문서(RESULT.md)
infra/          Docker Compose, Dockerfile, Kafka·Elasticsearch·Kibana·HDFS 설정
docs/           아키텍처, 제안서, 명세서, 설계 문서, 화면 시안
data/           수집 데이터와 산출물 (git 제외)
```

| 문서 | 내용 |
| --- | --- |
| [docs/spec.md](docs/spec.md) | 계산식, 기준값, 데이터 모델, API, 화면 |
| [docs/proposal.md](docs/proposal.md) | 배경, 원칙, 기능 범위 |
| [docs/architecture.html](docs/architecture.html) | 전체 구조 그림 |
| [pipelines/collect/README.md](pipelines/collect/README.md) | 수집 스크립트 실행법과 출력 표 |
| [FOR_HUMAN.md](FOR_HUMAN.md) | 브랜치·커밋 규칙, 리뷰, 노션 작업 보드 쓰는 법 |
| [노션 프로젝트 홈](https://app.notion.com/p/4176e11db4448176a1a1d4b04c8c7eeb) | 작업 보드와 세션 로그 |

---

<sub>이 서비스의 위험 점수, 가격 범위, 조정안, AI 요약, 시뮬레이션 결과는 교육용 프로젝트의 참고 정보이며 투자 권유가 아닙니다.</sub>
