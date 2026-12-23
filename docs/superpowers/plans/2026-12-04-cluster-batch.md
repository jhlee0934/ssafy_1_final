# 군집 배치(S4-1, JMC-48) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 매월 시장별 편상관 군집과 군집별 후보 10종목이 서비스 DB `batch_cluster`·`batch_cluster_candidate`에 들어간다.

**Architecture:** `cluster.py`가 Spark로 252거래일 지수 회귀 잔차를 만들고, 드라이버에서 numpy·scipy로 편상관 → 평균 연결 계층 군집 → 번호 물려받기·이름 붙이기를 해서 `gold/cluster`에 쓴다. `cluster_candidates.py`가 군집과 위험 점수로 `gold/cluster_candidate`를 만들고, `load_service_db --table cluster`가 두 표를 한 트랜잭션에 넣는다. `monthly_cluster` DAG와 `bootstrap` 곁가지가 이 셋을 부른다.

**Tech Stack:** PySpark 3.5.4, numpy, scipy(새로 추가), PostgreSQL(psycopg2), Airflow 2.10, Django 마이그레이션

**Spec:** `docs/spec.md` 2.3·2.4·2.5·3.5(군집 1~5·8번, 후보)·4.2, `docs/superpowers/plans/2026-12-04-stage4-cards.md` 약속 1

## Global Constraints

- 군집 ID는 문자열 `"{market}-{번호}"`(예: `"kr-7"`), `method`는 `cluster@1`, `cluster_name`은 비우지 않는다(약속 1, 4.2).
- `batch_cluster`에는 군집 대상(3.5의 1번) 종목만 넣는다. 대체 묶음(3.5의 6번)은 Django 몫이라 이 카드에서 만들지 않는다.
- 군집 수 국내 25, 미국 30. 창 252거래일, 대상은 보통주(`is_etf = false`) 중 거래일 200일 이상. t 검정 자유도 `n − 3`, 유의수준 5%. 거리 `d = √(2(1 − ρ))`, 평균 연결(3.5).
- 지수: 국내 `macro_daily`의 `kospi`(ECOS), 미국 `price_daily`의 `SPY`(3.5의 2번).
- 후보: 군집마다 거래대금 백분위 50 이상, 위험 점수 낮은 순 10개, `rank` 1~10(3.5 후보, 약속 1).
- gold 경로는 `/lake/gold/{table}/as_of=YYYY-MM-DD/market={kr,us}/`(2.3). 적재는 stg 표에 쓰고 드라이버 SQL로 병합하며 30일보다 오래된 `as_of`는 지운다(1, 2.5).
- 주석은 이유만 한글로, 근거가 명세서에 있으면 절 번호를 단다(`CLAUDE.md`).
- `dc` = `docker compose -f infra/docker-compose.yml --env-file .env`

## 내가 정한 것 (명세서에 없거나 모호한 자리)

