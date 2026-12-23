# 첫 화면·피드·알림 내역 Implementation Plan (JMC-69)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/`, `/feed`, `/alerts`의 `PlaceholderView`를 실제 화면으로 바꾼다.

**Architecture:** 화면 셋은 `src/views/`의 새 뷰다. 문장과 시각 표시는 `copy.js`, 알림 종류 묶음과 '누르면 어디로'는 순수 함수 파일 `src/inbox.js`, 읽음 처리는 알림 스토어 동작으로 둔다. 백엔드는 고치지 않는다.

**Tech Stack:** Vue 3 `<script setup>`, Vue Router, Pinia, 테스트는 `node --test`(`npm test`, `frontend/`에서).

**Spec:** `docs/superpowers/specs/2026-12-10-home-feed-alerts-design.md` (명세서 `docs/spec.md` 4.3·4.4·4.5·5.2·5.5)

## Global Constraints

- 새 문장은 모두 `copy.js`에 두고 `BANNED_WORDS`(`좋, 나쁘, 안전, 싸, 비싸, 사라, 팔아, 매수, 매도, 저평가, 고평가, 사세요, 파세요`) 검사 테스트에 넣는다. '위험도'라고 쓰지 않는다(포트폴리오는 '예상 변동성').
- 디자인은 `styles.css` 변수와 `.page`·`.page-head`·`.card`·`.chip`·`.sr-only`. 화면 고유 배치만 scoped CSS. `frontend/` 작업이므로 interfaces 스킬을 쓴다.
- 날짜·시각은 KST로 쓴다.
- 탭은 버튼으로 만들어 키보드로 고를 수 있고 고른 탭은 `aria-pressed`. 읽지 않음은 색 점과 함께 `.sr-only` '읽지 않음'.
- 원문 링크는 `target="_blank" rel="noopener noreferrer"`, 누를 때 `logOpen`(`src/events.js`)을 기다리지 않고 보낸다.

## Review Focus

1. 공시 시각(접수일 KST 0시)을 상대 시각으로 쓰면 "14시간 전"이 된다 → 공시는 '오늘'/`M월 D일`만. Task 1 테스트.
2. 지워진 포트폴리오를 가리키는 알림을 누르면 다른 포트폴리오로 가면 안 된다 → 이동하지 않고 "이 포트폴리오는 지워졌습니다". Task 6에서 브라우저 확인, 대상 고르기는 Task 2 테스트.
3. payload가 빠진 알림(`portfolio_id` 없음, `market`/`symbol` 없음, 공시 `url` 없음)을 눌러도 깨지지 않는다 → `alertTarget`이 `null`이나 다음 대상을 돌려준다. Task 2 테스트.
4. `PATCH` 실패(서버 재시작 502)에도 이동은 하고 목록은 그대로 → Task 3 테스트.
5. 관심도 랭킹이 503이면 첫 화면의 나머지는 그대로 → Task 4 브라우저 확인(`AttentionStrip`을 `v-if`로).

---

### Task 1: 시각 표시와 세 화면 문장 (`copy.js`)

**Files:**
- Modify: `frontend/src/copy.js` (끝에 '첫 화면·피드·알림 내역(JMC-69)' 절)
- Test: `frontend/src/copy.test.js`

**Interfaces:**
- Produces:
  - `timeText(iso: string, { now?: Date, dateOnly?: boolean } = {}) -> string`
  - `HOME_TAGLINE: string`, `HOME_FEATURES: {title, text}[]`(5개), `HOME_PRINCIPLES: {title, text}[]`(3개)
  - `FEED_FALLBACK_NOTE`, `FEED_EMPTY`, `FEED_TYPE_LABEL: {news: '뉴스', disclosure: '공시'}`
  - `ALERTS_EMPTY`, `ALERTS_TAB_EMPTY`, `PORTFOLIO_GONE`

- [ ] **Step 1: 실패하는 테스트**

