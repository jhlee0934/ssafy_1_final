# AI 종목 해설·포트폴리오 진단 구현 계획 (JMC-104)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 종목 AI 해설 API와 포트폴리오 AI 진단 API를 만들고, 뉴스 요약·브리핑과 함께 쓰는 LLM 문장 생성 틀(권유형 금지어, 줄 빼기, 규칙 문장 대체)로 묶는다.

**Architecture:** `feed/summary.py`의 `_generate`에 `finish`(답 다듬기)·`fallback`(실패 때 줄 결과)·`fallback_ttl` 인자를 더해 네 기능이 잠금·쉼·하루 상한·캐시를 함께 쓴다. 서버가 숫자가 든 사실 글을 만들어 LLM에 주고, 답은 줄마다 금지어·숫자 검사를 거친다. 해설은 `feed/commentary.py`, 진단은 `risk/diagnosis.py`.

**Tech Stack:** Django REST Framework, Django cache(Redis, 테스트는 locmem), OpenAI Chat Completions(`call_openai` 그대로), PostgreSQL

**Spec:** `docs/superpowers/specs/2026-12-22-ai-commentary-diagnosis-design.md` (명세서 `docs/spec.md` 4.3·4.6도 함께 읽는다)

## Global Constraints

- 테스트 실행: `cd backend && POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py test <모듈> -v 2` (Postgres 컨테이너가 떠 있어야 한다)
- 금지어 `BANNED`(공용, 순서 무관): 저평가, 고평가, 목표가, 목표주가, 목표 주가, 상승 여력, 하락 여력, 투자 의견, 투자의견, 비중 확대, 비중 축소, 주가 전망, 주가 예측, 반등할 것, 상승할 것, 하락할 것, 오를 것, 떨어질 것, 매수하세요, 매도하세요, 매수 추천, 매도 추천, 매수 의견, 매도 의견, 매수를 권, 매도를 권, 사세요, 파세요, 사야, 팔아야, 추천합니다, 추천드립니다. '매수'·'매도'·'추천' 낱말 하나만으로는 막지 않는다.
- `NEWS_SUMMARY_DAILY_LIMIT` 기본 1000. 네 기능이 카운터 `news-summary:calls:<summary_day>` 하나를 함께 센다.
- method: `news-summary@1`, `news-briefing@1`(그대로), `commentary@1`, `diagnosis@1`
- throttle: `commentary` 60/hour, `diagnosis` 30/hour(사용자별). 캐시 적중은 세지 않는다(news-summary 뷰와 같은 방식).
- 규칙 문장 결과(키 없음·쉼·실패·상한)는 해설·진단에서 10분(`RULE_TTL = 600`) 캐시한다. LLM 결과와 '모든 줄이 걸려 바꾼 규칙 결과'는 주 키 만료(`EXPIRE = 8 * 86400`)까지.
- 화면 문장 원칙(명세서 1장): 권유·판정 문장 금지. 조정안 문장은 '낮춥니다·높입니다·새로 …로 잡습니다' 서술형만.
- 코드 주석은 이유만, 한글, 근거가 명세서에 있으면 절 번호(CLAUDE.md '코드 주석').
- 커밋: `<타입>(backend): <한글 요약>` + 빈 줄 + `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. 구현이 명세서와 달라지는 커밋은 명세서도 같은 커밋에서 고친다.

## Review Focus

1. 뉴스 검색 서버가 꺼진 채 종목 해설을 열면 뉴스 사실만 빠지고 해설은 나온다 → Task 3 `test_es_down_drops_news_fact`
2. 저장한 보유 종목의 시세가 끊겨 평가가 `ValidationError`를 내면 진단은 500이 아니라 `reason: "invalid_holdings"` → Task 4 `test_invalid_holdings_reason`
3. LLM이 숫자를 쉼표·소수로 다르게 쓰거나(12.3 ↔ 12.34, 1,234) 부호를 붙여도 같은 숫자면 통과, 없는 숫자면 그 줄만 빠진다 → Task 3 `test_numbers_ok`
4. 같은 저장본이라도 사용자가 투자성향을 바꾸면 진단을 새로 만든다 → Task 4 `test_key_changes_with_profile`
5. 로그인하지 않은 요청은 OpenAI를 부르지 않고 401/403 → Task 3·4 뷰 테스트

---

### Task 1: 공용 생성 틀 일반화 (뉴스 요약 동작 그대로)

**Files:**
- Modify: `backend/feed/summary.py`
- Test: `backend/feed/tests/test_news_summary.py`

**Interfaces:**
- Produces:
  - `_generate(key: str, now: datetime, base: dict, fetch, system: str, max_tokens: int, max_chars: int, expire: int, *, finish=None, fallback=None, fallback_ttl: int | None = None) -> dict`
  - `fetch() -> tuple[str, dict, str | None]`: (프롬프트, `base`에 덧붙일 값, 부족 까닭 또는 None). 까닭이 있으면 `{**base, **extra, "reason": 까닭}`을 `min(FEW_ARTICLES_TTL, expire)` 캐시하고 끝.
  - `finish(text: str) -> dict | None`: 성공 결과에 덧붙일 값. None이면 '남는 줄 없음' → `fallback("unavailable", base)`를 주 키에 `expire` 캐시. 기본값은 지금 동작(`{"summary": text}`, 금지어면 None).
  - `fallback(reason: str, base: dict) -> dict`: 기본값 `{**base, "reason": reason}`. reason은 `"unavailable"`·`"daily_limit"`.
  - `fallback_ttl`: None이면 지금 동작(키 없음·쉼·실패는 캐시 안 함, 상한은 `expire`). 정수면 키 없음·쉼·실패·상한 결과를 주 키에 그 초만큼 캐시. 잠금 대기 시간 초과는 어느 쪽이든 캐시하지 않는다.
  - 성공 결과는 `{**base, **finish(text), "generated_at": <KST isoformat seconds>}`. 길이 초과(`len(text) > max_chars`)는 `finish` 전에 '남는 줄 없음'과 같게 다룬다.

- [ ] **Step 1: 실패하는 테스트 작성** — `GenerateHookTests(SimpleTestCase)`(locmem, `override_settings(OPENAI_API_KEY="k", OPENAI_MODEL="m", NEWS_SUMMARY_DAILY_LIMIT=2)`, `mock.patch("feed.summary.call_openai")`):
  - `test_fallback_used_and_cached_when_key_missing`: `OPENAI_MODEL=""`, `fallback=lambda r, b: {**b, "rule": True, "reason": r}`, `fallback_ttl=600` → 결과 `rule is True`, `reason == "unavailable"`, `cache.get(key)`가 같은 dict, `fetch`는 불리지 않음
  - `test_finish_none_falls_back_and_caches`: `finish=lambda t: None` → `fallback("unavailable")` 결과가 `cache.get(key)`에 있음, `call_openai` 한 번
  - `test_fetch_reason_short_circuits`: `fetch`가 `("p", {"count": 1}, "no_score")` → `reason == "no_score"`, `count == 1`, OpenAI 안 부름
  - `test_daily_limit_uses_fallback_ttl`: 상한 2를 넘긴 세 번째 키가 `fallback("daily_limit")` 결과

- [ ] **Step 2: 실패 확인** — `manage.py test feed.tests.test_news_summary`, Expected: 새 테스트 FAIL(`unexpected keyword argument 'finish'` 등)

- [ ] **Step 3: `_generate` 시그니처와 흐름 변경**, `get_summary`·`get_briefing`의 `fetch`를 `(prompt, {"count": n}, None 또는 "few_articles")` 형태로 바꾼다(브리핑의 `capped`도 extra로 넘긴다, 지금처럼 `base`를 클로저로 고치지 않는다). 키 없음·쉼 분기에서 `fallback`은 재료 조회 전이라 `base` 그대로 받는다.

- [ ] **Step 4: 통과 확인** — `manage.py test feed`, Expected: OK(기존 뉴스 요약·브리핑 테스트 포함)

- [ ] **Step 5: 커밋** — `refactor(backend): 뉴스 요약 생성 틀을 해설·진단이 함께 쓰도록 일반화`

---

### Task 2: 권유형 금지어, 줄 빼기, 하루 상한 1000

**Files:**
- Modify: `backend/feed/summary.py`, `backend/config/settings.py`(기본 `"1000"`), `.env.example`(`NEWS_SUMMARY_DAILY_LIMIT=1000`)
- Modify: `docs/spec.md` 1장 표현 원칙, 4.3 news-summary·news-briefing 금지어·상한 설명, 5.5 `BANNED_WORDS` 줄
- Test: `backend/feed/tests/test_news_summary.py`

**Interfaces:**
- Consumes: Task 1 `_generate(finish=...)`
- Produces:
  - `BANNED`(Global Constraints 목록), `violates(text: str) -> bool`(그대로)
  - `keep_lines(text: str) -> list[str]`: 앞뒤 공백을 지운 빈 줄 아닌 줄 중 `violates`가 아닌 줄(원문 그대로, '- ' 접두 유지)
  - 뉴스 기본 `finish`: `keep_lines` 결과가 있으면 `{"summary": "\n".join(줄)}`, 없으면 None

- [ ] **Step 1: 실패하는 테스트 작성/수정**
  - `test_violates`: 걸리는 예 `["매수 의견이 늘었다", "저평가 구간이라는 분석", "목표가 상향이 이어졌다", "지금 매수하세요", "매도 추천이 나왔다", "비중 확대를 권했다", "주가가 반등할 것으로 전망된다."]`, 통과하는 예 `["외국인 순매수가 이어졌다", "공개매수를 발표했다", "자사주 매수 계획을 공시했다", "안전자산 선호가 커졌다", "4분기 실적 전망치를 내놓았다"]`
  - `test_banned_line_dropped`: 답 `"- 실적이 늘었다.\n- 지금 매수하세요.\n- 공장을 지었다."` → `summary == "- 실적이 늘었다.\n- 공장을 지었다."`
  - `test_all_lines_banned_unavailable`: 답 `"- 목표가 상향.\n- 매도 추천."` → `(summary, reason) == (None, "unavailable")`, 같은 회차 다시 불러도 OpenAI 한 번
  - `test_banned_title_story_skipped` → `test_fact_title_story_kept`로 바꾼다: 같은 입력에서 `n == 2`, `"순매수" in prompt`
  - 브리핑 `test_banned_output_rejected`는 그대로 통과해야 한다('매수 의견')
  - `test_default_daily_limit`: `override_settings` 없이 `settings.NEWS_SUMMARY_DAILY_LIMIT == 1000`(`.env`에 값이 없는 환경 기준. 있으면 이 테스트는 settings 모듈의 기본 문자열을 본다)

- [ ] **Step 2: 실패 확인** — Expected: 새·수정 테스트 FAIL

- [ ] **Step 3: 구현** — `BANNED` 교체(주석: 권유형만 막는 까닭과 2026-12-22 사용자 결정, 목록은 필요할 때 고친다), `keep_lines`, 뉴스 기본 `finish`, 브리핑 대표 제목 거르기는 `violates` 그대로(목록이 바뀌어 자동으로 느슨해진다), 시스템 프롬프트 두 개의 금지 문장은 그대로 둔다. settings·`.env.example` 기본 1000.

- [ ] **Step 4: 명세서 수정** — 4.3 news-summary 금지어 문장(709줄 부근)을 '권유형·판정 목록, 걸린 줄만 빼고 남는 줄이 없으면 `unavailable`'로, 상한 기본 1000과 '해설·진단(4.3 commentary, diagnosis)도 함께 센다', news-briefing의 '대표 제목이 금지어에 걸리는 이야기(순매수 시황 등)는 뺀다'에서 예시를 권유형으로 고친다. 1장 표현 원칙에 'AI 문장 API(news-summary·news-briefing·commentary·diagnosis)는 서버가 금지어 검사를 거쳐 문장을 준다' 한 줄. 5.5 `BANNED_WORDS` 줄에 'LLM 문장은 서버 `BANNED`로 거르고 이 목록은 손으로 쓴 화면 문장 테스트에만 쓴다'.

- [ ] **Step 5: 통과 확인** — `manage.py test feed`, Expected: OK

- [ ] **Step 6: 커밋** — `feat(backend): 뉴스 요약 금지어를 권유형으로 좁히고 걸린 줄만 빼도록 수정`

---

### Task 3: 종목 AI 해설 API

**Files:**
- Create: `backend/feed/commentary.py`
- Modify: `backend/feed/summary.py`(`numbers_ok` 추가), `backend/feed/views.py`(뷰, `CommentaryThrottle`), `backend/config/urls.py`, `backend/config/settings.py`(`"commentary": "60/hour"`)
- Modify: `docs/spec.md` 4.3(엔드포인트 표 행, 응답 예시, 규칙)
- Test: `backend/feed/tests/test_commentary.py`(DB 픽스처는 `test_digest.py` 방식을 따른다)

**Interfaces:**
- Consumes: Task 1 `_generate`, Task 2 `keep_lines`
- Produces:
  - `summary.numbers_ok(line: str, facts: str) -> bool`: 줄의 숫자(`\d[\d,]*(?:\.\d+)?`, 쉼표 제거, 부호 무시)마다 사실 글의 숫자 중 `abs(f - n) <= 0.5 * 10**-d + 1e-9`(d = 줄 숫자의 소수 자릿수)인 것이 있어야 True. 숫자 없는 줄은 True.
  - `commentary.METHOD = "commentary@1"`, `MAX_LINES = 3`, `MAX_TOKENS = 250`, `MAX_CHARS = 300`, `RULE_TTL = 600`, `EXPIRE = 8 * 86400`
  - `commentary.key(market: str, symbol: str, as_of: date) -> str` = `f"commentary:{market}:{symbol}:{as_of.isoformat()}"`
  - `commentary.build_facts(inst: Instrument, as_of: date, now: datetime) -> dict | None`: 그 기준일 `RiskScore`가 없거나 `total`이 None이면 None. 키: `name, total, grade, branches(dict, 값 있는 갈래만: vol·drawdown·liquidity·financial·event), suspended, sigma_ann, sector_median(ETF이거나 sigma_ann_median_n < 5면 None), ma200_gap, ma200_days, events(list[tuple[str, int]], EVENT_NAMES로 바꾼 이름과 건수), news_ratio, news_count_24h`(뉴스는 `es.news_digest`, `FeedUnavailable`이면 둘 다 None). 재료는 `instrument_detail`과 같은 조회(`fundamentals_as_of`, `sector_stats`)와 `disclosure_digest(inst, now)`.
  - `commentary.facts_text(f: dict) -> str`: LLM에 줄 사실 글(한 줄 한 사실, 비율은 % 정수 또는 소수 한 자리, 배수는 소수 한 자리)
  - `commentary.rule_lines(f: dict) -> list[str]`: 세 줄 안쪽. 첫 줄은 정확히 `f"위험 점수는 {round(total)}점으로 '{GRADE_NAMES[grade - 1]}' 등급입니다."`
  - `commentary.get_commentary(inst: Instrument, as_of: date, now: datetime) -> dict`: 응답 `{"lines", "source", "reason", "as_of", "generated_at", "model", "method"}`. facts가 None이면 `lines: None, reason: "no_score"`를 1시간 캐시. 아니면 `_generate(..., finish=..., fallback=<rule_lines, source "rule">, fallback_ttl=RULE_TTL)`. `finish`는 `keep_lines` → '- ' 접두 제거 → `numbers_ok(line, prompt)` → 앞 3줄, 남으면 `{"lines": 줄, "source": "llm"}`.
  - `GRADE_NAMES`, `EVENT_NAMES`: `frontend/src/copy.js`와 같은 값(주석으로 짝을 적는다)
  - 뷰 `instrument_commentary`: `GET /api/instruments/<market>/<symbol>/commentary`, `IsAuthenticated`, 점수 기준일이 없으면 503(`NO_BATCH`와 같은 본문), 캐시 적중이면 throttle 전에 돌려준다.

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_numbers_ok`: `facts = "위험 점수 62.4점, 예측 변동성 연 38%, 업종 중앙값 27%, 거래대금 1,234,000원"` → `"62점"`·`"62.4점"`·`"38%"`·`"1,234,000원"`·`"숫자 없음"` True, `"45%"`·`"62.41점"` False
  - `test_rule_first_line`: total 62.4, grade 4 → `rule_lines(f)[0] == "위험 점수는 62점으로 '높음' 등급입니다."`, 모든 규칙 줄이 `violates` False
  - `test_no_score_reason`: RiskScore `total=None` → `lines is None`, `reason == "no_score"`, OpenAI 안 부름
  - `test_llm_lines_filtered`: 답 `"- 위험 점수는 62점입니다.\n- 지금 매수하세요.\n- 변동성은 연 91%입니다."`(91은 사실에 없음) → `lines == ["위험 점수는 62점입니다."]`, `source == "llm"`
  - `test_all_filtered_falls_back_to_rule`: 모든 줄이 걸리면 `source == "rule"`, `lines == rule_lines(f)`
  - `test_no_key_rule_and_short_cache`: `OPENAI_API_KEY=""` → `source == "rule"`, `cache.get(key)` 있음(10분)
  - `test_cached_by_score_as_of`: 같은 as_of로 두 번 → OpenAI 한 번. 새 as_of 행을 넣고 부르면 OpenAI 두 번째 호출
  - `test_es_down_drops_news_fact`: `es.news_digest`가 `FeedUnavailable` → facts의 뉴스 둘이 None, 결과 `source == "llm"`
  - `test_view_requires_login`: 비로그인 GET → 401 또는 403, `call_openai` 안 부름. 로그인 GET → 200, 키 `lines, source, reason, as_of, generated_at, model, method`

