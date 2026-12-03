# 포트폴리오 위험 계산(S3-5, JMC-45) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 저장하지 않은 보유 목록을 `POST /api/portfolio/evaluate`로 보내면 포트폴리오 위험도·위험 기여 비율·예상 월 손실·가격 범위·경고가 자산 30개에서 300ms 안에 돌아온다.

**Architecture:** `backend/risk/`에 세 층을 둔다. `calc.py`는 DB를 모르는 순수 함수(numpy·pandas 배열 → 숫자), `data.py`는 배치 표를 읽어 `calc.py`에 넣을 배열을 만들고 주간 수익률을 Django 캐시에 둔다, `views.py`는 입력 검증과 응답 조립만 한다. 투자성향 기준선은 `profiles.py` 상수 한 곳.

**Tech Stack:** Django 5.2, DRF 3.16, numpy, pandas, scikit-learn(`LedoitWolf`), PostgreSQL 16, Redis(Django 캐시).

**Spec:** `docs/spec.md` 3.3·3.4·3.5(6번 대체 묶음)·3.6·3.7·4.1·4.3, 3단계 카드 계획서 `docs/superpowers/plans/2026-12-03-stage3-cards.md`의 약속 1·2와 '경계 사례' 1~3.

## Global Constraints

- 종목 식별은 `(market, symbol)`, `market`은 `kr`/`us`, `currency`는 `KRW`/`USD`(명세서 1장).
- Django는 `batch_*` 표를 읽기만 한다. 마이그레이션을 만들지 않는다(`risk` 앱은 모델이 없다, 명세서 4.1).
- 계산 결과 응답에는 항상 `as_of`와 `method`를 넣는다(4.3). 판정 문구를 응답에 넣지 않는다. 숫자와 사실만 준다(1장).
- 가격 범위 `P₀·exp(±1.645·σ·√(20/252))`, 예상 월 손실 `1.645·σ_p·√(20/252)·평가액`(3.3·3.4).
- 주간 수익률은 금요일 종가(휴장이면 그 주 마지막 거래일), 최근 156주. 이력 52주 미만 자산의 상관은 0.3(3.4).
- 예측이 없는 자산은 같은 시장 예측 변동성의 75백분위와 `fallback: true`(3.4).
- 투자성향: 안정 (0.08, 0.20, 0.40, 40), 중립 (0.14, 0.30, 0.50, 60), 공격 (0.22, 0.40, 0.60, 80) = (목표 변동성, 자산 한도, 군집 한도, 점수 상한). 자산이 5개 미만이면 자산 한도 경고를 내지 않는다(3.6).
- 자산 30개 응답 300ms 이내(3.4).
- 주석은 한글, 이유만, 근거가 명세서에 있으면 절 번호(CLAUDE.md '코드 주석').

## 이 계획에서 정한 것

