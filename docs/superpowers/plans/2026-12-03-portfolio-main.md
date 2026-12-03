# 주 화면(S3-3) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/portfolio`에서 4구역 편집 표로 종목·현금을 넣고 빼면 400ms 뒤 위험도·예상 월 손실·트리맵·경고가 다시 그려지고, 보유 자산을 저장·불러오기·CSV로 올릴 수 있다(3단계 완료 기준).

**Architecture:** backend에 `portfolio` 앱(Portfolio·Holding·PortfolioSnapshot)과 `GET/PUT /api/portfolio`, `POST /api/portfolio/import-csv`를 더한다. 평가 결과는 기존 `risk.views.evaluate`의 계산을 함수로 빼서 GET/PUT 응답에도 쓴다. frontend는 계산 없는 순수 함수(`src/portfolio.js`, `src/copy.js`)와 Pinia 스토어(`stores/portfolio.js`), 화면 컴포넌트로 나눈다. 순수 함수만 `node --test`로 검사하고 화면은 브라우저로 확인한다.

**Tech Stack:** Django 5 + DRF, PostgreSQL, Vue 3 `<script setup>` + Pinia + vue-echarts(ECharts 5), node:test

**Spec:** `docs/spec.md` 3.4·3.7·4.2·4.3·5.1·5.3·5.5. 카드 JMC-43.

## Global Constraints

- 매수·매도, 저평가·고평가, "안전합니다" 같은 판정 문구를 응답과 화면에 넣지 않는다. 문장 틀은 `src/copy.js` 한 곳(`copy.test.js`가 판정어를 검사한다: 좋·나쁘·안전·싸·비싸·사라·팔아라·매수·매도·저평가·고평가).
- 금액은 원화 정수와 천 단위 구분, 비율은 소수 첫째 자리(`formatKrw`, `formatPct`).
- 계산값 옆에 기준일(`as_of`), `fallback` 자산에는 `FALLBACK_NOTE`("데이터가 부족해 시장 평균으로 계산").
- 가격 범위가 있는 화면에 `<Disclaimer>`.
- 트리맵 색은 `color_ratio`, 1.0이 중립색, 높을수록 붉게, 0.5~2.0에서 고정. 칸 안에 종목명·비중·위험 기여 비율을 글자로도 쓴다.
- API 오류는 `{"detail"}`, 입력 오류는 `fields`. 보유 목록 오류 모양은 evaluate와 같다(`fields.holdings[n]`).
- 사용자 표는 Django만 쓴다. `batch_*`는 읽기만(외래키는 `on_delete=PROTECT`, 기존 모델과 같다).
- 화면 작업에는 interfaces 스킬을 쓴다(`/afk`, `/teardown` 제외).
- 테스트 명령
  - backend: `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile service run --rm --no-deps -T backend python manage.py test`
  - frontend: `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD/frontend:/app" -w /app node:22-alpine npm test` (빌드는 `npm run build`)

## 정한 것

- **범위 밖**: `PUT`의 `rule.stoploss` 발행(Kafka는 5단계), 집중 진단·조정안·큐레이션(4단계), 상단 검색창 교체(JMC-44), 성과 화면.
- `GET /portfolio`는 저장한 보유 자산이 없거나, 배치 결과가 없거나(Unavailable), 저장한 종목이 평가할 수 없는 상태(시세 없음)면 `evaluation: null`을 준다. 500을 내지 않는다. 화면은 `null`이고 행이 있으면 evaluate를 다시 불러 그 오류를 행에 띄운다.
- `PUT`은 빈 목록을 받는다(전부 지우고 저장). evaluate와 같은 행 검사 + `avg_price`·`stop_price`(선택, null 가능, 0 이상 1e15 이하 유한수, 현금 행에는 넣을 수 없음). 없는 종목은 행 오류. 시세가 없는 종목도 저장은 된다.
- `PUT`은 매번 스냅숏 하나를 남긴다(`items`는 저장한 보유 목록 그대로, `from_proposal`은 요청값, 기본 false).
- CSV는 파일 전체를 편집 표와 **바꿔 끼운다**(저장은 안 함). 인코딩은 `utf-8-sig`를 먼저, 실패하면 `cp949`(엑셀 한글 CSV). 1MB·데이터 100행 초과, 필수 열(`market,symbol,quantity`) 없음, 해석 불가는 400 `fields.file`. 나머지는 행별 오류로 돌려준다.
- 편집 중 수량이 비었거나 0 이하·숫자가 아닌 행은 evaluate에 보내지 않고 그 행에 "수량을 넣어 주세요"만 띄운다(입력 중 400 폭주 방지).
- `risk_profile`은 보내지 않는다(evaluate가 로그인 사용자 값을 쓴다).