- [ ] **Step 2: 실패 확인** — `manage.py test feed.tests.test_commentary`, Expected: FAIL(`No module named 'feed.commentary'`)

- [ ] **Step 3: 구현** — 위 Interfaces대로. 시스템 프롬프트: 사실 글만 근거, '- '로 시작하는 한 줄 한 문장 세 줄까지, 숫자는 사실 글의 표기 그대로, 1장 표현 원칙(권유·판정·목표가·전망 금지), 사실에 없는 내용을 더하지 않는다. PER·PBR 백분위는 사실에 넣지 않는다(설계 '종목 해설' 절).

- [ ] **Step 4: 명세서 4.3** — 엔드포인트 표에 `GET /instruments/{market}/{symbol}/commentary` 행, 응답 예시 JSON, 규칙(요청 때 생성, 점수 기준일이 바뀌면 새로, 뉴스는 배수만, 숫자 검사, 규칙 문장 대체와 10분 캐시, `no_score`, throttle 60/hour, 상한 공유)

- [ ] **Step 5: 통과 확인** — `manage.py test feed`, Expected: OK

- [ ] **Step 6: 커밋** — `feat(backend): 종목 AI 해설 API 추가`

---

### Task 4: 포트폴리오 AI 진단 API

**Files:**
- Create: `backend/risk/diagnosis.py`
- Modify: `backend/portfolio/views.py`(`evaluate_rows` 안의 보유 행 → 평가 입력 변환을 `to_holdings(rows: list[dict]) -> list[dict]`로 빼서 함께 쓴다), `backend/risk/views.py`(뷰, `DiagnosisThrottle`), `backend/config/urls.py`, `backend/config/settings.py`(`"diagnosis": "30/hour"`)
- Modify: `docs/spec.md` 4.3(표 행·응답 예시), 4.6 전면 수정
- Test: `backend/risk/tests/test_diagnosis.py`

