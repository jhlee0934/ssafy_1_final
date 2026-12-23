# 주 화면 완성 (JMC-66) Implementation Plan

> **For agentic workers:** 이 저장소는 CLAUDE.md에 따라 superpowers:executing-plans(한 세션 안에서 직접 구현)로 실행한다. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 주 화면에 점검 카드, '덜기 → 채우기' 조정안 영수증(카드 묶음 빼기·바꾸기, 위험 종목 빼고 다시 보기, 반영했어요), 하락 전환 문구를 넣고, '내 정보'에 기준 비율·점검 주기·미리 보기를 넣는다.

**Architecture:** 계산·문장은 순수 함수(`src/portfolio.js`, `src/copy.js`)에 두고 `node --test`로 검사한다. 조정안 상태(고른 카드, 뺀 위험 종목)는 `stores/portfolio.js`가 갖고, 표가 바뀌면 조정안과 함께 지운다. 화면은 작은 컴포넌트로 나눈다.

**Tech Stack:** Vue 3 `<script setup>`, Pinia, Vite, `node --test`

**Spec:** `docs/superpowers/specs/2026-12-10-main-screen-design.md` (근거: 명세서 4.3 proposal·auth/me·allocation-preview, 5.3, 5.5, 설계 `2026-12-08-profile-template-design.md` 4.4·4.6·4.8)

## Global Constraints

- 화면 문장은 `copy.js`에 둔다. `BANNED_WORDS`(좋·나쁘·안전·싸·비싸·사라·팔아·매수·매도·저평가·고평가·사세요·파세요) 검사를 모든 새 문장에 건다.
- 문구는 '매수·매도' 대신 '덜기·채우기·현금으로 두기'.
- 허용 폭: 자산군 차이 절댓값 5%p 이하는 기준 안(정확히 5%p는 안). 비교는 `> 0.05 + 1e-9`.
- 금액은 `formatKrw`, 비율은 `formatPct`(소수 첫째 자리), 수량은 `formatQuantity`.
- 근거 문장은 사실 → 이론 순서, 이론에는 ⓘ(출처와 "과거 경향이며…").
- 디자인은 `styles.css` 변수와 `.card`·`.data-table`·`.num`·`.chip`·`.sr-only`. scoped CSS는 화면 배치만.
- 한 커밋 한 가지 일, 메시지 `feat(frontend): …추가` 형식.

## Review Focus

1. 바꿔 넣은 카드가 그사이 후보에서 빠지면 서버가 400 `fields.cards[i].symbol`을 준다 → 그 문장을 조정안 오류로 띄우고 고른 카드는 서버 선택(`null`)으로 되돌린다. (Task 2 테스트)
2. 카드를 바꾸거나 위험 종목을 뺀 뒤 표를 고치면, 고른 카드와 뺀 목록도 조정안과 함께 사라진다. (Task 2 테스트)
3. 원화 현금 행이 없는 표에서 위험 종목을 빼면 원화 현금 행을 새로 만들어 그 평가액을 넣는다. (Task 1 테스트)
4. 심리 지수가 없으면(`sentiment.zone` null) 점검 카드에 'null'이나 'undefined'가 나오지 않는다. (Task 1 테스트)
5. 자산군 차이가 정확히 5%p면 "기준 안에 있습니다". (Task 1 테스트)

---

### Task 1: 영수증·점검 계산과 문장

**Files:**
- Modify: `frontend/src/portfolio.js`, `frontend/src/copy.js`
- Test: `frontend/src/portfolio.test.js`, `frontend/src/copy.test.js`, `frontend/src/rationale.test.js`

**Interfaces:**
- Produces (`portfolio.js`):
  - `receipt(proposal) -> { take: Line[], cards: Line[], grow: Line[], keepCash: number, takeTotal: number, fillTotal: number }`. `Line = { key, label, before, after, krw }`(`krw`는 절댓값). `take`: `diff_krw < 0`인 행(원화 현금이면 라벨 `'원화 현금에서'`). `cards`: `proposal.cards`에 있는 키의 행. `grow`: `diff_krw > 0`이고 카드도 원화 현금도 아닌 행. `keepCash`: 원화 현금 행 `diff_krw`가 양수면 그 값, 아니면 0. `takeTotal = Σ take.krw`, `fillTotal = Σ (cards, grow).krw + keepCash`.
  - `largestGap(allocation /* {applied, current} */) -> { group, diff } | null`. 허용 폭을 넘는 자산군 중 `|current − applied|` 최대, `diff = current − applied`.
  - `withoutExcluded(holdings, excludedKeys, assets) -> holdings`. 뺀 종목 행을 지우고 그 `assets[].value_krw` 합을 원화 현금 행에 더한다(없으면 `{cash_currency: 'KRW', quantity}` 끝에 추가).
