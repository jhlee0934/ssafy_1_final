# 4단계 종합 점검 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 4단계 카드 9장(JMC-48·50·52~58)에서 미룬 항목을 모두 처리하고, 설계가 '4단계 종합 점검 때' 하라고 정한 두 가지(`cluster@1` 흔적 정리, 추천 총점의 시장 간 분포 실측)를 끝낸 뒤, 서비스 전체가 실데이터로 도는지 확인한다.

**Architecture:** 코드·명세서 수정은 `fix/backend-stage4-check` 브랜치 하나(카드 한 장, MR 하나, 사용자 결정 2026-12-07)에 파일 묶음별 커밋으로 쌓는다. 점검 보고서와 이 계획서는 `docs/docs-stage4-check`에 따로 올린다. 순서는 ① 기준선 → ② 군집(데이터 지우기 → Spark 정리 → `cluster@2` 적재 → Django 정리) → ③ 조정안·큐레이션 → ④ 추천 점수·재무·심리 지수 → ⑤ 배치 재실행 → ⑥ 측정 → ⑦ 문서 → ⑧ 서비스 종단 확인 → ⑨ 보고서·MR.

**Tech Stack:** PySpark 3.5.4, Airflow 2.10.5, PostgreSQL 16, Django 5.2 + DRF, Vue 3(Node 22 `node --test`), Docker Compose(`batch`·`service` 프로필)

**Spec:** `docs/spec.md`(2.4·2.5·3.5·3.6·3.9·3.10·4.2·4.3·5.3), `docs/superpowers/specs/2026-12-05-plan-restructure-design.md`('4단계 종합 점검 때 할 일'), `docs/superpowers/specs/2026-12-04-joint-cluster-design.md` 7절, `docs/superpowers/specs/2026-12-04-recommendation-score-design.md` 6.5·9·10절, `model/recommend_value/RESULT.md`, 노션 JMC-48·50·52~58 카드와 세션 로그(항목 원문)

## Global Constraints

- 코드·명세서는 `fix/backend-stage4-check`에서만 고친다. `docs/docs-stage4-check`에는 이 계획서와 보고서만 커밋한다. 둘 다 `develop`(54408a2 이후)에서 딴다.
- 이 계획서와 보고서(`docs/superpowers/reviews/2026-12-07-stage4-check.md`)는 Task 16까지 커밋하지 않고 추적하지 않는 파일로 둔다(두 브랜치를 오가도 따라온다).
- 구현이 명세서와 달라지면 같은 커밋에서 명세서를 고친다(`CLAUDE.md`). 주석은 '이유'만, 근거가 명세서에 있으면 절 번호.
- 화면 문구에 매수·매도·저평가·고평가를 쓰지 않는다. 새 문구는 `frontend/src/copy.test.js`의 금지어 검사를 지난다.
- KIS는 시세 조회만. 이 점검에서 KIS 수집 태스크는 돌리지 않는다. SEC EDGAR 조회(Task 9)는 공식 API라 허용.
- 키 값을 출력하지 않는다. psql은 컨테이너 안 환경 변수로 접속한다.
- 되돌릴 수 없는 삭제(Task 3)는 지울 대상과 행 수를 보여 주고 사용자 확인 뒤에만 한다.
- 지환 담당 코드(JMC-50·52·53·56·58)를 고친 커밋은 보고서에 담당자를 적어 MR 리뷰 때 지환이 확인하게 한다.
- 셸 약칭 (저장소 루트, Git Bash):
  - `dc` = `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile batch --profile service`
  - `pq` = `dc exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'` (SQL은 표준 입력)
  - `sp` = `dc exec -w /opt/project/pipelines/spark airflow-scheduler`
  - `dj` = `dc exec -T backend python manage.py`
  - `npmd` = `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/repo" -w /repo/frontend node:22-alpine`
  - `at <dag> <task>` = `dc exec airflow-scheduler airflow tasks test <dag> <task> $(date +%F)`

## 결정 표 (사용자 확인 대상)

사용자는 '결정이 필요한 것도 이번에 고친다'를 골랐다. 아래는 각 결정의 추천안이고, 계획은 추천안으로 쓰여 있다. 계획을 검토할 때 바꿀 것만 알려 주면 해당 태스크를 고쳐 쓴다.

| ID | 항목(카드) | 추천안 | 다른 안 |
| --- | --- | --- | --- |
| D1 | `cluster` 태스크 재시도(48) | 0회. 실패는 안전장치(더 늦은 분할 있음)라 다시 돌려도 같다 | 2회 유지 |
| D2 | 미국 폐쇄형 펀드·BDC(48) | 세부 업종 SIC `6726`을 군집 대상에서 뺀다 | 참조 csv로 종목 지정 |
| D3 | 업종 없는 주식(48) | 종목마다 자기 묶음 `"{market}-solo-{symbol}"`, 이름은 종목명. 관계없는 종목을 한 묶음으로 세면 집중 경고가 거짓으로 뜬다 | `asset-equity` 유지 |
| D4 | 두 시장 군집 공통일이 없을 때(50) | 공통일에 없는 시장은 대체 묶음 | 시장별 최신일 섞기(지금) |
| D5 | 조정안의 새 원화 현금 행(52) | 옮기는 금액 > 0으로 현금 행이 실제로 생기면 자산 한도의 '5개'에 센다 | 그대로 |
| D6 | 보유 하위 군집 제외 기준(57) | 그 하위 군집의 위험 기여가 군집 한도의 절반 이상일 때만 뺀다 | 1주만 있어도 뺀다(지금) |
| D7 | 후보 100개 상한(57) | `try_card` 호출 수로 센다(명세서 '계산해 보는 후보'의 뜻) | 줄 선 순서 100개(지금) |
| D8 | 목표 초과 + 원화 현금이 있어 카드 0장(57) | 응답에 `empty_reason`을 싣고 문구를 보인다. 계산 규칙은 바꾸지 않는다 | 새 돈 기준으로 계산 |
| D9 | 현금만 있다가 작은 보유 하나로 카드가 끊김(57) | 넣은 뒤 위험 자산 묶음이 2개 이하면 군집·자산 한도를 보지 않는다 | 그대로 |
| D10 | 실적 빈 종목의 비중(58) | 실적이 비면 실적 비중은 심리 지수와 관계없이 1 | 추세·모멘텀만 평균 |
| D11 | 국내 가치 갈래 비중(56) | 1 고정(설계 6.5 비중표에 가치가 없고, 바꾸면 검증 안 된 동작) | 실적과 같이 움직임 |
| D12 | 가치 갈래 응답 모양(56) | 국내 `branches` 4개, 미국은 가치 갈래를 싣지 않고 3개 | 미국도 `score: null`로 4개 |
| D13 | 미국 영업이익 태그 없음(57) | 맨 뒤 순위로 세전이익 태그를 더한다(위험 점수 `s_financial`에도 들어감, Task 12에서 등급 변화 확인) | 은행만 순이익 |
| D14 | 역분할로 깨지는 과거 시가총액(54) | 기준점과 날짜 사이에 하루 종가 비율 3배 이상이 끼면 그 날짜 시가총액을 비운다(5년 백분위만 빈다) | 거꾸로 세는 기간을 N일로 제한 |
| D15 | KOSPI가 늦을 때 국내 심리 지수 행 없음(58) | 코드는 두고(지표 3개 미만이면 행 없음) 명세서 3.10에 그 결과를 적는다. 비중 조정은 이미 오래된 지수면 균등 | 최소 지표 수를 2로 |
| D16 | 금요일 휴장 주(54) | 명세서 3.5의 1번에 '그 주를 건너뛰고 앞 주 금요일'로 적는다(월 1회라 영향 작음) | 캘린더로 주 마지막 거래일 |
| D17 | 화면 연결(53: 조정안 → 큐레이션 안내, 표가 바뀌면 큐레이션 재호출) | 문구는 `copy.js`·명세서 5.3에 지금 넣고, 화면 연결은 6단계 백로그 카드로 | 지금 화면까지 |
| D18 | 의미 검사 목표 미달·LLM 판정(54) | API 키가 없어 판정을 못 한다. 명세서 3.5의 4번에 '목표 미달로 채택, LLM 판정은 키가 생기면'을 적는다 | 목표를 낮춰 적기 |
| D19 | 군집 번호 승계(54) | 설계대로 군집 변화 추적 설계 때로 미룬다. 합동 군집 설계 6절에 미룬 이유 한 줄 | 지금 |
| D20 | `monthly_train` 요일(48) | 명세서의 첫 토요일 그대로(일요일은 `monthly_cluster`와 겹친다). 낡은 주석만 고친다 | 일요일 |
| D21 | 국내 수급(56) | **사용자 결정(12/07)**: 서비스에 쓰지 않으므로 `daily_kr`의 매일 수집도 뺀다. 스크립트와 받은 파일은 실험 재현용으로 둔다 | — |

