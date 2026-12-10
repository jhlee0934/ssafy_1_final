# 종목 화면 완성(JMC-67) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/stocks`(표 머리 정렬, 관심도 랭킹, 짧은 이름)와 `/stocks/:market/:symbol`(추천 점수·근거, 업황·실적의 업종 중앙값 비교, 뉴스, 거래정지 표시)를 명세서 5.2·5.4와 공통 디자인 기준(5.5)대로 완성한다.

**Architecture:** 백엔드는 이미 있는 값만 응답에 더한다(목록 행의 `value_krw`·`attention`, 상세 `forecast.last_trade`). 화면 문장은 `copy.js`, 계산 없는 도우미는 `stocks.js`에 두고 `node --test`로 검사한다. 카드는 `components/stocks/`에 한 카드 한 파일로 나눈다.

**Tech Stack:** Django REST Framework, Vue 3 `<script setup>`, Vue Router, Pinia, `node --test`

**Spec:** `docs/spec.md` 4.3(목록·상세·뉴스·랭킹·이벤트 API), 5.2(`/stocks` 행), 5.4(종목 대시보드), 5.5(표현 규칙). 카드: 노션 JMC-67 '대략 계획'(거래정지 표시 세부 포함).

## Global Constraints

- 판정어·권유어는 `copy.js`의 `BANNED_WORDS`(`좋, 나쁘, 안전, 싸, 비싸, 사라, 팔아, 매수, 매도, 저평가, 고평가, 사세요, 파세요`)를 쓰지 않는다. 새 문장은 모두 `copy.js`에 두고 `copy.test.js`의 판정어 검사에 넣는다.
- 등급 이름은 '매우 낮음~매우 높음'만, 등급 색은 늘 글자와 함께.
- 종목 하나의 0~100점은 '종목 위험 점수', 포트폴리오는 '예상 변동성'.
- 추천 근거는 '사실 → 이론의 해석' 순서, 이론만 따로 내지 않는다(5.5).
- 금액은 원화 정수·천 단위 구분, 비율은 소수 첫째 자리. 미국 가격은 달러와 원화 환산을 같이(환율 없으면 달러만).
- 계산값 옆에 기준일(`as_of`).
- 화면 CSS는 `styles.css` 변수(`--space-1~4`, `--fs-*`, `--radius*`, 색)와 공통 클래스(`.page`, `.page-head`, `.card`, `.data-table`, `.num`, `.chip`, `.sr-only`, `.as-of`)를 쓰고 scoped CSS에는 화면에만 있는 배치만 둔다. 새 코드에 `0.8rem` 같은 날 값을 쓰지 않는다.
- KIS 주문 API 호출 금지, 새 데이터 수집 없음.

## Review Focus

1. **값이 비거나 서비스가 꺼진 응답**: 뉴스 검색 서버가 꺼지면 `/news`·`/ranking/attention`이 503이다. 대시보드의 다른 카드는 그대로 나오고 뉴스 카드만 안내 문장, 목록 위 랭킹 띠는 조용히 숨는다. → Task 5(`newsError`), Task 3(랭킹 실패 시 숨김) 시험.
2. **거래정지 종목의 마지막 체결일**: KIS는 정지 중에도 거래량 0인 기준가 행을 매일 준다. 마지막 행 날짜가 아니라 거래량 > 0인 마지막 날이어야 한다. 체결이 한 번도 없으면 `null`. → Task 1 시험 두 건.
3. **짧은 이름이 원래 이름을 지우는 경우**: 꼬리말만 있는 이름(`"Common Stock"`), 국내 종목, `null` 이름에서 빈 문자열이 되면 안 된다. → Task 2 `test shortName keeps …`.
4. **표 머리 정렬과 주소**: 같은 머리를 다시 누르면 순서만 뒤집히고, 다른 머리를 누르면 그 열의 기본 순서(높은 순)로 시작하며 쪽 번호는 지운다. 뒤로 가기가 이전 정렬로 돌아간다. → Task 3 `nextSort` 시험.
5. **업종 중앙값 문구의 분모**: `peers`는 업종 종목 수이고 중앙값은 값이 있는 `_n`개로 냈다. 문장이 `peers`를 중앙값 표본처럼 쓰면 안 되고, 중앙값이 `null`이면 "값이 있는 종목이 5개보다 적어 산출하지 않음". → Task 4 `sectorMedianText` 시험.

