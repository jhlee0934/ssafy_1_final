# 카드 고르기 규칙 수정 구현 계획: 스타일 대표 종목 + 예측 변동성 역비중 (JMC-89)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 카드를 '(시장, 스타일 묶음)마다 시가총액이 가장 큰 종목'으로 고르고 조정안이 카드에 돈을 예측 변동성의 역수 비례로 나누게 바꾼 뒤, 관리 시뮬레이션으로 지금 규칙과 비교해 미리 정한 기준으로 채택 여부를 정한다.

**Architecture:**
- 고르기는 순수 함수 둘(`curation.slots`, `curation.select`)이 정하고, 후보 읽기(`groups.curation_candidates`)가 스타일·시가총액·보유 여부를 싣는다. 추천 점수는 거르기와 표시에만 남는다.
- 조정안의 카드 묶음은 고른 카드에 금액을 먼저 나눈 뒤(`curation.split`, 순수 함수) 지금의 `bundle_card`로 차례로 담는다. 한도 검사는 그대로다.
- 검증은 점검일 입력의 군집 파일만 다시 만들어(시가총액·스타일 추가) `run_simulation`을 다시 돌리고, `model/rebalance_sim/compare.py`가 전후 표와 채택 판정을 낸다.

**Tech Stack:** Django 5.2, DRF, numpy, pandas, PySpark(입력), Vue(문구 한 곳), Django TestCase·SimpleTestCase, pytest(`model/`), node test(`frontend/`)

**Spec:** `docs/superpowers/specs/2026-12-15-curation-leader-ivol-design.md` (아래 '설계'). 명세서 3.5·3.6·4.3.

## Global Constraints

- 보유 종목을 파는 규칙을 만들지 않는다. 서비스는 경고만 한다(설계 2절).
- 주식 칸을 지수 ETF로 채우지 않는다. 거르기(명세 3.5의 1~3번), 변동성 목표, 군집·자산 한도, 추천 점수·위험 점수 계산은 바꾸지 않는다.
- 시뮬레이션 결과를 본 뒤 채택 기준이나 규칙의 값(시장마다 4칸, 칸마다 3개, 역비중 식)을 바꾸지 않는다(설계 2절).
- 화면·응답 문구는 매수·매도 신호나 '좋은 종목' 판정으로 읽히지 않게 쓴다. '대표 종목'은 '시가총액이 큰 종목'이라는 사실로만 쓴다.
- 데이터는 공식 출처로 이미 받은 것만 쓴다. KIS 주문 API는 부르지 않는다. `.env`·`data/`는 커밋하지 않는다.
- 주석은 코드만 봐서는 알 수 없는 이유만, 한글. 근거가 설계면 `설계 2026-12-15 4.1`처럼 적는다. 옛 '설계 6.3 고르기 7·8번'을 가리키는 주석은 바뀐 코드에서 함께 고친다.
- 커밋은 `<타입>(<영역>): <한글 요약>`, 한 커밋 한 가지. 푸시·MR은 사용자 확인 뒤에만 한다.
- 테스트 실행(저장소 루트 기준)
  - DB 없는 백엔드 테스트: `cd backend && ../.venv/Scripts/python manage.py test risk.tests.test_curation`
  - DB 쓰는 백엔드 테스트: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test risk simulation`(postgres 컨테이너가 떠 있어야 한다)
  - `model/`: `.venv/Scripts/python -m pytest model/rebalance_sim -q`
  - 프론트: `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/repo" -w /repo/frontend node:22-alpine npm test`
- `dc` = `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env`

## 정한 것 (설계가 만드는 사람에게 맡긴 것과 읽다가 나온 것)