## Review Focus

1. 새 사용자(저장한 것 없음): `GET`이 `{"updated_at": null, "holdings": [], "evaluation": null}`이고 화면은 빈 안내만, evaluate를 부르지 않는다 → Task 2 `test_get_empty`, Task 4 `evaluatePayload([])`.
2. 수량을 지우는 중(빈칸, `0`, `1e`): 그 행만 빠지고 나머지로 계산한다 → Task 4 `toHolding` 테스트.
3. 빠르게 고칠 때 늦게 온 이전 응답이 새 결과를 덮지 않는다 → Task 4 `latest()` 테스트.
4. 모두 지우고 저장: `PUT {"holdings": []}`가 200이고 다음 `GET`도 빈 목록 → Task 2 `test_put_empty_clears`.
5. 저장해 둔 종목이 시세가 끊겼거나 배치가 아직 없을 때 `GET`이 500 대신 `evaluation: null` → Task 2 `test_get_evaluation_null_when_unavailable`.
6. 엑셀이 저장한 cp949·BOM 붙은 CSV → Task 3 `test_cp949`, `test_utf8_bom`.

---

### Task 1: portfolio 앱과 모델

**Files:**
- Create: `backend/portfolio/__init__.py`, `apps.py`, `models.py`, `migrations/0001_initial.py`(makemigrations), `tests/__init__.py`, `tests/test_models.py`
- Modify: `backend/config/settings.py` (`INSTALLED_APPS`에 `"portfolio"`)

**Interfaces:**
- Produces:
  - `Portfolio(user: OneToOne(User, CASCADE, related_name="portfolio"), updated_at: DateTimeField(auto_now))`
  - `Holding(portfolio: FK(Portfolio, CASCADE, related_name="holdings"), instrument: FK(market.Instrument, PROTECT, null), cash_currency: CharField(3, null), quantity: FloatField, avg_price: FloatField(null), stop_price: FloatField(null))`. 제약: `(portfolio, instrument)` 유일(instrument가 null 아닐 때), `(portfolio, cash_currency)` 유일(cash_currency가 null 아닐 때), `instrument`와 `cash_currency` 중 정확히 하나(CheckConstraint). 순서는 `id`.
  - `PortfolioSnapshot(portfolio: FK(Portfolio, CASCADE, related_name="snapshots"), taken_at: DateTimeField(auto_now_add), items: JSONField, from_proposal: BooleanField(default=False))`

- [ ] **Step 1: 실패하는 테스트** `tests/test_models.py`
  - `test_user_delete_cascades`: 사용자·포트폴리오·보유 1행·스냅숏 1개를 만들고 `user.delete()` 뒤 세 표가 0행
  - `test_holding_needs_exactly_one_of_instrument_or_cash`: 둘 다 없거나 둘 다 있으면 `IntegrityError`
  - `test_same_cash_twice_is_rejected`: 같은 포트폴리오에 `KRW` 두 행이면 `IntegrityError`
  - 종목은 `risk.tests.fixtures.make_instrument`가 아니라 `Instrument.objects.create(market="kr", symbol="005930", currency="KRW")`로 만든다(시세 불필요)
