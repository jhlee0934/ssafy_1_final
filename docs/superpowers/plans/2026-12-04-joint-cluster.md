# 국내·미국 합동 군집(cluster@2) 구현 계획서

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국내·미국 보통주를 주간 104주 잔차로 한 번에 묶고, 의미 검사를 통과한 하위 군집과 그 위 상위 군집을 서비스 DB와 `GET /api/clusters/tree`로 내보낸다(JMC-54).

**Architecture:** 순수 numpy 계산은 새 `pipelines/spark/cluster_tree.py`가 맡는다. 서비스 배치 `cluster.py`(Spark 입출력)와 실험 `model/cluster_eval/joint.py`가 같은 함수를 쓴다. 배치는 `gold/cluster`(시장별 파티션)와 `gold/cluster_meta`(트리 노드)를 쓰고, 적재 후 Django가 묶음(`risk/groups.py`)과 트리 API(`market/tree.py`)로 읽는다.

**Tech Stack:** PySpark, numpy, scipy(hierarchy), pandas, Django REST Framework, PostgreSQL. LLM 검토만 표준 라이브러리 `urllib`로 Anthropic Messages API를 부른다(실험 전용).

**Spec:** `docs/superpowers/specs/2026-12-04-joint-cluster-design.md` (이하 '설계'). 명세서 `docs/spec.md` 0장, 3.5, 4.2, 4.3.

## Global Constraints

- 새 의존성을 넣지 않는다(설계 3장). networkx·scikit-learn·anthropic SDK 모두 쓰지 않는다.
- 데이터는 공식 출처만: 시가총액은 `fundamentals.market_caps`, 환율은 silver `macro_daily`(market=kr)의 `usdkrw`.
- 서비스 문구는 매수·매도 신호나 저평가·고평가 판정을 내지 않는다. 군집 이름·중심 종목은 사실 표시다.
- LLM 키는 `.env`의 `ANTHROPIC_API_KEY`(개발용 팀 키)이고 `model/cluster_eval`의 스크립트에서만 읽는다. 값을 출력·기록하지 않는다. 서비스 배치·Django는 부르지 않는다.
- ID: 하위 `"g-{n}"`, 상위 `"gp-{n}"`, method `"cluster@2"`. 이름은 100자에서 자른다.
- 주석은 이유만, 한글로, 근거가 설계·명세서에 있으면 절 번호를 쓴다(CLAUDE.md '코드 주석').
- 커밋은 `<타입>(<영역>): <한글 요약>`, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Spark 테스트: `MSYS_NO_PATHCONV=1 docker exec -w /opt/project/pipelines/spark jmc-airflow-scheduler-1 pytest <파일> -q` (이하 `SPARK_TEST <파일>`). 컨테이너가 꺼져 있으면 `docker start jmc-postgres-1 jmc-airflow-scheduler-1`.
- Django 테스트: `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile service run --rm --no-deps -T backend python manage.py test <대상>` (이하 `DJANGO_TEST <대상>`).

## 내가 정한 것 (설계와 다른 점, 설계 문서도 Task 1·3에서 함께 고친다)

1. **ADR 판별은 참조표로 한다.** SEC `company_profile.csv`의 `country`가 KT·SK텔레콤에서 비어 있고 `state_inc=M5`도 KT·SKM에 없다. `pipelines/collect/adr_kr.csv`(`us_symbol,kr_symbol`)를 두고 `raw_upload.py --ref`가 함께 올린다(이미 `*.csv`를 올린다).
2. **세부 업종 코드는 silver `instrument`에 `industry_code` 열로 남긴다.** 군집 배치가 원천을 따로 읽지 않게 한다.
3. **`gold/cluster_meta`는 트리 노드 표다.** 설계의 열에 `kind`(parent/industry/theme/sector), `name`, `hub`, `top`을 더해 상위 군집·하위 군집·업종 대체 묶음을 모두 한 행씩 담는다. DB에는 시가총액이 없어서, 트리 API가 정렬할 원화 시가총액 순서를 배치가 `top`에 미리 적는다.
4. **의미 검사 성적은 판정 군집 쪽에서 잰다.** 판정 군집 L은 구성 종목의 50% 이상이 새 실행에서 의미 검사를 통과한 군집의 핵심 소속이면 '살아남음'이다. 잡음 통과율 = 살아남은 잡음 군집 ÷ 잡음 군집, 의미 보존율 = 살아남은 의미 군집 ÷ 의미 군집. 군집 번호가 실행마다 달라도 같은 뜻이 된다.
5. **as_of는 `min(국내 마지막 거래일, 미국 마지막 거래일)` 이하 마지막 금요일이다.** 이미 더 늦은 as_of의 `gold/cluster`가 있으면 실패한다(설계 5.5 '넘어가기'의 위험을 코드로 막는다).

## Review Focus

1. **한 시장 데이터만 늦게 들어온 주**: 미국 일봉이 하루 늦어도 as_of가 두 시장 공통 금요일로 당겨져야 한다 → Task 4 `test_as_of_friday_uses_earlier_market`.
2. **휴장·거래정지로 한 주가 빈 종목**: 다음 주 수익률이 두 주치로 들어가면 안 된다 → Task 2 `test_weekly_returns_skips_gap`.
3. **시가총액을 모르는 종목뿐인 군집**: 비중 0, 대형주 아님, 중심 종목은 상관 최대로 정해져야 한다 → Task 3 `test_pick_hub_without_caps`.
4. **모든 군집이 의미 검사에서 떨어짐**: 빈 결과로 성공하면 적재가 그날 행을 지워 서비스가 지난 군집으로 되돌아간다. 실패해야 한다 → Task 3 `test_build_tree_raises_when_nothing_passes`.
5. **cluster@1에서 처음 넘어가는 달과 같은 날 재실행**: 직전 번호는 `cluster@2`만, as_of보다 이른 파티션에서만 물려받는다 → Task 4 `test_prev_numbers_ignores_cluster1`.