## Review Focus

1. **한 시장만 군집 적재에 성공한 달**: kr은 새 `as_of`, us는 옛 `as_of`만 있고 공통일이 없으면, g- 번호가 다른 실행끼리 한 묶음이 되지 않고 대체 묶음으로 나온다 → Task 6 `test_no_common_cluster_date_uses_fallback`.
2. **갈래 수가 다른 두 시장 응답**: 국내 4갈래·미국 3갈래 응답에서 기존 종목 대시보드·목록 화면이 깨지지 않는다 → Task 8 응답 테스트, Task 15 브라우저 확인.
3. **원화 현금이 많은 목표 초과 포트폴리오**: '삼성전자 10주 + 원화 100만 원'에서 카드가 0장이면 `empty_reason`이 실려 빈 화면이 아니라 이유가 보인다 → Task 7 `test_over_target_with_cash_reports_reason`.
4. **KOSPI가 며칠 늦은 날**: 국내 지수 행이 안 생겨도 API는 전날 값을 주고, 10일 넘게 늦으면 추천 순서가 균등 비중으로 돈다 → Task 11 `test_kospi_stale_drops_rows_only_for_those_dates`.
5. **같은 `as_of` 추천 점수 다시 적재**: `s_value` 열이 생긴 뒤 같은 날을 두 번 적재해도 행이 늘지 않고 그날 gold에 없는 종목 행이 지워진다 → Task 8 `test_recommend_reload_same_as_of_with_value`.

## File Structure

| 파일 | 맡는 일 | 태스크 |
| --- | --- | --- |
| `pipelines/dags/common.py`, `monthly_cluster.py`, `bootstrap.py`, `daily_kr.py`, `daily_us.py` | 재시도, driver 메모리, 심리 지수 상류 | 2, 11 |
| `pipelines/spark/common.py` | `gold_as_of` 이전 | 4 |
| `pipelines/spark/load_service_db.py` | 후보 검사, cluster@1 분기 삭제, `s_value`, 심리 지수 옛 행 삭제 | 4, 8, 11 |
| `pipelines/spark/cluster.py`, `cluster_candidates.py`, `cluster_tree.py` | 대상 제외, ADR 표 검사, 약칭, cluster@1 분기·실험 상수 | 4 |
| `model/cluster_eval/analyze.py` | 실험 상수 받기, `"NA"` 티커 | 4, 14 |
| `backend/risk/groups.py`, `backend/market/tree.py`, `backend/risk/tests/fixtures.py` | 묶음 읽기 기준일 공용화, 대체 묶음, cluster@1 분기 | 6 |
| `backend/risk/views.py`, `backend/risk/curation.py` | 조정안 현금 행, 하위 군집 제외, 100개 상한, 빈 사유, 현금만 끊김 | 7 |
| `pipelines/spark/recommend_score.py`, `backend/market/{models,recommend}.py`, 마이그레이션 `0009` | 국내 가치 갈래, 실적 빈 종목 비중 | 8 |
| `pipelines/spark/silver.py`, `pipelines/collect/us_sec.py`, `pipelines/collect/sec_cik_alias.csv` | 미국 실적 공백 | 9 |
| `pipelines/spark/fundamentals.py` | 시가총액 역산 | 10 |
| `pipelines/spark/market_sentiment.py` | 이동 평균 최소 기간 | 11 |
| `model/recommend_backtest/` | 시장 간 분포, 비중 조정 백테스트 | 13 |
| `frontend/src/copy.js` | 조정안→큐레이션, 빈 사유, 미국 3갈래 문구 | 7, 8, 14 |
| `docs/spec.md`, 설계 문서들 | 각 태스크의 명세 반영 | 각 태스크, 14 |
| `docs/superpowers/reviews/2026-12-07-stage4-check.md` | 항목별 처리 기록, 측정값, 종단 확인 | 1~16 |

---

### Task 1: 브랜치·카드·기준선

**Files:**
- Create: `docs/superpowers/reviews/2026-12-07-stage4-check.md`

- [ ] **Step 1: 카드와 브랜치** — `notion-task-new`로 카드 '4단계 종합 점검: 미룬 항목 처리'(단계 `4 진단·추천`, 영역 백엔드·ML·수집, 브랜치 `fix/backend-stage4-check`, `develop`에서)를 만든다. 완료 조건에 결정 표 ID와 Task 번호를 적는다.

- [ ] **Step 2: 보고서 뼈대** — 머리말(기준 커밋, 날짜), `## 항목 표`(행: 아래 표의 항목 번호 1~25, 열: 카드·내용·처리 Task·결정 ID·결과·커밋·담당), `## 실행 기록`, `## 측정`, `## 종단 확인`, `## 6단계로 넘긴 것`. 이미 고쳐진 항목(5 큐레이션 `suspended` 거르기 16d6ac8, 14 추천 설계 9절 답 반영, 12d 트리 캐시 56e56fb)은 지금 '고쳐짐'으로 채운다.