- Produces (`copy.js`): `checkupHeadline(gap) -> string`, `nextCheckText('2027-02-03') -> '2월 3일'`, `sentimentText(sentiment) -> string`, `riskyText(r) -> string`, `cardRelation(card) -> string`, `trendDownText(asset) -> string`, 상수 `KEEP_CASH_NOTE`, `NOTHING_TO_DO`, `PROPOSAL_TO_CURATION_NOTE`(새 문장). `OVER_TARGET_NOTE`·`EMPTY_REASON` 삭제.

- [ ] **Step 1: 실패하는 테스트 쓰기** (`portfolio.test.js`)

```js
test('receipt: 덜기와 채우기 합이 같고 카드·늘리기·현금으로 두기를 나눈다', () => {
  const p = { cards: [{ market: 'us', symbol: 'ED' }], assets: [
    { market: 'kr', symbol: '005930', name: '삼성전자', quantity_before: 40, quantity_after: 34, diff_krw: -2340000 },
    { market: 'kr', symbol: '114260', name: 'KODEX 국고채3년', quantity_before: 0, quantity_after: 10, diff_krw: 1340000 },
    { market: 'us', symbol: 'ED', name: 'Consolidated Edison', quantity_before: 0, quantity_after: 3, diff_krw: 440000 },
    { cash_currency: 'KRW', quantity_before: 0, quantity_after: 560000, diff_krw: 560000 }] }
  const r = receipt(p)
  assert.deepEqual(r.take.map((x) => x.key), ['kr:005930'])
  assert.deepEqual(r.cards.map((x) => x.key), ['us:ED'])
  assert.deepEqual(r.grow.map((x) => x.key), ['kr:114260'])
  assert.equal(r.keepCash, 560000)
  assert.equal(r.takeTotal, 2340000)
  assert.equal(r.fillTotal, 2340000)
})
test('receipt: 채울 때 쓴 원화 현금은 덜기의 원화 현금에서 행', () => {
  const r = receipt({ cards: [], assets: [{ cash_currency: 'KRW', quantity_before: 1e6, quantity_after: 0, diff_krw: -1e6 },
    { market: 'kr', symbol: '114260', name: 'x', quantity_before: 0, quantity_after: 7, diff_krw: 1e6 }] })
  assert.equal(r.take[0].label, '원화 현금에서')
  assert.equal(r.keepCash, 0)
})
test('largestGap: 정확히 5%p는 기준 안, 넘으면 가장 큰 차이', () => {
  const applied = { stock: 0.6, bond: 0.3, cash: 0.1 }
  assert.equal(largestGap({ applied, current: { stock: 0.65, bond: 0.25, cash: 0.1 } }), null)
  assert.deepEqual(largestGap({ applied, current: { stock: 0.73, bond: 0.2, cash: 0.07 } }), { group: 'stock', diff: 0.73 - 0.6 })
})
test('withoutExcluded: 원화 현금 행이 없으면 새로 만든다', () => {
  const h = [{ market: 'kr', symbol: 'A', quantity: 3 }, { market: 'kr', symbol: 'B', quantity: 1 }]
  const out = withoutExcluded(h, ['kr:A'], [{ market: 'kr', symbol: 'A', value_krw: 300000 }])
  assert.deepEqual(out, [{ market: 'kr', symbol: 'B', quantity: 1 }, { cash_currency: 'KRW', quantity: 300000 }])
  const out2 = withoutExcluded([...h, { cash_currency: 'KRW', quantity: 5 }], ['kr:A'], [{ market: 'kr', symbol: 'A', value_krw: 300000 }])
  assert.equal(out2.at(-1).quantity, 300005)
})
```

`copy.test.js`에 추가:

```js
test('점검 카드 문장', () => {
  assert.equal(checkupHeadline(null), '기준 안에 있습니다')
  assert.equal(checkupHeadline({ group: 'stock', diff: 0.13 }), '주식이 기준보다 13.0%p 많습니다')
  assert.equal(checkupHeadline({ group: 'cash', diff: -0.08 }), '현금이 기준보다 8.0%p 적습니다')
  assert.equal(nextCheckText('2027-02-03'), '2월 3일')
  assert.equal(sentimentText({ score: 78.4, zone: 'greed' }), '시장 심리 탐욕(78)')
  assert.equal(sentimentText({ score: 50, zone: null }), '시장 심리 지수 없음')
  assert.equal(sentimentText(null), '시장 심리 지수 없음')
})
test('위험 종목·카드 관계·하락 전환 문장은 판정어 없이', () => {
  const texts = [
    riskyText({ name: 'X', reasons: ['rec_risk_over_cap', 'suspended'] }),
    cardRelation({ branch: 'new', cluster_name: '유틸리티 · ED' }), cardRelation({ branch: 'held', cluster_name: '통신' }),
    trendDownText({ name: '삼성전자', trend_down: { ema: false } }), KEEP_CASH_NOTE, NOTHING_TO_DO, PROPOSAL_TO_CURATION_NOTE]
  for (const t of texts) for (const w of BANNED_WORDS) assert.ok(!t.includes(w), `${t} / ${w}`)
  assert.match(riskyText({ name: 'X', reasons: ['rec_risk_over_cap'] }), /하락·재무 점수가 높아/)
  assert.match(trendDownText({ name: '삼성전자', trend_down: { ema: false } }), /^삼성전자: 최근 10거래일 안에 최근 60일 평균/)
})
```

기존 `EMPTY_REASON`(copy.test.js 146~)·`OVER_TARGET_NOTE`(rationale.test.js 71~75) 검사는 지운다.

- [ ] **Step 2: 실패 확인** — Run: `npm test` (frontend) / Expected: `receipt is not a function` 등으로 FAIL

- [ ] **Step 3: 구현**. 고정 문장:
  - `KEEP_CASH_NOTE = '시장 심리가 공포 구간으로 내려가면 이 현금을 채울 후보를 알려 드립니다.'`
  - `NOTHING_TO_DO = '지금은 조정할 것이 없습니다'`
  - `PROPOSAL_TO_CURATION_NOTE = '묶음 쏠림이 남으면 채우기 칸의 카드를 그 묶음 밖 후보로 바꿔 볼 수 있습니다.'`
  - `RISKY_REASONS = { suspended: '기준일에 체결이 없어', insufficient: '거래일이 60일보다 적어', rec_risk_over_cap: '하락·재무 점수가 높아' }`, `riskyText = '${name}: ${사유를 ', '로} 투자성향 기준을 넘는 종목으로 봅니다. 수량은 그대로 두었습니다'`
  - `cardRelation`: new → `보유하지 않은 가지의 '${cluster_name}' 묶음`, held → `보유한 가지의 다른 묶음 '${cluster_name}'`
  - `trendDownText = '${name}: ' + factText('ma_breakdown', trend_down)`
  - `checkupHeadline`의 `%p`는 `(Math.abs(diff)*100).toFixed(1)`.

- [ ] **Step 4: 통과 확인** — Run: `npm test` / Expected: 모두 PASS
- [ ] **Step 5: 커밋** — `feat(frontend): 조정안 영수증·점검 카드 계산과 문장 추가`

---

### Task 2: 조정안 스토어 — 카드 빼기·바꾸기, 위험 종목 빼기, 반영했어요

**Files:**
- Modify: `frontend/src/stores/portfolio.js`
- Test: `frontend/src/stores/portfolio.test.js`

**Interfaces:**
- Consumes: `withoutExcluded`(Task 1)
- Produces: state `proposalCards: null | {market,symbol}[]`, `excluded: string[]`(assetKey). actions `removeCard(key)`, `swapCard(key, alt /* {market,symbol} */)`, `exclude(key)`, `propose()`(바디에 `withoutExcluded(...)`와 `cards`(null이 아니면)를 싣는다), `applyProposal()`(뺀 행을 표에서 지운 뒤 `applyProposalRows`). `clearProposal()`은 `proposalCards = null`, `excluded = []`도 한다. `save()` 성공 때 보낸 `from_proposal`이 참이었으면 `useAuthStore().fetchMe()`.

- [ ] **Step 1: 실패하는 테스트**

