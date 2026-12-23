# ETF 보강(종류 늘리기·군집 배정) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 분류표의 ETF를 21개에서 약 60개로 늘리고, 업종·테마 주식 ETF를 그 ETF와 가장 같이 움직이는 군집에 붙여 ETF와 개별 주식 사이의 집중 위험이 묶음 한도에 잡히게 한다.

**Architecture:** 목록은 지금처럼 `etf_category.csv`에 손으로 적고 `broad` 열을 더한다. 미국 ETF의 KIS 거래소 코드는 하드코딩 목록(`US_ETF`) 대신 이미 받아 둔 Nasdaq Trader 파일에서 찾는다. 군집 배치(`cluster.py`)는 군집 트리를 그대로 만든 뒤, 대상 ETF의 주간 잔차를 같은 시장 수익률로 구해 핵심 소속 평균과의 상관이 가장 높은 하위 군집에 `role = "etf"`로 붙인다. 번호·이름·중심 종목·후보는 바뀌지 않는다.

**Tech Stack:** Python, pandas, numpy, PySpark(드라이버 numpy 계산), KIS 시세 API(조회만), Airflow, Django(변경 없음, 확인만).

**Spec:** `docs/spec.md` 2절 수집 표(ETF 분류표·국내 ETF 일봉 행), 3.5(군집 1·5·6번, 후보), 3.7(자산 분류), 4.3(묶음 `role`). 별도 설계 문서는 없고 아래 '결정'이 설계를 대신한다.

## 결정 (2026-12-08 정훈)

- **목록은 손으로 늘린다.** 자동 전체 수집(미국 ETF 수천 개, 국내 증권상품시세 API)은 하지 않는다. 분류(`asset_class`·`risk_bucket`)를 사람이 정해야 하기 때문이다.
- **시장 전체 지수 ETF는 군집에 붙이지 않는다.** `broad = true`인 ETF(SPY·QQQ·KODEX 200, 그 레버리지·인버스, 다른 나라·지역 지수)는 지금처럼 `asset-equity` 대체 묶음에 둔다. 시장 수익률을 뺀 잔차가 작아 어느 군집에 붙든 근거가 약하다.
- **ETF는 이번에 카드 후보로 내지 않는다.** 군집 배정은 묶음(집중 위험) 계산에만 쓴다. `cluster_candidates.py`는 지금처럼 `hub`·`core`만 읽으므로 `etf` 행은 저절로 빠진다.

## Global Constraints

- 데이터 출처는 KIS·Nasdaq Trader 공식 파일만. KIS는 실전 앱키이고 시세 조회만 한다(주문 API 금지).
- `.env`, `data/`, `.kis_token.json`은 커밋하지 않고 키 값을 출력하지 않는다.
- 분류 규칙(명세서 3.7): 주식·주식 ETF `equity/risky`, 단기채·중기 국채 `bond/safe`, 장기채(만기 10년 이상)·하이일드 `bond/risky`, 원자재·선물 `commodity/risky`, 레버리지·인버스는 기초자산대로이고 `risky`·`leveraged = true`, 머니마켓 `cash/safe`.
- `broad`는 `equity` 행에만 `true`가 될 수 있다.
- 군집 배정 대상: `is_etf = true`이고 `asset_class = "equity"`이고 `broad ≠ "true"`이고 주간 수익률이 `MIN_WEEKS`(83주) 이상인 ETF.
- ETF는 군집 번호 물려받기(`prev_numbers`), 중심 종목, 군집 이름, 상위 군집 계산, `gold/cluster_eval` 통계에 넣지 않는다. 이 값들이 ETF 추가 전후로 같아야 한다.
- 브랜치 `feature/model-etf-coverage`(develop에서). 커밋은 `<타입>(<영역>): <한글 요약>`, 영역은 수집 `collect`, 군집 `model`, 명세서 `docs`.
- 주석은 '왜'만, 한글, 근거가 명세서에 있으면 절 번호.

## Review Focus

