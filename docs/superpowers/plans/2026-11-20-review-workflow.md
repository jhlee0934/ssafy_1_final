# 작업 흐름 재설계 (백로그 · 작성자 점검 · 문답 리뷰) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 리뷰를 리뷰어 쪽 에이전트가 커밋을 직접 점검하고 문답으로 맥락을 넘기는 방식으로 바꾸고, MR 전에 작성자 문답·3줄 요약·자동 리뷰를 거치게 한다. 할 일은 명세서 6장 단계별 백로그로 보드에 모은다.

**Architecture:** 새 스킬 두 개를 만든다. 작성자용 `self-review`와 리뷰어용 `peer-review`다. 둘 다 GitLab MR 댓글을 읽고 쓸 때 표준 라이브러리 수준의 도우미 `.claude/scripts/gitlab_mr.py`(HTTP는 이미 설치된 `requests`)를 부른다. 기존 노션 스킬 세 개는 새 흐름에 맞게 고치고, `notion-review-digest`는 지운다. 노션 보드에는 '단계' 속성을 더하고 백로그를 채운다.

**Tech Stack:** Python 3(`.venv`), `requests`, `unittest`(호스트 `.venv`에 pytest가 없다), GitLab REST API v4, 노션 MCP, Claude Code 스킬(SKILL.md)

**Spec:** `docs/superpowers/specs/2026-11-20-review-workflow-design.md` (이하 '설계'). 스킬 본문은 설계 5절을 그대로 옮기지 않는다. 각 태스크가 가리키는 절의 규칙을 스킬 지시문으로 쓴다.

**범위:** `chore` 작업이라 카드가 없다. 브랜치 `chore/docs-review-workflow` 하나, MR 하나로 올린다.

## Global Constraints

- 토큰·키 값을 출력하지 않는다. 오류 메시지에도 넣지 않는다. `.env`는 커밋하지 않는다.
- GitLab 댓글·답글·resolve는 사람에게 목록을 보여 주고 확인받은 뒤에만 보낸다. 승인과 병합은 사람이 GitLab 화면에서 한다. 스킬과 도우미에 승인·병합 기능을 넣지 않는다.
- 리뷰어는 상대 브랜치를 `git switch --detach origin/<브랜치>`로만 체크아웃한다. 상대 브랜치에 커밋하지 않는다.
- `peer-review`는 카드의 완료 조건 체크박스를 읽지 않는다.
- 3줄 요약은 사람이 쓴다. 에이전트는 사실 오류만 짚는다.
- 리뷰 지적 등급은 `필수`·`권장`·`참고`이고, `필수`가 있을 때만 카드를 되돌린다.
- 노션 ID·카드 본문 틀·세션 로그 규칙은 `.claude/notion.md`에만 둔다. 스킬 파일에 베끼지 않는다.
- 커밋은 `<타입>(<영역>): <한글 요약>`이다. 문서만 바꾸는 커밋은 `docs`, 스킬은 `chore(docs)`, 도우미와 `.env.example`은 `chore`(영역 생략)로 쓴다. 커밋 전에 사용자 허락을 받는다.
- `CLAUDE.md` 규칙상 TDD 스킬은 쓰지 않는다. 도우미의 테스트는 구현과 같은 태스크에서 쓰고 돌린다.
- 도우미 실행: `.venv/Scripts/python .claude/scripts/gitlab_mr.py …`. 아래에서는 `gl`로 줄여 쓴다.

## 태스크 순서

| 순서 | 태스크 | 이유 |
|---|---|---|
| 1 | Task 0 커밋 | |
| 2 | Task 1 GitLab 도우미 | Task 2·3·4가 CLI를 부른다 |
| 3 | Task 4 노션 스킬과 `notion.md` | Task 2·3이 카드 본문 칸과 리뷰 요약 DB 쓰임을 여기서 가져온다 |
| 4 | Task 2 `peer-review` | |
| 5 | Task 3 `self-review` | |
| 6 | Task 5 노션 작업 공간 | Task 4의 '단계' 선택지가 필요하다 |
| 7 | Task 6 `CLAUDE.md`·`FOR_HUMAN.md` | 스킬 이름이 모두 정해진 뒤 |
| 8 | Task 7 시험 운영과 MR | |