1. **입력은 군집 파일만 다시 만든다.** `inputs.py --refresh-cluster`가 점검일마다 `cluster.csv`(`cap_krw` 추가), `cluster_meta.csv`(새 파일), `cluster_candidate.csv`만 다시 쓴다. 예측·위험 점수·추천 점수 CSV는 건드리지 않는다. 옛 군집 두 파일은 같은 폴더에 `*.jmc76.csv`로 남긴다.
2. **기준선은 같은 입력으로 잰다.** 군집 코드와 종목 자료가 2026-12-09 뒤로 바뀌어, 다시 만든 군집의 소속이 옛것과 다를 수 있다. 42일 모두 소속(하위·상위)과 후보가 같으면 저장된 결과(`data/sim/simulation.json`)가 기준선이다. 하루라도 다르면 규칙을 바꾸기 전 코드로 새 입력을 한 번 돌린 값이 기준선이다. 채택 기준(설계 4.5)의 '지금 규칙' 숫자는 그 기준선으로 읽는다.
3. **대표 판정에는 보유 종목을 넣는다.** 보유 종목은 그 하위 군집이 '보유 위험 기여가 한도의 절반 이상'이라 후보에서 빠질 때도 대표 판정에는 남는다. 안 그러면 카드로 산 대표가 다음 점검에 빠지고 2등이 대표가 된다(설계 4.1이 막으려던 일).
4. **칸마다 보는 3개**는 그 칸의 시가총액 상위 3개에서 보유 종목을 뺀 것이다. 1등이 보유 종목이면 칸을 닫는다.
5. **응답 필드**: 카드와 대체 후보의 `branch`(`new`/`held`)를 없애고 `style_name`(가지 이름: 스타일 묶음 이름, 스타일이 없으면 상위 군집 이름, 그것도 없으면 하위 군집 이름)을 넣는다. 문구는 "'성장·기술' 묶음의 국내 후보 중 시가총액 상위 종목".
6. **장수**: `LIMIT = 8`. 조정안 요청의 `cards`도 최대 8개, `alternatives`도 최대 8개다.
7. **후보 읽기**: 줄 선 후보가 많아야 24개(2시장 × 4칸 × 3개)라 시세·수익률을 한 번에 읽는다. `CHUNK`·`MAX_TRIES`와 보유 가지별 묶음 읽기는 지운다.
8. **금액 나누기(`split`)**: 목표 금액(역비중, 카드 상한에 걸린 몫은 나머지에 다시 나눔) → 한 주 값이 비싼 카드부터 목표에 가장 가까운 정수 주(반올림, 남은 돈 안) → 남은 돈은 살 수 있는 카드 중 목표에 가장 모자란 카드에 한 주씩. 비싼 카드부터 정하는 까닭: 싼 카드가 먼저 목표를 채우면 비싼 대표를 살 돈이 남지 않는다.
9. **0주가 된 카드**는 담을 수 없는 후보로 치고 같은 칸의 다음 후보로 다시 고른다(설계 4.1). 사용자가 `cards`로 고른 경우는 다시 고르지 않고 0주 카드만 뺀다.
10. **군집·자산 한도에 걸려 덜 담긴 금액**은 카드끼리 다시 나누지 않고 지금 경로(가진 주식 늘리기 → `unplaced`)로 보낸다. 설계 4.2의 '다시 나눈다'는 정수 주와 카드 상한에만 적용한다.
11. **채택되지 않으면** Task 3·4의 커밋을 `git revert`로 되돌리고(새 커밋), DB의 시뮬레이션 행을 저장본으로 복구하고, 결과 문서만 남긴다. Task 6의 화면·명세 수정은 하지 않는다.

## Review Focus

1. 스타일 행이 없는 군집 기준일: 가지가 상위 군집으로 떨어지고 시장마다 대표가 큰 4칸만 카드가 된다(오류 없음). → Task 3 `test_slots_four_per_market`, `test_candidates_without_style_fall_back_to_parent`
2. 대표가 보유 종목이고 그 하위 군집이 보유 한도 절반 이상: 2등이 대표로 올라오지 않고 그 칸은 카드가 없다. → Task 3 `test_held_leader_in_excluded_cluster_closes_slot`
3. 시가총액이 빈 후보만 있는 칸: 카드 없음, 다른 칸은 정상. → Task 3 `test_slots_ignores_missing_cap`
4. 주식을 채울 금액이 어느 대표의 한 주 값보다도 작다: 카드 0장, 응답은 지금처럼 가진 주식을 늘리거나 `unplaced`로 알린다. → Task 4 `test_fill_smaller_than_any_share_gives_no_cards`
5. 환율이 없는 날의 미국 후보: 미국 후보만 빠지고 국내 카드는 나온다(한 번에 읽기로 바꿔도 유지). → Task 3 `test_missing_fx_drops_only_us_candidates`

---

### Task 1: 점검일 입력에 시가총액과 스타일 싣기

**Files:**
- Modify: `model/rebalance_sim/inputs.py`, `model/rebalance_sim/test_inputs.py`
- Modify: `backend/simulation/inputs.py`, `backend/simulation/tests/helpers.py`, `backend/simulation/tests/test_inputs.py`
- Modify: `docs/spec.md` 2절의 `inputs.py` 설명 줄(쓰는 파일 목록)

**Interfaces:**
- Produces(파일): `cluster.csv`에 `cap_krw` 열. `cluster_meta.csv`: `as_of,node_id,kind,parent_id,name,hub,cohesion,lift,size_kr,size_us,top,links,near`(`ClusterRun.nodes`에 `as_of`를 붙인 것).
- Produces: `inputs.compare_members(old: pd.DataFrame, new: pd.DataFrame) -> dict` → `{"ari_child": float, "ari_parent": float}`. 두 표에 다 있는 (market, symbol)만 놓고 `cluster_tree.adjusted_rand`로 `cluster_id`끼리, `parent_id`끼리 비교한다.
- Produces: `spark-submit inputs.py --refresh-cluster [--days …]`. manifest가 있는 날만 대상이고 날마다 `refresh day=<D> ari_child=<x> ari_parent=<x> candidates_same=<True|False> styles=<n>` 한 줄을 찍는다.
- Produces: `simulation.inputs.load_day`가 `Cluster.cap_krw`를 채우고 `ClusterMeta` 행을 넣는다. 돌려주는 dict에 `"cluster_meta"`가 더해진다.
- Produces(테스트 도우미): `write_inputs(..., caps: dict[tuple[str, str], float] | None = None, styles: dict[str, str] | None = None)`. 기본 시가총액은 `1e12 − n × 1e9`(n은 stocks 순서), 기본 스타일은 상위 군집마다 따로(`gp-{n+1}` → `gs-{n+1}`). `cluster_meta.csv`에 상위 행(`kind="parent"`, `parent_id`=스타일)과 스타일 행(`kind="style"`)을 쓴다.