- [ ] **Step 3: 스택 띄우기와 병합 뒤 할 일** — `dc build airflow-scheduler airflow-webserver`(JMC-48: scipy), `dc up -d`, `dc ps --format '{{.Name}} {{.Status}}'`.
  Expected: postgres `healthy`, 나머지 `Up`. backend 로그에 `0008_market_sentiment` 적용(JMC-55·58의 `migrate market`).

- [ ] **Step 4: 테스트 기준선** — `sp pytest tests -q`, `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`, `dc exec -w /opt/project/pipelines/collect airflow-scheduler pytest tests -q`, `dj test`, `npmd npm test`, `dc exec airflow-scheduler airflow dags list-import-errors`.
  Expected: 모두 실패 0. 통과 수를 `## 실행 기록`에 적는다. 실패가 있으면 `superpowers:systematic-debugging`으로 원인을 찾아 이 브랜치의 첫 커밋으로 고친다.

- [ ] **Step 5: 시작 전 숫자 기록** — `pq`로 시장별 `batch_cluster` `method, as_of, count(*)`, `batch_recommend_score` 최신 `as_of`의 미국 `s_earnings IS NULL` 비율, 최신 위험 등급 분포, `batch_market_sentiment` 시장별 `max(date)`를 `## 실행 기록`에 적는다(Task 12 비교용).

---

### Task 2: DAG 설정 (항목 3·12b·6·17, D1·D20·D21)

**Files:**
- Modify: `pipelines/dags/common.py`, `monthly_cluster.py`, `bootstrap.py`, `daily_kr.py`(`kis_flow` 태스크 삭제), `docs/spec.md` 2.2(80행 국내 수급 줄)·2.4, `pipelines/collect/README.md`(19행), `pipelines/collect/CLAUDE.md`(20·32행의 `daily_kr` 언급)
- Test: `pipelines/dags/tests/test_monthly_cluster.py`, `test_bootstrap.py`, `test_daily.py`

**Interfaces:**
- Produces: `spark_submit(job: str, *args: str, local: bool = False, conf: dict[str, str] | None = None) -> str` — `conf`마다 `--conf k=v`를 잡 경로 앞에 붙인다.

- [ ] **Step 1: 실패하는 테스트**
  - `test_cluster_task_has_no_retries`: `dag.get_task("cluster").retries == 0`, `get_task("cluster_candidates").retries == 2`
  - `test_cluster_driver_memory`: `"--conf spark.driver.memory=4g" in dag.get_task("cluster").bash_command`. `test_bootstrap.py`에 bootstrap의 군집 잡도 같은 단언.
  - `test_daily.py`: `SIDE["daily_kr"]`에서 `"kis_flow"` 항목을 지우고, `test_daily_kr_has_no_flow_collection`: `"kis_flow" not in dag.task_ids`
- [ ] **Step 2: 실패 확인** — `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q` → 두 테스트 FAIL
- [ ] **Step 3: 구현** — 위 시그니처, `cluster` 태스크 `retries=0`(이유 주석: 실패는 더 늦은 분할 안전장치라 재시도가 같은 결과), 두 DAG의 군집 잡에 `conf={"spark.driver.memory": "4g"}`. `bootstrap.py`의 '6단계' 주석을 '7단계'로, 명세서 2.4 `monthly_train` 줄은 첫 토요일 그대로 두고 '7단계에 만든다'만 확인. `daily_kr.py`에서 `kis_flow` 태스크와 `kis_update >> kis_flow`를 지운다(D21). 스크립트 `kis_flow.py`와 받아 둔 `data/raw/kis_flow/`, `raw_upload.py`의 `SKIP_SOURCES`는 실험 재현용으로 둔다. 명세서 2.2 국내 수급 줄을 '수동 실행 전용, 12/06 결정으로 서비스에 쓰지 않아 `daily_kr`에서 뺐다'로, README·collect `CLAUDE.md`의 `update` 설명에서 `daily_kr` 언급을 지운다.
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS, `airflow dags list-import-errors` 비어 있음
- [ ] **Step 5: 커밋** — `fix(infra): 군집 태스크 재시도 끄고 driver 메모리 전달 추가`, 수급 수집 삭제는 따로 `chore(collect): 쓰지 않는 국내 수급 매일 수집 삭제`

---

### Task 3: `cluster@1` 데이터 지우기 (설계 7절 순서 ①)

코드 변경 없음. 되돌릴 수 없다.

- [ ] **Step 1: 지울 대상 세기** — `dc exec namenode hdfs dfs -ls /lake/gold/cluster /lake/gold/cluster_candidates`와 `pq`로 `SELECT 'cluster', count(*) FROM batch_cluster WHERE method='cluster@1' UNION ALL SELECT 'candidate', count(*) FROM batch_cluster_candidate c WHERE c.as_of IN (SELECT DISTINCT as_of FROM batch_cluster WHERE method='cluster@1')`.
- [ ] **Step 2: 사용자 확인** — 경로 목록과 행 수를 보이고 "되돌릴 수 없다"고 적어 묻는다. 답이 '예'가 아니면 멈추고 Task 4~6을 보류한다.
- [ ] **Step 3: 지우기** — `hdfs dfs -rm -r` 로 `as_of=2026-12-01` 군집·후보 파티션(Step 1에서 `cluster@1`로 확인한 것만), 같은 `as_of`의 `batch_cluster_candidate`·`batch_cluster` 행 `DELETE`(후보 먼저).
- [ ] **Step 4: 확인** — Step 1 쿼리가 0, `## 실행 기록`에 지운 경로·행 수.

---

### Task 4: Spark 군집 정리와 검사 (항목 25·1·2·4a·12a·12c·12e·12h, D2·D16)

**Files:**
- Modify: `pipelines/spark/common.py`, `load_service_db.py`, `cluster.py`, `cluster_candidates.py`, `cluster_tree.py`, `risk_score.py`(import만), `model/cluster_eval/analyze.py`(상수 import), `model/cluster_eval/out/*.py`(상수를 읽으면), `docs/spec.md` 2.5·3.5·4.2
- Test: `pipelines/spark/tests/test_load_cluster.py`, `test_cluster.py`, `test_cluster_candidates.py`, `test_cluster_tree.py`, `test_common.py`

**Interfaces:**
- Produces:
  - `common.gold_as_of(spark, table: str, market: str, as_of: str | None) -> str | None` — `load_service_db._gold_as_of`를 그대로 옮긴다. 호출처 3곳(`load_service_db`, `cluster_candidates.py:42`, `risk_score.py:178`)이 이것을 쓴다.
  - `load_service_db.orphan_candidates(clusters: DataFrame, cands: DataFrame) -> int` — 후보 `(cluster_id, symbol)` 가운데 같은 `as_of` 군집의 hub·core 행에 없는 수. `cluster()`는 0이 아니면 `ValueError`로 멈춘다(적재 전).
  - `cluster.cluster_targets(instrument: DataFrame) -> DataFrame` — ETF가 아니고 `industry_code`가 `6726`으로 시작하지 않는 종목.
  - `cluster.adr_symbols(table: DataFrame) -> set[str]` — 표가 비면 `ValueError("ADR 참조표가 비어 있다…")`.
  - `cluster_tree.short_name`의 결과 끝에 `&`가 남지 않는다.