- [ ] **Step 2:** backend 테스트 실행 → `portfolio` 모듈 없음으로 실패
- [ ] **Step 3:** 앱·모델·`makemigrations portfolio` 작성
- [ ] **Step 4:** backend 테스트 전체 통과
- [ ] **Step 5:** 커밋 `feat(backend): 보유 자산·스냅숏 모델 추가`

### Task 2: GET·PUT /api/portfolio

**Files:**
- Modify: `backend/risk/views.py` (계산을 `evaluate_holdings`로 뺀다), `backend/risk/serializers.py` (빈 목록 허용 옵션)
- Create: `backend/portfolio/serializers.py`, `backend/portfolio/views.py`, `backend/portfolio/tests/test_api.py`
- Modify: `backend/config/urls.py` (catch-all 위에 `path("api/portfolio", portfolio_views.portfolio)`)

**Interfaces:**
- Consumes: Task 1 모델, `risk.data.Unavailable`, `risk.serializers.HoldingSerializer`
- Produces:
  - `risk.views.evaluate_holdings(holdings: list[dict], profile_key: str) -> dict`: 지금 `evaluate` 뷰가 만드는 응답 dict를 그대로 돌려준다. `Unavailable`, `ValidationError`(평가액 0·없는 종목·시세 없음)를 그대로 던진다. `evaluate` 뷰는 이 함수를 부르기만 한다(기존 `risk/tests/test_evaluate.py`가 바뀌지 않고 통과해야 한다).
  - `HoldingList`에 `min_rows` 속성(기본 1). `portfolio.serializers.SaveRowSerializer(HoldingSerializer)`는 `avg_price`, `stop_price`(`FloatField(required=False, allow_null=True, min_value=0, max_value=1e15)`, 유한수 검사)를 더하고 현금 행에 둘 중 하나라도 값이 있으면 행 오류. 그 list 클래스는 `min_rows = 0`.
  - `PortfolioSaveSerializer(holdings=SaveRowSerializer(many=True), from_proposal=BooleanField(default=False))`, 중복 검사는 `EvaluateSerializer.validate_holdings`와 같은 함수를 쓴다(복사하지 말고 모듈 함수로 빼서 둘 다 부른다).
  - 응답(GET·PUT 같음):
    ```json
    {"updated_at": "2026-12-03T05:00:00Z",
     "holdings": [{"market": "kr", "symbol": "005930", "name": "삼성전자(주)", "currency": "KRW",
                   "is_etf": false, "asset_class": "equity", "quantity": 10, "avg_price": 70000, "stop_price": null},
                  {"cash_currency": "KRW", "quantity": 1000000}],
     "evaluation": {"...": "evaluate 응답과 같은 dict"}}
    ```
    `name`은 `strip()`한다(DART 원문 뒤 공백). 저장한 것이 없으면 `updated_at: null`.
  - 권한: `IsAuthenticated`(비로그인 403). `PUT`은 `transaction.atomic`으로 보유 행을 전부 지우고 다시 넣은 뒤 스냅숏을 남긴다. 없는 종목은 `{"holdings": [{}, {"symbol": ["없는 종목입니다."]}]}`.

- [ ] **Step 1: 실패하는 테스트** `tests/test_api.py` (`risk.tests.fixtures`의 `make_instrument`, `make_fx`, `LOCMEM` 캐시 override를 쓴다)
  - `test_requires_login`: 비로그인 `GET` → 403
  - `test_get_empty`: 응답 == `{"updated_at": None, "holdings": [], "evaluation": None}`
  - `test_put_then_get_roundtrip`: 종목 1(`avg_price` 70000, `stop_price` null) + KRW 현금 저장 → 200, `holdings` 순서·값 그대로, `evaluation["total_krw"] > 0`, 이어 `GET`도 같은 `holdings`, `PortfolioSnapshot` 1행이고 `items == 요청 holdings`
  - `test_put_empty_clears`: 저장 뒤 `PUT {"holdings": []}` → 200, `holdings == []`, `evaluation is None`
  - `test_put_unknown_symbol_row_error`: 두 번째 행 없는 종목 → 400, `fields.holdings == [{}, {"symbol": ["없는 종목입니다."]}]`, 보유 행 그대로(트랜잭션)
  - `test_cash_row_rejects_avg_price`: 현금 행에 `avg_price` → 400 `fields.holdings[0]`
  - `test_duplicate_row`: 같은 종목 두 줄 → 400 두 번째 행 `symbol`
  - `test_get_evaluation_null_when_unavailable`: 예측 없는 시장 종목(`make_instrument(..., forecast=False)`이고 그 시장 예측이 전무)만 저장 → `GET` 200, `evaluation is None`
  - `test_name_is_stripped`: `name="(주)이수화학   "` → 응답 `"(주)이수화학"`