```js
test('timeText: KST, 하루 안은 상대, 넘으면 날짜, 공시는 날짜만', () => {
  const now = new Date('2026-12-10T06:00:00Z') // KST 15:00
  assert.equal(timeText('2026-12-10T05:59:40Z', { now }), '방금')
  assert.equal(timeText('2026-12-10T05:30:00Z', { now }), '30분 전')
  assert.equal(timeText('2026-12-10T03:00:00Z', { now }), '3시간 전')
  assert.equal(timeText('2026-12-09T05:00:00Z', { now }), '12월 9일')
  // 공시: 접수일 KST 0시. 오늘 것은 '오늘', 상대 시각을 쓰지 않는다
  assert.equal(timeText('2026-12-10T00:00:00+09:00', { now, dateOnly: true }), '오늘')
  assert.equal(timeText('2026-12-09T00:00:00+09:00', { now, dateOnly: true }), '12월 9일')
  // KST 날짜 경계: UTC로는 9일이지만 KST로는 10일
  assert.equal(timeText('2026-12-09T15:30:00Z', { now, dateOnly: true }), '오늘')
  assert.equal(timeText('2025-12-31T00:00:00+09:00', { now, dateOnly: true }), '2025년 12월 31일')
})

test('첫 화면·피드·알림 문장에 판정어가 없다', () => {
  const all = [HOME_TAGLINE, ...HOME_FEATURES.flatMap((f) => [f.title, f.text]), ...HOME_PRINCIPLES.flatMap((p) => [p.title, p.text]),
    FEED_FALLBACK_NOTE, FEED_EMPTY, ALERTS_EMPTY, ALERTS_TAB_EMPTY, PORTFOLIO_GONE].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
  assert.ok(!all.includes('위험도'))
  assert.equal(HOME_FEATURES.length, 5)
  assert.equal(HOME_PRINCIPLES.length, 3)
})
```

- [ ] **Step 2:** `npm test` → 위 두 테스트가 import 오류로 FAIL.

- [ ] **Step 3: 구현.** `timeText`: KST 날짜는 `Date.getTime() + 9h`를 UTC 필드로 읽어 낸다(실행 환경 시간대에 기대지 않는다). 차이 1분 미만 '방금', 60분 미만 'n분 전', 24시간 미만 'n시간 전', 그 밖 `M월 D일`(연도가 다르면 `YYYY년 M월 D일`). `dateOnly`면 KST 날짜가 같을 때 '오늘', 아니면 같은 날짜 형식. 문장은 아래 그대로:

```js
export const HOME_TAGLINE = '주가를 맞히는 대신, 내 포트폴리오가 얼마나 흔들릴 수 있는지 보여 줍니다'
export const HOME_FEATURES = [
  { title: '위험을 보여 준다', text: '종목 위험 등급, 앞으로 20거래일 가격 범위, "95% 확률로 한 달 손실 X원 이내"' },
  { title: '직접 조절한다', text: '종목을 넣고 빼면 예상 변동성과 예상 손실을 바로 다시 계산합니다' },
  { title: '분산을 돕는다', text: '함께 움직이는 묶음에 위험이 몰리면 짚어 주고, 다른 묶음의 종목을 제안합니다' },
  { title: '성과를 본다', text: '평가액 차트와 코스피 200·S&P 500 대비 변동성·최대 낙폭' },
  { title: '놓치지 않게 알린다', text: '장중 급변, 손절선 도달, 보유 종목의 새 공시, 점검일' },
]
export const HOME_PRINCIPLES = [
  { title: '판정 대신 사실', text: '사고팔 신호나 가격 판정을 내지 않고, 위험을 등급·비율·원화 금액으로 보여 줍니다' },
  { title: '한 값 대신 범위', text: '"20일 뒤 X원" 대신 일어날 수 있는 가격 범위를 보여 줍니다' },
  { title: '공식 데이터만', text: 'DART·SEC EDGAR·KIS 같은 공식 API와 공개 파일만 씁니다' },
]
export const FEED_FALLBACK_NOTE = '보유·관심 종목이 없어 관심도가 높은 종목의 소식을 보여 줍니다.'
export const FEED_EMPTY = '아직 보여 줄 소식이 없습니다.'
export const ALERTS_EMPTY = '아직 받은 알림이 없습니다.'
export const ALERTS_TAB_EMPTY = '이 종류의 알림이 없습니다.'
export const PORTFOLIO_GONE = '이 포트폴리오는 지워졌습니다.'
```

- [ ] **Step 4:** `npm test` → 모두 PASS.
- [ ] **Step 5: 커밋** `feat(frontend): 첫 화면·피드·알림 내역 문장과 시각 표시 추가`

---

### Task 2: 알림 종류 묶음과 이동 대상 (`inbox.js`)

**Files:**
- Create: `frontend/src/inbox.js`
- Test: `frontend/src/inbox.test.js`

**Interfaces:**
- Produces:
  - `ALERT_TABS: {key, label, types: string[] | null}[]` — `[{all,'전체',null}, {check,'점검·변화',['checkup','urgent','sentiment']}, {price,'가격',['surge','stoploss']}, {disclosure,'공시',['disclosure']}]`
  - `inTab(alert, tabKey: string) -> boolean`
  - `alertTarget(alert) -> {kind:'portfolio', id:number} | {kind:'stock', path:string} | {kind:'url', url:string, path:string|null} | null`