```js
test('카드를 빼면 남은 카드 목록으로 다시 부르고, 표를 고치면 고른 카드가 사라진다', async () => {
  const bodies = []
  const store = fresh(async (url, init) => { if (url.includes('proposal')) bodies.push(JSON.parse(init.body))
    return json(200, url.includes('proposal') ? { cards: [{ market: 'us', symbol: 'ED' }, { market: 'kr', symbol: '017670' }], assets: [], steps: [], remaining: [], risky: [] } : { assets: [], warnings: [] }) })
  store.add(stock('005930', '10'))
  await store.propose()
  await store.removeCard('us:ED')
  assert.deepEqual(bodies.at(-1).cards, [{ market: 'kr', symbol: '017670' }])
  store.update('kr:005930', { quantity: '11' })
  assert.equal(store.proposalCards, null)
  assert.deepEqual(store.excluded, [])
})
test('바꾼 카드가 후보에서 빠지면 fields.cards 문장을 띄우고 서버 선택으로 돌린다', async () => {
  let reply = json(200, { cards: [{ market: 'us', symbol: 'ED' }], assets: [], steps: [], remaining: [], risky: [] })
  const store = fresh(async () => reply)
  store.add(stock('005930', '10'))
  await store.propose()
  reply = json(400, { detail: 'x', fields: { cards: [{ symbol: ['지금 후보에 없는 종목입니다.'] }] } })
  await store.swapCard('us:ED', { market: 'kr', symbol: '017670' })
  assert.equal(store.proposalError, '지금 후보에 없는 종목입니다.')
  assert.equal(store.proposalCards, null)
})
test('위험 종목을 빼면 그 행 없이 다시 부르고, 반영하면 표에서도 지운다', async () => {
  const bodies = []
  const store = fresh(async (url, init) => { if (url.includes('proposal')) bodies.push(JSON.parse(init.body))
    return json(200, url.includes('proposal') ? { cards: [], steps: ['allocation'], remaining: [], risky: [],
      assets: [{ cash_currency: 'KRW', quantity_before: 0, quantity_after: 700000, diff_krw: 700000 }] } : { assets: [], warnings: [] }) })
  store.add(stock('A', '1')); store.add(stock('B', '1'))
  store.result = { assets: [{ market: 'kr', symbol: 'A', value_krw: 700000 }], warnings: [] }
  await store.propose()
  await store.exclude('kr:A')
  assert.deepEqual(bodies.at(-1).holdings, [{ market: 'kr', symbol: 'B', quantity: 1 }, { cash_currency: 'KRW', quantity: 700000 }])
  store.applyProposal()
  assert.deepEqual(store.rows.map((r) => r.key), ['kr:B', 'cash:KRW'])
  assert.equal(store.fromProposal, true)
})
```

(행 키·`evaluatePayload` 수량 형식은 기존 `portfolio.js`를 따르고, 테스트 값은 실제 모양에 맞춘다.)

- [ ] **Step 2: 실패 확인** — `npm test` / FAIL
- [ ] **Step 3: 구현.** `propose`의 400 처리: `e.fields?.cards`가 배열이면 첫 객체의 `symbol[0]`을 `proposalError`로, `proposalCards = null`. `removeCard`·`swapCard`는 `proposalCards ??= proposal.cards.map(({market, symbol}) => ({market, symbol}))` 뒤 고친다(바꾸기는 같은 자리). 표 변경 경로(`changed`)는 이미 `clearProposal`을 부른다.
- [ ] **Step 4: 통과 확인** — `npm test` / PASS
- [ ] **Step 5: 커밋** — `feat(frontend): 조정안 카드 빼기·바꾸기와 위험 종목 빼고 다시 보기 추가`

---

### Task 3: 근거 문장 컴포넌트

**Files:**
- Create: `frontend/src/components/RecommendReasons.vue`

**Interfaces:**
- Produces: `<RecommendReasons :recommend="r" :seed="`${market}:${symbol}:${r.as_of}`" />`. `recommend.situations`마다 `factText(key, {ema})` 다음 `theoryFor(key, seed)`의 `text`와 ⓘ(`info`를 `title`·`aria-label`로, 키보드 포커스 가능). 사실 문장이 없는 키는 건너뛴다. 상황이 없으면 아무것도 그리지 않는다. 아래에 `RATIONALE_NOTE`.

- [ ] **Step 1: 구현**(순수 표시, 문장은 이미 `rationale.test.js`가 검사)
- [ ] **Step 2: 확인** — Run: `npm run build` / Expected: 오류 없이 빌드
- [ ] **Step 3: 커밋** — `feat(frontend): 추천 근거 문장 컴포넌트 추가`

---

### Task 4: 점검 카드와 하락 전환 문구