1. **입력 오류 형식은 S3-1이 정한 `fields`를 따른다.** 약속 2의 `errors: [{index, detail}]` 대신 `{"detail": "입력값을 확인해 주세요.", "fields": {"holdings": [{}, {"symbol": ["없는 종목입니다."]}]}}`처럼 `holdings` 목록의 같은 자리에 그 행의 오류를 둔다. DRF `ListSerializer`가 이 모양을 그대로 만들고 `config/api.py`의 `exception_handler`가 감싸므로 따로 짤 코드가 없다. 목록 전체 오류(빈 목록, 중복)는 `{"holdings": ["..."]}`. 지환 님(S3-3)에게 바뀐 형식을 알린다.
2. **`correlation`의 `markets` 인자는 뺀다.** 약속 1은 `correlation(returns, markets, min_weeks=52, fill=0.3)`였지만 '같은 시장 평균 상관'은 초기값 0.3 하나뿐이라 시장을 볼 일이 없다. 이 함수는 S3-5 안에서만 쓴다. `effective_groups`도 응답에 쓰는 곳이 없어 만들지 않는다.
3. **evaluate는 로그인을 요구하지 않는다(약속 2).** `risk_profile`은 요청값 → 로그인 사용자의 `risk_profile`(S3-2 전에는 없음, `getattr`) → `neutral` 순.
4. **원화 현금**은 주간 수익률이 없는 자산으로 두고 `σ = 0`. 상관 행렬에서는 0.3으로 채워지지만 `σ = 0`이라 결과에 영향이 없다.
5. **52주 이상 자산끼리의 상관**은 모든 자산에 값이 있는 주만 써서(`dropna`) Ledoit-Wolf로 축소한다. 공통 주가 52주 미만이면 전부 0.3으로 채운다. 표준편차가 0인 열(거래정지로 종가가 그대로)은 짧은 이력과 같이 0.3으로 채운다.
6. **같은 종목이 두 번** 들어오면 합치지 않고 400. 편집 표가 중복을 만들지 않으므로 들어오면 화면 버그다. 보유 목록은 100행까지.
7. **`as_of`**: 시장별 `batch_vol_forecast`의 최대 `as_of`. 가격은 그날 이하의 마지막 종가, 점수는 그 `as_of`의 `batch_risk_score.total`(없으면 `null`). 환율은 `batch_fx_daily`의 마지막 행. 보유 목록에 있는 시장인데 예측이 하나도 없으면 503 `{"detail": "배치 결과가 아직 없습니다."}`.
8. **`method`**: 쓴 예측 방법들을 정렬해 `+`로 잇고 `lw@1`을 붙인다. 대체 묶음이면 `sector_fallback`도 붙인다. 예: `har@1+lgbm@1+lw@1+sector_fallback`.
9. **묶음 ID(3.5의 6번)**: 업종이 있는 주식은 `"{market}-sector-{sector}"`(이름은 업종명), ETF·현금·업종 없는 주식은 `"asset-{asset_class}"`(이름은 `null`, `copy.js`가 붙인다). 현금 `asset_class`는 `cash`.

## Review Focus

1. **거래정지 등으로 종가가 156주 내내 같은 종목**: 표준편차 0이라 상관 표준화가 0으로 나뉜다. 기대: 0.3으로 채우고 응답은 정상. → Task 1 `test_correlation_constant_series_is_filled`.
2. **같은 종목이 두 줄**: 비중이 둘로 갈려 위험 기여가 반씩 보인다. 기대: 400과 어느 행인지. → Task 4 `test_duplicate_holding_is_400`.
3. **미국 종목만 들고 있고 국내 예측이 비어 있음**: 국내 `as_of`를 못 구해도 미국 계산은 돼야 한다. 기대: 보유한 시장만 503 판정, 응답 `as_of`에는 있는 시장만. → Task 3 `test_market_without_forecasts_only_matters_when_held`.
4. **환율 행이 없을 때 미국 자산·달러 현금**: 기대: 503 `배치 결과가 아직 없습니다.` → Task 3 `test_no_fx_row_with_usd_asset_is_unavailable`.
5. **수량이 0이거나 매우 큰 수**: 0은 400(음수와 같이 `quantity`는 0보다 커야 한다), 큰 수는 그대로 계산. → Task 4 `test_zero_quantity_is_400`.

---

### Task 1: 의존성·`risk` 앱·`profiles.py`·배열 준비 함수

**Files:**
- Modify: `backend/requirements.txt` — `numpy>=2.1,<2.3`, `pandas>=2.2,<2.3`, `scikit-learn>=1.6,<1.7` 추가
- Modify: `backend/config/settings.py` — `INSTALLED_APPS`에 `"risk"`
- Create: `backend/risk/__init__.py`, `backend/risk/apps.py`, `backend/risk/profiles.py`, `backend/risk/calc.py`
- Test: `backend/risk/tests/__init__.py`, `backend/risk/tests/test_calc.py`

