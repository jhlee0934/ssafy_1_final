# 리뷰 문답 '전체 보고 먼저'·1줄 요약 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `self-review`·`peer-review` 문답의 첫 메시지를 작업 전체 보고로 바꾼다. 작성자·리뷰어 요약은 3줄에서 1줄로 바꾸고, 요약과 보고의 줄 수 규칙을 없앤다.

**Architecture:** 코드 변경은 없다. 스킬 4개(`.claude/skills/*/SKILL.md`)와 흐름 문서 4개의 문장을 고친다. 마지막에 grep으로 남은 '3줄'·'5줄'이 없는지 확인한다.

**Tech Stack:** Markdown

**Spec:** `docs/superpowers/specs/2026-12-01-review-report-first-design.md`

## Global Constraints

- 새 줄 수 상한을 만들지 않는다. 예: "보고는 20줄 이내" 같은 문장은 쓰지 않는다.
- 1줄 요약은 사람이 쓴다. 에이전트는 대신 쓰지 않고, 예시 문장을 주지 않는다. 사실과 다른 곳(수치, 파일, 동작)만 짚고, 길이나 형식은 지적하지 않는다.
- 흐름 순서, 빠르게·재리뷰·수정 모드의 구조, 절 번호는 그대로 둔다.
- 커밋 형식은 `chore(docs): <한글 요약>`이고, 요약은 "~수정"·"~추가"로 끝내며 마침표를 찍지 않는다. 본문 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`를 붙인다.
- 옛 설계 문서(`2026-11-20-review-workflow-design.md`)와 계획서(`plans/2026-11-20-review-workflow.md`)는 역사 기록이다. 본문을 고치지 않는다.

## Review Focus

1. **스킬 안에서 어긋나는 문장이 남는 경우.** `peer-review`에서 4절 5번을 없애면, 빠르게 모드 문단에 "발견 목록 전체를 보여 주고"가 남아 4절 1번과 겹칠 수 있다. 확인: Task 2 Step 3의 읽기 점검.
2. **`{DESCRIPTION}`에 1줄 요약이 들어가 자동 리뷰 입력이 빈약해지는 경우.** 이 경우는 설계에서 받아들였다. 4절 2번 문구만 '1줄 요약'으로 바꾼다.
3. **MR 설명 틀과 `notion-task-finish`의 '작성자 요약' 복사 규칙이 서로 다른 형식을 가리키는 경우.** 확인: Task 3 Step 6의 grep.
4. **`FOR_HUMAN.md`의 표에 '3줄'이 남아 사람이 옛 규칙대로 쓰는 경우.** 확인: Task 3 Step 6의 grep.
5. **줄 수를 지적하는 습관이 다른 표현으로 남는 경우.** 예: "세 문장으로", "짧게 줄여 달라". 확인: Task 3 Step 6에서 `세 문장|세 줄|줄로 써`도 grep한다.

---

### Task 1: 설계 문서 커밋

**Files:**
- Add: `docs/superpowers/specs/2026-12-01-review-report-first-design.md`
- Add: `docs/superpowers/plans/2026-12-01-review-report-first.md`
- Modify: `docs/superpowers/specs/2026-11-20-review-workflow-design.md` (맨 위 제목 바로 아래 한 줄)

- [ ] **Step 1:** 옛 설계 문서의 제목 다음 줄에 아래 문장을 넣는다.
  `> 2026-12-01: 5절 ④·⑥의 문답 첫 메시지와 3줄 요약은 [2026-12-01-review-report-first-design.md](2026-12-01-review-report-first-design.md)로 바뀌었다.`
- [ ] **Step 2: 커밋**

```bash
git add docs/superpowers/specs/2026-12-01-review-report-first-design.md docs/superpowers/plans/2026-12-01-review-report-first.md docs/superpowers/specs/2026-11-20-review-workflow-design.md
git commit -m "chore(docs): 리뷰 문답 전체 보고·1줄 요약 설계 추가"
```

### Task 2: `self-review`·`peer-review` 스킬

**Files:**
- Modify: `.claude/skills/self-review/SKILL.md`
- Modify: `.claude/skills/peer-review/SKILL.md`

**Interfaces:**
- Produces: 요약을 부르는 이름은 **'1줄 요약'**(작성자 1줄 요약, 리뷰어 1줄 요약)이다. 첫 보고를 부르는 이름은 **'첫 보고'**다. Task 3도 같은 이름을 쓴다.

- [ ] **Step 1: `self-review` 수정**
  - description과 '지키는 것'에서 `3줄 요약`을 `1줄 요약`으로 바꾼다. '지키는 것'에는 "길이·형식은 지적하지 않는다"를 덧붙인다.
  - 2절 첫 문단의 "아는 것을 한꺼번에 쏟지 않는다."를 "먼저 전체 그림을 주고, 세부는 사용자가 물어서 채운다."로 바꾼다.
  - 2절 1번을 아래로 바꾼다.
    > 1. **첫 보고**로 작업 전체를 한 번 설명한다: 무슨 작업인지(목적, 카드 목표·계획서의 어디인지), 어떻게 구성됐는지(데이터·호출이 흐르는 길, 바뀐 파일마다 맡은 역할), 주요 결정과 이유(세션 로그, 사용자가 고르지 않았는데 에이전트가 정한 것), 실행 확인 결과. 줄 수는 정하지 않는다. diff를 파일별로 나열하지 않고 큰 그림 위주로 쓴다.
  - 3절 제목과 2번을 1줄 요약으로 바꾼다: "사용자에게 이 작업을 자기 말로 한 줄로 써 달라고 한다. 길어지거나 몇 문장이 되어도 그대로 받는다. …"
  - 4절 2번의 `{DESCRIPTION}`은 '작성자 1줄 요약'으로 바꾼다.
  - 5절 MR 틀의 `1. … 2. … 3. …`은 `<작성자 1줄 요약>` 한 줄로 바꾼다.
  - 6절 5번의 '3줄 요약(3절)'은 '1줄 요약(3절)'으로 바꾼다.
- [ ] **Step 2: `peer-review` 수정**
  - '지키는 것'과 2절 재료의 `3줄 요약`을 `1줄 요약`으로 바꾼다.
  - 4절 첫 문단을 "먼저 전체 그림을 주고, 세부는 리뷰어가 물어서 채운다."로 바꾼다.
  - 4절 1번을 아래로 바꾼다.
    > 1. **첫 보고**로 작업 전체를 한 번 설명한다: 무슨 작업인지(목적, 명세서·계획서의 어디인지), 어떻게 구성됐는지(데이터·호출이 흐르는 길, 바뀐 파일마다 맡은 역할), 주요 결정과 이유(세션 로그), 실행 결과, 그리고 3절의 발견 목록 전체를 `등급 · 파일:줄 · 한 줄 제목`으로 넣는다. 근거와 자세한 설명은 문답에서 한다. 줄 수는 정하지 않는다. diff를 파일별로 나열하지 않는다.
  - 4절 2번 후보의 '발견 목록(특히 `필수` 후보)'은 '근거를 볼 발견(특히 `필수` 후보)'으로, '작성자 3줄 요약'은 '작성자 1줄 요약'으로 바꾼다.
  - 4절 5번에서 "리뷰어가 그만하자고 하면 … 장치다." 부분을 지운다. 이 단계는 "한 번 답할 때마다 다음 질문 후보를 다시 띄운다."만 남긴다.
  - 빠르게 모드 문단은 "1번 첫 보고 뒤 바로 5절로 간다."로 바꾼다.
  - 3절 제목의 "(결과는 아직 보여 주지 않는다)"는 "(결과는 4절 첫 보고에서 보여 준다)"로 바꾼다.
  - 5절 제목과 본문을 1줄 요약으로 바꾼다. `리뷰:` 줄 형식은 `리뷰어 <이름> (리뷰한 커밋 <head_sha 앞 7자>): <요약>`이다.
  - 8절 5번의 '3줄 요약'은 '1줄 요약'으로 바꾼다.
- [ ] **Step 3: 확인**
  두 파일을 처음부터 끝까지 읽는다. 지운 4절 5번이나 '보여 주지 않는다'를 가리키는 문장이 남았는지 본다. 이어서 아래를 돌린다.
  Run: `grep -nE "3줄|5줄|세 줄|한꺼번에 쏟" .claude/skills/self-review/SKILL.md .claude/skills/peer-review/SKILL.md`
  Expected: 출력 없음
- [ ] **Step 4: 커밋**

```bash
git add .claude/skills/self-review/SKILL.md .claude/skills/peer-review/SKILL.md
git commit -m "chore(docs): 리뷰 문답을 전체 보고 먼저로, 요약을 1줄로 수정"
```

### Task 3: 나머지 스킬과 흐름 문서

**Files:**
- Modify: `.claude/skills/notion-task-finish/SKILL.md:39,52`
- Modify: `.claude/skills/notion-task-link/SKILL.md:25`
- Modify: `.claude/notion.md:18,20,77,78`
- Modify: `CLAUDE.md:72`
- Modify: `FOR_HUMAN.md:30,34,83,92,93,110,124,137,138`

**Interfaces:**
- Consumes: Task 2의 이름 '1줄 요약'과 '첫 보고'

- [ ] **Step 1: `notion-task-finish` 수정**
  - 39줄: `작성자 요약:`(MR 설명의 작성자 1줄 요약 그대로)
  - 52줄: '리뷰어 3줄 요약'을 '리뷰어 1줄 요약'으로 바꾼다.
- [ ] **Step 2: `notion-task-link` 수정**
  25줄의 "3줄 이내로 요약해"를 "짧게 요약해"로 바꾼다.
- [ ] **Step 3: `.claude/notion.md` 수정**
  - 18·20줄 표: '3줄 요약'을 '1줄 요약'으로 바꾼다.
  - 77줄: `작성자 요약:` 작성자가 자기 말로 쓴 1줄 요약
  - 78줄: `리뷰:` 리뷰어, 리뷰어가 자기 말로 쓴 1줄 요약, 리뷰에서 바뀐 점
- [ ] **Step 4: `CLAUDE.md`와 `FOR_HUMAN.md` 수정**
  - `CLAUDE.md` 72줄: `self-review`(1줄 요약 포함)
  - `FOR_HUMAN.md`: 줄마다 '3줄 요약'을 '1줄 요약'으로 바꾼다. 30·34·137·138줄의 흐름 설명에서 '문답'을 '전체 보고 → 문답'으로 바꾼다. 83·92줄 '내가 할 일'의 "질문 후보를 골라"는 "전체 보고를 읽고 질문 후보를 골라"로 바꾼다.
- [ ] **Step 5:** `FOR_HUMAN.md`의 해당 표 근처를 읽는다. 바꾼 문장이 표 칸 안에서 자연스러운지 본다.
- [ ] **Step 6: 확인**
  Run: `grep -rnE "3줄|5줄|세 줄|세 문장|줄로 써" CLAUDE.md FOR_HUMAN.md .claude/`
  Expected: 출력 없음. 옛 설계 문서와 계획서는 확인 대상에서 뺀다.
- [ ] **Step 7: 커밋**

```bash
git add .claude/skills/notion-task-finish/SKILL.md .claude/skills/notion-task-link/SKILL.md .claude/notion.md CLAUDE.md FOR_HUMAN.md
git commit -m "chore(docs): 흐름 문서의 3줄 요약을 1줄 요약으로 수정"
```