- [ ] **Step 1: 테스트 쓰기**

`backend/simulation/tests/test_inputs.py`:

```python
def test_load_day_fills_cap_and_cluster_meta(self):
    counts = load_day(self.write())
    self.assertEqual(counts["cluster_meta"], 4)  # 종목 2개: 상위 2행 + 스타일 2행
    self.assertEqual(Cluster.objects.get(instrument__symbol="005930").cap_krw, 1e12)
    self.assertEqual(ClusterMeta.objects.get(as_of=FRIDAY, node_id="gp-1").parent_id, "gs-1")

def test_same_day_service_meta_replaced(self):
    ClusterMeta.objects.create(as_of=FRIDAY, node_id="gp-1", kind="parent", parent_id="gs-9", name="옛", size_kr=1, size_us=0)
    load_day(self.write())
    self.assertEqual(ClusterMeta.objects.get(as_of=FRIDAY, node_id="gp-1").parent_id, "gs-1")
```

기존 `test_load_day_then_pinned_reads_it`의 counts 기댓값에 `"cluster_meta": 4`를 더한다.

`model/rebalance_sim/test_inputs.py`:

```python
def test_compare_members_same_partition_with_renumbered_ids():
    old = pd.DataFrame({"market": "kr", "symbol": list("ABCD"), "cluster_id": ["g-1", "g-1", "g-2", "g-2"],
                        "parent_id": ["gp-1"] * 4})
    new = old.assign(cluster_id=["g-7", "g-7", "g-3", "g-3"])
    assert compare_members(old, new) == {"ari_child": 1.0, "ari_parent": 1.0}

def test_compare_members_detects_moved_symbol():
    old = pd.DataFrame({"market": "kr", "symbol": list("ABCD"), "cluster_id": ["g-1", "g-1", "g-2", "g-2"],
                        "parent_id": ["gp-1", "gp-1", "gp-2", "gp-2"]})
    new = old.assign(cluster_id=["g-1", "g-2", "g-2", "g-2"])
    got = compare_members(old, new)
    assert got["ari_child"] < 1.0 and got["ari_parent"] == 1.0
```

- [ ] **Step 2: 실패 확인** — 위 두 명령. Expected: 새 테스트 FAIL(`cluster_meta` 키 없음, `compare_members` 없음).

- [ ] **Step 3: 구현**
  - `inputs.py`: `CLUSTER_COLS`에 `cap_krw`를 더한다. 군집을 만들어 세 파일을 쓰는 부분을 `write_cluster(spark, folder, day, risk_all) -> date`(금요일을 돌려줌)로 뽑아 새로 만들기와 `--refresh-cluster`가 같이 쓴다. `--refresh-cluster`일 때의 `risk_all`은 그 폴더의 `risk_score.csv`에서 `market, symbol, total, s_liquidity, suspended`만 읽어 만든다(스키마 `"market string, symbol string, total double, s_liquidity double, suspended boolean"`, 빈 칸은 `None`: NaN이면 `isNotNull`을 통과한다). 덮어쓰기 전에 `cluster.jmc76.csv`·`cluster_candidate.jmc76.csv`가 없으면 옛 파일을 그 이름으로 복사한다. `cluster_tree`는 `compare_members` 안에서 import한다(모듈 머리에서 pyspark를 끌어오지 않게).
  - `backend/simulation/inputs.py`: `TABLES["cluster"]` 열에 `cap_krw`를 더한다. `ClusterMeta`는 종목 FK가 없어 표 루프와 따로 넣는다: 파일의 `as_of` 날짜 행을 지우고 `bulk_create`.
  - 명세서 2절의 `inputs.py` 줄에 두 파일 변화를 적는다.

- [ ] **Step 4: 통과 확인** — `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test simulation`, `.venv/Scripts/python -m pytest model/rebalance_sim -q`. Expected: 모두 PASS.

- [ ] **Step 5: 커밋** — `feat(model): 시뮬레이션 점검일 입력에 시가총액과 스타일 묶음 추가`

### Task 2: 입력 다시 만들기와 기준선 정하기

코드 변경 없음. Docker 배치·서비스 스택이 떠 있어야 한다(`dc --profile batch --profile service up -d`). 띄우기 전에 사용자에게 확인한다: Airflow 스케줄러가 함께 떠 밀린 DAG가 돌 수 있다. `run_simulation`은 배치 적재가 도는 동안 돌리지 않는다(명령 머리 주석).

- [ ] **Step 1: 군집 파일 다시 만들기**

Run: `dc --profile batch exec -w /opt/project/model/rebalance_sim airflow-scheduler spark-submit --master spark://spark-master:7077 --conf spark.driver.memory=4g inputs.py --refresh-cluster 2>&1 | grep "^refresh" | tee data/sim/refresh.log`
Expected: `refresh day=…` 42줄, 줄마다 `styles=4`(스타일이 4보다 적은 날이 있으면 ledger에 날짜를 적는다).

- [ ] **Step 2: 파일 확인** — 42개 폴더 모두 `cluster_meta.csv`가 있고, `cluster_candidate.csv`의 종목 가운데 `cluster.csv`의 `cap_krw`가 있는 비율을 날마다 센다. Expected: 모든 날 95% 이상. 못 미치는 날이 있으면 멈추고 원인을 본다(그 날은 대표가 될 수 없는 후보가 많다).