**Interfaces:**
- Produces:
  - `profiles.Profile` (frozen dataclass: `target_sigma: float, asset_limit: float, cluster_limit: float, score_cap: int`), `profiles.PROFILES: dict[str, Profile]` 키 `stable/neutral/aggressive`
  - `calc.Z90 = 1.645`, `calc.HORIZON = math.sqrt(20 / 252)`
  - `calc.price_range(p0: float, sigma_ann: float) -> tuple[float, float]`
  - `calc.weekly_log_returns(closes: pd.Series, weeks: int = 156) -> pd.Series` — 입력은 `DatetimeIndex`의 일별 종가, 출력 인덱스는 그 주 금요일 날짜
  - `calc.realized_vol(closes: pd.Series, days: int = 60) -> float` — 일별 로그수익률 표준편차 × √252
  - `calc.fx_adjusted_sigma(sigma_usd: float, usd_returns: pd.Series, krw_returns: pd.Series) -> float`
  - `calc.correlation(returns: pd.DataFrame, min_weeks: int = 52, fill: float = 0.3) -> np.ndarray` — 열 순서 그대로 n×n

- [ ] **Step 1: 실패하는 테스트 작성** (`test_calc.py`, `django.test.SimpleTestCase`)

```python
def test_profiles_match_spec_3_6():
    assert PROFILES["stable"] == Profile(0.08, 0.20, 0.40, 40)
    assert PROFILES["neutral"] == Profile(0.14, 0.30, 0.50, 60)
    assert PROFILES["aggressive"] == Profile(0.22, 0.40, 0.60, 80)

def test_price_range_symmetric_normal():
    lo, hi = price_range(100.0, 0.3)
    assert round(lo, 4) == 87.0204 and round(hi, 4) == 114.9156

def test_weekly_uses_last_trading_day_when_friday_closed():
    # 2026-11-02(월)~11-12(목), 11-06(금)은 있음, 11-13(금)은 휴장
    closes = pd.Series([100, 101, 102, 103, 104, 110, 111, 112, 120],
                       index=pd.to_datetime(["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06",
                                             "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12"]))
    r = weekly_log_returns(closes)
    assert list(r.index.strftime("%Y-%m-%d")) == ["2026-11-13"]
    assert r.iloc[0] == pytest.approx(math.log(120 / 104))

def test_weekly_keeps_last_156():
    closes = pd.Series(range(1, 1500), index=pd.bdate_range("2020-01-01", periods=1499), dtype=float)
    assert len(weekly_log_returns(closes)) == 156

def test_realized_vol_constant_growth_is_zero():
    closes = pd.Series([100 * 1.001 ** i for i in range(61)], index=pd.bdate_range("2026-01-01", periods=61))
    assert realized_vol(closes) == pytest.approx(0.0, abs=1e-12)

def test_fx_adjusted_sigma_scales_by_std_ratio():
    usd = pd.Series([0.01, -0.01, 0.01, -0.01]); krw = pd.Series([0.02, -0.02, 0.02, -0.02])
    assert fx_adjusted_sigma(0.3, usd, krw) == pytest.approx(0.6)

def test_fx_adjusted_sigma_without_history_is_unchanged():
    assert fx_adjusted_sigma(0.3, pd.Series(dtype=float), pd.Series(dtype=float)) == 0.3

def test_correlation_short_history_is_filled():
    # a·b는 156주, c는 30주
    corr = correlation(df_with_lengths({"a": 156, "b": 156, "c": 30}))
    assert corr.shape == (3, 3) and np.allclose(np.diag(corr), 1)
    assert corr[0, 2] == corr[2, 0] == corr[1, 2] == 0.3
    assert np.allclose(corr, corr.T)

def test_correlation_constant_series_is_filled():
    corr = correlation(df_with_lengths({"a": 156, "b": 156}, constant=["b"]))
    assert corr[0, 1] == 0.3

def test_correlation_identical_series_is_near_one():
    corr = correlation(df_with_lengths({"a": 156, "b": 156}, same_as={"b": "a"}))
    assert corr[0, 1] > 0.95
```

`df_with_lengths`는 테스트 파일 안의 도우미: 시드 고정 정규 난수로 156주 인덱스(`W-FRI`) DataFrame을 만들고, 길이가 짧은 열은 앞쪽을 NaN으로, `constant` 열은 0으로, `same_as` 열은 지정한 열과 같게 둔다.

- [ ] **Step 2: 실패 확인**