- [ ] **Step 2:** 실행 → 404/import 오류로 실패
- [ ] **Step 3:** `evaluate_holdings` 추출 → 직렬화기 → 뷰 → url
- [ ] **Step 4:** backend 테스트 전체 통과(기존 evaluate 테스트 포함)
- [ ] **Step 5:** 커밋 `feat(backend): 보유 자산 저장·조회 API 추가`

### Task 3: POST /api/portfolio/import-csv

**Files:**
- Create: `backend/portfolio/csv_import.py`, `backend/portfolio/tests/test_csv.py`
- Modify: `backend/portfolio/views.py`, `backend/config/urls.py` (`path("api/portfolio/import-csv", portfolio_views.import_csv)`)

**Interfaces:**
- Consumes: `market.models.Instrument`
- Produces:
  - `csv_import.parse(raw: bytes) -> tuple[list[dict], list[dict]]`: (행, 오류). 행은 Task 2 응답의 `holdings` 항목과 같은 모양에 `line`(파일 줄 번호, 헤더가 1)을 더한 것(`stop_price`는 없음). 오류는 `{"line": int, "message": str}`. 파일 전체 오류는 `CsvFileError(message)`를 던진다.
  - 뷰: `IsAuthenticated`, multipart `file`. 응답 200 `{"rows": [...], "errors": [...]}`. `CsvFileError`는 400 `{"detail": "입력값을 확인해 주세요.", "fields": {"file": [message]}}`(기존 `config/api.py` 핸들러로 `ValidationError({"file": [...]})`를 던지면 된다).
  - 열: `market,symbol,quantity,avg_price`(대소문자·앞뒤 공백 무시, 다른 열은 무시, `avg_price` 열은 선택). 현금은 `market=cash`, `symbol`이 `KRW`/`USD`. 빈 줄은 건너뛴다.
  - 행 오류 문구: `market은 kr, us, cash 중 하나입니다.` / `수량은 0보다 큰 수여야 합니다.`(1e15 초과 포함) / `평균단가는 0 이상의 수여야 합니다.` / `현금 통화는 KRW, USD 중 하나입니다.` / `없는 종목입니다.` / `같은 자산이 두 번 들어 있습니다.`(두 번째 줄). 종목 조회는 `Q` OR로 한 번에.
  - 파일 오류 문구: `파일을 올려 주세요.` / `파일은 1MB까지 올릴 수 있습니다.` / `CSV 파일을 읽지 못했습니다. UTF-8이나 CP949로 저장해 주세요.` / `market, symbol, quantity 열이 필요합니다.` / `보유 자산은 100줄까지 올릴 수 있습니다.`

- [ ] **Step 1: 실패하는 테스트** `tests/test_csv.py` (`parse` 단위 테스트 + 뷰 2개)
  - `test_parses_stock_and_cash`: `market,symbol,quantity,avg_price\nkr,005930,10,70000\ncash,KRW,1000000,\n` → 행 2개, 첫 행 `{"line": 2, "market": "kr", "symbol": "005930", "name": ..., "quantity": 10.0, "avg_price": 70000.0, ...}`, 둘째 `{"line": 3, "cash_currency": "KRW", "quantity": 1000000.0}`, 오류 없음
  - `test_us_symbol_uppercased`: `us,brk.b,1` → `symbol == "BRK.B"`
  - `test_row_errors_keep_good_rows`: 없는 종목·음수 수량·`market=jp`·중복 줄이 섞여도 좋은 행은 남고 오류의 `line`이 정확
  - `test_utf8_bom`: `"﻿market,symbol,quantity\n..."`(utf-8) 통과
  - `test_cp949`: 한글 열이 덧붙은 헤더(`market,symbol,quantity,메모`)를 cp949로 인코딩해도 통과
  - `test_missing_columns`, `test_too_many_rows`(데이터 101줄), `test_too_large`(1MB+1바이트) → `CsvFileError`
  - 뷰: `test_view_requires_login` 403, `test_view_no_file` 400 `fields.file`
