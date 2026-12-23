# 추천 API (JMC-57) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 추천 화면에 들어갈 재료가 API로 나온다. 큐레이션은 추천 점수 순, 보유하지 않은 가지 우선, 기준선을 지키는 수량으로 최대 5장을 낸다. 종목 상세·목록에는 추천 점수와 갈래 점수를 싣고, 평가 응답에는 보유 종목의 하락 전환을 싣는다. 근거 문장 목록과 금지어 검사도 만든다.

**Architecture:** 옛 큐레이션 커밋(JMC-51)을 cherry-pick해 후보 읽기·편입 후 상관 계산·API 뼈대를 살리고, 그 위에서 거르기·순위·수량을 바꾼다. 계산은 `risk/curation.py`의 DB 없는 함수(손계산 테스트)에 두고, DB 읽기는 `risk/candidates.py`, 응답 조립은 `risk/views.py`가 맡는다. 추천 점수 응답 모양은 `market/recommend.py` 한 곳에서 만들어 상세·목록·큐레이션이 같은 모양을 쓴다. 근거 문장은 프론트 `src/rationale.js` 한 곳에 둔다.

**Tech Stack:** Django 5 + DRF, numpy/pandas, PySpark 3.5(후보 배치), Vue 프로젝트의 node:test

**Spec:** `docs/superpowers/specs/2026-12-04-recommendation-score-design.md` 6.1·6.3·6.4·6.6(설계), `docs/spec.md` 3.5·3.6·3.9·4.2·4.3·5.3~5.5(명세서)

## Global Constraints

- 화면·응답 문구에 '매수', '매도', '저평가', '고평가', '사세요', '파세요'가 나오지 않는다(CLAUDE.md, 설계 3절 반목표).
- 따옴표(`"` `“` `”`)로 된 인용을 근거 문장에 넣지 않는다. 원문을 확인하지 않았으므로 "○○는 이런 모습을 '△△'로 보았습니다"처럼 풀어 쓴다(설계 6.4).
- 용어를 그대로 쓰지 않는다: "60일선" 대신 "최근 60일 평균 가격"(설계 6.4).
- 추천용 위험 점수 = 하락 0.25 · 유동성 0.25 · 재무 0.5 가중 평균 + 희석성 페널티(`s_event`), 상한 100(설계 6.1). 투자성향 상한 안정 60 / 중립 70 / 공격 80(설계 6.3 거르기 4번).
- 기준선: σ_p ≤ 목표 × 0.95(8/14/22%), 군집 위험 기여 ≤ 40/50/60%, 자산 위험 기여 ≤ 20/30/40%(자산 5개 이상일 때). 카드 상한 10/15/20%(설계 6.3 수량).
- 원화 현금에서 먼저 쓰고 모자란 몫은 새로 넣는 돈으로 본다(설계 6.3 '돈의 출처').
- 위험 점수(균등, 명세서 3.2)는 화면 표시만, 추천용 위험 점수는 거르기만 한다. 추천용 위험 점수는 저장하지 않는다(설계 6.1).
- 시장(`kr`/`us`)·통화 구분 필드는 줄이지 않는다(CLAUDE.md ponytail 예외).
- 명령 약어: `dc` = 저장소 루트에서 `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile batch --profile service`. 백엔드 테스트 `dc exec -T backend python manage.py test <앱>`, Spark 테스트 `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests -q`, 프론트 `npmd npm test`(`npmd` = `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/repo" -w /repo/frontend node:22-alpine`. 저장소 루트를 마운트하는 것은 Task 6 테스트가 `pipelines/spark/recommend_score.py`를 읽기 때문이다).
- 커밋은 `<타입>(<영역>): <요약>` 한글 요약, 마침표 없음, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## 이 계획에서 정한 것 (정훈의 판단, 설계 8절에 옮겨 적는다)

1. **목표 초과 판정선.** '이미 목표를 넘은 포트폴리오'(설계 6.3)는 `σ_before > 목표 × 0.95`로 본다. 목표(1.0배)로 두면 0.95~1.0배 사이 포트폴리오는 기준선 탐색에서 거의 모든 후보가 0주가 되어 카드가 비기 때문이다.
2. **이미 넘은 한도.** 넣기 전부터 한도를 넘은 자산·군집은 '넣은 뒤 그 값이 넣기 전보다 커지지 않으면' 통과로 본다. 그러지 않으면 집중 경고가 있는 포트폴리오에는 어떤 카드도 나오지 않는다.
3. **자산 5개.** 자산 한도를 볼지는 '요청 행 수 + 1(후보)'로 센다. 카드는 넣은 뒤의 포트폴리오를 판정하기 때문이다.
4. **추천용 위험 점수의 빈 갈래.** 명세서 3.2 총점처럼 값이 있는 갈래의 비중만으로 나눈다. 세 갈래가 모두 비면 거른다(위험을 모르는 종목).
5. **하락 전환 정보의 자리.** `POST /portfolio/evaluate`의 종목 행에 `trend_down`(`null` 또는 `{"ema": bool}`)을 단다. 편집 표가 이 응답으로 그려지기 때문이다. 화면에 어떻게 달지는 6단계에서 정한다(설계 9절 3번).
6. **후보 불러오기.** 정렬은 DB 값(추천 점수)만으로 먼저 하고, 시세·수익률은 정렬 순서대로 10개씩 불러온다(설계 6.3 고르기 9번: 전 후보를 계산하지 않는다).
7. **군집에 상위가 없을 때**(`cluster@1`, 로컬 DB가 지금 그렇다): 하위 군집 ID를 가지로 본다. 그러면 1단계가 '보유하지 않은 군집마다 하나'가 되고 2단계는 비어 옛 동작과 같아진다.

## Review Focus