## 파일 구조

| 파일 | 책임 | 작업 |
| --- | --- | --- |
| `backend/market/queries.py` | `last_trade_date` | 1 |
| `backend/market/views.py` | 상세 `forecast.last_trade`, 목록 행 `value_krw`·`attention` | 1, 3 |
| `backend/market/test_instruments.py` | 위 시험 | 1, 3 |
| `frontend/src/stocks.js`(+`.test.js`) | `shortName`, `nextSort`, `SORT_COLUMNS` | 2, 3 |
| `frontend/src/copy.js`(+`.test.js`) | 거래정지·업종 비교·랭킹·추천 안내 문장 | 1, 3, 4, 6 |
| `frontend/src/views/StockListView.vue` | 표 머리 정렬, 새 열, 랭킹 띠, 짧은 이름 | 2, 3 |
| `frontend/src/components/stocks/AttentionStrip.vue` | 관심도 랭킹 띠(신규) | 3 |
| `frontend/src/components/stocks/BusinessCard.vue` | 업황·실적 카드(신규, `PriceLevelCard`에서 분리) | 4 |
| `frontend/src/components/stocks/NewsCard.vue` | 뉴스 카드(신규) | 5 |
| `frontend/src/components/stocks/RecommendCard.vue` | 추천 점수 카드(신규) | 6 |
| `frontend/src/views/StockDashboardView.vue` | 카드 배치, 거래정지 머리말, 짧은 이름 | 1, 2, 4~6 |
| `frontend/src/components/stocks/*.vue` 기존 4개 | 공통 기준으로 다듬기 | 7 |
| `docs/spec.md` | 4.3, 5.2, 5.4 | 각 작업 |

시험 명령(컨테이너가 떠 있다고 본다):
- 백엔드: `docker exec -w /opt/project/backend jmc-backend-1 python manage.py test market.test_instruments`
- 프론트: `docker exec -w /app jmc-frontend-1 sh -c 'node --test src/*.test.js src/**/*.test.js'`(develop 기준 `rationale.test.js` 1건은 원래 실패한다. 그 밖의 실패가 없으면 통과로 본다)
- 빌드: `docker exec -w /app jmc-frontend-1 npx vite build`

---

### Task 1: 거래정지 표시(백엔드 `last_trade` + 화면)

**Files:**
- Modify: `backend/market/queries.py`, `backend/market/views.py:218-226`, `backend/market/test_instruments.py`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js`, `frontend/src/views/StockDashboardView.vue`, `frontend/src/components/stocks/BranchBars.vue`, `frontend/src/components/stocks/RiskScoreCard.vue`, `frontend/src/views/StockListView.vue`
- Modify: `docs/spec.md` 4.3 상세 줄, 5.4

**Interfaces:**
- Produces: `queries.last_trade_date(inst: Instrument, as_of: date) -> date | None`; 상세 응답 `forecast.last_trade: "YYYY-MM-DD" | null`
- Produces: `copy.js` — `suspendedText(lastTrade: string | null) -> string`, `SUSPENDED_PRICE_NOTE: string`, `SUSPENDED_BRANCH: string`
- Produces: `BranchBars` prop `suspended: Boolean`(기본 false)

- [ ] **Step 1: 실패하는 백엔드 시험** — `InstrumentDetailTests`에
  - `test_last_trade_skips_zero_volume`: `make_stock("kr", "005930", closes=[100, 101, 102])` 뒤 마지막 두 날의 `PriceDaily.volume`을 0으로 바꾸면 `forecast.last_trade`가 첫 날 날짜.
  - `test_last_trade_null_without_trades`: 모든 행 `volume=0` → `forecast.last_trade is None`. `volume=None` 행도 체결 없음으로 본다.
- [ ] **Step 2: 실패 확인** — 백엔드 시험 명령, `KeyError: 'last_trade'`류로 FAIL.
- [ ] **Step 3: 구현** — `last_trade_date`는 `date__lte=as_of, volume__gt=0`의 최대 날짜(`latest_close`와 달리 365일 하한을 두지 않는다: 1년 넘은 정지도 마지막 체결일은 보여 준다). 위에 주석 `# 거래정지 중에도 KIS 일봉은 거래량 0인 기준가 행을 매일 주므로 마지막 행 날짜를 쓰지 않는다`. 상세 `forecast`에 `"last_trade": d.isoformat() if d else None`.
- [ ] **Step 4: 통과 확인** — 백엔드 시험 명령 OK.
- [ ] **Step 5: 실패하는 프론트 시험** — `copy.test.js`:
  ```js
  test('suspendedText', () => {
    assert.equal(c.suspendedText('2026-11-20'), '거래정지 또는 거래 없음 · 마지막 체결 2026-11-20')
    assert.equal(c.suspendedText(null), '거래정지 또는 거래 없음 · 체결 기록 없음')
  })
  ```
  판정어 검사 목록에 `suspendedText('2026-11-20')`, `SUSPENDED_PRICE_NOTE`, `SUSPENDED_BRANCH`를 더한다.
