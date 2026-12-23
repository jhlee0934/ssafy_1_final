# 집중 진단·조정안 화면 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 주 화면 `/portfolio`에 묶음별 비중·위험 기여 막대(집중 진단)와, 경고가 있을 때 부르는 조정안 표·'편집 표에 반영'을 붙인다(카드 JMC-52).

**Architecture:** 계산 없는 변환(막대 데이터, 조정안 → 편집 행, 문장)은 `portfolio.js`·`copy.js`의 순수 함수로 두고 `node --test`로 검사한다. 요청·상태(조정안, 진행 중, 오류, `fromProposal`)는 `stores/portfolio.js`에 더한다. 화면은 새 컴포넌트 두 개(`DiagnosisBars.vue`, `ProposalPanel.vue`)가 그 함수와 스토어만 부른다.

**Tech Stack:** Vue 3 `<script setup>`, Pinia, ECharts(`vue-echarts`, 기존 `RiskTreemap.vue`와 같은 `use([...])` 방식), `node --test`.

**Spec:** `docs/spec.md` 5.3의 6·7번, 5.5 표현 규칙, 4.3 evaluate `clusters[]`·`POST /portfolio/proposal`·`PUT /portfolio`의 `from_proposal`. 분할표 `docs/superpowers/plans/2026-12-04-stage4-cards.md` 약속 2·3.

## Global Constraints

- 문장 틀은 `src/copy.js` 한 곳. 판정어(좋다, 나쁘다, 안전하다, 싸다, 비싸다, 사라, 팔아라)를 쓰지 않는다. 매수·매도 권유로 읽히는 말("사세요", "파세요", "줄이세요")도 쓰지 않고 "제안 수량"·"바꾸면"으로 쓴다(`CLAUDE.md`).
- 금액은 원화 정수와 천 단위 구분(`formatKrw`), 비율은 소수 첫째 자리(`formatPct`).
- `<Disclaimer>`를 조정안 영역에 넣는다. 계산값 옆에 기준일(`as_of`)을 쓴다.
- 색만으로 뜻을 전하지 않는다. 막대에는 수치를 글자로 쓴다.
- 화면(S4-5)은 경고가 있을 때만 조정안 버튼을 켜고, '편집 표에 반영'은 `quantity_after`만 편집 표에 옮긴다(약속 3). 저장은 사용자가 따로 하고, 조정안을 반영한 뒤의 저장은 `from_proposal: true`를 보낸다.
- 묶음 ID·이름은 evaluate `clusters[]`와 proposal `remaining[].cluster_id`가 같다(약속 2). 이름이 없는 대체 묶음은 `groupName`이 붙인다.

## 결정

- **조정안은 표와 짝이다.** 표가 바뀌면(`changed()`) 조정안·오류를 지우고, 날아가는 조정안 요청의 응답은 버린다(evaluate의 `latest()`와 같은 방식). 다른 표로 계산한 "현재 → 제안"을 남겨 두면 틀린 숫자를 보여 준다.
- **`fromProposal`은 반영 뒤 첫 저장까지 참이다.** 반영 뒤 사용자가 수량을 더 고쳐도 유지한다(조정안에서 출발한 저장이라는 표시). 저장에 성공하거나 `load()`하면 거짓으로 돌린다.
- **반영 규칙(`applyProposalRows`)**: 키(`assetKey`)가 같은 행의 `quantity`만 `String(quantity_after)`로 바꾼다. 0주도 그대로 넣는다(명세서 4.3: 사용자가 보고 지운다). 편집 표에 없는 원화 현금 행(`quantity_before === 0`)은 `toRow`로 끝에 더한다. 조정안에 없는 편집 행(수량을 못 읽어 요청에서 빠진 행)은 건드리지 않는다.
- **`remaining` 문장은 evaluate `warningText`를 쓰지 않는다.** proposal 응답에는 자산별 위험 기여가 없어서다. 위험도는 `after.sigma_p`, 묶음 이름은 evaluate `result.clusters`에서 찾고(없으면 `groupName({cluster_id})`), 자산 이름은 proposal `assets`에서 찾는다.
- **집중 진단은 ECharts 가로 막대 두 계열(비중, 위험 기여)**, 위험 기여 축에 묶음 한도 세로선(`markLine`)을 긋는다. 묶음은 위험 기여 내림차순. 묶음이 하나뿐이어도 그린다.

