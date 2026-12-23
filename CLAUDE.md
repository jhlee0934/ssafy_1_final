# CLAUDE.md

## 프로젝트

포트폴리오 리밸런싱·추천 사이트(SSAFY 파이널, 2인). 주가 대신 **변동성 예측으로 포트폴리오 위험을 평가**한다.
- 종목별 위험 점수(4갈래 + 희석성 공시 페널티 항)와 포트폴리오 위험도를 산출하고, 리밸런싱 조정안·분산 보완 종목·관련 공시를 추천한다.
- 스택: Vue, Django(Channels), Kafka, Flink, Spark, Elasticsearch, Airflow, Kibana, HDFS. 배치 경로와 실시간 경로가 Django에서 만난다. 전체 그림은 `docs/architecture.html`.
- 현재 코드는 수집(`pipelines/collect/`), 배치(`pipelines/spark/`·`pipelines/dags/`, raw→silver→피처·예측·위험 점수→서비스 DB), 서비스 DB 모델(`backend/market`), Docker Compose(`infra/`, `realtime` 프로필 포함), 실시간 프로듀서(`pipelines/stream/`: KIS 체결가·DART 신규 공시·틱 리플레이, `daily_us`가 부르는 SEC 신규 공시 전송), 희석성 공시 검증·갈래 상관 분석(`model/dilution/`, `model/branch_corr/`)까지다. Flink 알림 잡(`pipelines/flink/alert_job.py`)이 급변·손절선을 `alert.event`로 보낸다. 알림 앱(`backend/alerts`)이 그것과 새 공시를 사용자별 알림으로 저장해 WebSocket(`ws/alerts/`)과 `GET /alerts`로 내보내고, `daily_alerts`가 점검일·급한 변화·심리 전환 알림을 만든다. 수집 작업 규칙은 `pipelines/collect/CLAUDE.md`에 있다.
- 제안서는 `docs/proposal.md`(약 200줄)에 있다. 세션 시작 때 읽지 않고, 기능 범위·위험 점수와 변동성 모델 정의·화면과 알림 요구를 판단할 때 해당 `##` 섹션만 읽는다.
- 명세서는 `docs/spec.md`(약 600줄)에 있다. 계산식·기준값·데이터 모델·API·화면을 정한 문서이고, 세션 시작 때 읽지 않고 작업하는 영역의 절만 읽는다(1 공통 규약, 2 데이터 파이프라인, 3 위험 모델, 4 백엔드, 5 프론트엔드). 구현이 명세서와 달라지면 명세서도 함께 고친다. 제안서에 나오는 '과제 명세서'는 SSAFY가 준 요구사항이며 이 명세서와 다르다.
- **미국 주식도 1차 범위**다. 종목·재무·공시는 SEC EDGAR와 Nasdaq Trader, 주가는 KIS 해외시세.
- 할 일과 진행 상황은 노션 작업 보드에서 관리한다(아래 '노션').

**수집 현황**: ECOS, DART(기업·공시·희석성 이벤트·분기 재무), 관세청 HS8542, 미국 종목 마스터, FRED, SEC(재무·공시·이벤트), KIS 국내·미국 일봉(2016~)과 국내·미국 ETF(미국 채권·현금성 포함), 상장주식수(공공데이터포털 주식시세정보, KIS 현재가)는 받았다(`data/raw/`, 약 4.7GB, git 제외). 뉴스(NAVER API HUB)는 `hourly_news`가 매시 받는다. KRX(승인 대기)는 아직이다. `data/`, `.env`, `.venv`가 없으면 README의 '환경 준비'를 안내한다.

**새 코드를 둘 곳**
- 수집 스크립트 → `pipelines/collect/`, 상시 실행 Kafka 프로듀서 → `pipelines/stream/`
- Airflow DAG → `pipelines/dags/` (collect 스크립트를 호출만 하고 수집 로직을 다시 쓰지 않는다)
- Spark 배치 → `pipelines/spark/`, Flink 잡 → `pipelines/flink/`
- 모델 실험 → `model/`. 검증이 끝난 서비스용 학습·예측만 `pipelines/spark/`로 옮긴다.
- Docker Compose와 Kafka·ES·Kibana·HDFS 설정 → `infra/`
- 폴더에 실제 파일이 생기면 `.gitkeep`을 지운다.

## 지켜야 할 규칙

- **데이터 출처는 공식 API·공개 파일만** 쓴다: KRX, DART, ECOS, KIS, SEC EDGAR, Nasdaq Trader, FRED, 공공데이터포털. yfinance·pykrx·FinanceDataReader 같은 비공식 수집은 쓰지 않는다.
  - 예외: 종목 로고(`data/raw/{kr,us}/logos`, ETF 브랜드는 `etf_logos`)는 회사 홈페이지와 제3자 사이트(FMP 등)에서 받은 것을 쓴다. 화면 장식일 뿐 계산에 쓰지 않는다(명세서 2.2).
- **KIS는 실전 앱키**다. 시세 조회만 하고 주문 API는 절대 호출하지 않는다.
- `.env`, `data/`, `.kis_token.json`은 커밋하지 않는다. 키 값을 출력하지 않는다.
- 서비스 화면·문구는 매수·매도 신호나 '저평가·고평가' 판정을 내지 않는다. 위험을 등급, 비율, 원화 금액으로 보여 준다.
- 유니버스는 **현재 상장 종목 기준**이다(생존 편향). 백테스트 결과를 해석할 때 고려한다.

