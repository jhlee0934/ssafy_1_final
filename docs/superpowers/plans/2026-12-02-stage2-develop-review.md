# 2단계 develop 취합본 점검 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `develop`(c27919b)에 합쳐진 2단계 결과물 전체가 명세서대로 돌고, 숫자가 상식에 맞고, 저장소 규칙을 지키는지 확인해 발견 목록 한 장을 만든다.

**Architecture:** 고치지 않고 확인만 한다. ① 테스트 기준선 → ② 명세서와 코드 대조(정적) → ③ `bootstrap`을 끝까지 돌려 서비스 DB를 SQL로 확인(동적) → ④ 일일 경로 재실행과 숫자 상식 점검 → ⑤ 코드 리뷰 → ⑥ 발견 보고서와 수정 카드 제안. 발견은 모두 보고서에 적고, 수정은 사용자가 고른 뒤 카드·브랜치를 따로 따서 한다.

**Tech Stack:** PySpark 3.5.4, Airflow 2.10.5, PostgreSQL 16, pytest, Docker Compose(`batch` 프로필)

**Spec:** `docs/spec.md` 2.3·2.4·2.5·3.1·3.2·4.2·6장(현재 기준), `docs/superpowers/specs/2026-12-01-batch-forecast-score-design.md`(2단계 설계), `docs/superpowers/specs/2026-12-02-dilution-penalty-design.md`(희석성 페널티), `model/dilution/RESULT.md`

**점검 범위:** `git diff 8924fae^ origin/develop` — 2단계 설계 문서 병합 이후 들어온 MR 전부. 피처(JMC-35), HAR(JMC-36), 위험 점수(JMC-37), DAG 연결(JMC-38), 희석성 페널티(JMC-39), 상장주식수·채권 ETF(JMC-34), 리뷰 흐름 chore 2건. 파일 46개, +3,408줄.

## Global Constraints

- 이 점검은 `docs/docs-stage2-review` 브랜치 하나에서 한다. 이 브랜치에는 이 계획서와 보고서만 커밋한다. 코드·명세서 수정은 이 브랜치에서 하지 않는다(한 브랜치 = 한 MR = 한 가지 일).
- `chore`·`docs`라 노션 카드는 만들지 않는다. MR 전에 `self-review`(1줄 요약 포함), 푸시는 `CLAUDE.md`의 MR 푸시 옵션(대상 `develop`).
- KIS는 시세 조회만 한다. 이 점검에서 수집 태스크(`kis_prices` 등)는 돌리지 않는다.
- 키 값을 출력하지 않는다. psql은 컨테이너 안의 환경 변수로 접속한다(아래 `pq`).
- 수치 판정은 명세서 값을 그대로 쓴다: 백분위 `(최소 순위 − 1) ÷ (N − 1) × 100`, 등급 경계는 위로(20.0 → 2), 페널티 kr `(0, 7.4, 13.5)`·us `(0, 10.5, 11.9)`, `method` = `har@1`·`rv20@1`·`pct4+dil@1`, 위험 점수 보존 30일, 갈래 간 순위 상관 0.8 초과 시 하나를 뺀다(3.2).
- 다른 사람이 쓴 코드(A 담당분, 강지환)에 대한 발견은 보고서에 담당자를 적어 둔다. 고칠지는 둘이 정한다.
- 셸 약칭:
  - `dc` = 저장소 루트에서 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch`
  - `pq` = `dc exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'` (SQL은 표준 입력으로)
  - `sp` = `dc exec -w /opt/project/pipelines/spark airflow-scheduler`

## 발견 기록 형식

보고서 `docs/superpowers/reviews/2026-12-02-stage2-review.md`에 발견마다 한 줄 표로 적는다.

| 열 | 내용 |
| --- | --- |
| ID | `S2-01`부터 |
| 심각도 | **치명**: 완료 기준 실패 또는 서비스 DB 값이 명세와 다름 · **중요**: 명세와 다르지만 값 영향이 작거나, 명세서·문서가 코드와 어긋남 · **사소**: 주석·이름·중복 |
| 위치 | `파일:줄` 또는 SQL 쿼리 번호 |
| 근거 | 명세서 절 번호 또는 `CLAUDE.md` 규칙 |
| 재현 | 명령과 실제 출력 한 줄 |
| 담당 | 지환 / 정훈 |
| 제안 | 고칠 곳 한 줄, 종류(`fix`/`docs`) |

## Review Focus