1. **원화 현금만 있는 포트폴리오**(σ_before = 0): 후보 하나만 넣은 σ_p는 `w × σ_후보`이므로 카드 비중이 `min(카드 상한, 0.95 × 목표 ÷ σ_후보)`가 되어야 하고, 돈은 전부 현금에서 나간다 → Task 4 `test_cash_only_portfolio_sizes_by_target`, Task 5 `test_cash_only_portfolio_gets_cards`.
2. **원화 현금이 없는 포트폴리오**: 돈은 전부 새 돈(`cash_used_krw = 0`)이고 기존 자산 수량은 그대로여야 한다 → Task 4 `test_mix_without_cash_is_new_money`.
3. **1주 가격이 카드 상한 금액보다 비싼 후보**: 0주라 빼고, 같은 가지의 다음 후보가 그 자리를 받아야 한다 → Task 5 `test_expensive_candidate_falls_back_within_branch`.
4. **목표를 이미 넘은 포트폴리오**: σ_p를 낮추는 후보만 나오고 각 카드의 `sigma_after < sigma_before`여야 한다 → Task 5 `test_over_target_only_lowering`.
5. **후보의 시세가 1년 넘게 없거나 미국 환율이 없는 경우**: 그 후보만 빠지고 요청은 200이어야 한다 → Task 5 `test_candidate_without_price_is_skipped`(옛 테스트 유지).

---

### Task 1: 옛 큐레이션 커밋 가져오기

**Files:**
- Modify(cherry-pick): `backend/risk/groups.py`, `backend/risk/tests/fixtures.py`, `backend/risk/tests/test_groups.py`, `backend/config/urls.py`, `backend/config/settings.py`, `backend/risk/views.py`
- Create(cherry-pick): `backend/risk/curation.py`, `backend/risk/tests/test_curation.py`, `backend/risk/tests/test_curation_api.py`

**Interfaces:**
- Produces: `risk.groups.Candidate`, `risk.groups.curation_candidates(held_groups: set[str], held_assets: set[tuple[str, str]]) -> list[Candidate]`, `risk.curation.sigma_after(...)`, `risk.views.curation`, `CurationThrottle`(scope `curation`, `10/min`), URL `api/portfolio/curation`, 픽스처 `make_candidate(inst, cluster_id, rank, *, as_of=AS_OF)`.

- [ ] **Step 1: 백엔드 커밋 다섯 개를 순서대로 가져온다**

```bash
git cherry-pick 43aa3c3 72cf83d a733ff3 98527d2 61b58eb
```
`a733ff3`은 카드 대략 계획에 없지만 `61b58eb`가 그 커밋의 `curation` 뷰를 고치므로 함께 가져온다. 문서 커밋(`4098d51`, `96634c7`)과 프론트 커밋(`dad7e8c`, `e8dbe30`)은 가져오지 않는다(명세서는 Task 2~6에서 새로 쓰고, 화면은 6단계). 충돌이 나면 develop 쪽 코드를 살리고 큐레이션 부분만 더한다.

- [ ] **Step 2: risk 테스트가 모두 통과하는지 본다**

Run: `dc exec -T backend python manage.py test risk`
Expected: OK. 옛 큐레이션 테스트(`test_curation`, `test_curation_api`)도 통과한다.

커밋은 cherry-pick이 만든다. 따로 커밋하지 않는다.

---

### Task 2: 후보 표의 군집당 10개 자르기 없애기

**Files:**
- Modify: `pipelines/spark/cluster_candidates.py`
- Test: `pipelines/spark/tests/test_cluster_candidates.py`
- Modify: `docs/spec.md` 3.5 '후보' 문단, 4.2 `batch_cluster_candidate` 행

**Interfaces:**
- Produces: `cluster_candidates.candidates(clusters, scores)` — 조건을 넘는 핵심 소속 전부, `rank`는 군집마다 1부터(위험 점수 낮은 순, 같으면 종목 코드). 출력 열은 그대로.

- [ ] **Step 1: 테스트를 바꾼다**

`test_keeps_liquid_lowest_score_top10`을 `test_keeps_all_liquid_members`로 바꾼다: 종목 12개(유동성 통과 11개, `S12`만 `s_liquidity` 60)에서 결과가 11개, `rank == list(range(1, 12))`.

- [ ] **Step 2: 실패를 확인한다**

Run: `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_cluster_candidates.py -q`
Expected: FAIL (10개만 나온다)

- [ ] **Step 3: `TOP_N`과 `rank <= TOP_N` 거르기, `short_clusters` 로그를 뺀다**

`rank` 열은 남긴다(`batch_cluster_candidate` 스키마와 적재 코드가 쓴다). 자르지 않는 이유를 주석으로 남긴다: `# 설계 6.3 거르기 1번: 위험 점수 낮은 10개만 담으면 추천 점수가 그 안에서만 순서를 바꿔 방어주 쏠림이 돌아온다`. `rank`의 `SmallIntegerField`(32767)는 군집 크기(가장 큰 하위 군집이 대상의 8.6%)보다 충분히 크다.

- [ ] **Step 4: 통과를 확인한다**

Run: 같은 명령. Expected: PASS(전체 9개)

- [ ] **Step 5: 명세서를 고친다**

3.5 '후보': "위험 점수 낮은 순으로 10개 저장한다" → "모두 저장하고 `rank`는 위험 점수 낮은 순이다. 큐레이션이 추천 점수로 다시 줄 세우므로 자르지 않는다(설계 6.3 거르기 1번)". 괄호 안의 2026-12-01 후보 수 문장과 "10개보다 적은 군집" 문장은 뺀다. 4.2 `batch_cluster_candidate`의 `rank(군집마다 1~10)` → `rank(군집마다 1부터, 위험 점수 낮은 순)`.

- [ ] **Step 6: 커밋**

```bash
git add pipelines/spark/cluster_candidates.py pipelines/spark/tests/test_cluster_candidates.py
git commit -m "feat(model): 군집 후보를 10개로 자르지 않고 조건을 넘는 핵심 소속 전부 저장"
git add docs/spec.md
git commit -m "docs(docs): 군집 후보 자르기 제거를 명세서에 반영"
```

---

### Task 3: 추천 점수를 상세·목록·평가 응답에 싣기

**Files:**
- Create: `backend/market/recommend.py`
- Modify: `backend/market/queries.py`, `backend/market/views.py`, `backend/risk/views.py`(evaluate 행)
- Test: `backend/market/test_recommend.py`(새 파일), `backend/market/test_instruments.py`, `backend/risk/tests/test_evaluate.py`
- Modify: `docs/spec.md` 4.3(`GET /instruments`, `GET /instruments/{market}/{symbol}`, evaluate의 `assets[]` 설명)