**Files:**
- Create: `frontend/src/components/portfolio/CheckupCard.vue`
- Modify: `frontend/src/views/PortfolioView.vue`(맨 위, `PortfolioSwitcher` 아래), `frontend/src/components/portfolio/WarningList.vue`

**Interfaces:**
- Consumes: `largestGap`, `checkupHeadline`, `nextCheckText`, `sentimentText`, `trendDownText`(Task 1), `useAuthStore().user.next_check_date`, `useAlertsStore().items`
- CheckupCard props: `result`. 내용: 제목 '비율 점검', 오른쪽 `다음 점검 ${nextCheckText}`. `largestGap`이 null이면 한 줄 `기준 안에 있습니다 · 다음 점검 …`. 아니면 `sentimentText → 이번 기준: 주식 a · 채권 b · 현금 c`, `지금: …`(정수 %), `checkupHeadline`, '조정안 보기' 버튼(`store.propose()` 후 `#proposal-title`로 스크롤). 강조: `alerts.items.some(a => a.type === 'sentiment' && !a.read_at)`이면 `.checkup--alert`(테두리 `--grade-4`) + `role="status"` 문장 '시장 심리 구간이 바뀌었습니다'.
- WarningList: 경고 목록 아래 `result.assets.filter(a => a.trend_down)`마다 `trendDownText`. 둘 다 없으면 그리지 않는다.

- [ ] **Step 1: 구현**
- [ ] **Step 2: 확인** — `npm run build` 통과, `npm test` 통과
- [ ] **Step 3: 커밋** — `feat(frontend): 주 화면 점검 카드와 하락 전환 문구 추가`

---

### Task 5: 조정안 영수증

**Files:**
- Modify: `frontend/src/components/portfolio/ProposalPanel.vue`
- Create: `frontend/src/components/portfolio/ProposalCard.vue`

**Interfaces:**
- Consumes: `receipt`, `riskyText`, `cardRelation`, `KEEP_CASH_NOTE`, `NOTHING_TO_DO`, `PROPOSAL_TO_CURATION_NOTE`(Task 1), 스토어 액션(Task 2), `RecommendReasons`(Task 3)
- ProposalPanel:
  - 버튼은 늘 켠다(`proposing`·`evaluating` 중만 끔). 기존 "경고가 있을 때…" 문구 삭제.
  - `nothing_to_do`면 `NOTHING_TO_DO`만.
  - `steps`가 있으면: 두 칸 영수증(좁은 화면은 위아래). 왼쪽 '덜기' 표(자산, `before → after`, `−금액`), 합계 `−takeTotal`. 오른쪽 '채우기': 카드 묶음(`ProposalCard` 목록), 늘리기 행, '현금으로 두기 +keepCash', 합계 `+fillTotal`. `keepCash > 0 && applied.cash > base.cash`면 `KEEP_CASH_NOTE`.
  - 기준·적용·조정 전후 비율 한 줄(`이번 기준 주식 a · 채권 b · 현금 c / 조정 뒤 …`), 기존 전후 지표 `dl` 유지, `steps` 문장·`proposalNote`·`remaining` 유지. `remaining`에 `cluster_over_limit`이 있으면 `PROPOSAL_TO_CURATION_NOTE`.
  - `risky`가 있으면 '위험 종목' 목록: `riskyText` + 버튼 '빼고 다시 보기'(`store.exclude(key)`, 이미 뺀 것은 '뺀 상태로 계산함' 칩). `unplaced`는 기존 `proposalNote`가 다룬다.
  - '반영했어요' 버튼(기존 '편집 표에 반영' 대체) → `store.applyProposal()`, 옆 문구 "실제로 거래한 수량과 다르면 표에서 고친 뒤 저장해 주세요. 저장하면 다음 점검일을 오늘부터 다시 셉니다."
- ProposalCard props: `card`(proposal.cards 항목), `alternatives`. 이름·`추천 점수 {total}`·`종목 위험 점수 {score}({gradeName})`·`cardRelation`·`{quantity}주 · {formatKrw(amount_krw)}`·`RecommendReasons`. 버튼 '빼기'(`removeCard`), '바꾸기' → 대체 후보 목록(`alternatives`, 이름 없으면 `symbol`, `cluster_name`, 추천 점수)에서 하나 고르면 `swapCard`. 근거 문장 아래 `RATIONALE_NOTE`는 RecommendReasons가 둔다.