테스트가 다루지 않지만 실제 운영에서 가장 먼저 터질 다섯 가지. 각 항목은 아래 태스크의 점검 단계로 들어가 있다.

1. **두 시장의 최신 거래일이 다른 날**: kr은 12-01, us는 11-30처럼 하루 어긋날 때 각 시장이 자기 최신 `as_of`로 적재되고 한쪽이 조용히 빠지지 않는다 → Task 4 쿼리 Q1.
2. **미국 자리표시 행**: 한국 낮에 받은 미국 일봉 끝의 거래량 0 행이 `as_of`가 되지 않는다 → Task 4 쿼리 Q1과 Step 2.
3. **같은 날 다시 돌리기**: 일일 경로를 같은 `as_of`로 두 번 돌려도 행이 늘지 않고, 그날 gold에서 빠진 종목의 `batch_risk_score` 행이 지워진다 → Task 5.
4. **gold와 DB 종목 연결에서 빠지는 행**: `BRK.B` 같은 점 티커, `NA` 티커, 유니버스 밖 종목이 `batch_instrument` 조인에서 조용히 사라진다 → Task 4 쿼리 Q2.
5. **캘린더 끝**: `calendar_{kr,us}.csv`가 2027-06-30에서 끝난다. 그 뒤 `features`가 실패하는 것은 의도이고 테스트(`test_calendar_ending_before_as_of_fails`)도 있지만, 언제 누가 어떤 명령으로 캘린더를 늘리는지가 문서에 없으면 7월 첫 일일 DAG가 멈춘다 → Task 2 Step 4.

## File Structure

| 파일 | 맡는 일 | 태스크 |
| --- | --- | --- |
| `docs/superpowers/plans/2026-12-02-stage2-develop-review.md` | 이 계획 | 1 |
| `docs/superpowers/reviews/2026-12-02-stage2-review.md` | 발견 보고서(위 형식), 실행 기록, 수정 카드 제안 | 1~7 |

---

### Task 1: 점검 브랜치와 테스트 기준선

**Files:**
- Create: `docs/superpowers/reviews/2026-12-02-stage2-review.md`

- [ ] **Step 1: 최신 develop에서 브랜치 따기**

현재 로컬 `feature/collect-forecast-dags`는 이미 squash 병합됐고 JMC-39가 없다. 이 계획서(추적 안 된 파일)는 체크아웃해도 따라온다.

Run: `git fetch origin && git switch -c docs/docs-stage2-review origin/develop && git log --oneline -1`
Expected: `c27919b Merge branch 'feature/model-dilution-penalty' into 'develop'` (그 뒤 커밋이 있으면 그 커밋을 기준으로 적는다)

- [ ] **Step 2: 보고서 뼈대 만들기**

머리말에 기준 커밋, 점검 날짜, 데이터 기준일(`data/data_raw_20261201.zip`), 위 발견 기록 표의 빈 머리줄, 절 `## 실행 기록`·`## 발견`·`## 수정 카드 제안`을 둔다.

- [ ] **Step 3: batch 스택 띄우기**

Run: `dc up -d` 후 `dc ps --format '{{.Name}} {{.Status}}'`
Expected: postgres `healthy`, namenode·datanode·spark-master·spark-worker·airflow-scheduler·airflow-webserver `Up`

- [ ] **Step 4: 테스트 세 묶음 돌리기**

Run:
- `sp pytest tests -q`
- `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`
- `dc exec -w /opt/project/pipelines/collect airflow-scheduler pytest tests -q`
- `dc exec airflow-scheduler airflow dags list-import-errors`

Expected: 세 묶음 모두 실패 0, import 오류 없음. 통과 수를 `## 실행 기록`에 적는다. 실패가 있으면 그 자체가 **치명** 발견이고, 원인을 `superpowers:systematic-debugging`으로 찾아 보고서에 적되 고치지 않는다.

- [ ] **Step 5: 커밋**

```bash
git add docs/superpowers/plans/2026-12-02-stage2-develop-review.md docs/superpowers/reviews/2026-12-02-stage2-review.md
git commit -m "docs(docs): 2단계 develop 점검 계획과 보고서 뼈대 추가"
```

---

### Task 2: 명세서 대조 — 피처·HAR·예측 (담당 지환)

**Files:**
- Read: `pipelines/spark/common.py`, `features.py`, `train.py`, `predict.py`, `tests/test_features.py`, `tests/test_har.py`, `tests/test_common.py`
- Modify: 보고서 `## 발견`

