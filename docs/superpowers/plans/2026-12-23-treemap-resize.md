# 트리맵 칸 끌기·금액 고치기·CSV 받기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 트리맵 칸의 변을 끌어 정수 주로 비율을 조절하고, 처음 구성의 금액만 고치고, 내 포트폴리오를 CSV로 받는다.

**Architecture:** 계산은 `portfolio.js`·`builder.js`의 순수 함수에 두고 `node --test`로 검사한다. 스토어가 돈의 규칙(현금이 차액을 받음)을 맡고, `HoldingsTreemap.vue`는 끌기를 수량으로 바꿔 넘기기만 한다.

**Tech Stack:** Vue 3, Pinia, `node --test`. 새 의존성 없음.

**Spec:** `docs/superpowers/specs/2026-12-23-treemap-resize-design.md`, `docs/spec.md` 5.3

## Global Constraints
- 화면 규칙은 `style-rules.test.js`(트리맵은 위치·폭·높이 500ms 이하), 문장은 `copy.js`에 둔다.
- 백엔드는 고치지 않는다. 명세서 5.3을 함께 고친다.

## Review Focus
1. 원화 현금이 없는 포트폴리오에서 칸을 줄인다 → 재계산 전에도 현금 칸이 생기고 총액이 그대로다 (Task 1·2)
2. 현금을 정확히 다 쓴다 → 0원 현금 행이 남아 저장이 막히지 않는다 (Task 1)
3. 소수 수량(미국 2.5주)을 끈다 → 정수로 바뀌고, 제자리로 돌리면 2.5주다 (Task 1)
4. 남은 주식 예산을 다 쓰고 더 끈다 → 현금 몫에서 멈추고 채권은 그대로다. 되돌리면 비율도 돌아온다 (Task 1)
5. 끌기를 놓은 뒤 수량 입력 창이 열리지 않는다 (Task 2, 브라우저)

### Task 1: 계산과 스토어
**Files:** `frontend/src/portfolio.js`, `frontend/src/builder.js`, `frontend/src/stores/{portfolio,builder}.js`와 각 `*.test.js`

**Produces:**
- `squarify(items, w, h, plan?: Map, id?)`: plan에 그 id의 줄 나눔이 있으면 그대로 쓰고, 없으면 적는다. `assetSlice(..., { plan })`
- `resizeQuantity({ sizeAt, size, target, from, max }): number`
- `resizePreview(items, budget, { key, price, from }, quantity): { items, budget }`
- `portfolioCsv(rows): string | null` (내보낼 행이 없으면 null)
- `stretchStock(ratios, minStock)`, `formatSeed(text)` (`builder.js`)
- `portfolio.resize(key, quantity, base)` / `builder.resize(key, quantity, baseRatios)`, `builder.resizeMax(item)`, `builder.setSeed(seedKrw): boolean`, `builder.notice`

- [ ] 구현하고 Review Focus 1~4를 포함한 테스트를 더한다
- [ ] `npm test` → `# fail 0`, 커밋

### Task 2: 화면
**Files:** `HoldingsTreemap.vue`, `BuilderStage.vue`, `SeedSetupBar.vue`, `PortfolioView.vue`, `copy.js`, `docs/spec.md`

- [ ] 칸 안쪽 네 변의 손잡이, 화살표, Esc, 수량·비중 말풍선
- [ ] 금액 고치기 칸, CSV 고르기 상자
- [ ] `npm test`·`npm run build`, 브라우저에서 두 화면의 끌기를 확인, 명세서 수정, 커밋