---

### Task 1: silver 세부 업종과 ADR 참조표

**Files:**
- Modify: `pipelines/spark/silver.py` (`instrument`), `pipelines/spark/tests/test_silver.py`
- Create: `pipelines/collect/adr_kr.csv`
- Modify: `docs/superpowers/specs/2026-12-04-joint-cluster-design.md` 5.1 ADR 줄, 6장 세부 업종 줄

**Interfaces:**
- Produces: silver `instrument`의 새 열 `industry_code string`(국내 KSIC `induty_code`, 미국 SEC `sic`, ETF는 null). 참조표 `{RAW}/ref/dt=…/adr_kr.csv`(열 `us_symbol,kr_symbol`).

- [ ] **Step 1: 실패하는 테스트** — `test_silver.py`에 `test_instrument_keeps_industry_code`: 기존 instrument 테스트의 원천(국내 `_universe.csv`에 `induty_code=26110`, 미국 `company_profile.csv`에 `sic=3674`)으로 만든 결과에서 `industry_code`가 각각 `"26110"`, `"3674"`이고 ETF 행은 None.
- [ ] **Step 2:** `SPARK_TEST tests/test_silver.py` → FAIL(`industry_code` 열 없음)
- [ ] **Step 3:** `instrument`의 `stocks` select와 마지막 select에 `industry_code`를 넣고, ETF 행에는 `F.lit(None).cast("string")`. `load_service_db.instrument`가 열을 명시해 고르는지 확인한다(아니면 고른다). `adr_kr.csv`를 만든다:
  ```
  us_symbol,kr_symbol
  KB,105560
  SHG,055550
  WF,316140
  KEP,015760
  KT,030200
  SKM,017670
  PKX,005490
  LPL,034220
  ```
  설계 5.1 ADR 줄을 "참조표 `pipelines/collect/adr_kr.csv`. SEC 소재국 칸은 KT·SK텔레콤에서 비어 있어 쓰지 않는다"로, 6장 세부 업종 줄을 "silver `instrument.industry_code`로 남긴다"로 고친다.
- [ ] **Step 4:** `SPARK_TEST tests/test_silver.py tests/test_load_risk_score.py` → PASS
- [ ] **Step 5: 커밋** — `feat(model): silver 종목에 세부 업종 코드와 국내 ADR 참조표 추가`

### Task 2: 주간 수익률·시장 수익률·잔차 (cluster_tree 1)

**Files:**
- Create: `pipelines/spark/cluster_tree.py`, `pipelines/spark/tests/test_cluster_tree.py`
- Modify: `pipelines/spark/cluster.py`(공용 함수를 옮기고 다시 가져오기), `pipelines/spark/tests/test_cluster.py`(옮긴 함수 테스트를 옮김)

**Interfaces:**
- Produces (`cluster_tree.py`):
  - 상수 `WEEKS = 104`, `MIN_WEEKS = 83`, `LINKAGE = "ward"`, `MIN_COHESION = 0.1`
  - `partial_corr(resid, n) -> np.ndarray`, `cluster_labels(resid, k, n) -> np.ndarray`, `cohesion(resid, labels) -> dict[int, float]`, `inherit_ids(new, prev) -> dict[int, int]`, `adjusted_rand(a, b) -> float` — `cluster.py`에서 그대로 옮긴다(`n`은 필수 인자). `cluster.py`는 `from cluster_tree import partial_corr, cluster_labels, cohesion, inherit_ids, adjusted_rand`로 다시 가져와 JMC-49 `model/cluster_eval/analyze.py`의 `cluster.cluster_labels(E, k, n=w)` 등이 그대로 돈다.
  - `weekly_returns(close: pd.DataFrame) -> pd.DataFrame` — 입력은 주(금요일, 오름차순 105개) × 종목 종가(거래 없는 주 NaN). 출력은 뒤 104주 × 종목 로그수익률. 직전 주 종가가 없으면 NaN. 수익률이 `MIN_WEEKS` 미만인 종목 열은 뺀다.
  - `sqrt_cap_weights(cap: np.ndarray) -> np.ndarray` — √cap 비례, NaN·0 이하는 0, 합 1(모두 0이면 동일가중).
  - `market_return(R: np.ndarray, w: np.ndarray) -> np.ndarray` — R은 종목 × 주(NaN 허용). 주마다 수익률 있는 종목의 비중으로 다시 나눈 가중평균.
  - `residualize(R: np.ndarray, m: np.ndarray) -> np.ndarray` — 종목마다 수익률 있는 주로 OLS, 빈 주 잔차 0.

- [ ] **Step 1: 실패하는 테스트** (`test_cluster_tree.py`)
  ```python
  def test_weekly_returns_skips_gap():
      weeks = pd.date_range("2026-01-02", periods=105, freq="W-FRI")
      c = pd.DataFrame({"A": 100.0, "B": 100.0}, index=weeks)
      c.loc[weeks[50], "A"] = np.nan          # 한 주 거래 없음
      c.loc[weeks[51], "A"] = 110.0
      r = weekly_returns(c)
      assert len(r) == 104 and np.isnan(r.loc[weeks[50], "A"]) and np.isnan(r.loc[weeks[51], "A"])
      assert r["B"].notna().sum() == 104

  def test_weekly_returns_drops_short_history():
      weeks = pd.date_range("2026-01-02", periods=105, freq="W-FRI")
      c = pd.DataFrame({"A": 100.0}, index=weeks); c.iloc[:30, 0] = np.nan
      assert "A" not in weekly_returns(c).columns   # 수익률 74주 < 83

  def test_sqrt_cap_weights():
      w = sqrt_cap_weights(np.array([400.0, 100.0, np.nan, 0.0]))
      assert np.allclose(w, [2/3, 1/3, 0, 0])

  def test_market_return_renormalizes_over_present():
      R = np.array([[0.1, np.nan], [0.0, 0.2]]); w = np.array([0.75, 0.25])
      assert np.allclose(market_return(R, w), [0.075, 0.2])

  def test_residualize_zero_fills_missing():
      m = np.linspace(-0.05, 0.05, 104); R = np.vstack([2 * m + 0.01, m]); R[1, 10] = np.nan
      E = residualize(R, m)
      assert np.allclose(E[0], 0, atol=1e-12) and E[1, 10] == 0.0
  ```
