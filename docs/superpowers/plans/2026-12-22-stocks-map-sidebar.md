# 종목 탭 통합(지도 배경 + 사이드바 목록·종목 상세) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 종목 목록·종목 대시보드·종목 묶음 세 화면을 종목 탭 한 화면으로 합친다. 묶음 지도가 배경이고 오른쪽 사이드바가 목록 ↔ 종목 상세로 바뀐다.

**Architecture:** 새 화면 `StocksView.vue` 하나가 `/stocks`와 `/stocks/:market/:symbol`을 함께 맡는다(선택 매개변수 라우트 한 줄이라 지도가 다시 만들어지지 않는다). 화면 상태(고른 묶음 `c`, 넓게 `wide`, 범위, 필터·정렬·쪽)는 지금처럼 주소에 둔다. 지도(`ClusterZoomMap.vue`)는 고른 종목(`star`)을 받아 그 별로 다가가고, 사이드바는 목록 패널(`StockPaneList.vue`)과 상세 패널(`StockPaneDetail.vue`) 두 컴포넌트다. 계산은 `clusters.js`·`stocks.js`, 문장은 `copy.js`에 둔다.

**Tech Stack:** Vue 3 `<script setup>`, vue-router 4, Pinia, `node --test`(순수 함수), Vite. 새 의존성 없음.