Run: `docker compose -f infra/docker-compose.yml --env-file .env --profile service up -d --build backend` 후 `docker compose -f infra/docker-compose.yml --env-file .env --profile service exec -T backend python manage.py test risk`
Expected: `ModuleNotFoundError: No module named 'risk'` 또는 import 실패

- [ ] **Step 3: 구현**

- `weekly_log_returns`: `closes.resample("W-FRI").last().dropna()` → `np.log(...).diff().dropna().tail(weeks)`. 장기 휴장으로 한 주가 비면 두 주를 건너뛴 수익률이 되는데, 이는 그대로 둔다.
- `fx_adjusted_sigma`: 두 시리즈의 공통 인덱스에서 표준편차 비율. 공통 값이 2개 미만이거나 달러 표준편차가 0이면 `sigma_usd` 그대로.
- `correlation`: 아래 순서로 만든다.

```python
n = returns.shape[1]
corr = np.full((n, n), fill); np.fill_diagonal(corr, 1.0)
long = [i for i, c in enumerate(returns.columns)
        if returns[c].count() >= min_weeks and returns[c].std() > 0]
sub = returns.iloc[:, long].dropna()
if len(long) >= 2 and len(sub) >= min_weeks:
    z = (sub - sub.mean()) / sub.std()
    cov = LedoitWolf().fit(z.to_numpy()).covariance_
    d = np.sqrt(np.diag(cov))
    corr[np.ix_(long, long)] = cov / np.outer(d, d)
```

- `price_range`·`realized_vol`은 Global Constraints의 식 그대로.

- [ ] **Step 4: 통과 확인** — 같은 명령, Expected: 10 tests OK

- [ ] **Step 5: 커밋**

```bash
git add backend/requirements.txt backend/config/settings.py backend/risk
git commit -m "feat(backend): risk 앱과 가격 범위·주간 수익률·상관 계산 추가"
```

### Task 2: `portfolio_risk`·묶음 위험 기여·경고

**Files:**
- Modify: `backend/risk/calc.py`
- Test: `backend/risk/tests/test_calc.py`

**Interfaces:**
- Consumes: `Z90`, `HORIZON`, `profiles.Profile`
- Produces:
  - `calc.PortfolioRisk` (dataclass): `sigma_p: float, risk_share: np.ndarray, color_ratio: np.ndarray, monthly_loss_krw: float, price_range_krw: tuple[float, float], effective_n: float, diversification: float`
  - `calc.portfolio_risk(weights: np.ndarray, sigmas: np.ndarray, corr: np.ndarray, total_krw: float) -> PortfolioRisk`
  - `calc.group_risk_share(values: np.ndarray, groups: list[str]) -> dict[str, float]` — 같은 묶음의 값을 더한다(비중에도, 위험 기여 비율에도 쓴다). 순서는 처음 나온 순서
  - `calc.warnings(result: PortfolioRisk, assets: list[dict], group_share: dict[str, float], profile: Profile) -> list[dict]` — `assets[i]`는 `market`·`symbol`(현금은 둘 다 없음)을 가진 dict, 순서는 `result.risk_share`와 같다

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_perfect_correlation_sigma_is_weighted_sum():
    r = portfolio_risk(np.array([0.5, 0.5]), np.array([0.2, 0.4]), np.ones((2, 2)), 1_000_000)
    assert r.sigma_p == pytest.approx(0.3) and r.diversification == pytest.approx(0.0)

def test_krw_cash_only_is_zero_without_division():
    r = portfolio_risk(np.array([1.0]), np.array([0.0]), np.eye(1), 1_000_000)
    assert r.sigma_p == 0 and r.monthly_loss_krw == 0 and r.price_range_krw == (1_000_000, 1_000_000)
    assert r.risk_share.tolist() == [0.0] and r.color_ratio.tolist() == [0.0] and r.diversification == 0

