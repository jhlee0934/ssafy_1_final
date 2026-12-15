# JMC-91 묶음 이름 규칙·3단 묶음 지도 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 묶음 이름의 업종과 종목이 어긋나지 않게 하고, 상위 20개 위에 스타일 묶음 3~4개를 더해 지도가 스타일 → 상위 → 하위 순으로 확대되게 한다.

**Architecture:** 이름·상위·최상위는 모두 Spark 군집 배치(`cluster_tree.finish_tree`)가 만든다. 최상위(스타일) 묶음은 상위 20개를 같은 상관 거리로 Ward 3~4개로 다시 자른 것이고, `batch_cluster_meta`에 `kind = "style"` 행으로 들어가며 상위 행의 `parent_id`가 그 ID를 가리킨다(표 구조는 그대로). Django 트리 API가 `styles`를 더하고, 프론트 지도가 하위 원을 상위·스타일별로 모아 배치한 뒤 배율에 따라 단계를 바꿔 그린다.

**Tech Stack:** Python(numpy·scipy·pandas, PySpark), Django, Vue 3(node --test)

**Spec:** `docs/spec.md` 3.5(군집 5번), 4.2, 4.3 `GET /clusters/tree`, 5.2 `/clusters`. 노션 카드 JMC-91. 이 계획의 '결정' 절이 명세서를 바꾸는 근거다.

## 결정 (2026-12-14 사용자와 정함)

1. **하위(`g-`) 이름**: 형식 `"{업종} · {중심 종목}, {나머지 2개}"`는 둔다. 업종은 핵심 종목의 **원화 시가총액 합이 가장 큰 업종**이다(지금은 종목 수 다수결이라 '산업재'가 자주 이겨, 2026-12-04에 49개 중 16개가 중심 종목 업종과 어긋났다). 중심 종목과 나머지 2개는 **그 업종의 핵심 종목 안에서만** 고른다.
2. **상위(`gp-`) 이름**: 종목명을 넣지 않고 성격으로 짓는다: `"{변동성} {시장} {업종1[/업종2]} {규모}"`(예: `고변동 미국 반도체·전자/IT·소프트웨어 대형주`). 업종 이름에 이미 `·`가 있어 두 업종은 `/`로 잇는다. 이름이 겹치면 다음 업종을 더하고, 그래도 겹치면 번호를 붙인다.
3. **최상위(스타일) 묶음**: 상위 20개를 상관(같은 거리, Ward)으로 3~4개로 자른다(고정 업종표 배정은 2026-12-04에 15·3·2·0개로 쏠렸다). 이름은 스타일 4종(성장·기술 / 경기 민감 / 경기 방어 / 금리 민감) 중 그 묶음이 전체보다 많이 가진 것(시가총액 가중 비율의 lift)으로 짓고, 묶음마다 다른 스타일을 준다. 개수(3 또는 4)는 Task 4에서 실제 결과를 보고 정한다. 베타(시장 민감도)는 넣지 않고 시작한다: 업종 lift와 변동성으로 이름이 안 맞으면 Task 4에서 다시 정한다.
4. **미국 종목 이름**: 영문 짧은 이름을 유지하고 ADR 꼬리(`Sponsored ADR …`)와 중간 법인 꼬리(`, S.A.`)를 더 뗀다(카드에 적힌 '이전 결정'을 이렇게 다시 정함).
5. **지도**: 이 카드에서 한다. 처음 화면은 스타일 3~4개, 확대하면 상위 20개, 더 확대하면 하위 49개와 종목이 보인다. 스타일·상위 영역을 누르면 그 영역으로 확대한다.
6. '가치주·고성장·배당'은 쓰지 않는다: 배당 데이터가 없고, 가치·성장은 '저평가·고평가' 판정 문구 규칙에 걸린다.

## Global Constraints

