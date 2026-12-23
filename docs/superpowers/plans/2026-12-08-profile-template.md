# 투자성향 템플릿·조정안 재설계(JMC-75) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 투자성향이 주식·채권·현금 비율 템플릿이 되고, 심리 지수로 움직인 적용 비율과 시장 지수 예측 변동성 × 성향 배수로 낸 목표 변동성으로 evaluate 경고와 '덜기 → 채우기' 조정안이 계산된다.

**Architecture:** 비율 계산(자산군 분류, 적용 비율, 시장 몫, 비율 이탈, 다음 점검일)은 새 파일 `backend/risk/allocation.py`에 DB 없는 순수 함수로 둔다. 조정안 1단계의 덜기·늘리기와 같은 자산군 집중 완화는 `risk/proposal.py`, 카드 묶음 수량은 `risk/curation.py`의 순수 함수로 두고 손계산 예시로 시험한다. DB를 읽는 부분(심리 지수, 지수 ETF 변동성, 직전 조정 스냅숏, 위험 종목)은 `risk/data.py`·`risk/candidates.py`·`market/recommend.py`에 두고, `risk/views.py`가 이것들을 이어 응답을 만든다. 프론트가 아직 새 화면을 갖지 않으므로(JMC-66) evaluate·proposal의 기존 키는 그대로 두고 새 키를 더한다.

**Tech Stack:** Django 5.2, DRF, numpy, pandas(python-dateutil 포함).

**Spec:** `docs/superpowers/specs/2026-12-08-profile-template-design.md`(이하 '설계'). 고칠 명세서는 `docs/spec.md` 0·3.5·3.6·3.7·4.2·4.3·5.3, 제안서는 `docs/proposal.md` '원칙'.

- 테스트 실행: `docker compose -f infra/docker-compose.yml --env-file .env exec backend python manage.py test <앱> -v1`(저장소 루트에서). 컨테이너가 없으면 `docker compose -f infra/docker-compose.yml --env-file .env up -d`. 프론트 문구 테스트는 `cd frontend && node --test src/copy.test.js`.

## Global Constraints

- 템플릿(주식/채권/현금): 안정형 30/50/20, 중립형 55/30/15, 공격형 75/15/10. 종목 위험 점수 상한 60·70·80, 자산 한도 20·30·40%, 묶음 한도 40·50·60%, 카드 상한 10·15·20%는 그대로(설계 4.1, 비목표).
- 자산군: 주식 = `equity`·`commodity`·`other`·`asset_class` 없음, 채권 = `bond`, 현금 = 원화·달러 현금과 `cash`(머니마켓 ETF)(설계 4.1).
- 적용 비율: `t = (F − 50) / 50`, `Δ = −t × 0.10`, 주식 적용 = `clamp(주식 기준 + Δ, 0, 1)`, 움직인 몫은 현금이 받고 현금이 0 아래로 가면 남은 몫은 채권에서(설계 4.2).
- F는 시장별 `score_5d`를 국내·미국 몫(가진 주식·채권 평가액 비율, 없으면 반반)으로 가중 평균. 지수가 없거나 `score_5d`가 null이거나 그 시장 최신 추천 `as_of`보다 10일 넘게 늦으면 그 시장은 F = 50(설계 3·4.2).
- 목표 변동성 = Σ_m 시장몫_m × 지수σ_m × 배수(성향, m). 지수 국내 `kr/069500`, 미국 `us/SPY`(원화 기준 σ). 국내 배수 안정 0.6·중립 1.0·공격 1.3, 미국 = 국내 × `US_MULT_SCALE = 1.25`(설계 4.3).
- 채권 ETF가 없을 때 조정안이 새로 넣는 기준 채권 ETF: 국내 `kr/114260`, 미국 `us/AGG`(설계 4.4).
- 비율 허용 폭 ±5%p, 경계 포함(차이 절댓값 > 0.05 + 1e-9일 때만 벗어남)(설계 4.3·4.4).
- 점검 주기 2·6·12개월, 기본 6. 다음 점검일 = 점검 기준일 + k × 주기(k ≥ 1) 중 오늘 이상인 가장 이른 날(설계 4.8).
- 조정안은 총액 고정, 원화 현금만 쓴다(달러 현금·머니마켓 ETF는 덜지 않음), 카드 묶음 최대 5장, 카드에는 변동성 제약 없음(설계 4.4).
- 응답 비율은 0~1 소수, 금액(`*_krw`)은 원 단위 정수(명세서 4.3 관례). 사용자 저장 비율은 0~100 정수.
- 화면·응답 문구에 '매수·매도·사세요·파세요·저평가·고평가'를 쓰지 않는다(`CLAUDE.md`, 설계 2 반목표). 백엔드는 키와 숫자만 낸다.
- 한도·목표 비교는 지금처럼 `calc.TOL = 1e-9` 허용 오차로 '넘는다'(`>`).

## 결정 (설계가 열어 두었거나 빌더에게 맡긴 곳)

1. **직전 조정 스냅숏이 없을 때의 주식 덜기**: 설계는 "위험 기여가 큰 종목부터"만 정했다. 덜 금액을 양의 위험 기여(`max(risk_share, 0)`)에 비례해 나누고, 종목 평가액을 넘는 몫은 남은 종목에 같은 방식으로 다시 나눈다. 위험 기여가 모두 0이면 평가액 비례. '부터'를 순서대로 통째로 팔기로 읽으면 한 종목이 0주가 되는 일이 잦아서다.
2. **직전 비중으로 되돌리는 양**: 종목 i의 되돌림 목표 금액 = `직전 비중_i × (덜기 전 주식 합 − 덜 금액)`. 덜고 난 뒤의 주식 합을 기준으로 해야 '되돌린 뒤 비중 = 직전 비중'이 된다. 비중이 커진(`지금 비중 > 직전 비중`) 종목만, 커진 폭이 큰 순서로 덜고, 남으면 주식 전체(새로 산 종목 포함)를 평가액 비례로 덜어낸다.
3. **지수 ETF(069500·SPY)가 DB에 없거나 시세가 없을 때**: 503 `배치 결과가 아직 없습니다`(배치 자료의 일부로 본다). 예측이 없으면 지금처럼 75백분위 대체(설계 7). 몫이 0인 시장의 지수는 읽지 않는다(국내만 가진 사용자에게 환율을 요구하지 않게). 미국 지수σ는 `load_assets`가 주는 원화 기준 값을 쓴다(보유 자산 σ_p와 같은 기준이어야 비교가 맞다).
4. **위험 종목에서 점수를 모를 때**: `RiskScore`가 없거나 추천용 위험 점수가 `None`이면 위험 종목으로 보지 않는다(근거 없이 경고하지 않는다). 거래정지·자료 부족 플래그는 그대로 본다.
5. **응답 호환**: evaluate의 `profile.target_sigma`는 계산한 목표로 그대로 낸다. proposal의 `steps, unresolved, remaining, before, after, assets`도 그대로 두고, `steps` 값은 `allocation`·`concentration`이 된다(`rebalance` 없어짐). 카드와 새 채권 ETF 행은 `assets` 끝에 `quantity_before: 0`으로 붙여 지금 화면의 '편집 표에 반영'이 그대로 돈다.
6. **고른 카드 요청**: proposal 요청에 `cards`(선택, `[{"market","symbol"}]`, 최대 5)를 둔다. 키가 없으면 자동으로 고르고, 있으면(빈 목록 포함) 그 순서대로만 담는다. 후보 거르기(`ranked_candidates`)를 통과하지 못한 종목은 400 `{"cards": [{}, {"symbol": ["담을 수 없는 후보입니다."]}]}`.
7. **위험 종목 사유 키**: `suspended`, `insufficient`, `rec_risk_over_cap`. 문구는 프론트(JMC-66)가 붙인다.