- [ ] **Step 1: 실패하는 테스트**

```js
const a = (type, payload) => ({ id: 1, type, payload, created_at: '2026-12-10T00:00:00Z', read_at: null })

test('탭 묶음', () => {
  assert.ok(inTab(a('urgent', {}), 'check'))
  assert.ok(inTab(a('stoploss', {}), 'price'))
  assert.ok(!inTab(a('surge', {}), 'disclosure'))
  assert.ok(inTab(a('whatever', {}), 'all'))
})

test('포트폴리오 알림은 portfolio_id로, 거래정지 urgent도 포트폴리오로', () => {
  assert.deepEqual(alertTarget(a('checkup', { portfolio_id: 7 })), { kind: 'portfolio', id: 7 })
  assert.deepEqual(alertTarget(a('urgent', { reason: 'suspended', market: 'kr', symbol: '005930', portfolio_id: 3 })), { kind: 'portfolio', id: 3 })
  assert.deepEqual(alertTarget(a('sentiment', { portfolio_id: 2 })), { kind: 'portfolio', id: 2 })
})

test('가격 알림은 종목 대시보드, 공시는 원문(없으면 대시보드)', () => {
  assert.deepEqual(alertTarget(a('surge', { market: 'us', symbol: 'AAPL' })), { kind: 'stock', path: '/stocks/us/AAPL' })
  assert.deepEqual(alertTarget(a('disclosure', { market: 'kr', symbol: '005930', url: 'https://dart.fss.or.kr/x' })),
    { kind: 'url', url: 'https://dart.fss.or.kr/x', path: '/stocks/kr/005930' })
  assert.deepEqual(alertTarget(a('disclosure', { market: 'kr', symbol: '005930' })), { kind: 'stock', path: '/stocks/kr/005930' })
})

test('필드가 빠지면 null', () => {
  assert.equal(alertTarget(a('checkup', {})), null)
  assert.equal(alertTarget(a('surge', { market: 'kr' })), null)
  assert.equal(alertTarget(a('disclosure', {})), null)
  assert.equal(alertTarget(a('mystery', { portfolio_id: 1 })), null)
  assert.equal(alertTarget({ id: 1, type: 'surge', payload: null }), null)
})
```

- [ ] **Step 2:** `npm test` → FAIL(모듈 없음).
- [ ] **Step 3: 구현** `inbox.js`. `portfolio_id`는 `Number.isInteger`일 때만, `symbol`은 `encodeURIComponent` 하지 않는다(라우트가 `BRK.B`처럼 그대로 쓴다). 공시 `url`은 `http`로 시작할 때만 원문으로 본다. `url` 대상에 `path`(대시보드 경로)를 같이 실어 화면이 `logOpen`에 market·symbol을 쓰게 한다.
- [ ] **Step 4:** `npm test` → PASS.
- [ ] **Step 5: 커밋** `feat(frontend): 알림 종류 묶음과 누르면 갈 곳 추가`

---

### Task 3: 알림 스토어 읽음 처리

**Files:**
- Modify: `frontend/src/stores/alerts.js` (actions)
- Test: `frontend/src/stores/alerts.test.js`

**Interfaces:**
- Produces: `markRead(id: number) -> Promise<void>`, `markAllRead() -> Promise<void>`

- [ ] **Step 1: 실패하는 테스트** (기존 `fresh`·`json`·`disclosure` 헬퍼 사용. `fetch`를 요청마다 다른 응답으로 바꿔 끼운다)

```js
test('markRead는 PATCH 응답 한 건으로 바꿔 끼워 읽지 않은 개수를 줄인다', async () => {
  const store = fresh(json(404, {}))
  store.items = [disclosure(1), disclosure(2)]
  const calls = []
  globalThis.fetch = async (url, opts) => { calls.push([url, opts.method]); return json(200, disclosure(1, '2026-12-10T01:00:00Z')) }
  await store.markRead(1)
  assert.deepEqual(calls, [['/api/alerts/1', 'PATCH']])
  assert.equal(store.unread, 1)
})

test('markRead가 실패하면 목록을 그대로 두고 던지지 않는다', async () => {
  const store = fresh(json(404, {}))
  store.items = [disclosure(1)]
  globalThis.fetch = async () => json(502, {})
  await store.markRead(1)
  assert.equal(store.unread, 1)
})

test('markAllRead는 읽지 않은 건만 PATCH한다', async () => {
  const store = fresh(json(404, {}))
  store.items = [disclosure(1), disclosure(2, '2026-12-09T02:00:00Z'), disclosure(3)]
  const ids = []
  globalThis.fetch = async (url) => { const id = Number(url.split('/').at(-1)); ids.push(id); return json(200, disclosure(id, '2026-12-10T01:00:00Z')) }
  await store.markAllRead()
  assert.deepEqual(ids.sort(), [1, 3])
  assert.equal(store.unread, 0)
})
```

  (`api.js`는 `/api` 접두사를 붙이고, `fresh`가 csrftoken 쿠키를 넣어 CSRF 요청은 나가지 않는다.)