1. **HDFS ref의 분류표가 옛것(`broad` 열 없음)일 때 `cluster.py`가 돈다** → 열이 없으면 ETF 배정을 건너뛰지 말고 실패해야 한다(조용히 빠지면 ETF가 계속 대체 묶음에 남는데 아무도 모른다). Task 2의 `test_etf_targets_require_broad_column`.
2. **인버스 ETF(KODEX 인버스, SQQQ 등)가 기초 지수와 반대로 움직인다** → 상관이 음수라 어느 군집에도 붙지 않아야 한다. 절댓값으로 비교하면 반대로 움직이는 헤지가 집중 위험으로 잡힌다. Task 2의 `test_assign_etfs_inverse_not_attached`.
3. **ETF가 붙어도 군집 번호·이름·중심 종목·후보가 바뀌면 안 된다** → `prev_numbers`와 후보는 `hub`·`core`만 읽어야 한다. Task 2의 `test_prev_numbers_ignore_etf_role`, `test_candidates_exclude_etf_role`.
4. **분류표에 오타(없는 티커, ETF가 아닌 종목, Cboe 상장 ETF)를 넣는다** → 수집이 그 종목만 조용히 실패하지 않고 시작 전에 종목 이름을 대며 멈춘다. Task 1의 `test_us_etf_targets_*`.
5. **국내 ETF 코드를 잘못 적는다(이름은 맞고 코드는 다른 ETF)** → 검색과 화면에 엉뚱한 시세가 그 이름으로 나간다. Task 1 Step 6의 KIS 종목명 대조로 막는다(테스트로는 못 잡는다).

---

## File Structure

| 파일 | 할 일 |
| --- | --- |
| `pipelines/collect/etf_category.csv` | 행 추가, `broad` 열 추가 |
| `pipelines/collect/kis_prices.py` | `US_ETF` 상수를 없애고 `us_etf_targets()`로 분류표 + Nasdaq Trader에서 거래소 코드를 찾는다 |
| `pipelines/collect/tests/test_kis_etf.py` | 새로 만든다. 거래소 찾기와 분류표 형식 검사 |
| `pipelines/spark/cluster_tree.py` | `etf_residuals`, `etf_best_clusters`, `assign_etfs`, `MIN_ETF_CORR` |
| `pipelines/spark/cluster.py` | `etf_targets`, `main`에서 ETF 잔차·배정을 붙여 쓴다 |
| `pipelines/spark/tests/test_cluster_tree.py`, `test_cluster.py`, `test_cluster_candidates.py` | 테스트 추가 |
| `backend/market/models.py:148`, `backend/risk/groups.py:18` | 주석의 role 목록에 `etf` 추가(코드 변경 없음) |
| `docs/spec.md` | 2절 표(분류표 열·미국 ETF 목록 출처), 3.5(ETF 배정), 4.3(role 값) |

---

### Task 1: ETF 목록 늘리기와 미국 거래소 코드 자동 찾기

**Files:**
- Modify: `pipelines/collect/etf_category.csv`
- Modify: `pipelines/collect/kis_prices.py:36-46`(`US_ETF`), `:201-205`(`us_etf`), `:330-331`(`update`의 `us_etf` 분기)
- Create: `pipelines/collect/tests/test_kis_etf.py`
- Modify: `docs/spec.md` 2절 표의 '국내 ETF 일봉'·'ETF 분류표' 행

**Interfaces:**
- Produces: `etf_category.csv` 열 `market, symbol, name, asset_class, risk_bucket, leveraged, broad`(`broad`는 `true`/`false`). Task 2가 `broad`를 읽는다.
- Produces: `kis_prices.us_etf_targets(category: Path = ETF_CATEGORY, symbols_dir: Path | None = None) -> dict[str, str]` — 분류표의 `market = us` 티커 → KIS 거래소 코드(`NAS`/`NYS`/`AMS`). `symbols_dir`가 없으면 `raw_dir("us", "symbols")`. `nasdaqlisted.csv`(열 `Symbol`, `ETF`)에 있으면 `NAS`, `otherlisted.csv`(열 `ACT Symbol`, `Exchange`, `ETF`)에 있으면 `us_symbols.EXCH`로 거래소 이름을 얻고 기존 `KIS_EXCD`로 바꾼다. 다음 경우 해당 티커를 모두 적어 `SystemExit`: 두 파일 어디에도 없음, `ETF ≠ "Y"`, `KIS_EXCD`에 없는 거래소(Cboe BZX·IEX).