- [ ] **Step 6: 구현** — 문구(카드에서 정한 그대로):
  - `SUSPENDED_PRICE_NOTE = '감자·병합은 거래 재개 뒤 과거 가격에 반영되어, 그 전까지 차트가 끊겨 보일 수 있습니다.'` (주석: KIS가 거래정지 중에는 수정주가를 고치지 않는다)
  - `SUSPENDED_BRANCH = '거래정지로 측정 불가'`
  - 대시보드: `score.flags`에 `suspended`가 있으면 이름 아래 `suspendedText(forecast.last_trade)`, 현재가 괄호를 '종가' 대신 '기준가', `trendText` 줄 숨김, 가격 카드에 `SUSPENDED_PRICE_NOTE`.
  - `BranchBars`·`RiskScoreCard`: `suspended`면 값이 `null`인 갈래를 '없음' 대신 `SUSPENDED_BRANCH`로. 목록의 작은 막대(`compact`)도 같은 prop을 받는다(`r.flags.includes('suspended')`).
- [ ] **Step 7: 통과 확인** — 프론트 시험 명령.
- [ ] **Step 8: 명세서** — 4.3 상세 줄의 `forecast` 설명에 `last_trade`(기준일 이하에서 거래량 > 0인 마지막 날, 없으면 `null`), 5.4 플래그 문구 줄 아래에 거래정지 화면 규칙(머리말·기준가·추세 숨김·가격 카드 안내·갈래 '거래정지로 측정 불가').
- [ ] **Step 9: 커밋** — `feat(frontend): 종목 화면에 거래정지 표시와 마지막 체결일 추가`

### Task 2: 미국 종목 짧은 이름

**Files:** Modify `frontend/src/stocks.js`, `frontend/src/stocks.test.js`, `frontend/src/views/StockListView.vue`, `frontend/src/views/StockDashboardView.vue`, `docs/spec.md` 5.5

**Interfaces:**
- Produces: `shortName(name: string | null, market: 'kr' | 'us') -> string | null`

미국 이름은 Nasdaq 목록의 `"Apple Inc. - Common Stock"`, `"Alphabet Inc. - Class A Common Stock"`, `"Berkshire Hathaway Inc. New Common Stock"`, `"ASML Holding N.V. - New York Registry Shares"` 꼴이다(`data/raw/us/symbols/universe.csv` 5,616행 중 2,419개가 40자 초과). 증권 종류 꼬리말만 떼고 회사명은 그대로 둔다.

- [ ] **Step 1: 실패하는 시험** — `stocks.test.js`:
  ```js
  test('shortName drops US share-class suffix', () => {
    assert.equal(shortName('Apple Inc. - Common Stock', 'us'), 'Apple Inc.')
    assert.equal(shortName('Alphabet Inc. - Class A Common Stock', 'us'), 'Alphabet Inc. (A)')
    assert.equal(shortName('Berkshire Hathaway Inc. New Common Stock', 'us'), 'Berkshire Hathaway Inc.')
    assert.equal(shortName('ASML Holding N.V. - New York Registry Shares', 'us'), 'ASML Holding N.V.')
    assert.equal(shortName('Taiwan Semiconductor Manufacturing Company Ltd.', 'us'), 'Taiwan Semiconductor Manufacturing Company Ltd.')
  })
  test('shortName keeps names it cannot shorten', () => {
    assert.equal(shortName('Common Stock', 'us'), 'Common Stock')
    assert.equal(shortName('삼성전자 - 우선주', 'kr'), '삼성전자 - 우선주')
    assert.equal(shortName(null, 'us'), null)
  })
  ```