1. **`as_of`** = `min(그 시장 일봉의 market_as_of, 지수의 마지막 날)`. 로컬 raw에서 ECOS `kospi`가 KIS 일봉보다 하루 늦었다(2026-12-02 없음). 지수 없는 날을 창 끝으로 둘 수 없다.
2. **창과 수익률**: `as_of`까지 지수 날짜 253개 → 수익률 252개. 종목 수익률은 그날과 바로 앞 지수 날짜 둘 다 거래량 > 0일 때만 둔다(사이가 비면 여러 날 수익률이라 뺀다). '거래일 200일 이상'은 이 수익률 일수로 센다.
3. **결측 잔차는 0**으로 채워 상관을 구하고 t 검정의 `n`은 252로 둔다. 대상이 200일 이상이라 차이가 작고, 쌍마다 n을 따로 세면 N² 반복이 된다.
4. **군집 수** = `min(K, 대상 종목 수)`.
5. **번호 물려받기**: 새 군집 × 직전 군집의 겹친 종목 수를 큰 순(같으면 새 번호, 직전 번호 작은 순)으로 훑어 둘 다 아직 안 쓰였으면 짝짓는다. 짝이 없는 새 군집은 이번에 안 쓴 가장 작은 양의 정수. 직전 군집이 없으면 scipy 라벨 그대로.
6. **ARI 기록 위치**: `gold/cluster_eval/as_of={as_of}/market={m}/` 한 행. `train.py`가 `gold/model_eval/market={m}`을 통째로 덮어써서 같은 곳에 두면 지워진다. 명세서 3.5의 8번을 이 경로로 고친다.
7. **이름**: 업종이 있는 구성 종목 중 가장 많은 업종(같으면 업종명 오름차순) + ` · ` + 창 평균 거래대금 상위 3종목 이름(`, `로 잇는다). 업종이 모두 비면 종목 이름만. `batch_cluster.cluster_name`이 `varchar(100)`이라 100자에서 자른다.
8. **후보의 거래대금 백분위**: 위험 점수의 `s_liquidity`(60일 평균 거래대금을 거꾸로 매긴 백분위)를 써서 `s_liquidity <= 50`. 같은 시장·같은 유니버스의 백분위라 새로 계산하지 않는다. `total`이 빈 종목은 뺀다. 같은 점수는 `symbol` 오름차순.
9. **후보가 읽는 위험 점수**: 그 시장 gold `risk_score`의 최신 `as_of`. 군집 `as_of`(지수 때문에 하루 늦을 수 있다)와 같은 날을 요구하지 않는다. 출력 `as_of`는 군집 `as_of`라 `batch_cluster`와 짝이 맞는다.
10. **적재**: 로더 `cluster` 하나가 `batch_cluster`와 `batch_cluster_candidate`를 한 트랜잭션에 넣는다(짝이 어긋난 채로 남지 않게). `LOAD_ORDER`에는 넣지 않고 `--table cluster`로만 부른다(`fundamentals`와 같은 방식).
11. **일정**: `monthly_cluster`는 `"0 10 * * 6#1"`(KST, 매월 첫 토요일). 일·요일을 같이 쓰는 `1-7 * 6`은 cron에서 OR이라 쓰지 않는다. (구현 뒤 변경: 토요일 10:00은 `daily_us`(08:00 시작, 3시간 넘게 걸린다)가 silver를 덮어쓰는 중이라 첫 일요일 `"0 10 * * 0#1"`로 옮겼고, `start_date`는 2026-11-01이다. 아래 Task 6의 토요일 값은 처음 계획이다)
12. **bootstrap**: 명세서 2.5 완료 기준이 bootstrap 뒤 `batch_cluster`를 요구하므로 `risk_score → cluster → cluster_candidates`, `[load_service_db, cluster_candidates] → load_cluster` 곁가지를 더한다(실패해도 `index_es`는 돈다).

## Review Focus

1. **지수가 하루 늦은 날**(ECOS `kospi` 미반영): 창 끝이 지수 마지막 날로 당겨지고 실패하지 않는다 → Task 2 `test_window_ends_at_index_last_day`.
2. **거래정지로 수익률이 빈 날이 있는 종목**: 여러 날 수익률이 하루치로 들어가지 않고, 200일 미만이면 대상에서 빠진다 → Task 2 `test_gap_return_dropped`, `test_eligibility_needs_200_returns`.
3. **대상 종목이 K보다 적은 시장**(테스트 데이터, 상장 초기): `fcluster`가 실패하지 않고 종목 수만큼 군집 → Task 3 `test_k_capped_by_n`.
4. **직전 군집 번호를 물려받을 때 한 번호가 두 군집에 가는 경우**: 번호가 겹치지 않는다 → Task 3 `test_inherit_ids_unique`.
5. **미국 클래스주·긴 영문 이름**: 이름이 100자를 넘어도 적재가 실패하지 않는다 → Task 3 `test_name_truncated_to_100`.

---

### Task 1: `cluster_id`를 문자열로 바꾸는 마이그레이션

**Files:**
- Modify: `backend/market/models.py:107,117`
- Create: `backend/market/migrations/0005_cluster_id_string.py` (`makemigrations`가 만든다)
- Test: `backend/market/tests.py`