## Review Focus

1. 국내 주식만 가진 비로그인 사용자: SPY·환율을 읽지 않고 evaluate가 200 → Task 3 `test_kr_only_does_not_need_fx`.
2. 공포 극단(F = 0)에서 현금이 적은 템플릿: 현금이 음수가 되지 않고 채권에서 가져온다 → Task 1 `test_fear_takes_from_bond_when_cash_runs_out`.
3. 비율 차이가 정확히 5%p: 경고도 덜기도 없다 → Task 1 `test_band_boundary_is_inside`, Task 4 `test_trim_skips_group_at_band`.
4. 주식이 모자라는데 늘릴 주식이 모두 위험 종목이고 카드도 없음: 그 금액이 원화 현금에 남고 `unplaced`에 이유가 나온다 → Task 6 `test_unplaced_when_no_growable_stock`.
5. 직전 조정 뒤 새로 산 종목: 되돌리기 대상이 아니라 같은 비율 덜기에만 들어간다 → Task 4 `test_new_stock_only_in_proportional_part`.

---

### Task 1: 템플릿 상수와 비율 계산 `risk/allocation.py`

**Files:**
- Modify: `backend/risk/profiles.py` (상수 추가. `target_sigma`는 Task 3에서 지운다)
- Create: `backend/risk/allocation.py`
- Test: `backend/risk/tests/test_allocation.py` (`SimpleTestCase`)

**Interfaces:**
- Produces (`risk/profiles.py`):
  - `GROUPS = ("stock", "bond", "cash")`
  - `TEMPLATES: dict[str, dict[str, float]]` — `{"stable": {"stock": .30, "bond": .50, "cash": .20}, "neutral": {.55, .30, .15}, "aggressive": {.75, .15, .10}}`(키는 GROUPS)
  - `SENTIMENT_SHIFT = 0.10`, `BAND = 0.05`, `CHECK_MONTHS = (2, 6, 12)`, `DEFAULT_CHECK_MONTHS = 6`
  - `Profile.sigma_mult: float` — 국내 배수 0.6 / 1.0 / 1.3. `US_MULT_SCALE = 1.25`
  - `sigma_mult(profile: Profile, market: str) -> float` — `kr`이면 `profile.sigma_mult`, `us`이면 × `US_MULT_SCALE`
  - `INDEX_ETF = {"kr": "069500", "us": "SPY"}`, `BOND_ETF = {"kr": "114260", "us": "AGG"}`
- Produces (`risk/allocation.py`, 비율은 모두 `dict[str, float]`, 키 GROUPS):
  - `asset_group(asset: dict) -> str` — `load_assets`의 자산 dict를 받는다
  - `current_allocation(values: np.ndarray, groups: list[str]) -> dict[str, float]`
  - `market_shares(assets: list[dict]) -> dict[str, float]` — `{"kr": x, "us": 1 − x}`. 주식·채권 자산군의 `value_krw`만 센다
  - `blended_f(scores: dict[str, float], shares: dict[str, float]) -> float` — 빠진 시장은 50
  - `applied_allocation(base: dict[str, float], f: float) -> dict[str, float]`
  - `allocation_off(current, applied, band: float = BAND) -> list[dict]` — 벗어난 자산군마다 `{"type": "allocation_off", "group": g, "current": c, "applied": a}`, GROUPS 순서
  - `next_check_date(base: date, months: int, today: date) -> date`
  - `target_sigma(index_sigma: dict[str, float], shares: dict[str, float], profile: Profile) -> float` — `Σ shares[m] × index_sigma[m] × sigma_mult(profile, m)`, 몫이 0인 시장은 `index_sigma`에 없어도 된다(설계 4.3)

- [ ] **Step 1: 실패하는 테스트 작성** (`test_allocation.py`, 비율 비교는 `assertAlmostEqual(places=9)`)