- [ ] **Step 2:** `npm test` → FAIL.
- [ ] **Step 3: 구현.** `markRead`: `api('/alerts/'+id, {method:'PATCH'})`, 성공하면 같은 id 행을 응답으로 교체, 실패는 삼킨다(이동은 화면이 막지 않고 한다). 이미 `read_at`이 있으면 부르지 않는다. 응답이 오기 전에 `stop()`(로그아웃)되면 버리도록 `session`을 확인한다. `markAllRead`: 읽지 않은 건을 `Promise.all`로 `markRead`.
- [ ] **Step 4:** `npm test` → PASS.
- [ ] **Step 5: 커밋** `feat(frontend): 알림 읽음 처리 추가`

---

### Task 4: 첫 화면 `/`

**Files:**
- Create: `frontend/src/views/HomeView.vue`
- Modify: `frontend/src/router/index.js` (`home`에 `component: HomeView`, 첫 묶음에 들어가도 된다. echarts 없음)

**Interfaces:**
- Consumes: `HOME_TAGLINE`, `HOME_FEATURES`, `HOME_PRINCIPLES`(Task 1), `SearchBox`(`@select` 항목 `{market, symbol}`), `AttentionStrip`(prop `ranking`)

- [ ] **Step 1: 구현.** 순서: 머리(서비스 이름 `h1` '포트폴리오 위험 점검', `HOME_TAGLINE`, `SearchBox` → `/stocks/{market}/{symbol}`, '가입하기'(`/signup`)·'로그인'(`/login`) 링크) → 기능 다섯(넓은 화면 5열·좁으면 1~2열 격자, 각 `.card`) → 관심도 랭킹(`api('/ranking/attention')` 성공 때만 `AttentionStrip`, 실패는 칸째 숨김, `StockListView`와 같은 방식) → 원칙 세 줄. 서비스 이름·한 줄 소개가 첫 화면에서 가장 크다.
- [ ] **Step 2: 확인.** `npm run dev`로 로그아웃 상태에서 `/`를 열어 다섯 칸·랭킹·검색 이동을 본다. 로그인 상태에서 `/`는 `/portfolio`로 간다. 백엔드 ES를 끈 상태(또는 랭킹 503)에서 랭킹 칸만 사라지는지 본다. 48rem 아래 폭에서 한 줄로 쌓이는지 본다.
- [ ] **Step 3:** `npm test`, `npm run build` 통과.
- [ ] **Step 4: 커밋** `feat(frontend): 첫 화면 추가`

---

### Task 5: 피드 `/feed`

**Files:**
- Create: `frontend/src/views/FeedView.vue`
- Modify: `frontend/src/router/index.js` (`feed`)

**Interfaces:**
- Consumes: `timeText`, `FEED_FALLBACK_NOTE`, `FEED_EMPTY`, `FEED_TYPE_LABEL`(Task 1), `newsError(status)`(`stocks.js`), `shortName(name, market)`(`stocks.js`), `logOpen(loggedIn, body)`(`events.js`)

- [ ] **Step 1: 구현.** 들어올 때 `api('/feed')` 한 번. 상태: 로딩 / 오류(`newsError(e.status)`) / 빈 목록(`FEED_EMPTY`) / 목록. 탭 [전체·뉴스·공시]는 `results`를 `type`으로 거른다(`ref`, 주소에 남기지 않는다). `fallback`이면 목록 위 `FEED_FALLBACK_NOTE`. 한 줄: `.chip`(`FEED_TYPE_LABEL[type]`), 종목 이름 링크(`/stocks/{market}/{symbol}`, `shortName(name, market) ?? symbol`), 제목 원문 링크, `timeText(published_at, { dateOnly: type === 'disclosure' })`(`<time :datetime>`), 뉴스는 `description` 두 줄 말줄임. 제목 클릭: `logOpen(true, type === 'news' ? {event:'open_news', market, symbol, doc_id} : {event:'open_disclosure', market, symbol})`.
- [ ] **Step 2: 확인.** 브라우저에서 보유가 있는 계정·없는 계정(fallback 안내)을 열고, 제목을 눌러 새 창이 열리며 네트워크에 `POST /api/events` 201이 찍히는지, 공시 시각이 '오늘'/날짜로만 나오는지 본다.
- [ ] **Step 3:** `npm test`, `npm run build` 통과.
- [ ] **Step 4: 커밋** `feat(frontend): 뉴스·공시 피드 화면 추가`