- [ ] **Step 2:** `SPARK_TEST tests/test_cluster_tree.py` → FAIL(`ModuleNotFoundError: cluster_tree`)
- [ ] **Step 3:** 구현. 공용 함수 테스트(`partial_corr`·`cluster_labels`·`cohesion`·`inherit_ids`·`adjusted_rand`)를 `test_cluster_tree.py`로 옮기고 `n`을 명시한다.
- [ ] **Step 4:** `SPARK_TEST tests/test_cluster_tree.py tests/test_cluster.py` → PASS
- [ ] **Step 5: 커밋** — `feat(model): 합동 군집용 주간 수익률·√시가총액 시장 수익률·잔차 함수 추가`

### Task 3: 군집 트리 계산 (cluster_tree 2)

**Files:**
- Modify: `pipelines/spark/cluster_tree.py`, `pipelines/spark/tests/test_cluster_tree.py`
- Modify: 설계 5.5 `gold/cluster_meta` 줄(내가 정한 것 3), 5.7 정답 자료 줄(내가 정한 것 4)

**Interfaces:**
- Consumes: Task 2 함수.
- Produces:
  ```python
  METHOD = "cluster@2"; K = 55; SPLIT_MIN = 20; SPLIT_PER = 40; SPLIT_ROUNDS = 2
  HUB_TOP = 5; K_TOP = 12; MEMBERS_TOP = 20; SECTOR_TOP = 5; NAME_MAX = 100

  @dataclass(frozen=True)
  class MeaningParams:
      l_ind: float = 3.0; c_ind: float = 0.15; c_theme: float = 0.2
      n_big: int = 2; top_big: int = 200; min_weak: float = 0.15

  @dataclass
  class Universe:              # 길이 N 배열들, E의 줄 순서와 같다
      symbol: np.ndarray; market: np.ndarray; name: np.ndarray
      sector: np.ndarray; code3: np.ndarray   # 세부 업종 앞 3자리, 없으면 None
      cap_krw: np.ndarray                     # 모르면 NaN

  @dataclass
  class Tree:
      members: pd.DataFrame   # market, symbol, cluster_id, cluster_name, role(hub/core/weak), parent_id, parent_name
      nodes: pd.DataFrame     # node_id, kind, parent_id, name, hub("kr:005930"|None), cohesion, lift, size_kr, size_us, top
      stats: dict             # 아래 키

  def candidate_labels(E: np.ndarray) -> tuple[np.ndarray, int]          # Ward K + 재분할, (라벨 1.., 재분할 횟수)
  def industry_lift(labels, market, code3) -> dict[int, float]          # 군집 → lift, 판단 불가 NaN
  def big_flags(market, cap_krw, top: int) -> np.ndarray                # 자기 시장 원화 시가총액 상위 top위
  def meaning_kind(coh, lift, n_big, size, p: MeaningParams) -> dict[int, str | None]   # "industry"/"theme"/None
  def attach_weak(E, core: np.ndarray, min_weak: float) -> np.ndarray   # core: 종목별 라벨(0=없음) → 약한 소속 라벨(0=없음)
  def pick_hub(E, idx: np.ndarray, cap_krw: np.ndarray) -> int          # idx 중 중심 종목 위치
  def parent_of(E, core: np.ndarray, k_top: int) -> dict[int, int]      # 하위 라벨 → 상위 라벨
  def finish_tree(E, u: Universe, labels, n_split, p: MeaningParams,
                  prev_child: dict[str, int], prev_parent: dict[str, int]) -> Tree
  def build_tree(E, u, prev_child, prev_parent, p=MeaningParams()) -> Tree   # candidate_labels + finish_tree
  ```
  `prev_*`의 키는 `"{market}:{symbol}"`, 값은 직전 번호. `stats` 키: `n_target, core_kr, core_us, weak_kr, weak_us, n_clusters, n_parents, n_split, n_industry, n_theme, n_dissolved, n_cross, ari, ari_parent, n_common`.