**Interfaces:**
- Produces (`market/recommend.py`):
  - `BRANCHES: list[tuple[str, str]] = [("trend", "s_trend"), ("momentum", "s_momentum"), ("earnings", "s_earnings")]` — JMC-56이 갈래를 더하면 이 목록에만 넣는다.
  - `payload(rs: RecommendScore) -> dict` → `{"total", "branches": [{"key", "score"}], "situations": list[str], "ema", "as_of", "method"}`. `situations`는 문자열을 쉼표로 나눈 목록(빈 값은 `[]`), 갈래 값이 없으면 `score: null`로 남긴다.
  - `latest(instrument_ids: list[int]) -> dict[int, RecommendScore]` — 시장별 최신 추천 `as_of`의 행.
  - `trend_down(instrument_ids: list[int]) -> dict[int, bool]` — `situations`에 `ma_breakdown`이 있는 종목 → 그 행의 `ema`.
- Produces (`market/queries.py`): `recommend_as_of(market: str | None = None) -> dict` (`_latest_as_of(RecommendScore, "market:recommend_as_of", market)`, 비어도 예외 없이 `{}`).

- [ ] **Step 1: 테스트를 쓴다**

`market/test_recommend.py`:
```python
def test_payload_splits_situations_and_keeps_null_branch(self):
    rs = make_recommend(inst, total=72.5, s_trend=80.0, s_momentum=65.0, s_earnings=None,
                        situations="ma_breakout,earnings_growth", ema=False)
    assert payload(rs) == {"total": 72.5, "branches": [{"key": "trend", "score": 80.0},
        {"key": "momentum", "score": 65.0}, {"key": "earnings", "score": None}],
        "situations": ["ma_breakout", "earnings_growth"], "ema": False, "as_of": "2026-11-17", "method": "rec3@1"}

def test_payload_empty_situations(self):   # situations=None → []
def test_latest_uses_market_latest_as_of(self):   # 옛 as_of 행은 무시
def test_trend_down_only_breakdown(self):   # "ma_breakdown" 있는 종목만, ema 값 그대로
```
`market/test_instruments.py`: 상세 응답에 `recommend` 키(행이 있으면 위 payload, 없으면 `None`), 목록 행마다 `recommend` 키. `risk/tests/test_evaluate.py`: 종목 행에 `trend_down`(`None` 또는 `{"ema": True}`), 현금 행에는 키가 없다. 기존 키 집합 검사가 있으면 `trend_down`을 더한다.

픽스처 `make_recommend(inst, *, as_of=AS_OF, total=50.0, s_trend=50.0, s_momentum=50.0, s_earnings=50.0, ema=False, situations=None, method="rec3@1")`를 `market/fixtures.py`(market 테스트가 쓰는 곳, `make_stock` 옆)에 두고, `risk/tests/fixtures.py`는 그것을 가져와 다시 내보낸다(`from market.fixtures import make_recommend`). 두 픽스처의 `AS_OF`가 다르면 `as_of`를 호출하는 쪽에서 넘긴다.

- [ ] **Step 2: 실패를 확인한다**

Run: `dc exec -T backend python manage.py test market risk.tests.test_evaluate`
Expected: FAIL (`market.recommend` 없음)

- [ ] **Step 3: `market/recommend.py`, `queries.recommend_as_of`를 만들고 상세·목록·evaluate에 붙인다**

- 상세: 응답에 `"recommend": payload(rs) or None`. ETF·대상 밖 종목은 행이 없어 `null`이다.
- 목록: 페이지를 자른 뒤 그 페이지 종목만 `latest()`로 한 번 읽어 행마다 `"recommend"`를 단다(쿼리 1개 추가).
- evaluate: `evaluate_holdings`에서 종목 행의 `instrument_id`로 `trend_down()`을 한 번 부르고 `row["trend_down"] = {"ema": e}` 또는 `None`. 30자산 300ms 기준(명세서 3.4)을 지키도록 쿼리 하나만 더한다.

- [ ] **Step 4: 통과를 확인한다**

Run: `dc exec -T backend python manage.py test market risk`
Expected: OK

- [ ] **Step 5: 명세서 4.3을 고친다**

- `GET /instruments` 행 설명에 `recommend`(3.9의 총점·갈래 목록·상황 키, 없으면 `null`)를 더한다.
- `GET /instruments/{market}/{symbol}` 응답에 `recommend`를 더하고 예시 JSON을 붙인다:
```json
"recommend": {"total": 72.5, "branches": [{"key": "trend", "score": 80.0}, {"key": "momentum", "score": 65.0},
  {"key": "earnings", "score": null}], "situations": ["ma_breakout", "earnings_growth"], "ema": false,
  "as_of": "2026-12-01", "method": "rec3@1"}
```
  갈래는 목록이라 갈래가 늘어도 모양이 그대로라고 적는다. 추천 `as_of`는 위험 점수 `as_of`와 다를 수 있다고 적는다.
- evaluate `assets[]` 설명에 `trend_down`(3.9 `ma_breakdown`, 6단계에서 표시 위치를 정함)을 더한다.

- [ ] **Step 6: 커밋**

```bash
git add backend/market backend/risk/views.py backend/risk/tests
git commit -m "feat(backend): 종목 상세·목록에 추천 점수와 평가 응답에 하락 전환 추가"
git add docs/spec.md
git commit -m "docs(docs): 추천 점수 응답 필드를 명세서 4.3에 반영"
```

---

### Task 4: 수량·기준선 계산 함수 (DB 없음)

**Files:**
- Modify: `backend/risk/profiles.py`, `backend/risk/curation.py`
- Test: `backend/risk/tests/test_curation.py`

**Interfaces:**
- Consumes: `risk.calc.portfolio_risk`, `group_risk_share`, `correlation`, `TOL`; Task 1의 `sigma_after`의 상관 계산 부분.
- Produces (`risk/profiles.py`): `Profile(target_sigma, asset_limit, cluster_limit, rec_risk_cap: int, card_cap: float)`. `score_cap`(옛 큐레이션 상한 40/60/80)은 지운다.
  `stable(0.08, 0.20, 0.40, 60, 0.10)`, `neutral(0.14, 0.30, 0.50, 70, 0.15)`, `aggressive(0.22, 0.40, 0.60, 80, 0.20)`.