```python
def test_greed_moves_stock_to_cash(self):            # 설계 2의 예: 탐욕 78, 공격형 75 → 69
    a = applied_allocation(TEMPLATES["aggressive"], 78)
    # stock 0.694, bond 0.15, cash 0.156
def test_fear_moves_cash_to_stock(self):              # 공포 22 → 75 → 80.6, 현금 4.4
def test_fear_takes_from_bond_when_cash_runs_out(self):
    a = applied_allocation({"stock": .85, "bond": .10, "cash": .05}, 0)
    # stock 0.95, cash 0.0, bond 0.05
def test_stock_clamped_at_zero_gives_cash_only_what_moved(self):
    a = applied_allocation({"stock": .05, "bond": .45, "cash": .50}, 100)
    # stock 0.0, bond 0.45, cash 0.55
def test_neutral_f_keeps_base(self):                  # f = 50 → base 그대로
def test_blended_f_weights_by_market_share(self):
    assert blended_f({"kr": 78, "us": 40}, {"kr": .25, "us": .75}) == 49.5
def test_missing_market_counts_as_50(self):
    assert blended_f({"kr": 78}, {"kr": .5, "us": .5}) == 64
def test_market_shares_ignore_cash(self):
    # kr 주식 300, us 채권 ETF 100, 원화 현금 600 → {"kr": .75, "us": .25}
def test_market_shares_default_half(self):            # 현금만 → {"kr": .5, "us": .5}
def test_asset_group(self):
    # 원화·달러 현금 행 → cash, asset_class "cash"(머니마켓 ETF) → cash, "bond" → bond,
    # "equity"·"commodity"·"other"·None → stock
def test_band_boundary_is_inside(self):
    assert allocation_off({"stock": .60, "bond": .25, "cash": .15}, {"stock": .55, "bond": .30, "cash": .15}) == []
def test_allocation_off_lists_groups_in_order(self):
    off = allocation_off({"stock": .82, "bond": .09, "cash": .09}, {"stock": .69, "bond": .15, "cash": .16})
    assert [w["group"] for w in off] == ["stock", "bond", "cash"]
def test_target_sigma_by_market_multiplier(self):
    shares = {"kr": .75, "us": .25}
    assert target_sigma({"kr": .5, "us": .2}, shares, PROFILES["neutral"]) ≈ 0.4375   # .375 + .2×.25×1.25
    assert target_sigma({"kr": .5, "us": .2}, shares, PROFILES["stable"]) ≈ 0.2625    # .225 + .2×.25×.75
def test_target_sigma_skips_zero_share_market(self):
    assert target_sigma({"kr": .5}, {"kr": 1.0, "us": 0.0}, PROFILES["aggressive"]) ≈ 0.65
def test_next_check_skips_past_dates(self):
    assert next_check_date(date(2026, 1, 10), 6, date(2026, 12, 8)) == date(2027, 1, 10)
def test_next_check_today_counts(self):
    assert next_check_date(date(2026, 6, 8), 6, date(2026, 12, 8)) == date(2026, 12, 8)
def test_next_check_month_end_does_not_drift(self):
    assert next_check_date(date(2026, 8, 31), 6, date(2026, 12, 8)) == date(2027, 2, 28)
    assert next_check_date(date(2026, 8, 31), 6, date(2027, 3, 1)) == date(2027, 8, 31)
```

- [ ] **Step 2: 실패 확인**: `python manage.py test risk.tests.test_allocation -v1` → ImportError

- [ ] **Step 3: 구현**. `next_check_date`는 `dateutil.relativedelta(months=k * months)`를 기준일에서 매번 새로 더한다(누적해 더하면 31일이 28일로 줄어든 채 굳는다). `applied_allocation`은 실제로 움직인 몫(`clamp 뒤 주식 − 주식 기준`)만 현금에서 빼거나 더한다.

- [ ] **Step 4: 통과 확인**: 같은 명령 PASS, `python manage.py test risk -v1` 전체 PASS(아직 기존 동작은 그대로)

- [ ] **Step 5: 커밋**: `feat(backend): 자산 비율 템플릿과 적용 비율 계산 추가`

---

### Task 2: 사용자 기준 비율·점검 주기와 내 정보 API

**Files:**
- Modify: `backend/accounts/models.py`, `backend/accounts/serializers.py`, `backend/accounts/views.py`(필요하면), `backend/portfolio/views.py`
- Create: `backend/accounts/migrations/00NN_allocation_checkup.py` (`makemigrations`)
- Create: `backend/risk/base.py`
- Test: `backend/accounts/tests.py`, `backend/portfolio/tests/test_api.py`, `backend/risk/tests/test_base.py`

**Interfaces:**
- Consumes: Task 1 `TEMPLATES`, `CHECK_MONTHS`, `DEFAULT_CHECK_MONTHS`, `next_check_date`
- Produces:
  - `User.stock_pct`, `User.bond_pct`, `User.cash_pct`: `PositiveSmallIntegerField(null=True)` — 셋 다 null이면 템플릿
  - `User.check_months`: `PositiveSmallIntegerField(choices=[(2,…),(6,…),(12,…)], default=6)`
  - `User.check_base_date`: `DateField(default=django.utils.timezone.localdate)`
  - `risk.base.base_allocation(user, profile_key: str) -> dict[str, float]` — 로그인 사용자이고 `user.risk_profile == profile_key`이고 저장 비율이 있으면 저장 비율 ÷ 100, 아니면 `TEMPLATES[profile_key]`(설계 4.1). 비로그인(`AnonymousUser`)도 받는다
  - `GET /api/auth/me` 응답에 더하는 키: `allocation: {"stock": int, "bond": int, "cash": int}`(저장 비율, 없으면 템플릿 × 100), `allocation_custom: bool`, `check_months: int`, `check_base_date: "YYYY-MM-DD"`, `next_check_date: "YYYY-MM-DD"`
  - `PATCH /api/auth/me`가 받는 키: `allocation`(위 모양 또는 `null` = 템플릿으로 되돌리기), `check_months`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# accounts/tests.py AuthApiTests
def test_me_has_template_allocation_and_checkup(self):
    # 가입 직후: allocation {55,30,15}, allocation_custom False, check_months 6,
    # check_base_date == 오늘, next_check_date == 오늘 + 6개월
def test_patch_allocation_must_sum_100(self):
    # {"allocation": {"stock": 60, "bond": 30, "cash": 20}} → 400, fields.allocation 존재
def test_patch_allocation_rejects_out_of_range(self):   # -5 또는 101 → 400
def test_patch_allocation_saves_and_null_resets(self):
    # {60,25,15} → allocation_custom True / {"allocation": None} → 템플릿, custom False
def test_changing_profile_resets_allocation(self):
    # 저장 비율 있는 상태에서 {"risk_profile": "aggressive"} → allocation {75,15,10}, custom False
def test_profile_and_allocation_in_same_patch_keeps_allocation(self):
    # {"risk_profile": "aggressive", "allocation": {80,10,10}} → {80,10,10}
def test_changing_check_months_keeps_base_date(self):
    # check_base_date를 2026-06-08로 바꿔 두고 {"check_months": 2} → base 그대로, next는 새 주기로
def test_check_months_only_2_6_12(self):                # 3 → 400

# portfolio/tests/test_api.py
def test_put_from_proposal_moves_check_base_date(self):
    # user.check_base_date = 2026-01-01 → PUT {"holdings": [...], "from_proposal": true} → 오늘
def test_put_without_from_proposal_keeps_check_base_date(self):