**Interfaces:**
- Produces: `batch_cluster.cluster_id`, `batch_cluster_candidate.cluster_id`가 `varchar(60)`. Task 5 SQL이 문자열을 넣는다.

- [ ] **Step 1: 실패하는 테스트** — `BatchContractTests`에 추가

```python
def test_cluster_id_is_string(self):
    i = add_instrument("kr", "005930", "KRW")
    sql("insert into batch_cluster (instrument_id, as_of, cluster_id, cluster_name, method) "
        "values (%s, '2026-12-01', 'kr-7', '반도체 · 삼성전자', 'cluster@1')", [i])
    sql("insert into batch_cluster_candidate (cluster_id, as_of, instrument_id, rank) "
        "values ('kr-7', '2026-12-01', %s, 1)", [i])
    assert sql("select cluster_id from batch_cluster") == [("kr-7",)]
    assert sql("select cluster_id from batch_cluster_candidate") == [("kr-7",)]
```

- [ ] **Step 2: 실패 확인** — `dc --profile service exec -T backend python manage.py test market.tests` → `invalid input syntax for type integer: "kr-7"`
- [ ] **Step 3: 두 모델의 `cluster_id`를 `models.CharField(max_length=60)`로** 바꾸고 `dc --profile service exec -T backend python manage.py makemigrations market --name cluster_id_string`. 두 표가 비어 있어 데이터 변환은 없다(약속 1).
- [ ] **Step 4: 통과 확인** — 같은 명령으로 `market.tests` 통과, `python manage.py makemigrations --check --dry-run`이 `No changes detected`
- [ ] **Step 5: 커밋** — `feat(backend): batch_cluster의 cluster_id를 문자열로 바꾸는 마이그레이션 추가`

---

### Task 2: 군집 입력 — 창, 수익률, 잔차, 평균 거래대금 (Spark)

**Files:**
- Modify: `requirements.txt` (`scipy>=1.14,<1.16` 한 줄. Airflow·Spark 이미지가 이 파일로 깐다)
- Create: `pipelines/spark/cluster.py`
- Test: `pipelines/spark/tests/test_cluster.py`

**Interfaces:**
- Produces (모두 `cluster.py`, S4-2 실험도 가져다 쓴다):
  - 상수 `METHOD = "cluster@1"`, `WINDOW = 252`, `MIN_RETURNS = 200`, `N_CLUSTERS = {"kr": 25, "us": 30}`, `NAME_MAX = 100`
  - `index_close(macro: DataFrame | None, prices: DataFrame, market: str) -> DataFrame` — 열 `date, close`. kr은 `macro`의 `series == "kospi"`의 `value`, us는 `prices`의 `symbol == "SPY"`이고 `volume > 0`.
  - `window_dates(index: DataFrame, as_of: str) -> list[date]` — `as_of` 이하 지수 날짜 마지막 `WINDOW + 1`개(오름차순). 지수 날짜가 그보다 적으면 `ValueError`.
  - `stock_returns(prices: DataFrame, instrument: DataFrame, dates: list[date]) -> DataFrame` — 열 `symbol, date, r`(로그수익률). `is_etf`가 거짓인 종목만, 내린 결정 2의 규칙, 수익률 일수 `>= MIN_RETURNS`인 종목만.
  - `residuals(returns: DataFrame, index: DataFrame, dates: list[date]) -> DataFrame` — 열 `symbol, date, resid`. 종목별 `beta = covar_samp(r, rm) / var_samp(rm)`, `alpha = avg(r) − beta·avg(rm)`(그 종목이 수익률을 가진 날만).
  - `avg_value(prices: DataFrame, dates: list[date]) -> DataFrame` — 열 `symbol, value_avg`(창 날짜 중 `volume > 0`인 행의 `value` 평균).
- 결정 1(`as_of`)은 `main`이 `min(market_as_of(prices), 지수 마지막 날)`로 정해 `window_dates`에 넘긴다(Task 3).

