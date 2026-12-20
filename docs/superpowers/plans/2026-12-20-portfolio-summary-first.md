# 포트폴리오 화면 요약 우선 배치 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/portfolio`를 상태 줄(점검 항목 수·다음 점검·조정안 보기) → 주인공 숫자 → 자산 배분 → 조정안(결과부터) → 점검 항목 → 트리맵 → 접힌 '자세한 위험 분석' 순서로 바꾼다.

**Architecture:** 프론트(Vue 3 SFC)만 바꾼다. 화면 문구·계산은 `copy.js` 함수로 두고 `node --test`로 검사한다. 접기는 `<details>`·`<summary>`. 새 컴포넌트 둘(`StatusLine.vue`, `RiskDetails.vue`), 나머지는 기존 컴포넌트를 고친다.

**Tech Stack:** Vue 3 `<script setup>`, Pinia(`usePortfolioStore`, `useAuthStore`), Vite, `node:test`

**Spec:** `docs/superpowers/specs/2026-12-20-portfolio-summary-first-design.md`

## Global Constraints

- 매수·매도 신호와 판정 문구 금지. 상태 줄은 `점검 항목 n개` / `점검 항목 없음`처럼 사실만 쓴다(`CLAUDE.md`)
- 글자 크기는 `--fs-sm`·`--fs-md`·`--fs-lg`만, 그림자·그라데이션·보라·이모지 금지, 움직임 200ms 이하, `.vue`에 hex 색 금지(`style-rules.test.js`)
- 새 화면 문구에는 `BANNED_WORDS`·`MARKETING_WORDS`가 없어야 한다
- 백엔드·API·계산 로직은 바꾸지 않는다. 묶음 이름은 그대로 둔다
- 트리맵 끌어서 편집, 미저장 이탈 방지, `반영했어요 → 저장`, 서랍 열기 동작은 그대로
- 테스트: `docker run --rm -v "<repo>:/repo" -v /repo/frontend/node_modules -w /repo/frontend node:22-alpine sh -c "npm ci --silent >/dev/null 2>&1; npm test"` → `# fail 0`. 빌드는 같은 컨테이너에서 `npx vite build --outDir /tmp/dist` → `✓ built`

## Review Focus

- 점검 항목 0개: 상태 줄은 `점검 항목 없음`, 점검 항목 칸은 그리지 않는다(Task 1 테스트)
- 다음 점검일 없음(`auth.user.next_check_date` 비어 있음): 상태 줄에서 그 부분만 빠지고 구분점이 남지 않는다(Task 1 테스트)
- 조정안 손실이 늘거나 같음(`after ≥ before`): 차이를 `+`·`0`으로 정직하게 쓴다(Task 1 테스트)
- 조정안이 `nothing_to_do`이거나 `steps`가 빈 경우: 손실 한 줄과 '왜' 접힘이 없어도 깨지지 않는다(Task 4, 브라우저 확인)
- 시장 심리 전환 강조(`switched`)는 자산 배분 칸에 그대로 보인다: 심리 띠가 접힘으로 가도 전환 안내는 1차 화면에 남는다(Task 2)

---

### Task 1: 상태 줄·점검 항목·손실 변화 문구 함수

**Files:**
- Modify: `frontend/src/copy.js`
- Modify: `frontend/src/components/portfolio/WarningList.vue`
- Test: `frontend/src/copy.test.js`

**Interfaces:**
- Produces:
  - `checkItems(result, profileName) -> string[]`: 지금 `WarningList`의 `items` 계산을 그대로 옮긴 것(`warnings` → `warningText`, `assets.filter(trend_down)` → `trendDownText`)
  - `statusCountText(n: number) -> string`: `n > 0`이면 `점검 항목 ${n}개`, 0이면 `점검 항목 없음`
  - `statusLineParts(n, nextIso, months) -> string[]`: `[statusCountText(n), nextCheckLine(nextIso, months)]`, `nextIso`가 비면 첫 항목만
  - `lossChangeText(before: number, after: number) -> string`: `월간 예상 최대 손실 ${formatKrwKo(before)} → ${formatKrwKo(after)} (${부호}${formatKrwKo(|after-before|)})`. 부호는 줄면 `−`, 늘면 `+`, 같으면 괄호 안이 `변화 없음`

- [ ] **Step 1: 실패하는 테스트 작성** (`copy.test.js`에 `test('주 화면 상태 줄과 조정안 손실 변화', …)`)