- [ ] **Step 1: 먼저 확인** — `sp python -c`로 silver 미국 `instrument`에서 `industry_code like '6726%'` 수를 센다. 200~320 밖이면 SIC 형식(자리수)을 확인해 조건을 맞추고 보고서에 적는다.
- [ ] **Step 2: 실패하는 테스트**
  - `test_orphan_candidates_counted`: 군집 `g-1`에 A(core), 후보 `(g-1, A)`·`(g-2, B)` → 1; 후보가 `(g-1, A)`뿐이면 0
  - `test_closed_end_funds_excluded`: `industry_code` `"6726"`·`"3674"`·`None`, ETF 하나 → 남는 것은 `"3674"`·`None` 두 종목
  - `test_empty_adr_table_fails`: 빈 DataFrame → `pytest.raises(ValueError)`
  - `test_short_name_strips_trailing_ampersand`: `"Deere & Company"` → `"Deere"`
  - `test_common.py`의 기존 `_gold_as_of` 테스트를 `common.gold_as_of`로 옮긴다
- [ ] **Step 3: 실패 확인** — `sp pytest tests -q` → 새 테스트 FAIL
- [ ] **Step 4: 구현** — 위 Interfaces. 그리고 설계 7절 표의 Spark 쪽을 지운다: `load_service_db._with_cluster2_cols`와 트리 메타 없는 날 건너뛰기(`cluster()` 416행 근처), `cluster_candidates.py`의 role 없음 처리, `cluster.py` 직전 번호 읽기의 `cluster@1` 조건, `cluster.py`의 `WINDOW`·`MIN_RETURNS`·`N_CLUSTERS`는 `model/cluster_eval/analyze.py` 상단으로 옮기고 실험 파일들이 거기서 읽는다(항목 12h). 이 분기를 시험하던 테스트(`test_load_cluster.py`의 cluster@1 행 두 개, `test_cluster.py:47`의 넘어가는 달 테스트)는 함께 지운다. `test_cluster_tree.py:10` 주석은 실험 창이라는 사실만 남긴다.
- [ ] **Step 5: 명세서** — 2.5(147행 `cluster@1` 날짜 건너뛰기 문장 삭제, 후보 검사 한 줄), 3.5의 1번(D16: 금요일 휴장이면 그 주를 건너뛰고 앞 주 금요일), 3.5 대상에 SIC 6726 제외와 ADR 표가 비면 실패, 4.2(524행 옛 `cluster@1` 행 설명을 '2026-12-07 지웠다' 기록으로), 3.5 큐레이션 5번(360행 `cluster@1` 괄호 삭제).
- [ ] **Step 6: 통과 확인** — `sp pytest tests -q` 전체 PASS, `grep -rn "cluster@1" pipelines/spark` 결과가 없다(실험 쪽은 `model/`)
- [ ] **Step 7: 커밋** — `refactor(model): cluster@1 호환 분기 삭제와 군집 대상·후보 검사 추가`

---

### Task 5: `cluster@2` 적재와 확인 (설계 7절 순서 ②)

- [ ] **Step 1: 실행** — `dc exec airflow-scheduler airflow dags test monthly_cluster $(date +%F)` (`run_in_background`)
  Expected: `cluster → cluster_candidates → load_cluster` 모두 success. 실패하면 로그 끝 30줄을 보고서에 적고 원인을 고쳐 Task 4 커밋에 이어 커밋한다.
- [ ] **Step 2: DB 확인** — `pq`:
  ```sql
  SELECT i.market, c.method, c.as_of, count(*), count(DISTINCT c.cluster_id), count(DISTINCT c.parent_id)
    FROM batch_cluster c JOIN batch_instrument i ON i.id=c.instrument_id GROUP BY 1,2,3;
  SELECT count(*) FROM batch_cluster_meta WHERE as_of=(SELECT max(as_of) FROM batch_cluster);
  SELECT count(*) FROM batch_instrument i JOIN batch_cluster c ON c.instrument_id=i.id
   WHERE i.market='us' AND i.sector IS NULL;  -- D3 대상 수 참고
  ```
  Expected: 두 시장 모두 `cluster@2` 한 `as_of`, ID는 `g-`, 상위 `gp-`, 메타 행 > 0, `cluster@1` 행 0. 숫자를 보고서에.

---

### Task 6: Django 묶음 읽기 (항목 25 백엔드·4b·7·8, D3·D4)

**Files:**
- Modify: `backend/risk/groups.py`, `backend/market/tree.py`, `backend/market/models.py`(`Cluster.role` 주석), `backend/risk/tests/fixtures.py`, `docs/spec.md` 3.5의 6번·4.3
- Test: `backend/risk/tests/test_groups.py`, `test_evaluate.py`, `backend/market/test_tree.py`, `backend/market/tests.py`

**Interfaces:**
- Produces:
  - `market.tree.cluster_as_of() -> dict[str, date]` — 시장 → 쓸 `as_of`. 두 시장에 다 있는 가장 최근 `cluster@2` 공통일이 있으면 두 시장 모두 그 날, 없으면 빈 dict(D4). 캐시 키 `cluster:as_of`, 600초. `groups._cluster_as_of`를 대신하고 `cluster_tree()`도 이 날짜로 트리를 만든다(트리와 evaluate의 기준일 어긋남 해소, 항목 8).
  - `fallback_group(asset)`: 업종이 없는 주식은 `(f"{market}-solo-{symbol}", asset["name"])`(D3). `asset`에 `name`이 없으면 부르는 쪽(`risk/data.py`)에서 싣는다.
  - `Candidate.branch`는 `parent_id`만 쓴다. `_cluster_key` 삭제.

- [ ] **Step 1: 실패하는 테스트**
  - `test_no_common_cluster_date_uses_fallback`: kr `cluster@2` d1, us `cluster@2` d2(공통일 없음) → 모든 자산이 대체 묶음, `methods == ["sector_fallback"]`
  - `test_stock_without_sector_gets_own_group`: 업종 없는 미국 주식 둘 → 서로 다른 ID `"us-solo-…"`, 이름은 종목명
  - `test_tree_and_groups_share_as_of`: 군집 d1 적재 → `cluster_tree()["as_of"]`와 evaluate `groups`의 날짜가 같다. 캐시가 찬 채로 d2를 넣어도 둘 다 d1(캐시를 지우면 둘 다 d2)
  - `fixtures.make_cluster` 기본값을 `method="cluster@2"`, ID `g-…`로 바꾸고 `test_groups`·`test_evaluate`의 method 기대값을 `cluster@2`로 맞춘다. `backend/market/tests.py`의 cluster@1 행 테스트(65~72행)는 지운다.
