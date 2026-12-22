# 포트폴리오 리밸런싱·추천 사이트

SSAFY 파이널 프로젝트. 공식 API로 모은 시세·공시·뉴스로 포트폴리오의 위험을 보여 주고, 조정 방향과 관련 종목·뉴스를 추천한다. 주가는 예측하지 않고 변동성을 예측한다.

- 지원 범위: 코스피·코스닥 보통주, 미국 상장 보통주
- 전체 구조: [docs/architecture.html](docs/architecture.html)
- 노션 프로젝트 홈: https://app.notion.com/p/4176e11db4448176a1a1d4b04c8c7eeb
- 작업 방식과 Claude 스킬 사용법: [FOR_HUMAN.md](FOR_HUMAN.md)

## 디렉토리 구조

```
backend/            Django: 인증, 포트폴리오·리밸런싱 API, Channels(WebSocket) 알림
frontend/           Vue: 트리맵, 종목 대시보드, 추천 목록, 실시간 알림
pipelines/
  collect/          출처별 수집 스크립트 (KRX, KIS, DART, ECOS, SEC, FRED, 네이버)
  stream/           Kafka 프로듀서(KIS 실시간 체결, DART 신규 공시 폴링, 틱 리플레이)와 ES 싱크(es_sink)
  dags/             Airflow DAG (collect 스크립트를 태스크로 감싼다)
  spark/            배치: 변동성 예측, 공분산, 위험 점수, 분산 보완 후보
  flink/            실시간: 장중 실현 변동성, 급변·손절선 감지, 알림 이벤트
model/              변동성 모델 실험: 기준선(GARCH, HAR-RV) 비교, 워크포워드 검증
infra/              Docker Compose (프로필 batch·realtime·service), Kafka·ES·Kibana·HDFS 설정
docs/               아키텍처, 제안서(proposal.md), 명세서(spec.md), 화면 시안
data/               수집 데이터와 산출물 (git 제외)
```

빈 폴더는 `.gitkeep`으로 자리만 잡아 두었다. 실제 파일이 생기면 지운다.

## 환경 준비

1. 팀원에게 `.env`와 `data/raw` 백업 zip을 받는다. `.env` 항목은 `.env.example`을 따른다.
2. zip은 **레포 루트의 `data/` 아래에** 푼다. zip 안이 `raw/...` 구조라 루트에 바로 풀면 스크립트가 찾지 못한다.
   종목 로고는 `data/serve/logos`에서 내보낸다. 이 폴더가 없으면 화면에 로고 자리만 빈다. 만드는 법은 `pipelines/collect/README.md`의 `shrink_logos.py`.
3. 가상환경을 만든다.

   ```bash
   python -m venv .venv
   .venv/Scripts/pip install -r requirements.txt
   ```