- [ ] **Step 2:** 실행 → 실패
- [ ] **Step 3:** 표준 `csv.DictReader`로 구현
- [ ] **Step 4:** backend 테스트 전체 통과
- [ ] **Step 5:** 커밋 `feat(backend): 보유 자산 CSV 읽기 API 추가`

### Task 4: frontend 순수 함수(편집 행·경고 문장·색)

**Files:**
- Create: `frontend/src/portfolio.js`, `frontend/src/portfolio.test.js`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js`

**Interfaces:**
- Produces (`src/portfolio.js`):
  - 편집 행 모양 `Row = {key, zone, market?, symbol?, name?, currency?, is_etf?, asset_class?, cash_currency?, quantity, avg_price, stop_price}`. `quantity`·`avg_price`·`stop_price`는 입력칸 값(문자열 또는 수, 빈칸은 `''`).
  - `zoneOf(item) -> 'stock'|'bond'|'etf'|'cash'` (명세서 3.7 입력 구역: `cash_currency`가 있으면 cash, `is_etf` 거짓이면 stock, `asset_class === 'bond'`면 bond, 나머지 etf)
  - `assetKey(item) -> string` (`'kr:005930'`, `'cash:KRW'`)
  - `toRow(holding) -> Row` (GET·CSV·검색 결과 항목을 편집 행으로, `null`인 단가는 `''`)
  - `parseAmount(v) -> number|null` (빈칸·숫자 아님·무한·0 이하·1e15 초과면 null, 천 단위 쉼표 허용)
  - `toHolding(row) -> object|null` (evaluate용 `{market, symbol, quantity}` 또는 `{cash_currency, quantity}`, 수량이 `parseAmount`로 null이면 null)
  - `evaluatePayload(rows) -> {holdings: object[], keys: string[]}` (`toHolding`이 null인 행은 빼고, `keys[i]`가 `holdings[i]`의 행 key — 400 `fields.holdings[i]`를 행에 되돌릴 때 쓴다)
  - `savePayload(rows) -> object[]` (`toHolding` + 종목 행은 `avg_price`·`stop_price`를 `parseAmount` 결과(0 허용은 아님 → 빈칸이면 null)로)
  - `sameHoldings(a: Row[], b: Row[]) -> boolean` (key 순서 무관, `savePayload` 결과 비교) — "저장하지 않은 변경" 판정
  - `latest() -> {next(): number, isLatest(n): boolean}`
  - `debounce(fn, ms) -> fn & {cancel()}`
  - `ratioColor(ratio) -> string`: `NEUTRAL='#e5e7eb'`(1.0), `HIGH='#dc2626'`(2.0 이상), `LOW='#bfdbfe'`(0.5 이하), 그 사이는 선형 보간한 `#rrggbb`
  - `CSV_TEMPLATE = 'market,symbol,quantity,avg_price\nkr,005930,10,70000\nus,AAPL,5,190\ncash,KRW,1000000,\n'`