# risk/tests/test_base.py (TestCase)
def test_template_for_anonymous(self):        # AnonymousUser, "stable" → TEMPLATES["stable"]
def test_saved_ratio_when_profile_matches(self):   # neutral 사용자 60/25/15 → {.60,.25,.15}
def test_template_when_previewing_other_profile(self):  # neutral 사용자, "aggressive" 요청 → 템플릿
```

- [ ] **Step 2: 실패 확인**: `python manage.py test accounts portfolio risk.tests.test_base -v1` → 새 테스트 FAIL

- [ ] **Step 3: 구현**
  - 모델 필드와 마이그레이션. `RiskProfile`의 주석 '목표 변동성 8% / 14% / 22%'를 템플릿 비율로 고친다.
  - `AllocationSerializer`(정수 0~100 세 칸, `validate`에서 합 100이 아니면 `"세 비율의 합이 100이어야 합니다."`). `UserSerializer`는 `allocation`·`allocation_custom`·`next_check_date`를 `SerializerMethodField`로 낸다. `MeUpdateSerializer.update`: `allocation` 키가 있으면 세 필드에 넣거나(null이면 비움), 없고 `risk_profile`이 바뀌면 세 필드를 비운다.
  - `portfolio.views.portfolio` PUT: `from_proposal`이면 같은 트랜잭션 안에서 `check_base_date = timezone.localdate()`로 저장(설계 4.8 '반영했어요').

- [ ] **Step 4: 통과 확인**: 같은 명령 PASS

- [ ] **Step 5: 커밋**: `feat(backend): 사용자 기준 비율·점검 주기 필드와 내 정보 API 추가`

---

### Task 3: 목표 변동성 교체와 evaluate 비율 응답

**Files:**
- Modify: `backend/market/recommend.py`, `backend/risk/data.py`, `backend/risk/calc.py`, `backend/risk/curation.py`, `backend/risk/profiles.py`, `backend/risk/views.py`, `backend/portfolio/views.py`, `backend/config/urls.py`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js` (`EMPTY_REASON.cash_first` 삭제)
- Modify: `backend/risk/tests/fixtures.py` (`make_index_etfs`), evaluate·proposal·curation·portfolio API 테스트의 `setUp`
- Test: `backend/risk/tests/test_evaluate.py`, `test_calc.py`, `test_curation.py`, `test_curation_api.py`, `backend/market/tests/…`(`current_scores`가 있는 곳)

**Interfaces:**
- Consumes: Task 1 함수 전부, Task 2 `base_allocation`
- Produces:
  - `market.recommend.current_scores() -> dict[str, float]` — 지수가 있고 `score_5d`가 null이 아니고 오래되지 않은 시장만. `current_weights()`는 이 값으로 `branch_weights`를 만든다(오래된 지수 로그는 `current_scores`로 옮긴다)
  - `risk.data.index_sigmas(shares: dict[str, float]) -> dict[str, float]` — 몫이 0보다 큰 시장의 `INDEX_ETF`만 `load_assets`(수량 1)로 읽어 시장 → σ(원화 기준, 예측이 없으면 75백분위). 읽을 수 없으면(`ValidationError`) `Unavailable`. 목표는 Task 1 `target_sigma(index_sigmas(shares), shares, profile)`
  - `@dataclass Allocation(base, applied, current, f: float, zone: str | None, scores: dict, shares: dict, target_sigma: float)` 와 `risk.views._allocation(p: Prepared, base: dict) -> Allocation` — evaluate·proposal이 같이 쓴다
  - `calc.warnings(result, assets, group_share, profile, target_sigma: float, check_assets: bool | None = None) -> list[dict]` — `profile.target_sigma` 대신 인자
  - `curation.size_card(..., sigma_before: float, target_sigma: float)` — 목표 × 0.95에 인자를 쓴다
  - `evaluate_holdings(holdings, profile_key, base: dict[str, float] | None = None) -> dict` — `base`가 없으면 템플릿. 응답에 더하는 키:
    `"allocation": {"base": {...}, "applied": {...}, "current": {...}, "sentiment": {"score": F, "zone": zone, "markets": {"kr": float|None, "us": float|None}}, "market_share": {"kr": x, "us": y}}`.
    `profile.target_sigma`는 `Allocation.target_sigma`. `warnings`에 `allocation_off` 항목을 덧붙인다(같은 판정 함수 Task 1)
  - `curate_holdings(holdings, profile_key, base=None)`: `empty_reason`은 `"none_found"` 또는 `null`(설계 4.5)
  - `GET /api/portfolio/allocation-preview?risk_profile=&stock=&bond=&cash=` (`AllowAny`, `EvaluateThrottle`): 설계 4.6의 '내 정보' 미리 보기. 세 비율(정수, 합 100, 없으면 `base_allocation`)로 `{"applied": {...}, "target_sigma": float, "sentiment": {...}, "market_share": {...}}`. 시장 몫은 로그인 사용자의 저장 포트폴리오(`load_assets`), 없거나 비로그인이면 반반. 입력하는 동안 저장 전 값으로 부르므로 쿼리로 받는다
  - `fixtures.make_index_etfs(markets=("kr", "us"), sigma=0.3) -> None` — `kr/069500`, `us/SPY`(equity, ETF)를 `make_instrument`로 만든다(미국이 있으면 `make_fx`가 필요하다는 것을 docstring에 적는다). 채권 ETF는 Task 6 테스트가 필요할 때만 만든다

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# test_evaluate.py (setUp에 make_index_etfs(("kr",), sigma=0.5), 미국 종목을 쓰는 테스트는 make_index_etfs() + make_fx())
def test_allocation_block_and_target_from_index(self):
    # 중립형, 국내만, 지수 없음: base == applied == TEMPLATES["neutral"], sentiment.score == 50, zone == "neutral",
    # profile.target_sigma ≈ 0.5 × 1.0, 안정형 요청이면 ≈ 0.5 × 0.6
def test_target_mixes_markets_by_share(self):
    # 국내·미국 주식 반반 → profile.target_sigma ≈ 0.5 × σ_kr × 1.0 + 0.5 × σ_us(원화 기준, index_sigmas로 읽은 값) × 1.25
def test_greed_index_lowers_applied_stock(self):
    # MarketSentiment kr score_5d 78(추천 as_of와 같은 날) + 국내만 보유 → applied.stock ≈ 0.55 − 0.056
def test_stale_index_is_ignored(self):      # 지수 날짜가 추천 as_of보다 11일 이르면 score 50
def test_allocation_off_warning(self):
    # 주식 100% 보유(중립형) → warnings에 {"type": "allocation_off", "group": "stock", ...}와 bond, cash
