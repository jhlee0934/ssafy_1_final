# 종목 목록·대시보드 화면(S3-4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/stocks`에서 전 종목을 시장·업종·등급으로 거르고 정렬해 보고, `/stocks/:market/:symbol`에서 한 종목의 위험 점수·주가와 200일선·가격 범위·가격 수준·업황·공시를 카드로 보며, 어느 화면에서든 상단 검색창으로 종목을 찾아간다.

**Architecture:** 화면은 정훈의 S3-7 API(`/instruments`, `/instruments/{m}/{s}`, `/prices`, `/disclosures`, `/watchlist`)만 읽는다. 문장·숫자 형식은 계산 없는 순수 함수(`src/stocks.js`, `src/copy.js`)로 두고 node --test로 검사하며, 뷰는 그 함수를 부르기만 한다. 백엔드는 미국 종목의 원화 환산에 필요한 환율 한 줄만 상세 응답에 더한다.

**Tech Stack:** Vue 3 `<script setup>`, Vue Router, Pinia, vue-echarts(LineChart), Django REST framework, node:test, Django TestCase.

**Spec:** `docs/spec.md` 5.2(화면 표, 공통 상단 검색창), 5.4(종목 대시보드), 5.5(표현 규칙), 4.3(API), 3.2(점수·플래그·갈래 간 상관), 3.3(가격 범위)

## Global Constraints

- 판정어(좋다, 나쁘다, 안전하다, 싸다, 비싸다, 사라, 팔아라, 매수, 매도, 저평가, 고평가)를 쓰지 않는다. 문장 틀은 `src/copy.js` 한 곳에 모으고 `copy.test.js`의 판정어 검사에 새 문구를 모두 넣는다.
- 등급 이름은 '매우 낮음~매우 높음'만 쓰고, 등급 색(`--grade-1`~`--grade-5`)은 항상 글자와 함께 쓴다.
- 계산값 옆에 기준일(`as_of`)을 쓴다. 가격 범위가 있는 화면에는 `<Disclaimer>`를 넣는다.
- 금액은 원화 정수와 천 단위 구분, 비율은 소수 첫째 자리. 미국 종목 가격은 달러와 원화 환산을 같이 쓴다.
- 용어 설명은 `src/glossary.js` + `<Term>`.
- API 호출은 `src/api.js`의 `api()`만 쓴다. 차트는 vue-echarts 하나.
- 화면 작업에는 interfaces 스킬을 쓴다(쓸 수 없으면 ledger에 적는다).
- 범위 밖: 관심도 랭킹(`sort=attention`, 6단계), 뉴스(`/news`, 6단계), 업종 지표(6단계), 첫 화면 `/`.

## 정한 값 (명세서가 비워 둔 것)

- **업종 목록**: `pipelines/collect/sector_map.csv`의 업종 15개를 `SECTORS`로 둔다(산업재, 소재·화학, 헬스케어, 반도체·전자, IT·소프트웨어, 경기소비재, 자동차·운송장비, 통신·미디어, 금융, 필수소비재, 건설, 운송, 부동산, 유틸리티, 에너지). 업종 목록 API는 만들지 않는다.
- **경기순환 업종**(5.4 "경기순환 업종 안내"): 소재·화학, 반도체·전자, 에너지, 자동차·운송장비, 건설, 운송, 경기소비재.
- **추세 기간**: `ma200_days`(일봉 행 수)가 21 미만이면 "n거래일째", 아니면 `floor(days / 21)`로 "n개월째".
- **희석성 공시 페널티 표시**: `total − (값이 있는 네 갈래 평균)`이 0.05보다 크면 "최근 1년 희석성 공시 +x점"(소수 첫째 자리).
- **미국 두 가격 갈래 안내**(사용자 결정): 미국 종목의 위험 점수 카드와, 목록에 미국 행이 있을 때 목록 범례에 쓴다.
- **포트폴리오에 넣어 보기**: 주 화면이 열릴 때 `load()`가 표를 저장본으로 덮으므로, 스토어에 대기열을 두고 `load()` 뒤에 더한다. 저장은 사용자가 따로 한다.
- **목록 상태는 URL 쿼리**(`?market=&sector=&grade=&sort=&order=&page=`)에 둔다. 뒤로 가기와 링크 공유가 그대로 된다.

## Review Focus

1. 점수가 없는 종목(`score: null`, `insufficient`)과 예측이 없는 종목(`price_range: null`): 대시보드가 깨지지 않고 해당 카드에 "산출하지 않음"류 문구가 나온다.
2. 미국 종목인데 환율이 없다(`fx: null`): 달러만 쓰고 원화 환산은 생략한다.
3. 비로그인 사용자가 관심 종목·포트폴리오에 넣어 보기를 누른다: 오류 없이 로그인 화면으로 가고, 로그인 뒤 돌아온다.
4. 없는 종목 주소(404)와 배치 전(503): 빈 화면 대신 그 상황을 말하는 문구.
5. 목록 쿼리에 잘못된 값(`grade=9`, `page=999`): 400·404 응답을 화면 문구로 보이고, 필터를 고치면 다시 나온다.