---

### Task 6: 알림 내역 `/alerts`

**Files:**
- Create: `frontend/src/views/AlertsView.vue`
- Modify: `frontend/src/router/index.js` (`alerts`)

**Interfaces:**
- Consumes: `ALERT_TABS`, `inTab`, `alertTarget`(Task 2), `markRead`, `markAllRead`, `unread`, `items`(Task 3, 알림 스토어), `ALERT_TITLES`, `alertText`, `timeText`, `ALERTS_EMPTY`, `ALERTS_TAB_EMPTY`, `PORTFOLIO_GONE`(`copy.js`), `usePortfolioStore().loadList()`·`.portfolios`·`.setCurrent(id)`, `logOpen`

- [ ] **Step 1: 구현.** 머리: '알림 내역', 읽지 않은 개수, '모두 읽음'(읽지 않은 것이 없으면 `disabled`). 탭은 `ALERT_TABS`. 목록은 `alerts.items`를 `inTab`으로 거른 것(받기는 스토어가 이미 한다). 한 줄은 버튼 하나: 읽지 않음 점(+`.sr-only` '읽지 않음'), `ALERT_TITLES[type] ?? '알림'`, `payload.portfolio_name`이 있으면 그 이름, `timeText(created_at)`, `alertText(alert)`. 읽은 줄은 `--text-muted`로 흐리게.
  누르면: `alerts.markRead(id)`를 기다리지 않고 부른 뒤 `alertTarget(alert)`에 따라
  - `portfolio`: `await portfolio.loadList()`(실패하면 그냥 이동), 목록에 그 id가 없으면 그 줄 아래 `PORTFOLIO_GONE`(줄 id를 `gone` Set에 넣는다)을 보이고 멈춘다. 있으면 `setCurrent(id)` 후 `router.push('/portfolio')`.
  - `stock`: `router.push(path)`.
  - `url`: `window.open(url, '_blank', 'noopener')`, `logOpen(true, {event:'open_disclosure', market, symbol})`.
  - `null`: 읽음만.
- [ ] **Step 2: 확인.** 백엔드에서 `python manage.py daily_alerts`(또는 기존 알림이 있는 계정)로 `checkup`·`sentiment` 알림을 만든 뒤: 탭별 거르기, 누르면 해당 포트폴리오로 주 화면이 열리고 점검 카드가 보이는지, 상단 배지 숫자가 주는지, '모두 읽음', 다른 포트폴리오를 지운 뒤 그 알림을 누르면 `PORTFOLIO_GONE`이 뜨고 이동하지 않는지 본다. 리플레이가 켜져 있으면 토스트를 눌러 `/alerts`로 오는지도 본다.
- [ ] **Step 3:** `npm test`, `npm run build` 통과.
- [ ] **Step 4: 커밋** `feat(frontend): 알림 내역 화면 추가`

---

### Task 7: 명세서와 정리

**Files:**
- Modify: `docs/spec.md` 5.2 표의 `/`, `/feed`, `/alerts` 세 줄
- Modify: `frontend/src/views/PlaceholderView.vue` 주석(남은 쓰임은 `not-found`뿐이면 그 말로)

- [ ] **Step 1:** 5.2 세 줄을 설계대로 고친다. `/`: 한 줄 소개·검색·가입/로그인·기능 다섯·관심도 랭킹(503이면 숨김)·원칙 세 줄. `/feed`: 종류 탭(화면 안 거르기), fallback 안내, 공시는 날짜만. `/alerts`: 탭 네 개(전체 / 점검·변화 / 가격 / 공시), 누르면 읽음 후 이동(포트폴리오 알림 → 그 포트폴리오의 주 화면, 지워졌으면 이동하지 않고 안내 / 가격 → 종목 대시보드 / 공시 → 원문), '모두 읽음'은 건마다 `PATCH`.
- [ ] **Step 2:** `npm test`, `npm run build` 통과.
- [ ] **Step 3: 커밋** `docs(docs): 명세서 5.2에 첫 화면·피드·알림 내역 반영` — 작업 브랜치는 하나라 같은 MR에 들어간다.