- 명세서 3.5의 기존 값(`K = 55`, `K_TOP = 20`, `HUB_TOP = 5`, 의미 검사 기준값)은 바꾸지 않는다. 군집 소속·번호는 이번 작업으로 바뀌면 안 된다.
- 이름은 `NAME_MAX = 100`자에서 자르고 비우지 않는다(명세서 4.2). `batch_cluster_meta.kind`는 `varchar(10)`이다(`"style"` 가능).
- 서비스 문구는 매수·매도 신호나 '저평가·고평가' 판정을 내지 않는다(CLAUDE.md). 스타일 이름 어휘는 `성장·기술`, `경기 민감`, `경기 방어`, `금리 민감`만 쓴다.
- 코드 주석은 한글, 이유만, 근거가 명세서면 절 번호(CLAUDE.md '코드 주석').
- 프론트 작업에는 interfaces 스킬을 쓰고 `/afk`·`/teardown`은 쓰지 않는다. 움직임은 `prefers-reduced-motion`을 따른다(명세서 5.5).
- 커밋: `<타입>(<영역>): <요약>`, 한 커밋 한 가지 일, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. 브랜치 `fix/model-cluster-names`(develop에서 딴다).
- 명령 줄임: `dc` = `docker compose -f infra/docker-compose.yml --env-file .env`. Spark 테스트는 `dc --profile batch up -d` 뒤 `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/<파일> -q`. 백엔드는 `dc exec backend python manage.py test market`, 프론트는 `dc exec frontend npm test`.

## Review Focus

1. **같은 `as_of` 재실행**: 2026-12-04를 다시 돌려도 종목별 `cluster_id`·`parent_id`가 바뀌지 않아야 한다(사용자 화면 주소 `?c=g-…`와 큐레이션 후보가 그대로). → Task 7 Step 3의 SQL 비교.
2. **업종·시가총액이 빈 군집**: 핵심 종목이 모두 업종 없음이거나 시가총액 모름이어도 이름이 비지 않고 중심 종목이 정해진다. → Task 1 `test_child_name_without_sectors`, Task 2 `test_parent_label_never_empty`.
3. **겹침 해소 뒤 길이**: 번호를 붙인 상위 이름도 100자를 넘지 않는다. → Task 2 `test_unique_names_adds_sector_then_number`.
4. **스타일 행이 없는 트리**: 시뮬레이션이 고정한 과거 날짜나 이전 배치처럼 `style` 행이 없는 `as_of`에서도 API와 지도가 깨지지 않는다(`styles: []`, 지도는 상위·하위 두 단계). → Task 5 `test_tree_without_styles`, Task 6 `clusterMap without styles`.
5. **주소로 고른 묶음**: `/clusters?c=g-12`로 들어오면 스타일 단계가 아니라 그 하위 묶음이 열린 채로 보인다. → Task 6 `openPath returns the style and parent of the selected cluster`.

---

### Task 1: 하위 이름 — 시가총액 합 1위 업종과 그 업종 안의 종목

**Files:**
- Modify: `pipelines/spark/cluster_tree.py` (`_SECURITY`·`_LEGAL`, `_top_sectors` → `cap_sectors`, `finish_tree`의 하위 이름·중심 종목)
- Modify: `docs/spec.md` 3.5의 5번(중심 종목·하위 이름 문장)
- Test: `pipelines/spark/tests/test_cluster_tree.py`

**Interfaces:**
- Produces: `cap_sectors(sectors: list, caps: list[float]) -> list[str]` — 업종별 원화 시가총액 합 내림차순 [1위, 2위(1위 합의 절반 이상일 때만)]. 업종 `None` 제외, 시가총액 NaN은 0으로 더한다. 모든 시가총액이 0이면 종목 수로 센다. 같으면 이름순. Task 2·3이 쓴다.
- `pick_hub(E, idx, cap_krw, symbol, cand_idx: np.ndarray | None = None) -> int` — 후보(시가총액 상위 5)는 `cand_idx`(없으면 `idx`)에서 뽑고, 평균 상관은 지금처럼 `idx`(군집 전체 핵심 종목)와 잰다. `finish_tree`가 1위 업종 핵심 종목을 `cand_idx`로 넘긴다(그 업종 종목이 없으면 `None`).

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_cap_sectors_by_cap_sum_not_count():
    # 산업재 5종목(합 5)보다 금융 2종목(합 30)이 앞, 산업재는 30의 절반 미만이라 빠진다
    assert cluster_tree.cap_sectors(["산업재"] * 5 + ["금융"] * 2, [1.0] * 5 + [10.0, 20.0]) == ["금융"]