- [ ] **Step 3: 기준선 정하기**
  - 42줄 모두 `ari_child=1.000 ari_parent=1.000 candidates_same=True`면: 기준선 파일은 `data/sim/simulation.json`이다. ledger에 `Baseline: stored`라고 적고 Task 3으로 간다.
  - 아니면(정한 것 2번): 지금 코드(규칙 변경 전)로 `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py run_simulation --inputs ../data/sim/inputs --variants managed,hold` → `../.venv/Scripts/python manage.py dumpdata simulation.Simulation -o ../data/sim/simulation_baseline.json`. Expected: 36줄의 `final=` 출력, `errors=0`. 기준선 파일은 `data/sim/simulation_baseline.json`이고, 1,000만 원·2개월 세 성향의 수익률·최대 낙폭을 ledger에 `Baseline: rerun — <숫자>`로 적고 설계 4.5 표 아래에 한 줄로 덧붙인다.

### Task 3: 고르기를 '칸마다 가장 큰 종목'으로 바꾸기

**Files:**
- Modify: `backend/risk/groups.py`(`Candidate`, `curation_candidates`), `backend/risk/candidates.py`, `backend/risk/curation.py`(`LIMIT`, `slots`, `select`), `backend/risk/views.py`(두 호출부, `_Candidates`, `_card_info`), `backend/risk/serializers.py`(`cards` 최대 개수)
- Test: `backend/risk/tests/fixtures.py`, `test_curation.py`, `test_groups.py`, `test_candidates.py`, `test_curation_api.py`, `test_proposal_api.py`, `backend/simulation/tests/`

**Interfaces:**
- Consumes: Task 1의 `Cluster.cap_krw`, `ClusterMeta`(상위 행의 `parent_id`가 스타일 ID, 스타일 행의 `name`).
- Produces:
  - `Candidate`에 `style_id: str | None`, `style_name: str | None`, `cap_krw: float | None`, `held: bool`. `branch`는 `style_id or parent_id or cluster_id`, 새 속성 `branch_name`은 `style_name or parent_name or cluster_name`.
  - `curation_candidates(held_groups, held_assets) -> list[Candidate]`: 보유 종목을 빼지 않고 `held=True`로 싣는다. `held_groups`에 든 하위 군집의 후보는 보유 종목이 아닐 때만 뺀다.
  - `Ranked`에 `market`, `symbol`, `cap_krw`, `held` 읽기 속성(모두 `cand`의 값).
  - `ranked_candidates(...)`: 거르기 2·3번은 그대로, 끝의 추천 점수 정렬을 `slots(out)`으로 바꾼다. 돌려주는 목록에는 보유 종목이 없다.
  - `curation.LIMIT = 8`, `PER_MARKET = 4`, `SLOT_TRIES = 3`
  - `curation.slots(pool: list, per_market: int = PER_MARKET, tries: int = SLOT_TRIES) -> list`
  - `curation.select(ordered: list, try_card: Callable, limit: int = LIMIT) -> list`: `try_card`가 `None`이 아닌 값을 주면 그 `(market, branch)` 칸을 닫고 그 값을 모은다.
  - 응답의 카드·대체 후보: `branch` 없음, `style_name` 있음.

`slots`의 규칙(설계 4.1): ① `cap_krw`가 없는 원소는 뺀다. ② `(market, branch)`로 묶어 칸마다 `(-cap_krw, symbol)` 순으로 줄 세운다. ③ 칸의 1등이 `held`면 그 칸을 버린다. ④ 칸마다 앞 `tries`개에서 `held`를 뺀 것이 그 칸의 후보다. ⑤ 시장마다 칸을 1등의 `(-cap_krw, symbol)` 순으로 줄 세워 앞 `per_market`칸만 남긴다. ⑥ 내보내는 순서는 칸 순위 → 시장 이름(`kr` 먼저) → 칸 안 순서다.

- [ ] **Step 1: 순수 함수 테스트 쓰기** — `test_curation.py`의 `SelectTests`·`SelectTriesTests`를 아래로 바꾼다(`cand` 도우미는 `SimpleNamespace(symbol, market, branch, cap_krw, held)`).