추가할 행(코드는 Step 6에서 KIS 종목명으로 확인하고, 다르면 바로잡는다. 기존 21행은 `broad`만 채운다: SPY·QQQ·IWM·EWY·069500은 `true`, 나머지 `false`):

| market | symbol | name | asset_class | risk_bucket | leveraged | broad |
| --- | --- | --- | --- | --- | --- | --- |
| kr | 229200 | KODEX 코스닥150 | equity | risky | false | true |
| kr | 122630 | KODEX 레버리지 | equity | risky | true | true |
| kr | 114800 | KODEX 인버스 | equity | risky | true | true |
| kr | 252670 | KODEX 200선물인버스2X | equity | risky | true | true |
| kr | 360750 | TIGER 미국S&P500 | equity | risky | false | true |
| kr | 133690 | TIGER 미국나스닥100 | equity | risky | false | true |
| kr | 091160 | KODEX 반도체 | equity | risky | false | false |
| kr | 091230 | TIGER 반도체 | equity | risky | false | false |
| kr | 305720 | KODEX 2차전지산업 | equity | risky | false | false |
| kr | 091170 | KODEX 은행 | equity | risky | false | false |
| kr | 102970 | KODEX 증권 | equity | risky | false | false |
| kr | 091180 | KODEX 자동차 | equity | risky | false | false |
| kr | 117700 | KODEX 건설 | equity | risky | false | false |
| kr | 266420 | KODEX 헬스케어 | equity | risky | false | false |
| kr | 117680 | KODEX 철강 | equity | risky | false | false |
| kr | 139260 | TIGER 200 IT | equity | risky | false | false |
| kr | 273130 | KODEX 종합채권(AA-이상)액티브 | bond | safe | false | false |
| kr | 305080 | TIGER 미국채10년선물 | bond | risky | false | false |
| kr | 304660 | KODEX 미국채울트라30년선물(H) | bond | risky | false | false |
| kr | 132030 | KODEX 골드선물(H) | commodity | risky | false | false |
| kr | 423160 | KODEX KOFR금리액티브(합성) | cash | safe | false | false |
| us | VOO | Vanguard S&P 500 ETF | equity | risky | false | true |
| us | VTI | Vanguard Total Stock Market ETF | equity | risky | false | true |
| us | EFA | iShares MSCI EAFE ETF | equity | risky | false | true |
| us | EEM | iShares MSCI Emerging Markets ETF | equity | risky | false | true |
| us | TQQQ | ProShares UltraPro QQQ | equity | risky | true | true |
| us | SQQQ | ProShares UltraPro Short QQQ | equity | risky | true | true |
| us | XLY | Consumer Discretionary Select Sector SPDR Fund | equity | risky | false | false |
| us | XLI | Industrial Select Sector SPDR Fund | equity | risky | false | false |
| us | XLP | Consumer Staples Select Sector SPDR Fund | equity | risky | false | false |
| us | XLU | Utilities Select Sector SPDR Fund | equity | risky | false | false |
| us | XLB | Materials Select Sector SPDR Fund | equity | risky | false | false |
| us | XLRE | Real Estate Select Sector SPDR Fund | equity | risky | false | false |
| us | XLC | Communication Services Select Sector SPDR Fund | equity | risky | false | false |
| us | SOXL | Direxion Daily Semiconductor Bull 3X Shares | equity | risky | true | false |
| us | HYG | iShares iBoxx $ High Yield Corporate Bond ETF | bond | risky | false | false |
| us | TIP | iShares TIPS Bond ETF | bond | safe | false | false |
| us | SGOV | iShares 0-3 Month Treasury Bond ETF | cash | safe | false | false |
| us | SLV | iShares Silver Trust | commodity | risky | false | false |
| us | USO | United States Oil Fund | commodity | risky | false | false |

