# OpenAI 뉴스 요약 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 로그인한 사람이 종목 대시보드·피드를 열 때 그 종목 최근 24시간 기사를 OpenAI로 2~3문장 요약해 보여 주고, 종목마다 하루(02시 KST 경계) 한 번만 만든다.

**Architecture:** 백엔드 `feed/summary.py`가 ES `news`에서 24시간 기사를 읽어 입력을 만들고, `requests`로 OpenAI Chat Completions를 부르고, 결과를 Django 캐시(Redis)에 다음 02시까지 둔다. 새 API `GET /api/instruments/{market}/{symbol}/news-summary`(로그인 필요)가 이를 내보내고, 대시보드 `NewsCard`와 피드 요약 칸이 따로 부른다.

**Tech Stack:** Django REST Framework, django cache(Redis), Elasticsearch, `requests`, Vue 3, `node --test`

**Spec:** `docs/superpowers/specs/2026-12-21-news-llm-summary-design.md`

## Global Constraints

- 요약 문장에 매수·매도·보유 권유, 저평가·고평가, 목표가, 주가 전망·예측, 투자 조언을 쓰지 않는다. 금지어가 든 출력은 버린다(`unavailable`).
- 보내는 것은 종목 이름·시장과 기사 제목·설명뿐이다. 사용자 정보·가격·위험 점수는 보내지 않는다.
- `OPENAI_API_KEY`·`OPENAI_MODEL` 중 하나라도 비면 기능을 끈다(모든 요청 `reason: "unavailable"`, OpenAI 호출 없음). 코드에 기본 모델 이름을 두지 않는다.
- `NEWS_SUMMARY_DAILY_LIMIT` 기본 200. 하루 경계는 02시 KST.
- 24시간 서로 다른 기사(`doc_id`) 5건 미만이면 부르지 않는다(`es.MIN_24H`).
- 입력: `group_titles` 묶음 대표 제목과 건수 + 대표가 아닌 최근 기사 최대 8건의 제목·설명(HTML 태그·엔티티 제거).
- 응답 토큰 상한 300, 요청 시간 초과 15초, 요약 400자 초과는 버린다.
- 키는 응답·로그·예외 메시지에 남기지 않는다. 실패 로그는 상태 코드만.
- 모든 null 경우도 200. 로그인 안 하면 401.
- 코드 주석·화면 문구는 한글, CLAUDE.md '코드 주석' 규칙을 따른다. 화면 문구는 `frontend/src/copy.js`에 둔다.
- 커밋은 `<타입>(<영역>): <요약>` 한글 요약, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- OpenAI가 200인데 `choices`가 비었거나 본문이 JSON이 아님 → 500이 아니라 `unavailable`. (Task 2 `test_malformed_response_is_unavailable`)
- ES가 꺼짐·색인 없음 → 503이 아니라 200 `unavailable`, 대시보드 다른 칸은 그대로. (Task 2 `test_es_down_is_unavailable`)
- 잠금을 잡은 요청이 실패한 뒤 기다리던 요청이 무한정 걸리지 않음(대기 상한 뒤 `unavailable`). (Task 2 `test_waiter_gives_up`)
- 01:59와 02:00 KST 사이 날짜가 바뀌어 새로 만든다. (Task 1 `test_summary_day_boundary`)
- 제목의 `<b>`·`&quot;` 같은 태그·엔티티가 프롬프트에 그대로 들어가지 않음. (Task 1 `test_build_input_strips_html`)

---

### Task 1: 요약 입력·날짜·금지어 (순수 함수)

**Files:**
- Create: `backend/feed/summary.py`
- Test: `backend/feed/tests/test_news_summary.py`

