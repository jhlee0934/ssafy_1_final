# FOR_HUMAN

사람이 읽는 작업 안내서다. Claude가 읽는 규칙은 `CLAUDE.md`에 있고, 이 파일은 우리가 Claude와 어떻게 일하는지를 정리한다.

- 노션 [프로젝트 홈](https://app.notion.com/p/4176e11db4448176a1a1d4b04c8c7eeb) · [작업 보드](https://app.notion.com/p/827cb71e30c0458ca8cabc1c3f9a9f20) · [세션 로그](https://app.notion.com/p/4442c66157a643cfb58754808d441e53) · [리뷰 알림](https://app.notion.com/p/0f8715f05f9547dc9b21b620d9cba096)
- GitLab [저장소](https://lab.ssafy.com/s16/b05/pjt/999_final/final_kangjihwan_leejeonghun) · [MR 목록](https://lab.ssafy.com/s16/b05/pjt/999_final/final_kangjihwan_leejeonghun/-/merge_requests)

---

## 1. 작업 한 사이클과 상황별 스킬

**기능 작업 하나 = 노션 카드 하나 = 브랜치 하나 = MR 하나.** 할 일은 명세서 6장 단계별로 작업 보드 '작업 전'에 모아 두고, 시작할 때 하나씩 꺼내 쓴다.

| 브랜치 종류 | 카드 | 예 |
|---|---|---|
| `feature` · `fix` · `refactor` | 만든다 | KRX 수집, 포트폴리오 API, 변동성 모델 |
| `chore` · `docs`, 하루 안에 끝나는 작은 수정 | 만들지 않는다. MR만 올린다 | 설정·문서 정리, 오타 |

카드가 없는 작업도 결정·트러블슈팅이 나오면 세션 로그에는 남는다. 포트폴리오 재료는 카드가 아니라 세션 로그다.

```
⓪ 백로그 (작업 전 카드, 단계별)
      ↓ 분배받음
① 시작: 카드 연결 또는 새 카드 → 브랜치, 작업 중
      ↓
② 계획: 큰 일은 계획서 → 카드에 완료 조건
      ↓
③ 구현 ──(컨텍스트가 참)──→ 인계 → 새 세션에서 ①의 '이어서'
      ↓
④ 작성자 점검: 실행 확인 → 전체 보고 → 문답 → 내 1줄 요약 → 자동 리뷰 → 수정
      ↓
⑤ MR → 카드 리뷰로 → 상대에게 리뷰 요청
      ↓
⑥ 리뷰어 점검: 커밋 확인·실행 → 전체 보고 → 문답 → 리뷰어 1줄 요약 → MR 댓글
      ├─ 필수 지적 있음 → ⑦ 작성자가 댓글 보고 수정·답글 → ⑤로
      └─ 없음 → ⑨ 리뷰어가 GitLab에서 승인·Squash 병합 → 카드 완료 → 다음 백로그
```

### 상황별로 쓰는 스킬

말로 하면 Claude가 알맞은 스킬을 고른다. 확실히 부르려면 슬래시로 쓴다(`/self-review`, `/superpowers:brainstorming`).

**작업을 고르기 전**

| 상황 | Claude에게 하는 말 (예) | 스킬 | 내가 하는 일 |
|---|---|---|---|
| 지금 어디까지 왔는지 보고 싶다 | — | 없음. 작업 보드 '단계별' 탭(단계 열 × 상태 줄)을 연다 | |
| 명세서에 없는 기능이거나 만드는 방법이 여럿이라 먼저 정해야 한다 | "이 기능 어떻게 만들지 같이 정리하자" | `superpowers:brainstorming` | 질문에 답하고 고를 안을 정한다. 설계서(`docs/superpowers/specs/`)를 승인한다 |
| 할 일이 떠올랐는데 지금은 안 한다 | "백로그에 올려줘: DART Q3 재수집" | `notion-task-new` (백로그) | 단계와 대략 계획을 확인한다 |

**작업 시작**

| 상황 | 말 | 스킬 | 내가 하는 일 |
|---|---|---|---|
| 분배받은 일이 백로그에 있다 | "JMC-12 시작" | `notion-task-link` | 브랜치 이름을 확인한다 |
| 백로그에 없던 일이다 | "KIS 일봉 증분 갱신 할 거야" | `notion-task-new` | 목표·완료 조건·브랜치 이름을 확인한다 |
| 세션을 새로 열어 이어서 한다 | "JMC-12 이어서" | `notion-task-link` | 이전 기록 요약이 맞는지 본다 |
| 다른 작업 브랜치에서 세션을 열었다 | (Claude가 먼저 연결을 제안한다) | `notion-task-link` | |

**계획**

| 상황 | 말 | 스킬 | 내가 하는 일 |
|---|---|---|---|
| 큰 일이다(완료 조건 4개 이상이거나 하루를 넘김) | "계획 세워줘" | `superpowers:writing-plans` | 계획서(`docs/superpowers/plans/`)를 읽고 실행 방식을 고른다. 완료 조건은 계획서로 카드에 채워진다 |
| 설계부터 정해야 하는 큰 일이다 | "먼저 설계부터" | `brainstorming` → `writing-plans` | |
| 작은 일이다 | — | 없음. 카드에 바로 완료 조건을 적는다 | 완료 조건을 확인한다 |

크기는 Claude가 제안하고 내가 정한다.

**구현**

| 상황 | 말 | 스킬 | 내가 하는 일 |
|---|---|---|---|
| 계획서대로 진행한다 | "계획서대로 진행해" | `superpowers:executing-plans` | 태스크마다 결과를 보고 커밋을 허락한다 |
| 원인을 모르는 버그가 났다 | "왜 이런지 찾아줘" | `superpowers:systematic-debugging` | |
| `frontend/` 화면을 다듬는다 | `/better-ui`, `/better-writing` 등 | interfaces (2절) | |
| 컨텍스트가 거의 찼다 | "컨텍스트 꽉 찼어, 세션 넘길게" | `notion-task-finish` (인계) | 새 세션에서 "JMC-n 이어서" |

**MR 올리기 전 (작성자)**

| 상황 | 말 | 스킬 | 내가 하는 일 |
|---|---|---|---|
| 구현이 끝났다 | "MR 올리기 전 점검해줘" | `self-review` (점검). 안에서 `verification-before-completion`, `requesting-code-review`, `/ponytail-review`를 차례로 부른다 | 전체 보고를 읽고 궁금한 것을 직접 묻고, 다 물었으면 "그만"이라고 한다. **1줄 요약을 내 말로 쓴다.** 자동 리뷰 지적 중 고칠 것을 정한다 |
| 점검이 끝났다 | "푸시하고 MR 올려줘" → "리뷰로 넘겨" | `self-review` → `notion-task-finish` (리뷰) | 상대방에게 리뷰를 요청한다 |

점검은 가능하면 **구현한 세션 안에서** 바로 한다. Claude가 맥락을 이미 들고 있어서 문답이 싸다. 문답에서 나온 수정을 먼저 끝내야 자동 리뷰를 두 번 돌리지 않는다.

**리뷰 (리뷰어)**

| 상황 | 말 | 스킬 | 내가 하는 일 |
|---|---|---|---|
| 상대방이 리뷰를 요청했다 | "JMC-12 리뷰해줘" | `peer-review` | 전체 보고(발견 목록 포함)를 읽고 궁금한 것을 직접 묻고, 다 물었으면 "그만"이라고 한다. 이상하면 다시 확인해 달라고 한다. **1줄 요약을 내 말로 쓴다.** 달 댓글 목록을 확인한다 |
| 작은 카드이거나 급하다 | "JMC-12 빠르게 리뷰" | `peer-review` (빠르게) | 문답 없이 전체 보고와 댓글만 확인한다. 1줄 요약은 쓴다 |
| 작성자가 고쳐서 다시 올렸다 | "JMC-12 재리뷰" | `peer-review` (재리뷰) | 지난 댓글이 해결됐는지 본다 |
| 지적이 더 없다 | GitLab 화면에서 승인·Squash 병합 → "병합됐어, 완료로" | `notion-task-finish` (완료) | 병합은 직접 한다 |

`peer-review`는 실행해 보려고 상대 브랜치를 잠깐 체크아웃했다가 원래 브랜치로 돌아온다. 커밋하지 않은 변경이 있으면 먼저 정리하라고 한다.

**지적을 받았을 때 (작성자)**

| 상황 | 말 | 스킬 | 내가 하는 일 |
|---|---|---|---|
| MR에 필수 댓글이 달렸다 | "MR 댓글 고치자" | `self-review` (수정). 안에서 `receiving-code-review`를 부른다 | 지적마다 고칠지, 근거를 들어 반론할지 정한다. 답글 목록을 확인한다 |
| 다 고쳤다 | "푸시하고 리뷰로 넘겨" | `notion-task-finish` (리뷰) | 상대방에게 재리뷰를 요청한다 |

**그 밖에**

| 상황 | 스킬 |
|---|---|
| 문서·설정만 바꾼다(`chore`·`docs`) | 카드 없이 브랜치만 딴다. MR 전에 `self-review`(1줄 요약 포함) |
| 질문·조사만 한다 | 없음. 카드도 만들지 않는다 |
| 저장소 전체를 가끔 점검한다 | `/ponytail-audit` |

**규칙 몇 가지**
- 완료 조건 체크는 작성자 몫이다. 리뷰는 체크박스와 상관없이 커밋과 작업 내용으로 판단한다.
- 리뷰 지적은 작성자가 고친다(한 브랜치는 한 사람만 쓴다). 리뷰와 병합은 **상대방**이 한다.
- MR 댓글·답글은 Claude가 목록을 보여 주고 확인받은 뒤에 단다. 각자 GitLab 토큰이 필요하다(7절).
- 세션 로그는 카드가 넘어갈 때마다 Claude가 알아서 쓴다(결정, 트러블슈팅, 질의, 아이디어만). 써 놓은 제목과 한 줄 요약을 보여 주니 이상하면 고쳐 달라고 하면 된다.
- 작업이 커지면 Claude가 카드를 나누자고 제안한다. 나눌지는 사람이 정한다.

**카드 본문**
- 틀의 기준은 `.claude/notion.md`의 '카드 본문 틀'이다. 노션에서 카드를 직접 만들 때는 홈의 '카드 본문 틀' 페이지에서 복사한다.
- 백로그 카드는 목표와 대략 계획만 둔다. 시작할 때 완료 조건·범위 밖·계획서 링크를 채운다.
- 리뷰로 넘길 때 '결과'에 MR, 확인 방법, 작성자 1줄 요약이 들어가고, 리뷰가 끝나면 리뷰어 1줄 요약이 들어간다.
- 결정·트러블슈팅은 세션 로그에 전체 내용을 쓰고, 카드 진행 메모에는 `> 결정: …` 한 줄과 링크만 남는다.

---

## 2. 스킬 목록

### 프로젝트 스킬 (저장소 `.claude/skills/`, 커밋되어 있어 따로 설치 불필요)

| 스킬 | 언제 | 하는 일 |
|---|---|---|
| `notion-task-new` | 새 작업을 시작할 때, 할 일을 백로그에 올릴 때 | 겹치는 카드를 찾아보고, 없으면 `develop`에서 브랜치를 따고 '작업 중' 카드를 만든다. 백로그 모드는 브랜치 없이 '작업 전' 카드(목표·대략 계획·단계)를 만든다. 큰 일이면 계획서를 제안한다 |
| `notion-task-link` | 백로그 카드를 꺼낼 때, 이어서 작업할 때 | 카드 번호·현재 브랜치·제목으로 카드를 찾고, 이전 세션 기록을 요약해 보여 준 뒤 이어간다. 백로그 카드면 브랜치를 따고 완료 조건을 채운다 |
| `self-review` | MR 올리기 전(작성자), MR 댓글을 받았을 때 | 점검: 실행 확인 → 전체 보고 → 문답 → 수정 → 내 1줄 요약 → 자동 리뷰 1회 → MR 설명. 수정: MR 댓글을 읽고 검증·수정·답글 |
| `peer-review` | 상대방이 리뷰를 요청했을 때(리뷰어) | 상대 브랜치를 직접 읽고 실행해 본 뒤 작업 전체와 발견 목록을 먼저 보고하고, 리뷰어가 직접 묻는 문답으로 세부를 채운다. 리뷰어 1줄 요약을 받고, 확인받은 지적을 MR 댓글로 단다. 재리뷰·빠르게 모드가 있다 |
| `notion-task-finish` | 인계·리뷰·되돌림·완료 때 | 카드 상태를 옮기고 세션 로그를 쓴다. 리뷰 때는 작성자 요약이 MR에 있는지 보고 상대방 '리뷰 알림'에 카드를 올린다. 완료 때는 병합 여부와 리뷰어를 확인하고, 병합 뒤 할 일을 '후속'에 옮기고, 완료일과 그날 일일 요약(홈 '✅ 완료한 작업')을 적는다 |

'리뷰 알림'은 홈 '지금 할 일' 밑의 '📥 <내 이름>이 볼 리뷰 요약'이다. 누르면 '해야 할 리뷰가 n개 남았어요' 또는 '모두 리뷰했어요'가 보인다. 리뷰 내용은 여기가 아니라 MR 댓글과 카드 '결과'에 남는다.

GitLab 댓글은 `.claude/scripts/gitlab_mr.py`가 읽고 쓴다. 스킬이 알아서 부르므로 직접 쓸 일은 없다. 토큰이 필요하다(7절).

부르는 법: 말로 하면 된다("카드 만들어줘"). 확실히 부르려면 `/notion-task-new`처럼 슬래시로 쓴다. 상황별로 무엇을 쓰는지는 1절 표에 있다. Claude가 먼저 제안하기도 한다(세션 시작 때 작업 브랜치에 있으면 연결, 파일을 고치기 직전에 카드가 없으면 생성, 구현이 끝나면 작성자 점검, MR 직후 리뷰 전환, 리뷰 요청을 받으면 리뷰).

### 플러그인 (`.claude/settings.json`에 등록, 각자 PC에 설치 필요 → 4절)

**ponytail** — 코드를 필요한 만큼만 쓰게 한다.

| 명령 | 쓰임 |
|---|---|
| `/ponytail lite` | 기본 강도. 세션마다 자동 적용 |
| `/ponytail full`, `/ponytail off` | 강도 올리기 / 끄기 |
| `/ponytail-review` | **MR 올리기 전**에 현재 diff에서 과한 코드를 찾는다(`self-review`가 부른다) |
| `/ponytail-audit` | 저장소 전체 점검 (가끔) |
| `/ponytail-debt` | `shortcut:` 주석을 모아 기술 부채 목록을 만든다 |

**superpowers** — 계획, 점검, 디버깅에 쓴다.

| 스킬 | 쓰임 |
|---|---|
| brainstorming | 기능을 만들기 전에 요구를 정리한다 ("이 기능 어떻게 만들지 같이 정리해줘") |
| writing-plans / executing-plans | 큰 작업을 단계별 계획으로 쪼개고 실행한다 |
| systematic-debugging | 원인을 모르는 버그를 단계적으로 추적한다 |
| verification-before-completion | 고쳤다고 하기 전에 실제로 확인하게 한다(`self-review`가 부른다) |
| requesting-code-review | 대화를 모르는 리뷰어 에이전트 하나가 계획서와 커밋 범위를 보고 버그·요구사항을 점검한다(`self-review`가 부른다) |
| receiving-code-review | 받은 지적을 그대로 따르지 않고 코드로 맞는지 확인한 뒤 반영한다(`self-review` 수정 모드가 부른다) |

TDD, worktree, 병렬 서브에이전트 스킬은 쓰지 않는다(TDD는 요청할 때만). requesting-code-review의 리뷰어 에이전트 하나는 쓴다.

**interfaces (jakub.kr)** — `frontend/` 작업에만 쓴다.

| 명령 | 쓰임 |
|---|---|
| `/better-ui` | 여백, 정렬, 모서리, 클릭 영역 같은 UI 디테일 |
| `/better-accessibility` | 키보드 이동, 포커스, ARIA, 스크린리더 |
| `/better-writing` | 버튼 문구, 오류 메시지, 빈 화면 문구 |
| `/interface-review` | 화면 전체를 UI·타이포·색·접근성 기준으로 리뷰 |
| `/state-machine` | 컴포넌트의 모든 상태(로딩, 빈 값, 오류)를 한 화면에 띄워 확인 |

`/afk`(자리 비운 동안 알아서 작업), `/teardown`은 쓰지 않는다.

---

## 3. 브랜치·커밋 치트시트

| 항목 | 규칙 | 예 |
|---|---|---|
| 브랜치 | `종류/영역-내용`, `develop`에서 딴다 | `feature/collect-kis-incremental` |
| 종류 | `feature` `fix` `refactor` `docs` `chore` | |
| 영역 | `collect` `backend` `frontend` `infra` `model` `docs` | |
| 커밋 | `타입(영역): 요약` (요약은 한글, "~추가/~수정"으로 끝) | `feat(collect): KIS 일봉 증분 갱신 모드 추가` |
| MR 대상 | **`develop`** (기본값이 `master`라 꼭 확인) | |
| 병합 | 상대방이 **Squash commits** + **Delete source branch** 체크 | |

`master`·`develop`에는 직접 푸시하지 않는다. GitLab이 막아 주지 않으니 약속으로 지킨다.

자주 쓰는 git 명령:

```bash
git branch
```

```bash
git switch develop
```

```bash
git pull --ff-only
```

```bash
git switch <브랜치 이름>
```

브랜치를 바꾸기 전에 커밋하지 않은 변경이 없는지 확인한다(`git status`). 있으면 Claude에게 "커밋해"라고 하거나 정리하고 바꾼다.

---

## 4. 처음 세팅 (새 PC)

1. 저장소를 클론하고 `develop`으로 바꾼다.
2. 팀원에게 `.env`와 `data/raw` 백업 zip을 받는다. zip은 **레포 루트의 `data/` 아래에** 푼다(루트에 바로 풀면 스크립트가 못 찾는다).
   군집 배치를 다시 돌리지 않으려면 `data/cluster.zip`도 받아 같은 곳에 풀고, README '환경 준비' 6번대로 HDFS에 올린다.
3. 가상환경을 만든다.

   ```bash
   python -m venv .venv
   ```

   ```bash
   .venv/Scripts/pip install -r requirements.txt
   ```

4. Claude Code에서 저장소 폴더를 열고 **폴더를 신뢰**한다. 플러그인 설치 안내가 뜨면 설치한다. 안 뜨면 직접 설치한다.

   ```bash
   /plugin install superpowers@claude-plugins-official
   ```

   ```bash
   /plugin marketplace add DietrichGebert/ponytail
   ```

   ```bash
   /plugin install ponytail@ponytail
   ```

   ```bash
   /plugin marketplace add jakubkrehel/skills
   ```

   ```bash
   /plugin install interfaces@interfaces
   ```

5. Claude에서 노션 커넥터가 "SSAFY 1학기 관통 프로젝트" 워크스페이스에 연결되어 있는지 확인한다. 노션 스킬은 이 연결이 있어야 동작한다.

---

## 5. 디렉토리 구조

```
backend/            Django (인증, 포트폴리오·리밸런싱 API, Channels 알림)
  simulation/       2020년부터 조정안을 따랐다면: 주기별 시뮬레이션 실행 명령과 API
frontend/           Vue (트리맵, 종목 대시보드, 추천, 실시간 알림)                ← 빈 폴더
pipelines/
  collect/          출처별 수집 스크립트 (KIS, DART, ECOS, SEC, FRED ...)        ← 코드 있음
  stream/           Kafka 프로듀서 (KIS 실시간, DART 공시 폴링, 틱 리플레이), ES 싱크 (es_sink.py)
  dags/             Airflow DAG (collect 스크립트를 태스크로 감싼다)
  spark/            배치: 변동성 예측, 공분산, 위험 점수                          ← 빈 폴더
  flink/            실시간: 장중 변동성, 급변·손절선 감지 (alert_job.py)
model/              모델 실험 (변동성, 희석성 공시, 군집, 추천 점수 백테스트)
  rebalance_sim/    주기별 시뮬레이션의 점검일 입력 생성(Spark)과 결과 문서
infra/              Docker Compose, Kafka·ES·Kibana·HDFS 설정 (kibana/: 개발자 대시보드)
docs/               아키텍처, 제안서(proposal.md), 명세서(spec.md)
data/               수집 데이터 (git 제외)
.claude/            Claude 설정: settings.json(플러그인), skills/(노션·리뷰 스킬), scripts/(GitLab 댓글 도우미), notion.md(노션 ID)
```

**문서 지도**

| 파일 | 누가 읽나 | 내용 |
|---|---|---|
| `FOR_HUMAN.md` | 사람 | 이 문서. 작업 방식과 스킬 사용법 |
| `README.md` | 사람 | 프로젝트 소개, 폴더 역할, 환경 준비 |
| `CLAUDE.md` | Claude (매 세션) | 전체 맥락과 규칙. 짧게 유지한다 |
| `pipelines/collect/CLAUDE.md` | Claude (수집 작업 때만) | 수집 스크립트 실행법, 구조, 함정 |
| `pipelines/collect/README.md` | 사람 | 출처별 출력 표, 아직 못 받은 데이터와 해결 방법 |
| `.claude/notion.md` | Claude (노션 스킬 실행 때만) | 칸반 단계, 노션 ID, 담당자·영역 대응표, '단계' 속성, 카드 본문 틀 |
| `docs/superpowers/specs/`, `plans/` | 둘 다 | 큰 작업의 설계서와 구현 계획서. 카드 '계획서' 줄이 가리킨다 |
| `docs/architecture.html` | 둘 다 | 시스템 아키텍처 그림 |
| `docs/proposal.md` | 둘 다 (Claude는 필요한 섹션만) | 제안서. 기능 범위, 위험도 정의, 변동성 모델, 구현 범위 |
| `docs/spec.md` | 둘 다 | 명세서. 계산식·기준값·데이터 모델·API·화면을 대분류별로 정한다 |

CLAUDE.md는 매 세션 통째로 읽히므로 토큰을 아끼려면 짧게 둔다. 특정 폴더에서만 필요한 규칙은 그 폴더의 `CLAUDE.md`에 쓴다.

---

## 6. 진행 상황 보는 곳

진행 상황은 노션 [작업 보드](https://app.notion.com/p/827cb71e30c0458ca8cabc1c3f9a9f20)의 **'단계별' 탭**이 기준이다. 열은 명세서 6장 단계(1 뼈대 ~ 7 운영·발표, 병행 ML), 줄은 상태('작업 전'(백로그)·'작업 중'·'리뷰'·'완료')다. 완료 카드도 숨기지 않으므로, 단계 열마다 '완료' 칸이 얼마나 찼는지로 어디까지 구현됐는지 보인다. 탭은 모두 같은 카드를 보여 주는 창이라 카드를 탭마다 따로 만들지 않는다. 할 일이 떠오르면 "백로그에 올려줘"라고 하면 된다.

수집한 데이터의 현황은 `CLAUDE.md` '수집 현황'과 `pipelines/collect/README.md`에 있다.

---

## 7. 사람이 직접 해야 하는 것

Claude가 할 수 없거나 하면 안 되는 일이다.

- **리뷰 문답과 1줄 요약**: 내 작업(`self-review`)과 상대 작업(`peer-review`)의 1줄 요약은 내 말로 쓴다. 길이는 상관없다. Claude는 사실과 다른 곳만 짚는다.
- **MR 승인과 병합**: 지적이 더 없으면 GitLab 화면에서 승인하고, 병합 화면에서 Squash commits·Delete source branch를 켠다. Claude는 댓글만 단다.
- **MR 대상 확인**: Claude는 `develop`으로 지정해 올리지만, GitLab 화면에서 직접 MR을 만들 때는 대상이 `master`로 잡힌다.
- **외부 API 신청**: KRX 마이페이지 이용 승인 확인, NAVER API HUB 가입·키 발급(절차는 `pipelines/collect/README.md`).
- **키 관리**: `.env`는 메신저 등으로 직접 전달한다. 저장소에 올리지 않는다. 넘길 때 `GITLAB_TOKEN` 값은 지운다(사람마다 다르다).
- **GitLab 토큰 발급**: lab.ssafy.com → 프로필 → Preferences → Access Tokens에서 범위 `api`로 만들고, 만료일은 프로젝트 끝 무렵으로 잡는다. `.env`의 `GITLAB_TOKEN`에 넣는다. 없으면 `self-review`·`peer-review`가 MR 댓글을 읽고 쓰지 못한다.
- **플러그인 설치**와 **노션 연결**(4절).

---

## 8. 문제가 생기면

| 증상 | 해결 |
|---|---|
| 브랜치를 못 바꾼다 ("would be overwritten") | 커밋하지 않은 변경이 있다. 커밋하거나 Claude에게 정리를 부탁한다 |
| GitLab에서 내 변경이 안 보인다 | 아직 푸시 안 했거나 다른 브랜치를 보고 있다. `git branch`로 현재 브랜치 확인 |
| MR 대상이 `master`로 잡혔다 | MR 편집에서 대상 브랜치를 `develop`으로 바꾼다 |
| 노션 스킬이 카드를 못 찾는다 | 카드가 휴지통에 있거나 브랜치 속성이 비어 있다. 카드 번호(JMC-n)를 직접 알려 준다 |
| 슬래시 명령(`/ponytail` 등)이 없다 | 플러그인이 설치되지 않았다. 4절의 설치 명령을 실행한다 |
| 수집 스크립트 한글 로그가 깨진다 | `export PYTHONIOENCODING=utf-8` 후 실행한다 |
| 스크립트가 `data/raw`를 못 찾는다 | zip을 루트가 아니라 `data/` 아래에 풀었는지 확인한다 |