규칙(설계 5.3·5.4를 코드로 옮길 때 정할 것만):
- 재분할: `cohesion < MIN_COHESION`이고 크기 ≥ `SPLIT_MIN`인 군집을 `cluster_labels(sub, max(2, round(size/SPLIT_PER)), n=WEEKS)`로 나눈다. 라운드마다 라벨을 1부터 다시 매긴다.
- lift: 같은 시장 안 쌍만, `code3`가 둘 다 있는 쌍만 센다. 기준 비율은 대상 전체 같은 시장 쌍에서 구한다. 군집의 `code3` 없는 종목이 절반 초과이거나 셀 쌍이 0이면 NaN(→ 테마형 기준만).
- 의미 검사: 크기 ≥ 2만. 업종형(`lift ≥ l_ind and coh ≥ c_ind`)을 먼저 보고, 아니면 테마형(`coh ≥ c_theme and 대형주 수 ≥ n_big`).
- 약한 소속: 원래 상관(유의성 0 처리 전)으로 핵심 종목 평균을 구한다. N×N을 다시 만들지 않고 표준화한 줄의 행렬곱 `Z_rest @ Z_core.T / n`으로 구한다.
- 중심 종목: 핵심 소속 중 `cap_krw` 상위 `HUB_TOP`(NaN 제외) 가운데 다른 핵심 종목과의 평균 상관 최대, 같으면 `symbol` 순. 후보가 없으면 전체 핵심 종목에서 평균 상관 최대.
- 상위: 하위 군집 핵심 종목 쌍의 평균 원래 상관으로 `1 − 평균` 거리, `linkage(method="average")`, `maxclust min(K_TOP, 하위 수)`. 하위 1개면 `{c: 1}`.
- 번호: `inherit_ids`를 하위(핵심 소속)와 상위(핵심 소속을 상위 라벨로 바꾼 것)에 따로 쓴다. ARI도 핵심 소속 공통 종목으로 따로.
- 이름: 하위 `"{최다 업종} · {중심 종목 이름}, {나머지 cap_krw 상위 2개 이름}"`, 상위 `"{업종 1~2개} · {상위 중심 종목 이름}"`. 업종 2위는 1위 수의 절반 이상일 때만 `"·"`로 붙인다. 이름 없으면 코드, 업종 동수는 이름순, `NAME_MAX`에서 자른다. 상위 중심 = 하위 중심 중 `cap_krw` 최대.
- `nodes`: 상위(kind=parent, top=하위 중심 `cap_krw` 순), 하위(kind=industry/theme, top=핵심 소속 `cap_krw` 순 최대 `MEMBERS_TOP`), 업종 대체(kind=sector, node_id=`"{market}-sector-{sector}"`, 군집에 못 든 대상 종목 중 sector 있는 것, top 최대 `SECTOR_TOP`). `top`은 `"kr:005930,us:MU"`. 크기(size_kr/us)는 핵심 + 약한.
- `n_cross`: 핵심 소속이 두 시장 각각 2개 이상인 하위 군집 수.
- 남은 하위 군집이 없으면 `RuntimeError`.

- [ ] **Step 1: 실패하는 테스트** — 합성 잔차로 검증한다. 헬퍼 `_blocks(sizes, rho, n=104, seed=0)`: 블록마다 공통 요인 + 개별 잡음으로 블록 안 상관 ≈ rho인 E를 만든다.
  ```python
  def test_candidate_labels_resplits_loose_cluster(): ...      # 상관 0.6 블록 3개(각 30) + 무상관 60종목 → 재분할 1회 이상, 0.6 블록은 각각 한 라벨
  def test_industry_lift():                                    # 시장 kr 4종목 code3 [A,A,B,B], 라벨 [1,1,2,2] → 기준 2/6, 군집 1 lift 3.0
  def test_industry_lift_nan_when_codes_missing():             # 3종목 중 2종목 code3 None → NaN
  def test_meaning_kind_industry_theme_none():
      p = MeaningParams()
      k = meaning_kind({1: .16, 2: .25, 3: .25, 4: .3}, {1: 3.5, 2: 1.0, 3: 1.0, 4: np.nan},
                       {1: 0, 2: 2, 3: 1, 4: 2}, {1: 5, 2: 5, 3: 5, 4: 1}, p)
      assert k == {1: "industry", 2: "theme", 3: None, 4: None}
  def test_big_flags_rank_within_market():                     # kr cap [5,4,3], us cap [9,1], top=2 → [T,T,F,T,T]
  def test_attach_weak_threshold():                            # 핵심 블록(상관 .6)과 평균 상관 .3인 종목은 붙고 .05인 종목은 0
  def test_pick_hub_prefers_big_then_corr(): ...               # cap 상위 5 밖의 상관 최대 종목은 뽑히지 않는다
  def test_pick_hub_without_caps(): ...                        # cap 모두 NaN → 평균 상관 최대
  def test_parent_of_groups_correlated_children(): ...         # 서로 상관 .4인 하위 2개 + 무관 하위 1개, k_top=2 → 앞 둘이 같은 상위
  def test_build_tree_children_inside_one_parent(): ...        # members의 같은 cluster_id는 parent_id가 하나
  def test_build_tree_inherits_numbers(): ...                  # prev_child로 준 번호를 같은 핵심 종목 군집이 물려받는다
  def test_build_tree_raises_when_nothing_passes():            # 무상관 종목만 → RuntimeError
  def test_build_tree_sector_nodes_for_unclustered(): ...      # 못 든 종목은 kind=sector, node_id "kr-sector-반도체"
  ```
- [ ] **Step 2:** `SPARK_TEST tests/test_cluster_tree.py` → FAIL(이름 없음)
- [ ] **Step 3:** 구현. 설계 5.5·5.7 줄을 '내가 정한 것' 3·4로 고친다.
- [ ] **Step 4:** `SPARK_TEST tests/test_cluster_tree.py` → PASS
- [ ] **Step 5: 커밋** — `feat(model): 의미 검사·약한 소속·중심 종목·상위 군집을 갖춘 군집 트리 계산 추가`

### Task 4: cluster.py 합동 배치

**Files:**
- Modify: `pipelines/spark/cluster.py`, `pipelines/spark/tests/test_cluster.py`