- Produces (`src/copy.js`):
  - `GROUP_NAMES = {equity: '주식 ETF', bond: '채권', commodity: '원자재', cash: '현금', other: '기타'}`, `groupName(cluster) -> string` (`name`이 있으면 그것, 없으면 `cluster_id`의 `asset-<class>`로 찾음)
  - `assetLabel(asset) -> string` (종목은 `name`, 현금은 `'원화 현금'`/`'달러 현금'`)
  - `warningText(w, result, profileName) -> string`
    - `sigma_over_target`: `포트폴리오 위험도 15.2%가 중립형 기준 14.0%를 넘습니다`
    - `asset_over_limit`: `'삼성전자'가 전체 위험의 42.0%를 만듭니다(기준 30.0%)` (자산은 `result.assets`에서 market·symbol 또는 cash_currency로 찾는다)
    - `cluster_over_limit`: `'반도체' 묶음이 전체 위험의 58.0%를 만듭니다(기준 50.0%)`
  - `SAFE_HIGH_VOL_NOTE = '변동성이 낮은 편으로 분류된 자산인데 예측 변동성이 10%를 넘습니다'` (명세서 3.7, 화면이 `risk_bucket === 'safe' && sigma > 0.1`일 때 붙인다)
  - `monthlyLossText(krw) -> '95% 확률로 한 달 손실 1,234원 이내'`
  - `formatDiff(delta, kind: 'krw'|'pct'|'num') -> {arrow: '▲'|'▼'|'', text}` (0이면 arrow `''`, pct는 `%p` 소수 첫째, num은 소수 둘째)

- [ ] **Step 1: 실패하는 테스트** `portfolio.test.js`와 `copy.test.js`에 추가
  - `zoneOf`: 주식·채권 ETF·주식 ETF·현금 4가지
  - `parseAmount`: `'10'→10`, `'1,000'→1000`, `''`·`'0'`·`'-1'`·`'1e'`·`'abc'`·`'1e16'`·`Infinity` → null
  - `evaluatePayload`: 행 3개 중 가운데 수량 `''` → `holdings` 2개, `keys`가 첫째·셋째 key. `evaluatePayload([])` → `{holdings: [], keys: []}`
  - `savePayload`: 종목 행 빈 단가 → `avg_price: null, stop_price: null`, 현금 행에는 두 필드가 없다
  - `sameHoldings`: 순서만 다르면 true, 수량 `'10'`과 `10`은 true, 수량이 다르면 false
  - `latest`: `a=next(); b=next(); isLatest(a)===false; isLatest(b)===true`
  - `debounce`: `node:test`의 `mock.timers`로 세 번 부르고 400ms 진행 → 한 번, 마지막 인자
  - `ratioColor(1)===NEUTRAL`, `ratioColor(2)===ratioColor(9)===HIGH`, `ratioColor(0.5)===ratioColor(0.1)===LOW`, `ratioColor(1.5)`는 셋과 다름
  - `warningText` 세 종류가 위 예시 문장과 정확히 같다(`result`는 손으로 만든 객체), `groupName({cluster_id: 'asset-bond', name: null}) === '채권'`
  - 판정어 검사 목록에 새 문구(`SAFE_HIGH_VOL_NOTE`, `GROUP_NAMES` 값, 세 경고 예시, `monthlyLossText(1)`)를 더한다
- [ ] **Step 2:** `npm test` → 실패
- [ ] **Step 3:** 구현
- [ ] **Step 4:** `npm test` 통과
- [ ] **Step 5:** 커밋 `feat(frontend): 보유 자산 편집 행·경고 문장 함수 추가`

### Task 5: 스토어·검색창·편집 표 (편집·재계산·저장·CSV)

**Files:**
- Create: `frontend/src/stores/portfolio.js`, `frontend/src/components/SearchBox.vue`, `frontend/src/components/portfolio/HoldingsEditor.vue`, `frontend/src/views/PortfolioView.vue`
- Modify: `frontend/src/router/index.js` (`portfolio` 라우트 `component: PortfolioView`)