- [ ] **Step 2: 실패 확인** — `dj test risk market` → 새 테스트 FAIL
- [ ] **Step 3: 구현** — 위 Interfaces. 명세서 3.5의 6번(업종 없는 주식은 자기 묶음, 이유 한 줄), 4.3 evaluate 묶음 읽기(공통일 없으면 대체 묶음).
- [ ] **Step 4: 통과 확인** — `dj test` 전체 PASS, `grep -rn "cluster@1" backend` 결과 없음
- [ ] **Step 5: 커밋** — `fix(backend): 군집 기준일 공용화와 업종 없는 주식 묶음 수정`

---

### Task 7: 조정안·큐레이션 (항목 9·19·21, D5~D9)

**Files:**
- Modify: `backend/risk/views.py`(`propose_holdings`, 큐레이션 뷰), `backend/risk/curation.py`(`select`, `size_card`), `frontend/src/copy.js`, `docs/spec.md` 3.5의 5·6·8번·3.6·4.3, 추천 설계 10절
- Test: `backend/risk/tests/test_proposal_api.py`, `test_curation.py`, `test_curation_api.py`, `frontend/src/copy.test.js`

**Interfaces:**
- Produces:
  - `propose_holdings`: `check_assets`를 현금 칸을 붙인 뒤 '사용자 행 수 + (새 현금 행에 옮기는 금액 > 0이면 1) ≥ 5'로 정한다(D5).
  - `curation.held_exclusions(ids: list[str], contributions: np.ndarray, cluster_limit: float) -> set[str]` — 위험 기여가 `0.5 × cluster_limit` 이상인 하위 군집만(D6). 뷰는 `set(p.groups.ids)` 대신 이것을 `ranked_candidates`에 넘긴다.
  - `curation.select(ordered, held_branches, try_card, limit=LIMIT, max_tries=MAX_TRIES)` — `try_card` 호출 수가 `max_tries`에 닿으면 멈춘다(D7). 뷰의 `[:MAX_TRIES]` 자르기를 뺀다.
  - 큐레이션 응답 `empty_reason: "cash_first" | "none_found" | null` — 카드 0장일 때만. `over_target`이고 원화 현금 > 0이면 `"cash_first"`(D8).
  - `size_card`: 넣은 뒤 현금이 아닌 묶음이 2개 이하면 군집·자산 한도를 보지 않는다(D9, 지금의 `σ_before = 0` 예외를 넓힌다).
  - `copy.js`: `EMPTY_REASON = {cash_first: "…", none_found: "…"}`

- [ ] **Step 0: 고치기 전 카드 뽑기** — 설계 8절의 두 포트폴리오(A, 국내 대형주, 중립형)로 지금 코드의 큐레이션 카드(종목·수량·`sigma_after`)를 `dj shell`로 뽑아 보고서에 적는다(Step 4 비교용).
- [ ] **Step 1: 실패하는 테스트**
  - `test_new_cash_row_counts_toward_five`: 주식 4종목·원화 현금 없음·목표 초과 → 조정안 응답 행으로 evaluate를 부르면, 조정안 응답에 없던 자산 한도 경고가 없다
  - `test_small_held_subcluster_not_excluded`: 하위 군집 기여 0.1 × 한도 → `held_exclusions`에 없음, 0.6 × 한도 → 있음
  - `test_select_counts_try_card_calls`: 같은 가지 후보 120개 뒤에 새 가지 후보 → `try_card` 호출 ≤ 100이고 새 가지 후보가 카드로 나온다
  - `test_over_target_with_cash_reports_reason`: 삼성전자 10주 + 원화 1,000,000(목표 초과) → `cards == []`, `empty_reason == "cash_first"`
  - `test_cash_plus_one_small_holding_keeps_size`: 원화 10,000,000만일 때 σ 0.30 후보 수량 q0, 70,000원 주식 1주를 더했을 때 q1 → `q1 >= 0.9 * q0`
  - `copy.test.js`: `EMPTY_REASON` 값들이 금지어 검사를 지난다
- [ ] **Step 2: 실패 확인** — `dj test risk` → FAIL
- [ ] **Step 3: 구현** — 위 Interfaces. 명세서 3.5의 5번(하위 군집 제외 기준), 6번(100개는 계산해 본 수), 8번(묶음 2개 이하 예외), 3.6(5개에 새 현금 행), 4.3 큐레이션 응답 `empty_reason`과 예시 JSON. 추천 설계 10절의 두 열린 점에 '2026-12-07 결정'을 단다.
- [ ] **Step 4: 실데이터 비교** — Step 0과 같은 두 포트폴리오의 카드를 다시 뽑아 보고서에 나란히 적는다.
- [ ] **Step 5: 통과 확인** — `dj test`, `npmd npm test` PASS
- [ ] **Step 6: 커밋** — `fix(backend): 큐레이션 하위 군집 제외 기준과 빈 사유, 조정안 현금 행 수정`

---

### Task 8: 추천 총점 — 실적 빈 종목 비중과 국내 가치 갈래 (항목 23·16, D10~D12)

**Files:**
- Modify: `backend/market/recommend.py`, `backend/market/models.py`, Create: `backend/market/migrations/0009_recommendscore_s_value.py`
- Modify: `pipelines/spark/recommend_score.py`, `pipelines/spark/load_service_db.py`(`RECOMMEND_SCORE_COLS`), `frontend/src/copy.js`, `docs/spec.md` 3.9·4.2·4.3, 추천 설계 3절 비목표·6.5
- Test: `backend/market/test_recommend.py`, `pipelines/spark/tests/test_recommend_score.py`, `test_load_risk_score.py`(추천 적재 테스트가 있는 파일)

**Interfaces:**
- Consumes: `model/recommend_value/value.py`의 `value_values(caps, fin_vals)`·`score_value(pdf)`·`lagged_fin`(옮겨 온다), `fundamentals.market_caps`
- Produces:
  - `RecommendScore.s_value = FloatField(null=True)`
  - `recommend_score.py`: 국내만 `s_value`(업종 안 E/P·B/M 점수, 서비스는 재무 지연 0), 국내 총점은 네 갈래 평균(실적·가치가 비면 각각 50), 미국 `s_value`는 비우고 총점은 세 갈래 그대로. 국내 `method`는 지금 값의 새 버전(명세서 3.9의 현재 값을 확인해 올린다), 미국은 그대로.
  - `recommend.BRANCHES`에 `("value", "s_value")`. `payload`는 국내 `branches` 4개, 미국 3개(D12). `_total`: 실적이 비면 실적 비중 1(D10), 가치 비중은 늘 1(D11), 미국은 가치 갈래를 빼고 계산.
  - `copy.js`: `US_BRANCHES_NOTE`(미국은 가치 갈래 없이 세 갈래로 계산한다는 한 줄)