```python
def c(symbol, market, branch, cap, held=False):
    return SimpleNamespace(symbol=symbol, market=market, branch=branch, cap_krw=cap, held=held)

def names(items):
    return [x.symbol for x in items]

class SlotsTests(SimpleTestCase):
    def test_slots_biggest_per_slot_interleaved(self):
        pool = [c("B", "kr", "gs-1", 200), c("A", "kr", "gs-1", 300), c("C", "kr", "gs-2", 250),
                c("Y", "us", "gs-2", 100), c("X", "us", "gs-1", 900)]
        assert names(slots(pool)) == ["A", "B", "X", "C", "Y"]

    def test_slots_skips_slot_when_biggest_is_held(self):
        pool = [c("A", "kr", "gs-1", 300, held=True), c("B", "kr", "gs-1", 200), c("C", "kr", "gs-2", 100)]
        assert names(slots(pool)) == ["C"]

    def test_slots_drops_held_runner_up_within_three(self):
        pool = [c(s, "kr", "gs-1", cap, held=(s == "B")) for s, cap in zip("ABCDE", (500, 400, 300, 200, 100))]
        assert names(slots(pool)) == ["A", "C"]

    def test_slots_four_per_market(self):
        pool = [c(str(k), "kr", f"gp-{k}", 10 - k) for k in range(6)]
        assert names(slots(pool)) == ["0", "1", "2", "3"]

    def test_slots_ignores_missing_cap(self):
        pool = [c("A", "kr", "gs-1", None), c("B", "kr", "gs-1", 10), c("Z", "us", "gs-1", None)]
        assert names(slots(pool)) == ["B"]

class SelectTests(SimpleTestCase):
    ORDERED = [c("A", "kr", "gs-1", 3), c("B", "kr", "gs-1", 2), c("X", "us", "gs-1", 9)]

    def test_select_one_per_market_slot(self):
        assert select(self.ORDERED, lambda x: x.symbol) == ["A", "X"]

    def test_select_falls_back_within_slot(self):
        assert select(self.ORDERED, lambda x: None if x.symbol == "A" else x.symbol) == ["B", "X"]

    def test_select_stops_at_limit(self):
        calls = []
        assert select(self.ORDERED, lambda x: calls.append(x.symbol) or x.symbol, limit=1) == ["A"] and calls == ["A"]
```

- [ ] **Step 2: 실패 확인** — `cd backend && ../.venv/Scripts/python manage.py test risk.tests.test_curation`. Expected: `slots` import 오류.

- [ ] **Step 3: `slots`·`select`·상수 구현, 통과 확인** — 같은 명령. Expected: PASS.

- [ ] **Step 4: 후보 읽기 테스트 쓰기**
  - `fixtures.py`: `make_cluster`에 `cap_krw=1e12` 인자를 더하고, `make_style(parent_id, style_id, name="스타일", as_of=AS_OF)`를 만든다(`ClusterMeta` 상위 행과 스타일 행).
  - `test_groups.py`
    - `test_candidates_carry_style_cap_and_held`: 상위 `gp-1`이 스타일 `gs-2`("경기 방어")에 든 후보 → `style_id == "gs-2"`, `branch == "gs-2"`, `branch_name == "경기 방어"`, `cap_krw`는 군집 행의 값. `held_assets`에 든 종목은 목록에 남고 `held is True`.
    - `test_candidates_without_style_fall_back_to_parent`: `ClusterMeta`가 없으면 `style_id is None`, `branch == parent_id`.
    - `test_held_asset_stays_when_its_cluster_is_excluded`: `curation_candidates({"g-1"}, {("kr", "A")})`에서 `g-1`의 A(보유)는 남고 같은 군집의 B는 빠진다.
    - 기존 `curation_candidates(set(), {("kr", "C")})`가 `["D"]`를 기대하는 테스트는 `[("C", True), ("D", False)]`(종목, held)로 고친다.
  - `test_candidates.py`
    - `test_order_is_biggest_cap_not_recommend_score`: 같은 칸의 A(시가총액 1e12, 추천 40)와 B(5e11, 추천 90) → `["A", "B"]`. `test_order_uses_sentiment_weighted_total`은 지운다(추천 점수가 순서를 정하지 않는다).
    - `test_held_leader_in_excluded_cluster_closes_slot`: A(가장 큼, 보유, 군집 `g-1`), B(둘째, 다른 군집 `g-2`), 둘 다 같은 스타일. `ranked_candidates({"g-1"}, {("kr", "A")}, NEUTRAL) == []`.
    - `test_ranked_exposes_branch_for_select`는 `r.market`, `r.branch`, `r.cap_krw`를 확인하게 고친다.

- [ ] **Step 5: `groups.py`·`candidates.py` 구현** — 스타일은 `ClusterMeta.objects.filter(as_of__in=set(latest.values()), kind__in=("parent", "style"))`를 한 번 읽어 `{상위 ID: 스타일 ID}`와 `{스타일 ID: 이름}`을 만든다. 시가총액은 후보 종목의 `Cluster` 행에서 읽는다.

- [ ] **Step 6: 뷰 연결**
  - `views.py`: `select(ranked, try_card)`로 두 곳을 바꾸고 `held_branches`·`MAX_TRIES`·`CHUNK`를 지운다. `_Candidates(ranked)`는 처음 `get` 때 `ranked` 전부를 `_load_candidates` 한 번으로 읽는다. `_card_info(r, asset)`는 `branch` 대신 `"style_name": r.cand.branch_name`을 넣는다. `alternatives`는 `[:LIMIT]` 그대로다.
  - `serializers.py`: `cards`의 `max_length`를 8로.
  - 이 Task에서는 조정안의 카드 금액이 아직 옛 방식(카드 상한까지 차례로)이다.