**Interfaces:**
- Consumes: Task 1 `_generate`, Task 2 `keep_lines`, Task 3 `summary.numbers_ok`
- Produces:
  - `diagnosis.METHOD = "diagnosis@1"`, `MAX_LINES = 3`, `RULE_TTL = 600`, `EXPIRE = 8 * 86400`
  - `diagnosis.cache_key(user, portfolio) -> str`: `f"diagnosis:{portfolio.id}:{sha1(...)[:16]}"`. 해시 재료: 정렬한 보유(`(market, symbol, quantity)`·`("cash", currency, quantity)`), `user.risk_profile`, 정렬한 `base_allocation(user, profile)`, `score_as_of()` 항목, `{m: s.date for m, s in latest_sentiment().items()}`, 마지막 `from_proposal` 스냅숏 id(없으면 0)
  - `diagnosis.facts(ev: dict) -> dict`와 `facts_text(f) -> str`, `rule_lines(f) -> list[str]`: 재료는 `sigma_p`, `profile.target_sigma`, `monthly_loss_krw`(사실 글에는 `f"약 {round(n / 10000):,}만 원"`), 위험 기여 상위 3 자산(이름, 현금은 '원화 현금'·'달러 현금'), `cluster_limit`을 넘은 `clusters`, `warnings` 종류. 조정안은 넣지 않는다.
  - `diagnosis.proposal_lines(prop: dict) -> list[str]`: `_pct(w) = f"{w * 100:.1f}".rstrip("0").rstrip(".")`. `assets` 행마다 `_pct(before) != _pct(after)`인 것만(이름은 `name`, 없으면 `symbol`, 현금 행은 '원화 현금'·'달러 현금'. 종목 이름 뒤에 조사를 붙이지 않는 틀만 쓴다, 받침에 따라 을/를이 갈린다): before 0이면 `f"조정안은 {이름} 비중을 새로 {_pct(after)}%로 잡습니다."`, 줄면 `f"조정안은 {이름} 비중을 {_pct(before)}%에서 {_pct(after)}%로 낮춥니다."`, 늘면 '높입니다'. 이어서 `risky`가 있으면 `"조정안이 위험 종목으로 표시한 종목: A, B"`, `remaining` 종류마다 `{"sigma_over_target": "조정 뒤에도 예상 변동성이 목표를 넘습니다.", "asset_over_limit": "조정 뒤에도 한 자산의 위험 비중이 한도를 넘습니다.", "cluster_over_limit": "조정 뒤에도 한 묶음의 위험 비중이 한도를 넘습니다.", "allocation_off": "조정 뒤에도 자산군 비율이 기준에서 벗어납니다."}`(종류마다 한 번), `unplaced` 행마다 `f"{amount_krw:,}원은 채울 자리를 찾지 못했습니다."`. `nothing_to_do`면 `["지금은 조정할 것이 없습니다."]`만.
  - `diagnosis.get_diagnosis(user, portfolio, now) -> dict`: 응답 `{"lines", "proposal_lines", "source", "reason", "as_of", "portfolio", "generated_at", "model", "method"}`. 보유가 비면 `reason: "empty"`, `ValidationError`면 `reason: "invalid_holdings"`(둘 다 lines·proposal_lines None). `Unavailable`은 위로 올려 뷰가 503. 계산은 `evaluate_holdings(holdings, profile, base)`와 `propose_holdings(holdings, profile, base, previous_stock_weights(portfolio), None, "auto")`, `proposal_lines`는 `base`에 넣어 LLM 성공·실패와 상관없이 나간다.
  - 뷰 `diagnosis`: `GET /api/portfolio/diagnosis?portfolio=`, `IsAuthenticated`, `pick_portfolio`(없으면 `reason: "empty"`), `cache_key`로 캐시를 먼저 보고 적중이면 throttle·계산 없이 돌려준다.