- [ ] **Step 2: 실패 확인** — 프론트 시험 명령, `shortName is not a function`.
- [ ] **Step 3: 구현** — 국내는 그대로. 미국은 ① 마지막 `' - '` 뒤가 증권 종류(Stock·Shares·Share·ADS·Units·Warrants·Fund 등이 든 말)면 그 앞까지, ② 아니면 끝의 `(New )?(Class [A-Z] )?(Common Stock|Ordinary Shares?|Common Shares?|American Deposit[ao]ry Shares?)` 를 뗀다. `Class X`가 있었으면 ` (X)`를 붙인다(GOOG·GOOGL 구분). 결과가 비면 원래 이름.
- [ ] **Step 4: 통과 확인**.
- [ ] **Step 5: 화면에 적용** — 목록 이름 칸, 대시보드 `h1`. 줄인 경우 `h1` 아래 `.muted`에 원래 이름을 한 번 더 쓰고, 목록은 `title` 속성에 원래 이름. 명세서 5.5에 "미국 종목명은 증권 종류 꼬리말을 뗀 짧은 이름으로 쓰고 원래 이름은 대시보드 머리말·툴팁에 남긴다(`stocks.js`의 `shortName`)" 한 줄.
- [ ] **Step 6: 커밋** — `feat(frontend): 미국 종목 짧은 이름 표시 추가`

### Task 3: 목록 표 머리 정렬과 관심도 랭킹 띠

**Files:**
- Modify: `backend/market/views.py:145-170`, `backend/market/test_instruments.py`
- Modify: `frontend/src/stocks.js`(+`.test.js`), `frontend/src/copy.js`(+`.test.js`), `frontend/src/views/StockListView.vue`
- Create: `frontend/src/components/stocks/AttentionStrip.vue`
- Modify: `docs/spec.md` 4.3 `/instruments` 줄, 5.2 `/stocks` 줄

**Interfaces:**
- Produces: 목록 행에 `value_krw: number | null`(정렬 `value`와 같은 원화 당일 거래대금, 반올림 정수)와 `attention: number | null`(랭킹 `ratio`, 랭킹 밖·검색 서버 꺼짐이면 `null`). 정렬 키와 같은 식을 `annotate`해 두 값이 어긋나지 않게 한다.
- Produces: `SORT_COLUMNS = [{ key: 'score', label: '종목 위험 점수' }, { key: 'value', label: '거래대금' }, { key: 'attention', label: '관심도' }]`, `nextSort(current: { sort, order }, key: string) -> { sort: string | undefined, order: string | undefined }`(기본값 `score`·`desc`는 `undefined`로 돌려 주소에서 뺀다)
- Produces: `copy.js` — `attentionText({ ratio, count_24h }) -> string`

- [ ] **Step 1: 실패하는 백엔드 시험** —
  - `test_rows_carry_value_krw`: `FxDaily(date=AS_OF, usdkrw=1400.0)`, `make_stock("kr", "005930", value=2e9)`, `make_stock("us", "AAPL", value=2e6)` → `value_krw`가 각각 `2000000000`, `2800000000`. 환율이 없으면 미국 행 `None`.
  - `test_rows_carry_attention`: `feed.views.attention_cached`를 `[{"market": "kr", "symbol": "005930", "ratio": 3.2, "count_24h": 12}]`로 패치 → 그 행 `attention == 3.2`, 다른 행 `None`. `FeedUnavailable`을 던지게 패치하면 모두 `None`이고 200.
  - 기존 `ROW_KEYS`에 두 키를 더한다.
- [ ] **Step 2: 실패 확인**.
- [ ] **Step 3: 구현** — `value` 정렬의 `Case` 식과 `_attention_key()`를 정렬 여부와 상관없이 만들어 `annotate(value_krw=…, attention=…)`하고, 정렬은 그 별칭으로 한다. 관심도가 없으면 `attention`은 `Value(None, FloatField())`.
- [ ] **Step 4: 통과 확인**.
- [ ] **Step 5: 실패하는 프론트 시험** —
  ```js
  test('nextSort toggles order on the same column and resets on another', () => {
    assert.deepEqual(nextSort({ sort: 'score', order: 'desc' }, 'score'), { sort: undefined, order: 'asc' })
    assert.deepEqual(nextSort({ sort: 'score', order: 'asc' }, 'score'), { sort: undefined, order: undefined })
    assert.deepEqual(nextSort({ sort: 'score', order: 'asc' }, 'value'), { sort: 'value', order: undefined })
  })
  test('attentionText', () => {
    assert.equal(c.attentionText({ ratio: 3.24, count_24h: 12 }), '24시간 기사 12건 · 평소의 3.2배')
  })
  ```
  `attentionText` 결과를 판정어 검사에 더한다.