def test_kr_only_does_not_need_fx(self):    # FxDaily 없음, 국내 주식만 → 200
def test_missing_index_etf_is_503(self):    # make_index_etfs 없이 → 503
def test_saved_ratio_used_for_logged_in_user(self):
    # neutral 사용자 저장 60/25/15, 로그인 evaluate(risk_profile 없음) → allocation.base == {.60,.25,.15}
def test_preview_other_profile_uses_template(self):  # 같은 사용자, risk_profile "aggressive" → 템플릿
def test_allocation_preview_with_unsaved_ratio(self):
    # 비로그인 GET ?stock=80&bond=10&cash=10 → applied == {.80,.10,.10}(지수 없음), market_share 반반,
    # target_sigma == target_sigma(index_sigmas(반반), 반반, 중립형)  (make_index_etfs() + make_fx() 필요)
def test_allocation_preview_rejects_bad_sum(self):   # ?stock=80&bond=10&cash=20 → 400

# test_calc.py: warnings가 target_sigma 인자로 판정한다(경계 target 그대로 → 경고 없음, +1e-8 → 경고)
# test_curation_api.py: test_over_target_with_cash_gives_cash_first → empty_reason == "none_found"로 바꾼다
# market 테스트: current_scores가 null score_5d와 오래된 시장을 뺀다
```

- [ ] **Step 2: 실패 확인**: `python manage.py test risk market portfolio -v1` → 새 테스트 FAIL

- [ ] **Step 3: 구현**
  - `Profile`에서 `target_sigma`를 지우고 docstring의 설명을 고친다. `calc.warnings`·`curation.size_card`·`views`가 인자로 받는다. `propose_holdings`의 1단계(`rebalance`)와 `remaining`도 이 Task에서는 `Allocation.target_sigma`를 쓰게만 바꾼다(조정안 자체는 Task 4·6이 바꾼다).
  - `_allocation`: 자산군(`asset_group`), 지금 비율, 시장 몫, `current_scores()`, `blended_f`, `applied_allocation`, `market.sentiment.zone(F)`, `index_sigmas`, `target_sigma`. 목표는 적용 비율과 무관하다(설계 4.3).
  - views의 `evaluate`·`proposal`·`curation`은 `base_allocation(request.user, key)`를 넘긴다. `portfolio.views._evaluation`도 `base_allocation(user, user.risk_profile)`을 넘긴다.
  - `curate_holdings`의 `empty_reason`에서 `cash_first`를 없앤다. 주석에 이유(설계 4.5)를 한 줄.
  - 프론트 `EMPTY_REASON.cash_first`와 `copy.test.js`의 키 목록 검사를 고친다.
  - 기존 API 테스트의 `setUp`에 `make_index_etfs`를 넣는다. 실데이터에 지수·채권 ETF 4개가 있는지 `python manage.py shell -c "from market.models import Instrument as I; print(I.objects.filter(symbol__in=['069500','114260','SPY','AGG']).values_list('market','symbol','asset_class'))"`로 확인하고, `asset_class`가 equity(069500·SPY)·bond(114260·AGG)가 아니면 멈추고 알린다.

- [ ] **Step 4: 통과 확인**: `python manage.py test risk market portfolio accounts -v1` 전체 PASS, `test_thirty_assets_under_300ms` 포함. `node --test src/copy.test.js` PASS. 실데이터로 `curl -s -X POST localhost:8000/api/portfolio/evaluate -H 'Content-Type: application/json' -d '{"holdings":[{"market":"kr","symbol":"005930","quantity":10},{"cash_currency":"KRW","quantity":1000000}]}'`의 `allocation`·`profile.target_sigma`를 확인한다(국내 몫 1, 중립형이면 목표 = KODEX 200 예측 σ)

- [ ] **Step 5: 커밋**: `feat(backend): 목표 변동성을 시장 지수 변동성 × 성향 배수로 교체`

---

### Task 4: 조정안 계산 함수(덜기·늘리기·같은 자산군 집중 완화)

**Files:**
- Modify: `backend/risk/proposal.py` (`rebalance` 삭제, `concentrate` 변경, 새 함수)
- Test: `backend/risk/tests/test_proposal.py` (`SimpleTestCase`)

**Interfaces:**
- Consumes: Task 1 `GROUPS`, `BAND`
- Produces:
  - `@dataclass Trim(values: np.ndarray, fill: dict[str, float], sold: float, trimmed: list[str])` — `values`는 덜고 판 돈을 원화 현금 칸에 더한 금액, `fill`은 자산군별 채울 금액(모자란 자산군만, 쓸 돈이 모자라면 비례로 줄인 값), `trimmed`는 덜어낸 자산군
  - `trim(values: np.ndarray, groups: list[str], cash: int, applied: dict[str, float], prev: dict[int, float] | None, risk_share: np.ndarray, band: float = BAND) -> Trim` — `prev`는 칸 번호 → 직전 주식 자산군 안 비중(직전 스냅숏에 있던 종목만), `None`이면 스냅숏 없음
  - `grow(values: np.ndarray, idx: list[int], amount: float, cash: int) -> np.ndarray | None` — `idx` 칸을 평가액 비례로 늘리고 원화 현금 칸에서 뺀다. `idx`가 비거나 평가액 합이 0이면 `None`
  - `concentrate(weights, sigmas, corr, ids, cash, profile, check_assets, groups: list[str], max_iter=50) -> Step` — 줄인 몫을 대상과 **같은 자산군**의 다른 칸(원화 현금 제외)에 비중 비례로 나누고, 그런 칸이 없으면 원화 현금 칸으로 보낸다(설계 4.4 2번)

`trim`의 순서(설계 4.4 1번, 결정 1·2):
```
T = Σvalues, cur = 자산군별 비율
넘침 g: cur[g] − applied[g] > band + TOL → 덜 금액 (cur[g] − applied[g]) × T
  주식: prev 있으면 결정 2(커진 종목부터 되돌림 → 남으면 주식 전체 평가액 비례), 없으면 결정 1
  채권: 평가액 비례
  현금: 덜지 않는다(쓸 돈 계산에만 들어간다)