각 항목을 코드에서 찾아 맞으면 보고서에 `✓ 위치`만, 다르면 발견으로 적는다.

- [ ] **Step 1: 피처 계산(명세서 3.1, 설계 5.3) 대조**

| 확인 | 명세 값 |
| --- | --- |
| 수익률 | `ln(C_t / C_{t−1})`, `C_{t−1}`은 캘린더상 직전 거래일 |
| 거래정지일 | 캘린더 거래일인데 행 없음 또는 `volume = 0` → `r` 비움, 재개일 `r`도 비움 |
| RV 창 | n = 5, 20, 60 거래일, `sqrt(252 / n_valid × Σ r²)`, `n_valid < 0.75n`이면 비움 |
| 정답 | `t+1 … t+20`, 20일 모두 격자 안일 때만, 결측 ≤ 5일이면 `y_valid` 참 |
| 대상 | 유효 거래일 60일 미만 종목은 행 없음 |
| 기본 `as_of` | 거래량 > 0 행이 있는 최신 날짜, 격자도 거기서 끝 |
| 출력 | `gold/features/market=…/` 한 벌 덮어쓰기, 열 `market, symbol, date, r, rv5, rv20, rv60, y, y_valid` |

- [ ] **Step 2: HAR 학습·평가(3.1, 설계 5.4) 대조**

| 확인 | 명세 값 |
| --- | --- |
| 식 | `ln y = b0 + b1·ln RV5 + b2·ln RV20 + b3·ln RV60`, 시장별 합동 OLS, `XᵀX` Spark 집계 후 numpy |
| 표본 | `y_valid` ∧ 네 값 > 0 ∧ 날짜 ≤ `as_of` − 20거래일 ∧ `leveraged` 아님 |
| 워크포워드 | 학습 2016~ 확장 창, 시험 2019~ 연 단위, 학습 끝과 시험 시작 사이 20거래일 공백 |
| 지표 | `QLIKE = mean(y²/ŷ² − ln(y²/ŷ²) − 1)`, `qlike_med`, RMSE, `har`과 `rv20` 둘 다 |
| 예측값 | `exp(ŷ)`, 편의 보정 없음 |
| 모델 파일 | `/lake/model/{market}/har/current.json` = `{"b": [...], "trained_through": …, "method": "har@1"}` |

- [ ] **Step 3: 예측 분기(3.1 표 HAR 행, 2.5) 대조**

`current.json` 있음 ∧ 세 RV > 0 → `har@1`, 아니면 `rv20 > 0` → `rv20@1`, 둘 다 아니면 행 없음. `sigma_ann`이 연환산 소수(0.32 꼴)인지, 출력 경로가 `gold/vol_forecast/as_of=…/market=…/`인지.

- [ ] **Step 4: 캘린더 갱신 절차 확인 (Review Focus 5)**

실패 동작은 `features.build`의 `ValueError`와 `test_calendar_ending_before_as_of_fails`가 이미 다룬다. 남은 것은 운영 절차다.

Run: `grep -rn "calendar_\|캘린더" pipelines/collect/README.md pipelines/collect/CLAUDE.md FOR_HUMAN.md docs/spec.md | grep -i "갱신\|늘리\|연장\|2027"`
Expected: 캘린더를 만드는 스크립트·명령과 다음 갱신 시점(2027-06-30 전)이 한 곳 이상에 있다. 없으면 **중요**(`docs` 수정 후보)로 적는다.

- [ ] **Step 5: 보고서 커밋**

```bash
git add docs/superpowers/reviews/2026-12-02-stage2-review.md
git commit -m "docs(docs): 2단계 점검 보고서에 피처·예측 대조 결과 추가"
```

---

### Task 3: 명세서 대조 — 위험 점수·희석성 페널티 (담당 정훈)

**Files:**
- Read: `pipelines/spark/risk_score.py`, `tests/test_risk_score.py`, `model/dilution/analyze.py`, `model/dilution/RESULT.md`
- Modify: 보고서 `## 발견`

- [ ] **Step 1: 네 갈래 원값(3.2) 대조**