- [ ] **Step 1: 실패하는 테스트 작성** — `pipelines/collect/tests/test_kis_etf.py`

```python
def test_us_etf_targets_maps_exchange(tmp_path):
    # nasdaqlisted: TQQQ(ETF=Y), otherlisted: SPY(Exchange=P, ETF=Y), IEF... 를 tmp에 쓰고, 분류표에 us TQQQ·SPY와 kr 069500
    assert kis_prices.us_etf_targets(cat, tmp_path) == {"TQQQ": "NAS", "SPY": "AMS"}

def test_us_etf_targets_unknown_symbol_fails(tmp_path):      # 분류표 us ZZZZ가 두 파일 어디에도 없음
    with pytest.raises(SystemExit, match="ZZZZ"): ...

def test_us_etf_targets_not_etf_fails(tmp_path):             # otherlisted에 있지만 ETF=N
    with pytest.raises(SystemExit, match="AAA"): ...

def test_us_etf_targets_unsupported_exchange_fails(tmp_path): # otherlisted Exchange=Z(Cboe BZX)
    with pytest.raises(SystemExit, match="ARKK"): ...

def test_category_file_is_well_formed():
    cat = pd.read_csv(kis_prices.ETF_CATEGORY, dtype=str, keep_default_na=False)
    assert list(cat.columns) == ["market", "symbol", "name", "asset_class", "risk_bucket", "leveraged", "broad"]
    assert not cat.duplicated(["market", "symbol"]).any()
    assert set(cat.asset_class) <= {"equity", "bond", "commodity", "cash", "other"}
    assert set(cat.risk_bucket) <= {"safe", "risky"}
    assert set(cat.leveraged) <= {"true", "false"} and set(cat.broad) <= {"true", "false"}
    assert (cat.loc[cat.leveraged == "true", "risk_bucket"] == "risky").all()   # 명세서 3.7
    assert (cat.loc[cat.broad == "true", "asset_class"] == "equity").all()
    assert cat.loc[cat.market == "kr", "symbol"].str.fullmatch(r"\d{6}").all()
    assert {("kr", "069500"), ("us", "SPY"), ("kr", "114260"), ("us", "AGG")} <= set(zip(cat.market, cat.symbol))  # INDEX_ETF·BOND_ETF
```

- [ ] **Step 2: 실패 확인** — 저장소 루트에서 `.venv\Scripts\python -m pytest pipelines/collect/tests/test_kis_etf.py -q` → `AttributeError: ... has no attribute 'us_etf_targets'`, 분류표 테스트는 열 목록 불일치로 실패.

- [ ] **Step 3: 구현** — `us_etf_targets`를 위 Interfaces대로 쓰고, `US_ETF`를 지운다. `us_etf()`와 `update("us_etf")`는 `us_etf_targets().items()`를 쓰고, `write_meta`의 `symbols`는 그 dict를 그대로 적는다. `US_ETF` 위 주석(BIL·SHY 분류 이유)은 명세서 3.7 표에 이미 있으므로 지운다. `etf_category.csv`에 `broad` 열과 위 표의 행을 더한다(행 순서는 지금처럼 미국 → 국내).

- [ ] **Step 4: 통과 확인** — 같은 명령 → 5 passed. `.venv\Scripts\python -m pytest pipelines/collect/tests -q`도 모두 통과.

- [ ] **Step 5: 실제 파일로 확인** — `.venv\Scripts\python -c "import sys; sys.path.insert(0,'pipelines/collect'); import kis_prices; print(kis_prices.us_etf_targets())"` → 미국 34개가 모두 나오고 SPY `AMS`, SOXX `NAS`, TLT `NAS`가 기존 하드코딩 값과 같다. 실패하면 메시지의 티커를 고친다.