- [ ] **Step 1: 구현**
- [ ] **Step 2: 확인** — `npm run build`, `npm test` 통과. 백엔드가 떠 있으면(`infra` service 프로필) 브라우저에서 조정안 → 카드 빼기·바꾸기 → 반영했어요 → 저장까지 눌러 본다
- [ ] **Step 3: 커밋** — `feat(frontend): 조정안을 덜기·채우기 영수증과 카드 묶음으로 바꾸기 추가`

---

### Task 6: '내 정보' 기준 비율·점검 주기·미리 보기

**Files:**
- Modify: `frontend/src/views/MeView.vue`, `frontend/src/copy.js`(문장), `frontend/src/copy.test.js`

**Interfaces:**
- Consumes: `/auth/me` 필드 `allocation{stock,bond,cash}`(정수 %), `allocation_custom`, `check_months`, `next_check_date`; `GET /portfolio/allocation-preview?risk_profile=&stock=&bond=&cash=` → `{applied, target_sigma, sentiment}`
- 기본 정보 폼에 이어 '자산 비율과 점검' 폼 하나: 세 숫자 칸(0~100 정수), 합계 표시(합 ≠ 100이면 `합계 n% · 100%가 되어야 저장할 수 있습니다`, 저장 막음), '템플릿으로 되돌리기'(PATCH `allocation: null`), 점검 주기 `select` 2/6/12, 다음 점검일 표시. 저장은 `auth.update({ allocation?, check_months })` — 세 칸을 고쳤을 때만 `allocation`을 싣는다(성향만 바꿀 때 저장 비율을 지우는 서버 규칙을 따른다).
- 미리 보기: 세 칸·성향이 바뀌면 300ms 디바운스로 preview 호출(합 100일 때만), 문장 `previewText(preview)` = `지금 시장 심리(${구간} ${점수})를 반영하면 주식 a / 채권 b / 현금 c, 예상 변동성 목표 x%`(지수 없으면 `시장 심리 지수가 없어 기준 비율 그대로 주식 …`). 503이면 '미리 보기를 계산할 수 없습니다'.

- [ ] **Step 1: 실패하는 테스트**(`copy.test.js`)

```js
test('내 정보 미리 보기 문장', () => {
  const t = previewText({ applied: { stock: 0.69, bond: 0.15, cash: 0.16 }, target_sigma: 0.224, sentiment: { score: 78.2, zone: 'greed' } })
  assert.equal(t, '지금 시장 심리(탐욕 78)를 반영하면 주식 69% / 채권 15% / 현금 16%, 예상 변동성 목표 22.4%')
  assert.match(previewText({ applied: { stock: 0.55, bond: 0.3, cash: 0.15 }, target_sigma: 0.2, sentiment: { score: 50, zone: null } }), /^시장 심리 지수가 없어/)
})
```

- [ ] **Step 2: 실패 확인** — `npm test` / FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 확인** — `npm test`, `npm run build` 통과
- [ ] **Step 5: 커밋** — `feat(frontend): 내 정보에 기준 비율·점검 주기·적용 비율 미리 보기 추가`

---

### Task 7: 기존 영역 다듬기와 명세서 반영

**Files:**
- Modify: `frontend/src/components/portfolio/{SummaryBand,RiskTreemap,DiagnosisBars,WarningList}.vue`(하드코딩 색·간격을 `styles.css` 변수로, `.card`·`.data-table` 통일), `frontend/src/views/PortfolioView.vue`(순서: 고르기 → 점검 카드 → 요약 띠 → 경고 → 트리맵 → 진단 → 조정안 → 편집 표 → 면책)
- Modify: `docs/spec.md` 5.3 7·8항(8항을 "카드 묶음은 조정안 채우기 칸 안에만, 독립 큐레이션 영역·넣어 보기 없음"으로, 점검 카드 0.5항 추가, 하락 전환 자리), 5.2 `/me` 행(기준 비율·점검 주기), 4.3 curation 행에 "화면은 쓰지 않는다"
- [ ] **Step 1: 고치기**
- [ ] **Step 2: 확인** — `npm test`, `npm run build` 통과, `grep -rn "#[0-9a-fA-F]\{3,6\}" src/components/portfolio` 결과가 트리맵 색 계산(`portfolio.js` 상수) 말고 없다
- [ ] **Step 3: 커밋** — `style(frontend): 주 화면 기존 영역을 공통 디자인 기준으로 다듬기` / `docs(docs): 주 화면 명세서를 영수증 조정안 구조로 수정` (두 커밋)