| 갈래 | 명세 값 |
| --- | --- |
| `s_vol` | `sigma_ann`, 예측이 없으면 비움 |
| `s_drawdown` | 최근 252일봉 행(거래량 0 행 포함) 최대 낙폭 |
| `s_liquidity` | 최근 60일봉 평균 `value`의 `ln(1 + x)`, 낮을수록 위험(순위 뒤집기) |
| `s_financial` | 부채비율 백분위와 연속 영업적자 분기 수 백분위의 평균. 연속 적자는 평균 순위, 금융업끼리 따로, 자본 ≤ 0이면 100점이고 `N`에 든다, `period_end ≤ as_of`, 18개월 초과면 비움, 하나만 있으면 그것, 빈 영업이익 분기에서 끊김 |

- [ ] **Step 2: 순위·총점·등급·플래그(3.2) 대조**

| 확인 | 명세 값 |
| --- | --- |
| 대상 | `instrument`의 그 시장 전체, 주식과 ETF 한 순위, 유니버스 밖 일봉 제외 |
| 백분위 | `(최소 순위 − 1) ÷ (N − 1) × 100`, `N`에서 `insufficient` 제외, 값 있는 종목 하나면 0점 |
| 총점 | `min(100, 값 있는 갈래 평균 + s_event)` |
| 등급 | 1(0~20) … 5(80~100), 경계값은 위로 |
| 플래그 | 유효 거래일(종가 있고 거래량 > 0) < 60 → `insufficient`(점수 전부 비움), < 252 → `new_listing` |
| `method` | `pct4+dil@1` |

- [ ] **Step 3: 희석성 페널티(3.2 표, 페널티 설계 7절) 대조**

| 확인 | 명세 값 |
| --- | --- |
| 상수 | kr `(0, 7.4, 13.5)`, us `(0, 10.5, 11.9)`가 `RESULT.md` 결론 표와 같다 |
| 건수 | `event_type = 'dilution'`, `as_of − 365일 < filed_at ≤ as_of`, `source_id` 고유 |
| `s_event` | 주식만, ETF·`insufficient`는 비움, 0건은 0 |
| 판정 재현 | `RESULT.md`의 A(앞 기간 5년 중 4년 이상 gap > 0), B(t > 2), C(뒤 기간 상관이 나빠지지 않음) 수치가 설계 6절 규칙을 실제로 통과하는지 표에서 다시 읽는다 |
| 분석과 서비스의 일치 | `analyze.py`가 `risk_score.py`의 `price_values`·`financial_values`·`score`를 import해 쓴다 |

- [ ] **Step 4: 명세서 안의 어긋남 찾기**

`grep -n "pct5\|pct4@1\|s_event\|다섯 갈래\|5갈래" docs/spec.md docs/proposal.md CLAUDE.md FOR_HUMAN.md backend/ -r`
Expected: 현재 정의(네 갈래 + 페널티, `pct4+dil@1`)와 다른 서술이 없다. 설계 문서(`specs/2026-12-01-…`)의 `pct5@1`은 당시 기록이라 발견이 아니지만, 그 문서 머리에 "3.2는 페널티 설계로 대체됨" 안내가 없으면 **사소**로 적는다.

- [ ] **Step 5: 보고서 커밋**

```bash
git add docs/superpowers/reviews/2026-12-02-stage2-review.md
git commit -m "docs(docs): 2단계 점검 보고서에 위험 점수 대조 결과 추가"
```

---

### Task 4: bootstrap 끝까지 실행과 서비스 DB 확인 (2단계 완료 기준)

**Files:**
- Modify: 보고서 `## 실행 기록`, `## 발견`

명세서 6장 2단계 완료 기준 "서비스 DB에 두 시장의 예측과 점수가 있다"와 설계 2절 목표 1~4를 실제 데이터로 확인한다. JMC-39가 마지막에 들어와서 그 이전에 돌린 DB 상태는 믿지 않는다.

- [ ] **Step 1: bootstrap 돌리기 (백그라운드)**

Run: `dc exec airflow-scheduler airflow dags test bootstrap` (`run_in_background`, 시작·끝 시각 기록)
Expected: 모든 태스크 `success`. 태스크 순서가 `silver → features → train → predict → risk_score → load_service_db`(2.4)인지 로그에서 확인. 실패하면 실패 태스크와 로그 끝 30줄을 보고서에 적고 Task 5~6의 DB 확인은 그 상태로 할 수 있는 만큼만 한다.

- [ ] **Step 2: 기대 `as_of` 구하기**

`features.market_as_of`(거래량 > 0인 최신 날짜)를 시장별 silver 일봉에 그대로 불러 쓴다.

