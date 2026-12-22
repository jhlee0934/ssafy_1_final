# 묶음 지도 사분면·천구·성운 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 스타일 묶음을 사분면에 놓고, 지도를 오목한 천구 면으로 투영해 끌면 하늘이 돌게 하며, 결 있는 성운을 깐다.

**Architecture:** 배치는 `clusters.js clusterMap`의 맨 위 단계만 바꾼다. 투영·별·성운 계산은 새 `sky.js`(DOM 없음, `node --test`로 시험)에 두고, `ClusterZoomMap.vue`는 지금 `view {tx, ty, k}`를 그대로 쓰되 그리기 직전 좌표를 `lens.bend`로 휜다. 성운 조각 그림은 컴포넌트가 캔버스로 한 번 만든다.

**Tech Stack:** Vue 3 SFC, SVG, Canvas 2D, `node --test`

**Spec:** `docs/superpowers/specs/2026-12-22-cluster-map-sky-dome-design.md`

## Global Constraints

- 새 의존성·WebGL 금지. 보라·자주 금지(명세서 5.5). `gradient`·`blur(` 글자는 `ClusterZoomMap.vue`·`ClusterView.vue` 밖에서 쓰지 않는다(`style-rules.test.js`).
- 같은 트리면 같은 그림: 난수는 `seeded`·`seedUnit`만.
- 움직임 줄이기(`prefers-reduced-motion`)면 별·성운은 화면에 고정, 천구 투영은 유지.
- 주석은 이유만, 한글(CLAUDE.md).
- 테스트: 컨테이너 `docker compose -f infra/docker-compose.yml --profile service run --rm --no-deps frontend npm test` 또는 실행 중인 frontend 컨테이너에서 `npm test`.

## Review Focus

- 스타일이 3개·2개·없는 트리: 빈 칸이 생기거나 옛 배치로 돌아가도 지도가 깨지지 않는다 → Task 1 테스트.
- 끌어서 지도 끝 밖으로 멀리 가기: 시선이 지도 끝에서 멈추고 투영이 무한대로 튀지 않는다 → Task 2 `clampLook` 테스트.
- 아주 크게 확대(k = fitK × 40): 가운데 배율이 k와 같고 별이 다 사라지지 않는다 → Task 2·3 테스트.
- 패널을 접고 펼 때(inset 변화): 투영 가운데는 판 가운데라 점이 따라 흔들리지 않는다 → 브라우저 확인(Task 5).
- 휴대폰 폭·움직임 줄이기 → 브라우저 확인(Task 5).

---

### Task 1: 사분면 배치

**Files:** Modify `frontend/src/clusters.js`(`clusterMap`의 `top` 계산), Test `frontend/src/clusters.test.js`

**Interfaces:**
- Produces: `clusterMap(tree)` 결과는 그대로이되, 스타일이 2개 이상이면 `styles[i]`가 사분면 중심 `(sx·(r + QUAD_GAP), sy·(r + QUAD_GAP))`에 놓인다. 칸 번호 0 왼쪽 위(−,−), 1 오른쪽 위(+,−), 2 오른쪽 아래(+,+), 3 왼쪽 아래(−,+). 맞은편 쌍은 (0,2), (1,3).
- `export const QUAD_GAP = 4`

- [ ] **Step 1: 테스트** `clusterMap: 스타일 넷은 사분면에 하나씩, 축을 넘지 않는다` — 4스타일 트리에서 스타일마다 `Math.abs(s.x) >= s.r` 그리고 `Math.abs(s.y) >= s.r`, 네 스타일의 (부호 x, 부호 y)가 모두 다름, 가장 큰 스타일이 (−,−). `맞은편에는 가장 덜 비슷한 스타일` — A·B 상관 0.3, C·D 상관 0.3, 나머지 0이면 A와 B는 맞은편이 아님. `스타일 둘은 위쪽 두 칸`(A (−,−), B (+,−)). 기존 `groups children inside...`·`without styles` 테스트는 그대로 통과해야 한다.
- [ ] **Step 2: 실패 확인** `npm test` → 새 테스트 FAIL
- [ ] **Step 3: 구현** 스타일 그룹을 크기 내림차순으로 정렬하고, 칸 0~3에 넣는 순열(많아야 24개)마다 맞은편 쌍의 `between` 합을 비용으로 삼아 가장 작은 첫 순열을 쓴다(정렬 순서 그대로 0,1,2,3부터 훑어 같은 비용이면 먼저 나온 것). 스타일 그룹이 1개 이하면 지금 코드.
- [ ] **Step 4: 통과 확인** `npm test` → 모두 PASS
- [ ] **Step 5: 커밋** `feat(frontend): 묶음 지도 스타일 묶음을 사분면에 배치`