- Produces (`risk/curation.py`. 옛 `WEIGHT`·`pick`·`sigma_after`는 `risk/views.py`가 아직 가져다 쓰므로 이 Task에서는 남기고 Task 5에서 지운다):
  - `TARGET_MARGIN = 0.95`, `LIMIT = 5`
  - `rec_risk_score(s_drawdown, s_liquidity, s_financial, s_event) -> float | None`
  - `joint_corr(corr_held: np.ndarray, returns: pd.DataFrame, cand_returns: pd.Series) -> np.ndarray | None` — 옛 `sigma_after`의 상관 부분(보유 블록은 evaluate 값 고정, PSD가 아니면 `None`).
  - `amount_for_weight(values: np.ndarray, cash: int | None, w: float) -> float` — 편입 후 후보 비중이 `w`가 되는 원화 금액. `C` = 원화 현금(없으면 0), `T` = 합계: `w·T ≤ C`이면 `w·T`, 아니면 `w·(T − C) ÷ (1 − w)`.
  - `mix(values: np.ndarray, cash: int | None, amount: float) -> Mix` — `Mix(weights: np.ndarray (n+1, 후보가 끝), total: float, cash_used: float)`. 현금에서 `min(amount, C)`를 빼고 나머지는 새 돈으로 합계를 늘린다.
  - `max_weight(ok: Callable[[float], bool], cap: float, tol: float = 1e-4) -> float` — `ok(cap)`이면 `cap`, 아니면 `[0, cap]` 이분 탐색으로 `ok`가 참인 가장 큰 값(`ok(0)`은 참이라고 본다).
  - `min_sigma_weight(sigma_at: Callable[[float], float], cap: float, tol: float = 1e-4) -> float` — `[0, cap]` 삼분 탐색(σ_p는 이 경로에서 볼록하다: 비중이 `w`에 대해 구간별 일차식이다).
  - `size_card(values: np.ndarray, cash: int | None, sigmas: np.ndarray, corr: np.ndarray, ids: list[str], price_krw: float, profile: Profile, check_assets: bool, sigma_before: float) -> Sized | None` — `sigmas`·`corr`·`ids`는 n+1(후보가 끝). `Sized(quantity: int, amount: float, cash_used: float, weight: float, sigma_after: float)`.
  - `select(ordered: list, held_branches: set[str], try_card: Callable[[object], dict | None], limit: int = LIMIT) -> list[dict]` — `ordered`의 원소는 `.branch`와 `.cluster_id`를 가진다.

`size_card` 규칙(위 '이 계획에서 정한 것' 1~2번 포함):
- 넣기 전 값: `base = portfolio_risk(values ÷ T, sigmas[:n], corr[:n, :n], T)`의 자산·군집 위험 기여.
- `within(weights, check_sigma)`: (check_sigma면) `σ_p ≤ 목표 × 0.95 + TOL`, 군집마다 `share ≤ max(군집 한도, 넣기 전 share) + TOL`(후보의 새 군집은 넣기 전 0), `check_assets`면 자산마다 같은 규칙(후보는 `≤ 자산 한도`).
- `sigma_before ≤ 목표 × 0.95 + TOL`(목표 안): `w = max_weight(lambda w: within(mix(...amount_for_weight(w)).weights, True), card_cap)`.
- 목표 초과: `w = min_sigma_weight(σ_p(w), card_cap)`.
- `quantity = floor(amount_for_weight(w) ÷ price_krw + 1e-9)`. 0이면 `None`.
- 그 수량으로 `mix`를 다시 만들고 판정한다. 목표 안이면 `within(..., True)`, 초과면 `σ_p < sigma_before − TOL`이고 `within(..., False)`. 실패하면 `None`(군집·자산 위험 기여는 비중에 단조가 아니어서 내림한 끝점을 다시 본다, 설계 8절).

`select` 규칙(설계 6.3 고르기 7·8번): 1단계는 `ordered`에서 `branch ∉ held_branches`인 후보를 차례로 `try_card`에 넣어, 카드가 나온 가지는 다시 받지 않는다. 5장이 안 차면 2단계로 `branch ∈ held_branches`인 후보를 같은 방식으로, 하위 군집(`cluster_id`)마다 하나씩 받는다. `limit`장이 되면 바로 멈춘다(그 뒤 후보는 `try_card`를 부르지 않는다).

- [ ] **Step 1: 테스트를 쓴다** (`test_curation.py`의 옛 `PickTests`·`SigmaAfterTests`를 지우고 `HeldCorrelationTests`는 `joint_corr`로 옮긴다)

```python
def test_rec_risk_score_weights_and_penalty():
    assert rec_risk_score(40, 20, 60, 7.4) == pytest.approx(0.25*40 + 0.25*20 + 0.5*60 + 7.4)
def test_rec_risk_score_renormalizes_missing():   # s_financial None → (40*0.25 + 20*0.25) / 0.5
def test_rec_risk_score_caps_100_and_all_missing_none()

def test_amount_for_weight_from_cash():          # values [900, 100], cash=1, w=0.1 → 100 (전부 현금)
def test_amount_for_weight_needs_new_money():    # values [900, 100], cash=1, w=0.2 → 0.2*900/0.8 = 225
def test_mix_without_cash_is_new_money():        # cash=None, amount 100 → total 1100, cash_used 0, 기존 900/1100
def test_mix_weights_sum_to_one()

def test_max_weight_returns_cap_when_ok():
def test_max_weight_finds_boundary():            # ok = w <= 0.0731 → |결과 − 0.0731| < 1e-4
def test_min_sigma_weight_convex():              # σ(w) = (w − 0.06)² + 0.1 → 0.06

def test_size_card_within_target_hits_sigma_line():
    # 보유 1종목(σ 0.10) + 원화 현금, 후보 σ 0.30 상관 0, 중립형(목표 14%, 카드 15%): 결과 σ_after ≤ 0.133 + 1e-9
def test_cash_only_portfolio_sizes_by_target():
    # 원화 현금 1000만 원만, 후보 σ 0.40, 중립형: w = 0.95*0.14/0.40 = 0.3325 > 카드 상한 → w = 0.15,
    # 주가 1만 원이면 quantity 150, cash_used 1_500_000, sigma_after = 0.15*0.40
def test_size_card_zero_share_is_none():         # 1주 가격 > 카드 상한 금액 → None
def test_size_card_over_target_needs_lower_sigma():
    # σ_before가 목표 × 0.95를 넘고 후보가 σ를 올리기만 하면 None, 낮추면 sigma_after < sigma_before
def test_size_card_allows_preexisting_cluster_excess_if_not_worse()

def test_select_new_branches_first_one_each():
    # ordered: A(gp-1,g-1), B(gp-1,g-2), C(gp-2,g-3), D(gp-9 보유,g-9b) → 1단계 A, C; 2단계 D
def test_select_falls_back_within_branch():      # try_card(A) None → 같은 가지 B가 받는다
def test_select_stops_at_limit():                # 7개 가지 → try_card는 5번만 불린다
```

