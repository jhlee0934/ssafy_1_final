# 포트폴리오 탭 개편(트리맵 + 요약·AI 진단, 성과 토글, 알림 띠) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 포트폴리오 탭 한 화면에서 트리맵과 성과를 오가고, 넓은 화면은 폭을 다 써서 요약·AI 진단 요약을 오른쪽에 두며, 이 포트폴리오의 알림을 위에 띠로 보인다.

**Architecture:** `/portfolio`와 `/portfolio/performance`를 선택 매개변수 라우트 한 줄로 합쳐 `PortfolioView.vue`가 둘 다 맡는다. 화면 인스턴스가 그대로라 토글해도 저장하지 않은 편집이 남는다(라우트가 둘이면 `onMounted`의 `store.load()`가 표를 저장본으로 덮는다). 성과 데이터는 왼쪽 칸(차트)과 오른쪽 칸(가격 범위)이 함께 쓰므로 `usePerformance` 컴포저블이 받아 두 컴포넌트에 넘긴다. 알림 고르기·높이 계산은 순수 함수로 떼어 시험한다.

**Tech Stack:** Vue 3 `<script setup>`, vue-router 4, Pinia, echarts, `node --test`. 새 의존성 없음.

**Spec:** 노션 카드 JMC-112(https://app.notion.com/p/43e6e11db44481f4b7acd9365c51efca), 시안 `docs/mockups/2026-12-22-frontend-redesign/src/portfolio.html`, 명세서 `docs/spec.md` 4.6(`GET /portfolio/diagnosis`)·5.2·5.3·5.5.

## Global Constraints

- 사용자 결정(2026-12-22): ① 64rem 이상에서 트리맵은 남은 창 높이를 채운다(최소 420px). ② 성과 보기의 주인공 숫자는 기간 수익률이고 요약(`SummaryBand`)은 숨긴다. ③ 알림 띠는 읽지 않은 가장 새 알림 1건 + '지난 알림 n건 보기'. 읽지 않은 것이 없으면 한 줄로 줄어든다.
- AI 진단은 병합된 API대로 **저장본 기준**이다. 편집할 때마다 부르지 않고, 포트폴리오를 바꾸거나 저장했을 때만 다시 받는다.
- 두 칸은 `@media (min-width: 64rem)`, 오른쪽 24rem. 그보다 좁으면 트리맵 보기는 요약 → AI 진단 요약 → 트리맵, 성과 보기는 성과 → AI 진단 요약 → 가격 범위.
- 트리맵의 수량 입력 창·느낌표·조정안·변경 전후, 편집 서랍의 동작은 바꾸지 않는다.
- 문구는 `copy.js`에 모으고 `BANNED_WORDS`를 쓰지 않는다. '괜찮다·조정이 필요하다' 같은 판정 문구도 쓰지 않는다. 칸 이름은 'AI 진단 요약'.
- 화면 규칙은 명세서 5.5와 `style-rules.test.js`: 그라데이션·블러 없음, 글자 크기 세 토큰, `.vue`에 hex 색 금지, 모서리 각짐, 휴대폰에서 누르는 것은 44px 이상.
- `SimulationSection.vue`와 시뮬레이션 API는 지우지 않는다(화면에서만 뺀다).
- 주석은 한글로, 이유만. 커밋은 `<타입>(frontend): <한글 요약>`, 끝에 `Co-Authored-By: Claude Code <noreply@anthropic.com>`.
- 테스트 `npm --prefix frontend test`, 빌드 `npm --prefix frontend run build`(저장소 루트에서).

## Review Focus

컴포넌트 시험 도구가 없어 순수 함수는 `node --test`로, 화면 동작은 Task 5의 브라우저 확인으로 본다.

1. 수량을 고친 채 성과로 갔다 돌아오면 편집이 남아 있어야 한다 → Task 4 라우터 시험(두 주소가 같은 라우트), Task 5 확인.
2. 띠의 알림을 누르면 읽음이 되는데, 누른 알림이 그 순간 사라지지 않아야 한다 → Task 1 `stripAlerts`의 `pickedId` 시험.
3. 포트폴리오를 빨리 바꾸면 앞 포트폴리오의 성과·진단이 늦게 와서 덮지 않아야 한다 → Task 2·3에서 `latest()` 사용, Task 5 확인.
4. 종목을 다 지웠거나 아직 저장한 적 없는 포트폴리오도 빈 성과·빈 진단의 까닭이 보여야 한다 → Task 1 `diagnosisEmptyText('empty')` 시험, Task 5 확인.
5. 알림 띠를 펴거나 창 높이를 바꾸면 트리맵 높이가 다시 맞아야 하고, 낮은 창에서도 420px 아래로 줄지 않아야 한다 → Task 1 `mapHeight` 시험, Task 5 확인.

## File Structure

| 파일 | 할 일 |
| --- | --- |
| `frontend/src/inbox.js` | `stripAlerts` 추가 |
| `frontend/src/portfolio.js` | `mapHeight` 추가 |
| `frontend/src/copy.js` | 진단·띠·저장본 안내 문구 추가, `PERF_LINK`·`sentimentSwitched` 삭제 |
| `frontend/src/stores/portfolio.js` | `fromSentimentId` → `pickedAlertId` |
| `frontend/src/usePerformance.js` (새) | 성과·벤치마크 비교 받기와 상태 |
| `frontend/src/components/performance/PerformancePanel.vue`, `PriceRange.vue` (새) | 성과 왼쪽 칸 / 가격 범위 막대 |
| `frontend/src/components/portfolio/DiagnosisNote.vue` (새) | AI 진단 요약 칸 |
| `frontend/src/components/portfolio/PortfolioAlerts.vue` (새) | 알림 띠 |
| `frontend/src/components/portfolio/HoldingsTreemap.vue` | `fill` prop, `AllocationNote` 제거 |
| `frontend/src/views/PortfolioView.vue`, `router/index.js`, `components/AppLayout.vue` | 배치, 라우트, `meta.wide` |
| 삭제 | `views/PerformanceView.vue`, `components/portfolio/AllocationNote.vue` |

---

### Task 1: 순수 함수와 문구

**Files:** Modify `inbox.js`, `portfolio.js`, `copy.js` · Test `inbox.test.js`, `portfolio.test.js`, `copy.test.js`

**Interfaces — Produces:**
- `stripAlerts(items, portfolioId, pickedId = null) → { top: Alert | null, older: Alert[] }`. `items`는 알림 스토어 순서(새것 먼저)를 그대로 쓴다
- `mapHeight(width: number, room: number | null) → number`. `room`은 채울 높이, `null`이면 채우지 않는다
- `DIAGNOSIS_TITLE`, `DIAGNOSIS_LOADING`, `diagnosisEmptyText(reason)`, `diagnosisSourceText(d, dirty)`, `savedBasisText(n)`, `SAVED_BASIS_SHORT`, `PF_ALERTS_NOTE`, `PF_ALERTS_NONE`, `olderAlertsText(n, open)`, `alertGoText(type)`

- [ ] **Step 1: 실패하는 시험을 쓴다**

```js
// inbox.test.js
test('알림 띠: 이 포트폴리오의 점검·변화·심리 알림만, 읽지 않은 가장 새 것이 위', () => {
  const n = (id, type, pid, read) => ({ id, type, payload: { portfolio_id: pid }, read_at: read ? 'x' : null })
  const items = [n(9, 'surge', 1), n(8, 'urgent', 2), n(7, 'checkup', 1, true), n(6, 'urgent', 1), n(5, 'sentiment', 1)]
  const s = stripAlerts(items, 1)
  assert.equal(s.top.id, 6)
  assert.deepEqual(s.older.map((x) => x.id), [7, 5])
  // 방금 누른 알림은 읽음이 되어도 위에 남는다
  assert.equal(stripAlerts(items, 1, 7).top.id, 7)
  // 다른 포트폴리오의 알림 id면 무시한다
  assert.equal(stripAlerts(items, 1, 8).top.id, 6)
  const read = stripAlerts([n(7, 'checkup', 1, true)], 1)
  assert.equal(read.top, null)
  assert.equal(read.older.length, 1)
  assert.deepEqual(stripAlerts(items, null), { top: null, older: [] })
  assert.deepEqual(stripAlerts([{ id: 1, type: 'urgent', payload: null, read_at: null }], 1), { top: null, older: [] })
})
// portfolio.test.js
test('mapHeight: 좁으면 480, 채우면 남은 높이(최소 420), 아니면 지금 계산', () => {
  assert.equal(mapHeight(400, 900), 480)
  assert.equal(mapHeight(1000, 610.4), 610)
  assert.equal(mapHeight(1000, 200), 420)
  assert.equal(mapHeight(1000, null), 380)
  assert.equal(mapHeight(480, null), 260)
})
// copy.test.js (기존 '판정어가 없다' 시험이 새 문구도 검사한다)
test('AI 진단 요약과 저장본 안내 문구', () => {
  const d = { source: 'llm', as_of: { kr: '2026-12-19', us: '2026-12-18' } }
  assert.equal(diagnosisSourceText(d, false), '저장본 · 국내 2026-12-19 · 미국 2026-12-18 기준 · AI가 쓴 글이니 수치를 확인하세요')
  assert.ok(diagnosisSourceText(d, true).includes('저장하지 않은 변경은 들어 있지 않습니다'))
  assert.ok(!diagnosisSourceText({ ...d, source: 'rule' }, false).includes('AI가 쓴 글'))
  assert.equal(new Set(['empty', 'invalid_holdings', 'unavailable'].map(diagnosisEmptyText)).size, 3)
  assert.equal(savedBasisText(2), '성과는 저장본 기준입니다. 저장하지 않은 변경 2건은 수익률·차트에 들어 있지 않습니다.')
  assert.equal(olderAlertsText(2, false), '지난 알림 2건 보기')
  assert.equal(olderAlertsText(2, true), '지난 알림 접기')
  assert.equal(alertGoText('urgent'), '트리맵에서 보기')
  assert.equal(alertGoText('checkup'), '조정안 보기')
  assert.equal(alertGoText('sentiment'), '조정안 보기')
})
```

- [ ] **Step 2:** `npm --prefix frontend test` → 새 시험 3개가 import 오류로 실패
- [ ] **Step 3: 구현한다.** `stripAlerts`는 파일 안의 `PORTFOLIO_TYPES`를 쓴다. `mapHeight`는 `HoldingsTreemap.vue`의 `height` 계산식(`narrow` 480, `min(380, max(260, width × 0.54))`)을 옮겨 온다. `diagnosisSourceText`의 시장 이름은 `MARKET_NAMES`, `source: 'rule'`이면 '정해 둔 문장으로 만든 진단입니다'. 나머지 문구:
  - `SAVED_BASIS_SHORT` = '성과는 저장본 기준으로 보입니다'
  - `PF_ALERTS_NOTE` = '이 포트폴리오의 점검일·급한 변화·시장 심리 전환만 보입니다. 가격·공시 알림은 종 아이콘에 있습니다.'
  - `PF_ALERTS_NONE` = '읽지 않은 포트폴리오 알림이 없습니다.'
  - `diagnosisEmptyText`: empty '저장한 보유 종목이 없어 진단을 만들지 않았습니다.' / invalid_holdings '저장한 종목 가운데 지금 평가할 수 없는 것이 있어 진단을 만들지 못했습니다.' / 그 밖 '지금은 진단을 만들 수 없습니다. 화면의 수치를 확인하세요.'
- [ ] **Step 4:** `npm --prefix frontend test` → 모두 통과
- [ ] **Step 5: 커밋** `feat(frontend): 포트폴리오 알림 띠·AI 진단 문구와 트리맵 높이 계산 추가`

### Task 2: 성과 패널 분리

**Files:** Create `usePerformance.js`, `components/performance/PerformancePanel.vue`, `components/performance/PriceRange.vue` · Modify `views/PerformanceView.vue`

**Interfaces — Produces:**
- `usePerformance(store, active: Ref<boolean>)` → `reactive({ benchmark, months, perf, perfError, perfBusy, compare, compareError, compareBusy, lastAsOf, lastValue, range })`
- `PerformancePanel` props `{ p: Object }`(위 객체), `PriceRange` props `{ range: Object, now: Number }`

- [ ] **Step 1:** `PerformanceView.vue`의 받기 로직(`loadPerformance`, `loadCompare`, `latest()` 두 벌, `range`)을 `usePerformance`로 옮긴다. 다시 받는 때: `active`이고 `!store.loading`일 때 `[store.currentId, store.updatedAt]`가 마지막으로 받은 것과 다르면 둘 다(포트폴리오가 바뀌었으면 `months`·`lastAsOf`를 먼저 비우고 앞 `perf`·`compare`도 지운다), `benchmark`가 바뀌면 둘 다, `months`가 바뀌면 성과만. 한 번 바뀐 것에 같은 요청이 두 번 나가지 않게 한다. `active`가 꺼진 동안에는 부르지 않는다.
- [ ] **Step 2:** `PerformancePanel`에 주인공 숫자(기간 수익률, 하루치면 평가액)·기간·벤치마크 고르기·`ValueChart`·`MetricsTable`·벤치마크 비교표(`BenchmarkTable`)와 `PERF_INTRO`를, `PriceRange`에 가격 범위 막대를 옮긴다. 평가액 옆에 '(저장본)'을 쓴다. 비교표는 시안에 없지만 지금 있는 기능이라 표 아래에 둔다.
- [ ] **Step 3:** `PerformanceView.vue`가 새 부품을 쓰게 바꿔 옛 화면이 그대로 도는지 확인한다(Task 4에서 지운다). `npm --prefix frontend test`와 `npm --prefix frontend run build` 통과
- [ ] **Step 4: 커밋** `refactor(frontend): 성과 화면의 내 포트폴리오 패널을 컴포넌트로 분리하도록 수정`

### Task 3: AI 진단 요약 칸과 알림 띠

**Files:** Create `components/portfolio/DiagnosisNote.vue`, `components/portfolio/PortfolioAlerts.vue` · Modify `stores/portfolio.js`, `components/AlertDrawer.vue` · Test `stores/portfolio.test.js`

**Interfaces:**
- Consumes: Task 1의 `stripAlerts`와 문구, `scoped(path, id)`(`stores/portfolio.js`)
- Produces: 스토어 `pickedAlertId`, `markPicked(portfolioId, alertId)` · `DiagnosisNote`(prop 없음) · `PortfolioAlerts` emits `go(type)`

- [ ] **Step 1:** `portfolio.test.js`의 '전환 알림을 눌러 왔다는 표시…' 시험을 `markPicked(2, 50)`(지금 1이면 `null` 그대로) / `markPicked(1, 50)` → `pickedAlertId === 50` / `setCurrent(1)` 뒤에도 50 / `setCurrent(2)` → `null` / `setCurrent(1)` → `null`로 고치고, 실패를 확인한다.
- [ ] **Step 2:** `fromSentimentId`·`markFromSentiment`를 `pickedAlertId`·`markPicked`로 바꾼다. `setCurrent`는 id가 지금과 다를 때 비운다. `AlertDrawer.vue`는 포트폴리오 알림이면 종류와 관계없이 `portfolio.markPicked(target.id, alert.id)`를 부른다. 시험 통과 확인.
- [ ] **Step 3:** `DiagnosisNote.vue`: `AiCommentary.vue`와 같은 모양으로 `[store.currentId, store.updatedAt]`를 지켜보다 `scoped('/portfolio/diagnosis', store.currentId)`를 부른다(`store.loading` 동안은 기다린다, `latest()`로 늦은 응답을 버린다). 실패(429·503)는 `unavailable` 문구. 출처 줄은 `diagnosisSourceText(d, store.dirty)`.
- [ ] **Step 4:** `PortfolioAlerts.vue`: `top` 한 줄(읽지 않음 점, `ALERT_TITLES`, `alertText`, `timeText`, `alertGoText` 단추)과 아래 줄(`PF_ALERTS_NOTE`, `olderAlertsText` 단추 `aria-expanded`). `top`이 없으면 `PF_ALERTS_NONE`과 단추만, `top`·`older`가 모두 없으면 띠를 그리지 않는다. 줄을 누르면 `alerts.markRead(id)`(기다리지 않는다) → `store.markPicked(...)` → `go(type)`. 모양은 시안의 `.pf-alerts`(왼쪽 파랑 선 2px, `--background`).
- [ ] **Step 5:** `npm --prefix frontend test` 통과, 커밋 `feat(frontend): AI 진단 요약 칸과 포트폴리오 알림 띠 추가`

### Task 4: 배치·토글·라우트와 명세서

**Files:** Modify `router/index.js`, `AppLayout.vue`, `PortfolioView.vue`, `HoldingsTreemap.vue`, `copy.js`, `docs/spec.md` · Delete `PerformanceView.vue`, `AllocationNote.vue` · Test `router/guard.test.js`, `inbox.test.js`

- [ ] **Step 1: 라우터 시험.** `.vue`를 import하는 `router/index.js`는 `node --test`로 읽을 수 없으므로 경로 글자를 `guard.js`의 `PORTFOLIO_PATH = '/portfolio/:view(performance)?'`로 두고, `createRouter`와 `createMemoryHistory`로 시험한다: `/portfolio`와 `/portfolio/performance`가 같은 이름 `portfolio`로 풀리고 `params.view`가 각각 빈 값·`'performance'`, `/portfolio/x`는 풀리지 않는다. `inbox.test.js`의 `switchesInPlace('performance', …)` 단언은 그 이름이 없어지므로 지운다.
- [ ] **Step 2:** 라우트를 한 줄로 합친다(`meta: { title: '포트폴리오', wide: true }`, `beforeEnter: dcaRedirect`). `AppLayout.vue`에 `.main.wide { max-width: none; }`(여백은 남긴다).
- [ ] **Step 3: `HoldingsTreemap.vue`.** prop `fill: Boolean`. `fill`이고 `matchMedia('(min-width: 64rem)')`이면 `room = innerHeight − (판의 문서 위치 top) − 64`(범례 한 줄 자리)를 재어 `mapHeight(width, room)`에 넘긴다. 알림 띠가 펴지면 판의 크기는 그대로고 자리만 밀리므로 `document.body`를 `ResizeObserver`로 보고, 창 높이는 `resize`로 본다. 판 top은 높이에 기대지 않아 되돌이가 생기지 않는다. `AllocationNote`를 뺀다.
- [ ] **Step 4: `PortfolioView.vue`.**
  - 순서: 머리말 → `PortfolioSwitcher` → 오류 줄 → `PortfolioAlerts` → 토글 `.seg`(트리맵·성과, `aria-pressed`) → 안내 → `.board`
  - `isPerf = route.params.view === 'performance'`. 토글은 `router.push`로 주소를 바꾼다(뒤로 가기로 돌아온다)
  - 변경 건수는 `rowChanges(store.rows, store.saved)`로 센 바뀐 행 수(더한 행 + 뺀 행 + 값이 바뀐 행)다. 수량만 보는 `editedKeys`를 쓰면 단가·손절선만 고쳤을 때 `dirty`인데 0건이 된다. 머리말 칩도 '저장하지 않은 변경 n'
  - `dirty`일 때 성과 보기는 `.notice` 띠(`savedBasisText(n)`, 저장 단추(머리말 저장과 같은 비활성 조건), '트리맵에서 변경 보기'), 트리맵 보기는 토글 옆 `SAVED_BASIS_SHORT`
  - `.board` DOM 순서는 트리맵 보기의 좁은 화면 순서(오른쪽 칸 먼저)이고, 64rem 이상에서 `grid-column`으로 오른쪽에 둔다. 성과 보기의 좁은 화면만 `order`로 성과를 앞에 둔다
  - 오른쪽 칸: 트리맵 보기 `SummaryBand` + `DiagnosisNote`, 성과 보기 `DiagnosisNote` + `PriceRange`. `DiagnosisNote`는 하나만 두어 토글해도 다시 받지 않는다
  - 왼쪽 칸: 트리맵 보기 `HoldingsTreemap(fill)` → `ProposalPanel` → '자세한 위험 분석'. 성과 보기 `PerformancePanel`
  - `PortfolioAlerts`의 `go(type)`: 트리맵 보기로 옮기고, `checkup`·`sentiment`면 조정안이 없고 평가 결과가 있을 때 `store.propose()`를 부른다. 그 뒤 트리맵 제목(`#holdings-map-title`)으로 초점과 스크롤을 옮긴다
  - 화면을 떠날 때 `store.pickedAlertId = null`
- [ ] **Step 5:** `PERF_LINK`, `SCREEN_TEXT.sentimentSwitched`와 그 시험 참조, `PerformanceView.vue`, `AllocationNote.vue`를 지운다. `git grep -n "PERF_LINK\|sentimentSwitched\|AllocationNote\|fromSentiment\|PerformanceView" -- frontend/src` → 결과 없음
- [ ] **Step 6: 명세서.** 5.2의 `/portfolio/performance` 행(성과 보기, 시뮬레이션 탭 숨김), 5.3의 배치 문단·0.5·트리맵 높이, 알림 띠와 AI 진단 요약 항목, 5.5의 화면 폭 예외를 고친다.
- [ ] **Step 7:** 시험·빌드 통과, 커밋 `feat(frontend): 포트폴리오 탭을 두 칸 배치와 성과 토글로 통합`

### Task 5: 브라우저 확인

- [ ] **Step 1:** `preview_start`(`frontend`)로 띄우고, 로그인은 사용자가 한다. 저장을 누르는 확인은 시험용 포트폴리오를 새로 만들어 한다(원래 보유·점검일을 바꾸지 않게).
- [ ] **Step 2:** 1440px·1024px·1023px·375px에서 칸 순서와 가로 넘침(`document.documentElement.scrollWidth <= innerWidth`)을 본다.
- [ ] **Step 3:** 수량 고치기 → 성과 → 안내 띠 → 트리맵으로 돌아와 편집이 남았는지 → 성과에서 저장 → 안내가 사라지고 성과를 다시 받는지. 뒤로 가기, `/portfolio/performance` 직접 열기, `?tab=dca&market=kr&symbol=005930` 옛 주소.
- [ ] **Step 4:** 알림 띠: 다른 포트폴리오·가격·공시 알림이 없는지, 누른 알림이 남는지, 펴면 트리맵 높이가 다시 맞는지. 서랍에서 눌러 왔을 때도 본다. 알림이 없으면 네트워크 응답을 흉내 내지 말고 못 본 것으로 적는다.
- [ ] **Step 5:** 수량 입력 창, 느낌표, 조정안 보기, 변경 전·후, 되돌리기, 빈 포트폴리오, 포트폴리오 빨리 바꾸기. 콘솔 오류 없음.
- [ ] **Step 6:** 고친 것이 있으면 시험·빌드를 다시 돌리고 커밋한다.