4. 배치 컨테이너(postgres, HDFS, Spark, Airflow)를 띄운다. Docker Desktop에 메모리 8GB 이상을 주고, `.env`에 `.env.example`의 PostgreSQL·Airflow 항목을 채운 뒤 저장소 루트에서 실행한다.

   ```bash
   docker compose -f infra/docker-compose.yml --env-file .env --profile batch up -d --build
   ```

   | 화면 | 주소 |
   | --- | --- |
   | Airflow (계정 `admin`, 비밀번호 `AIRFLOW_ADMIN_PASSWORD`) | http://localhost:8080 |
   | Spark master | http://localhost:8081 |
   | HDFS NameNode | http://localhost:9870 |

   내릴 때는 같은 명령에서 `up -d --build`를 `down`으로 바꾼다. `down -v`는 DB와 HDFS 볼륨까지 지운다.

   서비스(Django·Vue)는 `service` 프로필로 띄운다. backend가 뜰 때 마이그레이션을 적용하므로 아래 5번은 batch만 쓸 때만 필요하다. `.env`에 `DJANGO_SECRET_KEY`가 없으면 backend가 뜨지 않는다(만드는 법은 `.env.example`).

   ```bash
   docker compose -f infra/docker-compose.yml --env-file .env --profile service up -d --build
   ```

   | 화면 | 주소 |
   | --- | --- |
   | 웹 화면 (Vite 개발 서버) | http://localhost:5173 |
   | API 상태 | http://localhost:8001/api/health |

   실시간 경로(Kafka·Flink, KIS 실시간 체결가 `kis-ws`, DART 신규 공시 `dart-poll`)는 `realtime` 프로필로 띄운다. 장이 닫힌 시간에는 녹화한 틱(`data/tick/kr/YYYYMMDD.jsonl.gz`)을 리플레이로 다시 보낸다(명세서 2.6). `realtime`을 올리면 Flink 알림 잡(`pipelines/flink/alert_job.py`)이 자동으로 제출되고, Flink 화면은 http://127.0.0.1:8082 이다. `es-sink`가 실시간 토픽을 ES 색인에 넣고, `service` 프로필의 Kibana(http://127.0.0.1:5601)에서 개발자 대시보드 넷(수집 실패율·처리 지연·급변·손절선 감지 건수·사용자 활동)을 본다. 대시보드는 `kibana-init`이 뜰 때 `infra/kibana/dashboards.ndjson`을 불러와 만들고, 고칠 때는 `infra/kibana/build_dashboards.py`를 고쳐 다시 돌린다(명세서 2.7).

   ```bash
   docker compose -f infra/docker-compose.yml --env-file .env --profile realtime up -d --build
   docker compose -f infra/docker-compose.yml --env-file .env --profile realtime run --rm --entrypoint python kis-ws replay.py --date 2026-12-09 --speed 60
   ```

   종목 검색은 Elasticsearch 색인 `instrument`를 읽는다. 색인은 `bootstrap`과 매일 `daily_us` DAG가 만든다. 색인은 HDFS silver를 읽으므로 `bootstrap`(최소 `silver` 단계)이 먼저 돌아 있어야 한다. 색인이 없으면 검색 API가 503("검색 색인이 아직 없습니다")을 준다.

   `bootstrap` 때 `service` 프로필이 내려가 있어 `index_es`만 실패했다면, `service`·`batch` 프로필을 함께 띄우고 아래 명령으로 다시 만든다(또는 Airflow에서 그 태스크만 Clear).

   ```bash
   docker exec jmc-airflow-scheduler-1 sh -c 'spark-submit --master $SPARK_MASTER_URL /opt/project/pipelines/spark/index_es.py'
   ```

5. 서비스 DB 표를 만든다(Django 마이그레이션). postgres가 떠 있어야 한다. `.env`의 `POSTGRES_HOST=postgres`는 컨테이너 안 주소라 호스트에서는 `127.0.0.1`로 덮어쓴다(`localhost`는 Windows에서 IPv6를 먼저 시도해 접속이 멈춘다).

   ```bash
   .venv/Scripts/pip install -r backend/requirements.txt
   cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py migrate
   ```

6. 군집 결과(`gold/cluster`·`cluster_meta`·`cluster_eval`·`cluster_candidate`)는 월 1회 `monthly_cluster`가 만든다. 다시 계산하지 않으려면 팀원에게 `data/cluster.zip`을 받아 `data/` 아래에 풀고, HDFS에 올린 뒤 적재만 한다. 폴더 이름(`data/cluster/{기준일}/`)이 기준일이다. batch 프로필과 postgres가 떠 있어야 한다. 아래 명령은 HDFS에 같은 기준일이 있으면 먼저 지워 다른 실행의 파일이 섞이지 않게 한다.

   ```bash
   D=2026-12-04
   docker cp data/cluster/$D jmc-namenode-1:/tmp/gold
   docker exec jmc-namenode-1 sh -c "for t in cluster cluster_meta cluster_eval cluster_candidate; do hdfs dfs -rm -r -f -skipTrash /lake/gold/\$t/as_of=$D; hdfs dfs -mkdir -p /lake/gold/\$t && hdfs dfs -put /tmp/gold/\$t/as_of=$D /lake/gold/\$t/; done; rm -r /tmp/gold"
   docker exec jmc-airflow-scheduler-1 sh -c "spark-submit --master \$SPARK_MASTER_URL --jars \$JDBC_JAR /opt/project/pipelines/spark/load_service_db.py --table cluster --as-of $D"
   ```