- [ ] **Step 2: 실패를 확인한다**

Run: `dc exec -T backend python manage.py test risk.tests.test_curation`
Expected: FAIL (`rec_risk_score` 등 없음)

- [ ] **Step 3: `profiles.py`와 `curation.py`를 위 Interfaces대로 바꾼다**

`profiles.py`의 `Profile` 독스트링에 두 새 값이 설계 6.3의 초기값(백테스트로 확인할 값)이라고 적는다. `risk/tests/test_calc.py` 31~33행의 `Profile(…, 40)` 비교를 새 다섯 값으로 바꾼다. 옛 큐레이션 뷰의 `a["score"] > profile.score_cap`은 `profile.rec_risk_cap`으로 바꿔 둔다(Task 5에서 통째로 다시 쓴다).

- [ ] **Step 4: 통과를 확인한다**

Run: `dc exec -T backend python manage.py test risk.tests.test_curation risk.tests.test_calc`
Expected: OK. `risk.tests.test_curation_api`의 상한 테스트(`test_score_cap_by_profile`, 안정형 40 기준)는 Task 5 전까지 실패해도 된다.

- [ ] **Step 5: 커밋**

```bash
git add backend/risk/profiles.py backend/risk/curation.py backend/risk/views.py backend/risk/tests/test_curation.py backend/risk/tests/test_calc.py
git commit -m "feat(backend): 큐레이션 수량을 기준선 안 최대 비중으로 정하는 계산 추가"
```

---

### Task 5: 큐레이션 API 재작성

**Files:**
- Create: `backend/risk/candidates.py`
- Modify: `backend/risk/groups.py`(`Candidate`, `curation_candidates`), `backend/risk/views.py`(`curate_holdings`)
- Test: `backend/risk/tests/test_groups.py`, `backend/risk/tests/test_candidates.py`(새 파일), `backend/risk/tests/test_curation_api.py`
- Modify: `docs/spec.md` 3.5 '큐레이션', 3.6 표와 끝 문단, 4.3 `POST /portfolio/curation`

**Interfaces:**
- Consumes: Task 3의 `market.recommend.payload`, `latest`, `queries.recommend_as_of`, `queries.score_as_of`; Task 4의 전부.
- Produces:
  - `risk.groups.Candidate(market, symbol, instrument_id, cluster_id, cluster_name, parent_id, parent_name, method)`와 속성 `branch` (= `parent_id or cluster_id`). `rank`는 뺀다.
  - `risk.groups.curation_candidates(held_groups, held_assets) -> list[Candidate]` — 같은 기준일 `Cluster` 행에서 `parent_id`·`parent_name`도 읽는다. 정렬은 하지 않는다.
  - `risk.candidates.Ranked(cand: Candidate, score: float, grade: int | None, recommend: dict)`(Task 4의 `select`가 읽도록 `branch`·`cluster_id` 속성을 `cand`에서 넘겨준다)와 `ranked_candidates(held_groups, held_assets, profile) -> list[Ranked]`: 시장별 최신 `RiskScore`(`score_as_of`)·`RecommendScore`(`recommend_as_of`)를 한 번씩 읽어, `suspended`·`insufficient`·총점 없음·`rec_risk_score`가 `None`이거나 `> profile.rec_risk_cap`·추천 총점 없음을 빼고, 추천 총점 내림차순 → `market` → `symbol`로 줄 세운다.
  - `POST /portfolio/curation` 응답:

```json
{"as_of": {"kr": "2026-12-03", "us": "2026-12-02"}, "method": "har@1+lw@1+cluster@2+rec3@1",
 "sigma_before": 0.152, "over_target": true,
 "items": [{"market": "us", "symbol": "ED", "name": "Consolidated Edison", "currency": "USD",
            "cluster_id": "g-12", "cluster_name": "유틸리티 · ED, …", "parent_id": "gp-4", "parent_name": "유틸리티 · ED",
            "branch": "new", "score": 31.0, "grade": 2,
            "recommend": {"total": 78.4, "branches": [{"key": "trend", "score": 81.2}, {"key": "momentum", "score": 74.0},
                          {"key": "earnings", "score": null}], "situations": ["ma_breakout_volume"], "ema": true,
                          "as_of": "2026-12-02", "method": "rec3@1"},
            "price": 98.5, "quantity": 8, "amount_krw": 1103200, "cash_used_krw": 1000000, "new_money_krw": 103200,
            "weight": 0.118, "sigma_after": 0.141}]}
```
  `branch`는 1단계 카드면 `"new"`, 2단계면 `"held"`. `score`·`grade`는 균등 위험 점수(표시용). `over_target`은 `sigma_before > 목표 × 0.95`. 금액은 원 단위 정수.

`curate_holdings(holdings, profile_key)` 흐름: `_prepare` → `before` → 보유 묶음·보유 종목·보유 가지(`parents[g][0] or g`) → `ranked_candidates` → 정렬 순서대로 10개씩 `_load_candidates`(Task 1의 함수, 실패한 행만 빼고 다시 부름)로 불러오는 지연 로더 → `select(ranked, held_branches, try_card)`. `try_card`는 `joint_corr`(None이면 건너뜀) → `size_card`(n+1 배열, 후보 `ids`는 그 `cluster_id`, `check_assets = len(holdings) + 1 >= 5`) → 카드 dict. `method`에는 고른 카드의 예측·군집·추천 method를 더한다.

- [ ] **Step 1: 테스트를 쓴다**

