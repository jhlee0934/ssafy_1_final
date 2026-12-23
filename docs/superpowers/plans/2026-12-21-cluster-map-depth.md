# 종목 묶음 지도 입체감·움직임 구현 계획 (JMC-102)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/clusters` 지도에서 끌면 배경 별·묶음·종목 점이 깊이에 따라 다르게 움직이고, 가만히 두어도 종목 점이 반짝이며 떠다닌다.

**Architecture:** 깊이 값과 좌표 이동은 `clusters.js`의 순수 함수로 두고 `node --test`로 확인한다. `ClusterZoomMap.vue`는 끌기 프레임마다 이미 다시 계산되는 `shown`에서 그 함수로 좌표를 옮겨, 점·이름·선이 같은 좌표를 쓴다. 가만히 있을 때의 움직임은 CSS 애니메이션만 쓴다(Vue는 다시 그리지 않는다).

**Tech Stack:** Vue 3 `<script setup>`, SVG, CSS 애니메이션, `node --test`

**Spec:** `docs/superpowers/specs/2026-12-21-cluster-map-depth-design.md`

## Global Constraints

- 원근 이동: 화면 가운데 `C`, 원래 화면 자리 `P`, 깊이 `d`, 세기 `S`일 때 그리는 자리는 `P + S·d·(P − C)`. 세기 처음 값 묶음 `0.012`, 종목 점 추가분 `0.012`
- 깊이에 따른 종목 점 크기 ±8%, 투명도 0.85~1. 내 종목 점은 투명도 1
- 별 층 이동 비율 5% / 10% / 18%, 성운 3%
- 종목 점 반짝임 4~9초·투명도 85~100%, 떠다님 6~12초·화면 기준 1.5px, 흐린 점 묶음 8~14초
- `prefers-reduced-motion: reduce`(`reduceMotion`)이면 세기 0, 별·성운 고정, 새 CSS 애니메이션 없음. 크기·밝기 차이는 남긴다
- 점마다 SVG 블러 필터를 새로 걸지 않는다. 종목 점을 입체 구처럼 칠하지 않는다. 색은 변동성 단계 색 그대로
- `transition`은 색·투명도 200ms 이하만(`style-rules.test.js`). 지도 파일의 `@keyframes`는 예외라 `transform`을 쓸 수 있다
- 주석은 한글로, 이유만 쓴다(`CLAUDE.md` '코드 주석'). 커밋은 `feat(frontend): … 추가` 형식
- 확인용 화면: `http://localhost:5173/clusters`(도커 `jmc-frontend-1`이 작업 폴더를 띄우고 있다)

## Review Focus

- 화면 가장자리까지 끌고 확대한 상태에서 종목 점·묶음·닫힌 영역을 누르면 보이는 그것이 열린다(옮겨진 자리와 누르는 자리가 같다) → Task 2 확인 단계
- `links`가 `members`에 없는 번호를 가리키면 그 선은 건너뛴다(지금 동작 유지) → Task 2 구현 단계
- 지도 판 크기가 0이거나 창 크기를 바꿀 때 별 좌표가 `NaN`이 되지 않는다 → Task 1 `wrap(5, 0) === 0`
- 커서 자리에서 휠 확대·핀치·묶음 고르기 이동을 해도 별이 화면을 가로질러 쓸려 가지 않는다 → Task 1 `skyStep` 가운데 확대 테스트, Task 3 확인 단계
- 화면 가장자리에 걸친 묶음이 끄는 중에 갑자기 나타나거나 사라지지 않는다(옮겨진 자리로 화면 안팎을 판단) → Task 2 확인 단계

---

### Task 1: 깊이 값과 좌표 이동 함수

**Files:**
- Modify: `frontend/src/clusters.js`
- Test: `frontend/src/clusters.test.js`