수집 스크립트 실행법과 출력 표는 [pipelines/collect/README.md](pipelines/collect/README.md)에 있다.

## 배포(이 PC를 서버로)

이 PC에서 돌린 서비스를 `https://pago.dpdns.org`로 바깥에 공개한다. 공유기 포트는 열지 않는다. Cloudflare 터널(`tunnel` 컨테이너)이 바깥으로 연결을 걸어 두고 요청을 받아 온다. 개발용 실행 방법은 위 '환경 준비' 그대로다.

```text
방문자 → Cloudflare(HTTPS) → 터널 → frontend(nginx: 화면 파일, /api·/ws 전달) → backend(daphne)
```

1. `.env`에 아래 두 줄이 있어야 한다(`.env.example`의 '배포' 절).
   - `DEPLOY_HOST=pago.dpdns.org`
   - `CLOUDFLARE_TUNNEL_TOKEN=`: Cloudflare 대시보드 Networking → Tunnels → `pago-local` → Tunnel token. 비밀값이라 공유하지 않는다.
2. 저장소 루트에서 운영 덧씌우기 파일을 함께 주어 띄운다. 실시간 알림까지 공개하려면 `realtime`도 붙인다.

   ```bash
   docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file .env --profile service --profile realtime up -d --build
   ```

   | 주소 | 용도 |
   | --- | --- |
   | https://pago.dpdns.org | 공개 주소 |
   | http://localhost:8090 | 이 PC에서 확인(nginx) |

   내릴 때는 `up -d --build`를 `down`으로 바꾼다. 개발용으로 돌아가려면 덧씌우기 파일 없이 다시 `up` 한다. backend 코드는 이미지에 들어가므로, 고친 코드를 공개 주소에 반영하려면 `--build`로 다시 띄운다.
3. 공개되는 것은 화면·`/api`·`/ws`뿐이다. Airflow·Kibana·Elasticsearch·Flink·DB는 터널에 연결하지 않는다. 다만 Airflow(8080)·HDFS(9870)·Spark(8081) 화면은 모든 인터페이스에 열려 있어, batch 프로필을 함께 띄우면 같은 공유기 안에서는 접속된다.

**처음 한 번 설정한 것**(다시 할 때 참고)

- 도메인: DigitalPlat FreeDomain에서 `pago.dpdns.org`를 무료로 받았다(GitHub 계정 인증, 만료 2027-12-11, 대시보드에서 연장). 네임서버는 Cloudflare(`ganz`·`rachel.ns.cloudflare.com`)로 넘겼다.
- Cloudflare: 무료 요금제로 `pago.dpdns.org` 존을 추가했다. Networking → Tunnels에서 터널 `pago-local`을 만들고, 라우트(Published application) `pago.dpdns.org` → `http://frontend:80`을 넣었다. DNS CNAME은 Cloudflare가 자동으로 만든다. SSL/TLS → Edge Certificates에서 'Always Use HTTPS'를 켜 `http://`로 들어오면 301로 `https://`에 넘긴다.

**PC를 서버로 둘 때**

- 전원 옵션: 전원 연결 시 절전 '안 함', 덮개를 닫아도 '아무것도 안 함'.
- Docker Desktop 설정 'Start Docker Desktop when you sign in'을 켠다. 모든 서비스에 `restart: unless-stopped`가 있어 Docker가 뜨면 사이트도 다시 뜬다. Docker Desktop은 Windows에 로그인해야 뜨므로, 재부팅 뒤 로그인할 때까지는 사이트가 내려가 있다.