def test_cap_sectors_second_when_half_and_count_fallback():
    assert cluster_tree.cap_sectors(["A", "A", "B"], [10.0, 0.0, 6.0]) == ["A", "B"]
    assert cluster_tree.cap_sectors(["A", "B", "B", None], [np.nan] * 4) == ["B"]  # 시가총액 모르면 종목 수

def test_child_name_uses_cap_weighted_sector(monkeypatch):
    # 큰 금융 3종목 + 작은 산업재 다수인 한 블록: 이름·중심 종목·나머지 2개가 모두 금융
    ...
    assert name.startswith("금융 · ")
    assert set(named_symbols) <= set(finance_symbols) and hub_symbol in finance_symbols

def test_child_name_without_sectors(monkeypatch):
    # 핵심 종목의 업종이 모두 None이면 종목 이름만, 중심 종목은 전체 핵심 종목에서
    assert name and " · " not in name

def test_short_name_strips_adr_tail():
    assert cluster_tree.short_name("Banco Santander, S.A. Sponsored ADR (Spain)") == "Banco Santander"
```

블록은 기존 `_block`·`_universe` 도우미로 만든다(`test_build_tree_children_inside_one_parent` 참고). 기존 `test_build_tree_children_inside_one_parent`는 블록 업종이 하나라 기대값이 그대로여야 한다.

- [ ] **Step 2: 실패 확인** — `... pytest tests/test_cluster_tree.py -q -k "cap_sectors or child_name or adr"` → `AttributeError: ... 'cap_sectors'` 등 FAIL

- [ ] **Step 3: 구현** — `cap_sectors`를 더하고 `_top_sectors`를 지운다. `finish_tree`의 하위 루프에서 `sec = cap_sectors(...)[:1]`, `pool = [i for i in idx if u.sector[i] in sec]`로 `pick_hub(E, idx, …, cand_idx=np.array(pool) if pool else None)`과 `by_cap(pool or idx)`의 나머지 2개를 고른다. `_SECURITY`에 `Sponsored ADR.*|ADR.*` 꼬리를 더한다. 주석에 "2026-12-04에 하위 49개 중 16개가 중심 종목 업종과 어긋났다"를 근거로 남긴다.

- [ ] **Step 4: 통과 확인** — `... pytest tests/test_cluster_tree.py -q` → 전부 PASS

- [ ] **Step 5: 명세서 3.5의 5번** — 중심 종목을 "1위 업종(원화 시가총액 합) 핵심 종목 중 시가총액 상위 5개 가운데 군집 전체 핵심 종목과 평균 상관이 가장 높은 종목"으로, 하위 이름의 업종·나머지 2개도 같은 업종 안으로 고친다.

- [ ] **Step 6: 커밋** — `fix(model): 하위 묶음 이름의 업종과 대표 종목을 맞춤 수정`

### Task 2: 상위 이름 — 변동성·시장·업종·규모로 짓기

**Files:**
- Modify: `pipelines/spark/cluster_tree.py` (`Universe.vol`, `annual_vol`, `parent_label`, `unique_names`, `finish_tree`의 상위 이름)
- Modify: `pipelines/spark/cluster.py` (`cluster_at`에서 `vol`을 채움)
- Modify: `docs/spec.md` 3.5의 5번(상위 이름 문장)
- Test: `pipelines/spark/tests/test_cluster_tree.py`

**Interfaces:**
- Consumes: `cap_sectors` (Task 1), `big_flags` (기존)
- Produces:
  - `Universe.vol: np.ndarray | None = None` — 104주 주간 로그수익률 표준편차(ddof=1) × √52, E의 줄 순서. 없으면 변동성 말을 빼고 이름을 짓는다(`model/cluster_eval`의 기존 `Universe(...)` 호출이 그대로 돈다).
  - `annual_vol(close: pd.DataFrame, cols: pd.Index) -> np.ndarray` — `weekly_returns(close)`의 `cols` 열 변동성. `cluster.py`가 시장마다 `market_residuals`와 같은 `close`로 부른다.
  - `parent_label(idx: np.ndarray, u: Universe, big: np.ndarray, vol_cut: tuple[float, float] | None, n_sectors: int = 2) -> str`
  - `unique_names(names: dict[int, str], fuller: dict[int, str], order: list[int]) -> dict[int, str]`
  - 상수: `VOL_Q = (1/3, 2/3)`, `ONE_MARKET = 0.8`, `BIG_SHARE = 0.5`, `SMALL_SHARE = 0.1`

`parent_label` 규칙(`idx`는 상위에 든 핵심 종목):
- 변동성: `idx`의 `vol` 중앙값이 `vol_cut[1]` 초과면 `고변동`, `vol_cut[0]` 미만이면 `저변동`, 아니면 없음. `vol_cut`은 대상 전체 `vol`의 `VOL_Q` 분위.
- 시장: 국내 비율 ≥ `ONE_MARKET`이면 `국내`, 미국이 그러면 `미국`, 아니면 없음.
- 업종: `cap_sectors(...)`의 앞 `n_sectors`개를 `/`로 잇는다(업종 이름에 `·`가 있다).
- 규모: `big` 비율 ≥ `BIG_SHARE`면 `대형주`, ≤ `SMALL_SHARE`면 `중소형주`, 아니면 없음.
- 빈 말은 빼고 공백으로 잇는다. 업종이 없어 다 비면 `여러 업종`. `NAME_MAX`에서 자른다.

`unique_names`: 같은 이름끼리 `fuller`(업종을 하나 더 넣은 이름, `cap_sectors`의 2위 조건을 풀고 3번째까지)로 바꾸고, 그래도 같으면 `order` 순서대로 ` 1`, ` 2`를 붙인다. 붙인 뒤에도 `NAME_MAX` 이하(앞부분을 잘라 자리를 만든다).

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_annual_vol_weekly_std_times_sqrt52(): ...  # 알려진 수익률로 값 비교

def test_parent_label_words():
    # 전부 국내·대형·고변동·반도체 → 네 말이 다 붙는다
    assert cluster_tree.parent_label(idx, u, big, (0.2, 0.4)) == "고변동 국내 반도체 대형주"

def test_parent_label_mixed_market_two_sectors():
    assert cluster_tree.parent_label(idx, u, big, (0.2, 0.4)) == "반도체·전자/IT·소프트웨어"

def test_parent_label_never_empty():
    # 업종 None, 시장 반반, 규모 중간, vol 없음
    assert cluster_tree.parent_label(idx, u_no_vol, big, None) == "여러 업종"

def test_unique_names_adds_sector_then_number():
    out = cluster_tree.unique_names({1: "금융", 2: "금융", 3: "x" * 100}, {1: "금융/산업재", 2: "금융/산업재", 3: "x" * 100},
                                    [1, 2, 3])
    assert out[1] == "금융/산업재 1" and out[2] == "금융/산업재 2" and len(out[3]) <= cluster_tree.NAME_MAX

def test_build_tree_parent_name_has_no_stock_name(monkeypatch):
    # 기존 _two_blocks_and_noise 트리: 상위 이름에 중심 종목 이름이 없다
    assert not any(n in pn for pn in m.parent_name for n in m_names)
```