**Interfaces:**
- Produces:
  - `seedUnit(key: string, salt = 0): number` — 0 이상 1 미만, 같은 인자면 같은 값
  - `shiftBy(p: {x, y}, d: number, view: {tx, ty, k}, center: {x, y}): {x, y}` — 지도 좌표를 받아 옮겨진 지도 좌표를 준다. `x + d·(x + (view.tx − center.x) / view.k)`, y도 같다. 키는 `x`·`y`만
  - `skyStep(sky: {x, y}, prev: view, next: view, center: {x, y}): {x, y}` — 화면 가운데에 놓인 지도 지점 `w = (center − t) / k`가 옮겨 간 만큼을 화면 px로 더한다: `sky + (w(prev) − w(next))·next.k`
  - `wrap(v: number, n: number): number` — `[0, n)`으로 접는다. `n <= 0`이면 0
  - `clusterMap(tree).clusters[i]`에 `z`(−1 이상 1 미만, `seedUnit(id) * 2 − 1`)와 `idle`(`{ '--br': '<8~14>s', '--brd': '-<0~14>s' }`, `seedUnit(id, 1)`·`seedUnit(id, 2)`)
  - `memberSpots(c)[i]`에 `z`(`seedUnit('시장:종목코드') * 2 − 1`)와 `idle`(`{ '--tw': '<4~9>s', '--twd': '-<0~9>s', '--fl': '<6~12>s', '--fld': '-<0~12>s' }`). 초는 소수 한 자리 문자열. 캐시에 함께 들어가 같은 원이면 같은 객체다

- [ ] **Step 1: 실패하는 테스트를 쓴다** (`clusters.test.js` 끝에, import에 `seedUnit, shiftBy, skyStep, wrap` 추가)

```js
test('seedUnit: 같은 글자면 같은 값이고 0 이상 1 미만이다', () => {
  assert.equal(seedUnit('kr:005930'), seedUnit('kr:005930'))
  assert.notEqual(seedUnit('kr:005930'), seedUnit('us:005930'))
  assert.notEqual(seedUnit('kr:005930'), seedUnit('kr:005930', 1))
  const vs = Array.from({ length: 200 }, (_, i) => seedUnit(`g-${i}`))
  assert.ok(vs.every((v) => v >= 0 && v < 1))
  // 한쪽으로 쏠리면 모든 묶음이 같은 쪽으로만 움직인다
  const low = vs.filter((v) => v < 0.5).length
  assert.ok(low > 70 && low < 130, `low ${low}`)
})

test('shiftBy: 화면 가운데의 점은 그대로, 가장자리로 갈수록 깊이만큼 벌어진다', () => {
  const view = { tx: 300, ty: 200, k: 2 }
  const center = { x: 500, y: 400 }
  // 지도 (100, 100)은 화면 (500, 400), 곧 가운데다
  assert.deepEqual(shiftBy({ x: 100, y: 100 }, 0.02, view, center), { x: 100, y: 100 })
  // 지도 (350, 100)은 화면 (1000, 400). 가운데에서 500px이니 화면 10px = 지도 5만큼 밖으로
  const near = shiftBy({ x: 350, y: 100 }, 0.02, view, center)
  assert.ok(Math.abs(near.x - 355) < 1e-9)
  assert.equal(near.y, 100)
  // 먼 층(음수)은 가운데 쪽으로
  assert.ok(Math.abs(shiftBy({ x: 350, y: 100 }, -0.02, view, center).x - 345) < 1e-9)
  // 세기 0(움직임 줄이기)이면 원래 자리
  assert.deepEqual(shiftBy({ x: 350, y: 37 }, 0, view, center), { x: 350, y: 37 })
})

test('skyStep: 끌면 끈 만큼 쌓이고, 화면 가운데에서 확대하면 그대로다', () => {
  const C = { x: 500, y: 400 }
  assert.deepEqual(skyStep({ x: 0, y: 0 }, { tx: 100, ty: 50, k: 2 }, { tx: 160, ty: 20, k: 2 }, C), { x: 60, y: -30 })
  // 가운데 고정 2배 확대: tx' = cx − (cx − tx)·2
  assert.deepEqual(skyStep({ x: 7, y: 7 }, { tx: 100, ty: 50, k: 2 }, { tx: -300, ty: -300, k: 4 }, C), { x: 7, y: 7 })
})

test('wrap: 0 이상 n 미만으로 접고, 크기가 0이면 0이다', () => {
  assert.equal(wrap(5, 100), 5)
  assert.equal(wrap(-5, 100), 95)
  assert.equal(wrap(205, 100), 5)
  assert.equal(wrap(5, 0), 0)
})

test('clusterMap·memberSpots: 깊이와 움직임 주기가 범위 안이고 다시 불러도 같다', () => {
  const secs = (v) => Math.abs(parseFloat(v))
  const map = clusterMap(TREE)
  for (const c of map.clusters) {
    assert.ok(c.z >= -1 && c.z < 1)
    assert.ok(secs(c.idle['--br']) >= 8 && secs(c.idle['--br']) <= 14)
    assert.ok(c.idle['--brd'].startsWith('-') && secs(c.idle['--brd']) <= 14)
  }
  assert.deepEqual(clusterMap(TREE).clusters.map((c) => c.z), map.clusters.map((c) => c.z))
  const c = map.clusters.find((x) => x.id === 'g-3')
  const spots = memberSpots(c)
  assert.equal(spots.length, 2)
  for (const m of spots) {
    assert.ok(m.z >= -1 && m.z < 1)
    assert.ok(secs(m.idle['--tw']) >= 4 && secs(m.idle['--tw']) <= 9)
    assert.ok(secs(m.idle['--fl']) >= 6 && secs(m.idle['--fl']) <= 12)
    assert.ok(m.idle['--twd'].startsWith('-') && m.idle['--fld'].startsWith('-'))
  }
  assert.notEqual(spots[0].z, spots[1].z)
  assert.equal(memberSpots(c)[0].idle, spots[0].idle)
})
```