**Interfaces:**
- Consumes: Task 1 `industry_code`·`adr_kr.csv`, Task 2·3 함수.
- Produces:
  - `as_of_friday(last_kr: date, last_us: date) -> date`
  - `weekly_closes(prices: DataFrame, stocks: DataFrame, as_of: date, weeks: int = WEEKS + 1) -> DataFrame` — (symbol, week, close). week는 월~금 주의 금요일 날짜, close는 그 주 `volume > 0 and close > 0`인 마지막 거래일 종가(`max_by`). as_of에서 끝나는 `weeks`개 주만.
  - `members_by_market(members: pd.DataFrame) -> dict[str, pd.DataFrame]` — `{"kr": …, "us": …}`, 한쪽이 비어도 키는 둘 다
  - `prev_numbers(rows: list[Row]) -> tuple[dict[str, int], dict[str, int]]` — 직전 `gold/cluster` 행(market, symbol, cluster_id, parent_id, role, method)에서 `method == "cluster@2"`이고 role이 hub/core인 행만 → (`"kr:005930"` → 하위 번호, → 상위 번호).
  - `CLUSTER_SCHEMA = "market string, symbol string, as_of date, cluster_id string, cluster_name string, method string, role string, parent_id string, parent_name string"`
  - `META_SCHEMA = "as_of date, node_id string, kind string, parent_id string, name string, hub string, cohesion double, lift double, size_kr int, size_us int, top string"`
  - `EVAL_SCHEMA` = `as_of date, prev_as_of string, method string` + Task 3 `stats` 키(정수는 long, ari·ari_parent는 double)
  - 출력 경로: `{GOLD}/cluster/as_of={as_of}/market={kr,us}`, `{GOLD}/cluster_meta/as_of={as_of}`, `{GOLD}/cluster_eval/as_of={as_of}/market=all`

main 흐름:
1. `--market` 인자를 없애고 `--as-of`만 둔다. 두 시장 silver를 읽고 `market_as_of`로 시장별 마지막 날 → `as_of_friday`(`--as-of`가 있으면 그 이하 금요일).
2. 이미 as_of보다 늦은 `gold/cluster` 파티션이 있으면 `RuntimeError`.
3. 시장마다 `weekly_closes` → pandas → `weekly_returns`. 미국은 `adr_kr.csv`의 `us_symbol`을 뺀다.
4. as_of 시가총액: `fundamentals.market_caps(fundamentals.anchors(silver("share_count"), prices, market), prices, inst, [as_of])`의 `cap`. 미국은 as_of 이하 마지막 `usdkrw`를 곱해 원화로.
5. 시장마다 `sqrt_cap_weights` → `market_return` → `residualize`, 두 시장 잔차를 줄로 이어 붙인 E와 `Universe`(code3 = `industry_code[:3]`).
6. `latest_partition(..., before=as_of)`의 두 시장 파티션을 합쳐 `prev_numbers` → `build_tree`.
7. members를 시장대로 나눠 쓰고, nodes·eval을 쓰고, 요약 한 줄을 출력한다.
- 옛 일간 함수(`index_close`, `window_dates`, `stock_returns`, `residuals`, `avg_value`, `name_clusters`, `assign`)와 그 테스트를 지운다. `WINDOW`, `MIN_RETURNS`, `N_CLUSTERS`는 JMC-49 `analyze.py`가 아직 쓰면 "S4-2 실험(일간 설정)이 쓴다" 주석과 함께 남긴다.

- [ ] **Step 1: 실패하는 테스트** (`test_cluster.py`)
  ```python
  def test_as_of_friday_uses_earlier_market():
      assert as_of_friday(date(2026, 12, 4), date(2026, 12, 3)) == date(2026, 11, 27)
      assert as_of_friday(date(2026, 12, 5), date(2026, 12, 4)) == date(2026, 12, 4)
  def test_weekly_closes_takes_last_trading_day(spark): ...   # 목요일 종가 110, 금요일 거래량 0 → 그 주 close 110, week = 금요일
  def test_weekly_closes_window_length(spark): ...            # 200주 데이터, weeks=105 → 주 105개
  def test_members_by_market(): ...                       # Tree.members를 시장대로 나눈 두 프레임, 행 수 합이 같다(설계 6장 '시장별 파티션 나누기')
  def test_prev_numbers_ignores_cluster1():
      rows = [Row(market="kr", symbol="005930", cluster_id="kr-3", parent_id=None, role="core", method="cluster@1"),
              Row(market="kr", symbol="000660", cluster_id="g-7", parent_id="gp-2", role="hub", method="cluster@2"),
              Row(market="us", symbol="MU", cluster_id="g-7", parent_id="gp-2", role="weak", method="cluster@2")]
      assert prev_numbers(rows) == ({"kr:000660": 7}, {"kr:000660": 2})
  ```
- [ ] **Step 2:** `SPARK_TEST tests/test_cluster.py` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** `SPARK_TEST tests/test_cluster.py tests/test_cluster_tree.py` → PASS. 실제 실행: `MSYS_NO_PATHCONV=1 docker exec jmc-airflow-scheduler-1 spark-submit --master spark://spark-master:7077 --conf spark.driver.memory=4g /opt/project/pipelines/spark/cluster.py` → 출력에 `as_of=2026-12-04`(또는 그 뒤 금요일), `n_clusters`, `core_kr/us`, `n_cross`. 시간과 드라이버 메모리를 RESULT 메모로 남긴다. silver가 Task 1 전 것이면 `silver.py --table instrument`를 먼저 돌린다.
- [ ] **Step 5: 커밋** — `feat(model): 군집 배치를 국내·미국 합동 주간 cluster@2로 교체`

### Task 5: 합동 후보

**Files:**
- Modify: `pipelines/spark/cluster_candidates.py`, `pipelines/spark/tests/test_cluster_candidates.py`

**Interfaces:**
- Consumes: Task 4 `gold/cluster`(role 열).
- Produces: `candidates(clusters, scores)` 시그니처 그대로. 핵심 소속(role hub/core)만, 시장 구분 없이 `cluster_id`별 순위. main은 `--market`을 없애고 두 시장 군집·점수를 합쳐 계산한 뒤 시장대로 `cluster_candidate/as_of=…/market=…`에 쓴다.

- [ ] **Step 1: 실패하는 테스트**
  ```python
  def test_candidates_exclude_weak(spark): ...        # role weak 종목은 점수가 가장 낮아도 빠진다
  def test_candidates_rank_across_markets(spark): ... # g-1에 kr 점수 30, us 점수 20 → us가 rank 1, kr가 rank 2
  ```