- [ ] **Step 7: API 테스트 고치기와 새 테스트** — `risk`·`simulation` 전체를 돌려 실패를 둘로 가른다. 옛 규칙을 고정한 테스트(보유하지 않은 가지 먼저, 추천 점수 순서, 5장 상한, `MAX_TRIES`·`CHUNK`, `branch` 키)는 새 규칙의 값으로 고치거나 지우고, 지운 것은 ledger에 이름을 적는다. 그 밖의 실패는 구현 오류다. `test_curation_api.py`에 더한다.
  - `test_missing_fx_drops_only_us_candidates`: 환율 행 없이 국내 후보 1개·미국 후보 1개 → `items`가 국내 1장.
  - `test_items_are_biggest_per_market_slot`: 국내 한 칸에 A(큼)·B(작음, 추천 점수 높음), 미국 한 칸에 X → `[A, X]`, 각 항목에 `style_name`이 있고 `branch`가 없다.
  - `test_held_leader_gives_no_card_for_its_slot`: 국내 칸의 1등을 보유 → 그 칸의 카드 없음.

- [ ] **Step 8: 통과 확인** — `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test risk simulation`. Expected: 모두 PASS.

- [ ] **Step 9: 커밋** — `fix(backend): 카드를 시장·스타일 묶음마다 시가총액이 가장 큰 종목으로 고르게 수정`

### Task 4: 조정안의 카드 금액을 예측 변동성 역비중으로 나누기

**Files:**
- Modify: `backend/risk/curation.py`(`split`), `backend/risk/views.py`(`propose_holdings`의 `build` 안 카드 단계), `backend/simulation/engine.py`(`record`)
- Test: `backend/risk/tests/test_curation.py`, `test_proposal_api.py`, `backend/simulation/tests/test_engine.py`

**Interfaces:**
- Consumes: Task 3의 `select(ordered, try_card, limit)`, `bundle_card(...)`(그대로).
- Produces:
  - `curation.split(budget: float, inv: Sequence[float], prices: Sequence[float], caps: Sequence[float]) -> list[int]` (정한 것 8번). `inv`는 `1/σ`, `prices`는 한 주의 원화 값, `caps`는 카드별 금액 상한. 돌려주는 값은 카드별 주식 수이고 `Σ 수량 × 값 ≤ budget`.
  - `engine.record`가 `"top_weight"`를 더한다: 응답 `assets` 가운데 주식(`asset_class == "stock"`) 행의 `weight_after` 최댓값, 주식 행이 없으면 `None`.

`split`의 순서: ① 목표 `T_i = budget × inv_i ÷ Σ inv`. `T_i > caps_i`인 카드는 `caps_i`로 고정하고 남은 금액을 나머지 카드에 같은 식으로 다시 나눈다(더 걸리는 카드가 없을 때까지). ② 한 주 값이 큰 순서(같으면 카드 순서)로 `q_i = min(반올림(T_i ÷ 값_i), 내림(min(남은 돈, caps_i) ÷ 값_i))`, 반올림은 0.5 올림. ③ `값_i ≤ 남은 돈`이고 `(q_i + 1) × 값_i ≤ caps_i`인 카드가 있는 동안, 그 가운데 `T_i − q_i × 값_i`가 가장 큰 카드(같으면 카드 순서)에 한 주를 더한다.

`build`의 카드 단계(주식을 채울 금액 `left`가 있을 때):
1. `feasible(r)`: 후보를 읽을 수 있고, `σ > 0`이고, 카드를 아직 넣지 않은 장부에서 `bundle_card(..., budget=left)`가 `None`이 아니면 `(r, 자산, 수익률)`을, 아니면 `None`을 준다.
2. 서버가 고를 때: `picked = select(ranked, 실패 목록에 없는 후보만 feasible)` → `q = split(left, [1/σ], [값], [card_cap × 총액] × n)` → 0주인 카드가 있으면 그 후보를 실패 목록에 넣고 다시 고른다. 0주가 없을 때까지 되풀이한다(정한 것 9번). 사용자가 고른 `cards`면 `feasible`인 것만 남겨 `split`을 한 번 하고 0주 카드를 뺀다.
3. 고른 순서대로 `bundle_card(..., budget=q_i × 값_i)`로 담아 장부에 붙인다(누적 한도 검사는 지금과 같다). 담은 만큼 `left`가 준다.
4. 남은 `left`는 지금 코드대로 가진 주식 늘리기 → `unplaced`.

- [ ] **Step 1: `split` 테스트 쓰기** — `test_curation.py`

```python
INF = float("inf")

class SplitTests(SimpleTestCase):
    def test_equal_sigma_equal_amounts(self):
        assert split(1000, [1, 1], [100, 100], [INF, INF]) == [5, 5]

    def test_inverse_sigma_ratio(self):
        # σ 0.2와 0.4 → 몫 2 : 1
        assert split(300, [1 / 0.2, 1 / 0.4], [10, 10], [INF, INF]) == [20, 10]

    def test_card_cap_overflow_goes_to_others(self):
        assert split(300, [1, 1], [10, 10], [50, INF]) == [5, 25]

    def test_expensive_card_is_sized_first(self):
        # 목표 200씩. 싼 카드부터 채우면 250짜리 한 주를 살 돈이 남지 않는다
        assert split(400, [1, 1], [250, 50], [INF, INF]) == [1, 3]

    def test_rounds_down_when_closer(self):
        assert split(250, [1, 1], [100, 100], [INF, INF]) == [1, 1]

    def test_leftover_goes_one_share_at_a_time(self):
        assert split(280, [1, 1], [100, 10], [INF, INF]) == [1, 18]

    def test_nothing_affordable(self):
        assert split(90, [1, 1], [100, 200], [INF, INF]) == [0, 0]

    def test_never_exceeds_budget_or_cap(self):
        q = split(1_000_000, [5, 3, 2], [70_000, 33_000, 410_000], [400_000, 400_000, 400_000])
        spent = [n * p for n, p in zip(q, (70_000, 33_000, 410_000))]
        assert sum(spent) <= 1_000_000 and all(x <= 400_000 for x in spent) and q[2] == 0
```

