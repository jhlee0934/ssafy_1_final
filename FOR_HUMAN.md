# FOR_HUMAN

사람이 읽는 작업 안내서다. Claude가 읽는 규칙은 `CLAUDE.md`에 있고, 이 파일은 우리가 Claude와 어떻게 일하는지를 정리한다.

- 노션 [프로젝트 홈](https://app.notion.com/p/4176e11db4448176a1a1d4b04c8c7eeb) · [작업 보드](https://app.notion.com/p/827cb71e30c0458ca8cabc1c3f9a9f20) · [세션 로그](https://app.notion.com/p/4442c66157a643cfb58754808d441e53) · [리뷰 요약](https://app.notion.com/p/0f8715f05f9547dc9b21b620d9cba096)
- GitLab [저장소](https://lab.ssafy.com/s16/b05/pjt/999_final/final_kangjihwan_leejeonghun) · [MR 목록](https://lab.ssafy.com/s16/b05/pjt/999_final/final_kangjihwan_leejeonghun/-/merge_requests)

---

## 1. 작업 한 사이클

**기능 작업 하나 = 노션 카드 하나 = 브랜치 하나 = MR 하나.** 보드가 난잡해지지 않도록 카드는 기능 작업에만 만든다.

| 브랜치 종류 | 카드 | 예 |
|---|---|---|
| `feature` · `fix` · `refactor` | 만든다 | KRX 수집, 포트폴리오 API, 변동성 모델 |
| `chore` · `docs`, 하루 안에 끝나는 작은 수정 | 만들지 않는다. MR만 올린다 | 설정·문서 정리, 오타 |

카드가 없는 작업도 결정·트러블슈팅이 나오면 세션 로그에는 남는다. 포트폴리오 재료는 카드가 아니라 세션 로그다. 아래 순서에서 카드가 없는 작업은 카드 관련 단계만 건너뛴다.

```
세션 열기
  ├─ 이어서 할 작업 ──→ ② 카드 연결 (notion-task-link)
  └─ 새 작업 ─────→ ① 문제 정의 → 카드·브랜치 생성 (notion-task-new)
                                  ↓
                         ③ 작업 · 커밋 (Claude가 규칙대로)
                                  ↓
                 (컨텍스트가 참) → 인계 (notion-task-finish) → 새 세션에서 ②
                                  ↓
                         ④ MR 올리기 → 리뷰로 넘기기 (notion-task-finish)
                                  ↓
                         ⑤ 상대방 리뷰
                          ├─ 수정 요청 → 되돌림 → ③으로
                          └─ 통과 → 상대방이 Squash 병합
                                  ↓
                         ⑥ 완료로 넘기기 (notion-task-finish) → 로컬 정리
```

| 단계 | 내가 하는 일 | Claude에게 하는 말 (예) | 카드 상태 |
|---|---|---|---|
| ① 문제 정의 | 이 세션에서 해결할 일을 한두 문장으로 말한다 | "KIS 일봉 증분 갱신 모드 만들 거야" | — |
| ① 카드·브랜치 | Claude가 보여 준 목표·**완료 조건**·브랜치 이름을 확인한다 | "카드 만들어줘" | → 작업 중 |
| ② 이어서 하기 | 카드 번호를 알려 준다 | "JMC-12 이어서" | 작업 전 → 작업 중 |
| ③ 작업 | 결과를 확인하고 커밋을 허락한다 | "커밋해" | 작업 중 |
| 인계 | 세션이 길어지면 넘긴다 | "컨텍스트 꽉 찼어, 세션 넘길게" | 작업 중 유지 |
| ④ MR | MR 링크를 상대방에게 알린다. 완료 조건이 덜 채워졌으면 Claude가 멈추고 묻는다 | "푸시하고 MR 올려줘" → "리뷰로 넘겨" | → 리뷰 |
| ⑤ 리뷰 | **상대방**이 MR을 훑어보고 Squash commits를 켜고 병합한다 | (수정 요청이면) "리뷰에서 고칠 거 생겼어" | 리뷰 → 작업 중 |
| ⑥ 완료 | 병합된 뒤 정리한다 | "병합됐어, 완료로" | → 완료 |

**규칙 몇 가지**
- 리뷰와 병합은 **상대방**이 한다. 자기가 병합한 카드는 Claude가 완료로 넘기지 않는다.
- 세션 로그는 카드가 넘어갈 때마다 Claude가 알아서 쓴다(결정, 트러블슈팅, 질의, 아이디어만). 써 놓은 제목과 한 줄 요약을 보여 주니 이상하면 고쳐 달라고 하면 된다.
- 작업이 커지면 Claude가 카드를 나누자고 제안한다. 나눌지는 사람이 정한다.
- 질문·조사만 하는 세션은 카드를 만들지 않아도 된다.
- 작업 보드 기본 뷰는 영역별로 묶여 있고, 완료된 지 7일이 지난 카드는 숨겨진다. 지난 카드는 '전체' 뷰에서 본다.

**카드 본문**
- 틀의 기준은 `.claude/notion.md`의 '카드 본문 틀'이다. 노션에서 카드를 직접 만들 때는 홈의 '카드 본문 틀' 페이지에서 복사한다. `feature`·`refactor`는 작업 카드 틀(목표, 완료 조건, 범위 밖, 선행 작업, 진행 메모, 결과, 후속)을, `fix`는 버그 카드 틀(목표 대신 증상·원인)을 쓴다.
- 칸은 상태마다 채운다. 만들 때는 목표와 완료 조건, 작업 중에는 진행 메모, 리뷰 때는 결과(MR, 확인 방법), 완료 때는 리뷰 결과와 후속을 채운다. 빈 칸을 보면 무엇이 덜 됐는지 알 수 있다.
- **완료 조건**은 체크박스다. 모두 체크되어야 리뷰로 넘어가고, 리뷰 요약도 체크 안 된 조건을 체크포인트로 보여 준다.
- 결정·트러블슈팅은 지금처럼 세션 로그에 전체 내용을 쓰고, 카드 진행 메모에는 `> 결정: …` 한 줄과 링크만 남는다.
- 노션에서 직접 만든 카드도 Claude가 이어받을 때(`notion-task-link`) 이 틀로 정리한다.

---

## 2. 스킬 목록

### 프로젝트 스킬 (저장소 `.claude/skills/`, 커밋되어 있어 따로 설치 불필요)

| 스킬 | 언제 | 하는 일 |
|---|---|---|
| `notion-task-new` | 새 작업을 시작할 때 | 겹치는 카드를 찾아보고, 없으면 `develop`에서 브랜치를 따고 '작업 중' 카드를 만든다 |
| `notion-task-link` | 이어서 작업할 때, 새 세션을 열었을 때 | 카드 번호·현재 브랜치·제목으로 카드를 찾고, 이전 세션 기록을 요약해 보여 준 뒤 이어간다 |
| `notion-task-finish` | 인계·리뷰·되돌림·완료 때 | 카드 상태를 옮기고 세션 로그를 쓴다. 완료 때는 병합 여부와 리뷰어를 확인하고, 완료일을 적고 그날 일일 요약을 최신화한다(홈 '✅ 완료한 작업' 페이지 위쪽에 날짜별로 보인다) |
| `notion-review-digest` | 카드를 리뷰로 넘길 때 자동(`notion-task-finish`가 상대방 앞으로 실행), 또는 "리뷰 요약해줘" | 올린 사람의 '리뷰' 카드 전부(전에 올린 것 + 방금 올린 것)를 기록·MR 변경·리뷰 체크포인트로 요약해 리뷰어의 요약 카드 한 장(사람마다 고정)을 덮어쓴다. 홈 '지금 할 일' 밑의 '📥 <내 이름>이 볼 리뷰 요약'을 누르면 '해야 할 리뷰가 n개 남았어요' 또는 '모두 리뷰했어요'가 보인다. 일부만 완료하면 다음 리뷰를 올릴 때까지 본문은 그대로 둔다 |

부르는 법: 말로 하면 된다("카드 만들어줘"). 확실히 부르려면 `/notion-task-new`처럼 슬래시로 쓴다. Claude가 먼저 제안하기도 한다(세션 시작 때 작업 브랜치에 있으면 연결, 파일을 고치기 직전에 카드가 없으면 생성, MR 직후 리뷰 전환).

### 플러그인 (`.claude/settings.json`에 등록, 각자 PC에 설치 필요 → 4절)

**ponytail** — 코드를 필요한 만큼만 쓰게 한다.

| 명령 | 쓰임 |
|---|---|
| `/ponytail lite` | 기본 강도. 세션마다 자동 적용 |
| `/ponytail full`, `/ponytail off` | 강도 올리기 / 끄기 |
| `/ponytail-review` | **MR 올리기 전**에 현재 diff에서 과한 코드를 찾는다 |
| `/ponytail-audit` | 저장소 전체 점검 (가끔) |
| `/ponytail-debt` | `shortcut:` 주석을 모아 기술 부채 목록을 만든다 |

**superpowers** — 계획과 디버깅에만 쓴다.

| 스킬 | 쓰임 |
|---|---|
| brainstorming | 기능을 만들기 전에 요구를 정리한다 ("이 기능 어떻게 만들지 같이 정리해줘") |
| writing-plans / executing-plans | 큰 작업을 단계별 계획으로 쪼개고 실행한다 |
| systematic-debugging | 원인을 모르는 버그를 단계적으로 추적한다 |
| verification-before-completion | 고쳤다고 하기 전에 실제로 확인하게 한다 |

TDD, worktree, 병렬 서브에이전트 스킬은 쓰지 않는다(TDD는 요청할 때만).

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
backend/            Django (인증, 포트폴리오·리밸런싱 API, Channels 알림)        ← 빈 폴더
frontend/           Vue (트리맵, 종목 대시보드, 추천, 실시간 알림)                ← 빈 폴더
pipelines/
  collect/          출처별 수집 스크립트 (KIS, DART, ECOS, SEC, FRED ...)        ← 코드 있음
  stream/           Kafka 프로듀서 (KIS 실시간, DART 공시 폴링, 틱 리플레이)      ← 빈 폴더
  dags/             Airflow DAG (collect 스크립트를 태스크로 감싼다)              ← 빈 폴더
  spark/            배치: 변동성 예측, 공분산, 위험 점수                          ← 빈 폴더
  flink/            실시간: 장중 변동성, 급변·손절선 감지                         ← 빈 폴더
model/              변동성 모델 실험 (GARCH·HAR-RV 기준선 비교)                  ← 빈 폴더
infra/              Docker Compose, Kafka·ES·Kibana·HDFS 설정                    ← 빈 폴더
docs/               아키텍처, 제안서(proposal.md), 명세서(spec.md)
data/               수집 데이터 (git 제외)
.claude/            Claude 설정: settings.json(플러그인), skills/(노션 스킬), notion.md(노션 ID)
```

**문서 지도**

| 파일 | 누가 읽나 | 내용 |
|---|---|---|
| `FOR_HUMAN.md` | 사람 | 이 문서. 작업 방식과 스킬 사용법 |
| `README.md` | 사람 | 프로젝트 소개, 폴더 역할, 환경 준비 |
| `CLAUDE.md` | Claude (매 세션) | 전체 맥락과 규칙. 짧게 유지한다 |
| `pipelines/collect/CLAUDE.md` | Claude (수집 작업 때만) | 수집 스크립트 실행법, 구조, 함정 |
| `pipelines/collect/README.md` | 사람 | 출처별 출력 표, 아직 못 받은 데이터와 해결 방법 |
| `.claude/notion.md` | Claude (노션 스킬 실행 때만) | 칸반 단계, 노션 ID, 담당자·영역 대응표 |
| `docs/architecture.html` | 둘 다 | 시스템 아키텍처 그림 |
| `docs/proposal.md` | 둘 다 (Claude는 필요한 섹션만) | 제안서. 기능 범위, 위험도 정의, 변동성 모델, 구현 범위 |
| `docs/spec.md` | 둘 다 | 명세서. 계산식·기준값·데이터 모델·API·화면을 대분류별로 정한다 |

CLAUDE.md는 매 세션 통째로 읽히므로 토큰을 아끼려면 짧게 둔다. 특정 폴더에서만 필요한 규칙은 그 폴더의 `CLAUDE.md`에 쓴다.

---

## 6. 현재 진행상황 (2026-11-13)

최신 상황은 노션 [작업 보드](https://app.notion.com/p/827cb71e30c0458ca8cabc1c3f9a9f20)가 기준이다. 이 절은 스냅샷이다.

**수집**: `data/raw/` 약 4.7GB

| 상태 | 데이터 |
|---|---|
| ✅ 완료 | ECOS 7계열, DART 기업·공시·희석성 이벤트·분기 재무, 관세청 HS8542, 미국 종목 마스터, FRED 10계열, SEC 재무·공시·이벤트, KIS 국내 일봉(2,588종목)·미국 일봉(5,606종목)·미국 ETF 12개 |
| ⚠️ 보완 | DART 2026 Q3 재무는 41개사뿐 → 11/17 이후 다시 받기 |
| ❌ 막힘 | KRX(서비스 이용 승인 대기), 뉴스(NAVER API HUB 키 발급 필요) |

**코드**: 수집 스크립트만 있다. Django·Vue·Docker Compose는 아직 초기화 전.

**다음 할 일** (작업 보드 '작업 전'): DART Q3 재수집(11/17~), KRX 스크립트, 뉴스 스크립트, KIS 일봉 증분 갱신, 제안서 수정, 프로젝트 초기화(Django·Vue·Compose), ML 레포 재사용 검토

---

## 7. 사람이 직접 해야 하는 것

Claude가 할 수 없거나 하면 안 되는 일이다.

- **MR 리뷰와 병합**: 상대방 MR을 훑어보고, 병합 화면에서 Squash commits·Delete source branch를 켠다.
- **MR 대상 확인**: Claude는 `develop`으로 지정해 올리지만, GitLab 화면에서 직접 MR을 만들 때는 대상이 `master`로 잡힌다.
- **외부 API 신청**: KRX 마이페이지 이용 승인 확인, NAVER API HUB 가입·키 발급(절차는 `pipelines/collect/README.md`).
- **키 관리**: `.env`는 메신저 등으로 직접 전달한다. 저장소에 올리지 않는다.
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