- [ ] **Step 2:** `SPARK_TEST tests/test_cluster_candidates.py` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** `SPARK_TEST tests/test_cluster_candidates.py` → PASS
- [ ] **Step 5: 커밋** — `feat(model): 군집 후보를 두 시장 합동 핵심 소속 기준으로 수정`

### Task 6: DB 열·트리 노드 표와 적재

**Files:**
- Modify: `backend/market/models.py`, `backend/market/tests.py`
- Create: `backend/market/migrations/0006_cluster_tree.py`
- Modify: `pipelines/spark/load_service_db.py`, `pipelines/spark/tests/test_load_cluster.py`

**Interfaces:**
- Produces:
  - `Cluster`에 `role = CharField(max_length=10, db_default="core")`, `parent_id = CharField(max_length=60, null=True)`, `parent_name = CharField(max_length=100, null=True)`
  - 새 모델 `ClusterMeta`(`db_table="batch_cluster_meta"`): `as_of Date`, `node_id Char(60)`, `kind Char(10)`, `parent_id Char(60) null`, `name Char(100)`, `hub Char(30) null`, `cohesion Float null`, `lift Float null`, `size_kr Int`, `size_us Int`, `top Text`; 유일 `(as_of, node_id)`
  - `CLUSTER_COLS = ["cluster_id", "cluster_name", "method", "role", "parent_id", "parent_name"]`
  - `load_service_db.cluster()`가 같은 트랜잭션에서 `{GOLD}/cluster_meta/as_of={as_of}`를 `batch_cluster_meta`에 그 as_of 행을 지우고 넣는다. 시장마다 불려 두 번 넣지만 결과는 같다(주석으로 남긴다). 메타 파티션이 없으면(cluster@1 날짜) 건너뛴다.

- [ ] **Step 1: 실패하는 테스트** — `test_load_cluster.py`에 `test_cluster_load_writes_role_parent_and_meta`(기존 적재 테스트 방식 그대로, 행 하나의 role·parent_id와 meta 행 수 확인), `test_cluster_load_without_meta_partition`(cluster@1 gold만 있을 때 meta를 건너뛰고 성공). `backend/market/tests.py`에 `ClusterMeta` 유일 제약 테스트.
- [ ] **Step 2:** `SPARK_TEST tests/test_load_cluster.py`, `DJANGO_TEST market` → FAIL
- [ ] **Step 3:** 구현. 마이그레이션은 `python manage.py makemigrations market -n cluster_tree`로 만든다.
- [ ] **Step 4:** 두 명령 → PASS
- [ ] **Step 5: 커밋** — `feat(backend): batch_cluster 소속 열과 군집 트리 노드 표 추가`

### Task 7: 묶음·evaluate의 g- ID·역할·중심 종목

**Files:**
- Modify: `backend/risk/groups.py`, `backend/risk/views.py`, `backend/risk/tests/test_groups.py`, `backend/risk/tests/test_evaluate.py`, `backend/risk/tests/fixtures.py`

**Interfaces:**
- Consumes: Task 6 열.
- Produces:
  - `_cluster_key(market, cluster_id)`: `"g-"`로 시작하면 그대로.
  - `Groups`에 `roles: list[str | None]`(자산 순서, 대체 묶음은 None), `hubs: dict[str, dict | None]`(`{"market","symbol","name"}`), `parents: dict[str, tuple[str | None, str | None]]`
  - evaluate `assets[].role`, `clusters[].hub`, `clusters[].parent_id`, `clusters[].parent_name`. 대체 묶음은 셋 다 None.

- [ ] **Step 1: 실패하는 테스트**
  ```python
  def test_cluster_key_keeps_joint_id(): assert _cluster_key("us", "g-3") == "g-3" and _cluster_key("kr", "7") == "kr-7"
  def test_joint_cluster_groups_two_markets(): ...  # kr 005930·us MU가 같은 g-3 → ids 같음, roles ["hub","weak"]
  def test_evaluate_cluster_hub_and_parent(): ...   # clusters[0] == {..., "hub": {"market":"kr","symbol":"005930","name":"삼성전자"}, "parent_id":"gp-1", "parent_name": ...}
  def test_evaluate_fallback_has_no_role(): ...     # 군집 없는 종목 role None, clusters 항목 hub None
  ```
- [ ] **Step 2:** `DJANGO_TEST risk.tests.test_groups risk.tests.test_evaluate` → FAIL
- [ ] **Step 3:** 구현. 중심 종목은 찾은 군집 ID들로 `role="hub"` 행을 한 번 더 조회한다.
- [ ] **Step 4:** `DJANGO_TEST risk` → PASS(제안·큐레이션 테스트 포함)
- [ ] **Step 5: 커밋** — `feat(backend): 합동 군집 ID와 소속 역할·중심 종목·상위 군집을 묶음에 반영`

### Task 8: 트리 API

**Files:**
- Create: `backend/market/tree.py`, `backend/market/tests_tree.py`(또는 `market/tests.py`에 추가, 기존 방식을 따른다)
- Modify: `backend/market/views.py`, `backend/config/urls.py`

**Interfaces:**
- Consumes: Task 6 `ClusterMeta`, `Cluster`, `Instrument`.
- Produces: `cluster_tree() -> dict | None`(as_of 없으면 None), `GET /api/clusters/tree`(AllowAny, 응답 10분 캐시, 키에 as_of). 응답:
  ```json
  {"as_of": "2026-12-04", "method": "cluster@2",
   "parents": [{"id": "gp-1", "name": "...", "hub": {"market": "kr", "symbol": "005930", "name": "삼성전자"}, "size": 120,
     "children": [{"id": "g-3", "name": "...", "hub": {...}, "size": 40, "cohesion": 0.31, "kind": "industry",
       "markets": {"kr": 12, "us": 28},
       "members": [{"market": "kr", "symbol": "005930", "name": "삼성전자", "role": "hub"}]}]}],
   "fallback": [{"id": "kr-sector-반도체", "market": "kr", "sector": "반도체", "size": 30,
     "top": [{"market": "kr", "symbol": "...", "name": "..."}]}]}
  ```
  상위 size = 하위 size 합. 정렬은 상위·하위·대체 모두 size 내림차순, 같으면 id. members 순서는 `top` 순서, role은 `batch_cluster`에서.