- [ ] **Step 6: 국내 코드 확인(KIS 조회만)** — 국내 26개 코드마다 `kis.get("/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", "FHKST03010100", {...})["output1"]["hts_kor_isnm"]`을 읽어 분류표 `name`과 나란히 출력하는 일회성 명령을 돌린다(파일로 남기지 않는다). 공백·괄호 표기만 다르면 분류표를 KIS 이름에 맞추고, 다른 ETF가 나오거나 비어 있으면 그 행의 코드를 바로잡는다. 26개가 모두 같은 ETF여야 다음으로 간다.

- [ ] **Step 7: 백필** — `.venv\Scripts\python pipelines/collect/kis_prices.py kr_etf`, `... us_etf` → `data/raw/kr/kis_etf_daily/`에 26개, `data/raw/us/kis_etf_daily/`에 34개 CSV, `_failed.csv` 없음. 새 파일의 첫 날짜가 2016-01 또는 그 ETF의 상장일 근처인지 몇 개 훑는다.

- [ ] **Step 8: 명세서** — 2절 표: '국내 ETF 일봉' 행의 1차 목록 문구를 "`etf_category.csv`의 `market = kr` 행"으로, 'ETF 분류표' 행의 열 목록에 `broad`(시장 전체 지수 ETF, 3.5 군집 배정에서 뺀다)를 더하고 "미국 16개" 문구를 "미국 ETF(거래소 코드는 Nasdaq Trader 파일에서 찾는다)"로 바꾼다. 미국 ETF 일봉 행이 따로 있으면 거기도 같은 출처를 적는다. 맨 끝 '국내 ETF 1차 목록' 표 행도 지금 목록에 맞춘다.

- [ ] **Step 9: 커밋**

```bash
git add pipelines/collect/etf_category.csv pipelines/collect/kis_prices.py pipelines/collect/tests/test_kis_etf.py docs/spec.md
git commit -m "feat(collect): ETF 분류표를 업종·채권·원자재 ETF로 늘리고 미국 거래소 코드를 Nasdaq Trader에서 찾기"
```

---

### Task 2: 업종·테마 ETF를 군집에 붙이기

**Files:**
- Modify: `pipelines/spark/cluster_tree.py` (`market_residuals` 근처에 `etf_residuals`, `attach_weak` 근처에 `assign_etfs`, 상수 `MIN_ETF_CORR`)
- Modify: `pipelines/spark/cluster.py` (`etf_targets` 추가, `main`)
- Test: `pipelines/spark/tests/test_cluster_tree.py`, `test_cluster.py`, `test_cluster_candidates.py`
- Modify: `backend/market/models.py:148`, `backend/risk/groups.py:18` 주석
- Modify: `docs/spec.md` 3.5, 4.3

**Interfaces:**
- Consumes: Task 1의 `etf_category.csv` `broad` 열(HDFS ref, `silver._ref`로 읽는다).
- Produces:
  - `cluster_tree.MIN_ETF_CORR: float = 0.15` — 시작값은 약한 소속 하한(`MeaningParams.min_weak`)과 같다. Task 3이 확정한다.
  - `cluster_tree.etf_residuals(close_etf: pd.DataFrame, close: pd.DataFrame, cap: pd.Series) -> tuple[pd.Index, np.ndarray]` — 같은 105주 × 종목 종가 표 둘. 주식 쪽(`close`, `cap`)으로 `market_residuals`와 같은 시장 수익률(√시가총액 가중)을 만들고, ETF 주간 수익률(`weekly_returns`, 83주 미만 ETF는 빠진다)을 그 수익률에 `residualize`한다. 반환은 (남은 ETF, ETF × 104주 잔차). 시장 수익률 계산은 `market_residuals`와 한 함수를 함께 쓰도록 내부 도우미로 뽑는다(`market_residuals`의 시그니처와 반환은 그대로, `model/cluster_eval/joint.py`가 쓴다).
  - `cluster_tree.etf_best_clusters(E_etf: np.ndarray, etf_market: np.ndarray, etf_symbol: np.ndarray, E: np.ndarray, u: Universe, members: pd.DataFrame) -> pd.DataFrame` — `members`는 `build_tree(...).members`, `E`·`u`는 `build_tree`에 넣은 것. 하위 군집마다 `role ∈ {hub, core}` 종목의 단위 잔차 평균 줄을 만들고(`attach_weak`의 `_unit_rows`·`_cluster_means`와 같은 계산), ETF마다 내적이 가장 큰 군집을 고른다. 반환은 대상 ETF 전부 한 행씩 `market, symbol, cluster_id, corr`(문턱 아래도 남긴다: Task 3이 기준값을 고를 때 본다).
  - `cluster_tree.assign_etfs(best: pd.DataFrame, members: pd.DataFrame, min_corr: float = MIN_ETF_CORR) -> pd.DataFrame` — `best` 중 `corr ≥ min_corr`인 행. 반환 열은 `members`와 같고(`market, symbol, cluster_id, cluster_name, role, parent_id, parent_name`), `role = "etf"`, 이름·상위 군집은 그 군집의 `members` 행에서 복사한다. 붙은 ETF가 없으면 같은 열의 빈 표.
  - `cluster.etf_targets(inst: DataFrame, category: DataFrame) -> DataFrame` — `inst`(silver instrument, 한 시장)에서 `is_etf`이고 `asset_class = "equity"`이고 `category`의 같은 `market, symbol` 행 `broad`가 `"true"`가 아닌 종목. `category`에 `broad` 열이 없으면 `ValueError`(Review Focus 1).