- [ ] **Step 1: 실패하는 테스트**
  - `test_missing_earnings_weight_stays_one`: F = 0, 추세 80, 모멘텀 60, 실적 없음 → `(1·80 + 0.5·60 + 1·50) / 2.5 == 64.0`. 기존 `test_weighted_total`의 기대값을 이 규칙으로 고친다.
  - `test_kr_payload_has_value_branch`: 국내 행 → `[b["key"] for b in branches] == ["trend", "momentum", "earnings", "value"]`, 가치 `weight == 1.0`(F와 무관)
  - `test_us_payload_has_three_branches`: 미국 행 → 키 세 개
  - `test_kr_total_averages_four_branches`(Spark): 국내 한 종목 네 갈래 40·60·80·100 → 총점 70, 미국 한 종목 세 갈래 → `s_value` null, 총점 세 갈래 평균
  - `test_recommend_reload_same_as_of_with_value`: 같은 `as_of` 두 번 적재 → 행 수 같음, 두 번째 gold에 없는 종목 행 삭제, `s_value` 값이 실린다
- [ ] **Step 2: 실패 확인** — `dj test market`, `sp pytest tests/test_recommend_score.py tests/test_load_risk_score.py -q` → FAIL
- [ ] **Step 3: 구현** — 위 Interfaces와 마이그레이션 `0009`. 명세서 3.9(가치 갈래 정의와 국내만인 이유: `model/recommend_value/RESULT.md` 기준 2를 미국이 못 넘었고 12/06 결정으로 국내만), 4.2 열, 4.3 예시 JSON 두 개(국내 4갈래, 미국 3갈래). 추천 설계 3절 비목표의 가치 문장을 결정으로 바꾼다.
- [ ] **Step 4: 통과 확인** — `dj test`, `sp pytest tests -q`, `npmd npm test` PASS. `dj migrate market` 적용 확인.
- [ ] **Step 5: 커밋** — `feat(model): 국내 추천 점수에 가치 갈래 추가와 실적 빈 종목 비중 수정`

---

### Task 9: 미국 실적 공백 (항목 20, D13)

**Files:**
- Modify: `pipelines/spark/silver.py`(`CONCEPTS_US`, 재무 병합), `pipelines/spark/recommend_score.py`(`ttm`), `pipelines/collect/us_sec.py`, Create: `pipelines/collect/sec_cik_alias.csv`, `pipelines/collect/README.md`, `docs/spec.md` 2.2·2.3·3.9
- Test: `pipelines/spark/tests/test_silver_fin.py`, `test_recommend_score.py`, `pipelines/collect/tests/`(us_sec 테스트 파일)

**Interfaces:**
- Produces:
  - `CONCEPTS_US["op_income"]` 맨 뒤에 `("us-gaap", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")`, `revenue`에 `("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax")`(D13)
  - `sec_cik_alias.csv` 열 `cik,old_cik,note`, 첫 행 XOM `2115436,34088`. `us_sec.py`는 별칭의 `old_cik` 재무도 받고, silver는 새 CIK의 첫 기간보다 이른 기간에만 `old_cik` 값을 쓴다.
  - `recommend_score.ttm`: 분기 넷이 없고 연간(FY, 기간 350~380일) 행이 18개월 안에 있으면 연간 값을 TTM으로, 1년 전 연간으로 성장률(20-F 발행사). 먼저 silver 재무에 연간 행이 남는지 확인하고 열 이름을 보고서에 적는다.

- [ ] **Step 1: 시작 숫자** — 미국 최신 추천 `as_of`에서 `s_earnings IS NULL` 비율과 시가총액 상위 100 가운데 실적 빈 종목 목록을 보고서에 적는다.
- [ ] **Step 2: 실패하는 테스트**
  - `test_op_income_falls_back_to_pretax`: `OperatingIncomeLoss` 없이 세전이익만 있는 회사 → silver `op_income` = 세전이익, 둘 다 있으면 영업이익
  - `test_cik_alias_fills_history`: 새 CIK 2025~, 옛 CIK 2016~2025 → 2016~2024 기간은 옛 값, 겹치는 기간은 새 값
  - `test_annual_only_issuer_gets_ttm`: 연간 행만 있는 발행사 → `growth`·`margin`이 연간 값으로 계산된다
  - us_sec 테스트 `test_alias_ciks_are_fetched`: 별칭 표가 있으면 받을 CIK 목록에 `old_cik`가 들어가고, `--cik 34088`이면 그 CIK만 받는다
- [ ] **Step 3: 실패 확인** → FAIL
- [ ] **Step 4: 구현** — 위 Interfaces. 명세서 2.2(별칭 표), 2.3(태그 우선순위), 3.9(연간 대체).
- [ ] **Step 5: 수집** — `dc exec airflow-scheduler python /opt/project/pipelines/collect/us_sec.py --cik 34088`(이 태스크에서 더한 인자)로 옛 CIK만 받는다.
- [ ] **Step 6: 통과 확인** — 세 테스트 묶음 PASS
- [ ] **Step 7: 커밋** — `fix(collect): 미국 실적 대체 태그·연간 TTM·CIK 별칭 추가`

---

### Task 10: 역분할과 과거 시가총액 (항목 13, D14)

**Files:**
- Modify: `pipelines/spark/fundamentals.py`(`market_caps`), `docs/spec.md` 2.5 `fundamentals` 줄
- Test: `pipelines/spark/tests/test_fundamentals.py`

**Interfaces:**
- Produces: `market_caps(...)`는 d와 쓴 기준점 사이(앞이든 뒤든)에 `|ln(close_t / close_{t−1})| ≥ ln 3`인 날이 있으면 d의 `cap`을 비운다.

- [ ] **Step 1: 영향 세기** — `sp python -c`로 미국·국내 silver 일봉에서 하루 비율 3배 이상인 (종목, 날짜) 수와 그 종목의 `per_5y_pct` 유무를 센다. 보고서에.
- [ ] **Step 2: 실패하는 테스트** — `test_cap_blank_across_price_jump`: 기준점 d10, d5에 종가 1/10 점프 → d1~d4 `cap` null, d6~d10 값 있음
- [ ] **Step 3: 실패 확인** → FAIL
- [ ] **Step 4: 구현** — 위 Interfaces(이유 주석: KIS 수정주가가 일부 역분할을 반영하지 않아 비율 역산이 틀어진다, JMC-54)
- [ ] **Step 5: 통과 확인** — `sp pytest tests/test_fundamentals.py -q` PASS
- [ ] **Step 6: 커밋** — `fix(model): 가격 점프를 건너는 시가총액 역산 비우기 추가`

---

### Task 11: 시장 심리 지수 견고성 (항목 22, D15)