- [ ] **Step 2: 실패 확인 → `split` 구현 → 통과 확인** — `cd backend && ../.venv/Scripts/python manage.py test risk.tests.test_curation`. Expected: 처음엔 import 오류, 구현 뒤 PASS.

- [ ] **Step 3: 조정안 API 테스트 쓰기** — `test_proposal_api.py`(기존 픽스처로 원화 현금만 가진 포트폴리오를 만든다)
  - `test_cards_sized_by_inverse_sigma`: 다른 칸의 후보 둘(예측 σ 0.2와 0.4, 한 주 값 같음, 카드 상한에 걸리지 않는 크기) → `cards` 두 장의 `amount_krw` 비가 1.8 ~ 2.2.
  - `test_zero_share_leader_falls_back_to_next_in_slot`: 한 칸에 1등(한 주가 그 카드 몫의 두 배보다 비쌈)과 2등(쌈) → 그 칸의 카드는 2등이다.
  - `test_chosen_cards_are_also_sized_by_inverse_sigma`: 요청에 `cards` 두 장을 주면 같은 1.8 ~ 2.2.
  - `test_fill_smaller_than_any_share_gives_no_cards`: 채울 금액보다 모든 후보의 한 주가 비쌈 → `cards == []`이고 `unplaced`에 `{"group": "stock", "reason": "no_growable"}`가 있다.
  - `test_engine.py`: `test_record_keeps_top_stock_weight` — `assets`에 주식 행 `weight_after` 0.12·0.30과 현금 행 0.58 → `record(...)["top_weight"] == 0.30`. 주식 행이 없으면 `None`.

- [ ] **Step 4: 실패 확인** — `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test risk.tests.test_proposal_api simulation.tests.test_engine`. Expected: 새 테스트 FAIL(금액 비가 1에 가깝다, `top_weight` 키 없음).

- [ ] **Step 5: `build`의 카드 단계와 `record` 구현**

- [ ] **Step 6: 통과 확인** — `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test risk simulation`. Expected: 모두 PASS. Task 3에서 고친 테스트 가운데 카드 금액을 고정한 것이 다시 실패하면 새 나누기의 값으로 고치고 ledger에 적는다.

- [ ] **Step 7: 커밋** — `fix(backend): 조정안의 카드 금액을 예측 변동성 역비중으로 나누게 수정`

### Task 5: 시뮬레이션 다시 돌리기와 채택 판정

**Files:**
- Create: `model/rebalance_sim/compare.py`, `model/rebalance_sim/test_compare.py`

**Interfaces:**
- Consumes: 기준선 파일(Task 2에서 정한 것), `run_simulation`, `dumpdata`.
- Produces:
  - `compare.load(path) -> dict[tuple[str, int, int, str], dict]`: `dumpdata` JSON을 `(risk_profile, seed_krw, check_months, variant)` → `fields`로.
  - `compare.verdict(before: dict, after: dict) -> tuple[bool, list[dict]]`: 설계 4.5의 기준. 세 성향의 `(성향, 10_000_000, 2, "managed")`마다 `after.return > before.return`이고 `after.max_drawdown >= before.max_drawdown − 0.02`(낙폭은 음수로 저장된다)여야 한다. 둘째 값은 성향별 행(`profile`, 전후 수익률·낙폭, `ok`).
  - `python model/rebalance_sim/compare.py <기준선.json> <새.json>`: 마크다운 표 셋(채택 기준 3행 / 관리·조정 안 함 36개의 전후 수익률·변동성·최대 낙폭과 지수 변형 대비 차이 / 실행마다 첫 점검의 카드 수, 마지막 점검의 주식 종목 수, `top_weight`의 중앙값)과 마지막 줄 `판정: 채택` 또는 `판정: 채택 안 함`.

- [ ] **Step 1: 테스트 쓰기** — `test_compare.py`

```python
def run(ret, mdd):
    return {"summary": {"return": ret, "max_drawdown": mdd, "volatility": 0.1}, "checks": []}

def book(rows):
    return {(p, 10_000_000, 2, "managed"): run(*v) for p, v in rows.items()}

BEFORE = book({"stable": (0.449, -0.123), "neutral": (0.546, -0.236), "aggressive": (0.500, -0.330)})

def test_verdict_passes_when_all_three_improve_within_two_points():
    after = book({"stable": (0.50, -0.143), "neutral": (0.60, -0.20), "aggressive": (0.51, -0.349)})
    assert verdict(BEFORE, after)[0] is True

def test_verdict_fails_on_deeper_drawdown():
    after = book({"stable": (0.50, -0.146), "neutral": (0.60, -0.20), "aggressive": (0.51, -0.33)})
    ok, rows = verdict(BEFORE, after)
    assert ok is False and [r["ok"] for r in rows] == [False, True, True]

def test_verdict_fails_when_return_is_not_higher():
    after = book({"stable": (0.50, -0.12), "neutral": (0.546, -0.20), "aggressive": (0.51, -0.33)})
    assert verdict(BEFORE, after)[0] is False
```