- [ ] **Step 1: 실패하는 테스트 작성**

`test_cluster_tree.py` (합성 잔차: 104주, 요인 f1·f2를 가진 두 군집의 core 3종목씩 + 잡음. `members`는 `build_tree`를 돌리지 않고 손으로 만든 표를 쓴다)

```python
def test_assign_etfs_joins_most_correlated_cluster():
    best = cluster_tree.etf_best_clusters(np.vstack([f1 + 0.3 * noise]), np.array(["us"]), np.array(["SOXX"]), E, u, members)
    assert best.cluster_id.tolist() == ["g-1"] and best.corr[0] > cluster_tree.MIN_ETF_CORR
    got = cluster_tree.assign_etfs(best, members)
    assert got.to_dict("records") == [{"market": "us", "symbol": "SOXX", "cluster_id": "g-1", "cluster_name": "반도체 · A, B",
                                       "role": "etf", "parent_id": "gp-1", "parent_name": "반도체 · A"}]

def test_assign_etfs_below_threshold_left_out():    # ETF 잔차가 독립 잡음 → best에는 한 행, assign_etfs는 members와 같은 열의 빈 표
def test_assign_etfs_inverse_not_attached():        # ETF 잔차 = −f1 → best.corr < 0, assign_etfs 빈 표 (Review Focus 2)
def test_assign_etfs_uses_core_not_weak():          # g-2의 weak 종목만 ETF와 같이 움직이고 core는 아님 → g-2를 고르지 않는다
def test_etf_residuals_removes_stock_market():      # ETF 종가 = 주식 시장 수익률을 그대로 따른 지수 → 잔차 절댓값 최대 < 1e-9
def test_etf_residuals_drops_short_history():       # 수익률 82주인 ETF는 반환 Index에 없다
```

`test_cluster.py`

```python
def test_etf_targets_equity_non_broad_only(spark):
    # inst: A(주식), SOXX(equity), SPY(equity), TLT(bond), GLD(commodity) / category: SOXX broad=false, SPY broad=true, TLT·GLD false
    assert sorted(r.symbol for r in cluster.etf_targets(inst, category).collect()) == ["SOXX"]

def test_etf_targets_require_broad_column(spark):   # category에 broad 열 없음 → ValueError
    with pytest.raises(ValueError, match="broad"): ...

def test_prev_numbers_ignore_etf_role():            # 직전 군집 행에 role="etf" 행을 섞어도 prev_numbers 결과가 같다
```

`test_cluster_candidates.py`

```python
def test_candidates_exclude_etf_role(spark):        # test_candidates_exclude_weak와 같은 모양, role="etf" 행은 후보에 없다
```