**Interfaces:**
- Consumes: Task 2·3 API, Task 4 함수, `api.js`의 `api`·`ApiError`
- Produces:
  - `usePortfolioStore` state: `rows: Row[]`, `saved: Row[]`, `result`, `savedResult`, `updatedAt`, `loading`, `evaluating`, `saving`, `error: string|null`(화면 위 한 줄), `rowErrors: {[key]: {[field]: string[]}}`. getter `dirty = !sameHoldings(rows, saved)`.
  - actions: `load()`, `add(item)`(이미 있으면 무시하고 그 key를 돌려줌), `addCash(currency)`, `update(key, patch)`, `remove(key)`, `replaceRows(rows)`, `save()`, `importCsv(file) -> errors[]`. `add`·`addCash`·`update`·`remove`·`replaceRows`는 끝에 `scheduleEvaluate()`(400ms `debounce`)를 부른다.
  - evaluate: `evaluatePayload(rows)`가 비면 `result = null`로 두고 부르지 않는다. 부를 때 `latest().next()` 토큰과 `AbortController`를 쓰고, 최신이 아니면 응답을 버린다. 400이면 `fields.holdings[i]`를 `keys[i]` 행의 `rowErrors`에, 목록 전체 오류(배열 원소가 문자열)는 `error`에. 503·연결 실패는 `error`에 `detail`, `result`는 그대로 둔다. 수량을 못 읽는 행은 `rowErrors[key].quantity = ['수량을 넣어 주세요.']`.
  - `load()`·`save()`는 응답의 `holdings`를 `toRow`로 `rows`·`saved`에, `evaluation`을 `result`·`savedResult`에. `evaluation`이 null이고 행이 있으면 바로 evaluate.
  - `SearchBox` props: `zone?: 'stock'|'bond'|'etf'`, `placeholder: string`. emits `select(item)`(검색 API 항목 그대로). 200ms 디바운스, 빈 입력은 부르지 않음, `↑/↓/Enter/Esc`, `role="combobox"`·`aria-expanded`·`aria-activedescendant`, 결과 줄에 시장(국내/미국)·코드·이름. 503이면 목록 자리에 "검색을 지금 쓸 수 없습니다". 선택하면 입력을 비운다.
  - `HoldingsEditor`: 주식·채권·ETF·현금 4구역 표. 종목 행 열 = 종목(이름·코드), 수량, 평균단가, 손절선, 평가액·비중(result에서 key로 찾아, 없으면 `-`), 삭제. 현금 행 = 통화, 금액, 평가액·비중, 삭제. 구역마다 `SearchBox zone=...`(현금 구역은 '원화 현금 추가'·'달러 현금 추가' 버튼, 이미 있으면 숨김). 행 오류는 입력칸 아래 `FieldError`처럼. `fallback`이면 `FALLBACK_NOTE`, `SAFE_HIGH_VOL_NOTE` 조건이면 그 문구.
  - `PortfolioView`: 위에 저장 버튼(`dirty`일 때만 켜짐)·"저장하지 않은 변경" 표시·CSV 올리기(`<input type="file" accept=".csv">`, 오류는 `줄 n: 메시지` 목록)·템플릿 내려받기(`CSV_TEMPLATE`를 Blob으로 `portfolio-template.csv`). 행이 없으면 "검색으로 종목을 더하거나 CSV를 올려 주세요" 안내. `dirty`인 채 다른 경로로 가면 `onBeforeRouteLeave`에서 `window.confirm('저장하지 않은 변경이 있습니다. 나갈까요?')`.

- [ ] **Step 1:** 스토어 작성(순수 함수는 Task 4에서 검사했으므로 여기서는 새 테스트 없음)
- [ ] **Step 2:** `SearchBox`, `HoldingsEditor`, `PortfolioView` 작성, 라우터 연결
- [ ] **Step 3:** `npm test`, `npm run build` 통과
- [ ] **Step 4: 브라우저 확인**(service 프로필, 색인 있음): 로그인 → `/portfolio` 빈 안내 → 주식 구역 `삼성` 검색해 추가 → 수량 10 → 400ms 뒤 평가액 표시 → 채권 구역에서 `kodex` 검색 시 채권 ETF만 → 원화 현금 추가 → 수량칸을 비우면 그 행만 "수량을 넣어 주세요"이고 나머지 계산은 유지 → 저장 → 새로고침해도 그대로 → 템플릿 받아서 그대로 올리면 표가 바뀌고 "저장하지 않은 변경" → 없는 종목 줄을 넣은 CSV면 `줄 n` 오류
- [ ] **Step 5:** 커밋 `feat(frontend): 주 화면 보유 자산 편집·재계산·저장 추가`