## Review Focus

1. **토큰이 없거나 틀림**: `.env`에 `GITLAB_TOKEN`이 비었거나 401이 돌아오면 무엇을 해야 하는지 한 줄로 알리고 끝난다. 토큰 값과 traceback은 출력하지 않는다 → Task 1 `test_missing_token`, `test_http_error_hides_token`.
2. **브랜치에 MR이 없음**: 이름이 틀렸거나 아직 MR을 만들지 않은 경우다. `find`가 `null`을 출력하고 종료 코드 1로 끝나며, 스킬은 "MR을 찾지 못함"을 알리고 멈춘다 → Task 1 `test_find_mr_none`.
3. **한글·여러 줄 댓글과 Windows 콘솔**: 본문은 UTF-8 파일로 넘기고, 출력은 UTF-8 JSON이다. 깨지지 않아야 한다 → Task 1 `test_cli_body_file_utf8`.
4. **댓글이 20개를 넘는 MR**: GitLab 기본 페이지 크기 때문에 뒤쪽 스레드가 빠지면 안 된다 → Task 1 `test_threads_pagination`.
5. **diff에 없는 줄에 단 줄 댓글**: GitLab이 400을 돌려주면 도우미는 오류를 그대로 알린다. 스킬은 그 지적을 일반 댓글(본문에 `파일:줄`)로 다시 단다 → Task 1 `test_http_error_hides_token`(오류 형식), Task 2 스킬 지시문.

## File Structure

| 파일 | 맡는 일 | 태스크 |
|---|---|---|
| `.claude/scripts/gitlab_mr.py` | GitLab MR 찾기·스레드 읽기·댓글·답글·resolve CLI | 1 |
| `.claude/scripts/tests/test_gitlab_mr.py` | 도우미 테스트(가짜 세션) | 1 |
| `.claude/skills/peer-review/SKILL.md` | 리뷰어 스킬(설계 5절 ⑥·⑧) | 2 |
| `.claude/skills/notion-review-digest/` | 삭제 | 2 |
| `.claude/skills/self-review/SKILL.md` | 작성자 스킬(설계 5절 ④·⑦) | 3 |
| `.claude/skills/notion-task-new/SKILL.md` | 백로그 모드, 계획 크기 판단 | 4 |
| `.claude/skills/notion-task-link/SKILL.md` | 백로그 카드 이어받기 | 4 |
| `.claude/skills/notion-task-finish/SKILL.md` | 리뷰·되돌림·완료 절 수정 | 4 |
| `.claude/notion.md` | 시점 표, '단계', 카드 본문 틀, 리뷰 요약 DB 쓰임 | 4 |
| 노션 작업 보드·리뷰 요약·카드 틀 페이지 | '단계' 속성과 뷰, 요약 본문 비우기, 틀 사본 갱신, 백로그 | 5 |
| `CLAUDE.md`, `FOR_HUMAN.md` | 스킬 규칙과 사람용 안내 | 6 |

---

### Task 0: 설계 문서와 `.env.example` 커밋

**Files:**
- Add: `docs/superpowers/specs/2026-11-20-review-workflow-design.md`, `docs/superpowers/plans/2026-11-20-review-workflow.md`
- Modify: `.env.example` (GitLab 항목, 이미 반영됨), `FOR_HUMAN.md` 1절 (상황별 스킬 안내, 이미 반영됨)

- [ ] **Step 1: 커밋 두 개**

```bash
git add docs/superpowers/specs/2026-11-20-review-workflow-design.md docs/superpowers/plans/2026-11-20-review-workflow.md
git commit -m "docs: 작업 흐름 재설계 설계서와 구현 계획 추가"
git add .env.example
git commit -m "chore: env 예시에 GitLab 토큰 항목 추가"
git add FOR_HUMAN.md
git commit -m "docs: FOR_HUMAN에 상황별 스킬 안내 추가"
```