- [ ] **Step 1: 실패하는 테스트 작성**
  - `test_proposal_lines_from_spec_example`: 명세서 4.3 proposal 예시의 `assets` 세 행 → `["조정안은 삼성전자 비중을 12%에서 4%로 낮춥니다.", "조정안은 원화 현금 비중을 2.5%에서 13%로 높입니다.", "조정안은 KODEX 국고채3년 비중을 새로 21%로 잡습니다."]` + `unplaced` 줄 `"150,000원은 채울 자리를 찾지 못했습니다."`, 모든 줄 `violates` False
  - `test_nothing_to_do_line`: `nothing_to_do: True` → `["지금은 조정할 것이 없습니다."]`
  - `test_risky_without_steps_not_reassuring`: `steps: []`, `nothing_to_do: False`, `risky` 한 행 → '조정할 것이 없습니다'가 없고 위험 종목 줄이 있다
  - `test_key_changes_with_profile`: 같은 저장본에서 `risk_profile`만 바꾸면 `cache_key`가 다르다. 수량을 바꿔 저장해도 다르다. 같은 상태면 같다
  - `test_cached_skips_compute`: 두 번째 호출에서 `evaluate_holdings`·`propose_holdings`(mock)와 OpenAI가 불리지 않는다
  - `test_no_key_rule_lines`: `OPENAI_API_KEY=""` → `source == "rule"`, `proposal_lines`는 비어 있지 않다
  - `test_invalid_holdings_reason`: `evaluate_holdings`가 `ValidationError` → 200, `reason == "invalid_holdings"`
  - `test_view_requires_login`: 비로그인 GET → 401 또는 403. 남의 포트폴리오 id → 404