- [ ] **Step 2: 실패 확인** — `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/test_cluster_tree.py tests/test_cluster.py tests/test_cluster_candidates.py -q` (`dc` = 저장소 루트에서 `docker compose -f infra/docker-compose.yml --env-file .env --profile batch`) → `etf_best_clusters`·`assign_etfs`·`etf_residuals`·`etf_targets` 없음으로 실패. `test_prev_numbers_ignore_etf_role`과 `test_candidates_exclude_etf_role`은 이미 통과할 수 있다(규칙을 고정하는 테스트다).

- [ ] **Step 3: `cluster_tree.py` 구현** — Interfaces대로. 음수 상관은 그대로 둬 `max`에서 지게 한다(절댓값을 쓰지 않는 이유를 한 줄 주석: 인버스 ETF는 헤지라 집중 위험이 아니다).

- [ ] **Step 4: `cluster.py` 구현** — `etf_targets`를 쓰고, `main`에서:
  1. 분류표는 `_ref(spark, RAW, "etf_category.csv", ["market", "symbol", "broad"])`로 읽고 시장마다 `where(market == m)`해 `etf_targets`에 넘긴다(`_latest_csv`는 파일이 있으면 헤더 열을 그대로 쓰므로 옛 파일이면 `broad`가 없어 `etf_targets`가 멈춘다).
  2. 시장 루프 안에서 주식 `close`를 만든 뒤 같은 `fridays`로 ETF `weekly_closes`를 피벗해 `etf_residuals(close_etf, close, caps)`.
  3. `tree = build_tree(...)` 뒤 `best = etf_best_clusters(...)`, `etf_rows = assign_etfs(best, tree.members)`를 `tree.members`에 이어 붙여 `members_by_market`에 넘긴다. `--dry-run`이면 `best`를 `etf_scores.csv`로도 쓴다. `tree.nodes`·`tree.stats`·`EVAL_SCHEMA`는 건드리지 않는다(`gold/cluster_eval` 파티션끼리 스키마가 달라지면 읽기가 깨진다).
  4. `summary`에 `etf_target=`(대상 수)와 `etf_kr=`·`etf_us=`(붙은 수)를 더한다.

- [ ] **Step 5: 통과 확인** — Step 2 명령 → 모두 통과. `pytest tests -q` 전체도 통과.

- [ ] **Step 6: 주석·명세서**
  - `backend/market/models.py:148`, `backend/risk/groups.py:18`의 role 목록을 `hub·core·weak·etf`로.
  - 명세서 3.5: 5번 뒤에 새 항목 "ETF 배정"을 넣는다 — 대상(Global Constraints의 정의), 잔차(같은 시장 √시가총액 시장 수익률에 회귀, 창 같음), 규칙(핵심 소속 평균 상관 최댓값 ≥ `MIN_ETF_CORR`, 음수는 붙이지 않음), `role = "etf"`, 번호·이름·중심 종목·상위·후보·통계에 넣지 않음, `broad` ETF와 채권·원자재·현금 ETF는 6번 대체 묶음. 6번의 "ETF와 현금은 `asset_class`" 문구를 "군집에 붙지 않은 ETF와 현금은"으로. 1번의 "(ETF 제외)"는 그대로 둔다(군집을 만드는 대상은 여전히 보통주다).
  - 명세서 4.3의 묶음 `role` 값 설명에 `etf`를 더한다.

- [ ] **Step 7: 커밋**

```bash
git add pipelines/spark/cluster_tree.py pipelines/spark/cluster.py pipelines/spark/tests backend/market/models.py backend/risk/groups.py docs/spec.md
git commit -m "feat(model): 업종·테마 ETF를 잔차 상관이 가장 높은 군집에 붙이기"
```

---

### Task 3: 실제 데이터로 배정 확인과 기준값 확정, 끝까지 확인

**Files:**
- Modify(필요할 때만): `pipelines/spark/cluster_tree.py`의 `MIN_ETF_CORR`, `docs/spec.md` 3.5

**Interfaces:**
- Consumes: Task 1의 새 일봉, Task 2의 `cluster.py`.