---

### Task 1: GitLab MR 도우미

**Files:**
- Create: `.claude/scripts/gitlab_mr.py`
- Test: `.claude/scripts/tests/test_gitlab_mr.py`

**Interfaces:**
- Produces (Task 2·3이 부르는 CLI). 출력은 모두 stdout UTF-8 JSON이다.

| 명령 | 출력 | 실패 |
|---|---|---|
| `gl find <branch>` | `{"iid", "title", "state", "web_url", "source_branch", "description", "diff_refs": {"base_sha", "start_sha", "head_sha"}}`. 열린 MR이 우선이고, 없으면 가장 최근 MR | 없으면 `null`, 종료 1 |
| `gl threads <iid> [--open]` | `[{"id", "resolved", "notes": [{"id", "author", "body", "created_at", "path", "line"}]}]`. system 노트는 뺀다. `--open`은 resolvable이면서 아직 resolve되지 않은 것만 | |
| `gl comment <iid> --body-file F [--path P --line N [--old]]` | `{"discussion_id", "note_id"}`. `--path`가 있으면 줄 댓글 | |
| `gl reply <iid> <discussion_id> --body-file F` | `{"note_id"}` | |
| `gl resolve <iid> <discussion_id>` | `{"id", "resolved": true}` | |
| `gl describe <iid> --body-file F` | `{"iid", "web_url"}`. MR 설명을 바꾼다(최종 리뷰에서 추가) | |
| `gl whoami` | `{"username", "name"}`. 스레드 작성자를 구분하는 데 쓴다(최종 리뷰에서 추가). `find` 출력에도 `author`를 더했다 | |

- 공통 실패 규칙: 설정 오류는 stderr 한 줄, 종료 2. HTTP 오류는 stderr 한 줄(`METHOD /경로 → 상태: 메시지`), 종료 1.
- `--body-file -`이면 stdin에서 읽는다.

- [ ] **Step 1: `gitlab_mr.py` 구현**
  - `load_config(root: Path, environ: Mapping[str, str]) -> Config`
    - `Config`는 `url`, `project`, `token`을 가진 frozen dataclass다.
    - `root/.env`를 `KEY=VALUE` 줄 단위로 읽는다. `#` 주석과 빈 줄은 건너뛰고, 값 양끝의 따옴표는 뗀다. 같은 키가 `environ`에 있으면 그 값이 이긴다.
    - `GITLAB_URL`이 없으면 기본값 `https://lab.ssafy.com`, `GITLAB_PROJECT`가 없으면 `s16/b05/pjt/999_final/final_kangjihwan_leejeonghun`을 쓴다. `.env.example` 반영 전에 받은 `.env`를 깨지 않기 위해서다.
    - 토큰이 비면 `ConfigError("GITLAB_TOKEN이 비어 있다. FOR_HUMAN.md 7절대로 개인 토큰(범위 api)을 만들어 .env에 넣는다")`를 낸다.
  - `class GitLab(cfg: Config, session: requests.Session | None = None)`
    - 기본 경로는 `f"{url}/api/v4/projects/{quote(project, safe='')}"`, 헤더는 `PRIVATE-TOKEN`이다.
    - 메서드: `find_mr(branch) -> dict | None`, `threads(iid, only_open=False) -> list[dict]`, `comment(iid, body, path=None, line=None, old=False) -> dict`, `reply(iid, discussion_id, body) -> dict`, `resolve(iid, discussion_id) -> dict`.
    - 목록 요청은 `per_page=100`으로 보내고, 응답 헤더 `X-Next-Page`가 빌 때까지 따라간다.
    - 줄 댓글은 `find_mr`가 아니라 `GET merge_requests/:iid`의 `diff_refs`로 `position`을 만든다: `position_type=text`, SHA 세 개, `new_path`·`old_path=path`, `new_line` 또는 `--old`면 `old_line`. 요청은 `POST merge_requests/:iid/discussions`(json)이다.
    - 일반 댓글도 같은 discussions 엔드포인트로 보낸다. resolve할 수 있는 스레드가 되어야 하기 때문이다. 답글은 `POST discussions/:id/notes`, resolve는 `PUT discussions/:id?resolved=true`다.
    - HTTP 4xx·5xx는 `GitLabError`로 바꾼다. 메시지에는 메서드, 기본 경로 뒤 경로, 상태, 응답 JSON의 `message`/`error`만 넣는다.
  - `main(argv: list[str] | None = None) -> int`: argparse. 시작할 때 `sys.stdout.reconfigure(encoding="utf-8")`, 출력은 `json.dumps(..., ensure_ascii=False, indent=2)`다.

