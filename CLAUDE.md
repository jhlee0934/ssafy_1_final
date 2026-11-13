# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트

포트폴리오 리밸런싱·추천 사이트(SSAFY 파이널). 주가 대신 **변동성 예측으로 포트폴리오 위험을 평가**한다.
- 종목별 위험 점수(5갈래)와 포트폴리오 위험도를 산출한다.
- 리밸런싱 조정안, 분산을 보완할 종목, 관련 공시를 추천한다.
- 계획된 스택은 Vue, Django(Channels), Kafka, Flink, Spark, Elasticsearch, Airflow, Kibana, HDFS다. 배치 경로와 실시간 경로가 Django에서 만난다. 전체 그림은 `docs/architecture.html`에 있다.
- 현재 코드는 `pipelines/collect/`의 데이터 수집 스크립트뿐이다. 나머지 폴더는 `.gitkeep`만 있는 빈 뼈대다. 폴더별 역할은 `README.md`에 있고, 출처별 출력 표는 `pipelines/collect/README.md`에 있다.
- 제안서는 `docs/spec.md`(약 300줄)에 있다. 세션 시작 때 읽지 않고, 기능 범위·위험 점수와 변동성 모델 정의·화면과 알림 요구를 판단할 때 해당 `##` 섹션만 읽는다.
- 제안서와 달리 **미국 주식도 1차 범위에 넣어** 함께 수집한다. 종목·재무·공시는 SEC EDGAR와 Nasdaq Trader, 주가는 KIS 해외시세에서 받는다.

**새 코드를 둘 곳**
- 수집 스크립트(일회성·배치 호출) → `pipelines/collect/`, 상시 실행되는 Kafka 프로듀서 → `pipelines/stream/`
- Airflow DAG → `pipelines/dags/`. DAG는 collect 스크립트를 호출만 하고 수집 로직을 다시 쓰지 않는다.
- Spark 배치 → `pipelines/spark/`, Flink 잡 → `pipelines/flink/`
- 모델 실험(기준선 비교, 워크포워드 검증) → `model/`. 서비스에 쓰는 학습·예측은 검증이 끝난 뒤 `pipelines/spark/`로 옮긴다.
- Docker Compose와 Kafka·ES·Kibana·HDFS 설정 → `infra/`
- 폴더에 실제 파일이 생기면 `.gitkeep`을 지운다.