## 브랜치·커밋 규칙

**브랜치**
- `master`: 발표·배포용. `develop`: 두 사람의 작업을 합치는 곳.
- `master`·`develop`에는 직접 푸시하지 않는다. 막혀 있지 않아도 마찬가지다. `develop`에서 작업 브랜치를 따서 MR로 합치고, `develop` → `master`는 발표 직전에만 MR로 올린다.
- 작업 브랜치 이름은 `종류/영역-내용`(소문자, 하이픈). 예: `feature/backend-portfolio-api`
  - 종류: `feature`, `fix`, `refactor`, `docs`, `chore`
  - 영역: `collect`, `backend`, `frontend`, `infra`, `model`, `docs`
- 한 브랜치는 한 사람만 쓴다.

**커밋** (Conventional Commits, 타입·영역은 영어, 요약은 한글)
- `<타입>(<영역>): <요약>` + 필요할 때만 본문에 이유. 영역이 저장소 전체면 생략한다(`chore: ...`).
- 타입: `feat`, `fix`, `refactor`, `docs`, `chore`, `test`, `style`
- 요약은 "~추가", "~수정"으로 끝내고 마침표를 찍지 않는다. 한 커밋에는 한 가지 일만 담는다.
- 예: `feat(collect): KIS 일봉 증분 갱신 모드 추가`

**MR**
- 제목도 커밋 형식. 올리기 전에 `git pull --rebase origin develop`으로 충돌을 해결한다.
- 저장소 기본 브랜치가 `master`라 GitLab이 대상을 `master`로 잡는다(Developer 권한이라 설정을 못 바꾼다). Claude는 푸시 옵션으로 대상을 지정한다:
  `git push -u origin <브랜치> -o merge_request.create -o merge_request.target=develop -o merge_request.remove_source_branch -o merge_request.title="<커밋 형식 제목>"`
- 상대방이 훑어보고 Squash commits를 켜서 병합한다.

## 스킬

- **ponytail**: 기본 `/ponytail lite`. 새로 짜기 전에 기존 코드·표준 라이브러리·설치된 의존성부터 확인한다. MR 전에 `/ponytail-review`. 예외: 시장(`kr`/`us`)·통화 구분 필드와 출처별 수집 어댑터 구조는 의도된 설계이므로 줄이지 않는다. 코드만 봐서는 알 수 없는 설계 이유를 적은 주석도 줄이지 않는다.
- **superpowers**: 계획(brainstorming, writing-plans, executing-plans), 점검(verification-before-completion, requesting-code-review, receiving-code-review), 디버깅(systematic-debugging)에 쓴다. requesting-code-review의 리뷰어 서브에이전트 하나는 허용한다. test-driven-development는 사용자가 요청할 때만, worktree·병렬 서브에이전트 스킬은 쓰지 않는다.
- **interfaces (jakub.kr)**: `frontend/` 작업에만 쓴다. `/afk`와 `/teardown`은 쓰지 않는다.
- 스킬 지시가 이 파일과 충돌하면 이 파일을 따른다.

## 노션

사람용 안내는 `FOR_HUMAN.md`에 있다. 작업 흐름·스킬·디렉토리 구조를 바꾸면 그 문서도 함께 고친다.

기능 작업(`feature`·`fix`·`refactor`) 하나 = 노션 카드 하나 = 브랜치 하나 = MR 하나. `chore`·`docs`는 카드 없이 MR만 올린다. 카드는 `notion-task-new`·`notion-task-link`·`notion-task-finish`, MR 전 작성자 점검은 `self-review`, 리뷰는 리뷰어 세션의 `peer-review`로 다루고, ID와 절차는 스킬이 `.claude/notion.md`에서 읽는다.

Claude가 먼저 제안하는 때(같은 제안은 세션당 한 번):
- 세션 시작 때 현재 브랜치가 `develop`·`master`가 아니면 → `notion-task-link`
- 할 작업이 정해져 파일을 처음 고치기 직전인데 연결된 카드가 없으면 → `notion-task-new` (`chore`·`docs` 작업, 질문·조사만 하는 세션은 제외)
- 컨텍스트가 거의 찼거나 사용자가 세션을 넘기겠다고 하면 → `notion-task-finish`(인계)
- 구현이 끝나 MR을 올리려 하면 → `self-review`(점검), MR을 만든 직후 → `notion-task-finish`(리뷰)
  - `chore`·`docs`도 카드만 없을 뿐 `self-review`(1줄 요약 포함)를 거친다.
- 상대방이 리뷰를 요청했다고 하면 → `peer-review`

## 코드 주석

- 코드만 봐서는 알 수 없는 **이유**를 주석으로 남긴다: 더 단순한 방법을 쓰지 않은 까닭, 외부 API·도구의 제약 때문에 생긴 우회, 순서나 값이 그래야 하는 근거.
- 코드가 무엇을 하는지 되풀이하는 주석은 쓰지 않는다.
- 근거가 명세서에 있으면 절 번호를 적는다(예: `# 명세서 3.1: 거래정지일은 0으로 채우지 않는다`).
- 한글로, 해당 줄 바로 위에 한두 줄로 쓴다. 길어지면 명세서나 설계 문서에 쓰고 가리킨다.