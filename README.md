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
  stream/           Kafka 프로듀서: KIS 실시간 체결, DART 신규 공시 폴링, 틱 리플레이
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

   실시간 경로(Kafka·Flink, KIS 실시간 체결가 `kis-ws`, DART 신규 공시 `dart-poll`)는 `realtime` 프로필로 띄운다. 장이 닫힌 시간에는 녹화한 틱(`data/tick/kr/YYYYMMDD.jsonl.gz`)을 리플레이로 다시 보낸다(명세서 2.6). `realtime`을 올리면 Flink 알림 잡(`pipelines/flink/alert_job.py`)이 자동으로 제출되고, Flink 화면은 http://127.0.0.1:8082 이다.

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