- [ ] **Step 1: 실패하는 테스트**
  ```python
  def test_tree_nests_children_under_parents(): ...   # meta 상위 1·하위 2·sector 1 → parents[0]["children"] 2개, fallback 1개
  def test_tree_members_follow_top_order(): ...       # top "us:MU,kr:005930" → members 순서와 role
  def test_tree_503_without_meta(): ...               # 메타 없음 → 503, {"detail": "배치 결과가 아직 없습니다."}
  def test_tree_is_public(): ...                      # 로그인 없이 200
  ```
- [ ] **Step 2:** `DJANGO_TEST market` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** `DJANGO_TEST market risk` → PASS
- [ ] **Step 5: 커밋** — `feat(backend): 상위·하위 군집 트리 API 추가`

### Task 9: 실험용 합동 주간 패널

**Files:**
- Create: `model/cluster_eval/joint.py`, `model/cluster_eval/test_joint.py`

**Interfaces:**
- Consumes: Task 4 `weekly_closes`, Task 2·3 함수, `fundamentals.market_caps`.
- Produces:
  - `python joint.py export`(spark-submit, 드라이버 4g) → `out/joint_panel.npz`: `weeks`(2016~ 금요일), `symbol`, `market`, `name`, `sector`, `code3`, `adr`(bool), `close`(주 × 종목), `value`(주 × 종목 주간 평균 거래대금, 현지 통화), `points`(매월 첫 거래일 이하 마지막 금요일의 주 위치), `cap`(points × 종목 국내 실제 시가총액, 미국 NaN), `cap_us_real`(마지막 point만 미국 실제 시가총액), `fx`(points별 usdkrw)
  - `universe_at(panel, p: int, us_cap: str = "value") -> tuple[np.ndarray, Universe]` — p번째 시점의 E와 Universe. ADR 제외. `us_cap="value"`면 미국 cap = 창 평균 거래대금(설계 5.7 대용), `"real"`이면 `cap_us_real`(마지막 시점만). 미국 원화 환산은 `fx[p]`.
- [ ] **Step 1: 실패하는 테스트**(`test_joint.py`, 작은 합성 패널)
  ```python
  def test_universe_at_excludes_adr(): ...
  def test_universe_at_us_cap_proxy_is_window_mean_value(): ...
  def test_universe_at_uses_105_weeks_ending_at_point(): ...
  ```
- [ ] **Step 2:** `MSYS_NO_PATHCONV=1 docker exec -w /opt/project/model/cluster_eval jmc-airflow-scheduler-1 pytest test_joint.py -q` → FAIL
- [ ] **Step 3:** 구현 후 `export` 실행.
- [ ] **Step 4:** 테스트 PASS, `universe_at(panel, -1, "real")`로 만든 `build_tree` 결과가 Task 4 서비스 실행(같은 as_of)과 하위 군집 ARI 1.0(설계 5.7 마지막 줄)
- [ ] **Step 5: 커밋** — `feat(model): 합동 군집 실험용 주간 패널 추가`

### Task 10: 의미 검사 맞추기와 LLM 검토

**Files:**
- Create: `model/cluster_eval/calibrate.py`, `model/cluster_eval/llm_review.py`, `model/cluster_eval/test_calibrate.py`
- Create(결과): `model/cluster_eval/labels/llm_{as_of}.csv`

**Interfaces:**
- Consumes: Task 9 `universe_at`, Task 3 `candidate_labels`·`finish_tree`·`MeaningParams`, `labels/meaning_2026-11-27_members.csv`(열 `cluster, symbol, market, name, label, theme`; label은 의미/부분/잡음/미판정이고 판정 군집의 값이 구성 종목마다 되풀이된다).
- Produces:
  - `survival(tree: Tree, labels: pd.DataFrame) -> pd.DataFrame` — 판정 군집마다 `label, n, survived`('내가 정한 것' 4).
  - `score(surv) -> dict` — `noise_pass, meaning_keep, partial_keep`.
  - `python calibrate.py` — 2026-11-27 시점(`us_cap="value"`)에서 `candidate_labels`를 한 번 돌리고 아래 격자를 `finish_tree`로만 돌린다. 격자: `l_ind {2.5, 3, 4}`, `c_ind {0.12, 0.15, 0.2}`, `c_theme {0.18, 0.2, 0.25}`, `n_big {1, 2, 3}`, `top_big {100, 200, 300}`. 고르는 규칙: `noise_pass ≤ 0.05 and meaning_keep ≥ 0.85` 중 `meaning_keep` 최대 → `noise_pass` 최소 → 시작값과 다른 칸 수 최소. 없으면 `max(0, noise_pass − 0.05) + max(0, 0.85 − meaning_keep)` 최소를 고르고 못 넘은 항목을 출력한다. 결과 표를 `out/calibrate.csv`로.
  - `python llm_review.py --as-of YYYY-MM-DD [...]` — 군집마다 구성 종목(핵심 소속 cap 순 최대 30개)의 이름·시장·세부 업종 설명(국내 `sector`, 미국 SEC `sic_desc`)을 보내 JSON `{"theme": bool, "summary": str, "confidence": "상"|"중"|"하"}`를 받아 `labels/llm_{as_of}.csv`(`cluster_id, members_hash, n, theme, summary, confidence, model`)에 쓴다. 모델 `claude-sonnet-5-5`, `max_tokens` 300, 이미 같은 `members_hash`가 있으면 다시 부르지 않는다. `ANTHROPIC_API_KEY`가 없으면 "개발용 팀 키(.env ANTHROPIC_API_KEY)가 없다"를 출력하고 끝낸다.
  - 시점: 2026-11-27, 그리고 2024-03~2026-09 분기 말 달의 마지막 금요일(설계 5.7).