- [ ] **Step 1: 실패하는 테스트** — 날짜는 `date(2025,1,1) + timedelta(days=i)`의 연속 날로 만든다(실제 달력 불필요). `_index(spark, n)`은 `date, close` n행, `LAST_INDEX_DAY`는 그 마지막 날, `AS_OF_PLUS_ONE`은 그 다음 날이다. 종목 일봉은 `test_risk_score.py`의 `PRICE_SCHEMA`에 `is_etf`를 가진 `instrument` 표를 곁들인다

```python
def test_window_ends_at_index_last_day(spark):
    # 지수가 as_of보다 하루 짧으면 지수 마지막 날까지 253개
    idx = _index(spark, n=300)            # date, close
    d = cluster.window_dates(idx, AS_OF_PLUS_ONE)
    assert len(d) == 253 and d[-1] == LAST_INDEX_DAY

def test_window_too_short_raises(spark):
    with pytest.raises(ValueError):
        cluster.window_dates(_index(spark, n=100), AS_OF)

def test_returns_are_log_and_etf_excluded(spark):
    # 종가 100, 110 → r = ln(1.1). ETF 행은 결과에 없다
    ...
    assert r["A"][-1] == pytest.approx(math.log(1.1)) and "E" not in r

def test_gap_return_dropped(spark):
    # 중간 하루 거래량 0이면 그날과 다음 날 수익률이 없다(252 → 250)
    assert len(r["A"]) == 250

def test_eligibility_needs_200_returns(spark):
    # 수익률 199일 종목은 빠지고 200일 종목은 남는다
    assert set(r) == {"B200"}

def test_residual_removes_index(spark):
    # r = 0.001 + 2·rm 이면 잔차가 모두 0(1e-12 안)
    assert max(abs(x) for x in res["A"]) < 1e-12

def test_avg_value_skips_zero_volume(spark):
    # 창 안 value [100, 300], 거래량 0인 날 value 999는 평균에 안 든다
    assert v["A"] == pytest.approx(200.0)
```

- [ ] **Step 2: 실패 확인** — `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_cluster.py -q` → `ModuleNotFoundError: cluster`
- [ ] **Step 3: 구현** — 날짜 목록은 `spark.createDataFrame`으로 `(date, pos)` 표를 만들어 조인하고, 직전 위치는 종목별 `lag(pos)`로 구해 `pos − prev_pos == 1`만 남긴다. 위의 다섯 함수만 둔다(드라이버 쪽은 Task 3). 모듈 docstring은 `risk_score.py`처럼 실행 명령과 출력 경로를 적는다.
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS
- [ ] **Step 5: 이미지에 scipy 깔기** — Airflow·Spark가 함께 쓰는 `jmc-airflow:local`을 `dc build` 뒤 `dc up -d`로 다시 띄우고, `dc exec airflow-scheduler python -c "import scipy; print(scipy.__version__)"`가 버전을 찍는다. 호스트 `.venv`에도 `pip install -r requirements.txt`.
- [ ] **Step 6: 커밋** — `feat(model): 군집 배치의 252거래일 지수 회귀 잔차 추가`

---

### Task 3: 군집 — 편상관, 계층 군집, 번호 물려받기, ARI, 이름, `main`

**Files:**
- Modify: `pipelines/spark/cluster.py`, `pipelines/spark/common.py` (`latest_partition`에 `before` 인자)
- Modify: `pipelines/spark/tests/test_common.py`
- Test: `pipelines/spark/tests/test_cluster.py`