```js
assert.equal(statusCountText(4), '점검 항목 4개')
assert.equal(statusCountText(0), '점검 항목 없음')
assert.deepEqual(statusLineParts(0, null, 6), ['점검 항목 없음'])
assert.equal(statusLineParts(2, '2027-06-15', 6)[1], nextCheckLine('2027-06-15', 6))
assert.match(lossChangeText(8081430, 6700000), /→ .*\(−/)
assert.match(lossChangeText(100, 200), /\(\+/)
assert.match(lossChangeText(100, 100), /변화 없음/)
const result = { warnings: [], assets: [{ trend_down: true, name: '삼성전자', market: 'kr', symbol: '005930' }] }
assert.equal(checkItems(result, '중립형').length, 1)
// 새 문구에 금지어 없음
for (const w of [...BANNED_WORDS, ...MARKETING_WORDS]) assert.ok(![statusCountText(3), lossChangeText(1, 2)].join(' ').includes(w), w)
```

- [ ] **Step 2: 실패 확인** — 테스트 명령 → 이 테스트가 `not ok`(함수 없음)
- [ ] **Step 3: 네 함수를 `copy.js`의 `nextCheckLine` 아래에 구현.** `checkItems`의 `trendDownText` 인자 모양은 기존 `WarningList`를 따른다
- [ ] **Step 4: `WarningList.vue`의 `items`를 `checkItems(props.result, props.profileName)`로 바꾸고, `<h2>`에 `id="warnings-title"`이 있는지 확인(상태 줄이 이 id로 이동한다)**
- [ ] **Step 5: 테스트 통과 확인** → `# fail 0`
- [ ] **Step 6: 커밋** `feat(frontend): 주 화면 상태 줄·조정안 손실 변화 문구 추가`

### Task 2: 상태 줄 컴포넌트와 자산 배분 칸 정리

**Files:**
- Create: `frontend/src/components/portfolio/StatusLine.vue`
- Modify: `frontend/src/components/portfolio/AllocationCheck.vue`
- Modify: `frontend/src/components/Term.vue`

**Interfaces:**
- Consumes: `checkItems`, `statusLineParts` (Task 1)
- Produces: `<StatusLine :result :profile-name />` — 한 줄: 왼쪽 `statusLineParts(...)`를 ` · `로 이은 글(첫 항목은 `n > 0`일 때 `#warnings-title`로 가는 링크), 오른쪽 `조정안 보기` 주 버튼. 버튼 동작은 `AllocationCheck`의 `openProposal`(조정안 계산 → `#proposal-title`로 스크롤)을 옮긴 것, 비활성 조건(`store.proposing || store.evaluating`)과 `계산 중` 글도 그대로
- Produces: `Term`에 선택 prop `text: String` — 있으면 용어집 대신 이 글을 풀이로 보인다(`k`는 선택이 된다)

- [ ] **Step 1: `Term.vue`에 `text` prop 추가.** `entry = text ? { desc: text } : GLOSSARY[k]`. 기존 사용처는 그대로 동작
- [ ] **Step 2: `StatusLine.vue` 작성.** 넓은 화면은 한 줄(양 끝 정렬), 48rem 아래는 글 아래 버튼. 머리 아래 구분선 스타일은 `SummaryBand`와 같은 토큰
- [ ] **Step 3: `AllocationCheck.vue`에서 `조정안 보기` 버튼·`next`·`openProposal`을 지운다.** 막대 아래 `allocBasisText` 문장을 지우고, 머리의 `기준 대비 현재`에서 `기준`을 `<Term :text="allocBasisText(alloc)">기준</Term>`으로 감싼다. `switched` 안내는 그대로 둔다. 쓰지 않게 된 import를 지운다
- [ ] **Step 4: 테스트·빌드** → `# fail 0`, `✓ built`
- [ ] **Step 5: 커밋** `feat(frontend): 주 화면 상태 줄을 맨 위에 두고 자산 배분 설명을 풀이로 옮김 추가`

### Task 3: 요약 칸 줄이기, 자세한 위험 분석 접힘, 화면 순서

**Files:**
- Create: `frontend/src/components/portfolio/RiskDetails.vue`
- Modify: `frontend/src/components/portfolio/SummaryBand.vue`
- Modify: `frontend/src/views/PortfolioView.vue`

**Interfaces:**
- Consumes: `<StatusLine>` (Task 2)
- Produces: `<RiskDetails :result :saved />` — `SummaryBand`에서 옮긴 '한 달 뒤 평가액 범위'와 '실효 종목 수 · 분산 효과' 두 지표 줄과 기준일·계산 방법 줄(옮긴 계산: `range`, `enDiff`, `divDiff`, `method`, `asOf`)