---

### Task 1: 상세 응답에 환율 더하기 (backend)

**Files:**
- Modify: `backend/market/views.py` (`instrument_detail`)
- Test: `backend/market/test_instruments.py`
- Modify: `docs/spec.md` 4.3 `GET /instruments/{market}/{symbol}` 행

**Interfaces:**
- Produces: 상세 응답에 `fx`: 미국 종목이면 `{"usdkrw": float, "date": "YYYY-MM-DD"}`(점수 `as_of` 이하 가장 최근 `FxDaily`), 국내이거나 환율이 없으면 `null`.

- [ ] **Step 1: 실패하는 테스트 3개**: `test_detail_us_has_fx`(FxDaily 2026-11-28 1400.0, 2026-12-02 1450.0, as_of 2026-12-01 → `fx == {"usdkrw": 1400.0, "date": "2026-11-28"}`), `test_detail_kr_fx_null`, `test_detail_us_without_fx_is_null`. 종목은 `market.fixtures.make_stock`으로 만든다.
- [ ] **Step 2: 실행해 실패 확인** — `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile service run --rm --no-deps -T backend python manage.py test market.test_instruments` → KeyError `fx`
- [ ] **Step 3: 구현** — `FxDaily.objects.filter(date__lte=as_of).order_by("-date").values("usdkrw", "date").first()`를 미국일 때만. 명세서 4.3 행에 `fx` 설명을 더한다.
- [ ] **Step 4: 같은 명령으로 통과 확인**
- [ ] **Step 5: 커밋** `feat(backend): 종목 상세에 원화 환산용 환율 추가`

### Task 2: 종목 화면 문장·형식 함수

**Files:**
- Create: `frontend/src/stocks.js`, `frontend/src/stocks.test.js`
- Modify: `frontend/src/copy.js`, `frontend/src/copy.test.js`, `frontend/src/glossary.js`
- Modify: `docs/spec.md` 5.4 (위 '정한 값'의 경기순환 업종·추세 기간·미국 안내·플래그 문구)

**Interfaces (Produces, 다음 태스크가 import):**
- `stocks.js`
  - `SECTORS: string[]`(15개, 위 순서), `CYCLICAL_SECTORS: Set<string>`
  - `BRANCHES: {key, label}[]` = `s_vol` 가격 변동, `s_drawdown` 하락, `s_liquidity` 유동성, `s_financial` 재무
  - `listParams(query) -> URLSearchParams`: 라우트 쿼리에서 `market, sector, grade, sort, order, page`만, 빈 값은 뺀다
  - `penaltyPoints(score) -> number | null`: 위 규칙. 갈래가 모두 null이거나 차이 ≤ 0.05면 null
  - `trendMonths(days) -> {n, unit: '거래일'|'개월'}`
- `copy.js`
  - `formatPrice(value, currency) -> string`: KRW `61,200원`, USD `$182.30`(소수 둘째)
  - `priceRangeText([lo, hi], currency, usdkrw) -> string`: `90% 확률 범위 61,200~74,800원`, 미국 `90% 확률 범위 $180.20~$200.10(약 252,280~280,140원)`, `usdkrw`가 null이면 괄호 생략
  - `trendText(gap, days) -> string`: `200일선보다 12.0% 아래, 7개월째` / `… 위, 5거래일째`
  - `FLAG_TEXT: {new_listing, insufficient, suspended}`: 상장 1년이 안 되어 있는 기간으로만 계산 / 거래일이 60일보다 적어 점수를 내지 않음 / 기준일에 체결이 없음(거래정지 또는 거래 없음)
  - `penaltyText(x) -> string`: `최근 1년 희석성 공시 +7.4점`
  - `US_PRICE_BRANCH_NOTE`: `미국 종목은 가격 변동과 하락 두 갈래가 함께 움직이는 경우가 많습니다(순위 상관 평균 0.82). 둘 다 가격에서 나오므로 총점의 절반쯤이 가격 움직임을 반영합니다.`
  - `CYCLICAL_NOTE`: `경기순환 업종은 이익이 경기에 따라 크게 오르내려, 같은 회사라도 시점에 따라 PER 위치가 크게 달라질 수 있습니다.`
  - `NOT_COMPUTED = '산출하지 않음'`, `PER_NOT_COMPUTED_NOTE = '적자이거나 재무 자료가 없으면 산출하지 않습니다.'`
  - `opIncomeText(yoy) -> string`: `영업이익 전년 같은 분기 대비 +12.3%`(음수는 `−`)