### Task 2: 천구 투영 계산

**Files:** Create `frontend/src/sky.js`, Test `frontend/src/sky.test.js`

**Interfaces (Produces):**
- `SKY_REACH = 55°`(라디안). `skyRadius(map) → R`: 가장 바깥 영역 끝 `max(hypot(x,y)+r)`이 `SKY_REACH`가 되는 R.
- `toSphere(p, R) → [x,y,z]`: 원점이 극(+z), 극에서 각 `ρ/R`, 방위 `atan2(y,x)`.
- `makeLens(view, center, R, F = view.k * R) → { bend(p) → {x, y, f}, dir(d) → {x, y, z, s} | null }`. 시선 지점 `t = ((center.x − tx)/k, (center.y − ty)/k)`, 화면 오른쪽·아래는 t에서 지도 +x·+y 방향(그람-슈미트). 입체 사영 `screen = center + 2F·(X, Y)/(1+Z)`. `bend`는 화면 자리를 지도 단위로 되돌린 `((sx − tx)/k, (sy − ty)/k)`와 그 자리 확대 배율 ÷ k인 `f`(x·y 방향 유한 차분의 기하 평균). `dir`은 구 위 방향을 화면에 놓고 `s = 2F/(1+Z)`(그 자리 px/라디안), `Z ≤ −0.2`면 null.
- `fitReach(reach, R) = 2R·tan(reach/(2R))`: 시선이 원점일 때 지도 거리 reach가 화면에서 차지하는 거리(배율 1 기준).
- `clampLook(view, center, limit) → {tx, ty}`: 시선 지점 |t| > limit이면 t를 limit 길이로 줄인 tx·ty.

- [ ] **Step 1: 테스트** — 시선 지점이 판 가운데(`bend(t)` ≈ t 그대로, f ≈ 1); 가운데 배율: 시선 근처 두 점 거리 × k가 화면 거리와 1% 안; 시선에서 먼 점(각 40°)의 f > 1.1; 시선이 원점이면 (a,0)과 (−a,0)이 좌우 대칭; `dir(toSphere(t))`가 판 가운데; 시선 반대편 방향은 null; `clampLook`이 limit 밖 시선을 limit으로 당기고 안쪽은 그대로; `skyRadius`가 가장 바깥 끝을 55°로; k = fitK×40에서도 가운데 배율 = k.
- [ ] **Step 2: 실패 확인** → FAIL(모듈 없음)
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** `feat(frontend): 묶음 지도 천구 투영 계산 추가`

### Task 3: 지도에 천구 투영·별·격자 입히기

**Files:** Modify `frontend/src/components/clusters/ClusterZoomMap.vue`, `frontend/src/clusters.js`(쓰지 않게 된 `skyStep`·`wrap` 삭제), `frontend/src/sky.js`, Tests `sky.test.js`·`clusters.test.js`

**Interfaces:**
- Consumes: Task 2 전부.
- Produces(sky.js): `skyStars(n = 1200) → [{ d:[x,y,z], r, o, tw }]` 구 위 균일(`z = 2u−1`), `starField`와 같은 크기·밝기·반짝임 규칙. `gridLines(R) → [[{x,y}…]…]` 지도 단위 폴리라인: 사분면 축 두 줄(±R·80°, 65점)과 극 둘레 위도 원 θ = 20°·40°·60°(97점).