- [ ] **Step 2: 실패를 확인한다** — `cd frontend && npm test` → 새 테스트 5개가 `seedUnit is not a function` 등으로 실패

- [ ] **Step 3: `clusters.js`에 구현한다**
  - `seedUnit`: 글자열을 정수로 접은 뒤(FNV-1a 등) `salt`를 섞어 `ClusterZoomMap.vue`의 `seeded`와 같은 방식으로 한 번 섞는다. `Math.random`은 쓰지 않는다(새로 고쳐도 같은 깊이여야 한다)
  - `shiftBy`·`skyStep`·`wrap`: Interfaces의 식 그대로
  - `clusterMap`의 `clusters.push({...})`와 `memberSpots`의 캐시 값에 `z`·`idle`을 더한다. 지연은 음수로 준다(처음부터 주기 중간에서 시작해 한꺼번에 깜빡이지 않게)
  - `hazeSpots`는 고치지 않는다(흐린 점은 묶음 단위로만 움직인다)

- [ ] **Step 4: 통과를 확인한다** — `cd frontend && npm test` → 전부 통과

- [ ] **Step 5: 커밋** — `git add frontend/src/clusters.js frontend/src/clusters.test.js` → `feat(frontend): 묶음 지도 깊이 값과 원근 이동 계산 추가`

---

### Task 2: 묶음·종목 점 원근 이동

**Files:**
- Modify: `frontend/src/components/clusters/ClusterZoomMap.vue`

**Interfaces:**
- Consumes: `shiftBy`, 묶음의 `z`, 종목 점의 `z` (Task 1)
- Produces: `shown`·`ghosts`의 묶음 객체에서 `x`·`y`는 옮겨진 자리, `move`는 `translate(dx dy)` 문자열(원래 좌표로 그리는 흐린 점 묶음용). Task 4가 `move`를 건 `<g>` 안에 애니메이션 요소를 넣는다

- [ ] **Step 1: 상수와 가운데**
  - `const DEPTH_CLUSTER = reduceMotion ? 0 : 0.012`, `const DEPTH_DOT = reduceMotion ? 0 : 0.012`. 위에 "처음 값, 사용자가 보고 조절한다(설계 문서)"를 주석으로
  - `const center = computed(() => ({ x: size.w / 2, y: size.h / 2 }))`. 패널 빈자리 가운데(`inset`)가 아니라 판 가운데를 쓴다: 패널을 접고 펼 때 점이 따라 움직이지 않게