쓸 돈 = 판 돈 + min(원화 현금, max(0, 현금군(판 돈 더하기 전) − applied["cash"] × T))
모자람 g: applied[g] − cur[g] > band + TOL → 필요 (applied[g] − cur[g]) × T
Σ필요 > 쓸 돈이면 필요마다 쓸 돈 ÷ Σ필요배
```

- [ ] **Step 1: 실패하는 테스트 작성** (금액은 `assertAlmostEqual(places=6)`)

```python
STOCK2 = ["stock", "stock", "bond", "cash"]
def test_trim_reverts_grown_stock_first(self):
    t = trim(np.array([600., 200., 50., 150.]), STOCK2, 3, {"stock": .60, "bond": .25, "cash": .15},
             {0: .5, 1: .5}, np.zeros(4))
    # values [400, 200, 50, 350], sold 200, fill {"bond": 200}
def test_trim_reverts_then_proportional(self):
    t = trim(np.array([700., 100., 50., 150.]), STOCK2, 3, {"stock": .60, "bond": .25, "cash": .15},
             {0: .85, 1: .15}, np.zeros(4))
    # 0번 되돌림 190(목표 0.85 × 600 = 510), 남은 10을 510:100으로 → values[0] 501.639344, values[1] 98.360656
def test_new_stock_only_in_proportional_part(self):
    # 칸 2개 주식 + 새 종목(prev에 없음): 새 종목은 되돌림 단계에서 줄지 않고 비례 단계에서만 준다
def test_trim_without_snapshot_follows_risk_share(self):
    t = trim(np.array([600., 200., 200.]), ["stock", "stock", "cash"], 2, {"stock": .60, "bond": 0., "cash": .40},
             None, np.array([.9, .1, 0.]))
    # values [420, 180, 400]
def test_risk_share_overflow_moves_to_next(self):
    t = trim(np.array([100., 700., 200.]), ["stock", "stock", "cash"], 2, {"stock": .60, "bond": 0., "cash": .40},
             None, np.array([.95, .05, 0.]))
    # values [0, 600, 400]
def test_trim_skips_group_at_band(self):
    # cur stock .60, applied .55 → 덜지 않음, sold 0, fill {}
def test_cash_within_band_still_funds_fill(self):
    t = trim(np.array([490., 320., 190.]), ["stock", "bond", "cash"], 2, {"stock": .55, "bond": .30, "cash": .15},
             None, np.zeros(3))
    # sold 0, fill {"stock": 40}(필요 60, 쓸 돈 190 − 150 = 40)
def test_usd_cash_is_not_spent(self):
    # 원화 30 + 달러 160 현금군 190, 나머지 같은 예 → fill {"stock": 30}
def test_short_groups_scaled_when_money_short(self):
    # 주식 필요 100, 채권 필요 100, 쓸 돈 100 → fill {"stock": 50, "bond": 50}
def test_grow_proportional_and_none(self):
    # grow([400, 100, 0, 500], [0, 1], 50, 3) → [440, 110, 0, 450]; grow(..., [], 50, 3) is None
def test_concentrate_keeps_freed_weight_in_class(self):
    # 주식 A·B 한 묶음(한도 초과), 주식 D 다른 묶음, 채권 C: 끝난 뒤 C·원화 현금 비중이 처음과 같고 D가 늘었다
def test_concentrate_sends_to_cash_without_same_class(self):
    # 주식이 모두 대상 묶음 안: 원화 현금 비중이 늘고 채권 비중은 그대로, 최대 초과가 줄었다
```
기존 `RebalanceTests`의 `rebalance` 테스트는 지우고, `to_quantities` 테스트(같은 클래스 안)는 `QuantityTests`로 옮겨 남긴다. `test_concentrate_stops_when_no_recipient`는 위 '현금으로 보냄' 동작에 맞게 고친다.

- [ ] **Step 2: 실패 확인**: `python manage.py test risk.tests.test_proposal -v1` → FAIL

- [ ] **Step 3: 구현**. `concentrate`의 '줄이는 대상'은 지금처럼 원화 현금 칸을 뺀다. 대상 칸이 여러 자산군에 걸치면 자산군마다 따로 나눈다.

- [ ] **Step 4: 통과 확인**: 같은 명령 PASS(`views.py`는 Task 6 전까지 `rebalance`를 import하므로 이 Task에서는 `views`의 import와 호출만 임시로 지운다: `plan()`의 1단계 블록 삭제. Task 6이 다시 쓴다)

- [ ] **Step 5: 커밋**: `feat(backend): 조정안 덜기·늘리기와 같은 자산군 집중 완화 추가`

---

### Task 5: 카드 묶음 수량 `curation.bundle_card`

**Files:**
- Modify: `backend/risk/curation.py`
- Test: `backend/risk/tests/test_curation.py` (`SimpleTestCase`)

**Interfaces:**
- Consumes: 기존 `mix`, `amount_for_weight`, `max_weight`, `portfolio_risk`, `group_risk_share`
- Produces:
  - `limits_ok(weights, sigmas, corr, ids, values, profile, check_assets, base_shares: np.ndarray, base_group: dict[str, float]) -> bool` — `size_card` 안의 묶음·자산 한도 판정(`within(..., check_sigma=False)`, 넣기 전 넘은 한도는 커지지만 않으면 통과, 위험 묶음 2개 이하면 통과)을 밖으로 뺀 것. `size_card`도 이것을 쓴다
  - `bundle_card(values: np.ndarray, cash: int, sigmas, corr, ids, price_krw: float, profile: Profile, check_assets: bool, budget: float) -> Sized | None` — `values`·`sigmas`·`corr`·`ids`는 앞서 담은 카드를 포함한 보유 n개 + 후보(끝). 비중 상한은 `min(card_cap, budget ÷ 총액)`, 변동성 제약 없음, 돈은 원화 현금 칸에서(총액 고정). 0주면 `None`. `Sized.sigma_after`는 담은 뒤 σ

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_bundle_budget_binds(self):
    # values [1_000_000(주식 σ .2), 1_000_000(원화)], 후보 σ .2 가격 10_000, 중립형, budget 200_000
    # → quantity 20, amount 200_000, cash_used 200_000
def test_bundle_card_cap_binds(self):         # budget 500_000 → 0.15 × 2_000_000 = 300_000 → quantity 30
def test_bundle_ignores_target_sigma(self):
    # 같은 포트폴리오에서 σ 0.9 후보: size_card(target_sigma=0.05)는 None, bundle_card는 quantity > 0
def test_bundle_respects_cumulative_cluster_limit(self):
    # 위험 묶음 3개 이상, 앞서 담은 카드와 같은 묶음 후보: 묶음 한도에서 수량이 멈춘다
    # (limits_ok가 참인 마지막 수량 + 1주는 거짓)
```

- [ ] **Step 2: 실패 확인**: `python manage.py test risk.tests.test_curation -v1` → FAIL