Run: `sp python -c "from common import get_spark, SILVER; from features import market_as_of; s=get_spark('chk'); [print(m, market_as_of(s.read.parquet(f'{SILVER}/price_daily/market={m}'))) for m in ('kr','us')]"` (`SILVER` 상수 이름이 다르면 `common.py`에서 확인해 바꾼다)
Expected: 시장별 날짜 하나씩. 이 값을 `EXP_KR`, `EXP_US`로 적는다. 미국은 raw 일봉 마지막 날짜(거래량 0 자리표시 행 포함)와 따로 비교해 둘이 다르면 자리표시 행을 제대로 건너뛴 것이다(Review Focus 2).

- [ ] **Step 3: 확인 쿼리 Q1~Q7 실행**

`pq`로 아래를 한 번에 돌리고 결과를 보고서에 붙인다.

```sql
-- Q1 시장별 최신 as_of와 행 수 (Review Focus 1, 2): as_of = EXP_{market}
SELECT i.market, 'vol' t, max(v.as_of), count(*) FILTER (WHERE v.as_of = (SELECT max(as_of) FROM batch_vol_forecast v2 JOIN batch_instrument i2 ON i2.id=v2.instrument_id WHERE i2.market=i.market))
  FROM batch_vol_forecast v JOIN batch_instrument i ON i.id=v.instrument_id GROUP BY i.market
UNION ALL
SELECT i.market, 'risk', max(r.as_of), count(*) FILTER (WHERE r.as_of = (SELECT max(as_of) FROM batch_risk_score r2 JOIN batch_instrument i2 ON i2.id=r2.instrument_id WHERE i2.market=i.market))
  FROM batch_risk_score r JOIN batch_instrument i ON i.id=r.instrument_id GROUP BY i.market;
-- Q2 유니버스 대비 빠진 종목 (Review Focus 4): risk 행 수 = instrument 수, vol 누락은 insufficient·rv20 없음만
SELECT i.market, count(*) n_inst, count(r.id) n_risk, count(v.id) n_vol,
       count(*) FILTER (WHERE r.id IS NULL) missing_risk,
       count(*) FILTER (WHERE v.id IS NULL AND NOT coalesce(r.insufficient,true)) vol_missing_not_insuff
  FROM batch_instrument i
  LEFT JOIN batch_risk_score r ON r.instrument_id=i.id AND r.as_of=(SELECT max(as_of) FROM batch_risk_score r2 JOIN batch_instrument i2 ON i2.id=r2.instrument_id WHERE i2.market=i.market)
  LEFT JOIN batch_vol_forecast v ON v.instrument_id=i.id AND v.as_of=r.as_of
 GROUP BY i.market;
-- Q3 목표 4: insufficient가 아닌데 total/grade가 비면 안 됨, insufficient면 점수 전부 비어야 함
SELECT count(*) FILTER (WHERE NOT insufficient AND (total IS NULL OR grade IS NULL)) bad_missing,
       count(*) FILTER (WHERE insufficient AND coalesce(total,s_vol,s_drawdown,s_liquidity,s_financial,s_event) IS NOT NULL) bad_insuff
  FROM batch_risk_score;
-- Q4 범위·등급 경계·method: 모두 0이어야 함
SELECT count(*) FILTER (WHERE total < 0 OR total > 100) bad_range,
       count(*) FILTER (WHERE grade <> least(5, floor(total/20)::int + 1)) bad_grade,
       count(*) FILTER (WHERE method <> 'pct4+dil@1') bad_method
  FROM batch_risk_score WHERE total IS NOT NULL;
-- Q5 페널티: ETF는 s_event 비움, 주식 s_event 값은 시장별 세 값 중 하나
SELECT i.market, i.is_etf, r.s_event, count(*) FROM batch_risk_score r JOIN batch_instrument i ON i.id=r.instrument_id
 GROUP BY 1,2,3 ORDER BY 1,2,3;
-- Q6 예측 method 분포와 sigma_ann 범위
SELECT i.market, v.method, count(*), min(sigma_ann), percentile_cont(0.5) WITHIN GROUP (ORDER BY sigma_ann), max(sigma_ann)
  FROM batch_vol_forecast v JOIN batch_instrument i ON i.id=v.instrument_id GROUP BY 1,2;
-- Q7 중복 없음 (유일 제약이 있어도 as_of별 행 수를 같이 본다)
SELECT as_of, count(*) FROM batch_risk_score GROUP BY 1 ORDER BY 1 DESC LIMIT 5;
```