**Interfaces:**
- Consumes: `feed.es.group_titles(rows) -> list[dict]`(대표 `doc_id`, `title`, `count`), `feed.es.KST`
- Produces:
  - `BOUNDARY_HOUR = 2`
  - `summary_day(now: datetime) -> date` — `now`(aware)를 KST로 바꿔 02시 전이면 전날
  - `next_boundary(now: datetime) -> datetime` — 다음 02시 KST(aware)
  - `MAX_EXTRA = 8`
  - `build_input(name: str, market: str, rows: list[dict]) -> tuple[str, int]` — rows는 `top_stories` 조회 결과와 같은 모양(`title`, `description`, `doc_id`, `market`, `symbol`, `published_at`) 최신순. 반환은 (사용자 프롬프트 문자열, 서로 다른 doc_id 수)
  - `BANNED: tuple[str, ...]`, `violates(text: str) -> bool`

- [ ] **Step 1: 실패하는 테스트 작성** (`django.test.SimpleTestCase`)
  - `test_summary_day_boundary`: `2026-12-21 01:59 KST` → `date(2026,12,20)`, `02:00 KST` → `date(2026,12,21)`; `next_boundary(01:59 KST) == 02:00 같은 날`, `next_boundary(02:00) == 다음 날 02:00`
  - `test_build_input_counts_distinct_docs`: 같은 `doc_id` 두 행(종목 두 개) + 다른 기사 4건 → count 5
  - `test_build_input_stories_then_extra`: 같은 이야기 제목 3건 + 다른 기사 10건 → 문자열에 대표 제목과 `3건`이 있고, 추가 기사는 8건만(대표 doc_id는 추가 목록에서 빠짐)
  - `test_build_input_strips_html`: 제목 `"<b>삼성</b> &quot;HBM&quot;"` → 프롬프트에 `<b>`·`&quot;` 없음, `"HBM"` 있음
  - `test_violates`: `"매수 의견이 늘었다"`·`"저평가 구간"`·`"목표가 상향"` → True, `"실적 발표가 있었다"` → False

- [ ] **Step 2: 실패 확인**
  Run: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test feed.tests.test_news_summary -v 2`
  Expected: ImportError(`feed.summary` 없음)

- [ ] **Step 3: `backend/feed/summary.py`에 위 함수 구현**
  HTML 정리는 `html.unescape` + 태그 정규식. `BANNED`에는 최소 `매수, 매도, 저평가, 고평가, 목표가, 추천, 사야, 팔아야, 상승 여력, 하락 여력, 투자 의견`.

- [ ] **Step 4: 통과 확인** — 같은 명령, Expected: OK

- [ ] **Step 5: 커밋** `feat(backend): 뉴스 요약 입력·하루 경계·금지어 검사 추가`

### Task 2: OpenAI 호출과 하루 캐시

**Files:**
- Modify: `backend/feed/summary.py`, `backend/config/settings.py`
- Modify: `backend/feed/es.py` (24시간 기사 행을 돌려주는 함수 분리)
- Test: `backend/feed/tests/test_news_summary.py`

**Interfaces:**
- Consumes: Task 1 함수들, `feed.es.search`, `feed.es.FeedUnavailable`, `feed.es.news_row`
- Produces:
  - `feed.es.recent_rows(market: str, symbol: str, now: datetime, pool: int = STORY_POOL, index: str = NEWS) -> list[dict]` — `_stories`가 쓰던 조회를 떼어 낸 것. `_stories`도 이걸 쓰게 고친다
  - settings: `OPENAI_API_KEY = env("OPENAI_API_KEY", "")`, `OPENAI_MODEL = env("OPENAI_MODEL", "")`, `NEWS_SUMMARY_DAILY_LIMIT = int(env("NEWS_SUMMARY_DAILY_LIMIT", "200"))`
  - `class SummaryUnavailable(Exception)`
  - `call_openai(prompt: str) -> str` — `POST https://api.openai.com/v1/chat/completions`, `model=settings.OPENAI_MODEL`, `max_tokens=300`, `timeout=15`, 시스템 프롬프트 `SYSTEM_PROMPT`(설계 문서 '프롬프트와 검사'). HTTP 오류·시간 초과·빈 `choices`·JSON 아님 → `SummaryUnavailable`(메시지에 키 없음)
  - `get_summary(market: str, symbol: str, name: str, now: datetime) -> dict` — 반환 `{summary, reason, count, from, to, generated_at, model, method: "news-summary@1"}`; `reason`은 `None | "few_articles" | "daily_limit" | "unavailable"`
  - 캐시 키: `news-summary:{market}:{symbol}:{summary_day}`, 잠금 `...:lock`(60초, `cache.add`), 실패 쉼 `...:backoff`(600초), 호출 수 `news-summary:calls:{summary_day}`
  - 만료: 성공·`few_articles`·`daily_limit`은 `next_boundary(now) - now`, `unavailable`은 캐시하지 않고 backoff만
  - 잠금을 못 잡으면 0.5초 간격으로 최대 `LOCK_WAIT = 8`초 캐시를 다시 읽고, 그래도 없으면 `unavailable`