- [ ] **Step 2: `shown`에서 옮긴다**
  - 묶음: `shiftBy(c, DEPTH_CLUSTER * c.z, view, center.value)`로 옮긴 자리를 `x`·`y`에 넣고(`...c` 뒤에 덮어쓴다) `move`를 만든다. 묶음 면·빛·고리·궤도·`labels`는 `c.x`·`c.y`를 읽으므로 따라온다
  - 화면 안 거르기는 옮긴 뒤에 한다: 지금의 `layers.value.open.filter(onScreen).map(…)`을 옮긴 좌표로 `onScreen`을 보도록 순서를 바꾼다
  - 확대 상태(`detail`)의 종목 점: `memberSpots(c)`의 점마다 `shiftBy(m, DEPTH_CLUSTER * c.z + DEPTH_DOT * m.z, …)`로 `x`·`y`를 덮어쓰고, `r`은 `m.r * (1 + 0.08 * m.z)`, `fade`는 내 종목이면 `1`, 아니면 `0.925 + 0.075 * m.z`. `placeNames`에는 옮긴 점을 넘긴다(이름 겹침을 그려지는 자리로 판단)
  - 선: `segCache`·`segsOf`를 없애고 `c.links`에서 옮긴 점으로 매번 만든다(묶음당 최대 36개). `spots[l.a] && spots[l.b]` 거르기와 상관→투명도 식은 그대로
  - 축소 상태의 `hazeSpots(c)`는 좌표를 건드리지 않는다

- [ ] **Step 3: `ghosts`도 같은 식으로** — `ghostAll`은 그대로 두고(프레임마다 다시 만들지 않는다) `ghosts`에서 옮긴 `x`·`y`와 `move`를 붙인 뒤 `onScreen`으로 거른다. `regions`·`frames`는 깊이 0이라 고치지 않는다

- [ ] **Step 4: 템플릿**
  - `.cluster`의 축소 상태 흐린 점(`<g filter="url(#cm-haze)" … class="haze">`)과 내 종목 흰 점을 `<g :transform="c.move">` 하나로 감싼다. `.ghost` 안의 흐린 점 `<g>`도 `:transform="c.move"`를 건 `<g>`로 감싼다(묶음 면 원은 `c.x`를 쓰므로 감싸지 않는다)
  - 종목 점 원에 `:opacity="m.fade"`를 준다. 마우스를 올렸을 때 옅어지는 CSS(`.member:hover .dot { opacity }`)가 속성보다 우선하므로 지금 동작은 그대로다
  - 내 종목 빛 원(`m.r + unit(3)`)과 이름(`m.y + m.r + …`)은 옮긴 `m`을 읽으므로 그대로 둔다

- [ ] **Step 5: 확인** — `cd frontend && npm test` 통과, `npm run build` 성공. 브라우저 `/clusters`에서:
  - 묶음 하나를 종목 이름이 보일 만큼 확대하고 끈다: 종목 점들이 서로 다른 정도로 움직이고 선 끝과 이름이 점에 붙어 있다
  - 그 묶음을 화면 구석으로 끌어 놓고 종목 점을 누른다: 그 점의 종목 화면이 열린다. 뒤로 와서 묶음 면·닫힌 영역도 눌러 본다. 점에 마우스를 올리면 그 종목의 `<title>`이 뜬다
  - 묶음을 화면 가장자리 밖으로 천천히 끌어 낸다: 걸쳐 있는 동안 갑자기 사라지지 않는다
  - '전체', 확대·축소 단추, 고르기 상자로 묶음 고르기, 휠 확대가 전과 같다
  - 개발자 도구 Performance로 전체 보기와 가장 크게 확대한 상태에서 3초씩 끈다: 긴 프레임(50ms 초과)이 이어지지 않는다. 끊기면 멈추고 사용자에게 알린다(설계 문서: CSS 변수 방식 재검토)

- [ ] **Step 6: 커밋** — `feat(frontend): 묶음 지도의 묶음·종목 점에 깊이별 원근 이동 추가`

---

### Task 3: 배경 별·성운 층 이동

**Files:**
- Modify: `frontend/src/components/clusters/ClusterZoomMap.vue`

**Interfaces:**
- Consumes: `skyStep`, `wrap` (Task 1), `center` (Task 2)