`test_groups.py`의 `CurationCandidateTests`에 `parent_id`·`parent_name`·`branch`(상위가 없으면 `cluster_id`) 검사를 더하고, 순서 검사는 지운다(정렬은 `ranked_candidates`가 한다). 픽스처 `make_cluster(..., parent_id=, parent_name=)`를 쓴다.

`test_candidates.py`:
```python
def test_orders_by_recommend_total_then_market_symbol()
def test_excludes_suspended_insufficient_and_missing_scores()
def test_rec_risk_cap_by_profile():   # s_drawdown 80, s_liquidity 40, s_financial 70 → 65: 안정(60) 빠짐, 중립(70) 남음
def test_uses_latest_as_of_per_market()
```

`test_curation_api.py`(옛 테스트를 새 동작으로 바꾼다. 한 테스트에서 10번 넘게 부르면 `CurationThrottle`(분당 10회)에 걸리므로 테스트마다 `cache.clear()`가 setUp에 있는지 확인한다):
```python
TOP_KEYS = {"as_of", "method", "sigma_before", "over_target", "items"}
ITEM_KEYS = {"market", "symbol", "name", "currency", "cluster_id", "cluster_name", "parent_id", "parent_name",
             "branch", "score", "grade", "recommend", "price", "quantity", "amount_krw", "cash_used_krw",
             "new_money_krw", "weight", "sigma_after"}

def test_response_shape()                       # 키 집합, sigma_before == evaluate sigma_p, "rec3@1" in method
def test_sorted_by_recommend_score()            # 추천 총점 높은 후보가 먼저
def test_new_branch_before_held_branch()        # 보유 g-1(gp-1). 후보 g-2(gp-1, 총점 90), g-3(gp-2, 총점 60) → [g-3 new, g-2 held]
def test_held_cluster_excluded()                # 보유 하위 군집 g-1의 후보는 안 나온다
def test_rec_risk_cap_by_profile()
def test_quantity_respects_card_cap_and_cash_first()   # 중립형: weight ≤ 0.15, 현금이 충분하면 new_money_krw == 0
def test_cash_only_portfolio_gets_cards()
def test_expensive_candidate_falls_back_within_branch()   # 같은 가지 1위가 1주 1억 원 → 2위가 나온다
def test_over_target_only_lowering()            # over_target True, 모든 item sigma_after < sigma_before
def test_candidate_without_price_is_skipped()   # 옛 테스트 유지
def test_empty_cluster_table()                  # 옛 테스트 유지
def test_errors_like_evaluate()                 # 옛 테스트 유지
def test_same_request_same_items()              # 두 번 불러 items가 같다(결정적 정렬)
```
옛 `test_score_cap_by_profile`, `test_sorted_one_per_cluster_max_five`, `test_quantity`, `test_zero_quantity_falls_back_to_next_in_cluster`, `test_no_reduction_returns_empty`는 위 테스트로 대신하고 지운다.

- [ ] **Step 2: 실패를 확인한다**

Run: `dc exec -T backend python manage.py test risk`
Expected: FAIL (`risk.candidates` 없음, 응답 키 다름)

- [ ] **Step 3: `groups.py`, `candidates.py`, `views.curate_holdings`를 위 Interfaces대로 바꾼다**

`views.py`의 옛 `math.floor(p.total / 9 ...)`·`WEIGHT`·`pick`·`sigma_after` 사용을 지우고, `curation.py`에서도 그 셋을 지운다. 지연 로더의 묶음 크기 10에 이유 주석을 단다(`# 설계 6.3 고르기 9번: 전 후보의 수익률을 읽지 않는다. 카드 5장에 보통 한두 묶음이면 찬다`).

- [ ] **Step 4: 통과를 확인한다**

Run: `dc exec -T backend python manage.py test`
Expected: OK (전체)

- [ ] **Step 5: 커밋**

```bash
git add backend/risk
git commit -m "feat(backend): 큐레이션을 추천 점수 순·가지 우선·기준선 수량으로 재작성"
```

- [ ] **Step 6: 명세서를 고친다**

- 3.5 '큐레이션'을 설계 6.3의 거르기 1~4번·고르기 6~9번·수량 1~5번·돈의 출처·목표 초과 규칙으로 바꾸고, 위 '이 계획에서 정한 것' 1~4·6·7번을 넣는다. "추천 이유 문장은 넣지 않고" 문장은 "근거 문장은 `situations`로 프론트가 `rationale.js`에서 찾는다(5.5)"로 바꾼다.
- 3.6 표의 '큐레이션 점수 상한(40/60/80)' 열을 '추천용 위험 점수 상한(60/70/80)'과 '카드 상한(10/15/20%)' 두 열로 바꾸고, 표 아래에 "큐레이션도 같은 기준선(목표 × 0.95, 군집·자산 한도)으로 수량을 정한다"를 적는다.
- 4.3 `POST /portfolio/curation` 예시 JSON을 위 응답으로 바꾸고, 옛 `items` 설명 두 줄(감소폭 순, `평가액 ÷ 9`)을 새 규칙(정렬, `branch`, 금액 세 필드의 뜻, 0주·기준선 실패 후보는 다음 후보로, `items`가 5개보다 적을 수 있음)으로 바꾼다. 요청 한도 분당 10회를 적는다.

```bash
git add docs/spec.md
git commit -m "docs(docs): 큐레이션 규칙과 응답을 추천 점수 방식으로 명세서에 반영"
```

---

### Task 6: 근거 문장 목록과 금지어 검사

**Files:**
- Create: `frontend/src/rationale.js`, `frontend/src/rationale.test.js`
- Modify: `frontend/src/copy.js`(`BANNED_WORDS` 내보내기), `frontend/src/copy.test.js`(두 판정어 검사가 `BANNED_WORDS`를 쓰게)
- Modify: `docs/spec.md` 5.3 8번, 5.4, 5.5