**Files:**
- Modify: `pipelines/spark/market_sentiment.py`(104~112행 이동 평균), `pipelines/spark/load_service_db.py`(`_merge_sentiment`), `pipelines/dags/daily_kr.py:83`, `daily_us.py:74`, `docs/spec.md` 3.10·2.5·2.4(116행 '`silver` 뒤 `market_sentiment`'를 '`risk_score` 뒤'로)
- Test: `pipelines/spark/tests/test_market_sentiment.py`, `test_load_market_sentiment.py`, `pipelines/dags/tests/test_daily.py`

**Interfaces:**
- Produces:
  - 이동 평균 `rolling(n)`마다 `min_periods=n`(앞쪽 부분 창 값이 지표를 만들지 않게)
  - `_merge_sentiment(cur, stg: str, market: str) -> int` — upsert 뒤 그 시장에서 stg에 없는 날짜 행을 지운다(매일 전 기간을 다시 계산하므로)
  - 두 일일 DAG에서 `market_sentiment`의 상류가 `silver`가 아니라 `risk_score`(같은 시각 Spark 잡 경합 방지)

- [ ] **Step 1: 실패하는 테스트**
  - `test_moving_average_needs_full_window`: 125일 미만 구간의 `momentum` 원값이 비어 있다
  - `test_kospi_stale_drops_rows_only_for_those_dates`: KOSPI가 끝 10일 비면 국내 그 10일 행은 없고 그 앞은 있다
  - `test_merge_deletes_dates_missing_from_gold`: DB에 d1~d3, stg에 d2~d3 → d1 삭제, 다른 시장 행은 그대로
  - `test_sentiment_after_risk_score`: `dag.get_task("market_sentiment").upstream_task_ids == {"risk_score"}`(두 DAG)
- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: 구현** — 위 Interfaces. 명세서 3.10(D15: KOSPI가 7일 넘게 늦으면 국내는 지표가 3개 미만이라 그날 행이 없고, API는 가장 최근 행을 준다), 2.5 `market_sentiment` 적재 문장(삭제 규칙).
- [ ] **Step 4: 통과 확인** — `sp pytest tests -q`, DAG 테스트 PASS
- [ ] **Step 5: 커밋** — `fix(model): 시장 심리 지수 창 최소 기간과 옛 행 삭제, 상류 순서 수정`

---

### Task 12: 배치 다시 돌리기와 숫자 확인

수집 태스크(KIS)는 돌리지 않는다. 시장마다 아래 순서로 `at`.

- [ ] **Step 1: 실행** — us: `raw_upload`(Task 9 수집분) → `silver` → `features` → `predict` → `risk_score` → `load_service_db` → `fundamentals` → `load_fundamentals` → `recommend_score` → `load_recommend_score` → `market_sentiment` → `load_market_sentiment`. kr: `silver`부터 같은 순서(`raw_upload`는 건너뜀). 실패하면 그 태스크 로그 끝 30줄을 보고서에 적고 원인 커밋을 해당 Task에 잇는다.
- [ ] **Step 2: 확인 쿼리** — Task 1 Step 5 쿼리를 다시 돌리고 아래를 더한다:
  ```sql
  -- 국내 가치 갈래 채움 비율, 미국은 0
  SELECT i.market, avg((r.s_value IS NOT NULL)::int) FROM batch_recommend_score r JOIN batch_instrument i ON i.id=r.instrument_id
   WHERE r.as_of=(SELECT max(as_of) FROM batch_recommend_score) GROUP BY 1;
  -- 심리 지수: 시장별 최신 날짜와 행 수, 중복 없음
  SELECT market, max(date), count(*), count(DISTINCT date) FROM batch_market_sentiment GROUP BY 1;
  ```
  Expected: 미국 `s_earnings` 빈 비율이 Task 1보다 낮다(얼마나인지 기록), 국내 `s_value` 90% 이상, 미국 0. 위험 등급 분포에서 한 등급 비율이 5%p 넘게 바뀐 시장이 있으면 원인(D13의 `s_financial`)을 적는다. 심리 지수 `count = count(DISTINCT date)`.

---

### Task 13: 측정 — 시장 간 총점 분포, 중소형주 쏠림, 비중 조정 백테스트 (설계 할 일 2, 항목 15·24)

**Files:**
- Create: `model/recommend_backtest/market_spread.py`
- Modify: `model/recommend_backtest/backtest.py`(`--weighted`), `model/recommend_backtest/RESULT.md`
- 조건부 Modify: `backend/risk/candidates.py`, `docs/spec.md` 3.5의 4번
- Test: `model/recommend_backtest/tests/test_backtest.py`(있는 곳), 조건부 `backend/risk/tests/test_candidates.py`

**Interfaces:**
- Produces:
  - `market_spread.spread(df: pd.DataFrame) -> pd.DataFrame` — 입력 열 `market, as_of, total`, 출력 `as_of`마다 시장별 `p95, p90, std`와 시장 차이. gold `recommend_score` 전 기간과, `--weighted`면 그날 `score_5d`로 다시 낸 총점(백엔드 `branch_weights`와 같은 식)을 모두 잰다.
  - `backtest.py --weighted`: 달마다 그 시장 `score_5d`로 비중을 바꾼 총점의 상위 20% 이후 60거래일 수익률 차이를 균등과 같은 표로.

- [ ] **Step 1: 분포 측정과 판정** — `spread` 테스트(`test_spread_reports_market_gap`: 손으로 만든 두 시장 표 → p90 차이 값이 맞다) 후 실데이터로 돌려 `RESULT.md`·보고서에 표. **판정**: 날짜 평균 `|p90_kr − p90_us| > 3`점이거나 `std_kr / std_us`가 0.8~1.25 밖이면 '차이 큼'.
- [ ] **Step 2: (차이 큼일 때만) 큐레이션 순서를 시장 안 순위로** — `test_curation_order_uses_within_market_percentile`: 국내 후보 총점 70·50, 미국 90·80·75 → 순서 국내70, 미국90(둘 다 백분위 100, 같으면 시장 순), 미국80, 국내50, 미국75. `ranked_candidates`가 가중 총점의 시장 안 백분위로 줄 세운다(표시 총점은 그대로). 명세서 3.5의 4번. 커밋 `fix(backend): 큐레이션 순서를 시장 안 추천 점수 백분위로 수정`
- [ ] **Step 3: 중소형주 쏠림(항목 15)** — 포트폴리오 다섯(설계 8절 A, 국내 대형주, `AAPL·MSFT·NVDA` 각 10주 + 원화 1,000,000, 원화 10,000,000만, 위험 낮은 ETF 위주) × 투자성향 셋으로 큐레이션을 불러 카드 종목의 자기 시장 시가총액 순위(`batch_fundamentals`의 시가총액 열)를 보고서에 표로. **판정**: 카드의 절반 넘게 시장 1,000위 밖이면 사용자에게 시가총액 하한 추가를 묻는다(동작 변경이라 측정만으로 넣지 않는다).
- [ ] **Step 4: 비중 조정 백테스트(항목 24)** — `--weighted` 테스트(`test_weighted_uses_month_end_score_5d`) 후 실행, `RESULT.md`에 균등과 나란히. **판정**: 두 시장 모두 가중이 균등보다 0.1%p 넘게 나쁘면 사용자에게 비중 조정을 끌지 묻는다(지환 기능).
- [ ] **Step 5: 커밋** — `test(model): 추천 총점 시장 간 분포와 비중 조정 백테스트 추가`