- [ ] **Step 1: 끈 거리를 쌓는다** — `const sky = reactive({ x: 0, y: 0 })`. `watch(() => [view.tx, view.ty, view.k], ([tx, ty, k], [ptx, pty, pk]) => …)`에서 `skyStep`의 결과를 `sky`에 넣는다. `reduceMotion`이면 감시를 걸지 않는다. `view.tx`를 그대로 쓰지 않는 이유를 주석으로: 커서 자리에서 확대하면 `tx`가 크게 바뀌어 별이 쓸려 간다

- [ ] **Step 2: 별에 층을 준다** — `stars`의 별마다 `f`: 반지름 `0.6` 이하 `0.05`, `0.9` 이하 `0.10`, 그보다 크면 `0.18`(작은 별이 먼 층). 템플릿의 `cx`·`cy`를 `wrap(s.x + sky.x * s.f, size.w)`·`wrap(s.y + sky.y * s.f, size.h)`로 바꾼다. 반짝임(`.tw`)은 그대로

- [ ] **Step 3: 성운** — 타원 두 개를 `<g :transform>` 하나로 감싸 `sky × 0.03`만큼 옮긴다. 끝없이 끌어도 성운이 화면 밖으로 나가지 않게 가로는 `±0.08 × size.w`, 세로는 `±0.08 × size.h`에서 멈춘다

- [ ] **Step 4: 확인** — `npm test`·`npm run build` 통과. 브라우저에서:
  - 끌면 큰 별이 작은 별보다 많이, 모두 묶음보다 훨씬 적게 따라 움직인다. 한 방향으로 오래 끌어도 별이 비지 않는다(반대편에서 이어진다)
  - 화면 구석에 커서를 두고 휠로 끝까지 확대·축소한다, 고르기 상자로 먼 묶음을 고른다, 휴대폰 크기(개발자 도구 기기 모드)에서 두 손가락 확대를 한다: 별이 화면을 가로질러 쓸려 가지 않는다
  - 창 크기를 바꿔도 별이 그대로 보인다

- [ ] **Step 5: 커밋** — `feat(frontend): 묶음 지도 배경 별·성운에 층별 이동 추가`

---

### Task 4: 가만히 있을 때의 움직임

**Files:**
- Modify: `frontend/src/components/clusters/ClusterZoomMap.vue`

**Interfaces:**
- Consumes: 종목 점의 `idle`, 묶음의 `idle` (Task 1), `move`를 건 `<g>` (Task 2)

- [ ] **Step 1: 종목 점** — `.member` 안의 점 원(`class="dot"`)을 `<g class="bob" :class="{ held: m.held }" :style="m.idle">`로 감싼다. 원이 아니라 감싼 요소에 거는 이유를 주석으로: 원의 `opacity`는 깊이별 밝기와 마우스 올림이 쓰고 있다. 내 종목 빛 원과 이름은 감싸지 않는다(이름이 흔들리면 읽기 어렵다)

- [ ] **Step 2: 떠다니는 폭** — 지도 `<g :transform="translate… scale…">`에 `:style="{ '--amp': `${unit(1.5)}px` }"`를 준다(화면 기준 1.5px, 확대해도 같은 폭)

- [ ] **Step 3: CSS** (`<style scoped>`의 기존 `@keyframes` 옆)

```css
@keyframes glint { 0%, 100% { opacity: 1; } 50% { opacity: 0.85; } }
@keyframes drift {
  0%, 100% { transform: translate(0, 0); }
  33% { transform: translate(var(--amp), calc(var(--amp) * -0.6)); }
  66% { transform: translate(calc(var(--amp) * -0.7), calc(var(--amp) * 0.5)); }
}
@keyframes breathe { 0%, 100% { opacity: 1; } 50% { opacity: 0.78; } }
.bob { animation: glint var(--tw) ease-in-out var(--twd) infinite, drift var(--fl) ease-in-out var(--fld) infinite; }
/* 내 종목은 가장 또렷해야 하므로 밝기는 바꾸지 않는다 */
.bob.held { animation: drift var(--fl) ease-in-out var(--fld) infinite; }
.breathe { animation: breathe var(--br) ease-in-out var(--brd) infinite; }
```

  `@media (prefers-reduced-motion: reduce)` 줄에 `.bob, .breathe`를 더한다

