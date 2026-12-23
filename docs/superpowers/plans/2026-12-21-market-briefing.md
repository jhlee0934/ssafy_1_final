# 시장 하루 뉴스 브리핑 구현 계획 (JMC-100)

**Goal:** `GET /api/news/briefing?market=kr|us`로 시장별 하루 AI 브리핑을 내고, 첫 화면과 피드 맨 위에 보인다.

**Architecture:** `summary.get_summary`의 캐시·잠금·쉼·상한 흐름을 `_generate`로 떼어 종목 요약과 브리핑이 함께 쓴다. 브리핑 입력은 `es.market_rows`(시장 24시간, 01시 회차 끝)를 `es.story_groups(top=8)`로 묶은 것이다.

**Spec:** `docs/superpowers/specs/2026-12-21-market-briefing-design.md`

## Global Constraints

- 매수·매도·저평가·고평가 판정 금지(`summary.BANNED`), 키 값 출력 금지
- 하루 경계 02시 KST(`summary.summary_day`), 창 끝 `es.anchor(now)`
- 브리핑 기준: 서로 다른 기사 `BRIEFING_MIN = 20`건, 이야기 `BRIEFING_STORIES = 8`개, 풀 `BRIEFING_POOL = 3000`
- OpenAI: `max_completion_tokens` 400, 글자 상한 600, `method = "news-briefing@1"`

## Review Focus

- 종목 요약 동작이 리팩터 뒤에도 같다(기존 23개 테스트가 그대로 통과)
- 브리핑과 종목 요약의 캐시 키가 겹치지 않는다(`news-briefing:{market}:{day}`)
- market 값 검증(kr·us 외 400)
- 묶인 이야기가 0개면 OpenAI를 부르지 않는다

---

### Task 1: es 시장 행과 이야기 개수 인자

- Modify: `backend/feed/es.py`
  - `story_groups(rows, top=STORY_TOP)`
  - `market_rows(market, end, pool=BRIEFING_POOL, index=NEWS) -> list[dict]`: `_rows({"term": {"market": market}}, end, pool, index, _STORY_SOURCE)`
- Test: `backend/feed/tests/test_news_summary.py`에 `story_groups(rows, top=8)`가 3개 넘게 돌려주는지 검사

### Task 2: summary 흐름 분리와 브리핑

- Modify: `backend/feed/summary.py`
  - `call_openai(prompt, system=SYSTEM_PROMPT, max_tokens=MAX_TOKENS)`
  - `_generate(key, now, base, fetch, system, max_tokens, max_chars) -> dict`
    - `fetch() -> (prompt, count)`, 기준은 `base["min_count"]`
    - `get_summary`가 이것을 부른다(동작 그대로)
  - `BRIEFING_SYSTEM_PROMPT`, `build_briefing_input(market, rows, names) -> (prompt, count, n_stories)`
  - `get_briefing(market, now) -> dict`: 창은 `es.anchor(now)` 끝 24시간이고, 응답에 `market`이 있다
- Tests:
  - few_articles(20건 미만 / 이야기 0개)
  - 같은 날 한 번 호출
  - 금지어 거절
  - 종목 요약과 다른 캐시 키
  - 프롬프트에 종목 이름이 들어간다

### Task 3: API

- Modify: `backend/feed/views.py` `news_briefing`(AllowAny, market 검증), `backend/config/urls.py` `api/news/briefing`
- Tests: 로그인 없이 200, market=jp는 400

### Task 4: 화면

- Create: `frontend/src/components/MarketBriefing.vue`
  - kr·us를 따로 받아 두 열로 보인다
  - 로딩, 요약, 까닭을 보인다
- Modify:
  - `frontend/src/copy.js`: `BRIEFING_TITLE`, `briefingEmptyText`, `briefingSourceText`(+ `copy.test.js`)
  - `HomeView.vue`: 소개 아래
  - `FeedView.vue`: `.brief` 위
- 확인: `npm test`, `npm run build`, 브라우저로 첫 화면·피드 확인

### Task 5: 명세서

- `docs/spec.md` 4.3 API 표·응답 블록, 5.2 첫 화면·/feed에 브리핑 칸 추가
