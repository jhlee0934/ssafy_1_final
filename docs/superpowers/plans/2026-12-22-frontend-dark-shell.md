# 프런트 개편 공통 틀(JMC-110) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 모든 화면이 종목 묶음 지도와 같은 어두운 색 한 벌(B안)로 보이고, 메뉴는 포트폴리오·종목·뉴스 세 탭이며, 알림은 종 아이콘 서랍에서 보고, 로그인해야 쓸 수 있다.

**Architecture:** `styles.css`의 `:root`를 다크 한 벌로 합치고 테마 전환 코드를 지운다. 머리 띠(`AppLayout.vue`)는 3탭 + 종 + 내 정보만 남기고, 알림 내역 화면은 `<dialog>` 서랍 컴포넌트로 옮긴다. 가드는 "손님 전용(`guestOnly`)이 아니면 로그인 필요" 한 줄로 바꿔 경로마다 `requiresAuth`를 달지 않는다. 로그인·가입은 별·성운 배경을 그리는 공용 `AuthStage.vue` 안에 넣는다.

**Tech Stack:** Vue 3, vue-router 4, Pinia, `node --test`, Vite. 새 의존성은 `pretendard` 하나.

**Spec:** 노션 JMC-110 카드(https://app.notion.com/p/43e6e11db444818c87bfec0928aa1be5)의 '작업 프롬프트', 시안 `docs/mockups/2026-12-22-frontend-redesign/`(`index.html`, `shell.html`, `login.html`, `src/mock.css`, `src/mock.js`), `docs/spec.md` 5.2·5.5

**시작할 때 정한 것(사용자 결정 2026-12-22)**
- 알림 내역 화면은 없앤다. 서랍 하나만 두고 `/alerts` 주소는 `/portfolio`로 보낸다(서랍을 열지는 않는다).
- 성운·별 배경은 로그인과 가입 화면 둘 다 쓴다.
- 알림 서랍은 지도 위(`route.meta.bleed`인 화면)에서만 유리 패널이고, 그 밖에서는 평평한 `--background` 면이다.

## Global Constraints

- 브랜치 `feature/frontend-dark-shell`. 커밋은 `<타입>(frontend): <한글 요약>` 한 커밋에 한 가지 일. `develop`에 직접 푸시하지 않는다.
- 화면 문장은 `frontend/src/copy.js`에 모으고 `BANNED_WORDS`(판정어·권유어)를 쓰지 않는다.
- 화면 규칙(명세서 5.5, `style-rules.test.js`): 모서리 둥글리지 않음(원형 점 50%만), 글자 크기는 `--fs-sm|md|lg`만, 보라색·이모지·장식 기호 없음, `.vue`에 hex 색 직접 쓰지 않음, 움직임은 색·투명도 200ms 이하, 휴대폰에서 누르는 것은 2.75rem(44px) 이상.
- 그라데이션·블러는 예외 목록에 든 파일에서만 쓴다. 이 작업에서 더하는 예외는 `components/AuthStage.vue`(성운·유리)와 `components/AlertDrawer.vue`(유리)뿐이다.
- 외부 CDN을 쓰지 않는다. 백엔드와 뉴스 탭(`FeedView.vue`)은 고치지 않는다.
- 주소 `/portfolio/performance`와 `/clusters`는 지우지 않는다. 다음 두 카드가 병합될 때까지 갈 길이 있어야 한다.
- 주석은 '왜'만 한글로 한두 줄. 근거가 명세서에 있으면 절 번호를 적는다.
- 테스트는 프런트 컨테이너에서 돌린다(호스트에 node 없음):
  - 띄우기: `docker compose -f infra/docker-compose.yml --env-file .env --profile service up -d`
  - 테스트: `docker exec -w /app jmc-frontend-1 npm test` → 마지막 줄 `# fail 0`
  - 빌드: `docker exec -w /app jmc-frontend-1 npm run build` → `✓ built in`
  - 화면: `http://127.0.0.1:5173`

## Review Focus

테스트가 잡지 못하지만 쓰는 사람이 먼저 만날 상황이다. 각 줄 끝의 Task에서 브라우저로 확인한다.

1. 이미 `/portfolio`에 있는데 서랍에서 포트폴리오 알림을 누른다 → 주소가 안 바뀌어도 서랍은 닫힌다 (Task 4)
2. 지워진 포트폴리오의 알림을 누른다 → 이동하지 않고 서랍 안에 "이 포트폴리오는 지워졌습니다."가 보이며 서랍은 열려 있다 (Task 4)
3. 로그인하지 않고 옛 주소(`/`, `/alerts`, `/stocks/kr/005930?tab=news`)를 연다 → 로그인 화면으로 가고, 로그인하면 `/portfolio` 또는 열려던 종목 화면에 닿는다. 로그인 화면을 맴돌지 않는다 (Task 3·4)
4. 360px 폭에서 읽지 않은 알림이 100개를 넘는다(`99+`) → 머리 띠가 한 줄이고 가로 넘침이 없다 (Task 5)
5. 창 높이가 낮거나 가입 폼이 길다 → 유리 카드가 잘리지 않고 페이지가 내려간다. 움직임 줄이기 설정이면 별이 반짝이지 않는다 (Task 6)

---

### Task 1: 다크 단일 테마 토큰

**Files:**
- Modify: `frontend/src/styles.css`, `frontend/src/theme.js`, `frontend/src/main.js`, `frontend/index.html`, `frontend/src/copy.js`, `frontend/src/components/Icon.vue`, `frontend/src/components/AppLayout.vue`
- Modify(지도 변수 합치기): `frontend/src/views/ClusterView.vue`, `frontend/src/components/clusters/ClusterZoomMap.vue`
- Modify(떠 있는 면): `frontend/src/components/AlertToasts.vue`, `SearchBox.vue`, `Term.vue`, `portfolio/HoldingsTreemap.vue`, `portfolio/HoldingsDrawer.vue`, `styles.css`의 `.check-pop`
- Delete: `frontend/src/theme.test.js`
- Test: `frontend/src/style-rules.test.js`

**Interfaces:**
- Produces: `theme.js`는 `cssVar(name)`과 `chartColors()`만 내보낸다(차트 네 곳의 import는 그대로). `theme`, `resolveTheme`, `startTheme`, `toggleTheme`, `THEME_KEY`는 없다.
- Produces: `--map-bg`·`--map-ink`·`--map-muted`·`--map-glow`는 없다. 각각 `--surface`·`--text`·`--text-muted`·`--accent`를 쓴다. `--map-panel`·`--map-line`·`--map-star`·`--map-neb-1|2`·`--map-none`·`--map-white`는 남는다.

- [ ] **Step 1: 대비 테스트를 먼저 쓴다** (`style-rules.test.js` 끝에 추가)

`styles.css`의 `:root { … }` 블록에서 `--이름: #rrggbb`를 읽어 WCAG 대비를 계산한다. 아래 짝이 모두 4.5 이상이어야 한다.

```js
const PAIRS = [
  ['--text', '--surface'], ['--text', '--background'], ['--text-muted', '--surface'], ['--text-muted', '--background'],
  ['--accent', '--surface'], ['--accent', '--background'], ['--on-accent', '--accent'], ['--on-ink', '--ink'],
  ['--header-muted', '--header-bg'], ['--danger', '--surface'], ['--danger', '--danger-bg'],
  ['--rise', '--surface'], ['--fall', '--surface'],
  ['--profile-stable', '--surface'], ['--profile-neutral', '--surface'], ['--profile-aggressive', '--surface'],
]
test('글자 토큰은 바탕 위 대비 4.5:1 이상이다', () => { /* 짝마다 assert.ok(ratio >= 4.5, `${fg} on ${bg} ${ratio}`) */ })
test('테마는 한 벌이다', () => {
  assert.deepEqual(hits(/data-theme|prefers-color-scheme/), [])
})
```

- [ ] **Step 2: 실패 확인.** `npm test` → '테마는 한 벌이다'가 `styles.css`·`theme.js` 줄을 내며 FAIL

- [ ] **Step 3: `styles.css`의 `:root`를 B안으로 바꾼다**

`:root[data-theme='dark']` 블록을 지우고 `:root`에 아래 값을 둔다. `color-scheme: dark`.

| 변수 | 값 | 변수 | 값 |
| --- | --- | --- | --- |
| `--surface` | `#03050a` | `--background` | `#0b0f18` |
| `--border` | `#222935` | `--track` | `#1a202b` |
| `--text` | `#e8ecf2` | `--text-muted` | `#9aa6b6` |
| `--ink` | `#e8ecf2` | `--ink-hover` | `#c9d0da` |
| `--on-ink` | `#03050a` | `--on-accent` | `#03050a` |
| `--header-bg` | `#03050a` | `--header-line` | `#222935` |
| `--header-text` | `#ffffff` | `--header-muted` | `#9aa6b6` |
| `--accent` | `#9cc0ff` | `--accent-strong` | `#c4daff` |
| `--accent-soft` | `#16233c` | | |

지금 다크 블록의 값을 그대로 옮기는 것: `--star #f2c14e`, `--compare #7d8794`, `--asset-stock #2f5fb3`, `--rise #ff7a70`, `--fall #6ea8ff`, `--danger #ff8a80`, `--danger-bg #3b1d1b`, `--goal #4ade80`, `--warn-bg #33280f`, `--profile-stable #6fcf9f`, `--profile-neutral #f5a85b`, `--profile-aggressive #ff8a80`, `--shadow-pop 0 6px 20px rgb(0 0 0 / 0.5)`. 등급·`--asset-bond`·`--asset-cash`·`--on-fill-*`는 건드리지 않는다. '흰 바탕', '두 모드', '다크 모드에서는'이라고 쓴 주석은 지금 사실에 맞게 고친다.

- [ ] **Step 4: 테마 전환 코드를 지운다**

- `theme.js`: `cssVar`와 `chartColors`만 남긴다(`void theme.value` 줄과 그 주석 삭제). 머리 주석은 "차트는 CSS 변수를 직접 못 읽어 여기서 꺼낸다"만.
- `main.js`: `startTheme` import와 호출 삭제. `index.html`: 첫 그림 `<script>`와 그 주석 삭제.
- `AppLayout.vue`: `.theme` 단추, `THEME_TOGGLE`·`theme`·`toggleTheme` import, `.theme` CSS 삭제. `copy.js`: `THEME_TOGGLE` 삭제. `Icon.vue`: `sun`·`moon` 삭제.
- `theme.test.js` 삭제.

- [ ] **Step 5: 지도 변수 넷을 합친다**

`ClusterView.vue`·`ClusterZoomMap.vue`에서 `--map-bg`→`--surface`, `--map-ink`→`--text`, `--map-muted`→`--text-muted`, `--map-glow`→`--accent`(CSS의 `var(…)`와 JS의 `css('…')` 모두). `ClusterView.vue` `.glass`의 `--text`·`--text-muted`·`--surface`·`--accent` 재정의와 `color-scheme: dark` 줄(및 '라이트 모드에서도' 주석)은 지운다(자기 자신을 가리키게 되어 값이 깨진다). `--border`·`--background`·`--track` 재정의는 남긴다. `styles.css`에서 네 변수 선언을 지운다.

- [ ] **Step 6: 떠 있는 면을 `--background`로**

`box-shadow: var(--shadow-pop)`을 쓰는 다섯 곳(`AlertToasts.vue` `.toast`, `SearchBox.vue` 목록, `Term.vue` 툴팁, `HoldingsTreemap.vue` 653행 근처 창, `styles.css` `.check-pop`)과 `HoldingsDrawer.vue` `.drawer`의 `background: var(--surface)`를 `var(--background)`로 바꾼다. 테두리 1px `var(--border)`가 없으면 더한다. 그 안에서 `--background`를 올림 표시·단차로 쓰던 곳은 `rgb(255 255 255 / 0.05)`로 바꾼다(시안 `mock.css`의 `.alert-row:hover`와 같은 값).

- [ ] **Step 7: 확인.** `npm test` → `# fail 0`. `grep -rnE "data-theme|toggleTheme|startTheme|--map-(bg|ink|muted|glow)" frontend/src frontend/index.html` → 결과 없음. 브라우저에서 `/portfolio`, `/portfolio/performance`, `/stocks`, `/stocks/kr/005930`, `/clusters`, `/feed`, `/me`를 열어 글자·표·차트·트리맵이 읽히는지, 보유 종목 편집 서랍과 종목 검색 목록·용어 툴팁이 바탕과 구분되는지 본다.

- [ ] **Step 8: Commit** `feat(frontend): 다크 단일 테마(B안)로 토큰 통일 및 테마 전환 삭제`

---

### Task 2: Pretendard 글꼴

**Files:**
- Modify: `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/main.js`, `frontend/src/styles.css`

- [ ] **Step 1:** `docker exec -w /app jmc-frontend-1 npm install pretendard` (node_modules는 이름 있는 볼륨이라 컨테이너 안에서 설치한다. `package.json`·`package-lock.json`은 호스트에 쓰인다)
- [ ] **Step 2:** `main.js`에서 `./styles.css` 앞에 `import 'pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css'`를 둔다. 경로는 `docker exec jmc-frontend-1 ls /app/node_modules/pretendard/dist/web/variable`로 먼저 확인한다. 이 CSS는 글자 범위별 woff2를 필요한 것만 받고 `font-display: swap`이다.
- [ ] **Step 3:** `styles.css`의 `font-family` 맨 앞에 `'Pretendard Variable'`을 더한다(패키지가 정의하는 이름. 기존 `'Pretendard'`는 설치된 글꼴용으로 남긴다).
- [ ] **Step 4: 확인.** `npm run build` 통과. 브라우저 콘솔 `document.fonts.check('1rem "Pretendard Variable"')` → `true`, 네트워크 탭의 woff2가 모두 같은 출처(`127.0.0.1:5173`)다.
- [ ] **Step 5: Commit** `feat(frontend): Pretendard 글꼴을 패키지로 불러오기 추가`

---

### Task 3: 로그인 필수

**Files:**
- Modify: `frontend/src/router/guard.js`, `frontend/src/router/index.js`, `frontend/src/components/AppLayout.vue`, `frontend/src/copy.js`, `frontend/src/copy.test.js`
- Delete: `frontend/src/views/HomeView.vue`, `frontend/src/assets/pago-logo.svg`(다른 곳에서 안 쓰면)
- Test: `frontend/src/router/guard.test.js`

**Interfaces:**
- Produces: `resolveRoute(to, user)` — `to.meta.guestOnly`가 아니고 `user`가 없으면 `{ path: '/login', query: { next: to.fullPath } }`, `guestOnly`인데 `user`가 있으면 `{ path: '/portfolio' }`, 그 밖은 `true`. `meta.requiresAuth`는 더 쓰지 않는다.
- Produces: `loginLink`는 없다. `safeNext`는 그대로.

- [ ] **Step 1: 테스트를 고친다** (`guard.test.js`)

```js
test('손님 전용이 아닌 경로는 next를 붙여 로그인으로', () => {
  assert.deepEqual(resolveRoute({ fullPath: '/stocks/kr/005930?tab=news', meta: {} }, null),
    { path: '/login', query: { next: '/stocks/kr/005930?tab=news' } })
})
test('손님 전용 경로는 로그인 없이 통과', () => {
  assert.equal(resolveRoute({ fullPath: '/login', meta: { guestOnly: true } }, null), true)
})
test('로그인 사용자는 어느 경로든 통과하고 손님 전용에서는 주 화면으로', () => {
  assert.equal(resolveRoute({ fullPath: '/stocks', meta: {} }, { email: 'a@b.c' }), true)
  assert.deepEqual(resolveRoute({ fullPath: '/login', meta: { guestOnly: true } }, { email: 'a@b.c' }), { path: '/portfolio' })
})
```

'보호 경로는…', '공개 경로는 통과', '머리말 로그인 링크는…' 테스트는 지운다. `safeNext` 테스트는 둔다.

- [ ] **Step 2: 실패 확인.** `npm test` → 첫 테스트 FAIL(`true !== { path: '/login', … }`)
- [ ] **Step 3: `guard.js`를 고친다.** `resolveRoute`를 위 인터페이스대로, `loginLink` 삭제.
- [ ] **Step 4: `router/index.js`를 고친다.**
  - `{ path: '/', redirect: '/login' }`(로그인한 사람은 `guestOnly` 가드가 `/portfolio`로 보낸다). `HomeView` import 삭제.
  - 모든 경로에서 `requiresAuth` 삭제. `guestOnly`는 `/signup`·`/login`에만 남는다.
  - `afterEach`의 `to.name === 'home' ||` 조건 삭제.
- [ ] **Step 5: `AppLayout.vue`를 고친다.** `<header>`에 `v-if="!route.meta.guestOnly"`(로그인·가입 화면은 머리 띠가 없다, 시안 `login.html`). '로그인' 링크와 `loginLink` import·computed 삭제, '내 정보'의 `v-if` 삭제. 로고 링크는 `to="/portfolio"`, `aria-label="파고 PAGO"`.
- [ ] **Step 6: 죽은 코드를 지운다.** `HomeView.vue`, `copy.js`의 `HOME_FEATURES`(`copy.test.js` 두 테스트에서 `HOME_FEATURES` 항과 `length === 5` 단언 삭제). `HOME_TAGLINE`·`HOME_PRINCIPLES`는 Task 6이 쓰므로 남긴다. `grep -rn pago-logo frontend/src`가 비면 `pago-logo.svg`도 지운다.
- [ ] **Step 7: 확인.** `npm test` → `# fail 0`. 로그아웃한 창에서 `/`, `/stocks`, `/clusters`, `/없는주소`를 열면 모두 `/login`으로 가고(뒤 셋은 `?next=` 포함), 로그인하면 열려던 주소에 닿는다. 로그인한 창에서 `/`와 `/login`은 `/portfolio`로 간다.
- [ ] **Step 8: Commit** `feat(frontend): 로그인·가입을 뺀 모든 화면에 로그인 필수 적용`

---

### Task 4: 알림 서랍

**Files:**
- Create: `frontend/src/components/AlertDrawer.vue`
- Modify: `frontend/src/components/Icon.vue`, `AppLayout.vue`, `AlertToasts.vue`, `frontend/src/router/index.js`, `frontend/src/copy.js`, `frontend/src/style-rules.test.js`
- Delete: `frontend/src/views/AlertsView.vue`

**Interfaces:**
- Consumes: `stores/alerts.js`의 `items`·`unread`·`loaded`·`failed`·`markRead(id)`·`markAllRead()`, `inbox.js`의 `ALERT_TABS`·`alertTarget(alert)`·`inTab(alert, tab)`, `copy.js`의 `ALERT_TITLES`·`ALERTS_EMPTY`·`ALERTS_LOAD_FAILED`·`ALERTS_TAB_EMPTY`·`LOADING`·`PORTFOLIO_GONE`·`alertText`·`timeText` (모두 지금 `AlertsView.vue`가 쓰는 것)
- Produces: `AlertDrawer.vue`가 `defineExpose({ open, opened })` — `open()`은 서랍을 모달로 열고(이미 열려 있으면 아무것도 안 함), `opened`는 `ref(false)`.
- Produces: `AlertToasts.vue`가 `open` 이벤트를 낸다(payload 없음). `Icon.vue`에 `bell`.
- Produces: `copy.js`의 `ALERTS_DRAWER_NOTE = '최근 50건까지 보입니다. 누르면 읽음이 되고 해당 화면으로 갑니다.'`

- [ ] **Step 1: `Icon.vue`에 종을 더한다.** `bell: ['M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9', 'M10.3 21a1.94 1.94 0 0 0 3.4 0']`. 머리 주석의 쓰는 곳 목록에 '머리 띠의 알림 종'을 더한다.

- [ ] **Step 2: `AlertDrawer.vue`를 만든다.**
  - 뼈대는 `HoldingsDrawer.vue`와 같다: `<dialog ref="dialog" class="drawer" aria-labelledby="alerts-title" @click="onBackdrop" @close="opened = false">`, `showModal()`로 열어 초점 가두기·Esc·뒤 화면 비활성을 브라우저에 맡긴다.
  - 스크립트의 `tab`·`gone`·`announce`·`busy`·`clearing`·`shown`·`open(alert)`·`readAll()`과 템플릿의 탭·목록·빈 상태·불러오는 중은 `AlertsView.vue`에서 그대로 옮긴다. 바뀌는 것은 둘뿐이다: ① `open(alert)` 안에서 `router.push(…)`를 부른 직후 `dialog.value.close()`를 부른다(같은 주소라 이동이 없어도 닫힌다. 지워진 포트폴리오와 공시 새 창은 닫지 않는다). ② 머리는 `<h2 id="alerts-title">알림 <span class="n">읽지 않음 {{ alerts.unread }}</span></h2>` + '모두 읽음' + '닫기'.
  - 아래에 `<p class="foot caption">{{ ALERTS_DRAWER_NOTE }}</p>`.
  - 모양(시안 `mock.css`의 `.drawer`·`.alert-row`): 오른쪽에 붙은 `width: min(26rem, 100vw)`, 높이 `100dvh`, `background: var(--background)`, `border-left: 1px solid var(--border)`, 그림자 없음. 목록만 `overflow-y: auto`. 행 올림 표시는 `rgb(255 255 255 / 0.05)`. `::backdrop`은 `rgb(0 0 0 / 0.55)`.
  - 유리: `<dialog :class="{ glass: route.meta.bleed }">`, `.drawer.glass { background: var(--map-panel); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border-color: var(--map-line); }`. 주석으로 까닭을 적는다(지도 위에서만 유리, 사용자 결정 2026-12-22).
  - 휴대폰(48rem 아래): '닫기'·'모두 읽음' `min-height: 2.75rem`(탭 `.seg`는 `styles.css`가 이미 키운다).

- [ ] **Step 3: `style-rules.test.js`에 유리 예외를 더한다.** `const GLASS = new Set(['components/AlertDrawer.vue'])`를 두고 그라데이션·블러 테스트의 첫 단언에서 `!GLASS.has(f.rel)`도 걸러 낸 뒤, `assert.deepEqual(hits(/gradient/i, (f) => GLASS.has(f.rel)), [])`를 더한다(블러만 허용). 테스트 이름과 주석에 '알림 서랍의 지도 위 유리'를 적는다.

- [ ] **Step 4: 머리 띠에 종을 단다** (`AppLayout.vue`)
  - 메뉴 목록에서 `{ to: '/alerts', label: '알림' }`과 그 배지 `<span>`을 뺀다.
  - '내 정보' 앞에 `<button type="button" class="bell" aria-label="알림" title="알림" aria-haspopup="dialog" :aria-expanded="drawer?.opened ?? false" @click="drawer.open()">` 안에 `<Icon name="bell" />`와 `<span v-if="alerts.unread" class="badge">{{ alerts.unread > 99 ? '99+' : alerts.unread }}<span class="sr-only">개 읽지 않음</span></span>`.
  - `<AlertDrawer ref="drawer" />`와 `<AlertToasts @open="drawer.open()" />`. 둘 다 머리 띠와 같이 `v-if="!route.meta.guestOnly"`.
  - `.bell` CSS는 시안 `mock.css` 220~228행(2.25rem 정사각, 1px 테두리 `rgb(255 255 255 / 0.28)`, 배지는 오른쪽 위 겹침). 48rem 아래에서는 2.75rem.

- [ ] **Step 5: 토스트와 주소를 고친다.** `AlertToasts.vue`: `router` 삭제, `open(id)`는 `alerts.dismiss(id)` 뒤 `emit('open')`, 주석의 '/alerts'를 '알림 서랍'으로. `router/index.js`: `/alerts`를 `{ path: '/alerts', redirect: '/portfolio' }`로. `AlertsView.vue` 삭제.

- [ ] **Step 6: 확인.** `npm test` → `# fail 0`. 알림이 없으면 Django shell로 몇 건 만든다(`backend/alerts/models.py`의 필드를 보고 `checkup`·`surge`·`disclosure` 한 건씩, 하나는 없는 `portfolio_id`). 브라우저에서:
  - 종을 누르면 서랍이 열리고 Esc, 바깥 누르기, '닫기'로 닫힌다. 닫힌 뒤 초점이 종으로 돌아온다.
  - 가격 알림을 누르면 읽음(배지 수 줄어듦) → 종목 화면 이동 → 서랍 닫힘.
  - `/portfolio`에서 점검 알림을 누르면 서랍이 닫힌다(Review Focus 1). 없는 포트폴리오의 알림은 "이 포트폴리오는 지워졌습니다."가 뜨고 서랍이 열려 있다(Review Focus 2).
  - '모두 읽음' 뒤 배지가 사라진다. 탭 넷이 거른다.
  - `/clusters`에서 서랍이 유리(뒤 지도가 흐리게 비침), 다른 화면에서는 평평한 면이다.
  - 로그인한 채 `/alerts` → `/portfolio`. 로그아웃한 채 `/alerts` → 로그인 → `/portfolio`(Review Focus 3).
  - 새 알림 토스트(리플레이나 shell로 만든 알림은 소켓으로 오지 않으면 건너뛴다)를 누르면 서랍이 열린다.

- [ ] **Step 7: Commit** `feat(frontend): 알림 내역 화면을 머리 띠 종 아이콘의 서랍으로 이전`

---

### Task 5: 머리 띠 3탭

**Files:**
- Modify: `frontend/src/components/AppLayout.vue`, `frontend/src/views/PortfolioView.vue`, `frontend/src/views/StockListView.vue`, `frontend/src/copy.js`

**Interfaces:**
- Produces: `copy.js`의 `PERF_LINK = '성과 보기'`. 종목 묶음 링크 문구는 이미 있는 `STOCK_CLUSTER_LINK`를 쓴다.

- [ ] **Step 1: 메뉴를 셋으로 줄인다.** `menuGroups`를 `menu = [{ to: '/portfolio', label: '포트폴리오' }, { to: '/stocks', label: '종목', also: '/clusters' }, { to: '/feed', label: '뉴스' }]`로 바꾸고 고른 탭은 `route.path.startsWith(m.to) || (m.also && route.path.startsWith(m.also))`. 묶음 `div`·구분선 CSS·`exact` 삭제. 주석은 "명세서 5.2 공통: 세 탭. 종목 묶음 지도는 종목 탭에 든다"로.
- [ ] **Step 2: 상단 검색창을 뺀다.** `<SearchBox>`, `openStock`, `SearchBox` import, `.search` CSS, 안 쓰게 된 `useRouter` 삭제. `SearchBox.vue` 파일은 그대로 둔다.
- [ ] **Step 3: 한 줄 배치.** `.header`의 `flex-wrap` 삭제. 종과 '내 정보'를 `<div class="header-right">`(`margin-left: auto; display: flex; align-items: center; gap: var(--space-3)`)로 묶는다. `.menu { gap: 1.5rem }`. 48rem 미디어의 `.menu { order… }`·`.search` 규칙 삭제, 메뉴 링크와 '내 정보'에 `min-height: 2.75rem`. 30rem 아래는 시안 `mock.css` 310~315행: `.brand .ko, .brand .en { display: none }`, `.header { padding: 0.375rem 0.75rem; gap: 0.5rem }`, `.menu { gap: 0.75rem }`, `.header-right { gap: 0.5rem }`.
- [ ] **Step 4: 다음 카드까지의 임시 길을 낸다.** 각 줄 위에 주석 `<!-- 임시: 포트폴리오 탭 개편(다음 카드)이 성과 토글을 넣으면 지운다 -->`처럼 지울 때를 적는다.
  - `PortfolioView.vue` 머리(`.page-head`의 `<h1>` 옆): `<RouterLink to="/portfolio/performance" class="link">{{ PERF_LINK }}</RouterLink>`
  - `StockListView.vue` 머리(`<h1 id="stocks-title">` 옆): `<RouterLink to="/clusters" class="link">{{ STOCK_CLUSTER_LINK }}</RouterLink>`와 `<SearchBox label="종목 검색" @select="(i) => router.push(`/stocks/${i.market}/${i.symbol}`)" />`(상단 검색창이 빠져 종목을 이름으로 찾을 길이 없어진다. 종목 탭 사이드바가 생기면 지운다).
- [ ] **Step 5: 확인.** `npm test` → `# fail 0`. 1440px과 375px·360px에서 머리 띠가 한 줄이고 `document.documentElement.scrollWidth === innerWidth`다. 읽지 않은 알림 100건 이상일 때(`99+`)도 같다(Review Focus 4, 개발자 도구에서 `useAlertsStore`의 `items`를 늘리거나 shell로 만든다). `/portfolio/performance`에서 '포트폴리오' 탭이, `/clusters`와 `/stocks/kr/005930`에서 '종목' 탭이 켜진다. 임시 링크 둘과 종목 목록의 검색으로 성과·지도·종목 화면에 갈 수 있다.
- [ ] **Step 6: Commit** `feat(frontend): 머리 띠를 포트폴리오·종목·뉴스 3탭으로 축소`

---

### Task 6: 로그인·가입 화면

**Files:**
- Create: `frontend/src/components/AuthStage.vue`
- Modify: `frontend/src/clusters.js`, `frontend/src/components/clusters/ClusterZoomMap.vue`, `frontend/src/views/LoginView.vue`, `frontend/src/views/SignupView.vue`, `frontend/src/components/AppLayout.vue`, `frontend/src/copy.js`, `frontend/src/style-rules.test.js`
- Test: `frontend/src/clusters.test.js`, `frontend/src/copy.test.js`

**Interfaces:**
- Produces: `clusters.js`의 `seeded(seed) => () => number`(0 이상 1 미만, `ClusterZoomMap.vue`에 있던 것을 옮김)와 `starField(w, h) => Array<{ x, y, r, f, o, tw }>` — 지금 `ClusterZoomMap.vue`의 `stars` computed 본문 그대로(씨앗 7, 개수 `Math.round(Math.min(260, w * h / 3600))`, `tw`는 다섯에 하나만 `{ animationDelay, animationDuration }`이고 나머지는 `null`).
- Produces: `AuthStage.vue` — 기본 슬롯 하나(유리 카드 안에 들어갈 제목·폼·아래 줄). props 없음.
- Produces: `copy.js`의 `BRAND_MEANING = '파고(波高): 파도의 높이'`, `LOGIN_REQUIRED_NOTE = '파고의 모든 화면은 로그인한 뒤에 보입니다.'`

- [ ] **Step 1: 테스트를 쓴다.**

```js
// clusters.test.js
test('starField: 판 크기에 비례한 수를 늘 같은 자리에, 다섯에 하나만 반짝인다', () => {
  const a = starField(1440, 900)
  assert.equal(a.length, 260)
  assert.equal(starField(360, 360).length, 36)
  assert.deepEqual(a, starField(1440, 900))
  assert.ok(a.every((s, i) => (i % 5 === 0) === !!s.tw))
  assert.ok(a.every((s) => s.x >= 0 && s.x < 1440 && s.y >= 0 && s.y < 900))
})
```

`copy.test.js`의 '첫 화면·피드·알림 문장에 판정어가 없다'에 `BRAND_MEANING`, `LOGIN_REQUIRED_NOTE`, `ALERTS_DRAWER_NOTE`, `PERF_LINK`를 더한다.

- [ ] **Step 2: 실패 확인.** `npm test` → `starField is not a function`
- [ ] **Step 3: `seeded`·`starField`를 `clusters.js`로 옮기고** `ClusterZoomMap.vue`의 `stars`는 `computed(() => starField(size.w, size.h))`로 바꾼다. 지도의 별 자리·반짝임이 전과 같아야 한다.
- [ ] **Step 4: `AuthStage.vue`를 만든다** (시안 `login.html` 그대로)
  - `.stage`: `position: relative; overflow: hidden; min-height: 100dvh; background: var(--surface)`.
  - `<svg class="sky" aria-hidden="true">`: 크기는 `ResizeObserver`로 잰 `.stage`의 폭·높이. 성운은 `ClusterZoomMap.vue` 481~491행과 같은 방사형 그라데이션 둘(`--map-neb-1` 0.22, `--map-neb-2` 0.12, 타원 자리·크기 같은 비율), 별은 `starField(w, h)`를 `--map-star`로, `tw`가 있는 별에 `.tw`(`@keyframes`는 opacity 0.15↔0.95만). `id`는 지도와 겹치지 않게 `auth-neb-0|1`.
  - 물결: 시안 `login.html`의 `paint()` 식을 그대로 옮긴 computed(`seeded(11)`, 마루 수 `max(3, round(w / 170))`, 가장 높은 마루 하나에 세로 자와 `BRAND_MEANING` 글자). 선 색은 `var(--accent)`(불투명도 0.55)와 `var(--asset-cash)`, 글자는 `--fs-sm`·`var(--text-muted)`.
  - `.grid`: `grid-template-columns: minmax(0, 1fr) 24rem; gap: var(--space-4) 4rem; max-width: 64rem; margin: 0 auto; padding: 3rem var(--space-4) 30vh; align-items: center`. 48rem 아래 한 열, `padding: var(--space-4) var(--space-3) 16rem`.
  - 왼쪽 소개: 마크(`pago-mark.svg` 48px) + '파고' + 'PAGO', `<h1>{{ HOME_TAGLINE }}</h1>`, `<ul>`에 `HOME_PRINCIPLES`의 `text` 세 줄(줄 사이 1px `var(--map-line)`).
  - 오른쪽 `<section class="glass card"><slot /></section>`: `background: var(--map-panel); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); border: 1px solid var(--map-line); padding: 1.5rem;` 그리고 안의 공통 폼이 유리 위 색을 쓰게 `--border: rgb(255 255 255 / 0.28); --background: rgb(255 255 255 / 0.06);`.
  - `@media (prefers-reduced-motion: reduce) { .tw { animation: none } }`.
- [ ] **Step 5: `style-rules.test.js`에 성운 예외를 더한다.** `SKY = new Set(['components/AuthStage.vue'])`를 그라데이션·블러 첫 단언의 제외 목록에 더한다. 주석에 '로그인·가입 화면의 성운·유리(사용자 결정 2026-12-22)'.
- [ ] **Step 6: 두 화면을 `AuthStage`로 감싼다.** `LoginView.vue`·`SignupView.vue`의 `<section class="form-page">`를 `<AuthStage>`로 바꾸고 `<h1>`은 `<h2>`로(화면의 `<h1>`은 소개 문장). `LoginView.vue` 맨 아래에 `<p class="muted">{{ LOGIN_REQUIRED_NOTE }}</p>`. 폼과 제출 동작은 건드리지 않는다. `SignupView.vue`의 `.profile` 배경 `var(--surface)`는 유리 위에서 `transparent`로.
- [ ] **Step 7: `AppLayout.vue`:** `<main :class="{ bleed: route.meta.bleed || route.meta.guestOnly }">`(가운데 폭 제한과 여백 없이 화면을 다 쓴다).
- [ ] **Step 8: 확인.** `npm test` → `# fail 0`, `npm run build` 통과. 1440px과 375px에서 `/login`·`/signup`을 시안 스크린샷 `desktop-14-login.png`·`mobile-10-login.png`와 견준다. 창 높이 600px에서 가입 폼 끝까지 내려가고 카드가 잘리지 않는다. 개발자 도구의 움직임 줄이기 에뮬레이션에서 별이 멈춘다(Review Focus 5). 틀린 비밀번호의 오류 문장이 유리 위에서 읽힌다. `/clusters`의 별이 전과 같다.
- [ ] **Step 9: Commit** `feat(frontend): 로그인·가입 화면에 성운 배경과 서비스 소개 추가`

---

### Task 7: 명세서

**Files:**
- Modify: `docs/spec.md` 5.2·5.5

- [ ] **Step 1: 5.2 경로표.** `/` 행: "`/login`으로 보낸다(로그인한 사람은 `/portfolio`)". `/signup`, `/login` 행: 머리 띠 없이 별·성운 배경(`AuthStage.vue`) 위 왼쪽 소개(한 줄 소개 + 원칙 세 줄 + 로고 물결), 오른쪽 유리 카드. `/alerts` 행: 화면이 없어지고 `/portfolio`로 보낸다는 한 줄만 남기고, 탭·읽음·이동 설명은 공통 문단의 '알림 서랍'으로 옮긴다. `/stocks`·`/clusters` 행의 '로그인하면'·'로그아웃한 채' 조건은 고치지 않는다(종목 탭 카드가 다시 쓴다).
- [ ] **Step 2: 5.2 공통 문단.** 메뉴 세 탭(종목 묶음 지도는 종목 탭), 상단 검색창 없음(종목 탭 카드 전까지 종목 목록 머리에 임시 검색·링크), 모든 화면 로그인 필수(가드는 `guestOnly`가 아니면 로그인), 종 아이콘 옆 읽지 않은 개수, 토스트를 누르면 서랍, 서랍 동작(모달·Esc·바깥 누르기, 누르면 읽음 뒤 이동하고 닫힘, 지도 위에서만 유리), 30rem 아래 로고 글자 숨김.
- [ ] **Step 3: 5.5.** 첫 항목의 '바탕은 흰색'을 어두운 한 벌로, '두 모드 모두'를 지운다. '다크 모드' 항목을 "다크 단일 테마(B안, 사용자 결정 2026-12-22)"로 다시 쓴다: 토큰 값이 지도 색과 같고 `--map-bg|ink|muted|glow`는 합쳤다, 테마 단추·`localStorage`·`index.html` 스크립트는 없다, 글자 토큰 대비는 `style-rules.test.js`가 4.5:1을 검사한다. '떠 있는 면은 `--background`에 1px 선' 한 줄을 더한다. 아이콘 예외(1124행 근처)에서 '밝게·어둡게 단추'를 빼고 '머리 띠의 알림 종(읽지 않은 개수와 함께)'을 더한다. 그라데이션·블러 예외에 `AuthStage.vue`(성운·별 반짝임·유리)와 `AlertDrawer.vue`(지도 위 유리)를 더한다. 글꼴: Pretendard를 `pretendard` 패키지로 불러온다.
- [ ] **Step 4: 확인.** `grep -nE "data-theme|밝게|어둡게|두 모드|/alerts\`로 간다|첫 화면" docs/spec.md`로 남은 옛 서술을 훑는다.
- [ ] **Step 5: Commit** `docs(frontend): 명세서 5.2·5.5를 공통 틀 개편에 맞춰 수정`

---

## 이 계획에서 하지 않는 것

- 종목 탭의 사이드바·종목 상세, 포트폴리오 탭의 배치·성과 토글·알림 띠(다음 두 카드). 뉴스 탭, 백엔드.
- 로그인 필수로 죽은 손님 분기(`StarButton`의 `need-login`, `ClusterView`의 `CLUSTER_LOGIN_HINT`, `StockListView`의 로그인 안내 등) 정리. 종목 탭 카드가 그 파일들을 다시 쓰므로 거기서 지운다. MR 설명의 후속에 적는다.