- [ ] **Step 3: 구현**: `max_weight(lambda w: limits_ok(weights_at(w), …), cap)` 뒤 `math.floor(amount / price + 1e-9)`, 내린 끝점을 `limits_ok`로 다시 본다(`size_card`와 같은 이유).

- [ ] **Step 4: 통과 확인**: `python manage.py test risk.tests.test_curation risk.tests.test_curation_api -v1` PASS

- [ ] **Step 5: 커밋**: `feat(backend): 조정안용 카드 묶음 수량 계산 추가`

---

### Task 6: 조정안 API 다시 쓰기

**Files:**
- Modify: `backend/risk/views.py` (`propose_holdings`, `proposal`), `backend/risk/serializers.py`, `backend/risk/data.py`, `backend/risk/candidates.py`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js` (`STEP_TEXT`만)
- Test: `backend/risk/tests/test_proposal_api.py`

**Interfaces:**
- Consumes: Task 1~5 전부. Task 3 `_allocation`, `Allocation`. 기존 `_prepare`, `to_quantities`, `_trade_step`, `ranked_candidates`, `select`, `joint_corr`, `_load_candidates`
- Produces:
  - `ProposalSerializer(EvaluateSerializer)`: `cards = CardSerializer(many=True, required=False, max_length=5)`(`market`, `symbol`)
  - `risk.data.previous_stock_weights(user) -> dict[tuple[str, str], float] | None` — 마지막 `from_proposal=True` 스냅숏의 주식 자산군 종목(현금·채권·머니마켓 ETF 제외)을 그 스냅숏 날짜(`taken_at`의 현지 날짜) 이하 마지막 종가로 원화 평가(미국은 그날 이하 마지막 환율), 주식 자산군 안 비중. 비로그인·스냅숏 없음이면 `None`
  - `risk.candidates.risky_holdings(instrument_ids: list[int], profile: Profile) -> dict[int, dict]` — `{id: {"reasons": [...], "rec_risk_score": float | None}}`, 결정 4·7. `load_assets`와 같은 `latest_as_of()` 기준
  - `propose_holdings(holdings, profile_key, base=None, prev=None, cards: list[dict] | None = None) -> dict`
  - 응답(기존 키 유지 + 새 키):

```json
{"as_of": {...}, "method": "...",
 "steps": ["allocation", "concentration"], "nothing_to_do": false,
 "unresolved": false, "remaining": [],
 "allocation": {"base": {...}, "applied": {...}, "before": {...}, "after": {...},
                "sentiment": {"score": 78.0, "zone": "greed", "markets": {"kr": 78.0, "us": null}},
                "market_share": {"kr": 1.0, "us": 0.0}},
 "target_sigma": 0.21,
 "fill": {"stock": 0, "bond": 1340000, "cash": 1560000},
 "cards": [{"market": "kr", "symbol": "...", "name": "...", "cluster_id": "...", "cluster_name": "...",
            "branch": "new", "score": 30.0, "grade": 2, "recommend": {...}, "price": 1000.0,
            "quantity": 20, "amount_krw": 20000}],
 "alternatives": [{"market": "...", "symbol": "...", "cluster_id": "...", "cluster_name": "...",
                   "branch": "held", "score": 35.0, "grade": 2, "recommend": {...}}],
 "unplaced": [{"group": "stock", "amount_krw": 150000, "reason": "no_growable"}],
 "risky": [{"market": "kr", "symbol": "...", "name": "...", "reasons": ["rec_risk_over_cap"], "rec_risk_score": 84.0}],
 "before": {...}, "after": {...}, "assets": [...]}
```
  - `remaining`의 `sigma_over_target` 항목에 `"top": [{"market","symbol"} 또는 {"cash_currency"}, …]`(조정 뒤 위험 기여 상위 3개, 설계 4.4 4번)
  - `nothing_to_do`: 덜기·채우기·집중 완화가 모두 없고 `risky`와 `remaining`이 비었을 때 `true`(설계 4.4 머리말)

흐름(`propose_holdings`):
1. `_prepare` → 원화 현금 칸 보장(지금 코드) → `_allocation`.
2. `risky_holdings`(보유 주식·ETF) → 늘리기에서 뺄 칸.
3. `trim(values, groups, cash, applied, prev를 칸 번호로 바꾼 것, before.risk_share)`.
4. `fill["stock"] > 0`: 카드 담기. `cards`가 없으면 `select(ranked, held_branches, try_card, limit=5, max_tries=MAX_TRIES)`, 있으면 그 목록을 `ranked`에서 찾아 순서대로 `try_card`. `try_card`는 지금 `curate_holdings`처럼 후보를 읽고 `joint_corr`(앞서 담은 카드까지 포함한 상관·수익률)와 `bundle_card(budget=남은 채울 금액)`로 수량을 내고, 담으면 칸(값·σ·상관·묶음·수익률)을 늘리고 남은 금액을 줄인다. 남은 금액은 `grow(보유 주식 중 위험 종목이 아닌 칸)`; `None`이면 `unplaced` `no_growable`.
5. `fill["bond"] > 0`: `grow(보유 채권 중 위험 종목이 아닌 칸)`; 보유 채권이 없으면 기준 채권 ETF(`BOND_ETF[m]`, `market_share[m] > 0`)를 `load_assets`(수량 1)로 읽어 새 칸으로 붙이고 시장 몫대로 나눈다.
6. `fill["cash"]`는 원화 현금에 이미 있으므로 할 일이 없다.
7. `concentrate(..., groups)` → `to_quantities`(카드·새 채권 칸의 단위 금액은 수량 1의 `value_krw`, 거래 단위 1) → `after`.
8. 자산 한도의 5개 판정: `len(holdings) + 새 종목 칸 수 >= 5`로 먼저 돌리고, 새 원화 현금 행이 생겨 5가 되면 한 번 더(지금 코드와 같은 이유).
9. `remaining = warnings(after, …, target_sigma) + allocation_off(after 비율, applied)`.
- `/api/portfolio/proposal` 뷰는 `ProposalSerializer`, `base_allocation`, `previous_stock_weights(request.user)`, `cards`를 넘기고 스로틀을 `CurationThrottle`로 바꾼다(후보를 읽어 1초 안팎이 든다).

- [ ] **Step 1: 실패하는 테스트 작성** (`setUp`: `make_index_etfs(("kr",))`와 `make_instrument("kr", "114260", is_etf=True, asset_class="bond")`, 국내 종목, 지수 없음이면 F 50)

```python
def test_nothing_to_do(self):
    # 중립형, 주식 2종목(업종 다름) 27.5%씩 + 114260 30% + 원화 15%, σ 낮게 → nothing_to_do True, steps [],
    # assets 수량 그대로, cards [], risky []