**Interfaces:**
- Consumes: Task 2의 함수와 상수
- Produces:
  - `partial_corr(resid: np.ndarray, n: int = WINDOW) -> np.ndarray` — 행이 종목인 `N × T` 잔차(결측 0)를 받아 `N × N` 상관. `|t| = |ρ|·√(n−3)/√(1−ρ²)`가 `scipy.stats.t.ppf(0.975, n−3)` 미만이면 0(n=252면 `|ρ| < 0.1239`), 분산 0인 줄의 NaN도 0, 대각 1.
  - `cluster_labels(resid: np.ndarray, k: int) -> np.ndarray` — `partial_corr` → `d = √(2(1−ρ))`(음수는 0으로 자른다) → `squareform(checks=False)` → `linkage(method="average")` → `fcluster(criterion="maxclust", t=min(k, N))`. 라벨 1부터.
  - `inherit_ids(new: dict[str, int], prev: dict[str, int]) -> dict[int, int]` — 새 라벨 → 군집 번호(결정 5).
  - `adjusted_rand(a: list, b: list) -> float` — numpy 분할표로 ARI. 표본이 한 군집뿐이라 분모가 0이면 1.0.
  - `name_clusters(members: pd.DataFrame) -> dict[int, str]` — 열 `number, name, sector, value_avg`(결정 7).
  - `common.latest_partition(..., before: str | None = None)` — `before`보다 작은 값만 본다(직전 군집 찾기).
  - gold 출력: `gold/cluster` 열 `market, symbol, as_of(date), cluster_id(str), cluster_name(str), method`, `gold/cluster_eval` 열 `market, as_of, prev_as_of(str|null), ari(double|null), n_common(long), n_members(long), n_clusters(int), method`.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_insignificant_corr_is_zero():
    # a, b, c: 평균 0·분산 1·서로 직교(T=252, 정규 난수를 그람-슈미트). 표본 상관이 정확히 0.10·0.20인 줄을 만든다
    x10 = 0.10 * a + math.sqrt(1 - 0.10**2) * b
    x20 = 0.20 * a + math.sqrt(1 - 0.20**2) * c
    rho = cluster.partial_corr(np.vstack([a, x10, x20]))
    assert rho[0, 1] == 0.0 and rho[0, 2] == pytest.approx(0.20) and np.allclose(np.diag(rho), 1)

def test_zero_variance_row_has_no_nan():
    assert not np.isnan(cluster.partial_corr(np.vstack([a, np.zeros(252)]))).any()

def test_two_blocks_cluster_apart():
    # 공통 요인 f1을 가진 4종목, f2를 가진 4종목 → k=2면 두 묶음이 그대로 갈린다
    lab = cluster.cluster_labels(m, 2)
    assert len(set(lab[:4])) == 1 and len(set(lab[4:])) == 1 and lab[0] != lab[4]

def test_k_capped_by_n():
    assert sorted(cluster.cluster_labels(m3, 25)) == [1, 2, 3]

def test_inherit_ids_follows_overlap():
    prev = {"A": 7, "B": 7, "C": 3, "D": 3}
    new = {"A": 1, "B": 1, "C": 2, "D": 2, "E": 3}
    assert cluster.inherit_ids(new, prev) == {1: 7, 2: 3, 3: 1}

def test_inherit_ids_unique():
    # 새 두 군집이 모두 직전 7번과 가장 많이 겹쳐도 7번은 한 번만 간다
    ids = cluster.inherit_ids({"A": 1, "B": 1, "C": 2}, {"A": 7, "B": 7, "C": 7})
    assert ids == {1: 7, 2: 1}

def test_inherit_ids_without_prev():
    assert cluster.inherit_ids({"A": 2, "B": 1}, {}) == {1: 1, 2: 2}

def test_adjusted_rand_known_values():
    assert cluster.adjusted_rand([0, 0, 1, 1], [1, 1, 0, 0]) == pytest.approx(1.0)
    assert cluster.adjusted_rand([0, 0, 1, 1], [0, 0, 1, 2]) == pytest.approx(0.5714285714)

def test_name_uses_top_sector_and_top3_value():
    # 반도체 3, 전자부품 1 / 거래대금 순 삼성전자 > SK하이닉스 > 한미반도체 > 기타
    assert names[1] == "반도체 · 삼성전자, SK하이닉스, 한미반도체"

def test_name_without_sector():
    assert names[1] == "A사, B사"

def test_name_truncated_to_100():
    assert len(names[1]) == 100