### Task 6: 요약 띠·트리맵·경고

**Files:**
- Create: `frontend/src/components/portfolio/SummaryBand.vue`, `RiskTreemap.vue`, `WarningList.vue`
- Modify: `frontend/src/views/PortfolioView.vue`, `frontend/src/glossary.js`(필요한 용어가 없을 때만)

**Interfaces:**
- Consumes: 스토어 `result`·`savedResult`, Task 4 `ratioColor`, `warningText`, `groupName`, `assetLabel`, `monthlyLossText`, `formatDiff`, `<Term>`, `<Disclaimer>`
- Produces:
  - `SummaryBand` props `{result, saved}`: 평가액, 포트폴리오 위험도(`<Term k="volatility">`), 예상 월 손실(`monthlyLossText`), 가격 범위(`a ~ b`), 실효 종목 수(소수 첫째), 분산 효과(%). 각 값 옆에 `saved`와의 차이(`formatDiff`, `saved`가 없거나 같으면 생략). 아래에 `기준일 국내 2026-12-01 · 미국 2026-11-30`(있는 시장만)과 `계산 방법`(`method`, `title` 툴팁).
  - `RiskTreemap` props `{result}`: vue-echarts `TreemapChart`(`echarts/core`에서 `use`로 `TreemapChart`, `TooltipComponent`, `CanvasRenderer`만). 값 = `weight`, 색 = `ratioColor(color_ratio)`, 라벨 3줄 `이름 / 비중 x% / 위험 기여 y%`, `roam: false`, `nodeClick: false`, 칸을 누르면 종목이면 `/stocks/:market/:symbol`로 `router.push`(현금은 무시). 높이 고정(예: 360px). 표 아래 범례 "색: 비중보다 위험을 많이 만들수록 붉게 (0.5배~2배)".
  - `WarningList` props `{result, profileName}`: `warnings`를 `warningText`로 한 줄씩, 없으면 아무것도 그리지 않는다.
  - `PortfolioView`에 위 셋과 `<Disclaimer>`를 편집 표 아래에 배치(`result`가 없으면 셋은 숨김). `profileName`은 `PROFILES`에서 `auth.user.risk_profile`로 찾는다.
- [ ] **Step 1:** 컴포넌트 작성(로직은 Task 4 함수만 부른다)
- [ ] **Step 2:** `npm test`, `npm run build` 통과
- [ ] **Step 3: 브라우저 확인**: 삼성전자 큰 비중 + 원화 현금 → 요약 띠 6개 값·기준일 표시, 트리맵 칸 2개에 글자 3줄, 삼성 칸이 붉은 쪽 → 중립형 기준을 넘게 만들면 경고 문장 → 저장 후 수량을 바꾸면 차이 화살표 → 트리맵 삼성 칸 클릭 시 `/stocks/kr/005930` → 면책 문구 보임. 콘솔 오류 없음
- [ ] **Step 4:** 커밋 `feat(frontend): 주 화면 요약 띠·트리맵·경고 추가`

### Task 7: 명세서·문서

**Files:**
- Modify: `docs/spec.md` (4.2 `Holding` 제약, 4.3 `GET/PUT /portfolio`·`import-csv` 요청·응답 모양과 `evaluation: null` 조건, `rule.stoploss`는 5단계에 붙인다는 한 구절, 5.3에 CSV는 표를 바꿔 끼운다는 구절)
- [ ] **Step 1:** 고치고 구현과 다시 맞춰 읽는다(필드 이름, 오류 문구)
- [ ] **Step 2:** backend·frontend 테스트·빌드 마지막으로 한 번
- [ ] **Step 3:** 커밋 `docs(docs): 명세서에 보유 자산 API와 주 화면 동작 반영`