## Review Focus

1. 조정안 요청 중 표를 고침 → 늦게 온 응답이 새 표 위에 그려지지 않는다(Task 2 테스트 `stale proposal`).
2. 원화 현금 행이 없는 포트폴리오 → 반영하면 원화 현금 행이 끝에 새로 생기고, 저장 본문에 들어간다(Task 1·2 테스트).
3. 수량을 못 읽는 행이 섞인 표 → 그 행은 반영 뒤에도 입력값 그대로다(Task 1 테스트).
4. `steps: []` + `unresolved: true` → 표 대신 "바꿀 수량이 없다"와 남은 초과 문장만 나오고 '반영' 버튼은 꺼진다(Task 1 문장 테스트, Task 3 화면 확인).
5. 소수 주식·달러 현금 → 제안 수량이 소수 그대로 보이고(최대 6자리), 반영 뒤 evaluate 400이 나지 않는다(Task 1 테스트, Task 4 확인).

---

### Task 1: 순수 도우미 (`portfolio.js`, `copy.js`)

**Files:**
- Modify: `frontend/src/portfolio.js`, `frontend/src/copy.js`
- Test: `frontend/src/portfolio.test.js`, `frontend/src/copy.test.js`

**Interfaces:**
- Produces:
  - `clusterBars(result, clusterLimit) -> { names: string[], weight: number[], risk: number[], limit: number }` — `result.clusters`를 `risk_share` 내림차순, 이름은 `groupName`
  - `applyProposalRows(rows, assets) -> rows` — 새 배열, 원래 행 객체는 바꾸지 않는다
  - `formatQuantity(q) -> string` — 정수면 천 단위 구분, 소수면 최대 6자리(`toLocaleString('ko-KR', { maximumFractionDigits: 6 })`)
  - `proposalStepText(step) -> string` — `rebalance`: `'전체 비중을 같은 비율로 줄여 위험도를 기준에 맞춘 수량입니다'`, `concentration`: `'한 묶음에 쏠린 비중을 다른 위험 자산으로 옮긴 수량입니다'`
  - `proposalNote(proposal) -> string | null` — `steps`가 비었고 `unresolved`면 `'비중을 나눠 받을 다른 위험 자산이 없어 바꿀 수량이 없습니다'`, `steps`가 있고 `unresolved`면 `'수량을 거래 단위(1주 등)로 맞춘 뒤에도 아래 항목은 기준 안으로 들어오지 않았습니다'`, 아니면 `null`
  - `remainingText(w, proposal, result, profileName) -> string` — `sigma_over_target`: `` `조정 뒤 위험도 ${formatPct(proposal.after.sigma_p)}가 ${profileName} 기준 ${formatPct(result.profile.target_sigma)}를 넘습니다` ``, `asset_over_limit`: `` `'${assetLabel(a)}' 한 자산의 위험 기여가 기준 ${formatPct(result.profile.asset_limit)}를 넘습니다` ``, `cluster_over_limit`: `` `'${이름}' 묶음의 위험 기여가 기준 ${formatPct(result.profile.cluster_limit)}를 넘습니다` ``

- [ ] **Step 1: 실패하는 테스트**

```js
// portfolio.test.js
test('clusterBars: 위험 기여 내림차순, 이름 없는 대체 묶음은 groupName', () => {
  const result = { clusters: [
    { cluster_id: 'asset-cash', name: null, weight: 0.5, risk_share: 0 },
    { cluster_id: 'kr-7', name: '반도체', weight: 0.5, risk_share: 1 },
  ] }
  assert.deepEqual(clusterBars(result, 0.5), { names: ['반도체', '현금'], weight: [0.5, 0.5], risk: [1, 0], limit: 0.5 })
})

test('applyProposalRows: 수량만 바꾸고 0주는 남기고 새 원화 현금은 끝에, 못 읽는 행은 그대로', () => {
  const rows = [row(SAMSUNG, '50'), row({ ...SAMSUNG, symbol: '000660' }, '10'), row({ ...SAMSUNG, symbol: '035420' }, '')]
  const assets = [
    { market: 'kr', symbol: '005930', quantity_before: 50, quantity_after: 34 },
    { market: 'kr', symbol: '000660', quantity_before: 10, quantity_after: 0 },
    { cash_currency: 'KRW', quantity_before: 0, quantity_after: 1600000 },
  ]
  const out = applyProposalRows(rows, assets)
  assert.deepEqual(out.map((r) => [r.key, r.quantity]), [['kr:005930', '34'], ['kr:000660', '0'], ['kr:035420', ''], ['cash:KRW', '1600000']])
  assert.equal(rows[0].quantity, '50')
  assert.equal(out[0].avg_price, rows[0].avg_price)
})

test('applyProposalRows: 소수 수량과 기존 달러 현금', () => {
  const rows = [row({ ...SAMSUNG, market: 'us', symbol: 'NVDA' }, '2.5'), toRow({ cash_currency: 'USD', quantity: 1000 })]
  const out = applyProposalRows(rows, [
    { market: 'us', symbol: 'NVDA', quantity_before: 2.5, quantity_after: 1.539941 },
    { cash_currency: 'USD', quantity_before: 1000, quantity_after: 615.97 },
  ])
  assert.deepEqual(out.map((r) => r.quantity), ['1.539941', '615.97'])
})

test('formatQuantity', () => {
  assert.equal(formatQuantity(1600000), '1,600,000')
  assert.equal(formatQuantity(1.5399411), '1.539941')
})
```