- [ ] **Step 2: 실패 확인** — `... -k "annual_vol or parent_label or unique_names or no_stock_name"` → FAIL

- [ ] **Step 3: 구현** — 위 Interfaces대로. `finish_tree`에서 `vol_cut = tuple(np.nanquantile(u.vol, VOL_Q)) if u.vol is not None else None`, 상위마다 `parent_label`과 `n_sectors=3`짜리 `fuller`를 만들고 `unique_names(..., order=sorted(parent_name, key=parent_no.get))`로 겹침을 푼다. 상위 중심 종목(`parent_hub`, 노드 `hub`)은 지금 규칙대로 남긴다(API `hub`가 쓴다). `cluster.py`의 `meta`에 `vol`을 넣고 `Universe(..., vol=...)`로 넘긴다. 분위 기준값에 "대상 전체와 비교해야 묶음끼리만 줄 세울 때 모든 묶음이 고·저로 갈리는 것을 막는다"를 주석으로 남긴다.

- [ ] **Step 4: 통과 확인** — `... pytest tests/test_cluster_tree.py tests/test_cluster.py -q` → PASS

- [ ] **Step 5: 명세서 3.5의 5번** — 상위 이름 규칙(결정 2)과 기준값(`VOL_Q`, 0.8, 0.5, 0.1)을 적는다. 0장 '편상관 군집' 행에 "상위 이름은 변동성·시장·업종·규모"를 더한다.