Expected:
- Q1: 두 시장 모두 vol·risk의 `max(as_of)`가 `EXP_KR`/`EXP_US`.
- Q2: `missing_risk = 0`, `vol_missing_not_insuff = 0`. 아니면 빠진 종목 10개를 뽑아 원인(점 티커·`NA`·유니버스 밖)을 적는다.
- Q3, Q4: 모두 0.
- Q5: ETF 행은 `s_event` NULL만, kr 주식은 {0, 7.4, 13.5, NULL(insufficient)}, us 주식은 {0, 10.5, 11.9, NULL}.
- Q6: `har@1`이 대부분(시장별 90% 이상이 아니면 원인을 적는다), `sigma_ann` 최소 > 0, 최대가 10(1,000%)을 넘으면 그 종목을 적는다.

- [ ] **Step 4: model_eval과 모델 파일 확인 (목표 3)**

Run: `sp python -c` 로 `gold/model_eval/market=*`를 읽어 `orderBy("market","test_year","method").show(100)`, `hdfs dfs -cat /lake/model/{kr,us}/har/current.json` (namenode 컨테이너)
Expected: 시장마다 `test_year` 2019 … 최신 연도, 연도마다 `har@1`·`rv20@1` 두 행, `qlike`·`qlike_med`·`rmse`·`n` 비어 있지 않음. `current.json`의 `b`는 4개, `trained_through` ≤ `as_of` − 20거래일. `har`의 QLIKE가 `rv20`보다 낮은 연도 수를 적는다(채택 판정 아님, 기록용).

- [ ] **Step 5: 보고서 커밋**

```bash
git add docs/superpowers/reviews/2026-12-02-stage2-review.md
git commit -m "docs(docs): 2단계 점검 보고서에 bootstrap 실행과 DB 확인 결과 추가"
```

---

### Task 5: 일일 경로 재실행과 멱등성 (Review Focus 3)

**Files:**
- Modify: 보고서 `## 실행 기록`, `## 발견`

수집 태스크는 돌리지 않고 Spark 태스크만 `airflow tasks test`로 돌린다.

- [ ] **Step 1: 행 수 기록 후 daily_kr 뒤쪽 태스크 두 번 돌리기**

Run: Q7과 `SELECT count(*) FROM batch_vol_forecast` 기록 → `features`, `predict`, `risk_score`, `load_service_db` 순으로 `dc exec airflow-scheduler airflow tasks test daily_kr <task> <오늘 날짜>` → 같은 네 개를 한 번 더 → 같은 쿼리.
Expected: 두 번째 실행 뒤에도 `batch_risk_score`·`batch_vol_forecast` 행 수가 첫 실행 뒤와 같다. `as_of`는 Task 4의 `EXP_KR` 그대로.

- [ ] **Step 2: gold에서 빠진 종목·다른 시장 행 처리 읽기**

`test_load_risk_score.py`의 `test_merge_deletes_old_and_dropped_rows_only_in_this_market`·`test_merge_same_as_of_twice_overwrites`가 2.5의 세 규칙(30일 초과 삭제, 같은 `as_of`에서 gold에 없는 종목 삭제, 다른 시장은 건드리지 않음)을 모두 단언하는지 읽는다.
Expected: 세 규칙 각각에 단언이 하나 이상. 빠진 규칙이 있으면 **중요**(테스트 공백)로 적는다.

- [ ] **Step 3: 30일 보존 확인**

Run: `pq`로 `SELECT min(as_of), max(as_of) FROM batch_risk_score` 와 같은 쿼리를 `batch_vol_forecast`에.
Expected: 위험 점수의 `max − min ≤ 30일`(데이터가 아직 짧으면 그 사실만 적는다), 예측은 지우지 않으므로 제한 없음. 삭제 SQL이 "그 시장에서만" 지우는지 `_merge_risk_score`를 읽어 확인한다.

- [ ] **Step 4: daily_us도 Step 1 반복**

Expected: Step 1과 같고, us의 `as_of`가 자리표시 행 날짜가 아니다(Review Focus 2).

- [ ] **Step 5: 보고서 커밋**

```bash
git add docs/superpowers/reviews/2026-12-02-stage2-review.md
git commit -m "docs(docs): 2단계 점검 보고서에 일일 경로 재실행 결과 추가"
```

---

### Task 6: 숫자 상식 점검

**Files:**
- Modify: 보고서 `## 발견`, `## 실행 기록`

명세서가 정한 값은 Task 4에서 봤다. 여기서는 "식은 맞는데 결과가 이상한" 것을 찾는다.