- [ ] **Step 2: 테스트 작성** (`unittest`, 가짜 세션은 호출 기록 리스트와 미리 넣은 응답 큐를 가진 작은 클래스)
  - `test_load_config_env_file_and_override`: `.env`에 `GITLAB_TOKEN=a`, `environ={"GITLAB_TOKEN": "b"}` → `token == "b"`. URL·프로젝트가 없으면 기본값.
  - `test_missing_token`: 토큰이 빈 `.env` → `ConfigError`. `main([...])`은 2를 돌려주고 stderr에 `GITLAB_TOKEN`이 들어간다.
  - `test_project_path_encoded`: `find_mr("feature/x")`의 요청 URL이 `/api/v4/projects/s16%2Fb05%2Fpjt%2F999_final%2Ffinal_kangjihwan_leejeonghun/merge_requests`로 시작하고, `source_branch=feature/x`.
  - `test_find_mr_none`: 빈 목록 → `None`, `main(["find", "x"])` → 1, stdout `null`.
  - `test_threads_pagination`: 첫 응답 헤더 `X-Next-Page: 2`, 둘째 빈 헤더 → 두 페이지 스레드가 합쳐지고 요청이 두 번 간다.
  - `test_threads_drop_system_and_open_filter`: system 노트만 있는 스레드는 빠진다. `only_open=True`면 resolved 스레드도 빠진다.
  - `test_comment_line_position`: `diff_refs={"base_sha":"b","start_sha":"s","head_sha":"h"}` → 보낸 json의 `position == {"position_type":"text","base_sha":"b","start_sha":"s","head_sha":"h","new_path":"a.py","old_path":"a.py","new_line":3}`.
  - `test_http_error_hides_token`: 토큰 `"secret-xyz"`, 응답 400 `{"message":"line_code invalid"}` → `GitLabError` 메시지에 `400`과 `line_code invalid`가 있고 `secret-xyz`가 없다.
  - `test_cli_body_file_utf8`: 임시 파일에 `"필수: 첫 줄\n둘째 줄"`(UTF-8) → 보낸 json의 `body`가 그대로다.

- [ ] **Step 3: 테스트 실행**

Run: `.venv/Scripts/python -m unittest discover -s .claude/scripts/tests -v`
Expected: 9개 OK

- [ ] **Step 4: 실제 읽기 확인** (토큰이 `.env`에 있을 때만. 없으면 사용자에게 발급을 요청하고 이 단계는 Task 7로 미룬다)

Run: `gl find feature/collect-silver-fin-disclosure` → `iid` 26, `state` `opened`
Run: `gl threads 26` → JSON 목록(빈 목록이어도 된다). 토큰 값이 출력에 없다.

- [ ] **Step 5: 커밋**

```bash
git add .claude/scripts/gitlab_mr.py .claude/scripts/tests/test_gitlab_mr.py
git commit -m "chore: GitLab MR 댓글 도우미 추가"
```

---

### Task 2: 리뷰어 스킬 `peer-review`와 `notion-review-digest` 삭제

**Files:**
- Create: `.claude/skills/peer-review/SKILL.md`
- Delete: `.claude/skills/notion-review-digest/`

**Interfaces:**
- Consumes: Task 1 CLI(`find`, `threads`, `comment`, `resolve`). Task 4에서 고친 `.claude/notion.md`의 리뷰 요약 DB 쓰임과 카드 본문 칸('계획서', '결과'의 `작성자 요약`·`리뷰`).
- Produces: 카드 '결과'의 `리뷰:` 줄(리뷰어 3줄 요약), MR 스레드, `notion-task-finish`(되돌림) 호출.