def test_two_asset_hand_example():
    # w=(0.6,0.4), σ=(0.2,0.3), ρ=0.5 → σp² = 0.0144·3 = 0.0432
    corr = np.array([[1, 0.5], [0.5, 1]])
    r = portfolio_risk(np.array([0.6, 0.4]), np.array([0.2, 0.3]), corr, 1_000_000)
    assert r.sigma_p == pytest.approx(0.207846, abs=1e-6)
    assert r.risk_share == pytest.approx([0.5, 0.5])
    assert r.color_ratio == pytest.approx([0.833333, 1.25], abs=1e-6)
    assert r.effective_n == pytest.approx(1.923077, abs=1e-6)
    assert r.diversification == pytest.approx(0.133975, abs=1e-6)
    assert r.monthly_loss_krw == pytest.approx(96321.34, abs=0.01)
    assert r.price_range_krw == pytest.approx((908172.14, 1101112.84), abs=0.01)

def test_risk_share_sums_to_one_with_cash():
    corr = np.array([[1, 0.2, 0.3], [0.2, 1, 0.3], [0.3, 0.3, 1]])
    r = portfolio_risk(np.array([0.3, 0.5, 0.2]), np.array([0.25, 0.4, 0.0]), corr, 1.0)
    assert r.risk_share.sum() == pytest.approx(1.0) and r.color_ratio[2] == 0

def test_group_risk_share_sums_by_group():
    assert group_risk_share(np.array([0.2, 0.5, 0.3]), ["x", "y", "x"]) == pytest.approx({"x": 0.5, "y": 0.5})

def test_no_asset_warning_under_five_assets():
    # 4개 자산, 하나가 위험 기여 90%: 자산 경고 없음, 묶음 경고는 있음
    ...  # assert {"type": "asset_over_limit", ...} not in warnings, {"type": "cluster_over_limit", "cluster_id": "kr-sector-반도체"} in warnings

def test_asset_warning_names_market_and_symbol():
    # 5개 자산, 첫 자산 위험 기여 0.35 > 중립 0.30
    ...  # assert {"type": "asset_over_limit", "market": "kr", "symbol": "005930"} in warnings

def test_sigma_over_target():
    ...  # sigma_p 0.15 > 중립 0.14 → {"type": "sigma_over_target"} in warnings, 0.14 정확히 같으면 없음
```

`...` 자리는 위 주석의 값으로 `PortfolioRisk`를 직접 만들어 `warnings`를 부른다.

- [ ] **Step 2: 실패 확인** — `manage.py test risk`, Expected: `ImportError: cannot import name 'portfolio_risk'`

- [ ] **Step 3: 구현** — 명세서 3.4 식 그대로. `Σ = D R D`, `σ_p = √(wᵀΣw)`. `σ_p == 0`이면 `risk_share`·`color_ratio`를 0 배열로, `diversification`은 `Σwσ == 0`이면 0. `color_ratio = risk_share / w`는 `w == 0` 또는 `σ_i == 0`인 칸을 0으로(`np.divide(..., where=...)`). 경고 비교는 모두 `>`(같으면 경고 없음, 3.6 "넘으면"). 경고 순서: `sigma_over_target`, `asset_over_limit`(자산 순서), `cluster_over_limit`(묶음이 처음 나온 순서).

- [ ] **Step 4: 통과 확인** — Expected: 18 tests OK

- [ ] **Step 5: 커밋** — `feat(backend): 포트폴리오 위험도·위험 기여·경고 계산 추가`

### Task 3: `data.py` — 배치 표 읽기와 주간 수익률 캐시

**Files:**
- Create: `backend/risk/data.py`
- Test: `backend/risk/tests/fixtures.py`(테스트 데이터 도우미), `backend/risk/tests/test_data.py`

**Interfaces:**
- Consumes: `calc.weekly_log_returns`, `calc.realized_vol`, `calc.fx_adjusted_sigma`
- Produces:
  - `data.Unavailable(Exception)` — 배치 결과가 없을 때. 뷰가 503으로 바꾼다
  - `data.latest_as_of() -> dict[str, date]` — 예측이 있는 시장만 키로
  - `data.load_assets(holdings: list[dict]) -> tuple[list[dict], dict]` — 입력은 검증을 통과한 행(`{"market","symbol","quantity"}` 또는 `{"cash_currency","quantity"}`). 없는 종목·시세 없는 종목은 `rest_framework.exceptions.ValidationError({"holdings": [행별 dict]})`로 던진다. 반환:
    - 자산 dict 목록(입력 순서): `market, symbol, name, currency, asset_class, risk_bucket, sector, price, quantity, value_krw, sigma, fallback, score, forecast_method, cash_currency(현금만)`
    - 메타 `{"as_of": {"kr": "YYYY-MM-DD", ...}, "returns": pd.DataFrame}` — `returns`의 열 순서는 자산 순서, 미국 자산·달러 현금은 원화 기준 주간 로그수익률, 원화 현금은 전부 NaN
  - `tests/fixtures.py`: `make_instrument(market, symbol, *, weeks=160, sigma=0.3, forecast=True, sector="반도체", is_etf=False, asset_class="equity", as_of=date(2026, 11, 17), seed=0) -> Instrument` — 일별 종가 `weeks`주치를 `bulk_create`, 예측·점수 행을 `as_of`에 넣는다. `make_fx(last=date(2026, 11, 17), days=1100, rate=1400.0)`

- [ ] **Step 1: 실패하는 테스트 작성** (`TestCase`, `@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})`, `setUp`에서 `cache.clear()`)

```python
def test_two_markets_keep_their_own_as_of():          # 경계 사례 1
    make_instrument("kr", "005930", as_of=date(2026, 11, 17)); make_instrument("us", "AAPL", as_of=date(2026, 11, 16)); make_fx()
    _, meta = load_assets([{"market": "kr", "symbol": "005930", "quantity": 1}, {"market": "us", "symbol": "AAPL", "quantity": 1}])
    assert meta["as_of"] == {"kr": "2026-11-17", "us": "2026-11-16"}