- [ ] **Step 1: 등급 분포**

```sql
SELECT i.market, r.grade, count(*), round(100.0*count(*)/sum(count(*)) OVER (PARTITION BY i.market),1) pct
  FROM batch_risk_score r JOIN batch_instrument i ON i.id=r.instrument_id
 WHERE r.as_of=(SELECT max(as_of) FROM batch_risk_score r2 JOIN batch_instrument i2 ON i2.id=r2.instrument_id WHERE i2.market=i.market)
 GROUP BY 1,2 ORDER BY 1,2;
```

Expected: 한 등급이 시장의 40%를 넘지 않는다. 넘으면 **중요**로 적고 어느 갈래가 끌고 가는지 갈래별 평균을 함께 적는다(JMC-37에서 0점 쏠림이 있었던 자리).

- [ ] **Step 2: 갈래 간 순위 상관 (3.2 "0.8 초과면 하나를 뺀다")**

Run: 최신 `as_of` 행을 `pq`의 `\copy`로 내려 pandas `DataFrame.corr(method="spearman")`, 시장별, `s_vol`·`s_drawdown`·`s_liquidity`·`s_financial`.
Expected: 모든 쌍이 0.8 이하. 넘는 쌍은 **중요**로 적는다(명세서 규칙상 결정이 필요).

- [ ] **Step 3: 손으로 맞춰 보기 두 종목**

kr `005930`(삼성전자)과 us 하나(`AAPL`)에 대해 silver 일봉에서 최근 20개 `r`로 `rv20`을 직접 계산해 `gold/features`의 `as_of` 행과 비교하고, HAR 계수로 `sigma_ann`을 직접 계산해 `batch_vol_forecast`와 비교한다.
Expected: 두 값 모두 소수 넷째 자리까지 같다.

- [ ] **Step 4: 상식 표본 다섯 개**

| 종목 | 기대 |
| --- | --- |
| kr `005930`, us `AAPL` | 등급 1~2 |
| `leveraged = true`인 ETF 시장별 하나(`batch_instrument`에서 고른다) | `s_vol` 80 이상, `s_event`·`s_financial` NULL |
| 최근 1년 희석 공시 2건 이상인 kr 주식 하나(silver `event`에서 고른다) | `s_event = 13.5`, `total` = 네 갈래 평균 + 13.5(100에서 자름) |

Expected: 표와 같다. 다르면 이유를 따져 발견 여부를 정한다(표본 기대가 틀릴 수도 있다는 점을 같이 적는다).

- [ ] **Step 5: 보고서 커밋**

```bash
git add docs/superpowers/reviews/2026-12-02-stage2-review.md
git commit -m "docs(docs): 2단계 점검 보고서에 숫자 상식 점검 결과 추가"
```

---

### Task 7: 적재·DAG·수집·문서 대조와 코드 리뷰

**Files:**
- Read: `pipelines/spark/load_service_db.py`, `pipelines/dags/{bootstrap,daily_kr,daily_us,common}.py`, `pipelines/collect/{kis_quotes,kr_fsc,kis}.py`, `etf_category.csv`, `pipelines/collect/{README,CLAUDE}.md`, `FOR_HUMAN.md`, `CLAUDE.md`
- Modify: 보고서 `## 발견`, `## 수정 카드 제안`

- [ ] **Step 1: 적재·DAG(2.4, 2.5, 설계 5.6·5.7) 대조**

| 확인 | 명세 값 |
| --- | --- |
| 로더 시그니처 | `(spark, market, full, as_of)`, `LOAD_ORDER`에 `vol_forecast`·`risk_score`가 `instrument` 뒤 |
| `_gold_as_of` | `--as-of`가 없으면 **그 시장 폴더가 있는** 최신 `as_of=` |
| gold 없음 | 메시지 찍고 건너뜀(실패 아님) |
| `vol_forecast` | `(instrument, as_of)` upsert, 오래된 것 안 지움 |
| `risk_score` | upsert + 그 시장 30일 초과 삭제 + 같은 `as_of`의 gold에 없는 종목 행 삭제 |
| `bootstrap` | `silver → features → train → predict → risk_score → load_service_db --full` |
| `daily_*` | `silver → features → predict → risk_score → load_service_db`, 모든 잡에 `--market` |
| Spark 쓰기 | `batch_*`를 `overwrite`로 쓰는 곳 없음: `grep -n "overwrite" pipelines/spark/*.py` 결과가 `stg_*`·gold·silver뿐 |