```js
// copy.test.js
const PROPOSAL = { steps: ['rebalance'], unresolved: true, after: { sigma_p: 0.091 },
  assets: [{ market: 'kr', symbol: '005930', name: '삼성전자' }] }
const RESULT = { profile: { target_sigma: 0.08, asset_limit: 0.2, cluster_limit: 0.4 },
  clusters: [{ cluster_id: 'kr-7', name: '반도체' }] }

test('proposalNote: 빈 steps·남은 초과·모두 해소', () => {
  assert.equal(proposalNote({ steps: [], unresolved: true }), '비중을 나눠 받을 다른 위험 자산이 없어 바꿀 수량이 없습니다')
  assert.match(proposalNote(PROPOSAL), /거래 단위/)
  assert.equal(proposalNote({ steps: ['rebalance'], unresolved: false }), null)
})

test('remainingText: 세 종류, 묶음 이름은 evaluate clusters에서, 없으면 groupName', () => {
  assert.equal(remainingText({ type: 'sigma_over_target' }, PROPOSAL, RESULT, '안정형'), '조정 뒤 위험도 9.1%가 안정형 기준 8.0%를 넘습니다')
  assert.equal(remainingText({ type: 'asset_over_limit', market: 'kr', symbol: '005930' }, PROPOSAL, RESULT, '안정형'), "'삼성전자' 한 자산의 위험 기여가 기준 20.0%를 넘습니다")
  assert.equal(remainingText({ type: 'cluster_over_limit', cluster_id: 'kr-7' }, PROPOSAL, RESULT, '안정형'), "'반도체' 묶음의 위험 기여가 기준 40.0%를 넘습니다")
  assert.match(remainingText({ type: 'cluster_over_limit', cluster_id: 'asset-bond' }, PROPOSAL, RESULT, '안정형'), /'채권' 묶음/)
})

test('조정안 문장에 판정어·권유어가 없다', () => {
  const texts = [proposalStepText('rebalance'), proposalStepText('concentration'), proposalNote({ steps: [], unresolved: true }), proposalNote(PROPOSAL)]
  for (const t of texts) assert.doesNotMatch(t, /좋|나쁘|안전|싸다|비싸|사라|팔아|사세요|파세요|줄이세요/)
})
```

- [ ] **Step 2: 실패 확인** — Run: `cd frontend && npm test` / Expected: 새 테스트가 import 오류 또는 FAIL

- [ ] **Step 3: 위 Interfaces의 함수 구현** — `applyProposalRows`는 `assetKey`로 행을 찾고, 기존 행은 `{ ...row, quantity: String(a.quantity_after) }`, 표에 없고 `cash_currency`가 있는 행은 `toRow({ cash_currency, quantity: a.quantity_after })`로 끝에 더한다(문자열이 되게 `String`). `remainingText`의 자산 찾기는 `copy.js`의 `sameAsset`을 그대로 쓴다.

- [ ] **Step 4: 통과 확인** — Run: `cd frontend && npm test` / Expected: 전부 pass

- [ ] **Step 5: 커밋** — `feat(frontend): 집중 진단·조정안 화면 도우미 추가`

### Task 2: 스토어 (`stores/portfolio.js`)