- [ ] **Step 1: 테스트** `skyStars` 같은 n이면 같은 결과, 모두 단위 벡터, 다섯에 하나만 반짝임. `gridLines` 6줄, 위도 원의 점은 원점에서 R·θ.
- [ ] **Step 2: 실패 확인 → Step 3: 구현**
  - `lens = computed(() => makeLens(view, center, R))`. `lift`: `shiftBy`한 자리 `o`를 `bend` → `x, y, r·f`, `ox, oy`(휘기 전), `move = translate(x y) scale(f) translate(−c.x −c.y)`. regions·frames도 `bend`로 x·y·r.
  - 확대한 종목 점: `keepInside(shiftDot(...), {x: s.ox, y: s.oy}, …)` 뒤 `bend`로 자리, 반지름 × 묶음 f.
  - `fitK`: `reach`를 `fitReach(reach, R)`로 바꿔 계산.
  - 끌기·휠·두 손가락 뒤 `clampLook(view, center, maxReach)` 적용(`go`는 목적지가 지도 안이라 그대로).
  - 별: `skyStars()`를 별 렌즈 `makeLens(view, center, R, fitK·R·(k/fitK)^0.15)`의 `dir`로 투영, 판 밖·null은 뺀다. 움직임 줄이기면 별 렌즈 시선을 원점·배율 fitK에 고정.
  - 격자: `gridLines(R)`를 `bend`해 지도 그룹 맨 아래에 `MUTED` 0.12, 축은 점선.
  - `sky`·`neb` 쌓기, `holdSky`·`releaseSky`, `skyStep`·`wrap`과 그 테스트를 지운다.
- [ ] **Step 4: 통과 확인** `npm test`
- [ ] **Step 5: 커밋** `feat(frontend): 묶음 지도를 천구 면에 투영해 끌면 돌게 수정`

### Task 4: 성운

**Files:** Modify `sky.js`, `ClusterZoomMap.vue`, `frontend/src/styles.css`(`--map-neb-3` 회청색 먼지), Test `sky.test.js`

**Interfaces (Produces):**
- `cloudAlpha(size, seed, { dark = false }) → Uint8ClampedArray(size²)`: 5겹 값 잡음(fbm)을 둥근 감쇠(가장자리 0)에 곱한 0~255. `dark`면 가늘게 끊긴 줄(먼지 띠) 모양.
- `nebulaSpots(n = 14) → [{ d, size(라디안), sprite(0..3), opacity, turn(도) }]`: 대부분(80%)이 극에서 70° 안.
- 컴포넌트: 조각 4장(파랑·청록·회청 + 바탕색 먼지 띠, 256px)을 마운트 뒤 쉬는 틈에 캔버스 `putImageData` → `toDataURL`, 별 렌즈 `dir`로 `<image>` 자리·크기(`size × s`)·회전. 별 아래, 판 가장자리를 바탕색으로 덮는 방사형 비네트는 성운·별 위·지도 아래.

- [ ] **Step 1: 테스트** `cloudAlpha` 모서리 0, 가운데 쪽 평균 > 모서리, 같은 씨앗 같은 결과. `nebulaSpots` 고정·80% 이상 70° 안.
- [ ] **Step 2: 실패 확인 → Step 3: 구현 → Step 4: 통과 확인**
- [ ] **Step 5: 커밋** `feat(frontend): 묶음 지도 천구에 결 있는 성운 추가`

### Task 5: 브라우저 확인·값 맞춤·명세서

**Files:** Modify `docs/spec.md`(5.2 `/clusters` 줄: 사분면 배치, 천구 투영, 별·격자·성운, 배경 이동 문장 교체; 5.5 예외 목록), 값 조정은 해당 파일.

- [ ] **Step 1:** 서비스 띄우고 `/clusters` 첫 화면·끌기 회전·확대(3단)·묶음 고르기·'전체'·패널 접기·휴대폰 폭·움직임 줄이기 확인, 콘솔 오류 없음.
- [ ] **Step 2:** 끌기 중 프레임: 성능 탭 없이 `requestAnimationFrame` 간격을 재어 지금(develop)보다 눈에 띄게 느리지 않음.
- [ ] **Step 3:** 명세서 반영 후 커밋 `docs: 묶음 지도 사분면·천구·성운을 명세서에 반영`