- [ ] **Step 6: 구현** —
  - 목록: 정렬·순서 `<select>` 두 개를 지우고 `SORT_COLUMNS` 세 열의 `<th>` 안 `<button>`으로 바꾼다. 누르면 `nextSort` 결과로 `router.push`(뒤로 가기가 이전 정렬로 돌아가게 push, `page`는 지움). 정렬된 열 `<th>`에 `aria-sort="ascending|descending"`, 버튼 글자 뒤 ▲/▼.
  - 열 순서: 종목, 업종, 종목 위험 점수, 네 갈래, 거래대금(`formatKrw`, 미국은 원화 환산값), 관심도(`ratio.toFixed(1)`배, 없으면 `-`), 표시.
  - `AttentionStrip.vue`: `GET /ranking/attention`을 한 번 받아 상위 10개를 가로 목록(`RouterLink` + `shortName` + `attentionText`)으로, 위에 "관심도 랭킹"과 `as_of`(KST 날짜·시각). 실패하거나 `results`가 비면 아무것도 그리지 않는다. 목록 머리 아래·필터 위에 둔다.
- [ ] **Step 7: 통과 확인** — 프론트 시험 명령, 빌드.
- [ ] **Step 8: 명세서** — 4.3 `/instruments` 행에 `value_krw`·`attention` 설명, 5.2 `/stocks` 줄을 "시장·업종·등급 필터, 표 머리(종목 위험 점수·거래대금·관심도)로 정렬, …, 위쪽에 관심도 랭킹 상위 10(검색 서버가 꺼지면 숨김)"으로.
- [ ] **Step 9: 커밋** — 백엔드와 화면을 나눠 두 번: `feat(backend): 종목 목록 행에 거래대금·관심도 값 추가`, `feat(frontend): 종목 목록 표 머리 정렬과 관심도 랭킹 추가`

### Task 4: 업황·실적 카드(업종 중앙값 비교)

**Files:**
- Create: `frontend/src/components/stocks/BusinessCard.vue`
- Modify: `frontend/src/components/stocks/PriceLevelCard.vue`(업황·실적 절과 '준비 중' 문장 삭제), `frontend/src/copy.js`(+`.test.js`), `frontend/src/views/StockDashboardView.vue`, `docs/spec.md` 5.4

**Interfaces:**
- Consumes: 상세 `sector_stats: {sector, peers, op_income_yoy_median, op_income_yoy_n, sigma_ann_median, sigma_ann_n, as_of} | null`, `fundamentals.op_income_yoy`, `forecast.sigma_ann`
- Produces: `BusinessCard` props `fundamentals: Object|null`, `forecast: Object`, `sectorStats: Object|null`; `copy.js` — `sectorMedianText(kind: 'op' | 'sigma', median: number | null, n: number, peers: number) -> string`

- [ ] **Step 1: 실패하는 시험** —
  ```js
  test('sectorMedianText states the value count, not peers, as the sample', () => {
    assert.equal(c.sectorMedianText('op', 0.081, 120, 296), '업종 중앙값 +8.1% (값이 있는 120종목, 업종 296종목)')
    assert.equal(c.sectorMedianText('sigma', 0.342, 290, 296), '업종 중앙값 34.2% (값이 있는 290종목, 업종 296종목)')
    assert.equal(c.sectorMedianText('op', null, 3, 7), '업종 중앙값 산출하지 않음 (값이 있는 종목이 5개보다 적음)')
  })
  ```
  판정어 검사에 더한다.