def test_missing_forecast_uses_market_p75_and_fallback():   # 경계 사례 2
    for i, s in enumerate([0.1, 0.2, 0.3, 0.4, 0.5]): make_instrument("kr", f"00000{i}", sigma=s, seed=i)
    make_instrument("kr", "999999", forecast=False)
    assets, _ = load_assets([{"market": "kr", "symbol": "999999", "quantity": 1}])
    assert assets[0]["fallback"] is True and assets[0]["sigma"] == pytest.approx(0.4)   # np.percentile([.1,.2,.3,.4,.5], 75)

def test_us_value_uses_latest_usdkrw_and_fx_adjusted_sigma(): ...  # value_krw == close × quantity × 1400, sigma ≠ 예측값(환율 수익률을 더했으므로)
def test_usd_cash_sigma_is_60d_fx_vol(): ...                   # sigma == realized_vol(fx 종가), value_krw == quantity × 1400
def test_krw_cash_has_zero_sigma_and_nan_returns(): ...
def test_unknown_symbol_error_points_to_row():
    with pytest.raises(ValidationError) as e:
        load_assets([{"cash_currency": "KRW", "quantity": 1}, {"market": "kr", "symbol": "000000", "quantity": 1}])
    assert e.value.detail == {"holdings": [{}, {"symbol": ["없는 종목입니다."]}]}
def test_market_without_forecasts_only_matters_when_held(): ...  # 미국만 예측 있음: 미국 종목은 계산, 국내 종목을 넣으면 Unavailable
def test_no_fx_row_with_usd_asset_is_unavailable(): ...
def test_weekly_returns_are_cached():
    make_instrument("kr", "005930"); load_assets([...])
    with self.assertNumQueries(N): load_assets([...])   # 두 번째 호출은 일봉을 다시 읽지 않는다(N은 첫 호출보다 1 적다)