- [ ] **Step 6: 커밋** — `fix(model): 상위 묶음 이름을 변동성·시장·업종·규모로 짓도록 수정`

### Task 3: 최상위(스타일) 묶음

**Files:**
- Modify: `pipelines/spark/cluster_tree.py` (`K_STYLE`, `STYLE_OF`, `STYLE_NAMES`, `style_names`, `finish_tree`의 스타일 노드)
- Modify: `docs/spec.md` 3.5의 5번(최상위 묶음 문단), 0장 '편상관 군집' 행
- Test: `pipelines/spark/tests/test_cluster_tree.py`

**Interfaces:**
- Consumes: `parent_of(E, core, k)` (기존, 라벨 배열을 상위 라벨로 바꿔 넣으면 상위 → 스타일이 나온다), `cap_sectors`
- Produces:
  - `K_STYLE = 4` (Task 4에서 3 또는 4로 확정)
  - `STYLE_OF: dict[str, str]` — `반도체·전자`, `IT·소프트웨어` → `growth`; `필수소비재`, `헬스케어`, `통신·미디어` → `defensive`; `부동산`, `유틸리티` → `rate`; `산업재`, `소재·화학`, `에너지`, `금융`, `경기소비재`, `자동차·운송장비`, `건설`, `운송` → `cyclical`. 없는 업종·None은 어느 스타일에도 넣지 않는다.
  - `STYLE_NAMES = {"growth": "성장·기술", "cyclical": "경기 민감", "defensive": "경기 방어", "rate": "금리 민감"}`
  - `style_names(groups: dict[int, np.ndarray], u: Universe, vol_cut: tuple[float, float] | None) -> dict[int, str]` — 키는 스타일 라벨, 값의 배열은 그 스타일 핵심 종목 위치.
  - 노드: `kind = "style"`, `node_id = "gs-{n}"`(크기 내림차순 1부터, 물려받지 않는다: 화면 표시용이고 다른 계산이 ID를 쓰지 않는다), `parent_id = None`, `hub` = 그 스타일 상위 중심 종목 중 시가총액 1위, `top` = 상위 중심 종목들(시가총액 순), `cohesion`·`lift`·`links`·`near` 없음. 상위 노드의 `parent_id`는 그 `gs-` ID다. `members`(소속표)는 바꾸지 않는다.

`style_names` 규칙: 스타일마다 스타일 4종의 원화 시가총액 비율 ÷ 핵심 종목 전체에서의 비율(lift)을 구하고, (lift가 가장 큰 쌍부터) 스타일과 스타일 이름을 하나씩 짝짓는다(같은 이름이 두 번 나오지 않는다). 이름은 `"{변동성} {스타일 이름}"`이고 변동성 말은 Task 2와 같은 `vol_cut`으로 정한다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_style_names_distinct_by_lift():
    # 스타일 1은 반도체 위주, 2는 금융 위주, 3은 헬스케어 위주
    assert cluster_tree.style_names(groups, u, None) == {1: "성장·기술", 2: "경기 민감", 3: "경기 방어"}

def test_style_names_never_repeat_when_two_groups_prefer_same():
    out = cluster_tree.style_names(groups_both_semis, u, None)
    assert len(set(out.values())) == len(out)

def test_build_tree_style_nodes(monkeypatch):
    t = ...  # 기존 _two_blocks_and_noise
    styles = t.nodes[t.nodes.kind == "style"]
    parents = t.nodes[t.nodes.kind == "parent"]
    assert 1 <= len(styles) <= cluster_tree.K_STYLE and styles.node_id.str.startswith("gs-").all()
    assert parents.parent_id.isin(styles.node_id).all()
    assert "style" not in set(t.members.columns) and not t.members.parent_id.str.startswith("gs-").any()