def test_stock_over_trims_into_bond_and_cash(self):
    # 주식 82 / 채권 9 / 현금 9(중립형 55/30/15) → steps에 "allocation", 주식 행 diff_krw < 0,
    # 114260 행 diff_krw > 0, fill.bond > 0, Σdiff_krw == 0
def test_snapshot_trims_grown_stock_first(self):
    # 로그인 사용자, 6개월 전 from_proposal 스냅숏(A 10주, B 10주) 뒤 A만 많이 늘린 보유 → A만 줄고 B 그대로
def test_stock_short_gets_card_bundle(self):
    # 현금 70%(중립형) + 후보 C1(g-2): cards[0].symbol == "C1", assets 끝에 C1 행(quantity_before 0),
    # cards 금액 합 ≤ fill.stock
def test_chosen_cards_replace_auto(self):     # cards=[C2] → cards 기호 목록 == ["C2"]
def test_empty_cards_grows_held_stocks(self): # cards=[] → cards [], 보유 주식 diff_krw > 0
def test_unknown_card_is_400(self):           # cards=[{"market":"kr","symbol":"NOPE"}] → 400, fields.cards[0].symbol
def test_unplaced_when_no_growable_stock(self):
    # 보유 주식이 모두 거래정지(RiskScore.suspended) + 후보 없음 + 주식 모자람 → unplaced[0].reason "no_growable",
    # risky에 그 종목, 원화 현금 diff_krw == 0
def test_bond_benchmark_when_no_bond_held(self):  # 채권 없음 → assets 끝에 114260 행
def test_risky_listed_without_changing_quantity(self):
    # rec_risk_score 84(상한 70 초과) 보유 → risky[0].reasons == ["rec_risk_over_cap"]
def test_sigma_over_target_names_top3(self):
    # target을 넘게 만든 포트폴리오 → remaining의 sigma_over_target.top 길이 ≤ 3
def test_usd_cash_untouched(self):            # 달러 현금 행 quantity_after == quantity_before
```
기존 `test_response_shape`는 새 키를 더하고, `rebalance`를 기대하는 테스트(`test_new_cash_row_appended`, `test_new_cash_row_counts_toward_five`)는 비율 맞추기로 현금 행이 생기는 입력으로 바꾼다.

- [ ] **Step 2: 실패 확인**: `python manage.py test risk.tests.test_proposal_api -v1` → FAIL

- [ ] **Step 3: 구현** (위 흐름). `curate_holdings`의 후보 읽기(`load`, `position`)는 두 함수가 같이 쓰도록 작은 도우미로 뗀다. 프론트 `STEP_TEXT`: `rebalance` 삭제, `allocation: '자산군 비율을 이번 기준에 맞춘 수량입니다'`, `concentration: '한 묶음에 쏠린 비중을 같은 자산군의 다른 자산으로 옮긴 수량입니다'`, `copy.test.js`의 `'rebalance'`를 `'allocation'`으로.

- [ ] **Step 4: 통과 확인**: `python manage.py test risk portfolio accounts market -v1` 전체 PASS, `node --test src/copy.test.js` PASS. 실데이터 더미 포트폴리오(설계 1의 원화 현금 6% 사례)로 proposal을 불러 원화 현금이 적용 현금 비율 근처에 머무는지(46%로 늘지 않는지) 확인하고 결과 숫자를 진행 메모에 적는다

- [ ] **Step 5: 커밋**: `feat(backend): 조정안을 비율 맞추기·카드 묶음·위험 종목 경고로 교체`

---

### Task 7: 명세서·제안서 고치기

**Files:**
- Modify: `docs/spec.md` (0 기준값 표, 3.5, 3.6, 3.7, 4.2, 4.3, 5.3), `docs/proposal.md` ('원칙')

- [ ] **Step 1: 고치기**
  - 0: 투자성향 행을 템플릿 비율·변동성 배수(국내 0.6·1.0·1.3, 미국 × 1.25)·상한·한도로, 비율 허용 폭 5%p·심리 폭 10%p 행 추가.
  - 3.5 큐레이션: 목표 × 0.95의 목표가 3.6의 계산값임을 적고, 조정안 안의 카드 묶음(누적 한도, 변동성 제약 없음, 최대 5장)을 한 단락으로.
  - 3.6: 표에서 목표 변동성 열을 변동성 배수 열로 바꾸고 템플릿 열 추가, 적용 비율 식(설계 4.2), 목표 변동성 식과 배수 시뮬레이션 근거 한 줄(설계 4.3), 경고에 비율 이탈, 조정안 4단계(설계 4.4)와 결정 1·2, 마지막 문장 '주식의 기대수익률은 어디에도 쓰지 않는다'를 '종목별 기대수익률은 쓰지 않는다'로.
  - 3.7: 3자산군 소속 표(설계 4.1)를 붙인다.
  - 4.2: `User`의 새 필드 5개.
  - 4.3: evaluate 예시에 `allocation` 블록, `warnings`에 `allocation_off`, `/auth/me`의 새 키, proposal 요청 `cards`와 새 응답 예시·규칙(이 계획 Task 6의 응답), curation `empty_reason`에서 `cash_first` 삭제, proposal 스로틀.
  - 이름(설계 4.7): 포트폴리오 쪽 '위험도'를 '예상 변동성'으로, 종목 쪽 '위험 점수'를 '종목 위험 점수'로(3.4 제목 포함). 프론트 문구는 JMC-65가 바꾼다.
  - 5.3: 경고 예시 문장을 '예상 변동성'과 비율 이탈 문장으로. 점검 카드·덜기/채우기 화면은 JMC-66이 쓰므로 한 줄로 설계를 가리킨다.
  - 제안서 '원칙'의 두 문장을 설계 3의 새 문장으로 함께 바꾼다.
- [ ] **Step 2: 확인**: `grep -n "target_sigma\|cash_first\|8 / 14 / 22" docs/spec.md`에 남은 곳이 없다(4.3 예시의 `profile.target_sigma` 키 설명은 계산값으로 바뀐 채 남는다)
- [ ] **Step 3: 커밋**: `docs(docs): 명세서와 제안서를 자산 비율 템플릿·조정안 재설계에 맞게 수정`