**Interfaces:**
- Produces (`copy.js`): `BANNED_WORDS = ['좋', '나쁘', '안전', '싸', '비싸', '사라', '팔아', '매수', '매도', '저평가', '고평가', '사세요', '파세요']`.
- Produces (`rationale.js`):
  - `SITUATION_KEYS` — `pipelines/spark/recommend_score.py`의 `SITUATIONS`와 같은 순서.
  - `FACTS: Record<key, string | {ema: string, sma: string}>` — 풀어 쓴 사실. `ma_breakdown`만 `ema`로 갈린다(명세서 3.9).
  - `THEORIES: Array<{key, theory, who, year, text, info}>` — 상황 하나에 여러 이론.
  - `factText(key, { ema }) -> string`
  - `theoryFor(key, seed: string) -> {theory, who, year, text, info} | null` — `seed`(예: `"us:ED:2026-12-02"`)의 문자열 해시로 고른다. 같은 seed는 늘 같은 항목(새로고침해도 그대로), 날짜가 바뀌면 바뀔 수 있다.

문장(사실이 정한 문구라 계획에 그대로 둔다. 따옴표 인용 없이 풀어 쓴다):

| 키 | 사실 |
|---|---|
| `ma_aligned` | 최근 5일·20일·60일·120일 평균 가격이 짧은 기간부터 차례로 높게 놓여 있습니다. |
| `ma_breakout` | 최근 10거래일 안에 최근 60일 평균 가격 위로 올라섰습니다. |
| `ma_breakout_volume` | 최근 10거래일 안에 최근 가격에 무게를 더 둔 60일 평균 가격 위로 올라섰습니다. 최근 20일 거래량은 평소(60일 평균)의 1.5배 이상입니다. (자체 점검에서 고침: 늘 EMA60 판정) |
| `ma_breakdown` (`sma`) | 최근 10거래일 안에 최근 60일 평균 가격 아래로 내려섰습니다. |
| `ma_breakdown` (`ema`) | 최근 10거래일 안에 최근 가격에 무게를 더 둔 60일 평균 가격 아래로 내려섰습니다. |
| `momentum_12_1_high` | 최근 1년 주가 상승률(마지막 한 달 제외)이 같은 시장 종목 가운데 높은 편입니다. |
| `earnings_growth` | 최근 4개 분기 영업이익이 1년 전보다 늘었고, 늘어난 폭이 매출에 비해 큰 편입니다. |

| 키 | 이론 · 인물 · 연도 | 화면 문장(`text`) |
|---|---|---|
| `ma_aligned` | 추세 추종 · Brock·Lakonishok·LeBaron · 1992 | 짧은 평균이 긴 평균 위에 놓인 모습을 추세 추종에서는 오름세가 이어지는 모습으로 봅니다. |
| `ma_aligned` | 와인스타인의 단계 분석 · Stan Weinstein · 1988 | 와인스타인은 오르는 평균 가격선 위에서 주가가 움직이는 때를 '상승 단계'로 보았습니다. |
| `ma_breakout` | 그랜빌의 법칙 · Joseph Granville · 1963 | 그랜빌은 평균 가격선이 평평해지거나 오르기 시작할 때 주가가 그 위로 올라서는 모습을 '상승 추세가 시작되는 모습'으로 보았습니다. |
| `ma_breakout` | 이동평균 규칙 · Brock·Lakonishok·LeBaron · 1992 | 브록 등은 주가가 평균 가격선 위로 올라선 뒤의 수익률이 아래에 있을 때보다 높았던 경향을 다우지수 약 90년 자료에서 확인했습니다. (자체 점검에서 골든크로스를 바꿈: 평균선끼리의 교차는 이 판정과 다른 일) |
| `ma_breakout_volume` | 와인스타인의 단계 분석 · Stan Weinstein · 1988 | 와인스타인은 거래량이 늘면서 오르는 평균 가격선 위로 올라서는 모습을 '상승 단계가 시작되는 모습'으로 보았습니다. |
| `ma_breakout_volume` | CAN SLIM · William O'Neil · 1988 | 오닐은 평소보다 크게 늘어난 거래량을 동반하며 가격대를 넘어서는 모습을 중요하게 보았습니다. |
| `ma_breakout_volume` | OBV · Joseph Granville · 1963 | 그랜빌은 거래량이 가격보다 먼저 움직인다고 보았습니다. |
| `ma_breakdown` | 그랜빌의 법칙 · Joseph Granville · 1963 | 그랜빌은 평균 가격선이 꺾일 때 주가가 그 아래로 내려서는 모습을 '하락 추세가 시작되는 모습'으로 보았습니다. |
| `ma_breakdown` | 와인스타인의 단계 분석 · Stan Weinstein · 1988 | 와인스타인은 이런 모습을 '하락 단계에 들어서는 모습'으로 보았습니다. |
| `momentum_12_1_high` | 모멘텀 · Jegadeesh·Titman · 1993 | 제가디시와 티트먼은 지난 3~12개월 많이 오른 종목이 이후 몇 달 동안 상대적으로 강한 경향을 미국 주식에서 확인했습니다. |
| `momentum_12_1_high` | 4요인 모형 · Mark Carhart · 1997 | 카하트는 이 경향을 하나의 요인으로 넣어 펀드 성과의 차이를 설명했습니다. |
| `momentum_12_1_high` | 모든 곳의 가치와 모멘텀 · Asness·Moskowitz·Pedersen · 2013 | 애스니스 등은 이 경향이 여러 나라 주식과 다른 자산에서도 나타난다고 보고했습니다. |
| `earnings_growth` | 실적 발표 후 주가 표류 · Bernard·Thomas · 1989 | 버나드와 토머스는 실적이 예상보다 좋게 나온 뒤 주가가 한동안 같은 방향으로 움직이는 경향을 확인했습니다. |
| `earnings_growth` | 수익성 프리미엄 · Robert Novy-Marx · 2013 | 노비마크스는 수익성이 높은 기업의 주가가 긴 기간 상대적으로 강했다고 보고했습니다. |
| `earnings_growth` | CAN SLIM · William O'Neil · 1988 | 오닐은 최근 분기 이익이 크게 늘어나는 기업을 먼저 살펴보라고 했습니다. |

`info`(ⓘ)는 출처 한 줄이다: 예 `"Jegadeesh·Titman(1993), Journal of Finance. 과거 경향이며 앞으로도 그렇다는 뜻은 아닙니다."`. 학술 출처는 저널명까지, 책은 책 제목 원어(`Secrets for Profiting in Bull and Bear Markets`, `How to Make Money in Stocks`, `Granville's New Key to Stock Market Profits`)까지 적고, 모든 `info` 끝에 같은 꼬리 문장을 붙인다. `info`의 원어 제목은 큰따옴표 없이 쓴다.