- [ ] **Step 1: 실패하는 테스트 작성** (`TestCase`, `override_settings(OPENAI_API_KEY="k", OPENAI_MODEL="m", NEWS_SUMMARY_DAILY_LIMIT=2, CACHES=locmem)`, `mock.patch("feed.summary.call_openai")`, `mock.patch("feed.es.recent_rows")`)
  - `test_few_articles_no_call`: 4건 → `reason == "few_articles"`, 호출 0
  - `test_same_day_calls_once`: 6건, 두 번 `get_summary` → 호출 1, 둘 다 같은 `summary`
  - `test_next_day_calls_again`: 같은 종목 `now`를 다음 날 02:00으로 → 호출 2
  - `test_banned_output_not_cached`: 출력 `"매수 의견이 많다"` → `unavailable`; 바로 다시 불러도 backoff로 호출 1
  - `test_too_long_not_cached`: 401자 출력 → `unavailable`
  - `test_daily_limit`: 상한 2, 서로 다른 종목 3개 → 세 번째 `daily_limit`, 호출 2
  - `test_missing_key_disables`: `OPENAI_MODEL=""` → `unavailable`, 호출 0
  - `test_es_down_is_unavailable`: `recent_rows`가 `FeedUnavailable` → `unavailable`
  - `test_malformed_response_is_unavailable`: `call_openai` 대신 `requests.post`를 패치해 `{"choices": []}`와 JSON 아닌 본문 → `unavailable`, 예외가 밖으로 나오지 않음
  - `test_waiter_gives_up`: 잠금 키를 미리 `cache.add`, `LOCK_WAIT`를 0.1로 패치 → `unavailable`, 호출 0

- [ ] **Step 2: 실패 확인** — Task 1 명령, Expected: 새 테스트 FAIL
- [ ] **Step 3: 구현** (`es.recent_rows` 분리 후 `_stories`가 그것을 쓰는지 기존 `test_digest` 통과로 확인)
- [ ] **Step 4: 통과 확인** — `manage.py test feed` 전체, Expected: OK
- [ ] **Step 5: 커밋** `feat(backend): OpenAI 뉴스 요약 호출과 하루 캐시 추가`

### Task 3: news-summary API

**Files:**
- Modify: `backend/feed/views.py`, `backend/config/urls.py`
- Test: `backend/feed/tests/test_news_summary.py`

**Interfaces:**
- Consumes: `get_summary(...)`, 기존 `get_instrument(market, symbol)`(없으면 404)
- Produces: `instrument_news_summary(request, market, symbol)` — `@permission_classes([IsAuthenticated])`, `path("api/instruments/<str:market>/<str:symbol>/news-summary", ...)`. 응답은 `get_summary` 반환 그대로(200)

- [ ] **Step 1: 실패하는 테스트**
  - `test_requires_login`: 로그인 안 함 → 401
  - `test_unknown_instrument_404`
  - `test_returns_summary`: `get_summary` 패치 → 200, `method == "news-summary@1"`, `summary` 그대로
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 뷰·URL 추가**
- [ ] **Step 4: `manage.py test feed` 통과 확인**
- [ ] **Step 5: 커밋** `feat(backend): 종목 뉴스 요약 API 추가`