- [ ] **Step 2: 저장소 규칙 확인(`CLAUDE.md` 지켜야 할 규칙)**

| 확인 | 명령 | 기대 |
| --- | --- | --- |
| KIS 주문 API 없음 | `grep -rn "order\|trading/order\|TTTC\|VTTC" pipelines/collect/kis*.py` | 시세 조회 경로(`quotations`)만 |
| 공식 출처만 | `kr_fsc.py`의 URL | `apis.data.go.kr`(공공데이터포털) ✓, `grep -rn "yfinance\|pykrx\|FinanceDataReader" .` 결과 없음 |
| 키 출력 없음 | `grep -rn "print.*\(KEY\|SECRET\|TOKEN\)\|log.*appkey" pipelines/` | 없음 |
| 판정 문구 없음 | `grep -rn "저평가\|고평가\|매수\|매도" pipelines/ model/` | 주석·문서 설명 말고 출력 문자열에 없음 |
| 주석 규칙 | 2단계 새 파일의 주석이 '무엇'이 아니라 '이유'이고, 근거가 명세서에 있으면 절 번호 | 눈으로 확인, 어긋나는 곳만 **사소** |

- [ ] **Step 3: 문서 정합**

- 명세서 2.3·2.4·2.5·3.1·3.2·4.2가 설계 9절과 페널티 설계 7절이 요구한 수정을 모두 담았는지 하나씩 체크.
- `kis_quotes.py`·`kr_fsc.py`(JMC-34)가 `pipelines/collect/README.md` 표와 명세서 2.2에 있는지, raw만 쌓고 silver에 아직 안 쓰인다면 그 사실이 어디 적혀 있는지.
- `CLAUDE.md` '수집 현황'과 `FOR_HUMAN.md`가 현재 상태(2단계 끝, 상장주식수 수집 추가)를 반영하는지.
- `.gitignore`에 `model/dilution/out/`이 있는지.

- [ ] **Step 4: 자동 코드 리뷰 두 가지**

- `/ponytail-review` — 대상 `8924fae^..origin/develop`의 `pipelines/`·`model/` 변경. `CLAUDE.md` 예외(시장·통화 필드, 출처별 어댑터, 이유 주석)는 줄이라는 지적에서 뺀다.
- `superpowers:requesting-code-review` — 리뷰어 서브에이전트 하나, 같은 범위. 위 Task 2·3의 결론은 넘기지 않고 코드와 명세서 경로만 준다(내 판단에 끌려가지 않게).

두 리뷰의 지적은 `superpowers:receiving-code-review` 기준으로 하나씩 코드에서 확인한 것만 발견으로 올리고, 버린 지적은 이유 한 줄과 함께 `## 실행 기록`에 남긴다.

- [ ] **Step 5: 수정 카드 제안 쓰기**

`## 수정 카드 제안`에 발견을 묶어 카드 후보를 적는다. 카드 하나 = 브랜치 하나 = MR 하나 원칙대로, 같은 파일·같은 원인끼리 묶는다. 후보마다 `종류/영역-내용` 브랜치 이름, 담당, 포함할 발견 ID, 우선순위(치명 → 중요 → 사소). 문서만 고치는 것은 `docs/docs-…`로 카드 없이.

- [ ] **Step 6: 보고서 커밋**

```bash
git add docs/superpowers/reviews/2026-12-02-stage2-review.md
git commit -m "docs(docs): 2단계 점검 보고서에 적재·DAG·규칙 대조와 수정 제안 추가"
```

---

### Task 8: 사용자 확인과 MR

- [ ] **Step 1: 발견 목록 보고**

보고서의 `## 발견` 표를 심각도 순으로 사용자에게 보이고, `## 수정 카드 제안` 중 어떤 것을 카드로 만들지 고르게 한다. 고른 것만 이후 세션에서 `notion-task-new`로 카드·브랜치를 딴다(이 브랜치에서는 고치지 않는다).

- [ ] **Step 2: self-review 후 MR**

`self-review`(1줄 요약 포함)를 거쳐 푸시:

```bash
git pull --rebase origin develop
git push -u origin docs/docs-stage2-review -o merge_request.create -o merge_request.target=develop -o merge_request.remove_source_branch -o merge_request.title="docs(docs): 2단계 develop 점검 보고서 추가"
```

Expected: GitLab이 MR 주소를 돌려준다. 지환 님에게 A 담당분 발견을 보라고 알리는 것은 사용자가 한다.