- [ ] **Step 1: SKILL.md 작성.** frontmatter `description`에 실행되는 말을 넣는다: "리뷰해줘", "JMC-n 리뷰", "재리뷰", "빠르게 리뷰". 본문 절과 각 절이 따를 설계 위치는 아래와 같다.
  1. 대상 고르기: 리뷰어(현재 git 사용자)의 리뷰 요약 '포함 작업' 중 '리뷰' 상태 카드. 여럿이면 고르게 한다. 자기 MR에 자기 댓글이 있으면 재리뷰 모드(8절).
  2. 재료 모으기 — 설계 ⑥-1. 체크박스를 읽지 않는다는 금지를 굵게 둔다.
  3. 독립 점검 — 설계 ⑥-2, 체크아웃 규칙 전부. 발견마다 `{등급 후보, 근거(파일:줄·커밋·명령 출력), 한 줄}`로 들고 있는다.
  4. 문답 — 설계 ⑥-3. 질문 후보는 질문 도구로 3~4개를 띄운다. 답마다 `확인함(근거)` / `추정`을 붙인다. '빠르게'일 때 건너뛰는 규칙과, 끝날 때 다루지 않은 발견을 보여 주는 규칙을 둔다.
  5. 리뷰어 3줄 요약 — 설계 ⑥-4.
  6. MR 댓글 — 설계 ⑥-5. 본문은 스크래치 파일에 UTF-8로 쓴 뒤 `--body-file`로 넘긴다. 줄 댓글이 400이면 일반 댓글로 다시 단다. 본문 첫 줄에 등급을 쓴다(`**필수**` 등).
  7. 결과 — 설계 ⑥-6. 마이그레이션이 있었으면 되돌릴 명령을 안내한다. 원래 브랜치로 돌아갔는지 확인한다.
  8. 재리뷰 — 설계 ⑧. 지난 리뷰의 기준은 자기 마지막 댓글 시각 이후 커밋이다(`git log --since`).
  9. 보고: 단 댓글 수(등급별), 카드 상태, 다음에 할 일.

- [ ] **Step 2: 옛 스킬 삭제와 참조 확인**

Run: `git rm -r .claude/skills/notion-review-digest`
Run: `grep -rn "notion-review-digest" .claude/skills` → 결과 없음(Task 4에서 `notion-task-finish`의 참조를 이미 지웠다)

- [ ] **Step 3: 마른 실행** (댓글을 달지 않는다)

정훈 세션에서 "JMC-31 리뷰, 댓글은 달지 말고 목록까지만"이라고 시켜 아래를 확인한다.
- 처음 출력이 5줄 이내 요약과 계획상 위치다.
- 질문 후보가 선택지로 뜬다.
- 체크박스 상태를 말하지 않는다.
- 끝에 등급별 발견 목록이 나온다.
- 작업 폴더가 원래 브랜치로 돌아와 있다(`git branch --show-current`).

- [ ] **Step 4: 커밋**

```bash
git add .claude/skills/peer-review
git commit -m "chore(docs): 리뷰어 문답 리뷰 스킬 추가와 리뷰 요약 스킬 삭제"
```

---

### Task 3: 작성자 스킬 `self-review`

**Files:**
- Create: `.claude/skills/self-review/SKILL.md`

**Interfaces:**
- Consumes: Task 1 CLI(`find`, `threads`, `reply`). superpowers `verification-before-completion`, `requesting-code-review`, `receiving-code-review`, `/ponytail-review`.
- Produces: MR 설명 블록(아래 틀), 카드 '결과'의 `작성자 요약:` 줄. `notion-task-finish`(리뷰)가 이 MR 설명을 확인한다.

MR 설명 틀(스킬에 그대로 둔다):

```
카드: <노션 링크> · 계획서: <경로 또는 "없음">

**작성자 요약**
1. …
2. …
3. …

**확인 방법**
- `<명령>` → <기대 출력>

**자체 점검**
- 고침: …
- 미룸(후속): …
```