- [ ] **Step 4: 흐린 점 묶음** — Task 2에서 `move`를 건 `<g>` 안에서, 흐린 점 `<g … class="haze">`만 `<g class="breathe" :style="c.idle">`로 감싼다(`.cluster`와 `.ghost` 둘 다). 내 종목 흰 점은 `.breathe` 밖에 둔다. 흐린 점 `<g>`에 직접 걸지 않는 이유를 주석으로: 그 요소의 `opacity` 속성(0.62·0.8·0.4)을 애니메이션이 덮어쓴다

- [ ] **Step 5: 확인** — `npm test`(스타일 규칙 포함)·`npm run build` 통과. 브라우저에서:
  - 전체 보기에서 손을 떼고 본다: 흐린 점 묶음이 묶음마다 다른 박자로 느리게 밝아졌다 어두워진다
  - 묶음을 확대하고 본다: 종목 점이 저마다 다른 박자로 반짝이고 조금씩 떠다닌다. 내 종목(로그인 뒤 보유가 있을 때)은 떠다니기만 한다. 끄는 동안과 놓은 뒤에 애니메이션이 처음부터 다시 시작하지 않는다
  - 변동성 단계가 다른 묶음 둘을 나란히 놓고 본다: 가장 어두운 순간에도 단계 색이 서로 구별된다
  - 종목 점에 마우스를 올리면 전처럼 옅어지고, 누르면 그 종목이 열린다
  - Performance로 가만히 둔 상태를 5초 기록한다: 프레임이 꾸준히 밀리면(긴 프레임이 이어지면) 흐린 점 묶음의 `.breathe`를 빼고 사용자에게 알린다(블러가 걸린 묶음을 계속 다시 칠하는 것이 원인일 수 있다)
  - 개발자 도구 Rendering → `prefers-reduced-motion: reduce`를 켜고 새로 고친다: 끌어도 모두 같이 움직이고, 별이 고정이고, 반짝임·떠다님이 없다
  - 다크·라이트 모드 둘 다 본다

- [ ] **Step 6: 커밋** — `feat(frontend): 묶음 지도 종목 점 반짝임·떠다님 추가`

---

### Task 5: 명세서와 세기 조절

**Files:**
- Modify: `docs/spec.md` (5.2 `/clusters` 행, 5.5 지도 예외 문장), `frontend/src/style-rules.test.js` (`SPACE_MAP` 위 주석)
- Modify(조절이 있으면): `frontend/src/components/clusters/ClusterZoomMap.vue`, `frontend/src/clusters.js`, `docs/superpowers/specs/2026-12-21-cluster-map-depth-design.md`

- [ ] **Step 1: 사용자에게 화면을 보여 주고 세기를 정한다** — `/clusters`에서 끌기와 가만히 둔 상태를 보여 주고 이동 세기(`DEPTH_CLUSTER`·`DEPTH_DOT`), 반짝임·떠다님의 폭과 주기를 그대로 둘지 묻는다. 바꾸면 상수와 설계 문서의 숫자, Task 1 테스트의 범위를 함께 고친다

- [ ] **Step 2: 명세서** — 5.2 `/clusters` 행에 "묶음과 종목 점은 고정된 깊이를 가져 화면 가운데에서 멀수록 깊이만큼 벌어지고, 배경 별은 층별로 덜 따라 움직인다"를, 5.5 지도 예외 문장의 "별 반짝임·고리·궤도 애니메이션"에 "깊이별 이동, 종목 점 반짝임·떠다님(JMC-102, 사용자 피드백 2026-12-21)"을 더한다. `style-rules.test.js`의 `SPACE_MAP` 주석에도 같은 항목을 더한다

- [ ] **Step 3: 확인** — `cd frontend && npm test`·`npm run build` 통과

- [ ] **Step 4: 커밋** — 세기를 바꿨으면 `feat(frontend): 묶음 지도 움직임 세기 조정`, 명세서는 `docs: 묶음 지도 깊이별 이동과 종목 점 움직임을 명세서에 추가`