- [ ] **Step 2: 실패 확인**.
- [ ] **Step 3: 구현** — `BusinessCard`는 두 줄 비교: "영업이익 증가율"(이 종목 `opIncomeText` / `sectorMedianText('op', …)`), "예측 변동성"(이 종목 `forecast.sigma_ann`을 %로 / `sectorMedianText('sigma', …)`), 각 줄에 `<Term>`(영업이익 증가율은 새 용어 `op_income_yoy`: "1년 전 같은 분기보다 영업이익이 늘거나 줄어든 비율입니다. 전년 영업이익이 0 이하면 계산하지 않습니다."를 `glossary.js`에 더한다). `sector_stats`가 `null`이면(ETF·업종 없음) 비교 줄 없이 이 종목 값만. 기준일 두 개를 따로 쓴다(재무 `fundamentals.as_of`, 업종 비교 `sector_stats.as_of`). 대시보드에서 `PriceLevelCard` 옆에 둔다.
- [ ] **Step 4: 통과 확인** — 시험, 빌드.
- [ ] **Step 5: 명세서** — 5.4 업황·실적 정의에 "분모 문구는 값 개수(`_n`)와 업종 종목 수(`peers`)를 함께 쓴다".
- [ ] **Step 6: 커밋** — `feat(frontend): 종목 대시보드 업황·실적 카드에 업종 중앙값 비교 추가`

### Task 5: 뉴스 카드

**Files:** Create `frontend/src/components/stocks/NewsCard.vue`; Modify `frontend/src/views/StockDashboardView.vue`, `frontend/src/stocks.js`(+`.test.js`)

**Interfaces:**
- Consumes: `GET /instruments/{market}/{symbol}/news` → `[{title, description, url, published_at, doc_id}]` 또는 503 `{detail}`; `POST /events` `{event: 'open_news' | 'open_disclosure', market, symbol, doc_id?}`(로그인 필요)
- Produces: `newsError(status: number) -> string`, `NewsCard` props `market`, `symbol`

- [ ] **Step 1: 실패하는 시험** —
  ```js
  test('newsError', () => {
    assert.equal(newsError(503), '뉴스 검색 서버에 연결할 수 없습니다.')
    assert.equal(newsError(500), '뉴스를 불러오지 못했습니다.')
  })
  ```
- [ ] **Step 2: 실패 확인**.
- [ ] **Step 3: 구현** — 카드가 스스로 뉴스를 받는다(대시보드 `load()`와 따로 실패해 다른 카드를 막지 않게). 종목이 바뀌면 다시 받고 늦은 응답은 버린다(`latest()`). 항목은 날짜(`published_at` 앞 10자) · 제목 링크(새 창, `rel="noopener noreferrer"`) · 설명 한 줄(말줄임). 링크를 누르면 로그인 상태일 때만 `POST /events` `open_news`(`doc_id` 포함)를 기다리지 않고 보내고 실패는 무시한다. 대시보드의 공시 목록 링크도 같은 방식으로 `open_disclosure`를 보낸다(`doc_id` 없음).
- [ ] **Step 4: 통과 확인** — 시험, 빌드.
- [ ] **Step 5: 커밋** — `feat(frontend): 종목 대시보드에 뉴스 카드 추가`

### Task 6: 추천 점수 카드

**선행:** 주 화면 MR(`feature/frontend-main-screen`, JMC-66)이 develop에 병합돼야 한다. 그 브랜치가 `components/RecommendReasons.vue`(사실 → 이론 근거 목록, props `recommend`, `seed`, `note`)를 만들었고 `copy.js`를 크게 고쳤다. 시작 전에 `git fetch && git ls-tree origin/develop frontend/src/components/RecommendReasons.vue`로 확인하고, 없으면 이 작업만 남겨 두고 Task 7로 넘어가 사용자에게 알린다. 있으면 `git pull --rebase origin develop` 후 시작한다.

**Files:** Create `frontend/src/components/stocks/RecommendCard.vue`; Modify `frontend/src/stocks.js`(+`.test.js`), `frontend/src/copy.js`(+`.test.js`), `frontend/src/views/StockDashboardView.vue`

**Interfaces:**
- Consumes: 상세 `recommend: {total, branches: [{key, score, weight}], situations, ema, as_of, method} | null`; `RecommendReasons`; `copy.js`의 `US_BRANCHES_NOTE`, `RATIONALE_NOTE`
- Produces: `REC_BRANCHES = [{ key: 'trend', label: '추세' }, { key: 'momentum', label: '모멘텀' }, { key: 'earnings', label: '실적' }, { key: 'value', label: '가치' }]`, `recBranches(recommend) -> [{ key, label, score }]`(응답 `branches` 순서를 따르고 모르는 키는 뺀다), `copy.js` — `RECOMMEND_NOTE = '추천 점수는 갈래별 점수를 모은 참고 값이며, 사고팔 시점을 알려 주지 않습니다.'`