```

`test_common.py`에 `before`를 주면 그보다 작은 `as_of=`만 고르는 테스트를 기존 `latest_partition` 테스트 방식(`tmp_path`에 `_SUCCESS` 파일)으로 더한다.

- [ ] **Step 2: 실패 확인** — `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_cluster.py tests/test_common.py -q` → `AttributeError: module 'cluster' has no attribute 'partial_corr'`
- [ ] **Step 3: 함수 구현.** ARI는 분할표 `n_ij`, 행합 `a_i`, 열합 `b_j`, `C(x,2)`로 `(Σ C(n_ij) − E) / (½(Σ C(a_i)+Σ C(b_j)) − E)`, `E = Σ C(a_i)·Σ C(b_j) / C(n)`. scikit-learn을 이 한 함수 때문에 이미지에 넣지 않는다.
- [ ] **Step 4: `main()` 구현** — `--market`, `--as-of`. 시장마다:
  1. silver `price_daily`·`instrument`(kr은 `macro_daily`도)를 읽고 결정 1로 `as_of`
  2. `window_dates` → `stock_returns` → `residuals`, `avg_value`를 `toPandas()`로 모아 `pivot(index="symbol", columns="date").fillna(0)`
  3. `cluster_labels` → 직전 군집 `latest_partition(spark, f"{GOLD}/cluster", require=f"market={m}", before=as_of)`가 있으면 읽어 `cluster_id`의 번호로 `inherit_ids`, ARI는 공통 종목만으로
  4. `gold/cluster/as_of=…/market=…`, `gold/cluster_eval/as_of=…/market=…`를 overwrite
  5. 로그 한 줄: `cluster market=kr as_of=… members=… clusters=… ari=… min_size=… max_size=…`
  `common`은 `risk_score.main`처럼 main 안에서 가져온다.
- [ ] **Step 5: 통과 확인** — Step 2 명령 PASS, `pytest tests -q` 전체 PASS
- [ ] **Step 6: 커밋** — `feat(model): 편상관 계층 군집과 번호 물려받기·ARI 기록 추가`

---

### Task 4: 군집 후보 `cluster_candidates.py`

**Files:**
- Create: `pipelines/spark/cluster_candidates.py`
- Test: `pipelines/spark/tests/test_cluster_candidates.py`

**Interfaces:**
- Consumes: `gold/cluster`(Task 3 출력 열), `gold/risk_score`(`symbol, total, s_liquidity, insufficient`)
- Produces: `candidates(clusters: DataFrame, scores: DataFrame) -> DataFrame` — 열 `market, symbol, as_of, cluster_id, rank(int)`. `gold/cluster_candidate/as_of={군집 as_of}/market={m}/`. `TOP_N = 10`, `LIQUIDITY_MAX = 50.0`.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_keeps_liquid_lowest_score_top10(spark):
    # 한 군집 12종목: 2종목은 s_liquidity 60(거래대금 하위)이라 빠지고, 나머지 10개가 total 오름차순 rank 1~10
    assert [r.symbol for r in rows] == ["S01", ..., "S10"] and [r.rank for r in rows] == list(range(1, 11))

def test_boundary_liquidity_50_kept(spark):
    assert "EDGE" in syms

def test_null_total_excluded(spark):
    assert "NOSCORE" not in syms

def test_tie_broken_by_symbol(spark):
    assert [r.symbol for r in rows[:2]] == ["A", "B"]

def test_rank_restarts_per_cluster(spark):
    assert {c: min(rk) for c, rk in by_cluster.items()} == {"kr-1": 1, "kr-2": 1}

def test_as_of_is_cluster_as_of(spark):
    # 위험 점수는 하루 뒤 as_of여도 출력은 군집 as_of
    assert {r.as_of for r in rows} == {date(2026, 12, 1)}
```

- [ ] **Step 2: 실패 확인** — `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_cluster_candidates.py -q` → `ModuleNotFoundError`
- [ ] **Step 3: 구현** — `row_number()`를 `Window.partitionBy("cluster_id").orderBy("total", "symbol")`로. `main()`은 `--market`, `--as-of`(군집 as_of. 없으면 그 시장 최신 `gold/cluster`), 위험 점수는 결정 9로 그 시장 최신 `gold/risk_score`. 군집이 없으면 `skipped: no cluster`를 찍고 넘어간다. 로그: `cluster_candidates market=… as_of=… risk_as_of=… clusters=… rows=… short_clusters=…`(10개 미만인 군집 수).
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS
- [ ] **Step 5: 커밋** — `feat(model): 군집별 후보 10종목 배치 추가`