**Files:**
- Modify: `frontend/src/stores/portfolio.js`
- Test: `frontend/src/stores/portfolio.test.js`

**Interfaces:**
- Consumes: `applyProposalRows`, `evaluatePayload`, `latest`
- Produces: state `proposal: null`, `proposing: false`, `proposalError: null`, `fromProposal: false`; actions `propose()`, `applyProposal()`; `save()` 본문에 `from_proposal: this.fromProposal`

- [ ] **Step 1: 실패하는 테스트**

```js
test('조정안: 요청 본문은 evaluate와 같고, 반영하면 수량만 바뀌고 저장에 from_proposal이 실린다', async () => {
  const sent = []
  const store = fresh(async (url, init) => {
    sent.push([url, JSON.parse(init.body ?? 'null')])
    if (url.endsWith('/portfolio/proposal')) return json(200, { steps: ['rebalance'], unresolved: false, remaining: [], assets: [
      { market: 'kr', symbol: '005930', quantity_before: 10, quantity_after: 6 },
      { cash_currency: 'KRW', quantity_before: 0, quantity_after: 400000 },
    ] })
    if (init.method === 'PUT') return json(200, { holdings: [], evaluation: null, updated_at: null })
    return json(200, { assets: [], warnings: [] })
  })
  store.add(stock('005930', '10'))
  await store.propose()
  assert.deepEqual(sent.at(-1), ['/api/portfolio/proposal', { holdings: [{ market: 'kr', symbol: '005930', quantity: 10 }] }])
  store.applyProposal()
  assert.deepEqual(store.rows.map((r) => [r.key, r.quantity]), [['kr:005930', '6'], ['cash:KRW', '400000']])
  assert.equal(store.proposal, null)
  assert.equal(store.fromProposal, true)
  await store.save()
  assert.equal(sent.at(-1)[1].from_proposal, true)
  assert.equal(store.fromProposal, false)
})

test('stale proposal: 요청 중 표를 고치면 늦게 온 조정안은 버린다', async () => {
  let release
  const store = fresh((url) => (url.endsWith('/proposal') ? new Promise((r) => { release = r }) : json(200, { assets: [], warnings: [] })))
  store.add(stock('005930', '10'))
  const p = store.propose()
  store.update('kr:005930', { quantity: '20' })
  release(json(200, { steps: [], unresolved: false, remaining: [], assets: [] }))
  await p
  assert.equal(store.proposal, null)
  assert.equal(store.proposing, false)
})

test('조정안 오류(503)는 proposalError에 두고 evaluate 결과는 건드리지 않는다', async () => {
  const store = fresh(async (url) => (url.endsWith('/proposal') ? json(503, { detail: '배치 결과가 아직 없습니다.' }) : json(200, { assets: [], warnings: [] })))
  store.add(stock('005930', '10'))
  await store.evaluateNow()
  await store.propose()
  assert.equal(store.proposalError, '배치 결과가 아직 없습니다.')
  assert.ok(store.result)
})
```

(`api.js`는 `fetch(`/api${path}`, { method, body: JSON.stringify(body), ... })`로 부른다.)

- [ ] **Step 2: 실패 확인** — Run: `cd frontend && npm test` / Expected: 세 테스트 FAIL

- [ ] **Step 3: 구현** — 모듈 수준에 `const proposalTurn = latest()`(Pinia 상태 밖, 기존 `turn`과 같은 까닭). `changed()` 첫 줄에서 `proposalTurn.next()`, `this.proposal = null`, `this.proposalError = null`, `this.proposing = false`. `propose()`는 `evaluatePayload(this.rows).holdings`가 비면 아무것도 하지 않는다. 오류 문구는 `e.detail ?? '조정안을 만들지 못했습니다.'`, 400의 `fields.holdings`가 문자열 배열이면 그 첫 줄. `applyProposal()`은 `this.rows = applyProposalRows(this.rows, this.proposal.assets)`, `this.fromProposal = true`, 그다음 `this.changed()`(재계산, 조정안 지움). `applySaved()`(저장 성공·`load()`)에서 `this.fromProposal = false`.

- [ ] **Step 4: 통과 확인** — Run: `cd frontend && npm test` / Expected: 전부 pass

- [ ] **Step 5: 커밋** — `feat(frontend): 조정안 요청·반영 상태를 스토어에 추가`