노션: [프로젝트 홈](https://app.notion.com/p/4176e11db4448176a1a1d4b04c8c7eeb)(작업 보드, 세션 로그, 기록 방법), [docs](https://app.notion.com/p/docs-40d6e11db4448033af80caaf1ea50fa5)(제안서, 시안)
원격 저장소는 GitLab(lab.ssafy.com)이다. 2인 프로젝트이며 아래 브랜치·커밋 규칙을 따른다.

## 진행 현황 (2026-11-13 기준)

수집 데이터는 약 4.7GB이고 `data/raw/`에 있다(git 제외).

| 데이터 | 상태 |
|---|---|
| ECOS 7계열 (기준금리, CD91, 국고채 3·10년, 원달러, KOSPI, KOSDAQ; 2010~) | ✅ |
| DART 기업목록·개황 (종목코드 보유 4,013개) | ✅ |
| DART 공시 목록 A·B (2015-01 ~ 2026-11-06, 235,941건) | ✅ |
| DART 희석성 이벤트 | ✅ 상장사 원공시 8,995건 (유상증자 4,146, CB 4,116, EB 421, BW 312) |
| DART 분기 재무 (2,631개사, 225만 행) | ✅ 2026 Q3는 41개사뿐 (11/17 이후 다시 받기) |
| 관세청 HS8542 수출입 (2009~2026) | ✅ |
| 미국 종목 마스터 (보통주 5,616개, CIK 매칭 5,598개) | ✅ |
| FRED 10계열 | ✅ |
| SEC 재무 facts (5,414개사, 443만 행), 공시 이력 88만 건, 위험 이벤트 | ✅ |
| KIS 미국 ETF 12개 | ✅ |
| KIS 국내 일봉 (보통주 2,588개, 스팩 제외, 2016~) | ✅ 재시도 후 실패 0 |
| KIS 미국 일봉 (KIS 거래소 코드가 있는 보통주 5,606개, 2016~) | ✅ 재시도 후 실패 0, 빈 파일 11개(KIS 데이터 없음) |
| 뉴스 | ❌ 네이버 키 대기 |
| KRX 국내 시세·종목 기본정보 | ❌ KRX 승인 대기 |

`data/`, `.env`, `.venv`가 없으면 README의 '환경 준비'를 따르도록 사용자에게 안내한다.

**다음 할 일** (우선순위 순)
1. **11/17 이후:** `kr_dart.py financials`를 다시 돌려 2026 Q3 분기보고서를 채운다.
2. **KRX:** 마이페이지에서 API 이용 승인을 확인한 뒤 `kr_krx.py`를 작성한다. 종목 기본정보를 받고 일별 시세를 KIS와 교차 검증한다.
3. **뉴스:** NAVER API HUB 키를 발급받은 뒤 `kr_news.py`를 작성한다. 하루 25,000회 한도이므로 보유·관심 종목은 1시간마다, 나머지는 하루 1~2회 받는다.
4. **일봉 증분 갱신:** 최신 일자만 이어 붙이는 모드를 만든다.
5. **제안서 수정:** 미국 주식을 1차 범위에 넣고, 네이버 API HUB 변경을 반영한다.
6. **프로젝트 뼈대:** 빈 폴더는 만들어 두었다. `backend/`에 Django, `frontend/`에 Vue 프로젝트를 초기화하고, `infra/`에 Docker Compose(프로필 batch·realtime·service)를 작성한다.
7. **변동성 모델:** ML 레포의 `src/features.py`, `src/models.py`를 재사용할 수 있는지 검토한다.

## 브랜치·커밋 규칙

**브랜치**
- `master`: 발표·배포용. 안정된 상태만 둔다.
- `develop`: 두 사람의 작업을 합치는 곳.
- `master`·`develop`에는 직접 푸시하지 않는다. `develop`에서 작업 브랜치를 따서 MR로 합친다. `develop` → `master`는 발표 직전처럼 안정됐을 때만 MR로 올린다.
- 작업 브랜치 이름은 `종류/영역-내용`(소문자, 하이픈)이다. 예: `feature/backend-portfolio-api`, `fix/collect-ticker-na`.
  - 종류: `feature`, `fix`, `refactor`, `docs`, `chore`
  - 영역: `collect`, `backend`, `frontend`, `infra`, `model`, `docs`
- 한 브랜치는 한 사람만 쓴다.

**커밋 메시지** (Conventional Commits, 타입·영역은 영어, 요약은 한글)

```
<타입>(<영역>): <무엇을 했는지 짧게>

<왜 바꿨는지 (필요할 때만)>
```

- 타입: `feat` 기능 추가, `fix` 버그 수정, `refactor` 구조 변경(동작 동일), `docs` 문서, `chore` 설정·의존성, `test` 테스트, `style` 포맷만
- 요약은 "~추가", "~수정"으로 끝내고 마침표를 찍지 않는다. 영역이 저장소 전체면 생략한다(`chore: ...`).
- 한 커밋에는 한 가지 일만 담는다.
- Jira 이슈가 있으면 요약 끝에 이슈 키를 붙인다.
- 예: `feat(collect): KIS 일봉 증분 갱신 모드 추가`, `chore: requirements.txt 한글 주석 제거`

**MR**
- MR 제목도 커밋 형식을 따른다. 병합할 때 Squash commits를 켜고, 병합한 브랜치는 삭제한다.
- 올리기 전에 `git pull --rebase origin develop`으로 충돌을 먼저 해결한다.
- 상대방이 훑어보고 병합한다.

**GitLab 설정으로 강제되지 않는다.** 두 사람 모두 Developer 권한이라 Settings에 들어갈 수 없다. 그래서 `develop` 보호, 기본 브랜치 변경, Squash 기본값을 설정할 수 없고, 위 규칙은 약속으로 지킨다.
- 저장소 기본 브랜치가 `master`라서 MR 대상도 기본으로 `master`가 잡힌다. MR을 만들 때 대상이 `develop`인지 반드시 확인한다.
- Claude가 MR을 만들 때는 푸시 옵션으로 대상을 지정한다:
  `git push -u origin <브랜치> -o merge_request.create -o merge_request.target=develop -o merge_request.remove_source_branch -o merge_request.title="<커밋 형식 제목>"`
- 병합 화면에서 Squash commits와 Delete source branch 체크박스를 직접 켠다.
- Claude는 `develop`·`master`에 직접 `git push`하지 않는다. 막혀 있지 않아도 마찬가지다.

## 스킬

`.claude/settings.json`에 플러그인 3개가 등록되어 있다. 폴더를 신뢰하면 각자 설치 안내가 뜬다.

- **ponytail**: 기본 강도는 `/ponytail lite`. 새로 짜기 전에 기존 코드·표준 라이브러리·설치된 의존성부터 확인한다. MR을 올리기 전에 `/ponytail-review`로 diff를 점검한다.
  - 예외: 시장(`kr`/`us`)·통화 구분 필드와 출처별 수집 어댑터 구조는 의도된 설계이므로 줄이지 않는다.
- **superpowers**: 계획 수립(brainstorming, writing-plans)과 디버깅(systematic-debugging, verification-before-completion)에만 쓴다. 테스트 설정이 없으므로 test-driven-development는 사용자가 요청할 때만 쓴다. worktree·병렬 서브에이전트 스킬은 쓰지 않는다.
- **interfaces (jakub.kr)**: `frontend/` 작업에만 쓴다. 주로 `/better-ui`, `/better-accessibility`, `/better-writing`, `/interface-review`, `/state-machine`을 쓴다. `/afk`와 `/teardown`은 쓰지 않는다.
- 스킬 지시가 이 파일의 규칙(브랜치·커밋, 데이터 출처, 금지 표현)과 충돌하면 이 파일을 따른다.

## 노션 작업 흐름

작업 하나 = 노션 카드 하나 = 1회용 브랜치 하나 = MR 하나. 저장소의 `.claude/skills/`에 있는 스킬 세 개로 카드를 다룬다.
칸반은 **작업 전 → 작업 중 → 리뷰 → 완료** 네 단계다. 카드가 옮겨 갈 때마다, 세션을 넘길 때마다 그 세션의 작업 요약을 세션 로그에 자동으로 남기고, 이 기록을 나중에 포트폴리오에 쓴다.

| 시점 | 스킬 | 카드 상태 | 세션 기록 |
|---|---|---|---|
| 새 작업 시작(브랜치를 따는 때) | `notion-task-new` | 새 카드 → 작업 중 | 카드 본문에 목표 |
| 컨텍스트가 차서 새 세션으로 이어감 | `notion-task-finish`(인계) 후 새 세션에서 `notion-task-link` | 작업 중 유지 | 이어서 할 일 포함 |
| 기존 카드로 작업 시작 | `notion-task-link` | 작업 전 → 작업 중 | 이전 기록을 읽음 |
| MR 올린 직후 | `notion-task-finish`(리뷰) | 작업 중 → 리뷰 | 작업 요약 |
| 리뷰에서 수정 요청 | `notion-task-finish`(되돌림) | 리뷰 → 작업 중 | 지적 사항 |
| 리뷰·병합 확인 후 | `notion-task-finish`(완료) | 리뷰 → 완료 | 리뷰·병합 결과 |

- 리뷰는 담당자가 아닌 **다른 사람**이 한다. 담당자 본인이 리뷰·병합한 카드는 완료로 넘기지 않는다.
- 세션이 길어 서로 독립적으로 병합할 덩어리가 둘 이상이 되면 카드를 나누자고 제안한다(자동으로 나누지 않는다). 기록은 주제별로 항목을 나눈다.

**Claude가 먼저 제안하는 때**
- 세션을 시작했는데 현재 브랜치가 `develop`·`master`가 아니면, 그 브랜치가 적힌 카드를 찾아 `notion-task-link`를 제안한다.
- 할 작업이 정해져 파일을 처음 고치기 직전인데 연결된 카드가 없으면 `notion-task-new`를 제안한다. 질문·조사만 하는 세션에서는 제안하지 않는다.
- 컨텍스트가 거의 찼거나 사용자가 세션을 넘기겠다고 하면 `notion-task-finish`(인계)를 제안한다.
- MR을 만든 직후에는 `notion-task-finish`(리뷰)를 제안한다.
- 제안은 한 세션에 같은 내용으로 한 번만 한다.

**ID**
- 프로젝트 홈(기록 방법 포함): `4176e11d-b444-8176-a1a1-d4b04c8c7eeb`
- 작업 보드: `collection://4cc0b6ca-5861-41e8-a982-3a8417acf188` (상태: 작업 전 / 작업 중 / 리뷰 / 완료, 번호 JMC-n)
- 세션 로그: `collection://bc318c05-3a74-46c6-8af7-05efaafab183`

**담당자** (git 이메일 → 노션 사용자)

| git 이메일 | 노션 사용자 | 노션 ID |
|---|---|---|
| `wjdgns0934@naver.com`, `wjdgns0934@gmail.com` | 정훈 이 | `e4b8020d-7393-4a0d-a327-6e29a3a57c7f` |
| `koreaperson88@gmail.com` | 지환 강 | `1baa4fed-68f9-4f45-8687-a86223c52fde` |

**영역** (브랜치 영역 → 노션 영역): `collect`→수집, `backend`→백엔드, `frontend`→프론트, `infra`→인프라, `model`→ML, `docs`→기획

## 금융 용어

화면에 나오는 금융 용어는 마우스 오버·탭·키보드 포커스로 쉬운 설명을 띄운다.
- 원본은 노션 [금융 용어집](https://app.notion.com/p/fb710ec1d67a45aeb9ff1f2d2d4baf5c) DB(데이터 소스 `collection://d2ca1131-3cc1-41fb-abcc-29e025d08db9`)다. 배포용 사본은 `frontend/src/glossary/terms.json`이다.
  - 사용자가 "용어 동기화"를 요청하면 상태가 '검토 완료'인 행만 읽어 JSON을 다시 만든다. JSON을 직접 고치지 않는다.
  - JSON 필드는 노션 속성과 1:1이다: 키→`id`, 용어→`term`, 쉬운 설명→`short`, 자세한 설명→`detail`, 주의 문구→`caution`, 관련 용어→`related`(배열).
- 화면 문구에 새 금융 용어가 나오면 용어집에 있는지 확인하고, 없으면 추가를 제안한다.
- 설명은 판정 없이 사실만 쓴다. '저평가·고평가', '사라·팔아라' 같은 표현은 쓰지 않는다.

## 실행

테스트·린트·빌드 설정은 없다. 수집 스크립트는 시스템 Python이 아니라 저장소 루트의 `.venv`로 실행한다(만드는 법은 README).

```bash
cd pipelines/collect
export PYTHONIOENCODING=utf-8      # Windows 콘솔(cp949)에서 한글 로그가 깨지지 않게
../../.venv/Scripts/python kr_ecos.py
../../.venv/Scripts/python kr_dart.py {corps|disclosures|financials|events|all}
../../.venv/Scripts/python us_symbols.py
../../.venv/Scripts/python us_fred.py
../../.venv/Scripts/python us_sec.py all
../../.venv/Scripts/python kis_prices.py {kr|us_etf|us|all|retry}   # 실측 국내 약 9시간, 미국 약 5.5시간
```

긴 작업은 백그라운드로 돌리고 `>> ../../data/raw/kis_*.log` 같은 로그 파일에 남긴다. 모든 스크립트는 **이어받기**를 지원한다. 같은 명령을 다시 실행하면 이미 받은 파일·조각은 건너뛴다. 단, 건너뛰는 기준이 스크립트마다 다르다.
- `kis_prices.py`: 종목 파일이 있으면 통째로 건너뛴다. 그래서 다시 실행해도 최신 일자가 붙지 않는다. 증분 갱신 모드는 아직 없다.
- `kr_dart.py`: 공시는 최근 7일에 걸친 분기 조각을, 재무는 최근 2개 연도(올해·작년)를 항상 다시 받는다.
- `us_sec.py`: 벌크 zip은 크기가 같으면 다시 받지 않는다.

관세청 HS8542 수출입(`data/raw/kr/customs/`)은 공공데이터포털에서 받은 파일을 복사해 둔 것이다. 이 데이터를 만드는 스크립트는 없다.

## 수집 구조

- 스크립트는 출처별로 하나씩이다. 나중에 Airflow DAG 태스크로 옮기기 위해서다. 공통 기능은 `common.py`에 있다.
  - `load_env()`: 루트 `.env`를 직접 파싱한다(python-dotenv 미사용).
  - `raw_dir(market, source)`: `data/raw/{kr|us}/{source}/`를 돌려준다.
  - `session()`: 재시도가 붙은 requests 세션.
  - `RateLimiter`: 스레드 안전.
  - `write_meta()`: 각 폴더의 `_meta.json`에 키를 병합한다.
- 출력은 전부 `data/raw/` 아래로 간다. git에서 제외되며, 종목별 CSV이거나 큰 표는 `.csv.gz`다. `_`로 시작하는 파일은 메타 파일이다(`_meta.json`, `_universe.csv`, `_failed.csv`).
- 스크립트 사이 의존 순서:
  - `kr_dart.py corps`가 만든 `company_info.csv`(corp_cls Y=코스피, K=코스닥)가 국내 KIS 유니버스가 된다.
  - `us_symbols.py`의 `universe.csv`와 `us_sec.py`의 `facts_major.csv.gz`(Assets)가 미국 KIS 유니버스와 수집 순서를 정한다.
- `kis.py`가 KIS 클라이언트다.
  - 토큰은 `data/.kis_token.json`에 24시간 캐시된다.
  - 시세 조회 TR만 쓴다: 국내 `FHKST03010100`, 해외 `HHDFS76240000`.
- `kis_prices.py`는 스레드 8개로 돌린다. 실패 종목은 `_failed.csv`에 바로 기록된다.
  - `us` 단계가 끝나면 `retry("kr")`, `retry("us")`가 자동으로 실행된다.
  - retry 대상은 "유니버스 중 파일이 없는 종목"이다.

## 지켜야 할 규칙과 함정

- **데이터 출처는 공식 API·공개 파일만** 쓴다: KRX, DART, ECOS, KIS, SEC EDGAR, Nasdaq Trader, FRED, 공공데이터포털. yfinance·pykrx·FinanceDataReader 같은 비공식 수집은 쓰지 않는다.
- **KIS는 실전 앱키**다(`KIS_IS_PAPER=false`). 시세 조회만 하고 주문 API는 절대 호출하지 않는다.
- `.env`, `data/`, `.kis_token.json`은 커밋하지 않는다. 키 값을 출력하지 않는다.
- `SEC_USER_AGENT`는 SEC 규정에 따라 "이름 이메일" 형식이다.
- KIS 한도 초과 응답:
  - **HTTP 500 + `EGW00201`**로 돌아온다. urllib3의 상태코드 재시도를 끄고 `kis.get()`에서 직접 재시도한다.
  - 설정은 초당 10회지만 실제로는 초당 약 4회에서 막힌다.
  - `OPSQ1002 SESSION FULL`도 일시 오류다.
- 티커 CSV는 `keep_default_na=False`로 읽는다. 그러지 않으면 미국 티커 `NA`가 결측값이 된다.
- KIS 미국 심볼에서 클래스주는 `/`로 쓴다(`BRK/B`). 파일명에서는 `/`와 `.`을 `_`로 바꾼다.
- DART 공시:
  - 정정·첨부 공시(`[기재정정]` 등)와 비상장 제출사가 섞여 있다.
  - 위험 이벤트는 `events_dilution.csv`의 `listed & ~is_correction` 행만 쓴다.
  - DART 재무는 2015년 Q1~Q3를 API에서 제공하지 않는다.
- SEC 공모 이벤트는 424B1·424B4·424B5만 센다. 424B2(은행 구조화채권)는 제외한다.
- 유니버스는 국내·미국 모두 **현재 상장 종목 기준**이다(생존 편향). 상장폐지 종목은 없다.
- 미국 수집 순서는 SEC Assets 큰 순서다. 일본·한국 기업은 자산이 엔·원화 단위라 앞쪽에 몰리지만 수집 순서에만 영향이 있다.
- SMH ETF는 1,736일치뿐이다. 반도체 지표는 SOXX를 쓴다.
- FRED 하이일드 스프레드는 최근 3년, S&P500은 최근 10년만 제공한다.
- SEC `submissions`는 recent 블록 한계 때문에 공시가 많은 대형사는 2015년까지 채워지지 않을 수 있다.

## API 키 상태와 막혀 있는 것

`.env` 항목은 `.env.example`을 따른다. KIS 계좌번호(`KIS_ACCOUNT_NO`)는 비워 둔다.

| 키 | 상태 |
|---|---|
| `DART_API_KEY`, `ECOS_API_KEY`, `DATA_GO_KR_KEY`, `SEC_USER_AGENT` | ✅ 동작 |
| `KIS_APP_KEY`, `KIS_APP_SECRET` | ✅ 실전 키 |
| `KRX_API` | ⚠️ 키는 유효하지만 서비스별 이용 승인 대기 (401 `Unauthorized API Call`) |
| `NAVER_CLIENT_ID/SECRET` | ❌ 개발자센터 키라 검색 권한이 없다(024). NAVER API HUB에서 다시 발급해야 한다 |

**네이버 뉴스:** 검색 API가 NCP NAVER API HUB로 옮겨졌다. 발급은 나중에 하기로 했다.
- 발급 절차: ncloud.com 가입(카드 등록이 필요할 수 있음) → 콘솔 → Application Services → NAVER API HUB 이용 신청 → Application 등록 후 검색 선택 → 인증 정보에서 Client ID·Secret 확인
- 엔드포인트: `GET https://naverapihub.apigw.ntruss.com/search/v1/news`
- 헤더: `X-NCP-APIGW-API-KEY-ID` / `X-NCP-APIGW-API-KEY`