---

### Task 5: 서비스 DB 적재 `--table cluster`

**Files:**
- Modify: `pipelines/spark/load_service_db.py`
- Test: `pipelines/spark/tests/test_load_cluster.py` (`test_load_risk_score.py`처럼 `POSTGRES_HOST`가 없으면 건너뛰고 TEMP 표로 시험)

**Interfaces:**
- Consumes: Task 3·4의 gold 열, `_merge_as_of`(기존)
- Produces:
  - `CLUSTER_COLS = ["cluster_id", "cluster_name", "method"]`
  - `_merge_candidates(cur, stg: str, market: str, as_of: str) -> tuple[int, int]` — 그 시장(`batch_instrument.market`)의 `as_of` 같은 행과 `as_of < as_of − 30일` 행을 지우고 stg를 넣는다. (넣은 행, 지운 행)
  - `cluster(spark, market, full, as_of) -> None` — `LOADERS["cluster"]`. `LOAD_ORDER`에는 넣지 않는다.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_cluster_rows_upsert_and_old_deleted(cur):
    # 40일 전 as_of 행은 지워지고 오늘 행은 문자열 ID로 들어간다
    assert _cluster_rows(cur) == [("A", AS_OF, "kr-7")]

def test_candidates_replace_same_as_of(cur):
    # 같은 as_of를 다시 넣으면 이전 후보(B)는 사라지고 새 후보(A)만 남는다
    assert _candidate_rows(cur) == [("kr-7", AS_OF, "A", 1)]

def test_candidates_other_market_untouched(cur):
    # us 행은 kr 적재가 지우지 않는다
    assert ("us-1", AS_OF, "C", 1) in _candidate_rows(cur)
```

- [ ] **Step 2: 실패 확인** — `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_load_cluster.py -q` → `ImportError: _merge_candidates`
- [ ] **Step 3: 구현** — `cluster()`는 `_gold_as_of(spark, "cluster", market, as_of)`로 날짜를 고르고(없으면 `skipped: no gold`), 같은 `as_of`의 `gold/cluster_candidate`가 없으면 실패한다(짝 없는 군집만 넣지 않는다). `stg_cluster_{m}`, `stg_cluster_candidate_{m}`에 쓰고 한 `pg_connect()` 블록에서 `_merge_as_of(cur, "batch_cluster", …, CLUSTER_COLS, …)`와 `_merge_candidates`를 부른 뒤 두 stg를 지운다. 로그에 staged·upserted·unmatched·deleted를 표마다 남긴다.
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS, `pytest tests -q` 전체 PASS
- [ ] **Step 5: 커밋** — `feat(model): 군집·후보 서비스 DB 적재 추가`

---

### Task 6: `monthly_cluster` DAG와 `bootstrap` 곁가지

**Files:**
- Create: `pipelines/dags/monthly_cluster.py`
- Modify: `pipelines/dags/bootstrap.py`
- Test: `pipelines/dags/tests/test_monthly_cluster.py`, `pipelines/dags/tests/test_bootstrap.py`

**Interfaces:**
- Consumes: `common.DEFAULT_ARGS`, `common.spark_submit`
- Produces: DAG `monthly_cluster` 태스크 `cluster` → `cluster_candidates` → `load_cluster`(`load_service_db.py --table cluster`). 셋 다 `--market` 없이 두 시장.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_monthly_cluster_order(bag):
    dag = bag.dags["monthly_cluster"]
    assert dag.catchup is False and len(dag.tasks) == 3
    assert dag.get_task("cluster_candidates").upstream_task_ids == {"cluster"}
    assert dag.get_task("load_cluster").upstream_task_ids == {"cluster_candidates"}
    assert dag.get_task("load_cluster").bash_command.endswith("load_service_db.py --table cluster")
    assert all(t.retries == 2 for t in dag.tasks)

def test_monthly_cluster_runs_first_saturday(bag):
    tt = bag.dags["monthly_cluster"].timetable
    nxt = tt.next_dagrun_info(last_automated_data_interval=None,
                              restriction=TimeRestriction(pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"), None, False))
    assert nxt.run_after == pendulum.datetime(2026, 12, 5, 10, tz="Asia/Seoul")
```

