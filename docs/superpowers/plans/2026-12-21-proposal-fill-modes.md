# JMC-97 조정안 채우기 모드와 지수 ETF 한도 제외 구현 계획서

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 조정안이 모자란 주식 몫을 지수 ETF(`core`), 지수 ETF 70% + 카드 30%(`hybrid`), 카드(`stock`, 지금 동작) 중 하나로 채운다. 시장 전체 지수 ETF는 자산·묶음 한도 판정에서 빼되 σ_p와 자산군 비율에는 넣는다.

**Architecture:** 지수 ETF 판정은 묶음 ID 하나로 흐른다. `fallback_group`이 시장 전체 지수 ETF에 `asset-index` 묶음을 주고, 한도를 보는 모든 곳(`calc.warnings`, `proposal._worst`·`concentrate`, `curation.limits_ok`)은 새 함수 `calc.limit_view`로 그 묶음과 그 칸을 뺀 위험 기여를 본다. 그래서 evaluate 경고와 조정안이 같은 판정을 쓴다. 채우기 모드는 `propose_holdings`의 1단계 주식 채우기만 바꾼다. 주식 채울 금액 S 중 카드 몫(`core` 0, `hybrid` 0.3S, `stock` S)을 먼저 카드로 담는다. 남은 금액은 `core`·`hybrid`면 지수 ETF로, `stock`이면 지금처럼 가진 주식 늘리기로 보낸다.

**Tech Stack:** Django REST Framework, numpy, Vue 3 + Pinia, node:test