```

- [ ] **Step 2: 실패 확인** — `manage.py test risk.tests.test_data`, Expected: `ModuleNotFoundError: No module named 'risk.data'`

- [ ] **Step 3: 구현** — 쿼리는 자산 수와 상관없이 고정 개수로 한다(30개 300ms).
  - 종목: `Instrument.objects.filter(Q(market=..., symbol=...) | ...)` 한 번.
  - `latest_as_of`: `VolForecast.objects.values("instrument__market").annotate(Max("as_of"))` 한 번.
  - 예측·점수: 시장별 `as_of`에서 보유 종목 것만 각 한 번. 75백분위는 시장별 `as_of`의 `sigma_ann` 전체에서 `np.percentile(..., 75)`, 캐시 키 `vol75:{market}:{as_of}`.
  - 종가: `PriceDaily.objects.filter(instrument__in=..., date__lte=as_of).order_by("instrument_id", "-date").distinct("instrument_id")` 한 번.
  - 주간 수익률: 캐시 키 `wret:{market}:{symbol}:{as_of}`(명세서 3.4), 없는 것만 `date >= as_of − 160주` 일봉을 한 번에 읽어 `weekly_log_returns`. 환율 주간 수익률은 `wret:fx:usdkrw:{마지막 환율 날짜}`. 캐시 만료 1일.
  - 미국 자산 원화 수익률 = 달러 수익률 + 환율 수익률(공통 주만). `sigma = fx_adjusted_sigma(예측 또는 75백분위, 달러 수익률, 원화 수익률)`.
  - 시세 없는 종목은 `{"symbol": ["시세가 없는 종목입니다."]}`.

- [ ] **Step 4: 통과 확인** — Expected: test_data 전부 OK

- [ ] **Step 5: 커밋** — `feat(backend): 위험 계산용 배치 표 읽기와 주간 수익률 캐시 추가`

### Task 4: `POST /api/portfolio/evaluate`와 명세서

**Files:**
- Create: `backend/risk/serializers.py`, `backend/risk/views.py`
- Modify: `backend/config/urls.py` — `not_found` 줄 위에 `path("api/portfolio/evaluate", risk_views.evaluate)`
- Modify: `docs/spec.md` 4.3 — 요청 `risk_profile`, 응답에 더한 필드(`currency, asset_class, risk_bucket, price, quantity`, 현금 행의 `cash_currency`), `method`의 `sector_fallback`, 오류 예시, 503
- Test: `backend/risk/tests/test_evaluate.py`

**Interfaces:**
- Consumes: `data.load_assets`, `data.Unavailable`, `calc.correlation`, `calc.portfolio_risk`, `calc.group_risk_share`, `calc.warnings`, `profiles.PROFILES`
- Produces: 명세서 4.3 응답. 자산 행 = `market, symbol, name, currency, asset_class, risk_bucket, price, quantity, value_krw, weight, sigma, risk_share, color_ratio, cluster_id, score, fallback`(현금은 `market`·`symbol`·`name`·`price`·`score` 없이 `cash_currency`). `clusters` = `cluster_id, name, weight, risk_share`. 금액(`total_krw`, `value_krw`, `monthly_loss_krw`, `price_range_krw`)은 반올림한 정수, 나머지 비율은 소수 그대로.

- [ ] **Step 1: 실패하는 테스트 작성** (Task 3과 같은 캐시 설정, `self.client.post("/api/portfolio/evaluate", body, content_type="application/json")`)

```python
def test_response_shape_and_profile_defaults_to_neutral(): ...   # 200, 키 집합 == 명세서 4.3 + 더한 필드, profile == {"target_sigma": 0.14, "asset_limit": 0.30, "cluster_limit": 0.50}, "lw@1" in method
def test_risk_profile_param_overrides(): ...                      # "risk_profile": "stable" → target_sigma 0.08
def test_unknown_risk_profile_is_400(): ...                       # fields == {"risk_profile": [...]}
def test_krw_cash_only():                                         # 경계 사례 3
    r = post({"holdings": [{"cash_currency": "KRW", "quantity": 1_000_000}]})
    assert r.status_code == 200 and r.json()["sigma_p"] == 0 and r.json()["assets"][0]["color_ratio"] == 0