`TimeRestriction`은 `airflow.timetables.base`에서 가져온다. `test_bootstrap_order`: `cluster`의 상류 `{"risk_score"}`, `cluster_candidates`의 상류 `{"cluster"}`, `load_cluster`의 상류 `{"load_service_db", "cluster_candidates"}`, 태스크 수 15, `index_es`의 상류는 그대로 `{"load_service_db"}`.

- [ ] **Step 2: 실패 확인** — `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q` → `KeyError: 'monthly_cluster'`
- [ ] **Step 3: 구현** — `schedule="0 10 * * 6#1"`, `start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul")`, `tags=["batch"]`. 일·요일 OR 문제를 주석 한 줄로 남긴다(결정 11). 휴장일 확인은 두지 않는다(군집은 그날 거래와 무관하게 silver 최신을 읽는다).
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS. `6#1`이 해석되지 않으면 여기서 `next_dagrun_info`가 실패하므로 그때는 `"0 10 1-7 * *"` + 토요일 확인 ShortCircuit으로 바꾼다.
- [ ] **Step 5: 커밋** — `feat(model): monthly_cluster DAG와 bootstrap 군집 곁가지 추가`

---

### Task 7: 명세서 반영과 실제 데이터로 돌려 보기

**Files:**
- Modify: `docs/spec.md` 2.3(`cluster_eval` 예외 경로), 2.4(`bootstrap` 행, `monthly_cluster`의 `load_service_db --table cluster`), 2.5(`cluster.py`·`load_service_db.py` 행), 3.5의 1·2·4·8번(결정 1~5·6), 3.5 후보(결정 8·9)
- Modify: `docs/superpowers/plans/2026-12-04-stage4-cards.md` 열린 질문 첫 줄에 확인 결과(ECOS 하루 지연, 결정 1)

- [ ] **Step 1: 명세서 고치기** — 위 절에 '내가 정한 것'의 해당 결정을 한두 문장으로 옮긴다. 절 번호 주석이 가리키는 문장과 어긋나지 않는지 `grep -n "명세서 3.5" pipelines/spark/cluster*.py`로 대조한다.
- [ ] **Step 2: 실데이터 실행** — silver가 최신인 상태에서

```
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/cluster.py
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/cluster_candidates.py
dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/load_service_db.py --table cluster
```

기대: `cluster market=kr … clusters=25`, `market=us … clusters=30`(응집도 기준으로 빠진 군집만큼 적다, 2026-12-01은 24·28), `ari=None`(첫 실행). 같은 날을 한 번 더 돌리면 번호를 그날이 아니라 그 앞 날짜 군집에서 물려받으므로 `prev_as_of`와 `ari`가 첫 번째 실행과 같고(2026-12-01은 11-02 대비 국내 0.30, 미국 0.71), 적재 `upserted`가 같고 `deleted=0`이며 행 수가 늘지 않는다.
- [ ] **Step 3: DB 확인**

```sql
select i.market, c.as_of, count(*), count(distinct c.cluster_id), min(length(c.cluster_name)) from batch_cluster c join batch_instrument i on i.id = c.instrument_id group by 1, 2;
select cluster_id, count(*), min(rank), max(rank) from batch_cluster_candidate group by 1 order by 1;
```

기대: 시장별 군집 25·30개 이하(응집도 기준으로 빠진 군집 제외), 이름 길이 최소 1 이상, 후보 `rank` 1~10(10개 미만 군집은 로그의 `short_clusters`와 수가 같다). 군집 크기 분포(한 군집에 대부분이 몰리지 않는지)와 이름 몇 개를 진행 메모에 남긴다. 한 군집에 절반 넘게 몰리면 결정 사항으로 세션 로그에 남기고 S4-2에서 연결 방식을 비교한다.
- [ ] **Step 4: 커밋** — `docs: 군집 배치 결정 사항을 명세서에 반영`(명세서와 분할표만 담는다)