- [ ] **Step 2: 실패 확인** — `manage.py test risk.tests.test_diagnosis`, Expected: FAIL

- [ ] **Step 3: 구현** — 위 Interfaces대로. 시스템 프롬프트는 Task 3과 같은 규칙에 '포트폴리오 위험 상태를 설명하고 조정을 권하지 않는다'를 더한다. LLM `finish`는 Task 3과 같은 줄 처리(공용 함수로 둘지는 구현자가 정한다).

- [ ] **Step 4: 명세서** — 4.6을 '서버 키(`OPENAI_API_KEY`), 저장본 기준, 캐시 키 재료, 조정안 문장은 서버 고정 틀, 하루 상한 공유, 개발 단계에서는 BYOK를 쓰지 않는다(2026-12-22)'로 다시 쓰고, 4.3 표에 `GET /portfolio/diagnosis?portfolio=` 행과 응답 예시

- [ ] **Step 5: 통과 확인** — `manage.py test risk portfolio feed`, Expected: OK

- [ ] **Step 6: 커밋** — `feat(backend): 포트폴리오 AI 진단 API 추가`

---

### 마무리

- [ ] 전체 테스트 `manage.py test`, Expected: OK
- [ ] 키를 넣은 로컬에서 실제 호출 한 번씩(종목 하나, 저장본 하나)으로 `source: "llm"`과 줄 내용을 눈으로 확인하고 카드 진행 메모에 남긴다