### Task 4: 화면 (대시보드·피드)

**Files:**
- Modify: `frontend/src/copy.js`, `frontend/src/components/stocks/NewsCard.vue`, `frontend/src/views/StockDashboardView.vue`, `frontend/src/views/FeedView.vue`
- Test: `frontend/src/copy.test.js`

**Interfaces:**
- Consumes: `GET /instruments/{m}/{s}/news-summary` 응답, `useAuthStore().user`
- Produces (copy.js):
  - `NEWS_SUMMARY_LOADING = '요약 만드는 중…'`
  - `newsSummarySourceText(s) -> string` → `` `기사 ${s.count}건 기준 · ${M/D} ${HH}시 요약 · AI 요약, 원문을 확인하세요` `` (`generated_at` KST)
  - NewsCard prop `newsSummary: Object | 'loading' | null`

- [ ] **Step 1: 실패하는 테스트** (`copy.test.js`)
  - `newsSummarySourceText({count: 42, generated_at: '2026-12-21T00:05:00Z'})` → `'기사 42건 기준 · 12/21 09시 요약 · AI 요약, 원문을 확인하세요'`
- [ ] **Step 2: 실패 확인** — `cd frontend && npm test`, Expected: FAIL
- [ ] **Step 3: 구현**
  - 대시보드: `user`가 있을 때만 digest와 같이 `api(`${base}/news-summary`)`를 따로 부르고(`turn.isLatest` 확인), 부르는 동안 `'loading'`, 실패·`summary` null이면 `null`
  - NewsCard: 뉴스 칸 맨 위, digest 문장보다 먼저. `'loading'`이면 작은 회색 `NEWS_SUMMARY_LOADING`, 객체면 요약 본문 + 출처 줄(작은 회색), null이면 아무것도 없음
  - 피드: `feed.summary.busy` 종목마다 news-summary를 따로 불러 그 종목 줄 아래 요약 한 단락(요약 없는 종목은 생략). 피드 목록 렌더링은 기다리지 않는다
    - (2026-12-21 바뀜) 구현 중 사용자 결정으로 대시보드·피드 모두 요약 자리를 늘 두고 요약이 없으면 까닭을 쓴다. 명세서 5.2·5.4 참고
- [ ] **Step 4: `npm test` 통과, `npm run build` 성공 확인**
- [ ] **Step 5: 커밋** `feat(frontend): 대시보드·피드에 AI 뉴스 요약 표시 추가`

### Task 5: 문서와 실제 확인

**Files:**
- Modify: `docs/spec.md`(4.3 표·digest 설명, 4.4 summary, 4.6, 5.2 `/feed`, 5.4), `.env.example`

- [ ] **Step 1: 명세서 고침** — 4.3의 "LLM 요약은 쓰지 않는다" 문장을 news-summary로 대체한다는 설명으로 바꾸고 API 표에 news-summary 행 추가(응답·reason·하루 02시 경계·로그인), 4.4 busy 요약, 4.6에 서버 키 요약이 별도로 있음을 한 줄, 5.2·5.4 요약 줄 위치·문구
- [ ] **Step 2: `.env.example`에 `OPENAI_API_KEY=`, `OPENAI_MODEL=`(저렴한 소형 모델 이름을 넣는다는 주석), `NEWS_SUMMARY_DAILY_LIMIT=200` 추가**
- [ ] **Step 3: 실제 키로 확인** — `.env`에 `OPENAI_MODEL`을 넣고 backend 컨테이너를 다시 띄운 뒤(`docker compose ... --profile service up -d backend`), 로그인 세션으로 기사 많은 종목 두 개(예: `kr/005930`, `us/AAPL`)의 news-summary를 불러 문장·금지어·소요 시간을 확인하고, 같은 종목을 다시 불러 캐시로 즉시 오는지 확인
- [ ] **Step 4: 커밋** `docs: 뉴스 요약 명세서와 env 예시 추가`