- [ ] **Step 1: 테스트를 쓴다** (`rationale.test.js`)

```js
test('상황 키가 배치(recommend_score.py SITUATIONS)와 같다', () => {
  const src = readFileSync(new URL('../../pipelines/spark/recommend_score.py', import.meta.url), 'utf8')
  const keys = /SITUATIONS = \[([^\]]+)\]/.exec(src)[1].match(/"([a-z_0-9]+)"/g).map((s) => s.slice(1, -1))
  assert.deepEqual(SITUATION_KEYS, keys)
})
test('모든 키에 사실 문장과 이론이 두 개 이상 있다')   // ma_breakout_volume 등 표의 개수 이상
test('같은 seed는 같은 이론, 없는 키는 null')
test('seed가 달라지면 다른 이론도 나온다')          // 100개 seed 중 두 종류 이상
test('근거 문장에 판정어와 큰따옴표가 없다', () => {
  const all = [...Object.values(FACTS).flatMap((f) => typeof f === 'string' ? [f] : Object.values(f)),
               ...THEORIES.flatMap((t) => [t.text, t.info])].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
  assert.doesNotMatch(all, /["“”]/)
})
test('용어를 그대로 쓰지 않는다')   // /\d+일선/ 이 없다
```
`copy.test.js`의 두 판정어 반복문은 `BANNED_WORDS`를 쓰게 바꾼다.

- [ ] **Step 2: 실패를 확인한다**

Run: `npmd npm test`
Expected: FAIL (`rationale.js` 없음)

- [ ] **Step 3: `rationale.js`를 만들고 `copy.js`에 `BANNED_WORDS`를 내보낸다**

해시는 간단한 문자열 해시(예: `h = (h * 31 + code) >>> 0`)로 충분하다. 파일 머리에 "문장은 이 파일 한 곳에서 관리한다(설계 6.4). 따옴표 인용은 원문을 확인한 것만 넣는다"를 주석으로 둔다.

- [ ] **Step 4: 통과를 확인한다**

Run: 같은 명령. Expected: PASS(기존 테스트 포함), 그리고 `npm run build`도 성공.

- [ ] **Step 5: 커밋**

```bash
git add frontend/src/rationale.js frontend/src/rationale.test.js frontend/src/copy.js frontend/src/copy.test.js
git commit -m "feat(frontend): 추천 근거 문장 목록과 판정어 검사 추가"
```

- [ ] **Step 6: 명세서를 고친다**

- 5.3 8번 큐레이션을 설계 6.3 '카드'(종목·추천 점수, 갈래별 근거 문장, 묶음 관계, 수량과 위험도, 위험 점수와 넣어 보기)로 바꾸고 "모양은 6단계"를 덧붙인다. '넣어 보기'는 원화 현금에서 `cash_used_krw`만큼 줄이고 행을 더한다고 적는다.
- 5.4 카드 목록에 '추천 점수(총점·갈래, 상황 문장)'와 보유 종목이면 하락 전환 문장(설계 6.6)을 더한다.
- 5.5에 "추천 근거 문장은 `src/rationale.js` 한 곳에 둔다. 상황 키마다 사실 문장 하나와 이론 문장 여럿을 두고, 종목·날짜로 정한 순서로 번갈아 보여 준다. 따옴표 인용은 원문을 확인한 것만 넣는다"를 더한다.

```bash
git add docs/spec.md
git commit -m "docs(docs): 추천 카드와 근거 문장 목록을 명세서 5장에 반영"
```

---

### Task 7: 실제 데이터로 확인하고 설계 문서에 남기기

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-recommendation-score-design.md` 8절(2번 덩어리에서 정한 것), 10절(열린 점 갱신)

- [ ] **Step 1: 로컬에서 월간 군집을 한 번 돌린다** (로컬 DB에는 `cluster@1`만 있다. 상위 군집과 새 후보 표가 필요하다)

Run (백그라운드, 수십 분 걸릴 수 있다): `dc exec -T airflow-scheduler airflow dags test monthly_cluster`
Expected: `cluster`, `cluster_candidates`, `load_cluster` 세 작업이 success. 그 뒤 `batch_cluster`에 `cluster@2` 행이 있고 `batch_cluster_candidate` 최신 `as_of`의 행 수가 이전(501)보다 많다.

- [ ] **Step 2: 설계 2절의 두 포트폴리오로 큐레이션을 부른다**

포트폴리오 A(삼성전자 10주, SK하이닉스 3주, AAPL 5주, NVDA 5주, 원화 100만 원, 중립형)와 국내 대형주(삼성전자·현대차·KB금융·NAVER 각 10주, 원화 100만 원, 중립형)를 `POST /api/portfolio/curation`에 보낸다(`curl` 또는 `dc exec backend python manage.py shell`의 테스트 클라이언트).
Expected: 둘 다 200, 각 `items` 1~5개, 두 포트폴리오의 종목 목록이 같지 않다(설계 3절 반목표), 응답 시간이 2초 안쪽(옛 방식 1~8초). 결과(종목·가지·수량·σ 전후·시간)를 표로 적어 둔다.

- [ ] **Step 3: 상세·목록·평가를 한 번씩 부른다**

`GET /api/instruments/kr/005930`의 `recommend`, `GET /api/instruments?market=us`의 행 `recommend`, 포트폴리오 A `evaluate`의 `trend_down`이 값(또는 `null`)으로 나오는지 본다.

- [ ] **Step 4: 설계 문서를 고친다**

8절에 "**2번 덩어리에서 정한 것 (12/05, 정훈의 판단, JMC-57)**"을 만들고 위 '이 계획에서 정한 것' 1~7번을 옮긴다. 10절의 '로컬에 `cluster@2`가 없다'와 '방어 업종 쏠림'을 Step 2 결과로 갱신한다(쏠림이 줄었는지 그 표로 적는다).

- [ ] **Step 5: 커밋**

```bash
git add docs/superpowers/specs/2026-12-04-recommendation-score-design.md
git commit -m "docs(docs): 추천 API에서 정한 규칙과 실제 데이터 확인 결과를 설계에 반영"
```