**Spec:** 노션 카드 JMC-111(작업 프롬프트·정해진 것, https://app.notion.com/p/43e6e11db44481ce8e3fff962b386378), 시안 `docs/mockups/2026-12-22-frontend-redesign/src/stocks.html`·`index.html`, 명세서 `docs/spec.md` 4.3(`GET /instruments`, `GET /instruments/{market}/{symbol}`의 `cluster`·`cluster_reason`, `GET /clusters/tree`)·5.2·5.4·5.5. AI 해설 응답 모양은 아직 병합 전이라 `git show origin/feature/backend-ai-commentary:docs/spec.md`의 4.3 commentary 절을 본다.

## Global Constraints

- 시작 전 결정(2026-12-22 사용자): ① 공통 틀(JMC-110)·AI 해설 API(JMC-104) 병합을 기다리지 않고 develop에서 만든다. 머리 띠·색 토큰은 건드리지 않는다(JMC-110 몫, 병합되면 rebase). ② 옛 패널 내용은 사이드바 목록 안에 접어 둔다. ③ 클로즈업은 묶음 전체가 보이는 배율보다 조금 당긴다.
- 지도의 3단 확대, 깊이별 원근 이동, 종목 점 떠다님·반짝임(JMC-91·JMC-102)은 그대로 지킨다. `ClusterZoomMap.vue`의 기존 계산·그리기는 지우지 않는다.
- 화면 문구는 `frontend/src/copy.js`에 모으고 `BANNED_WORDS`(`'좋', '나쁘', '안전', '싸', '비싸', '사라', '팔아', '매수', '매도', '저평가', '고평가', '사세요', '파세요'`)의 어느 낱말도 들어가지 않는다. AI 해설 칸 이름은 'AI 해설'.
- 화면 규칙은 명세서 5.5와 `frontend/src/style-rules.test.js`: 모서리 둥글리지 않음, 글자 크기 `--fs-sm`·`--fs-md`·`--fs-lg`만, `.vue`에 hex 색 금지, 움직임은 색·투명도 200ms 이하. 그라데이션·블러·변형 애니메이션은 지도 예외 파일(`SPACE_MAP`)에서만 쓴다. 휴대폰 폭에서 누르는 것은 44px 이상.
- 지도 묶음 색은 '예측 변동성 단계', 목록 점 색은 '종목 위험 등급'이다. 등급 색에는 늘 등급 이름 글자를, 지도에는 늘 범례를 함께 둔다.
- 주석은 한글로, 코드만 봐서는 알 수 없는 이유만 쓴다. 근거가 명세서에 있으면 절 번호를 적는다.
- 커밋: `<타입>(frontend): <한글 요약>`(요약은 '~추가'·'~수정'으로 끝내고 마침표 없음), 한 커밋에 한 가지 일. 끝에 `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`. `develop`·`master`에 직접 푸시하지 않는다.
- 테스트 `npm --prefix frontend test`, 빌드 `npm --prefix frontend run build`. 두 명령은 저장소 루트에서 돌린다.

## Review Focus

테스트 기반이 순수 함수(`node --test`)뿐이라 컴포넌트 동작은 Task 5의 브라우저 확인으로 본다.

1. 묶음에는 들지만 지도 대표 종목이 아닌 종목(`in_map: false`, 4,003종목. ETF 소속은 `cap`·`fit`이 `null`일 수 있다)을 고르면 별이 묶음 원 안 유한한 자리에 그려져야 한다 → Task 1 `guestSpot` 테스트.
2. 로그아웃한 채 `?mine=1`로 들어오거나 평가 결과가 아직 없을 때 '내 종목' 범위가 빈 목록과 안내로 떠야 한다(오류 아님) → Task 1 `holdingRows(null)` 테스트, Task 5 확인.
3. 옛 주소 `/clusters?c=g-52`가 `/stocks?c=g-52`로 오고, 달마다 다시 나뉘어 없는 묶음 id면 고르지 않은 전체 목록이어야 한다 → Task 5 `clustersRedirect` 테스트와 확인.
4. 종목을 빠르게 연달아 고르면 늦게 온 앞 종목의 상세 응답이 지도의 별과 패널을 덮지 않아야 한다 → Task 4의 `latest()` 토큰, Task 5 확인.
5. 묶음 트리(`/clusters/tree`)가 503이어도 목록·상세는 쓸 수 있고, 목록 API가 503이어도 지도는 떠야 한다. 없는 종목 주소(`/stocks/kr/XXXXXX`)는 패널에 오류 문장과 '목록' 단추가 뜨고 지도는 전체 보기 → Task 5 확인.

## File Structure

| 파일 | 일 |
| --- | --- |
| `frontend/src/clusters.js` (수정) | `memberIndex`, `guestSpot`, `starFocus` 추가 |
| `frontend/src/stocks.js` (수정) | 주소 상태 읽기(`paneMode`·`scopeOf`·`scopeQuery`·`clearedQuery`·`stockTo`), `holdingRows` |
| `frontend/src/copy.js` (수정) | 종목 탭 문구, 접힌 칸 한 줄 요약, AI 해설·적립식 한 줄 문장 |
| `frontend/src/components/clusters/ClusterZoomMap.vue` (수정) | `star`·`hover`·`controls` 입력, `open`·`clear` 이벤트, 클로즈업, 별 궤도 |
| `frontend/src/components/stocks/StockPaneList.vue` (새로) | 사이드바 목록: 검색, 범위, 정렬, 압축 행, 고른 묶음, 쪽 이동 |
| `frontend/src/components/stocks/StockWideTable.vue` (새로) | '표로 넓게'의 필터·표(지금 `StockListView.vue`의 것) |
| `frontend/src/components/clusters/MyClusterShares.vue` (새로) | '내 묶음별 위험 기여' 띠와 목록(지금 `ClusterView.vue`의 것) |
| `frontend/src/components/stocks/StockPaneDetail.vue` (새로) | 사이드바 종목 상세(지금 `StockDashboardView.vue`의 것을 새 순서로) |
| `frontend/src/components/stocks/AiCommentary.vue` (새로) | AI 해설 칸 |
| `frontend/src/components/stocks/DcaFold.vue` (옮김: `components/performance/DcaSection.vue`) | '매월 샀다면' 한 줄 결과와 펼치기 |
| `frontend/src/views/StocksView.vue` (새로) | 지도 판, 범례, 유리 패널, 주소 ↔ 상태, 휴대폰 아래 시트 |
| `frontend/src/views/ClusterView.vue`, `StockListView.vue`, `StockDashboardView.vue` (삭제) | 새 화면으로 옮겨 감 |
| `frontend/src/router/index.js`, `router/guard.js` (수정) | 라우트 합치기, `/clusters`·옛 적립식 주소 옮기기 |
| `frontend/src/components/AppLayout.vue`, `components/portfolio/ClusterAllocation.vue`, `views/PerformanceView.vue`, `performance.js` (수정) | 옛 주소·메뉴·'매월 샀다면' 탭 정리 |
| `frontend/src/style-rules.test.js`, `docs/spec.md` (수정) | 지도 예외 파일 이름, 5.2·5.4·5.5 |

---

### Task 1: 계산 함수와 문구

**Files:**
- Modify: `frontend/src/clusters.js`, `frontend/src/stocks.js`, `frontend/src/copy.js`
- Test: `frontend/src/clusters.test.js`, `frontend/src/stocks.test.js`, `frontend/src/copy.test.js`

**Interfaces:**
- Produces (`clusters.js`):
  - `memberIndex(tree) → Map<'market:symbol', clusterId>`: 트리 `parents[].children[].members`의 종목이 든 하위 묶음 id.
  - `guestSpot(c, m) → spot`: `c`는 `clusterMap`의 묶음, `m`은 `{ market, symbol, name, role, fit, cap }`. `memberSpots(c)`의 원소와 같은 모양(`x`·`y`는 지도 좌표, `r`, `z`, `idle`, `wob`)에 `guest: true`.
  - `starFocus(c, spot, free, namePx) → { x, y, k }`: 화면 가운데에 둘 지도 좌표와 배율(지도의 `clampK` 전). `free`는 `{ w, h }`(패널이 가리지 않은 빈자리 px), `namePx`는 종목 이름이 보이기 시작하는 묶음 반지름 px.
- Produces (`stocks.js`):
  - `paneMode(params, query) → 'detail' | 'wide' | 'list'`: `params.market`과 `params.symbol`이 있으면 `detail`, 아니고 `query.wide === '1'`이면 `wide`.
  - `scopeOf(query) → 'mine' | 'fav' | 'all'`: `mine === '1'`이면 `mine`, 아니고 `watch === '1'`이면 `fav`.
  - `scopeQuery(query, scope) → query`: `mine`·`watch`·`page`를 지우고 범위에 맞는 키 하나만 `'1'`로 넣은 새 객체.
  - `clearedQuery(query) → query`: `c`·`page`를 뺀 새 객체.
  - `stockTo(s, query) → { path: '/stocks/{market}/{symbol}', query }`, 묶음 걸러 보기·필터가 '목록'으로 돌아올 때 남게 `query`를 그대로 싣는다.
  - `holdingRows(result) → [{ market, symbol, name, total, held: true }]`: 평가 결과 `assets` 중 `market`이 있는 행. `total`은 그 행의 `score`(없으면 `null`). `result`가 없으면 `[]`.
- Produces (`copy.js`):
  - 상수 `STOCKS_TITLE = '종목'`, `PANE_WIDE = '표로 넓게'`, `PANE_NARROW = '좁게'`, `PANE_BACK = '목록'`, `SCOPES = [{ value: 'all', label: '전체' }, { value: 'mine', label: '내 종목' }, { value: 'fav', label: '즐겨찾기' }]`, `MINE_LOGIN = '로그인하면 내 포트폴리오의 종목을 봅니다.'`, `MINE_EMPTY = '포트폴리오에 담은 종목이 없습니다.'`, `PICKED_CLUSTER_NOTE = '이 묶음의 시가총액 상위 종목입니다. 지도의 빈 곳을 누르면 전체 목록으로 돌아갑니다.'`, `OFF_MAP_TITLE = '이 종목은 지도에 없습니다'`, `STAR_LEGEND = '고른 종목·묶음'`, `COMMENTARY_TITLE = 'AI 해설'`, `COMMENTARY_LOADING = '해설 만드는 중…'`, `COMMENTARY_LOGIN = '로그인하면 AI 해설을 볼 수 있습니다.'`
  - `offMapText(reason)`: `sector` → `'같이 움직이는 묶음에 들지 못해 업종으로만 묶인 종목입니다. 지도는 전체 보기로 두었습니다.'`, `no_clusters` → `CLUSTER_UNAVAILABLE`, 그 밖(`outside`) → `'시장 지수 ETF·채권·업종이 없는 종목은 종목 묶음에 넣지 않습니다. 지도는 전체 보기로 두었습니다.'`
  - `commentaryEmptyText(c)`: `c?.reason === 'no_score'` → `'위험 점수가 없는 종목이라 해설을 만들지 않았습니다.'`, 그 밖 → `'지금은 해설을 만들 수 없습니다. 아래 수치를 확인하세요.'`
  - `commentarySourceText(c)`: `'위험 점수 {as_of} 기준 · '` 뒤에 `source === 'llm'`이면 `'AI가 쓴 글이니 아래 수치를 확인하세요'`, 아니면 `'정해 둔 문장으로 만든 해설입니다'`.
  - `factorsGist(score)`: `BRANCHES` 순서로 `'{short} {displayScore(값)}'`를 `' · '`로 잇는다. 값이 없으면 `'없음'`. `score`가 없으면 `NOT_COMPUTED`.
  - `levelGist(fund, isEtf)`: ETF면 `'ETF는 산출하지 않음'`, `fund?.per`가 없으면 `NOT_COMPUTED`, 있으면 `'PER {per.toFixed(1)}배'`에 `pbr`가 있으면 `' · PBR {pbr.toFixed(1)}배'`.
  - `businessGist(fund)`: `op_income_yoy`가 있으면 `opIncomeText(값)`, 없으면 `NOT_COMPUTED`.
  - `dcaAskText({ start, mode, amount })`: `'{start}부터 매월 {formatKrwKo(amount)}씩 샀다면'`, `mode === 'share'`면 `'{start}부터 매월 1주씩 샀다면'`(방식 값은 `DCA_MODES`의 `value`를 쓴다).
  - `dcaAnswerText({ final_krw, paid_krw, gain })`: `'평가액 {formatKrwKo(final_krw)} · 낸 돈 {formatKrwKo(paid_krw)} 대비 {signedPct(gain)}'`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`clusters.test.js`에 더한다(`tree`·`clusterMap` 픽스처는 그 파일의 기존 것을 쓴다):

```js
test('memberIndex: 트리 대표 종목 → 하위 묶음 id', () => {
  const tree = { parents: [{ id: 'gp-1', children: [{ id: 'g-1', members: [{ market: 'kr', symbol: '005930' }] }, { id: 'g-2', members: [{ market: 'us', symbol: 'NVDA' }] }] }] }
  assert.deepEqual([...memberIndex(tree)], [['kr:005930', 'g-1'], ['us:NVDA', 'g-2']])
})

test('starFocus: 빈자리가 넉넉하면 묶음 중심에서 별 쪽으로 60%만 옮기고, 좁으면 별을 가운데에 두고 이름이 보이는 배율까지 당긴다', () => {
  const c = { x: 10, y: 20, r: 5 }
  const spot = { x: 13, y: 24 }
  const wide = starFocus(c, spot, { w: 1000, h: 800 }, 130)
  assert.deepEqual([wide.x, wide.y, wide.k].map((v) => +v.toFixed(3)), [11.8, 22.4, 70.4])
  const narrow = starFocus(c, spot, { w: 300, h: 250 }, 130)
  assert.deepEqual([narrow.x, narrow.y, narrow.k].map((v) => +v.toFixed(3)), [13, 24, 27.2])
})

test('guestSpot: 대표 종목 밖 소속 종목의 점은 묶음 원 안이고 같은 입력이면 같은 자리다', () => {
  const c = { id: 'g-1', x: 100, y: 50, r: 10, links: [], members: [
    { market: 'kr', symbol: 'A', role: 'hub', fit: 0.5, cap: 100 }, { market: 'kr', symbol: 'B', role: 'core', fit: 0.4, cap: 50 }, { market: 'kr', symbol: 'C', role: 'core', fit: 0.3, cap: 25 }] }
  const near = guestSpot(c, { market: 'kr', symbol: 'Z', role: 'core', fit: 0.5, cap: 10 })
  const far = guestSpot(c, { market: 'kr', symbol: 'Z', role: 'weak', fit: 0.05, cap: 10 })
  const etf = guestSpot(c, { market: 'kr', symbol: 'E', role: 'etf', fit: null, cap: null })
  for (const s of [near, far, etf]) {
    assert.ok(Number.isFinite(s.x) && Number.isFinite(s.y) && s.r > 0)
    assert.ok(Math.hypot(s.x - c.x, s.y - c.y) <= 0.95 * c.r - s.r + 1e-9)
    assert.equal(s.guest, true)
  }
  assert.ok(Math.hypot(near.x - c.x, near.y - c.y) < Math.hypot(far.x - c.x, far.y - c.y))
  assert.deepEqual(guestSpot(c, { market: 'kr', symbol: 'Z', role: 'weak', fit: 0.05, cap: 10 }), far)
})
```

`stocks.test.js`에 더한다:

```js
test('종목 탭 주소 상태: 상세·넓게·범위·빈 곳 누르기', () => {
  assert.equal(paneMode({ market: 'kr', symbol: '005930' }, { wide: '1' }), 'detail')
  assert.equal(paneMode({}, { wide: '1' }), 'wide')
  assert.equal(paneMode({}, {}), 'list')
  assert.equal(scopeOf({ mine: '1', watch: '1' }), 'mine')
  assert.equal(scopeOf({ watch: '1' }), 'fav')
  assert.equal(scopeOf({}), 'all')
  assert.deepEqual(scopeQuery({ watch: '1', page: '3', c: 'g-1' }, 'mine'), { c: 'g-1', mine: '1' })
  assert.deepEqual(scopeQuery({ mine: '1', sort: 'score' }, 'all'), { sort: 'score' })
  assert.deepEqual(clearedQuery({ c: 'g-1', page: '2', sort: 'score' }), { sort: 'score' })
  assert.deepEqual(stockTo({ market: 'us', symbol: 'BRK.B' }, { c: 'g-1' }), { path: '/stocks/us/BRK.B', query: { c: 'g-1' } })
})

test('holdingRows: 평가 결과의 종목 행만, 결과가 없으면 빈 목록', () => {
  assert.deepEqual(holdingRows(null), [])
  const result = { assets: [{ market: 'kr', symbol: '005930', name: '삼성전자', score: 38 }, { cash_currency: 'KRW', name: '원화 현금' }, { market: 'us', symbol: 'TLT', name: 'TLT' }] }
  assert.deepEqual(holdingRows(result), [
    { market: 'kr', symbol: '005930', name: '삼성전자', total: 38, held: true },
    { market: 'us', symbol: 'TLT', name: 'TLT', total: null, held: true },
  ])
})
```

`copy.test.js`에 더한다:

```js
test('종목 탭 문구: 한 줄 요약과 AI 해설 까닭', () => {
  assert.equal(factorsGist({ s_vol: 86.4, s_drawdown: 82, s_liquidity: null, s_financial: 78 }), '변동 86 · 하락 82 · 유동성 없음 · 재무 78')
  assert.equal(factorsGist(null), NOT_COMPUTED)
  assert.equal(levelGist({ per: 9.84, pbr: 1.26 }, false), 'PER 9.8배 · PBR 1.3배')
  assert.equal(levelGist({ per: null }, false), NOT_COMPUTED)
  assert.equal(levelGist(null, true), 'ETF는 산출하지 않음')
  assert.equal(dcaAskText({ start: '2020-01', mode: 'amount', amount: 300000 }), `2020-01부터 매월 ${formatKrwKo(300000)}씩 샀다면`)
  assert.ok(dcaAnswerText({ final_krw: 45000000, paid_krw: 25200000, gain: 0.79 }).includes('+79.0%'))
  assert.notEqual(commentaryEmptyText({ reason: 'no_score' }), commentaryEmptyText({ reason: 'unavailable' }))
  assert.equal(commentaryEmptyText(null), commentaryEmptyText({ reason: 'unavailable' }))
  assert.ok(commentarySourceText({ source: 'llm', as_of: '2026-12-19' }).includes('2026-12-19'))
  const all = [STOCKS_TITLE, PANE_WIDE, PANE_NARROW, PANE_BACK, MINE_LOGIN, MINE_EMPTY, PICKED_CLUSTER_NOTE, OFF_MAP_TITLE, STAR_LEGEND, COMMENTARY_TITLE, COMMENTARY_LOADING, COMMENTARY_LOGIN,
    ...SCOPES.map((s) => s.label), ...['sector', 'outside', 'no_clusters'].map(offMapText), commentaryEmptyText({ reason: 'no_score' }), commentaryEmptyText(null),
    commentarySourceText({ source: 'llm', as_of: '2026-12-19' }), commentarySourceText({ source: 'rule', as_of: '2026-12-19' })].join(' ')
  for (const w of BANNED_WORDS) assert.ok(!all.includes(w), w)
})
```

- [ ] **Step 2: 실패를 확인한다**

Run: `npm --prefix frontend test`
Expected: 새 테스트가 `memberIndex is not a function`(또는 import 오류)로 FAIL

- [ ] **Step 3: `clusters.js`에 세 함수를 쓴다**

`memberSpots` 안에서 점마다 만들던 `idle`·`wob`를 `spotExtras(key) → { z, idle, wob }` 내부 함수로 꺼내 `memberSpots`와 `guestSpot`이 함께 쓴다(값은 그대로). `guestSpot`과 `starFocus`는 시그니처와 테스트가 계산을 정하지 못하므로 아래를 따른다.

```js
// 대표 종목(트리 members, 시가총액 상위 20) 밖 소속 종목의 점. 트리에 좌표 재료가 없어 종목 상세의 role·fit·cap으로 놓는다(명세서 4.3).
// 대표 종목 자리는 그대로 두고 빈 곳에 끼워 넣는다: 다시 배치하면 종목을 고를 때마다 묶음 그림이 바뀐다
export function guestSpot(c, m) {
  const k = key(m)
  const spots = memberSpots(c)
  const maxCap = Math.max(0, ...c.members.map((x) => x.cap ?? 0))
  // 크기는 placeMembers와 같은 식. 대표 종목보다 큰 값이 와도 가장 큰 점을 넘지 않게 1에서 자른다
  const r = 0.2 * c.r * Math.max(0.3, maxCap && m.cap ? Math.min(1, Math.sqrt(m.cap / maxCap)) : 0)
  // 대표성이 높을수록 가운데에 가깝다(fit 0.5 이상이면 0.45r, 0이면 0.85r). 원 가장자리 한계는 placeMembers와 같다
  const d = Math.min(c.r * (0.45 + 0.4 * (1 - Math.min(Math.max((m.fit ?? 0) / 0.5, 0), 1))), 0.95 * c.r - r)
  const start = 2 * Math.PI * seedUnit(k, 9)
  let best = null
  for (let i = 0; i < 24; i++) {
    const a = start + (i * Math.PI) / 12
    const p = { x: c.x + d * Math.cos(a), y: c.y + d * Math.sin(a) }
    const room = Math.min(Infinity, ...spots.map((s) => Math.hypot(s.x - p.x, s.y - p.y) - s.r))
    if (!best || room > best.room) best = { ...p, room }
  }
  return { ...m, x: best.x, y: best.y, r, guest: true, ...spotExtras(k) }
}

// 종목 클로즈업(사용자 결정 2026-12-22): 묶음 전체가 보이는 배율보다 조금 당기고 가운데를 묶음 중심에서 별 쪽으로 60% 옮긴다.
// 휴대폰처럼 빈자리가 좁아 그 배율로는 종목 이름이 안 보이면, 묶음 전체는 포기하고 이름이 보이는 배율까지 당겨 별을 가운데에 둔다
export function starFocus(c, spot, free, namePx) {
  const whole = (Math.min(free.w, free.h) * 0.44) / c.r
  const pull = whole * c.r >= namePx ? 0.6 : 1
  return { x: c.x + (spot.x - c.x) * pull, y: c.y + (spot.y - c.y) * pull, k: Math.max(whole, (namePx + 6) / c.r) }
}
```

- [ ] **Step 4: `stocks.js`와 `copy.js`에 Interfaces의 함수·상수를 쓴다**

`copy.js`는 이미 `stocks.js`를 import하므로 `BRANCHES`를 그 줄에 더한다(반대 방향 import는 순환이라 만들지 않는다).

- [ ] **Step 5: 통과를 확인한다**

Run: `npm --prefix frontend test`
Expected: 모두 PASS(기존 테스트 포함)

- [ ] **Step 6: 커밋**

```bash
git add frontend/src/clusters.js frontend/src/clusters.test.js frontend/src/stocks.js frontend/src/stocks.test.js frontend/src/copy.js frontend/src/copy.test.js
git commit -m "feat(frontend): 종목 탭 통합에 쓸 계산 함수와 문구 추가"
```

---

### Task 2: 지도가 고른 종목으로 다가가기

**Files:**
- Modify: `frontend/src/components/clusters/ClusterZoomMap.vue`, `frontend/src/views/ClusterView.vue`(이벤트 이름만, Task 5에서 지운다)

**Interfaces:**
- Consumes: `guestSpot`, `starFocus`(Task 1), 기존 `memberSpots`·`openPath`.
- Produces (`ClusterZoomMap.vue`):
  - props 추가: `star`(`{ market, symbol, name, clusterId, role, fit, cap } | null`. `clusterId`가 `null`이면 지도에 없는 종목), `hover`(`String | null`, 강조할 하위 묶음 id), `controls`(`Boolean`, 기본 `true`. 거짓이면 확대 단추를 감춘다)
  - emits: `select(clusterId)`(그대로), `open({ market, symbol })`(종목 점 누르기. `router.push`를 대신한다), `clear()`(빈 곳 누르기)
  - `defineExpose({ refocus })` 그대로

- [ ] **Step 1: 종목 점 누르기를 이벤트로 바꾼다**

`openStock`이 `router.push` 대신 `emit('open', { market: m.market, symbol: m.symbol })`을 하고 `useRouter` import를 지운다. `ClusterView.vue`에는 `@open="(s) => router.push(`/stocks/${s.market}/${s.symbol}`)"`를 달아 지금 동작을 지킨다.

- [ ] **Step 2: 초점 규칙을 바꾼다**

`focusSelected(animate)`의 목적지 순서:
1. `star`가 있고 `byId`에 `star.clusterId` 묶음이 있으면 `starFocus(c, 별 자리, { w: freeW, h: freeH }, NAME_CLUSTER_PX)`의 `k`를 `clampK`에 넣고 `tx = inset.l + freeW / 2 − k·x`, `ty = inset.t + freeH / 2 − k·y`.
2. `star`가 있는데 그 묶음이 없으면(지도에 없는 종목) `fitView()`.
3. 없으면 지금처럼 `selected` 묶음의 `clusterView`, 그것도 없으면 `fitView()`.

별 자리는 `starSpot(c)` 내부 함수 하나로 구한다: `memberSpots(c)`에서 `market`·`symbol`이 같은 점, 없으면 `guestSpot(c, star)`. `props.selected` 감시를 `[props.selected, star의 'market:symbol', star?.clusterId]`로 넓힌다(상세 응답이 와서 `clusterId`가 채워질 때 다시 맞춘다). `path`는 `openPath(props.map, props.star?.clusterId ?? props.selected)`.

- [ ] **Step 3: 고른 별을 그린다**

`shown`에서 `c.id === star?.clusterId`인 묶음은 `detail`을 참으로 두고(배율 문턱에 걸려 별이 흐린 점으로 그려지지 않게), 점 목록에 `starSpot(c)`가 `guest`면 그 점을 더한다. 고른 점에는 `chosen: true`를 단다. `placeNames`는 고른 점을 맨 먼저 놓고 겹쳐도 감추지 않으며, 이름을 다른 이름보다 화면 기준 18px 아래에 굵은 흰색 `FONT + 1` 크기로 쓴다. 고른 점 둘레에 점선 궤도를 그린다: 반지름 `m.r * 1.3 + unit(8)`, `stroke-dasharray="2 4"`, `stroke-width="1.2"`, 클래스 `star-orbit`(`spin` 14초 한 바퀴, 움직임 줄이기 목록에 더한다). 묶음 궤도(`.orbit`)는 `c.picked && !star`이거나 `c.id === hover`일 때 그린다. `hover` 묶음이 닫힌 영역 안이면 그 영역(`regions`의 `inside`에 id가 있는 것) 테두리를 흰 점선으로 바꾼다.

- [ ] **Step 4: 빈 곳 누르기와 단추 감추기**

`.space`에 `@click="onBlank"`: `moved`이거나 `e.target.closest('.cluster, .region, .member, button')`이면 아무것도 하지 않고, 아니면 `emit('clear')`. `.zoom`은 `v-if="controls"`. 안내 글 `.hint`는 `80rem` 아래에서 감춘다(사이드바가 빈자리를 줄여 범례와 겹친다).

- [ ] **Step 5: 확인**

Run: `npm --prefix frontend test` → PASS. `npm --prefix frontend run build` → 오류 없이 끝남.
지금 `/clusters` 화면(`preview_start` `frontend`)에서 묶음 고르기·종목 점 누르기·확대 단추가 전과 같이 되는지 본다(고른 별은 Task 5에서 본다).

- [ ] **Step 6: 커밋**

```bash
git add frontend/src/components/clusters/ClusterZoomMap.vue frontend/src/views/ClusterView.vue
git commit -m "feat(frontend): 묶음 지도에 고른 종목 클로즈업과 빈 곳 누르기 추가"
```

---

### Task 3: 사이드바 목록 패널

**Files:**
- Create: `frontend/src/components/stocks/StockPaneList.vue`, `frontend/src/components/stocks/StockWideTable.vue`, `frontend/src/components/clusters/MyClusterShares.vue`
- Modify: `frontend/src/components/clusters/ClusterDetail.vue`

**Interfaces:**
- Consumes: Task 1의 `paneMode`·`scopeOf`·`scopeQuery`·`holdingRows`와 문구, 기존 `listParams`·`listError`·`nextSort`·`sortOf`·`orderOf`·`SORT_COLUMNS`, `ClusterDetail.vue`, `SearchBox.vue`, `GradeLabel.vue`, `StarButton.vue`.
- Produces:
  - `StockPaneList.vue` props: `tree`(`Object | null`), `found`(`{ parent, child } | null`), `held`(`Map`, `heldByCluster` 결과), `chips`(`heldClusters` 결과), `heldState`(`heldStatus` 결과 문자열), `candidates`(분산 후보 배열), `wide`(`Boolean`). emits: `open(stock)`, `hover(stock | null)`, `pick(clusterId | '')`, `wide(Boolean)`, `add(items)`.
  - `StockWideTable.vue` props: `data`(목록 응답), `loading`, `ranking`. emits: `open(stock)`. 필터·정렬·쪽 이동은 지금처럼 `route.query`를 직접 고친다.
  - `MyClusterShares.vue` props: `chips`, `state`, `selected`, `portfolioLabel`. emits: `pick(clusterId)`.

- [ ] **Step 1: `StockWideTable.vue`를 만든다**

`StockListView.vue`의 필터 폼·표·쪽 이동과 그 스크립트(`filters`, `setFilter`, `sortBy`, `arrow`, `ariaSort`, `goPage`, `attentionOf`)를 그대로 옮긴다. 바뀌는 것은 둘뿐이다: 종목 이름이 `RouterLink` 대신 `emit('open', r)`을 하는 단추이고, 위에 `SentimentStrip`과 `AttentionStrip`을 그대로 둔다. `setFilter`·`sortBy`·`goPage`·`resetFilters`가 주소를 고칠 때 `c`·`wide`·`mine`은 남긴다(`resetFilters`는 `LIST_KEYS`에 드는 키만 지운다).

- [ ] **Step 2: `MyClusterShares.vue`를 만든다**

`ClusterView.vue`의 `.mine` 칸(띠, 목록, '이 지도에 없는 자산' 줄, 불러오는 중·오류·없음 문장)과 `stripShade`·`offMap` 계산을 옮긴다. 바깥은 `<details>`이고 `<summary>`는 `SCREEN_TEXT.myRiskShare`와 `portfolioLabel`이다.

- [ ] **Step 3: `StockPaneList.vue`를 만든다**

위에서 아래로:
1. 머리: `<h1>` `STOCKS_TITLE`과 종목 수(`data.count`), 오른쪽에 `PANE_WIDE`/`PANE_NARROW` 단추(`emit('wide', !wide)`).
2. `<SearchBox label="종목 검색" @select="emit('open', $event)" />`. 목록 API에 이름 검색이 없어 목록을 거르지 않고 자동완성으로 바로 상세를 연다.
3. 범위 `.seg`(`SCOPES`, `scopeQuery`로 `router.replace`)와 좁은 상태의 정렬 `<select>`(`SORT_COLUMNS`. 위험 점수는 높은 순·낮은 순 두 항목).
4. '묶음 고르기' `<select>`(지금 `ClusterView.vue`의 것 그대로, `emit('pick', id)`). 키보드·화면 낭독기로 묶음을 고르는 유일한 길이라 남긴다.
5. 본문은 셋 중 하나:
   - `found`가 있으면 `ClusterDetail`(묶음 이름·중앙값 세 칸·내 위험 기여·소속 종목 골라 담기)과 그 아래 `candidates`가 있을 때 `<details>` '분산 후보'(지금 `ClusterView.vue`의 `.cands`), 마지막에 `PICKED_CLUSTER_NOTE`와 '풀기' 단추(`emit('pick', '')`).
   - `wide`면 `StockWideTable`, 그 아래 `<details>` '업종 묶음'(지금 `ClusterView.vue` 아래의 표와 `CLUSTER_INTRO`·`CLUSTER_MAP_NOTE`·`CLUSTER_SCOPE_NOTE`).
   - 아니면 압축 목록: 범위가 `mine`이면 `holdingRows(portfolio.result)`(비로그인 `MINE_LOGIN`, 빈 목록 `MINE_EMPTY`), 그 밖은 목록 API 행. 행은 단추 하나(`emit('open', r)`)이고 왼쪽에 짧은 이름과 '보유' 칩(행이 `held`이거나 `held` Map의 종목 키에 있을 때), 그 아래 `'{국내|미국} · {코드} · {업종|ETF}'`, 오른쪽에 `GradeLabel`과 `displayScore(total)`(`total`이 `null`이면 '없음'). `@pointerenter`에 `emit('hover', r)`, 목록을 벗어나면 `emit('hover', null)`. 아래에 '이전·다음' 쪽 이동.
6. 묶음을 고르지 않은 좁은 상태에서 목록 위에 `MyClusterShares`(로그인했을 때만).

목록 API 호출은 `StockListView.vue`의 `load`를 옮긴다(`latest()` 토큰, `listError`, 없는 쪽이면 첫 쪽으로). `found`가 있거나 범위가 `mine`이면 부르지 않는다. 관심도 랭킹(`/ranking/attention`)은 `wide`가 처음 참이 될 때 한 번 받는다.

- [ ] **Step 4: `ClusterDetail.vue`의 종목 이름을 단추로 바꾼다**

소속 종목·중심 종목·'목록 밖 내 종목'의 `RouterLink`를 `emit('open', 종목)` 단추로 바꾼다(주소의 묶음 걸러 보기를 남긴 채 상세로 가려면 화면이 주소를 만들어야 한다). `defineEmits`에 `open`을 더하고 `StockPaneList`가 그대로 위로 올린다.

- [ ] **Step 5: 확인과 커밋**

Run: `npm --prefix frontend test` → PASS(`style-rules.test.js` 포함: 새 파일에 블러·그라데이션·hex가 없어야 한다). `npm --prefix frontend run build` → 오류 없음.

```bash
git add frontend/src/components/stocks/StockPaneList.vue frontend/src/components/stocks/StockWideTable.vue frontend/src/components/clusters/MyClusterShares.vue frontend/src/components/clusters/ClusterDetail.vue
git commit -m "feat(frontend): 종목 탭 사이드바 목록 패널 추가"
```

---

### Task 4: 사이드바 종목 상세 패널

**Files:**
- Create: `frontend/src/components/stocks/StockPaneDetail.vue`, `frontend/src/components/stocks/AiCommentary.vue`
- Move: `frontend/src/components/performance/DcaSection.vue` → `frontend/src/components/stocks/DcaFold.vue`
- Modify: `frontend/src/components/stocks/{RiskScoreCard,PriceLevelCard,BusinessCard,NewsCard,VolCompare}.vue`, `frontend/src/views/PerformanceView.vue`, `frontend/src/performance.js`, `frontend/src/performance.test.js`, `docs/spec.md`(5.2 성과 행, 5.4)

**Interfaces:**
- Consumes: Task 1의 문구 함수, 기존 `trendText`·`disclosureDigestText`·`newsDigestText`·`priceRangeText`.
- Produces:
  - `StockPaneDetail.vue` props: `market`, `symbol`(문자열, 필수). emits: `loaded(detail | null)`(상세 응답이 왔을 때. 불러오기 시작과 실패 때는 `null`), `back()`, `pick(clusterId)`.
  - `AiCommentary.vue` props: `market`, `symbol`.
  - `DcaFold.vue` props: `stock`(`{ market, symbol, name }`), `benchmark`(문자열, 기본 `'kodex200'`. `PerformanceView.vue`가 쓰는 기본값과 같다).

- [ ] **Step 1: 칸 컴포넌트의 제목을 뺀다**

다섯 칸은 `StockDashboardView.vue`에서만 쓰인다(`grep -rn "RiskScoreCard\|PriceLevelCard\|BusinessCard\|NewsCard\|VolCompare" frontend/src --include=*.vue`로 다시 확인한다). 접힌 칸의 `<summary>`가 이름을 맡으므로 각 파일의 `<h2>`와 `aria-labelledby`, `.section.ruled` 클래스를 지우고 바깥을 `<div>`로 둔다. `<Term>` 설명이 달려 있던 제목(`세부 요인`, `주가와 200일선`)의 용어 설명은 `StockPaneDetail`의 `<summary>` 안으로 옮긴다.

- [ ] **Step 2: `DcaFold.vue`로 옮기고 한 줄 결과를 만든다**

`git mv`로 옮긴 뒤: 종목 검색칸과 `initial`·`onSelect`를 지우고 `stock` prop을 쓴다(prop이 바뀌면 다시 계산). 바깥을 `<details class="dca">`로 바꾸고 `<summary>`에 `dcaAskText({ start, mode, amount })`와, 결과가 있으면 `dcaAnswerText(result.summary.portfolio)`(한 주도 못 샀으면 `DCA_NO_SHARE`, 오류면 그 문장, 받는 중이면 `LOADING`)를 둔다. 펼친 안에는 시작 월·방식·매월 금액, `ValueChart`, `MetricsTable`, `dcaCaption`, `DCA_LIMIT_NOTE`를 그대로 둔다. `ValueChart`는 접힌 동안 폭이 0이라 `<details>`의 `toggle`에서 열렸을 때만 그린다(`v-if="open"`).

- [ ] **Step 3: 성과 화면의 '매월 샀다면' 탭을 정리한다**

카드의 범위 밖 항목이 '먼저 병합되는 쪽이 `dcaLink`와 탭을 정리한다'고 했고 이 카드가 먼저다. `PerformanceView.vue`에서 `tab-dca` 단추·`panel-dca`·`DcaSection` import·`dcaStart`를 지우고, `performance.js`의 `dcaLink`를 지운다. `dcaFromQuery`는 옛 주소를 옮기는 데 쓰므로 남기고(Task 5), `performance.test.js`의 `dcaLink` 테스트는 `dcaFromQuery`만 검사하게 고친다:

```js
test('dcaFromQuery: 옛 적립식 주소에서 종목을 읽는다', () => {
  assert.deepEqual(dcaFromQuery({ tab: 'dca', market: 'us', symbol: 'BRK.B' }), { market: 'us', symbol: 'BRK.B' })
  assert.equal(dcaFromQuery({ market: 'kr', symbol: '005930' }), null)
  assert.equal(dcaFromQuery({ tab: 'dca', market: 'kr' }), null)
})
```

- [ ] **Step 4: `AiCommentary.vue`를 만든다**

`<section>` 제목 `COMMENTARY_TITLE`. 로그인하지 않았으면 `COMMENTARY_LOGIN`을 쓰고 부르지 않는다(API가 로그인 필수, 4.3). 로그인했으면 `GET /instruments/{market}/{symbol}/commentary`를 `latest()` 토큰으로 부른다: 받는 동안 `COMMENTARY_LOADING`(`role="status"`), `lines`가 있으면 줄마다 `<li>`와 작은 회색 `commentarySourceText(응답)`, `lines`가 없거나 요청이 실패하면(병합 전 404, 429, 5xx) 칸을 남기고 `commentaryEmptyText(응답 또는 null)`을 쓴다. `NewsCard.vue`의 AI 요약 칸과 같은 클래스 모양(`.ai-text`, `.ai-source`)을 쓴다. AI 문장은 서버가 금지어를 거른 채 오므로 `BANNED_WORDS`를 다시 대지 않는다(명세서 5.5).

- [ ] **Step 5: `StockPaneDetail.vue`를 만든다**

`StockDashboardView.vue`의 스크립트(상세·일봉·공시·digest·뉴스 요약 불러오기, `priceText`·`priceDate`·`priceAsOf`, '넣을 포트폴리오'와 `tryInPortfolio`)를 옮기고 `route.params` 대신 props를 쓴다. `load`가 시작할 때 `emit('loaded', null)`, 상세 응답이 최신 토큰일 때만 `emit('loaded', d.value)`를 한다(늦게 온 앞 종목의 응답이 지도의 별을 덮지 않게). 배치는 세 구역이다.

- 머리(고정): `PANE_BACK` 단추(`emit('back')`)와 `StarButton`, 짧은 이름 `<h1>`과 '보유' 칩, `'{시장} · {코드} · {업종}' · 현재가`, 원래 이름(짧은 이름과 다를 때), 묶음 줄: `detail.cluster`가 있으면 `'묶음: {이름}'` 단추(`emit('pick', cluster.id)`), 없으면 `'지도에 없는 종목'`. 거래정지 문장.
- 본문(스크롤), 이 순서:
  1. `detail.cluster`가 없으면 점선 테두리 안내: `OFF_MAP_TITLE`과 `offMapText(detail.cluster_reason)`.
  2. `AiCommentary`.
  3. 종목 위험 등급: `.hero-label`, `.hero`(등급 이름과 '위험 점수 n점'), `GradeScale`, 기준일 줄. 점수가 없으면 `NOT_COMPUTED`.
  4. `DcaFold`.
  5. 접힌 칸 여섯(`<details class="fold">`, `<summary>`에 이름과 오른쪽 한 줄 요약):

     | 이름 | 한 줄 요약 | 안 |
     | --- | --- | --- |
     | 주가와 200일선 | 정지 중이 아니고 값이 있으면 `trendText(ma200_gap, ma200_days)`, 아니면 현재가 문장 | `PriceChart`(열렸을 때만 그린다), 추세·가격 범위·기준일 줄 |
     | 세부 요인 | `factorsGist(detail.score)` | `RiskScoreCard` |
     | 가격 수준 | `levelGist(fund, inst.is_etf)` | `PriceLevelCard` |
     | 업황·실적 | `businessGist(fund)` | `VolCompare`, `BusinessCard` |
     | 공시 | `digest`가 있으면 `disclosureDigestText(digest.disclosures)` | 지금 공시 목록(최근 3건과 '모두 보기') |
     | 뉴스 | `digest`가 있으면 `newsDigestText(digest.news, digest.as_of)` | `NewsCard` |

  6. `Disclaimer`.
- 바닥(고정): '넣을 포트폴리오' 상자(포트폴리오가 둘 이상일 때)와 '포트폴리오에 넣어 보기' 단추.

오류(404·503·그 밖)는 머리의 `PANE_BACK` 단추를 남긴 채 본문에 지금 문장을 쓴다. 불러오는 동안은 지금의 `.skeleton` 자리 표시.

- [ ] **Step 6: 명세서 5.4와 5.2 성과 행을 고친다**

5.4 첫 문단의 배치 문장을 '종목 탭 사이드바의 상세 상태' 기준으로 다시 쓴다: 머리(목록 단추·별·이름·묶음 단추) → 지도에 없는 종목 안내 → AI 해설(상태 넷: 비로그인, 만드는 중, 문장과 출처 줄, 까닭) → 위험 등급 → '매월 샀다면' 한 줄 결과와 펼치기 → 접힌 칸 여섯과 한 줄 요약의 출처 → 면책 문구, 바닥의 '넣어 보기'. 묶음 단추가 `/clusters?c=`가 아니라 종목 탭의 묶음 걸러 보기로 가는 것, '매월 샀다면' 링크가 없어진 것을 반영한다. 5.2 `/portfolio/performance` 행에서 '매월 샀다면' 탭 설명을 지우고 탭을 둘로 고친 뒤, 적립식 화면 설명(시작 월·방식·금액·`shares` 0 안내)은 5.4로 옮긴다.

- [ ] **Step 7: 확인과 커밋**

Run: `npm --prefix frontend test` → PASS. `npm --prefix frontend run build` → 오류 없음(이 시점에 `StockDashboardView.vue`는 제목이 빠진 칸을 쓰는 채로 남아 있다. Task 5에서 지운다).

```bash
git add -A frontend/src/components/stocks frontend/src/components/performance frontend/src/views/PerformanceView.vue frontend/src/performance.js frontend/src/performance.test.js docs/spec.md
git commit -m "feat(frontend): 종목 탭 사이드바 종목 상세 패널 추가"
```

---

### Task 5: 종목 탭 화면과 라우터

**Files:**
- Create: `frontend/src/views/StocksView.vue`
- Delete: `frontend/src/views/ClusterView.vue`, `frontend/src/views/StockListView.vue`, `frontend/src/views/StockDashboardView.vue`
- Modify: `frontend/src/router/index.js`, `frontend/src/router/guard.js`, `frontend/src/router/guard.test.js`, `frontend/src/components/AppLayout.vue`, `frontend/src/components/portfolio/ClusterAllocation.vue`, `frontend/src/style-rules.test.js`, `frontend/src/copy.js`(쓰이지 않게 된 문구 정리), `docs/spec.md`(5.2, 5.5)

**Interfaces:**
- Consumes: Task 1~4의 모든 것.
- Produces (`guard.js`): `clustersRedirect(to) → { path: '/stocks', query: to.query }`, `dcaRedirect(to) → { path: '/stocks/{market}/{symbol}' } | true`(`dcaFromQuery(to.query)`가 있으면 그 종목, 없으면 `true`).

- [ ] **Step 1: 옮기는 주소의 실패하는 테스트**

`guard.test.js`에 더한다:

```js
test('옛 주소: 종목 묶음과 적립식 탭은 종목 탭으로 온다', () => {
  assert.deepEqual(clustersRedirect({ query: { c: 'g-52' } }), { path: '/stocks', query: { c: 'g-52' } })
  assert.deepEqual(clustersRedirect({ query: {} }), { path: '/stocks', query: {} })
  assert.deepEqual(dcaRedirect({ query: { tab: 'dca', market: 'us', symbol: 'BRK.B' } }), { path: '/stocks/us/BRK.B' })
  assert.equal(dcaRedirect({ query: { tab: 'sim' } }), true)
})
```

Run: `npm --prefix frontend test` → `clustersRedirect is not a function`으로 FAIL

- [ ] **Step 2: 라우터를 합친다**

`guard.js`에 두 함수를 쓰고 `router/index.js`를 고친다:

```js
// 선택 매개변수 한 줄: 목록 ↔ 상세를 오갈 때 같은 화면 인스턴스가 남아 지도가 다시 만들어지지 않는다
{ path: '/stocks/:market?/:symbol?', name: 'stocks', component: () => import('../views/StocksView.vue'), meta: { title: '종목', bleed: true } },
{ path: '/clusters', redirect: clustersRedirect },
```

`/portfolio/performance` 줄에 `beforeEnter: dcaRedirect`를 단다. `/stocks`·`name: 'stock'`·`name: 'clusters'` 줄은 지운다. Run: `npm --prefix frontend test` → PASS

- [ ] **Step 3: `StocksView.vue`를 만든다**

`ClusterView.vue`에서 옮기는 것: 트리·보유 불러오기(`shouldLoadHoldings`), `held`·`map`·`chips`·`status`·`found`, 분산 후보(`curation`) 감시, `measure`, 유리 패널 스타일(`.glass`와 색 변수 바꿔치기), 범례. 새로 정하는 것:

- 상태는 주소에서 읽는다: `mode = paneMode(route.params, route.query)`, `selected = route.query.c ?? null`.
- 지도: `<ClusterZoomMap :map :held :selected="found ? selected : null" :star :hover :inset :controls="mode !== 'wide'" @select="pick" @open="openStock" @clear="clear" />`.
  - `star`: 상세 상태이고 `StockPaneDetail`이 `loaded`로 준 응답이 있으면 `{ market, symbol, name, clusterId: cluster?.id ?? null, role: cluster?.role, fit: cluster?.fit, cap: cluster?.cap }`, 응답 전에는 `memberIndex(tree)`에서 찾은 묶음 id로 먼저 만든다(대표 종목은 응답을 기다리지 않고 다가간다). 상세 상태가 아니면 `null`.
  - `hover`: 목록 패널의 `hover(stock)`을 `memberIndex`로 묶음 id로 바꾼 값. 상세 상태에서는 `null`.
- 동작:
  - `openStock(s)`: `router.push(stockTo(s, route.query))`.
  - `back()`: `router.push({ path: '/stocks', query: route.query })`.
  - `pick(id)`: 같은 묶음을 다시 고르면 `zoomMap.refocus()`, 아니면 `router.replace({ path: '/stocks', query: { ...clearedQuery(route.query), c: id || undefined } })`(상세 상태에서 묶음을 누르면 목록으로 돌아간다).
  - `clear()`: 고른 묶음도 종목도 없으면 아무것도 하지 않는다. 있으면 `router.push({ path: '/stocks', query: clearedQuery(route.query) })`.
  - `setWide(on)`: `router.replace({ query: { ...route.query, wide: on ? '1' : undefined } })`.
  - `addPicked(items)`: 지금 `ClusterView.vue`와 같다.
- 패널: 오른쪽 유리 패널 하나(`<aside class="glass pane" aria-label="종목">`), 폭 400px(`right: 24px; top: 20px; bottom: 24px`), `wide`면 `min(1180px, calc(100% - 48px))`. 안에 `StockPaneList`(`v-show="mode !== 'detail'"`. 상세에서 돌아왔을 때 목록 스크롤·불러온 쪽이 남게 `v-if`가 아니다)와 `StockPaneDetail`(`v-if="mode === 'detail'"`, `:key`는 두지 않는다).
- `inset`: 데스크톱 `{ l: 0, r: 424, t: 0, b: 0 }`, 휴대폰 `{ l: 0, r: 0, t: 0, b: 패널 높이 }`. `wide`인 동안은 값을 바꾸지 않는다(좁히면 보던 자리 그대로).
- 범례: 지도 왼쪽 아래(`left: 24px; bottom: 16px`) 유리 조각. 지금 범례 항목에 '고른 묶음' 대신 `STAR_LEGEND`. `wide`와 휴대폰에서는 감춘다.
- 판 높이: 창에서 머리 띠를 뺀 전부(지도 아래에 더는 아무것도 없으므로 `PEEK`를 지운다). 최소 480px.
- 트리 오류(503 등): 지도 자리에 `CLUSTER_UNAVAILABLE` 등 지금 문장을 유리 조각으로 띄우고 패널은 그대로 쓴다.
- 휴대폰(`max-width: 48rem`): 패널이 아래 시트(`left: 0; right: 0; bottom: 0`, 목록 58%·상세 64%·넓게 100% 높이), 누르는 것 44px 이상.
- 창 제목: 상세 상태에서 응답이 오면 `'{짧은 이름} · 파고'`로 바꾸고 목록으로 돌아오면 라우터가 준 제목으로 둔다.

- [ ] **Step 4: 옛 화면과 옛 주소를 지운다**

세 화면 파일을 지운다. `AppLayout.vue` 메뉴에서 '종목 묶음' 항목을 빼고, 머리 띠 검색(`openStock`)은 그대로 둔다. `ClusterAllocation.vue`의 `/clusters` 두 곳을 `/stocks`로(`query: { c: id }`는 그대로) 고친다. `style-rules.test.js`의 `SPACE_MAP`에서 `'views/ClusterView.vue'`를 `'views/StocksView.vue'`로 바꾸고 주석의 파일 설명을 고친다. `copy.js`에서 더는 쓰이지 않는 문구(`STOCK_CLUSTER_LINK`, `CLUSTER_PICK_HINT`, `CLUSTER_PICKED_LEGEND` 등)는 `grep`으로 쓰이는 곳이 없는 것만 지우고 그 테스트도 함께 고친다.

- [ ] **Step 5: 명세서 5.2·5.5를 고친다**

5.2: `/stocks`·`/stocks/:market/:symbol`·`/clusters` 세 행을 `/stocks`, `/stocks/:market/:symbol`(같은 화면의 상세 상태) 두 행으로 합친다. 담을 내용: 지도 배경과 오른쪽 유리 패널, 목록 ↔ 상세, 주소 키(`c`, `wide`, `mine`, `watch`와 기존 필터·정렬·쪽), 묶음 누르기·빈 곳 누르기(끌어 옮긴 뒤는 아님), 클로즈업 규칙과 수치(0.44, 60%, 이름이 보이는 130px + 6), 고른 별의 점선 궤도(14초 한 바퀴), 대표 종목 밖 소속 종목의 점 자리(`guestSpot`: 크기 식, 대표성에 따른 거리 0.45r~0.85r, 24방향 중 가장 빈 곳), 지도에 없는 종목, 목록 행에 마우스를 올리면 그 묶음 강조, 묶음을 고른 목록은 트리 대표 종목이라 등급이 없다는 것, 검색은 자동완성이라는 것, 옛 패널 내용의 새 자리, '표로 넓게', 휴대폰 아래 시트, `/clusters`와 `?tab=dca` 옛 주소 옮기기. 지금 `/clusters` 행의 지도 그리기 규칙(3단 확대, 입체감 등)은 지우지 않고 새 행으로 옮긴다. 5.2 공통의 메뉴 설명에서 '종목 묶음'을 뺀다.
5.5: 지도 예외 파일 이름을 `ClusterZoomMap.vue`, `StocksView.vue`로 고치고 고른 별 궤도를 예외 목록에 더한다.

- [ ] **Step 6: 테스트·빌드**

Run: `npm --prefix frontend test` → 모두 PASS. `npm --prefix frontend run build` → 오류 없음.

- [ ] **Step 7: 브라우저 확인**

`preview_start` `frontend`(백엔드가 떠 있어야 한다. 안 떠 있으면 README의 '환경 준비'대로 띄운다). 하나씩 보고 결과를 적는다.

| 볼 것 | 기대 |
| --- | --- |
| `/stocks` | 지도 전체 보기, 오른쪽 목록(거래대금 높은 순), 왼쪽 아래 범례 |
| 목록 행 누르기 | 주소 `/stocks/{market}/{symbol}`, 지도가 그 별로 다가가고 별에 점선 궤도와 이름, 패널이 상세 |
| '목록' 단추, 브라우저 뒤로 가기 | 보던 목록(쪽·필터 그대로)과 전체 보기 |
| 지도에서 묶음 누르기 | 주소에 `c=`, 목록이 그 묶음 머리와 소속 종목(골라 담기 가능), 지도가 그 묶음으로 |
| 빈 곳 누르기 / 끌어 옮긴 뒤 손 떼기 | 누르면 `c`가 빠지고 전체 목록·전체 보기 / 끌면 그대로 |
| `/stocks/kr/005930` 직접 열기 | 상세 상태로 뜨고 별로 다가감 |
| `/stocks/kr/069500` | 지도 전체 보기, '이 종목은 지도에 없습니다'와 까닭 |
| `/stocks/kr/000020`(대표 종목 밖 소속) | 그 묶음 안에 별이 그려지고 다가감 |
| `/stocks/kr/XXXXXX` | 패널에 오류 문장과 '목록' 단추, 지도 전체 보기 |
| `/clusters?c=g-52`, `/clusters?c=없는id` | `/stocks?c=…`로 옴 / 고르지 않은 전체 목록 |
| '표로 넓게' | 지금 표의 필터·정렬·열·쪽 이동, 아래 '업종 묶음', 지도는 움직이지 않음 |
| 범위 '내 종목'·'즐겨찾기'(로그인/비로그인) | 보유 종목 / 즐겨찾기, 비로그인은 안내 문장 |
| 상세: AI 해설 | 병합 전이라 까닭 문장이 뜨고 칸이 남음(비로그인은 로그인 안내) |
| 상세: '매월 샀다면' | 한 줄 결과, 펼치면 조건·차트·표 |
| 종목을 빠르게 셋 연달아 누르기 | 마지막 종목의 별과 상세만 남음 |
| 1440px, 375px(`resize_window`) | 겹침·가로 넘침 없음, 375px는 아래 시트 |
| 움직임 줄이기(`javascript_tool`로 확인하거나 OS 설정) | 클로즈업이 애니메이션 없이 바뀌고 궤도가 멈춤 |
| 콘솔(`read_console_messages`) | 오류 없음 |

- [ ] **Step 8: 커밋**

```bash
git add -A frontend/src docs/spec.md
git commit -m "feat(frontend): 종목 목록·대시보드·묶음을 종목 탭 한 화면으로 통합"
```

---

## 계획에서 정한 것 (시안·카드와 다른 곳)

1. **묶음을 고른 목록에는 등급·점수가 없다.** 시안은 등급을 그렸지만 `GET /instruments`에 묶음 필터가 없고 트리 `members`에는 점수가 없다. 지금 '고른 묶음' 칸(`ClusterDetail`)의 소속 종목 목록(역할 칩, 보유, 골라 담기)을 그대로 쓴다. 등급까지 보이려면 백엔드에 `cluster` 필터를 더하는 후속 카드가 필요하다.
2. **사이드바 검색은 목록을 거르지 않고 자동완성으로 상세를 연다.** 목록 API에 이름 검색이 없다(`SearchBox` 재사용).
3. **성과 화면의 '매월 샀다면' 탭을 이 카드에서 지운다.** 적립식이 종목 상세로 옮겨 와 같은 계산이 두 곳에 남지 않게 한다. 옛 주소(`?tab=dca&market=&symbol=`)는 그 종목 상세로 보낸다.
4. **휴대폰 아래 시트는 시안대로 고정 높이**(목록 58%, 상세 64%)이고 접기 단추를 두지 않는다.
5. **쪽 이동은 지금의 '이전·다음'**을 쓴다(시안의 '아래로 내리면 더 불러옵니다'는 만들지 않는다).