- [ ] **Step 1: `RiskDetails.vue` 작성** — 위 두 지표의 마크업·스타일을 `SummaryBand`에서 그대로 옮긴다
- [ ] **Step 2: `SummaryBand.vue`에서 그 둘과 기준일 줄을 지운다.** 주인공 숫자와 예상 변동성 줄만 남긴다. 주석(명세서 5.3의 3번)을 새 배치에 맞게 고친다
- [ ] **Step 3: `PortfolioView.vue`의 `.board` 순서를 바꾼다**: `StatusLine` → `SummaryBand` → `AllocationCheck` → `ProposalPanel` → `WarningList` → `HoldingsTreemap` → `<details class="more">`(`<summary>자세한 위험 분석</summary>` 안에 `RiskDetails`, `SentimentStrip`, `ClusterAllocation`). 트리맵은 이제 한 칸 폭(`.maps` 2열 격자 제거)
- [ ] **Step 4: 테스트·빌드** → `# fail 0`, `✓ built`
- [ ] **Step 5: 커밋** `feat(frontend): 주 화면 보조 지표를 자세한 위험 분석으로 접기 추가`

### Task 4: 조정안을 결과부터

**Files:**
- Modify: `frontend/src/components/portfolio/ProposalPanel.vue`

**Interfaces:**
- Consumes: `lossChangeText` (Task 1)

- [ ] **Step 1: 순서를 바꾼다** (`p.nothing_to_do` 분기는 그대로):
  1. `p.steps.length`면 `<p class="loss-change">{{ lossChangeText(p.before.monthly_loss_krw, p.after.monthly_loss_krw) }}</p>` — 지금의 손실 막대 블록(`lossRows`)을 대신한다. `lossRows`는 지운다
  2. 덜기·채우기 영수증(`.receipt`)
  3. `note`(있을 때)
  4. 위험 종목(`.risky`)과 `반영했어요`(`.apply`)
  5. `<details class="why">`(`<summary>왜 이렇게 제안했나요?</summary>`) 안에 주식·채권·현금 비율 블록, `steps`, `remaining`, `clusterLeft` 안내, 전후 비교(`compare`). 안에 들어갈 것이 하나도 없으면 `details`를 그리지 않는다
- [ ] **Step 2: 테스트·빌드** → `# fail 0`, `✓ built`
- [ ] **Step 3: 커밋** `feat(frontend): 조정안을 손실 변화와 거래 목록부터 보이게 수정`

### Task 5: 트리맵 설명 접기, 명세, 브라우저 확인

**Files:**
- Modify: `frontend/src/components/portfolio/HoldingsTreemap.vue`
- Modify: `docs/spec.md` (5.3 배치 줄, 0.5번 비율 점검, 3번 요약, 7번 조정안)

- [ ] **Step 1: 트리맵 아래 설명**: `HOLDINGS_MAP_NOTE[basis]`와 `TREEMAP_HIDDEN`(있을 때)만 본문에 두고, `TREEMAP_GROUPING.note`(묶어 보기일 때)와 `TREEMAP_DRAG_NOTE`는 `<details><summary>조작 방법</summary>…</details>` 안으로
- [ ] **Step 2: 명세 5.3을 새 배치로 고친다** — 배치 줄, 상태 줄(새 항목), 3번 요약(지표 줄 둘은 '자세한 위험 분석'으로), 0.5번(기준 출처는 '기준' 풀이로, 버튼·다음 점검은 상태 줄로), 7번 조정안 순서, 5번 점검 항목 위치. 근거로 설계 문서 경로를 적는다
- [ ] **Step 3: 테스트·빌드** → `# fail 0`, `✓ built`
- [ ] **Step 4: 브라우저 확인**(`localhost:5173/portfolio`, 로그인): 상태 줄 글·링크·버튼, 조정안 열기 → 손실 한 줄 → 영수증 → '왜' 접힘 펼치기, 점검 항목이 트리맵 위, '자세한 위험 분석' 펼치기, 트리맵 끌어서 편집 1회 후 되돌리기, 밝게·어둡게, 폭 390px에서 가로 넘침 없음(`document.documentElement.scrollWidth ≤ innerWidth`)
- [ ] **Step 5: 커밋** `feat(frontend): 트리맵 조작 설명 접기와 명세 5.3 배치 수정`