---

### Task 14: 문서와 작은 실험 코드 (항목 10·11·12f·12g·18·25 문서, 17은 기록만, D17~D19)

**Files:**
- Modify: `frontend/src/copy.js`, `docs/spec.md` 3.5의 4번·5.3의 7·8번, `model/cluster_eval/analyze.py:294`, 합동 군집 설계 6·7절, 추천 설계 9절·8절 7번, 가치·수급 설계 9절
- Test: `frontend/src/copy.test.js`

수급(항목 17)은 서비스에 넣지 않기로 했으므로(12/06 결정) 실험 코드 `model/recommend_value/flow.py`의 기준일 처리는 고치지 않고 설계 9절에 '넣지 않음'만 적는다.

- [ ] **Step 1: 테스트** — `copy.test.js`: 새 `PROPOSAL_TO_CURATION_NOTE`(조정안이 `cluster_over_limit`으로 남으면 큐레이션을 보라는 한 줄)가 금지어 검사를 지난다.
- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: 고치기**
  - `copy.js` `PROPOSAL_TO_CURATION_NOTE`, 명세서 5.3의 7·8번에 그 문구와 '표가 바뀌면 큐레이션을 다시 부른다'(D17)
  - `analyze.py:294` `read_csv(..., keep_default_na=False)`
  - 명세서 3.5의 4번: 목표 미달로 채택, LLM 판정은 키가 생기면(D18)
  - 합동 군집 설계 7절 머리에 '2026-12-07 정리함(Task 3~6)', 6절에 번호 승계를 미룬 이유(D19)
  - 추천 설계 9절에 수급 결과 한 줄('기준 2 미달(+0.78 → +0.69%p)로 넣지 않음', `model/recommend_value/RESULT.md`), 8절 7번의 `cluster@1` 언급 정리
- [ ] **Step 4: 통과 확인** — `npmd npm test`, 실험 테스트 PASS
- [ ] **Step 5: 6단계 백로그 카드** — `notion-task-new`(백로그, 단계 `6 프론트 완성`): '주 화면 큐레이션 카드 연결: 조정안 안내·표 변경 시 재호출·`empty_reason`·미국 3갈래 안내'. 보고서 `## 6단계로 넘긴 것`에 적는다.
- [ ] **Step 6: 커밋** — `docs(docs): 4단계 점검 결정과 미룬 항목 기록 수정` (실험 코드 한 줄은 `fix(model): 군집 실험 NA 티커 읽기 수정`으로 나눈다)

---

### Task 15: 서비스 종단 확인

명세서 6장 4단계 완료 기준 "한도를 넘는 포트폴리오에서 조정안과 추천 결과가 API로 나온다"와 이미 있는 화면이 깨지지 않았는지 본다.

- [ ] **Step 1: 시험 계정** — 무작위 이메일·비밀번호를 만들어 `.env`에 `E2E_TEST_EMAIL`·`E2E_TEST_PASSWORD`로 적고(커밋 안 함, 대화에 값을 쓰지 않는다) `POST /api/auth/signup`(CSRF 먼저)으로 가입.
- [ ] **Step 2: API** — `curl`(쿠키 jar)로 아래를 부르고 상태 코드와 핵심 값만 보고서에:
  | 호출 | 기대 |
  | --- | --- |
  | `GET /api/health` | 200 |
  | `GET /api/instruments?market=kr`, `?market=us&sort=value` | 200, `results[0].recommend` 모양 |
  | `GET /api/instruments/kr/005930`, `/us/AAPL` | 200, `recommend.branches` 4개·3개, `forecast.sigma_ann` 있음 |
  | `GET /api/clusters/tree` | 200, `as_of`가 Task 5 날짜 |
  | `GET /api/market/sentiment` | 200, 두 시장 `zone` |
  | `POST /api/portfolio/evaluate`·`/proposal`·`/curation` (삼성전자 10, SK하이닉스 3, AAPL 5, NVDA 5, 원화 1,000,000, 중립형) | 200, 조정안 행 있음, 카드 1장 이상, 카드 `cluster_id`가 `g-`, evaluate·curation의 묶음 ID가 서로 맞다 |
  | 같은 세 호출에 삼성전자 10 + 원화 1,000,000 | 카드 0장이면 `empty_reason == "cash_first"` |
- [ ] **Step 3: 화면** — 브라우저 창에서 `http://localhost:5173`: 로그인 → 주 화면에서 위 포트폴리오 입력·재계산·집중 진단·조정안 '편집 표에 반영' → 종목 목록(국내·미국) → `005930`·`AAPL` 대시보드 → 내 정보. 화면마다 콘솔 오류(`read_console_messages` onlyErrors)가 없고 깨진 영역이 없는지 본다. 스크린숏은 남기지 않고 결과만 보고서에.
- [ ] **Step 4: 실패 처리** — 기대와 다른 것은 `superpowers:systematic-debugging`으로 원인을 찾아 같은 브랜치에 `fix(...)` 커밋으로 고치고 Step 2·3을 다시 돈다.

---

### Task 16: 보고서 마무리, 리뷰, MR

- [ ] **Step 1: 보고서** — 항목 표 25행이 모두 '고쳐짐 / 기록함(이유) / 6단계로'로 채워졌는지, 측정 표, 종단 확인 표, 지환 담당 커밋 목록을 확인한다.
- [ ] **Step 2: fix 브랜치 self-review와 MR** — `self-review`(1줄 요약, 자동 리뷰 포함) 후
  ```bash
  git pull --rebase origin develop
  git push -u origin fix/backend-stage4-check -o merge_request.create -o merge_request.target=develop -o merge_request.remove_source_branch -o merge_request.title="fix(backend): 4단계 종합 점검 미룬 항목 처리"
  ```
  직후 `notion-task-finish`(리뷰).
- [ ] **Step 3: docs 브랜치 MR** — `git switch docs/docs-stage4-check`, 이 계획서와 보고서 커밋 `docs(docs): 4단계 종합 점검 계획과 보고서 추가`, `self-review`(1줄 요약) 후 같은 푸시 옵션으로 제목 `docs(docs): 4단계 종합 점검 계획과 보고서 추가`.
- [ ] **Step 4: 사용자에게** — 두 MR 주소, 지환이 봐야 할 커밋(지환 담당 코드), Task 13 판정에서 사용자 결정이 남았는지 알린다. 지환에게 알리는 것은 사용자가 한다.