- [ ] **Step 1: 배치 데이터 갱신** — Airflow에서 `daily_kr`, `daily_us`를 한 번씩 돌린다(`raw_upload_ref`가 새 분류표를, `raw_upload`가 새 일봉을 올리고 `silver`→…→`load_service_db`·`index_es`까지 간다). 두 DAG 모두 성공.

- [ ] **Step 2: dry-run** — `dc exec airflow-scheduler spark-submit --master $SPARK_MASTER_URL --conf spark.driver.memory=4g /opt/project/pipelines/spark/cluster.py --dry-run /tmp/etf_dry` → `etf_scores.csv`(대상 ETF 전부의 가장 가까운 군집과 상관)를 `nodes.csv`의 군집 이름과 이어 붙여 (ETF, 군집 이름, 상관, 붙었는지) 표로 정훈에게 보여 준다. `summary`의 `etf_target`이 국내 10·미국 14 이하인지 본다(업종·테마 비`broad` 주식 ETF 수. 상장 83주 미만이면 빠진다).

- [ ] **Step 3: 판정과 기준값** — 통과 기준:
  - 반도체 ETF(091160·091230·SOXX·SMH·SOXL)는 반도체 업종이 이름에 든 군집에 붙는다.
  - 업종 ETF가 붙은 군집의 이름(가장 많은 업종)이 ETF의 업종과 맞다(XLE→에너지, XLF·091170→금융·은행 등). 맞는 군집이 없어서 안 붙은 것은 통과다.
  - 인버스(114800·252670·SQQQ)와 `broad` ETF는 하나도 붙지 않는다.
  - 업종이 엉뚱한 군집에 붙은 ETF가 있으면 `MIN_ETF_CORR`를 그 ETF들이 빠지는 가장 작은 값(0.05 단위)으로 올리고, 올린 값과 근거(빠진 ETF와 그 상관)를 명세서 3.5 ETF 배정 항목과 상수 위 주석에 적는다. 올려서 반도체 ETF까지 빠지면 멈추고 정훈에게 표를 보여 결정을 받는다.

- [ ] **Step 4: 군집 적재** — `monthly_cluster` DAG를 돌린다(`cluster` → `cluster_candidates` → `load_cluster`). 성공. 같은 as_of 군집이 이미 있으면 그 날짜로 다시 쓴다(`cluster.py`는 더 늦은 as_of만 막는다).

- [ ] **Step 5: 서비스에서 확인** — 로컬 Django로:
  - `POST /portfolio/evaluate`에 국내 반도체 주식 2종목(예: 005930·000660)과 091160을 넣으면 091160의 `cluster_id`가 반도체 주식과 같은 `g-…`이고, 그 묶음의 위험 기여가 ETF를 뺀 요청보다 크다.
  - SPY만 넣으면 `cluster_id`가 `asset-equity`이고 `method`에 `sector_fallback`이 붙는다.
  - `GET /instruments/search?q=반도체&zone=etf`에 091160·091230이 나오고, `q=KOFR`에 423160이, `q=국고채&zone=bond`에 기존 채권 ETF가 그대로 나온다.
  - `GET /instruments/us/SOXL`의 `instrument.leveraged`가 `true`.
  - 큐레이션 카드(`/portfolio/curation`)에 ETF가 나오지 않는다.

- [ ] **Step 6: 커밋**(Step 3에서 값을 바꿨을 때만)

```bash
git add pipelines/spark/cluster_tree.py docs/spec.md
git commit -m "fix(model): ETF 군집 배정 상관 하한을 실제 배정 결과로 조정"
```

---

## 범위 밖

- ETF를 카드 후보로 내기, ETF 추천 점수. 할 때는 3.9 추천 점수에 ETF용 갈래가 없다는 점부터 설계한다.
- 국내 ETF 목록 자동 수집(공공데이터포털 증권상품시세, KRX 승인 뒤 KRX ETF 정보).
- 한 ETF를 여러 군집에 나눠 담기(구성 종목 비중). 지금은 가장 같이 움직이는 군집 하나에 통째로 둔다.
- 6단계 '군집 탐색 화면'에 ETF를 보여 주는 일. 그 카드에서 `role = "etf"` 행을 쓸지 정한다.