```

- [ ] **Step 2: 실패 확인** — `... -k "style"` → FAIL

- [ ] **Step 3: 구현** — `finish_tree`에서 상위를 만든 뒤 `core_parent = np.where(core > 0, [parent.get(int(c), 0) for c in core], 0)`로 `style = parent_of(E, core_parent, K_STYLE)`(상위 라벨 → 스타일 라벨)를 구하고, 위 규칙대로 노드를 더한다. 주석에 결정 3의 근거(고정 업종표 15·3·2·0개 쏠림)를 남긴다.

- [ ] **Step 4: 통과 확인** — `... pytest tests/test_cluster_tree.py tests/test_cluster.py -q` → PASS

- [ ] **Step 5: 명세서 3.5의 5번** — 최상위 묶음 문단(결정 3, `STYLE_OF` 표, ID·노드 규칙)을 상위 군집 문장 뒤에 더한다.

- [ ] **Step 6: 커밋** — `feat(model): 상위 묶음을 스타일 묶음 3~4개로 다시 묶는 최상위 노드 추가`

### Task 4: 실제 데이터로 이름 확인 (사용자 확인 관문)

**Files:** 없음(확인만). 결과는 노션 카드 진행 메모에 남긴다.

- [ ] **Step 1: 시험 실행** — `dc --profile batch up -d` 뒤
  `dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --conf spark.driver.memory=4g /opt/project/pipelines/spark/cluster.py --as-of 2026-12-04 --dry-run /tmp/cn`
  → `/tmp/cn/nodes.csv`·`members.csv`가 생긴다(gold에 쓰지 않는다).

- [ ] **Step 2: 이름 출력** — `dc exec airflow-scheduler python -c "import pandas as pd; n=pd.read_csv('/tmp/cn/nodes.csv'); print(n[n.kind.isin(['style','parent'])].sort_values(['kind','parent_id'])[['node_id','parent_id','name','size_kr','size_us']].to_string())"` 과 하위 49개 이름(`kind`가 `industry`·`theme`).

- [ ] **Step 3: 사용자에게 보여 주고 정한다** — 스타일 이름이 내용과 맞는지, `K_STYLE`을 3으로 할지 4로 할지, 상위 이름의 기준값(`VOL_Q`, 규모 비율)을 바꿀지. 바꾸면 Task 2·3의 상수와 그 테스트를 고치고 Step 1~2를 다시 돈다. 확정 값을 명세서 3.5와 커밋 `fix(model): 스타일 묶음 수와 이름 기준값 확정 수정`에 남긴다(바뀐 것이 없으면 커밋하지 않는다).

### Task 5: 트리 API에 스타일 더하기

**Files:**
- Modify: `backend/market/tree.py` (`_build`)
- Modify: `backend/market/models.py` (`ClusterMeta.kind` 주석에 `style`. 마이그레이션 없음)
- Modify: `docs/spec.md` 4.2 `batch_cluster_meta` 행(kind에 `style`), 4.3 `GET /clusters/tree` 응답 예와 설명
- Test: `backend/market/test_tree.py`

**Interfaces:**
- Consumes: Task 3의 `kind = "style"` 노드와 상위 노드의 `parent_id`
- Produces (Task 6이 쓴다): 응답에 `"styles": [{"id": "gs-1", "name": "고변동 성장·기술", "size": 400, "parents": ["gp-3", "gp-1"]}]`(크기 내림차순, 같으면 id, `parents`도 크기 순), 상위마다 `"style": "gs-1"`(없으면 `null`). `parents` 목록과 기존 필드는 그대로 둔다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_tree_groups_parents_under_styles(self):
    ClusterMeta.objects.create(as_of=..., node_id="gs-1", kind="style", name="고변동 성장·기술", size_kr=1, size_us=0, top="kr:A")
    # 기존 gp-1 행의 parent_id="gs-1"
    t = self.tree()
    assert t["styles"] == [{"id": "gs-1", "name": "고변동 성장·기술", "size": ..., "parents": ["gp-1"]}]
    assert t["parents"][0]["style"] == "gs-1"

def test_tree_without_styles(self):
    t = self.tree()
    assert t["styles"] == [] and t["parents"][0]["style"] is None
```