def test_empty_holdings_is_400(): ...                             # fields == {"holdings": [...]}
def test_negative_quantity_is_400(): ...                          # fields == {"holdings": [{"quantity": [...]}]}
def test_zero_quantity_is_400(): ...
def test_duplicate_holding_is_400(): ...
def test_row_needs_symbol_or_cash_currency(): ...                 # {"quantity": 1}만 → 400
def test_sector_fallback_groups():
    # 반도체 주식 2개 + 채권 ETF 1개 → cluster_id {"kr-sector-반도체", "asset-bond"}, 반도체 name == "반도체", asset-bond name is None, "sector_fallback" in method
def test_unavailable_is_503(): ...                                # 예측 없는 시장의 종목 → 503 {"detail": "배치 결과가 아직 없습니다."}
def test_thirty_assets_under_300ms():
    # 국내 20 + 미국 10, 한 번 불러 캐시를 채운 뒤 두 번째 호출을 잰다
    t = time.perf_counter(); r = post(body); ms = (time.perf_counter() - t) * 1000
    assert r.status_code == 200 and ms < 300, ms
```

- [ ] **Step 2: 실패 확인** — Expected: 404 `없는 API 경로입니다.`

- [ ] **Step 3: 구현**
  - `HoldingSerializer`: `market`(`kr`/`us`), `symbol`, `cash_currency`(`KRW`/`USD`), `quantity`(`FloatField(min_value=0, ...)` + `validate_quantity`에서 `> 0`). `validate`에서 종목 두 필드와 `cash_currency` 중 정확히 한쪽만 있게 한다.
  - `EvaluateSerializer`: `holdings = HoldingSerializer(many=True, allow_empty=False, max_length=100)`, `risk_profile = ChoiceField(PROFILES, required=False)`. `validate_holdings`에서 같은 `(market, symbol)`이나 같은 `cash_currency`가 두 번이면 `"같은 자산이 두 번 들어 있습니다."`.
  - 구현하며 바뀐 것(최종 리뷰·자체 점검): `allow_empty`·`max_length`는 `{"non_field_errors": [...]}` dict를 줘서 명세서 4.3의 목록 오류 모양과 어긋나, `list_serializer_class`(`HoldingList`)에서 목록 아님·빈 목록·100행 초과를 행 검사보다 먼저 막는다. 중복은 목록 전체 오류가 아니라 두 번째 행의 `symbol`(현금은 `cash_currency`) 오류다. 수량은 유한하고 10¹⁵ 이하여야 하고, 평가액 합계가 float 하한 아래로 떨어져 0이면 400이다. 최신 종가는 시장 기준일 전 1년 안에서만 찾는다(커밋 bcdeaa9·bcc6c09와 그 뒤 수정).
  - 뷰: `@api_view(["POST"])`, `@permission_classes([AllowAny])`. `data.Unavailable` → 503 `{"detail": ...}`. 비중 = `value_krw ÷ 합계`. 묶음은 '이 계획에서 정한 것' 9번. `corr = correlation(meta["returns"])`.
  - 명세서 4.3을 고친다. 고친 뒤 `docs/superpowers/plans/2026-12-03-stage3-cards.md` 약속 2의 오류 줄도 `fields` 형식으로 고친다(이 파일이 develop에 없으면 건너뛰고 지환 님에게 알린다).

- [ ] **Step 4: 통과 확인** — `manage.py test` 전체, Expected: 기존 12 + risk 전부 OK, `test_thirty_assets_under_300ms`의 실제 ms를 출력해 카드 '확인 방법'에 적는다

- [ ] **Step 5: 실제 데이터로 확인** — 로컬 DB에 배치 결과가 있으면:

```bash
curl -s -X POST localhost:8001/api/portfolio/evaluate -H "Content-Type: application/json" \
  -d '{"holdings":[{"market":"kr","symbol":"005930","quantity":10},{"market":"us","symbol":"AAPL","quantity":5},{"cash_currency":"KRW","quantity":1000000}]}'
```

Expected: 200, `as_of`에 `kr`·`us`, `assets[].risk_share` 합 ≈ 1. 캐시가 빈 첫 호출과 두 번째 호출 시간을 `curl -w "%{time_total}"`로 재서 카드에 남긴다.

- [ ] **Step 6: 커밋** — `feat(backend): 포트폴리오 evaluate API 추가` (명세서 수정은 같은 커밋)