- [ ] **Step 2: 실패 확인 → 구현 → 통과 확인** — `.venv/Scripts/python -m pytest model/rebalance_sim -q`. Expected: PASS.

- [ ] **Step 3: 커밋** — `feat(model): 시뮬레이션 전후 비교와 채택 판정 스크립트 추가`

- [ ] **Step 4: 새 규칙으로 실행** — `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py run_simulation --inputs ../data/sim/inputs --variants managed,hold` → `../.venv/Scripts/python manage.py dumpdata simulation.Simulation -o ../data/sim/simulation_new.json`. Expected: `final=` 36줄, 모두 `errors=0`. 오류가 있으면 그 점검 기록의 `error`를 읽고 원인을 고친 뒤 다시 돌린다(규칙의 값은 바꾸지 않는다).

- [ ] **Step 5: 판정** — `.venv/Scripts/python model/rebalance_sim/compare.py <기준선 파일> data/sim/simulation_new.json > data/sim/compare.md`. 마지막 줄을 읽는다.
  - `판정: 채택` → `data/sim/simulation.json`을 `data/sim/simulation_jmc76.json`으로 옮기고 `simulation_new.json`을 `simulation.json`으로 복사한 뒤 Task 6으로 간다.
  - `판정: 채택 안 함` → 정한 것 11번: Task 3·4 커밋을 `git revert`, DB 복구(`manage.py shell -c "from simulation.models import Simulation; Simulation.objects.all().delete()"` 뒤 `manage.py loaddata ../data/sim/simulation.json`), 백엔드 테스트 통과 확인. Task 6에서는 결과 문서 단계만 한다.

### Task 6: 화면 문구, 명세서, 결과 문서

**Files:**
- Modify: `frontend/src/copy.js`(`cardRelation`), `frontend/src/copy.test.js`, `frontend/src/components/portfolio/ProposalCard.vue`(주석의 '카드 5장')
- Modify: `docs/spec.md` 1장 요약 표의 큐레이션 행, 3.5 큐레이션의 고르기(4~6번)와 '조정안 안의 카드 묶음' 단락, 3.6의 카드 묶음 문장, 4.3의 `cards`·`alternatives`·`items`·`branch` 설명과 예시
- Modify: `model/rebalance_sim/RESULT.md`

**Interfaces:**
- Consumes: 응답의 `style_name`(Task 3), `data/sim/compare.md`(Task 5).

- [ ] **Step 1: 문구 테스트 고치기** — `copy.test.js`의 `cardRelation` 호출을 `cardRelation({ market: 'kr', style_name: '성장·기술' })`로 바꾸고 다음을 더한다.

```js
assert.equal(cardRelation({ market: 'kr', style_name: '성장·기술' }), "'성장·기술' 묶음의 국내 후보 중 시가총액 상위 종목")
assert.equal(cardRelation({ market: 'us', style_name: '경기 방어' }), "'경기 방어' 묶음의 미국 후보 중 시가총액 상위 종목")
```

- [ ] **Step 2: 실패 확인 → `cardRelation` 구현 → 통과 확인** — 프론트 테스트 명령. Expected: PASS(금지어 검사 포함).

- [ ] **Step 3: 명세서 고치기** — 고르기는 설계 4.1(가지, 칸, 대표, 보유 대표, 3개, 순서, 스타일 없는 날), 카드 묶음은 설계 4.2와 정한 것 8~10번, 4.3은 `style_name`·최대 8개. 옛 설계(`2026-12-04-recommendation-score-design.md` 6.3)를 가리키던 고르기 문장은 새 설계를 가리키게 한다.

- [ ] **Step 4: 결과 문서** — `RESULT.md` 끝에 `# 카드 규칙 수정 전후 (JMC-89, 2026-12)` 절: 무엇을 바꿨나(세 줄), 기준선이 무엇인지(Task 2), `compare.md`의 표 셋, 판정, 한계(설계 5절과 Task 2·5에서 본 것: 스타일이 4보다 적은 날, 시가총액 없는 후보 비율, 소액 시드의 카드 수).

- [ ] **Step 5: 전체 확인** — 백엔드 `risk simulation market` 테스트, `model/rebalance_sim` pytest, 프론트 테스트와 `npm run build`. Expected: 모두 PASS.

- [ ] **Step 6: 커밋** — `feat(frontend): 카드 관계 문구를 스타일 묶음 기준으로 수정`, `docs: 명세서 3.5·4.3 카드 고르기 규칙 수정`, `docs(model): 카드 규칙 수정 전후 비교 결과 추가`

## 끝난 뒤

- `self-review`(MR 전 점검) → 사용자 확인 뒤 푸시·MR → `notion-task-finish`.
- `data/sim/`은 git 밖이다. 채택되면 `simulation.json`(새 결과)을 팀원에게 따로 전한다.
- 스터디 브랜치(`feature/model-investor-study`)가 먼저 병합되면 `RESULT.md`의 끝에 절을 붙이는 위치만 맞춘다.