- [ ] **Step 2: 실패 확인** — `dc exec backend python manage.py test market.test_tree` → FAIL(`KeyError: 'styles'`)
- [ ] **Step 3: 구현** — `_build`에서 `kind == "style"` 노드를 모아 위 모양으로 만든다. 스타일 `size`는 소속 상위 `size`의 합이다.
- [ ] **Step 4: 통과 확인** — `dc exec backend python manage.py test market` → PASS
- [ ] **Step 5: 명세서 4.2·4.3 수정**
- [ ] **Step 6: 커밋** — `feat(backend): 군집 트리 응답에 스타일 묶음 추가`

### Task 6: 지도 3단 확대

interfaces 스킬(better-motion·better-layout)을 이 작업에 쓴다.

**Files:**
- Modify: `frontend/src/clusters.js` (`clusterMap`, 새 `regionLevel`)
- Modify: `frontend/src/components/clusters/ClusterZoomMap.vue` (단계별 그리기·영역 누르면 확대)
- Modify: `frontend/src/views/ClusterView.vue` (고르기 상자 `optgroup` 이름을 `스타일 › 상위`로)
- Modify: `frontend/src/copy.js` (`CLUSTER_ZOOM_HINT`에 단계 안내)
- Modify: `docs/spec.md` 5.2 `/clusters` 행
- Test: `frontend/src/clusters.test.js`

**Interfaces:**
- Consumes: Task 5의 `tree.styles`, `parent.style`
- Produces:
  - `clusterMap(tree)` → 지금 반환값에 `styles: [{id, name, x, y, r, parents: [id]}]`, `parents: [{id, name, style, x, y, r, children: [id]}]`를 더하고 `clusters`의 각 원에 `parent`·`style`을 더한다. `tree.styles`가 비면 `styles: []`이고 상위들을 한 무리로 놓는다.
  - `mapLevel(k: number, fitK: number) -> 'style' | 'parent' | 'child'` — 배율로 정하는 지도 단계.
  - `openPath(map, selectedId: string | null) -> {style: string | null, parent: string} | null` — 고른 하위 묶음의 스타일·상위. 지도는 이 둘을 단계와 상관없이 연다.
  - 상수: `STYLE_ZOOM = 1.8`, `PARENT_ZOOM = 4`(`k / fitK`가 이 값 미만이면 그 단계. 브라우저에서 보고 맞춘다).

배치: 하위 원을 상위마다 기존 `placeClusters`로 놓고(하위끼리 `near` 상관), 상위를 감싸는 원 반지름 = 하위 원 바깥 끝의 최대 거리 + 여백. 상위끼리 상관은 소속 하위 쌍 `near`의 최대값으로 하여 스타일마다 같은 방식으로 놓고, 스타일끼리도 같다. 마지막에 좌표를 더해 절대 좌표로 만든다. 같은 입력이면 같은 자리다(지금 규칙).

그리기: 스타일 단계에서는 스타일 영역과 이름만(안의 하위 원은 흐리게 또는 숨김), 상위 단계에서는 상위 영역과 이름, 하위 단계는 지금 그림. 내 종목이 든 영역은 지금 내 묶음처럼 빛나는 테두리. 닫힌 영역을 누르면 `go(clusterView(영역))`로 그 영역에 맞춰 확대한다. 고른 하위 묶음(`selected`)의 스타일·상위는 배율과 상관없이 열린다.

- [ ] **Step 1: 실패하는 테스트 작성**