**Spec:** 노션 카드 JMC-97(https://app.notion.com/p/43c6e11db444811a9e13c8d6a7662cc6)과 아래 '정한 것'. 근거 실험은 `feature/model-multifactor-erc-backtest`의 `model/multifactor_erc/RESULT.md`(V4: 소액 정수 매수는 `core`, 중·고액은 지수 70% + 리더 ERC 30%). 함께 고칠 명세서는 `docs/spec.md` 3.5·3.6·4.3·5.3이다.

## 정한 것

1. 범위는 서비스 반영 1단계 중 채우기 모드와 지수 ETF 한도 제외다. `har@2`와 M3(장기 우량 팩터)는 다른 카드에서 한다.
2. **'시장 전체 지수 ETF'**는 `etf_category.csv`에서 `broad=true`이고 `leveraged=false`인 12개다.
   - 국내: `069500`, `229200`, `360750`, `133690`
   - 미국: `SPY`, `QQQ`, `IWM`, `EWY`, `VOO`, `VTI`, `EFA`, `EEM`
   - 레버리지·인버스(`TQQQ`, `SQQQ`, `122630`, `114800`, `252670`)는 한도를 그대로 본다. 3배 레버리지는 σ가 지수의 세 배이고, 인버스는 분산이 아니라 하락에 거는 상품이라 한도 제외의 근거('시장 전체를 담아 이미 분산됨')가 맞지 않는다.
3. **판정 근거는 `profiles.BROAD_INDEX` 상수**다(서비스 DB에는 broad 열이 없다).
   - 분류표를 읽지 않는 까닭: 운영 백엔드 컨테이너에는 `.env`만 마운트되고 `pipelines/`가 없다.
   - DB 필드는 마이그레이션이 들어 결정 7(마이그레이션 없음)과 어긋난다.
   - 상수와 분류표가 어긋나지 않게, 분류표가 있으면 둘을 맞춰 보는 테스트를 둔다.
4. 한도 제외는 **자산 한도와 군집 한도 둘 다**다. σ_p, 위험 기여 표시, 자산군 비율, `sigma_over_target`에는 그대로 들어간다(명세서 3.6 갱신).
5. 모드는 요청 매개변수 `fill_mode`(`auto` 기본, `core`, `hybrid`, `stock`)만으로 정한다. 마이그레이션은 없다. 화면은 `core`↔`hybrid` 토글만 보이고 고른 값을 localStorage에 둔다.
6. **`auto` 규칙**: 주식 채울 금액 S의 30%(`HYBRID_CARD_SHARE`)로 `hybrid`와 같은 카드 묶음(`_bundle_cards`)을 돌린다. 카드가 2장(`AUTO_MIN_CARDS`) 이상 담기면 `hybrid`, 아니면 `core`다. 판정을 실제 묶음으로 하므로 `auto`가 `hybrid`를 고르면 카드가 반드시 2장 이상 담긴다. 세 성향 모두 같은 규칙이다.
7. `core`에서는 보낸 `cards`를 검사하지도 쓰지도 않는다. 후보에 없는 카드여도 400을 내지 않고 경고도 없다. `cards`·`alternatives`는 빈 목록이다.
8. **지수 ETF로 채우는 규칙**:
   - 지수 ETF는 `profiles.INDEX_ETF`(`069500`·`SPY`)이고, 시장 몫(`alloc.shares`)이 0보다 큰 시장에 그 몫대로 나눈다.
   - 이미 가진 지수 ETF면 그 행을 늘리고 새 행을 만들지 않는다(같은 자산이 두 행이면 편집 표에 반영할 때 충돌한다).
   - 미국 몫이 SPY 한 주 값(원화)보다 작거나 SPY를 읽을 수 없으면(환율 없음 등) 국내 상장 `360750`(TIGER 미국S&P500, 2만 원 안팎)으로 대신 채운다. 이 행은 `market: "kr"`이라 다음 평가의 시장 몫에서는 국내로 센다. 이 한계는 명세서에 적는다.
   - 그것도 읽을 수 없는 금액은 원화 현금에 남기고 `unplaced`(`reason: "no_growable"`)에 쓴다.
9. 2단계 집중 완화에서 지수 ETF 칸은 한도 근접(90%) 규칙으로 빠지지 않는다. 그래서 다른 주식 칸이 모두 빠져도 지수 ETF가 있으면 그 칸이 받고, 원화 현금 경로(허용 폭 안)는 지수 ETF도 없을 때만 쓴다. 2단계가 지수 ETF를 새로 사지는 않는다(1단계가 붙인 칸과 가진 칸만 받는다).
10. **응답**에 `fill_mode`를 넣는다. 실제로 쓴 모드(`core`/`hybrid`/`stock`)이고, 주식이 모자라지 않아 채우기가 없으면 `null`이다. `method`에는 새 토큰을 붙이지 않는다. 모드는 알고리즘이 아니라 사용자 선택이고 응답의 `fill_mode`가 기록한다. 카드를 담으면 지금처럼 `erc@1`이 붙는다.
11. `propose_holdings`의 파이썬 기본값은 `fill_mode="stock"`이다. `auto` 기본은 API 직렬화기에서만 준다. 그래서 `simulation/engine.py`(성과 화면 시뮬레이션)의 결과는 바뀌지 않는다. 시뮬레이션을 새 모드로 다시 돌리는 일은 후속이다.

## Global Constraints

- 서비스 화면·문구는 매수·매도 신호나 '저평가·고평가' 판정을 내지 않는다. 위험은 등급·비율·원화 금액으로 보인다(CLAUDE.md).
- 한도 비교는 `calc.TOL`(1e-9)과 '넘는다'(`>`)로 판정한다(명세서 4.3).
- 주석은 코드만 봐서 모를 이유만, 한글로, 명세서 절 번호와 함께 단다(CLAUDE.md '코드 주석').
- 커밋은 `<타입>(<영역>): <한글 요약>`이고 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 단다. 한 커밋에 한 가지 일만 담는다.
- 백엔드 테스트: `cd backend; POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python.exe manage.py test --noinput risk`(docker postgres 127.0.0.1:5432)
- 프론트 테스트·빌드: `cd frontend; npm test`, `npm run build`
- 루트의 다른 미추적 파일과 `data/`는 건드리지 않는다.

## Review Focus

1. **이미 069500·SPY를 가진 포트폴리오에서 `core`**: 새 행 없이 그 행의 수량만 늘어야 한다(Task 3 `test_core_grows_held_index_row`).
2. **미국 몫이 SPY 한 주보다 작을 때**: 360750으로 채워 원화 현금에 통째로 남지 않아야 한다(Task 3 `test_core_small_us_budget_uses_360750`).
3. **레버리지·인버스 broad ETF**(`122630`, `TQQQ`): 한도 제외 대상이 아니라 경고가 그대로 나와야 한다(Task 1 `test_leveraged_index_keeps_limits`).
4. **지수 ETF 100% 포트폴리오**: 자산·묶음 경고는 없고 σ_p가 목표를 넘으면 `sigma_over_target`은 나와야 한다(Task 1 `test_index_only_portfolio_has_no_limit_warnings`).
5. **`core`에 후보에 없는 카드를 보낸 요청**: 400이 아니라 카드를 무시한 200이어야 한다(Task 3 `test_core_ignores_invalid_cards`).

---

### Task 1: 지수 ETF 한도 제외 판정(evaluate 경고)

**Files:**
- Modify: `backend/risk/profiles.py`: `BROAD_INDEX`, `INDEX_GROUP` 추가
- Modify: `backend/risk/groups.py`: `fallback_group`
- Modify: `backend/risk/calc.py`: `limit_view` 추가, `warnings`에 `ids` 매개변수
- Modify: `backend/risk/views.py`: `evaluate_holdings`, `propose_holdings`의 `warnings` 호출
- Modify: `docs/spec.md` 3.5 6번(대체 묶음 `asset-index`), 3.6 한도 문단, 4.3 evaluate `warnings`·`clusters` 설명
- Test: `backend/risk/tests/test_groups.py`, `backend/risk/tests/test_calc.py`, `backend/risk/tests/test_evaluate.py`

**Interfaces:**
- Produces:
  - `profiles.BROAD_INDEX: frozenset[tuple[str, str]]`: (market, symbol) 12개
  - `profiles.INDEX_GROUP = "asset-index"`
  - `calc.limit_view(risk_share: np.ndarray, ids: list[str]) -> tuple[np.ndarray, dict[str, float]]`: 자산 몫(`INDEX_GROUP` 칸은 0으로 바꾼 사본)과 `INDEX_GROUP`을 뺀 묶음별 합
  - `calc.warnings(result, assets, ids, profile, target_sigma, check_assets=None)`: `group_share` 인자를 `ids`로 바꾸고 안에서 `limit_view`를 부른다

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_groups.py::test_broad_index_etf_gets_index_group`: `fallback_group({"market": "kr", "symbol": "069500", "is_etf": True, "asset_class": "equity", "sector": None})` → `("asset-index", None)`. 같은 모양의 `122630`(레버리지) → `("asset-equity", None)`.
  - `test_groups.py::test_broad_index_matches_category_csv`: `Path(settings.BASE_DIR).parent / "pipelines/collect/etf_category.csv"`가 없으면 `skipTest`. 있으면 `broad == "true" and leveraged == "false"`인 (market, symbol) 집합이 `BROAD_INDEX`와 같다.
  - `test_calc.py::test_limit_view_drops_index_group`: `limit_view(np.array([0.5, 0.3, 0.2]), ["asset-index", "g1", "g1"])` → 자산 몫 `[0, 0.3, 0.2]`, 묶음 `{"g1": 0.5}`.
  - `test_calc.py::test_warnings_skip_index_rows_and_group`: 위험 기여 `[0.7, 0.3]`, ids `["asset-index", "g1"]`, 중립형, `check_assets=True` → `asset_over_limit`·`cluster_over_limit` 없음.
  - `test_evaluate.py::test_index_only_portfolio_has_no_limit_warnings`: 069500만 가진 요청. `warnings`에 `asset_over_limit`·`cluster_over_limit`가 없고, 지수 σ를 목표보다 크게 둔 픽스처라 `sigma_over_target`은 있다. `clusters`에 `cluster_id == "asset-index"` 행이 있다.
  - `test_evaluate.py::test_leveraged_index_keeps_limits`: 122630(σ 높게) + 작은 주식 4개 → `asset_over_limit`에 122630이 있다.

- [ ] **Step 2: 실패 확인**
  Run: `cd backend; POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python.exe manage.py test --noinput risk.tests.test_groups risk.tests.test_calc risk.tests.test_evaluate`
  Expected: 새 테스트가 ImportError(`BROAD_INDEX`, `limit_view`)나 assertion으로 FAIL

- [ ] **Step 3: 구현**
  - `profiles.py`: `BROAD_INDEX`는 정한 것 2의 12개다. 주석에 분류표 경로와 레버리지·인버스를 뺀 이유를 단다.
  - `fallback_group`: ETF·현금 분기에서 (market, symbol)이 `BROAD_INDEX`면 `(INDEX_GROUP, None)`이다. 군집 표에 붙은 ETF는 이 함수에 오지 않는다. broad ETF는 군집에 붙지 않으므로(명세서 3.5 ETF 배정) 늘 여기로 온다.
  - `warnings`는 `limit_view`의 두 값으로 자산·묶음 한도를 본다.
  - 호출하는 두 곳:
    - evaluate: `warnings(result, assets, ids, ...)`
    - proposal: `remaining = warnings(after, book.assets, book.ids, ...)`
  - 화면용 `clusters` 목록과 `cluster_share`는 그대로 둔다(지수 묶음도 보인다).

- [ ] **Step 4: 통과 확인**: Step 2 명령 → PASS. 이어서 `risk` 전체 → OK

- [ ] **Step 5: 명세서 고치고 커밋**
  - 명세서: 3.6 '자산 위험 기여 한도·군집 한도' 문단에 '시장 전체 지수 ETF(정한 것 2의 목록, 대체 묶음 `asset-index`)는 두 한도 판정에서 빼고 σ_p·자산군 비율에는 넣는다'와 그 이유(시장 전체를 담아 이미 분산됨, 레버리지·인버스는 제외)를 쓴다. 3.5 6번과 4.3의 `clusters`에 `asset-index`를 적는다.
  - `git commit -m "feat(backend): 시장 전체 지수 ETF를 자산·묶음 한도 판정에서 제외"`

### Task 2: 조정안·카드 한도 검사의 지수 ETF 제외

**Files:**
- Modify: `backend/risk/proposal.py`: `_worst`, `concentrate`
- Modify: `backend/risk/curation.py`: `limits_ok`
- Modify: `docs/spec.md` 3.6 2번(받는 칸 규칙)
- Test: `backend/risk/tests/test_proposal.py`, `backend/risk/tests/test_curation.py`

**Interfaces:**
- Consumes: `calc.limit_view`, `profiles.INDEX_GROUP` (Task 1)
- Produces: 시그니처 변경 없음

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_proposal.py::ConcentrateTests::test_index_cell_is_never_target`: ids `["asset-index", "g1", "g2", "g3", "cash"]`이고 지수 칸 위험 기여가 자산 한도를 크게 넘는 비중이다. `_worst` → 지수 칸(0번)을 고르지 않는다(나머지가 한도 안이면 `None`).
  - `test_proposal.py::ConcentrateTests::test_index_cell_receives_when_peers_near_limit`: 넘치는 주식 g1과 지수 칸, 군집 한도 90%에 닿은 다른 주식 g2가 있다. `concentrate` 뒤 g1이 줄어든 몫이 지수 칸으로 가고, 원화 현금 칸은 그대로이며, g2는 늘지 않는다.
  - `test_curation.py::test_limits_ok_ignores_index_group`: 보유 지수 칸의 위험 기여가 군집 한도를 넘는 상태에서 작은 후보를 넣어도 `limits_ok`가 `True`다.

- [ ] **Step 2: 실패 확인**
  Run: `... manage.py test --noinput risk.tests.test_proposal risk.tests.test_curation`
  Expected: 새 테스트 3개 FAIL

- [ ] **Step 3: 구현**
  - `_worst`: `shares`와 묶음 합을 `limit_view`에서 얻는다.
  - `concentrate`: 받는 칸 거르기의 `shares`·`near`를 `limit_view`로 바꾼다. `near.get(ids[n], 0.0)`으로 지수 묶음은 0이다. 그래서 지수 칸은 90% 규칙으로 빠지지 않고, 다른 칸이 모두 빠져도 `pool > TOL`이라 지수 칸이 받는다. 현금 경로의 조건은 바꾸지 않는다.
  - `limits_ok`: 묶음 검사와 자산 검사가 `limit_view(r.risk_share, ids)`를 쓴다. `base_shares`는 부르는 쪽이 준 값 그대로다.
  - docstring 한 줄: '지수 ETF 칸은 한도 대상이 아니라 받는 칸에서 빠지지 않는다(명세서 3.6 2번)'.

- [ ] **Step 4: 통과 확인**: Step 2 명령 → PASS. `risk` 전체 → OK

- [ ] **Step 5: 명세서 고치고 커밋**
  - 명세서 3.6 2번: '지수 ETF(`asset-index`)는 줄일 대상이 아니고, 받는 칸 규칙(90%)으로 빠지지 않는다. 다른 주식이 모두 빠지면 지수 ETF가 받고, 원화 현금 경로는 같은 자산군에 받을 지수 ETF도 없을 때만 쓴다'.
  - `git commit -m "feat(backend): 집중 완화와 카드 한도 검사에서 지수 ETF 제외"`

### Task 3: 채우기 모드(`fill_mode`)

**Files:**
- Modify: `backend/risk/profiles.py`: `HYBRID_CARD_SHARE = 0.30`, `AUTO_MIN_CARDS = 2`, `US_INDEX_FALLBACK = ("kr", "360750")`, `FILL_MODES = ("auto", "core", "hybrid", "stock")`
- Modify: `backend/risk/serializers.py`: `ProposalSerializer.fill_mode`
- Modify: `backend/risk/views.py`: `proposal`, `propose_holdings`, `_add_benchmark_bonds` → `_add_benchmark`
- Modify: `docs/spec.md` 3.6 1번, 4.3 proposal 요청·응답
- Test: `backend/risk/tests/test_proposal_api.py`

**Interfaces:**
- Consumes: Task 1·2의 한도 제외(지수 ETF 칸이 카드 한도 검사를 막지 않는다)
- Produces:
  - `propose_holdings(holdings, profile_key, base=None, prev=None, cards=None, fill_mode="stock") -> dict`. 응답에 `"fill_mode": "core" | "hybrid" | "stock" | None`
  - `_add_benchmark(book: _Book, need: float, shares: dict, etfs: dict[str, str], group: str, n0: int) -> tuple[float, bool]`: (못 붙인 금액, 새 행을 붙였는지). 가진 칸(`n < n0`에서 같은 market·symbol)이면 그 칸 금액을 늘리고 원화 현금 칸에서 뺀다. 채권 호출은 `etfs=BOND_ETF, group="bond"`, 지수는 `etfs=INDEX_ETF, group="stock"`이다.
  - `ProposalSerializer.fill_mode = ChoiceField(FILL_MODES, default="auto")`

- [ ] **Step 1: 기존 테스트를 `stock` 모드로 고정**
  `ProposalApiTests.post`가 `{"fill_mode": "stock", **extra}`를 보낸다. 주석: '이 클래스는 카드 채우기(stock) 동작을 본다. 다른 모드는 FillModeApiTests'. `TOP_KEYS`에 `"fill_mode"`를 넣는다.

- [ ] **Step 2: 실패하는 테스트 쓰기**: 새 클래스 `FillModeApiTests(ProposalApiTests)`. `post`를 다시 정의해 `fill_mode` 기본값을 넣지 않는다(물려받으면 모두 `stock`이 된다). 주식이 모자란 기본 요청은 '주식 0 + 채권 30만 + 원화 70만', 중립형이다.
  - `test_default_is_auto`: `fill_mode` 없이 보낸 응답의 `fill_mode`가 `"core"`나 `"hybrid"`다.
  - `test_core_fills_with_index_etf`: `fill_mode="core"` → 새 행 `069500`의 금액 ≈ `fill["stock"]`(한 주 값 안), `cards == []`, `alternatives == []`, `fill_mode == "core"`, `allocation_off` 없음.
  - `test_core_grows_held_index_row`: 069500을 이미 가진 요청 → `assets`에 `069500` 행이 하나이고 `quantity_after > quantity_before`이다.
  - `test_core_ignores_invalid_cards`: `fill_mode="core"`, `cards=[{"market": "kr", "symbol": "ZZZ"}]` → 200, `cards == []`.
  - `test_core_small_us_budget_uses_360750`: `make_fx()`, `make_index_etfs(("kr", "us"))`, SPY 종가를 미국 몫보다 크게(한 주 2백만 원 상당), `360750` 인스트루먼트(2만 원)를 만들고 미국 주식을 가진 요청 → 새 행에 `360750`이 있고 `SPY`는 없다.
  - `test_hybrid_splits_70_30`: 카드 후보 4개(서로 다른 묶음·가지, 1천 원) → `fill_mode="hybrid"`. 카드 금액 합이 `0.3 × fill["stock"]` 이하(카드 한 주 값 안)이고, 지수 ETF 행 금액이 나머지다. `method`에 `erc@1`이 있다.
  - `test_auto_picks_hybrid_when_two_cards_fit`: 위와 같은 후보, `fill_mode` 없음 → `fill_mode == "hybrid"`, `len(cards) >= 2`.
  - `test_auto_picks_core_when_cards_too_expensive`: 후보 한 주 값이 `0.3 × S`의 절반보다 크게(둘을 못 산다) → `fill_mode == "core"`, `cards == []`.
  - `test_fill_mode_null_without_stock_shortage`: `template_rows()` → `fill_mode is None`.
  - `test_invalid_fill_mode`: `fill_mode="all_in"` → 400, `fill_mode` 필드 오류.
  - `test_concentration_sends_to_index_etf`: Task 2와 같은 상황을 API로 만든다. 주식이 모자라 `core`가 069500을 붙이고, 넘치는 묶음의 줄인 몫이 069500으로 가며 원화 현금 비율이 허용 폭 안이다(`allocation_off` 없음).

- [ ] **Step 3: 실패 확인**
  Run: `... manage.py test --noinput risk.tests.test_proposal_api`
  Expected: 새 테스트가 FAIL(`fill_mode` 키 없음 등). 기존 테스트는 PASS

- [ ] **Step 4: 구현**
  - `proposal` 뷰가 `fill_mode=s.validated_data["fill_mode"]`를 넘긴다.
  - `propose_holdings`:
    - `cards`를 검사하는 블록(400)과 `ranked_candidates`는 `fill_mode != "core"`일 때만 돈다(정한 것 7).
    - `build` 안 주식 채우기는 아래 순서다.
      1. S = `t.fill.get("stock", 0)`.
      2. 모드를 정한다. `auto`면 `_bundle_cards`를 시험용 장부(`build` 처음과 같은 방법으로 새로 만든 `_Book`)에 `HYBRID_CARD_SHARE × S`로 돌린다. 담긴 카드가 `AUTO_MIN_CARDS` 이상이면 `hybrid`이고 그 장부와 결과를 그대로 쓴다. 아니면 `core`다.
      3. 카드 몫 = `{"core": 0, "hybrid": HYBRID_CARD_SHARE × S, "stock": S}`. 0보다 크면 `_bundle_cards`로 담는다(`auto`→`hybrid`면 2에서 담은 것).
      4. 남은 금액: `stock`이면 지금처럼 `grow`이고, `core`·`hybrid`면 `_add_benchmark(book, left, alloc.shares, INDEX_ETF, "stock", n0)`이다. 못 붙인 금액은 `unplaced`(`no_growable`)에 쓴다.
    - `_Plan`에 `fill_mode`를 싣는다(S ≤ TOL이면 `None`). 응답 최상위에 `"fill_mode"`를 넣는다.
    - `build`는 `check_assets` 때문에 두 번 불릴 수 있다. 두 번째도 같은 규칙으로 다시 정한다(결정적이다).
  - `_add_benchmark`: `_add_benchmark_bonds`를 일반화한다.
    - 시장 몫이 0보다 큰 시장마다 `need × 몫 / 몫 합`을 나눈다.
    - `group == "stock"`이고 미국 금액이 SPY 한 주 원화 값보다 작거나 SPY를 읽지 못하면(`ValidationError`·`Unavailable`) `US_INDEX_FALLBACK`을 읽어 그 칸에 넣는다.
    - 가진 칸이면 `book.values[n] += amount; book.values[book.cash] -= amount`이다. 아니면 `book.add(..., fallback_group(a)[0], group, amount)`이다. 지수 ETF는 `asset-index` 묶음을 받는다.
    - 시장마다 따로 읽어, 한 시장을 못 읽어도 다른 시장은 붙는다.
  - 새 행에 지수 ETF가 붙으면 기준 채권처럼 대체 묶음이라 `sector_fallback`이 붙는다. 지금의 `plan.benchmark` 판정을 '`_add_benchmark`가 새 행을 붙였는지'로 넓힌다.

- [ ] **Step 5: 통과 확인**: `risk` 전체 → OK. 이어서 백엔드 전체 `manage.py test --noinput` → OK(시뮬레이션 테스트가 파이썬 기본값 `stock`으로 그대로인지 함께 확인된다)

- [ ] **Step 6: 명세서 고치고 커밋**
  - 명세서 3.6 1번 '주식이 모자라면' 문장을 모드별로 다시 쓴다(`core`/`hybrid`/`stock`/`auto` 규칙, 지수 ETF 시장 몫 배분, 가진 행 늘리기, 360750 대체와 그 시장 몫 한계).
  - 4.3 proposal 요청에 `fill_mode`(기본 `auto`, 그 밖 값은 400 `fields.fill_mode`, `core`면 `cards` 무시), 응답에 `fill_mode`(`null` 조건)를 쓴다. 예시 JSON에도 넣는다.
  - `git commit -m "feat(backend): 조정안 채우기 모드 core·hybrid·auto 추가"`

### Task 4: 화면의 core↔hybrid 토글과 지수 묶음 표시

**Files:**
- Modify: `frontend/src/stores/portfolio.js`: `fillMode` 상태, `setFillMode`, `propose` 본문
- Modify: `frontend/src/components/portfolio/ProposalPanel.vue`: 토글, 낡은 '위험 종목' 꼬리표 제거
- Modify: `frontend/src/copy.js`: `GROUP_NAMES.index`, `FILL_MODE_TEXT`
- Modify: `frontend/src/portfolio.js`: `INDEX_GROUP`, `clusterBars`의 `exempt`
- Modify: `frontend/src/components/portfolio/ClusterAllocation.vue`: 지수 묶음은 빨간 표시를 하지 않고 캡션에 한 줄을 단다
- Modify: `docs/spec.md` 5.3의 6·7·8번
- Test: `frontend/src/stores/portfolio.test.js`, `frontend/src/portfolio.test.js`, `frontend/src/copy.test.js`

**Interfaces:**
- Consumes: 응답 `fill_mode`(Task 3), 묶음 ID `asset-index`(Task 1)
- Produces:
  - 스토어 `fillMode: 'core' | 'hybrid' | null`(null이면 `auto`로 보낸다), `setFillMode(mode)`
  - localStorage 키 `proposal.fillMode`
  - `clusterBars(...)`의 반환에 `exempt: boolean[]`

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `stores/portfolio.test.js::propose sends auto when no fill mode chosen`: 요청 본문 `fill_mode === 'auto'`.
  - `stores/portfolio.test.js::setFillMode stores choice and re-proposes without cards`: `setFillMode('core')` 뒤 localStorage `proposal.fillMode === 'core'`. 다음 요청 본문 `fill_mode === 'core'`이고 `cards`가 없다.
  - `stores/portfolio.test.js::ignores unknown stored fill mode`: localStorage에 `'stock'`이 있으면 `fillMode === null`(화면은 `core`·`hybrid`만 고른다).
  - `portfolio.test.js::clusterBars marks index group exempt`: `asset-index` 묶음의 `exempt`는 `true`, 다른 묶음은 `false`.
  - `copy.test.js`: `groupName({cluster_id: 'asset-index', name: null}) === '시장 지수 ETF'`.

- [ ] **Step 2: 실패 확인**
  Run: `cd frontend; npm test`
  Expected: 새 테스트 FAIL

- [ ] **Step 3: 구현**
  - 스토어:
    - `fillMode`는 `rememberedId`와 같은 `storage()` 방식으로 읽고, `core`·`hybrid`가 아니면 `null`이다.
    - `propose`는 `body.fill_mode = this.fillMode ?? 'auto'`이다.
    - `setFillMode(mode)`는 저장(실패하면 이번 창에서만, `theme.js`와 같은 try)한 뒤 `this.propose({ cards: null })`을 부른다. 모드를 바꾸면 고른 카드는 버린다.
  - `ProposalPanel.vue`:
    - 응답 `p.fill_mode`가 `core`·`hybrid`일 때만 채우기 칸 위에 두 버튼 토글을 둔다(`aria-pressed`, 계산 중 `disabled`). 라벨은 `FILL_MODE_TEXT`(`core: '지수 ETF로 채우기'`, `hybrid: '지수 ETF + 종목 카드'`)이다. 현재 값은 `p.fill_mode`(서버가 `auto`를 푼 결과)다.
    - `riskyKeys`와 늘리기 행의 `위험 종목` 꼬리표, 그 위 주석을 지운다. JMC-96 이후 2단계는 위험 종목을 받는 칸에서 빼므로 늘리기 행에 위험 종목이 들지 않는다.
  - `ClusterAllocation.vue`: `over`에 `&& !bars.exempt[i]`를 더한다. 지수 묶음이 있으면 캡션에 '시장 지수 ETF 묶음은 시장 전체에 나눠 담아 묶음 한도를 보지 않습니다.'를 더한다.
  - 문구는 매수·매도 권유가 아닌 사실 서술로 쓴다.

- [ ] **Step 4: 통과 확인**
  Run: `cd frontend; npm test; npm run build`
  Expected: 모든 테스트 PASS, 빌드 성공

- [ ] **Step 5: 명세서 고치고 커밋**
  - 명세서 5.3: 6번(묶음 막대의 지수 묶음 표시), 7번(토글: 보이는 조건, 저장 위치, 바꾸면 카드를 버리고 다시 계산), 8번(카드 묶음은 `hybrid`·`stock`에서만 보인다).
  - `git commit -m "feat(frontend): 조정안 채우기 모드 토글과 지수 ETF 묶음 표시 추가"`

### Task 5: 마무리 확인

- [ ] **Step 1: 전체 확인**
  - Run: `cd backend; POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python.exe manage.py test --noinput` → OK(678개 + 새 테스트)
  - Run: `cd frontend; npm test; npm run build` → PASS, 빌드 성공
- [ ] **Step 2: 명세서 grep**: `grep -n "지수 ETF\|fill_mode\|asset-index" docs/spec.md`로 3.5·3.6·4.3·5.3이 서로 같은 규칙을 말하는지 본다. 360750 대체의 한계(다음 평가에서 국내 몫으로 셈)가 3.6에 있는지 본다.
- [ ] **Step 3: 카드 갱신**: JMC-97의 완료 조건을 이 계획의 Task 1~4에 비춰 체크하고, '후속'에 '성과 시뮬레이션을 새 채우기 모드로 다시 돌리기'를 적는다.