- [ ] **Step 1: SKILL.md 작성.** frontmatter `description`에 실행되는 말을 넣는다: "MR 올리기 전 점검", "셀프 리뷰", "리뷰 반영할게", "MR 댓글 고치자". 그리고 "구현이 끝나 MR을 올리기 직전"이라는 시점을 적는다. 본문 절:
  1. 모드 정하기: 브랜치에 MR이 있고 열린 스레드가 있으면 수정 모드(설계 ⑦), 아니면 점검 모드(설계 ④).
  2. 점검 모드 1~7단계 — 설계 ④ 순서 그대로. "문답 수정 → 자동 리뷰 1회"라는 순서의 이유(토큰 중복 방지)를 한 줄로 둔다. 문답 질문 후보 출처 다섯 가지와 확인함/추정 규칙을 둔다. 자동 리뷰 재확인은 고친 커밋 범위(`<이전 HEAD>..HEAD`)만 넘긴다.
  3. MR 만들기: `CLAUDE.md`의 푸시 옵션 그대로 MR을 만든 뒤, 위 틀로 쓴 설명을 `gl describe`로 넣는다(최종 리뷰에서 수정: git은 줄바꿈이 든 push 옵션을 거부한다). 그다음 `notion-task-finish`(리뷰)로 이어진다.
  4. 수정 모드 — 설계 ⑦ 1~5단계. 답글 본문은 스크래치 파일에 쓴다. 답글 목록 확인 뒤 `reply`. resolve는 하지 않는다(리뷰어가 한다).
  5. 보고.

- [ ] **Step 2: 수정 모드 읽기 확인** (토큰이 있을 때)

이 브랜치에서 "MR 댓글 고치자"라고 하면 MR이 없다고 알리고 점검 모드를 제안해야 한다.

- [ ] **Step 3: 커밋**

```bash
git add .claude/skills/self-review
git commit -m "chore(docs): 작성자 점검 스킬 추가"
```

---

### Task 4: 노션 스킬 세 개와 `notion.md` 수정

**Files:**
- Modify: `.claude/notion.md`
- Modify: `.claude/skills/notion-task-new/SKILL.md`, `.claude/skills/notion-task-link/SKILL.md`, `.claude/skills/notion-task-finish/SKILL.md`

**Interfaces:**
- Produces:
  - '단계' 선택지 이름: `1 뼈대`, `2 배치·예측`, `3 화면·계산`, `4 진단·조정안`, `5 실시간`, `6 운영·대시보드`, `병행 ML`. 명세서 6장 표의 단계 순서다. Task 5가 노션에 이 이름으로 만든다.
  - 카드 본문 틀의 칸: '목표' 아래에 `계획서` 한 줄을 넣는다. '결과' 안에 `MR`, `확인 방법`, `작성자 요약`, `리뷰`(리뷰어, 리뷰어 3줄 요약, 바뀐 점) 줄을 둔다.

- [ ] **Step 1: `notion.md`**
  - 시점 표를 설계 5절 표(⓪~⑨)로 바꾼다.
  - '단계' 속성 설명과 선택지를 넣는다.
  - 카드 본문 틀과 '카드 상태마다 채울 칸'을 위 칸에 맞게 고친다. 백로그 카드는 목표와 대략 계획만 둔다.
  - ID 절의 리뷰 요약 줄에 다음을 적는다: "알림 전용. '포함 작업'만 쓰고 본문은 쓰지 않는다. 요약 페이지 ID(지환 `4186e11d-b444-81bf-9149-e8969abd0eb5`, 정훈 `4186e11d-b444-818e-99f4-f7928dbabe59`)". 이 ID들은 지금 `notion-review-digest`에만 있으니 여기로 옮긴다.