### Task 3: 화면 (`DiagnosisBars.vue`, `ProposalPanel.vue`, `PortfolioView.vue`)

**Files:**
- Create: `frontend/src/components/portfolio/DiagnosisBars.vue`, `frontend/src/components/portfolio/ProposalPanel.vue`
- Modify: `frontend/src/views/PortfolioView.vue`

**Interfaces:**
- Consumes: Task 1 함수 전부, Task 2 스토어
- `DiagnosisBars` props: `result`. 제목 "집중 진단", 막대 위·안에 `formatPct` 글자, 범례 "비중 / 위험 기여", 한도선 이름 `` `${profileName} 묶음 기준 ${formatPct(limit)}` ``(props `profileName`). 높이는 묶음 수 × 40px + 여백.
- `ProposalPanel` props: `result`, `profileName`.
  - 버튼 "조정안 보기": `result.warnings.length`가 0이거나 `store.proposing`이면 `disabled`. 경고가 없을 때 버튼 옆에 "경고가 있을 때 조정안을 볼 수 있습니다".
  - 결과: `proposalStepText`를 `steps`마다 한 줄, `proposalNote`, `remainingText` 목록. 비교 3줄(위험도, 예상 월 손실 `monthlyLossText`, 최대 위험 기여) "조정 전 → 조정 후". 자산 표 열: 자산(`assetLabel`), 현재 수량 → 제안 수량(`formatQuantity`), 비중(전 → 후, `formatPct`), 금액 차이(`diff_krw`, 부호를 붙인 `formatKrw`, 0이면 "변화 없음"). `steps`가 비면 자산 표와 '반영' 버튼을 그리지 않는다.
  - '편집 표에 반영' 버튼 → `store.applyProposal()`. 버튼 아래 "수량만 바뀌고, 저장은 따로 해야 남습니다".
  - 기준일은 `SummaryBand`와 같은 형식(`proposal.as_of`), 끝에 `<Disclaimer />`.
- `PortfolioView`: `RiskTreemap` 다음에 `<DiagnosisBars :result :profile-name />`, 그다음 `<ProposalPanel :result :profile-name />`. 묶음 한도는 `store.result.profile.cluster_limit`.

- [ ] **Step 1: 컴포넌트 작성** — 스타일은 `WarningList`·`SummaryBand`의 카드 모양(테두리 1px `var(--border)`, 둥근 10px)을 따른다. 위험이 늘고 준 방향을 색으로 판정하지 않는다(`SummaryBand` 주석과 같은 규칙).
- [ ] **Step 2: 빌드** — Run: `cd frontend && npm run build` / Expected: 오류 없이 끝남
- [ ] **Step 3: 테스트** — Run: `cd frontend && npm test` / Expected: 전부 pass
- [ ] **Step 4: 커밋** — `feat(frontend): 주 화면에 집중 진단과 조정안 추가`

### Task 4: 실제 화면 확인과 명세서

**Files:**
- Modify(필요할 때만): `docs/spec.md` 5.3의 6·7번

- [ ] **Step 1: 서비스 띄우기** — backend·frontend를 `infra/` Compose와 Vite dev 서버로 띄우고 로그인한 사용자로 `/portfolio`를 연다(띄우는 법은 README·`run` 스킬).
- [ ] **Step 2: 흐름 확인** — 경고가 뜨는 보유(예: 삼성전자 30주, SK하이닉스 10주, AAPL 5주, NVDA 2.5주, 안정형)로 ① 집중 진단 막대와 한도선, ② 조정안 버튼 → 표·비교·문장, ③ 반영 → 편집 표 수량·새 원화 현금 행·재계산·"저장하지 않은 변경", ④ 저장 → DB 스냅숏의 `from_proposal = true`(`manage.py shell`에서 마지막 `PortfolioSnapshot`), ⑤ 반영 전 표를 고치면 조정안이 사라짐, ⑥ 위험 자산 1종목만(받을 곳 없음) → 빈 `steps` 문장, '반영' 버튼 없음. 화면 캡처를 남긴다.
- [ ] **Step 3: 명세서** — 결정 절의 규칙 중 명세서 5.3에 없는 것(조정안은 표가 바뀌면 지움, `from_proposal`은 반영 뒤 첫 저장까지)을 7번 끝에 한 줄로 더한다.
- [ ] **Step 4: 커밋** — `docs(frontend): 조정안 화면 규칙을 명세서에 반영`