- `glossary.js`: `ma200`(200일선), `per_position`(업종 안·5년 안 위치) 항목 추가

- [ ] **Step 1: 실패하는 테스트** — `stocks.test.js`: `listParams({market:'us', sector:'', page:'2', x:'1'}).toString() === 'market=us&page=2'`; `penaltyPoints({total:57.4, s_vol:50, s_drawdown:50, s_liquidity:50, s_financial:50}) ≈ 7.4`; `penaltyPoints({total:50, s_vol:50, s_drawdown:null, s_liquidity:50, s_financial:null}) === null`; `trendMonths(5) → {n:5, unit:'거래일'}`, `trendMonths(150) → {n:7, unit:'개월'}`; `SECTORS.length === 15`. `copy.test.js`: `formatPrice(61200,'KRW') === '61,200원'`, `formatPrice(182.3,'USD') === '$182.30'`, `priceRangeText([180.2, 200.1],'USD',1400)`이 위 예시와 같다, `priceRangeText([180.2,200.1],'USD',null)`에 '약'이 없다, `trendText(-0.12, 150) === '200일선보다 12.0% 아래, 7개월째'`. 판정어 검사 배열에 새 문구 전부(`FLAG_TEXT` 값, `US_PRICE_BRANCH_NOTE`, `CYCLICAL_NOTE`, `PER_NOT_COMPUTED_NOTE`, `penaltyText(1)`, 새 glossary 설명)를 더한다.
- [ ] **Step 2: 실행해 실패 확인** — `frontend/`에서 `MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/app" -w /app node:22-alpine npm test` → import 오류
- [ ] **Step 3: 구현**, 명세서 5.4에 정한 값 반영
- [ ] **Step 4: 같은 명령으로 통과 확인**
- [ ] **Step 5: 커밋** `feat(frontend): 종목 화면 문장·형식 함수 추가`

### Task 3: 상단 검색창

**Files:**
- Modify: `frontend/src/components/AppLayout.vue`

**Interfaces:**
- Consumes: `SearchBox`(`@select`가 `{market, symbol, …}`을 준다, `zone` 없이 쓴다)

- [ ] **Step 1: 구현** — 비활성 `<input class="search">`를 `<SearchBox class="search" label="종목 검색" @select="(i) => router.push(\`/stocks/${i.market}/${i.symbol}\`)" />`로 바꾼다. 주석 "S3-3이 <SearchBox>로 바꾼다"를 지운다.
- [ ] **Step 2: 빌드·테스트** — `npm test` 통과, `npm run build` 성공
- [ ] **Step 3: 커밋** `feat(frontend): 상단 검색창으로 종목 대시보드 이동 추가`

### Task 4: 포트폴리오 넣어 보기 대기열

**Files:**
- Modify: `frontend/src/stores/portfolio.js`
- Test: `frontend/src/stores/portfolio.test.js`

**Interfaces:**
- Produces: `store.queueAdd(item)`(item은 상세 응답의 `instrument`). `load()`가 `applySaved` 뒤 대기열 항목을 `add()`로 더하고 비운다. 대기열은 모듈 수준 배열이 아니라 state `pending: []`.

- [ ] **Step 1: 실패하는 테스트** `넣어 보기로 담은 종목은 주 화면을 열어 불러온 뒤에도 남는다`: GET `/portfolio`가 `{holdings:[stock('005930','1')], evaluation:{assets:[],warnings:[]}, updated_at:'x'}`를 주게 하고, `queueAdd(stock('000660', ''))` → `await load()` → `rows`의 key가 `['kr:005930','kr:000660']`, `pending`이 비고, `dirty === true`. 이미 있는 종목을 대기열에 넣으면 행이 하나만 남는다.
- [ ] **Step 2: 실패 확인**(`npm test`) → `queueAdd is not a function`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** `feat(frontend): 종목 화면에서 포트폴리오에 넣어 보기 대기열 추가`

### Task 5: 전체 종목 목록 `/stocks`

**Files:**
- Create: `frontend/src/views/StockListView.vue`, `frontend/src/components/stocks/BranchBars.vue`
- Modify: `frontend/src/router/index.js`(`/stocks`에 지연 로딩으로 연결)

**Interfaces:**
- Consumes: `SECTORS`, `BRANCHES`, `listParams`(Task 2), `gradeName`, `formatPct`, `US_PRICE_BRANCH_NOTE`, `FLAG_TEXT`
- Produces: `<BranchBars :score="score" compact />` — 네 갈래를 0~100 가로 막대와 숫자로(값이 없으면 "없음"). `compact`면 한 줄에 작게(목록 행), 아니면 갈래 이름과 함께(대시보드).