- [ ] **Step 2: `notion-task-new`**
  - 백로그 모드를 추가한다("백로그에 올려줘", "작업 전으로 만들어줘"). 브랜치를 따지 않고, 상태는 '작업 전', '단계' 필수, 본문은 목표와 대략 계획만 둔다.
  - 일반 모드 3단계 뒤에 계획 크기 판단을 넣는다(완료 조건 4개 이상이거나 하루 이상이면 `writing-plans`를 제안. 크기는 사용자가 정한다).
  - 1단계 항목에 '단계'를 더한다.
- [ ] **Step 2b: `notion-task-link`**
  - '작업 전' 백로그 카드를 이어받으면 브랜치를 따고(지금 3절), 완료 조건이 비어 있으면 계획 크기 판단 뒤에 채운다고 적는다. 계획서를 쓰면 카드 '계획서' 줄에 경로를 적는다.
- [ ] **Step 3: `notion-task-finish`**
  - **리뷰** 5·6번: `notion-review-digest` 실행을 없앤다. 대신 상대방 요약 페이지 '포함 작업'에 카드를 추가한다. 리뷰로 넘기기 전에 MR 설명에 '작성자 요약' 블록이 있는지 `gl find <브랜치>`의 `description`으로 확인하고, 없으면 `self-review`를 먼저 하자고 멈춘다. 카드 '결과'에 작성자 요약을 옮긴다.
  - **되돌림**: 리뷰어 세션에서도 실행할 수 있게 한다. 지적 사항의 출처는 MR 스레드다(진행 메모에는 `> 리뷰 지적: MR 댓글 n건(필수 m)` 한 줄).
  - **완료** 3번: `notion-review-digest`의 '비우기'를 '포함 작업에서 이 카드 빼기'로 바꾼다. MR 스레드·리뷰 기록의 병합 뒤 할 일을 '후속'에 옮기고 상대방에게 알린다는 내용을 더한다.
- [ ] **Step 4: 참조 확인**

Run: `grep -rn "notion-review-digest" .claude/skills/notion-task-* .claude/notion.md` → 결과 없음(`notion-review-digest` 폴더 자체는 Task 2에서 지우고, `CLAUDE.md`·`FOR_HUMAN.md`는 Task 6에서 고친다)

- [ ] **Step 5: 커밋**

```bash
git add .claude/notion.md .claude/skills/notion-task-new .claude/skills/notion-task-link .claude/skills/notion-task-finish
git commit -m "chore(docs): 노션 스킬을 백로그·작성자 점검·리뷰어 리뷰 흐름에 맞게 수정"
```

---

### Task 5: 노션 작업 공간 반영

노션은 git 밖이라 커밋이 없다. 바꾸기 전에 바꿀 목록을 사용자에게 보여 주고 확인받는다.

- [ ] **Step 1: 작업 보드에 '단계' 속성**(선택, Task 4 선택지)을 추가한다. 기존 카드 12장에 단계를 채운다. JMC-24~32는 2단계, JMC-1·7·19는 비운다. '단계별' 탭(단계 열 × 상태 줄, 필터 없음)을 진행 상황 뷰로 쓰고 기존 '보드' 탭은 없앤다(실행 중 수정: 두 탭이 겹친다는 사용자 지적으로 '단계별'만 남기기로 했다. 탭 삭제는 노션 도구가 지원하지 않아 사람이 한다).
- [ ] **Step 2: 리뷰 요약** 두 페이지의 본문을 비운다. '포함 작업'은 그대로 둔다(JMC-31이 들어 있다).
- [ ] **Step 3: 카드 본문 틀 사본 페이지** 두 장(`notion.md` ID 절)을 Task 4의 틀로 고친다.
- [ ] **Step 4: 백로그 채우기**: `notion-task-new` 백로그 모드로 후보 목록을 만든다. 재료는 설계 ⓪이고, 꼭 넣을 것은 DART 2026 Q3 재수집, KRX 스크립트, 뉴스 스크립트다. 목록 전체를 한 번에 보여 주고 확인받은 뒤 만든다. 이미 '작업 중'인 JMC-32와 겹치는 것은 만들지 않는다.
- [ ] **Step 5: 확인**: '단계별' 탭에 1~6단계와 병행 열이 보이고 완료 카드가 나온다. 백로그는 사용자 결정으로 일괄 생성하지 않는다(카드는 작업 전에 각자 만든다).