```js
test('clusterMap groups children inside their parent and parents inside their style', () => {
  const map = clusterMap(styledTree)  // 스타일 2, 상위 3, 하위 6
  // 하위 원은 자기 상위 원 안, 상위 원은 자기 스타일 원 안, 다른 상위 원끼리는 겹치지 않는다
})
test('clusterMap without styles', () => {
  const map = clusterMap({ ...styledTree, styles: [] })
  assert.deepEqual(map.styles, []); assert.equal(map.parents.length, 3)
})
test('mapLevel steps from style to parent to child as you zoom in', () => {
  assert.equal(mapLevel(1, 1), 'style'); assert.equal(mapLevel(2, 1), 'parent'); assert.equal(mapLevel(5, 1), 'child')
})
test('openPath returns the style and parent of the selected cluster', () => {
  assert.deepEqual(openPath(clusterMap(styledTree), 'g-4'), { style: 'gs-2', parent: 'gp-3' })
  assert.equal(openPath(clusterMap(styledTree), 'g-unknown'), null)
})
```

기존 `clusterMap` 테스트(가장 큰 원이 가운데, 비슷한 원끼리 가까이, 간격)는 상위 하나짜리 트리라 그대로 통과해야 한다.

- [ ] **Step 2: 실패 확인** — `dc exec frontend npm test` → 새 테스트 FAIL
- [ ] **Step 3: `clusters.js` 구현** → `npm test` PASS
- [ ] **Step 4: `ClusterZoomMap.vue`·`ClusterView.vue`·`copy.js` 구현**
- [ ] **Step 5: 브라우저 확인** — `run` 스킬 또는 Browser 창으로 `/clusters`를 연다. 처음에 스타일 3~4개 이름이 보이고, 확대·누르기로 상위 20개 → 하위 49개 순으로 열리고, `/clusters?c=g-12`로 들어오면 그 묶음이 열려 있는지, 움직임 줄이기 설정에서 확대가 즉시 되는지 본다. `STYLE_ZOOM`·`PARENT_ZOOM`을 맞춘다. 휴대폰 크기(375×812)도 본다.
- [ ] **Step 6: 명세서 5.2 `/clusters` 행 수정**
- [ ] **Step 7: 커밋** — `feat(frontend): 묶음 지도를 스타일·상위·하위 3단으로 확대하도록 추가`

### Task 7: 다시 적재하고 확인

**Files:** 없음(실행·확인). 결과를 카드 '결과'의 확인 방법에 적는다.

- [ ] **Step 1: 바꾸기 전 소속 저장** — 이 작업의 SQL은 `dc exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < 파일.sql`로 돌린다(사용자·DB 이름은 컨테이너 환경 변수에 있다). `create table tmp_cluster_before as select instrument_id, cluster_id, parent_id from batch_cluster where as_of='2026-12-04';`
- [ ] **Step 2: 배치·적재** — 차례로 `cluster.py --as-of 2026-12-04`, `cluster_candidates.py`, `load_service_db.py --table cluster`(`dc exec airflow-scheduler spark-submit --master spark://spark-master:7077 --jars /opt/jars/postgresql-42.7.4.jar /opt/project/pipelines/spark/<파일> …`). 트리 캐시 키가 `as_of`라 같은 날을 다시 적재하면 옛 트리가 10분 남는다: `dc exec backend python manage.py shell -c "from django.core.cache import cache; cache.clear()"`.
- [ ] **Step 3: 소속이 그대로인지** — `select count(*) from batch_cluster b join tmp_cluster_before a using (instrument_id) where b.as_of='2026-12-04' and (a.cluster_id, a.parent_id) is distinct from (b.cluster_id, b.parent_id)` → `0`. 그다음 `drop table tmp_cluster_before`.
- [ ] **Step 4: 어긋남 0개** — 하위 노드마다 이름의 업종(`split_part(name, ' · ', 1)`)과 중심 종목 업종(`batch_instrument.sector`)을 비교한 수 → `0`(업종 없는 이름은 제외). 상위 이름에 소속 종목 이름이 들어간 수 → `0`. `kind='style'` 행 수 → `K_STYLE`.
- [ ] **Step 5: API·화면** — `curl -s localhost:8000/clusters/tree`(또는 프런트 프록시 주소)에서 `styles` 길이가 `K_STYLE`이고 상위마다 `style`이 있는지, 브라우저 `/clusters`가 3단으로 열리는지 본다.
- [ ] **Step 6: 전체 테스트** — Spark `pytest tests -q`, 백엔드 `manage.py test`, 프론트 `npm test`·`npm run build` 모두 통과.