- [ ] **Step 1: 실패하는 시험** — `recBranches`가 미국 세 갈래 응답에서 세 항목, `score: null` 갈래는 그대로 `null`로 남기는지. `RECOMMEND_NOTE`를 판정어 검사에 더한다.
- [ ] **Step 2: 실패 확인**.
- [ ] **Step 3: 구현** — 카드 제목 "추천 점수", 총점(소수 첫째)과 갈래 막대(값 없으면 '없음', 막대 색은 등급 색이 아니라 `--accent` 한 가지: 추천 점수는 위험 등급이 아니다), `RecommendReasons`(`seed` = `` `${market}:${symbol}:${recommend.as_of}` ``), `RECOMMEND_NOTE`, 미국이면 `US_BRANCHES_NOTE`, 기준일 `recommend.as_of`. `recommend`가 `null`이면 카드에 "ETF이거나 거래일이 적어 추천 점수를 내지 않습니다." 상황 키 `ma_breakdown`도 `RecommendReasons`가 사실 → 해석으로 보여 주므로 5.4의 하락 전환 문장은 따로 만들지 않는다.
- [ ] **Step 4: 통과 확인** — 시험, 빌드.
- [ ] **Step 5: 명세서** — 5.4 추천 점수 카드 줄에 `recommend`가 `null`일 때 문장과 막대 색 규칙.
- [ ] **Step 6: 커밋** — `feat(frontend): 종목 대시보드에 추천 점수 카드 추가`

### Task 7: 기존 카드를 공통 기준으로 다듬고 배치 확정

**Files:** Modify `frontend/src/components/stocks/{BranchBars,PriceChart,PriceLevelCard,RiskScoreCard}.vue`, `frontend/src/views/{StockListView,StockDashboardView}.vue`, `docs/spec.md` 5.4

- [ ] **Step 1: 날 값 바꾸기** — 위 파일 scoped CSS의 `rem` 글자 크기·간격을 `--fs-*`·`--space-*`로, `BranchBars`의 자체 `.sr`을 공통 `.sr-only`로, 목록 `.list`의 테두리·배경 중복을 `.card`/`.data-table`로. 확인: `git grep -nE "[0-9.]+rem" frontend/src/components/stocks frontend/src/views/Stock*.vue`에 남은 것이 `grid-template-columns`·`min-width` 같은 배치 값뿐.
- [ ] **Step 2: 대시보드 배치** — 위에서 아래로: 머리말(이름·짧은 이름 원문·거래정지 문장·버튼) → [위험 점수 | 주가·추세·가격 범위] → [추천 점수 | 가격 수준 | 업황·실적] → [공시 | 뉴스]. 48rem 아래는 한 줄. 5.4 첫 문단의 카드 순서를 이 배치로 고친다.
- [ ] **Step 3: 브라우저 확인** — `localhost:5173`에서 `/stocks`(세 머리 정렬·뒤로 가기·랭킹 띠), `/stocks/kr/005930`, `/stocks/us/AAPL`(짧은 이름·달러/원화·세 갈래 안내), 거래정지 종목 하나(`docker exec jmc-backend-1 python manage.py shell -c` 로 최신 `RiskScore.suspended=True` 종목을 찾아 연다), ETF 하나(`/stocks/kr/069500`: 추천 점수·업종 비교 없음 문장), 좁은 화면(375px)에서 표만 가로 스크롤. 뉴스 검색 서버를 멈춘 상태(`docker stop jmc-elasticsearch-1` 뒤 다시 시작)로 대시보드 뉴스 카드 문장과 랭킹 띠 숨김.
- [ ] **Step 4: 전체 시험** — 백엔드 `python manage.py test`(전체), 프론트 시험, 빌드.
- [ ] **Step 5: 커밋** — `style(frontend): 종목 화면 카드를 공통 디자인 기준으로 정리`

## 범위 밖

- LLM 해설(작업 순서도의 'LLM 해설'). 백엔드 호출 모듈이 없어 따로 카드로 둔다.
- 다른 사람 화면 확인과 그에 따른 고침 반복(카드 대략 계획 4번)은 MR 리뷰에서 한다.
- `/` 첫 화면의 관심도 랭킹(JMC-69).