---

### Task 6: `CLAUDE.md`와 `FOR_HUMAN.md`

**Files:**
- Modify: `CLAUDE.md` (스킬 절 superpowers 줄, 노션 절 '먼저 제안하는 때')
- Modify: `FOR_HUMAN.md` (상단 링크, 1절, 2절, 5절 문서 지도, 6절, 7절)

- [ ] **Step 1: `CLAUDE.md`**
  - superpowers 줄을 이렇게 고친다: "계획(brainstorming, writing-plans, executing-plans), 점검(verification-before-completion, requesting-code-review, receiving-code-review), 디버깅(systematic-debugging)에 쓴다. `requesting-code-review`의 리뷰어 서브에이전트 하나는 허용하고, 병렬 서브에이전트·worktree 스킬은 쓰지 않는다."
  - '먼저 제안하는 때'에 다음을 더한다: "구현이 끝나 MR을 올리려 할 때 → `self-review`", "상대방이 리뷰를 요청했다고 하면 → `peer-review`".
  - '노션' 절의 카드 스킬 목록에 두 스킬을 더한다. 줄 수가 늘지 않게 기존 문장에 합친다(`CLAUDE.md`는 짧게 유지한다).
- [ ] **Step 2: `FOR_HUMAN.md`**
  - 1절(흐름도와 상황별 스킬 표)은 사용자 요청으로 11/20에 먼저 다시 썼다. 구현된 스킬의 이름, 부르는 말, 모드 이름('점검'·'수정'·'빠르게'·'재리뷰'·'백로그')이 1절과 같은지만 맞춘다. 다르면 1절을 고친다.
  - 2절 프로젝트 스킬 표에서 `notion-review-digest`를 빼고 `self-review`·`peer-review`를 넣는다. superpowers 표에 점검 스킬 세 개를 넣는다.
  - 5절 문서 지도에 `.claude/scripts/`를 넣는다.
  - 6절 스냅샷을 "진행 상황은 작업 보드 '단계별' 탭이 기준"이라는 한 문단과 링크로 바꾼다.
  - 7절에 "GitLab 개인 토큰 발급(범위 `api`, `.env`의 `GITLAB_TOKEN`, `.env`를 넘길 때 지우기)"를 넣는다.
- [ ] **Step 3: 참조 확인**

Run: `grep -rn "notion-review-digest" .` (`.venv`·`data` 제외) → 설계서·계획서 말고는 없음

- [ ] **Step 4: 커밋**

```bash
git add CLAUDE.md FOR_HUMAN.md
git commit -m "docs: 새 작업 흐름을 CLAUDE.md와 FOR_HUMAN.md에 반영"
```

---

### Task 7: 시험 운영과 MR

- [ ] **Step 1: JMC-31 실제 리뷰**(정훈): 토큰을 준비하고 `peer-review`로 리뷰한다. 댓글 목록을 확인한 뒤 단다. 실행 중 스킬이 설계와 다르게 움직인 곳은 그 자리에서 스킬을 고치고 커밋한다(`chore(docs): peer-review … 수정`).
- [ ] **Step 2: `/ponytail-review`**: 이 브랜치 diff(도우미 코드 중심)에서 과한 코드를 찾는다.
- [ ] **Step 3: 푸시와 MR**

```bash
git pull --rebase origin develop
git push -u origin chore/docs-review-workflow -o merge_request.create -o merge_request.target=develop -o merge_request.remove_source_branch -o merge_request.title="chore(docs): 작업 흐름을 작성자 점검·문답 리뷰로 재설계"
```

- [ ] **Step 4: 지환 님에게 알린다.** 리뷰 요청과 함께 세 가지를 전한다.
  - 각자 GitLab 토큰을 발급해 `.env`에 넣을 것
  - 이 MR부터 새 흐름(`peer-review`)으로 리뷰할 것
  - JMC-31 댓글을 `self-review` 수정 모드로 받을 것