- [ ] **Step 1: 구현**
  - 필터: 시장(전체/국내/미국), 업종(`SECTORS`, 전체), 등급(전체, 1~5를 이름으로), 정렬(위험 점수/거래대금), 순서(높은 순/낮은 순). 바꾸면 `router.replace({query})`, `page`는 1로.
  - `watch(() => route.query)`로 `api('/instruments?' + listParams(route.query))`. 이전 요청은 `latest()`로 버린다.
  - 표: 종목명(대시보드 링크)·코드·시장, 업종, 총점과 등급 이름(등급 색 점 + 글자), `BranchBars compact`, 플래그(짧은 글자 + `title`에 `FLAG_TEXT`). 위에 `as_of`(시장별)와 총 개수.
  - 페이지: 이전·다음 버튼(`previous`/`next`가 있을 때), "n / m쪽"(50개 단위).
  - 결과에 미국 행이 있으면 범례 아래 `US_PRICE_BRANCH_NOTE`.
  - 400 → 오류 문구 + "필터 초기화" 버튼, 404(없는 쪽) → 1쪽으로, 503 → "배치 결과가 아직 없습니다".
- [ ] **Step 2: 브라우저 확인** — `/stocks`에서 필터·정렬·페이지가 URL과 함께 바뀌고 뒤로 가기가 되돌린다, `?grade=9`에서 문구와 초기화
- [ ] **Step 3: `npm test`·`npm run build`**
- [ ] **Step 4: 커밋** `feat(frontend): 전체 종목 목록 화면 추가`

### Task 6: 종목 대시보드 `/stocks/:market/:symbol`

**Files:**
- Create: `frontend/src/views/StockDashboardView.vue`, `frontend/src/components/stocks/RiskScoreCard.vue`, `frontend/src/components/stocks/PriceChart.vue`, `frontend/src/components/stocks/PriceLevelCard.vue`
- Modify: `frontend/src/router/index.js`

**Interfaces:**
- Consumes: Task 1 `fx`, Task 2 함수·문구 전부, Task 4 `queueAdd`, Task 5 `BranchBars`, `useAuthStore().user`, `Disclaimer`, `Term`
- 데이터: 라우트가 바뀌면 상세·`/prices`·`/disclosures`를 함께 부른다(`Promise.allSettled`, 상세가 실패하면 화면 전체 문구, 나머지가 실패하면 그 카드만 문구).

- [ ] **Step 1: 구현**
  - 머리: 종목명·코드·시장·업종·ETF·레버리지 표시, 기준일. 버튼 둘:
    - 관심 종목: 로그인이면 `GET /watchlist`로 담김 여부 → `POST`/`DELETE` 토글(`aria-pressed`). 비로그인이면 `/login?next=<지금 주소>`로.
    - 포트폴리오에 넣어 보기: `queueAdd(instrument)` 후 `/portfolio`로(비로그인이면 가드가 로그인으로 보낸다).
  - `RiskScoreCard`: 총점·등급, `BranchBars`, `penaltyPoints`가 있으면 `penaltyText`, 플래그마다 `FLAG_TEXT`, 미국이면 `US_PRICE_BRANCH_NOTE`. `score`가 null이면 `NOT_COMPUTED`와 플래그만.
  - `PriceChart`: 종가 선과 `ma200` 선(null 구간은 끊김), 범례. 아래 `trendText`(fundamentals의 `ma200_gap`·`ma200_days`가 있을 때), 가격 범위(`priceRangeText`, 없으면 `NOT_COMPUTED`), 현재가(`formatPrice`, 미국은 원화 환산 병기), `<Disclaimer>`.
  - `PriceLevelCard`: PER·PBR 값(소수 첫째)과 위치 막대 네 개(업종 안·5년 안, 0~100 위의 점 + 숫자 "업종 안 하위 23%"처럼). 값이 null이면 `NOT_COMPUTED` + `PER_NOT_COMPUTED_NOTE`, 업종이 `CYCLICAL_SECTORS`면 `CYCLICAL_NOTE`. 업황·실적: `opIncomeText`, "업종 지표는 준비 중입니다." `fundamentals.as_of` 표시.
  - 공시: 최근 20건 날짜·제목(원문 새 창, `rel="noopener"`)·희석성이면 표시. 없으면 "최근 공시가 없습니다."
  - 404 → "없는 종목입니다.", 503 → "배치 결과가 아직 없습니다."
- [ ] **Step 2: 브라우저 확인** — 국내 대형주, 미국 종목(달러·원화), ETF(재무 갈래·PER 없음), 점수 없는 종목, 없는 주소. 관심 종목 토글과 새로고침 유지, 넣어 보기 → 주 화면에 행 추가와 "저장하지 않은 변경"
- [ ] **Step 3: `npm test`·`npm run build`**
- [ ] **Step 4: 커밋** `feat(frontend): 종목 대시보드 화면 추가`