- [ ] **Step 1: 실패하는 테스트**
  ```python
  def test_survival_majority_rule(): ...   # 판정 군집 4종목 중 2종목이 통과 군집 핵심 → survived True(50% 이상), 1종목 → False
  def test_score(): ...                    # 잡음 2개 중 1개 생존 → noise_pass 0.5
  def test_parse_llm_reply_rejects_bad_json(): ...  # 형식이 틀리면 None, 호출 측이 건너뛰고 센다
  ```
- [ ] **Step 2:** `... pytest test_calibrate.py -q` → FAIL
- [ ] **Step 3:** 구현, `calibrate.py` 실행. 사용자가 `.env`에 `ANTHROPIC_API_KEY`를 넣은 뒤 `llm_review.py --as-of 2026-11-27`부터 돌려 사람 판정(의미·잡음)과의 일치율을 본다. 80% 미만이면 LLM 판정은 참고로만 RESULT에 적는다.
- [ ] **Step 4:** 고른 `MeaningParams`를 `cluster_tree.py` 기본값으로 바꾸고 `SPARK_TEST tests/test_cluster_tree.py` → PASS(기본값에 기대는 테스트는 값 대신 `MeaningParams` 필드를 쓰도록 이미 짜여 있어야 한다)
- [ ] **Step 5: 커밋** — `feat(model): 군집 의미 검사 기준값 맞추기와 LLM 의미 검토 추가` (LLM 결과 csv 포함)

### Task 11: 월간 검증과 조정

**선행:** JMC-49(`feature/model-cluster-eval`)가 develop에 병합되고 이 브랜치가 그 위로 rebase돼 있어야 한다(`analyze.run_month`·`service_groups`·`summarize`를 쓴다). 안 됐으면 여기서 멈추고 알린다.

**Files:**
- Modify: `model/cluster_eval/joint.py`, `model/cluster_eval/test_joint.py`, `model/cluster_eval/RESULT.md`

**Interfaces:**
- Consumes: Task 9·10, JMC-49 `analyze.run_month(panel, i, t, t_next, groups_by_cfg, n, ...)`, `analyze.service_groups`.
- Produces: `python joint.py run [--us-cap value|real]` → `out/joint_months.csv`(시점마다 Task 3 `stats` + 아래 지표), `out/joint_summary.md`.
  - 시장별 ARI(하위·상위, 핵심 소속), 시장별 덮는 비율(핵심·약한), 시장마다 원화 시가총액 상위 100 중 의미 군집 비율, 가장 큰 하위(대상 대비)·상위(군집에 든 종목 대비) 비율, `n_cross`, 상위당 하위 수 분포, 삼전·하닉·마이크론 / 엔비디아·브로드컴·AMD 같은 군집 달 수, 이웃 달 중심 종목 변경 비율, 중심 종목의 시장 내 순위 분포, 대상 40% 이상 군집 수
  - 분산 지표: 시장마다 그 시장 종목만으로 `run_month`(묶음 = 합동 군집 ID, 없으면 업종 대체)
- [ ] **Step 1: 실패하는 테스트** — `test_joint.py`에 `test_market_ari_splits_joint_ids`(합동 라벨을 시장별 종목으로 잘라 ARI), `test_top100_share`.
- [ ] **Step 2:** FAIL 확인
- [ ] **Step 3:** 구현, `run` 실행. 설계 5.7 조정 목표 중 못 넘은 것이 있으면 `K`, `SPLIT_*`, `K_TOP`, `MIN_WEAK`, `WEEKS/MIN_WEEKS`, `HUB_TOP` 순으로 바꿔 다시 돈다(바꾼 값과 이유를 RESULT에). 어떤 설정도 못 넘으면 가장 가까운 설정을 쓰고 못 넘은 항목·수치를 남긴다.
- [ ] **Step 4:** 테스트 PASS. 바뀐 상수로 `SPARK_TEST tests/test_cluster_tree.py tests/test_cluster.py` PASS, 서비스 배치(Task 4 Step 4 명령) 재실행.
- [ ] **Step 5: 커밋** — `feat(model): 합동 군집 월간 검증 추가`, `docs(model): 합동 군집 검증 결과 정리`(RESULT 따로)

### Task 12: 명세서

**Files:**
- Modify: `docs/spec.md` 0장 표, 3.5, 4.2, 4.3; 설계 문서(달라진 상수·결정이 있으면)

- [ ] **Step 1:** 설계 5.8대로 고친다. 0장 '편상관 군집' 행: 주간 104주, 시장별 √시가총액 잔차, 합동, 55개 + 재분할 + 의미 검사, 상위 12개(Task 10·11로 바뀐 값이면 그 값). 3.5: 1~6번 교체, 7번에 업종 전환을 하지 않는 결정·의미 우선, 8번에 핵심 소속 기준. 4.2: ID 형식, `batch_cluster` 새 열, `batch_cluster_meta`. 4.3: evaluate 새 필드, `GET /api/clusters/tree` 응답.
- [ ] **Step 2:** `grep -n "kr-7\|{market}-{번호}\|cluster@1" docs/spec.md`로 남은 옛 표기를 확인한다(옛 행 설명으로 남기는 곳만 남김).
- [ ] **Step 3: 커밋** — `docs: 합동 군집 cluster@2를 명세서에 반영`
