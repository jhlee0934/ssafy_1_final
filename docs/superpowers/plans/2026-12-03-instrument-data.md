# 종목 조회 데이터(S3-7, JMC-47) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 종목 목록·대시보드 화면(S3-4)이 부를 `/api/instruments`, 종목 상세, 일봉·200일선, 공시, `/api/watchlist`가 있고, 대시보드의 가격 수준·업황·추세 카드가 읽을 `batch_fundamentals`가 bootstrap·daily 배치로 매일 채워진다.

**Architecture:** 두 덩어리다. **A(API, Task 1~4)**는 이미 있는 `batch_*` 표만 읽으므로 배치 없이 먼저 끝낼 수 있고, `batch_fundamentals`가 비어 있으면 상세 응답의 `fundamentals`가 `null`일 뿐이다. **B(배치, Task 5~8)**는 상장주식수를 silver `share_count`로 모으고(국내 공공데이터포털 일별 시가총액, 미국 SEC `dei` 분기 주식수, 두 시장 KIS 현재가 스냅샷), `fundamentals.py`가 시가총액 → PER·PBR·백분위·영업이익 증가율·200일선을 계산해 gold에 쓰면 `load_service_db.py`가 싣는다. A는 HTTP(`market/views.py`)와 DB 읽기(`market/queries.py`)를 나누고, B는 `risk_score.py`처럼 순수 함수 + `main`이다.

**Tech Stack:** Django 5.2 + DRF 3.16(PostgreSQL 윈도 함수), PySpark 3.5.4, Airflow 2.10.5, 공공데이터포털 금융위원회_주식시세정보(`kr_fsc.py`, 이미 있음).

**Spec:** `docs/spec.md` 1장, 2.2(상장주식수), 2.3, 2.4, 2.5(`fundamentals.py`, `load_service_db.py`), 3.2(백분위 식·18개월 기준), 3.3, 4.2, 4.3, 5.4. 3단계 카드 분할표 `docs/superpowers/plans/2026-12-03-stage3-cards.md`의 약속 1(`price_range`)과 약속 7(응답 모양).

## Global Constraints

- 데이터 출처는 공식 API·공개 파일만(KIS, SEC EDGAR, 공공데이터포털). KIS는 시세 조회만 한다.
- 종목 식별 `(market, symbol)`, `market`은 `kr`/`us`, 응답의 종목 행마다 `market`·`currency`(명세서 1장).
- 계산 결과 응답에는 `as_of`와 `method`(명세서 4.3). API는 숫자와 사실만, 판정어·매수·매도·저평가·고평가를 쓰지 않는다.
- Django는 `batch_*`를 읽기만 하고, 사용자 표(`Watchlist`)는 Django 마이그레이션으로만 만든다.
- 오류는 `{"detail": "..."}`, 입력 오류는 `fields`(`config/api.py`의 `exception_handler`). 목록은 `?page`, 50건.
- 비로그인으로 로그인 필요 API를 부르면 **403**이다(기존 `/api/auth/me`와 같다. 약속 5의 401은 구현이 403이다).
- 주석은 한글, 이유만, 근거가 명세서에 있으면 절 번호. 구현이 명세서와 달라지면 같은 커밋에서 명세서를 고친다.
- 명령의 `dc`는 `docker compose -f infra/docker-compose.yml --env-file .env`(저장소 루트에서). 백엔드 테스트는 `dc --profile service exec -T backend python manage.py test market`, Spark 테스트는 `dc exec -w /opt/project/pipelines/spark airflow-scheduler pytest tests/<파일> -q`, DAG 테스트는 `dc exec -w /opt/project/pipelines/dags airflow-scheduler pytest tests -q`.

## 이 계획에서 정한 것

**API**
1. **기준일**: 목록·상세의 `as_of`는 시장별 `batch_risk_score` 최신 `as_of`(`market/queries.py`의 `score_as_of()`, 10분 캐시). 점수 행이 한 시장도 없으면 503 `배치 결과가 아직 없습니다.`(evaluate와 같은 문구).
2. **목록 대상**: 각 시장 최신 `as_of`의 점수 행 중 `instrument.active`인 것. `insufficient` 종목도 행은 나오고 점수는 `null`이다.
3. **정렬**: `sort=score`(총점, 기본) / `value`(그 시장 `as_of` 당일 거래대금, 미국은 최신 `usdkrw`로 원화 환산). `order=desc`(기본) / `asc`. 값이 없는 행은 순서와 상관없이 맨 뒤, 같은 값은 `market`, `symbol` 순. `sort=attention`은 6단계라 400 `fields.sort`.
4. **필터**: `market`(kr/us), `sector`(정확히 일치), `grade`(1~5). 범위 밖이면 400 `fields.<이름>`.
5. **목록 `method`**: 결과에 든 시장들의 점수 `method`를 중복 없이 정렬해 `,`로 잇는다(지금은 `pct4+dil@2` 하나).
6. **상세**: `symbol`을 대문자로 바꿔 찾는다(`brk.b` → `BRK.B`, 국내 숫자 코드는 그대로). 없는 종목·`active=false`·잘못된 `market`은 404 `없는 종목입니다.` 예측이 없으면 `forecast`의 `sigma_ann`·`method`·`price_range`가 `null`이고 `price`는 남는다. 기준일 전 365일 안에 종가가 없으면 `price`도 `null`(evaluate의 `시세가 없는 종목` 기준과 같다). `fundamentals`는 그 시장 `batch_fundamentals` 최신 `as_of`의 행, 없으면 `null`.
7. **일봉**: `from` 기본은 마지막 일봉 날짜 − 365일. `ma200`은 그 종목 전체 일봉 행 기준 200행 이동평균(SQL 윈도), 200행이 안 되면 `null`. `fundamentals.py`의 `ma200_gap`과 같은 행 기준이다.
8. **관심 종목**: `POST`·`DELETE /api/watchlist` 모두 본문 `{"market", "symbol"}`이고 바뀐 뒤 전체 목록을 준다(약속 7의 경로 그대로). 이미 있는 종목 `POST`는 200(새로 넣으면 201), 없는 종목 `DELETE`도 200. 한 사람 100개까지(넘으면 400 `관심 종목은 100개까지 담을 수 있습니다.`). 목록은 넣은 순서.

**배치**
9. **시가총액은 '기준점 + 수정종가 비율'**로 만든다. 기준점은 (날짜, 시가총액)이고 날짜 `d`의 시가총액 = 기준점 시가총액 × `close(d) / close(기준점 날짜)`. 기준점은 `d` 이전 가장 가까운 것, 없으면 `d` 이후 가장 가까운 것. `close(x)`는 `x` 이전 마지막 종가. KIS 일봉이 수정주가라서, 분할이 있어도 비율은 맞는다.
   - 국내 기준점: 공공데이터포털 `mrktTotAmt`(그날의 실제 시가총액, 2020년부터 일별)와 KIS 스냅샷(`lstn_stcn × close`).
   - 미국 기준점: 분할을 보정한 `dei` 주식수 × `close`와 KIS 스냅샷(`shar × close`).
10. **미국 분할 감지**: 종목별 주식수 관측치(`dei`, 스냅샷)를 날짜순으로 늘어놓고 이웃한 두 값의 비율 `r`(뒤 ÷ 앞)에 대해, `n = round(r)`이 2 이상이고 `|r − n| ≤ 0.05·n`이면 `n:1` 분할, `1/r`이 같은 조건이면 `1:n` 병합으로 본다. 각 관측치에 그 뒤에 있는 분할 배수를 모두 곱해 현재 단위로 바꾼다. 3:2 같은 정수가 아닌 분할은 증자와 구별할 수 없어 보정하지 않는다.
11. **한 CIK에 티커가 둘 이상**(BRK.A·BRK.B, GOOG·GOOGL)이면 `dei`를 쓰지 않는다. `dei`는 회사 전체 주식수라 클래스별로 나눌 수 없다. 그 종목은 스냅샷만 기준점이다.
12. **발행사 단위 합산**: PER·PBR의 시가총액은 같은 `issuer_id`(국내 corp_code, 미국 cik)의 유니버스 종목 시가총액 합이다(재무는 회사 전체 값이다). 상장하지 않은 클래스(Alphabet B주 등)는 빠지므로 그런 회사의 PER은 낮게 나온다.
13. **PER** = 시가총액 ÷ TTM 순이익. TTM은 `period_end ≤ d`인 가장 최근 4개 분기의 `net_income` 합이고, 넷 다 값이 있고, 첫째와 넷째 분기 끝 날짜 차이가 260~290일이고, 가장 최근 분기가 `d`보다 18개월 넘게 앞서지 않아야 한다(명세서 3.2와 같은 기준). TTM ≤ 0이면 비운다(명세서 4.2). **PBR** = 시가총액 ÷ 가장 최근 분기 `equity`, 자본 ≤ 0이면 비운다. 공시 지연은 반영하지 않는다(3.2와 같다).
14. **업종 내 백분위**: `as_of`에 같은 시장·같은 `sector`에서 값이 있는 종목끼리 3.2의 식(`risk_score.pct`)으로 매긴다. 업종이 비었거나 값이 있는 종목이 5개 미만이면 비운다.
15. **5년 내 백분위**: `as_of`와 그 전 60개월의 각 월 마지막 거래일(그 시장에 거래량 있는 일봉이 있는 마지막 날)에서 같은 방법으로 PER·PBR을 계산하고, 그 종목 표본 안에서 `as_of` 값의 백분위를 3.2의 식으로 낸다. 값이 있는 표본이 24개 미만이거나 `as_of` 값이 없으면 비운다.
16. **영업이익 증가율** `op_income_yoy` = (최근 분기 − 1년 전 분기) ÷ 1년 전 분기. 1년 전 분기는 끝 날짜가 최근 분기보다 350~380일 앞선 분기. 최근 분기가 18개월보다 오래됐거나, 1년 전 분기가 없거나 그 값이 0 이하이면 비운다(적자 기준점의 증가율은 부호가 뒤집혀 읽힌다).
17. **200일선**: `ma200_gap` = `close / ma200 − 1`(`as_of` 이전 마지막 일봉 행), `ma200_days` = 지금과 같은 쪽(`close ≥ ma200`이면 위)에 연속으로 있던 행 수(오늘 포함). 일봉 행이 200개 미만이면 둘 다 비운다. ETF도 계산한다(PER·PBR은 비운다).
18. **수집**: `kr_fsc.py`를 손으로 한 번 전 기간(2020-01~) 받고, `daily_kr`의 `kr_dart` 뒤에 `kr_fsc`(이번 달만 다시 받기) 태스크를 붙인다. `kis_quotes.py`는 지금처럼 손으로 돌리고 6단계 `quarterly_fin`에 붙인다(명세서 2.4에 적는다).
19. **적재**: `batch_fundamentals`는 `batch_risk_score`와 같은 규칙(`as_of` 단위 upsert, 그날 gold에 없는 종목 행 삭제, 30일보다 오래된 `as_of` 삭제)이라 병합 SQL을 표 이름·열 목록을 받는 함수 하나로 합친다.
20. **하지 않는 것**: `/news`·`sort=attention`·업황 카드의 업종 지표(6단계), `quarterly_fin` DAG(6단계), 포트폴리오 화면·대시보드 화면(S3-3·S3-4).

## Review Focus

1. **미국 티커 소문자·점**: `/api/instruments/us/brk.b`로 들어와도 200과 `BRK.B`. → Task 3 `test_symbol_is_case_insensitive`.
2. **예측·시세가 없는 종목의 대시보드**(신규 상장, 1년 넘게 정지): 500이 아니라 빈 칸이 있는 200. → Task 3 `test_missing_forecast_keeps_price`, `test_no_recent_price`.
3. **미국 분할과 대형 합병**: 4:1 분할 전후 시가총액이 이어지고, 주식수가 2.3배로 늘어난 합병은 분할로 보지 않는다. → Task 6 `test_split_is_adjusted`, `test_non_integer_jump_is_not_split`.
4. **적자·자본잠식·분기 누락**: PER·PBR이 비고, 업종 백분위의 `N`에서 빠진다. → Task 7 `test_loss_and_negative_equity_are_null`, `test_missing_quarter_breaks_ttm`.
5. **관심 종목 중복·남의 목록·비로그인**: 두 번 넣어도 한 번, 다른 사용자 목록에 안 보임, 비로그인 403. → Task 1 테스트.

---

### Task 1: 관심 종목 모델과 `/api/watchlist`

**Files:**
- Modify: `backend/market/models.py`, `backend/market/views.py`, `backend/config/urls.py`
- Create: `backend/market/migrations/0004_watchlist.py`(`makemigrations`로 만든다), `backend/market/test_watchlist.py`
- Modify: `docs/spec.md` 4.3(`/watchlist` 줄에 본문·응답·100개 한도)

**Interfaces:**
- Produces: `Watchlist(user FK→AUTH_USER_MODEL CASCADE, instrument FK→Instrument PROTECT, created_at auto_now_add)`, 유일 제약 `(user, instrument)` 이름 `uq_watchlist_user_instrument`, `db_table = "watchlist"`. 뷰 `watchlist(request)`(GET·POST·DELETE). 상수 `WATCHLIST_MAX = 100`.

- [ ] **Step 1: 테스트 작성** — `WatchlistTests(TestCase)`, 사용자 둘(`User.objects.create_user`)과 종목 `kr/005930`, `us/BRK.B`:
  - `test_requires_login`: 비로그인 GET → 403.
  - `test_add_list_remove`: POST `kr/005930` → 201, 본문 `[{"market": "kr", "symbol": "005930", "name": ...}]`; POST `us/BRK.B` → 목록 두 개, 넣은 순서; DELETE `kr/005930` → 200, `[BRK.B 행]`.
  - `test_add_twice_is_idempotent`: 같은 종목 POST 두 번 → 둘째 200, `Watchlist.objects.count() == 1`.
  - `test_other_users_list_is_separate`: A가 넣은 종목이 B의 GET에 없다.
  - `test_unknown_symbol_is_400`: `symbol: "999999"` → 400, `fields.symbol`; `market: "jp"` → 400, `fields.market`.
  - `test_limit`: 100개 넣은 뒤 101번째 → 400, `detail == "관심 종목은 100개까지 담을 수 있습니다."`.
  - `test_remove_missing_is_ok`: 목록에 없는 종목 DELETE → 200.
- [ ] **Step 2: 실패 확인** — 백엔드 테스트 명령(`... manage.py test market.test_watchlist`). Expected: `ImportError`/404로 실패.
- [ ] **Step 3: 구현** — 모델·마이그레이션, 뷰(`IsAuthenticated` 기본값 그대로), `path("api/watchlist", market_views.watchlist)`를 `api/instruments/search` 위에 둔다. 입력 검사는 작은 `serializers.Serializer`(`market` ChoiceField, `symbol` CharField max 20)로 하고 `symbol`은 대문자로 바꿔 찾는다. 명세서 4.3을 고친다.
- [ ] **Step 4: 통과 확인** — Step 2 명령. Expected: 7 passed.
- [ ] **Step 5: 커밋** — `feat(backend): 관심 종목 모델과 watchlist API 추가`

### Task 2: 종목 목록 `GET /api/instruments`

**Files:**
- Create: `backend/market/queries.py`, `backend/market/fixtures.py`, `backend/market/test_instruments.py`
- Modify: `backend/market/views.py`, `backend/config/urls.py`, `docs/spec.md` 4.3(`/instruments` 줄: 정렬·필터·`sort=attention` 6단계·응답 모양)

**Interfaces:**
- Produces (`queries.py`): `score_as_of() -> dict[str, date]`(시장 → 최신 점수 `as_of`, 캐시 키 `market:score_as_of`, 600초), `Unavailable(Exception)`.
- Produces (`fixtures.py`, 테스트 공용): `make_stock(market, symbol, *, sector="반도체", is_etf=False, active=True, total=50.0, grade=3, as_of=AS_OF, closes=None, value=1e9, **score_cols) -> Instrument` — `Instrument`, `as_of` 하루치 `PriceDaily`(`closes`를 주면 그 목록을 `as_of`에서 끝나는 영업일에), `RiskScore`(`method="pct4+dil@2"`)를 만든다. `AS_OF = date(2026, 12, 1)`.
- Produces (`views.py`): `instrument_list(request)`, 응답 행 열 순서 상수 `SCORE_COLS = ["total", "grade", "s_vol", "s_drawdown", "s_liquidity", "s_financial", "s_event"]`, `FLAG_COLS = ["new_listing", "insufficient", "suspended"]`.

- [ ] **Step 1: 테스트 작성** (`InstrumentListTests`, `@override_settings(CACHES=LOCMEM)` + `setUp`에서 `cache.clear()`, 로그인 없이 부른다):
  - `test_shape`: 응답 키 `{"count", "next", "previous", "results", "as_of", "method"}`, 행 키는 약속 7의 열과 같고 `flags`는 참인 것만 `FLAG_COLS` 순서, `as_of == {"kr": "2026-12-01"}`, `method == "pct4+dil@2"`.
  - `test_latest_as_of_and_active_only`: 같은 종목에 이전 `as_of` 점수가 있어도 최신 행만, `active=False` 종목은 없다.
  - `test_sort_score_nulls_last_both_orders`: 총점 30·70·`None` → desc `[70, 30, None]`, asc `[30, 70, None]`.
  - `test_sort_value_converts_usd`: 국내 거래대금 `2e9`원, 미국 `1e6`달러, `usdkrw=1400` → desc 첫 행이 미국.
  - `test_filters`: `market=us`, `sector=금융`, `grade=4` 각각 맞는 행만.
  - `test_bad_params_are_400`: `sort=attention`, `order=up`, `grade=6`, `market=jp` → 각각 400과 해당 `fields` 키.
  - `test_no_scores_is_503`: 점수 표가 비면 503, `detail == "배치 결과가 아직 없습니다."`.
- [ ] **Step 2: 실패 확인** — `... manage.py test market.test_instruments`. Expected: 404(`api.not_found`)로 실패.
- [ ] **Step 3: 구현** — `RiskScore`를 `select_related("instrument")`로 시장별 최신 `as_of`(Q를 시장마다 OR)에서 읽고, `sort=value`는 `PriceDaily` `Subquery`(`instrument=OuterRef`, `date=OuterRef("as_of")`)에 미국만 `Case`로 환율을 곱한다. 정렬은 `F(...).desc(nulls_last=True)`/`asc(nulls_last=True)` 뒤 `instrument__market`, `instrument__symbol`. 페이지는 `PageNumberPagination`을 상속해 `get_paginated_response`에 `as_of`·`method`를 더한 클래스. `path("api/instruments", ...)`. 명세서를 고친다.
- [ ] **Step 4: 통과 확인** — Step 2 명령. Expected: 7 passed.
- [ ] **Step 5: 커밋** — `feat(backend): 종목 목록 API 추가`

### Task 3: 종목 상세 `GET /api/instruments/{market}/{symbol}`

**Files:**
- Modify: `backend/market/views.py`, `backend/market/queries.py`, `backend/config/urls.py`, `backend/market/test_instruments.py`, `docs/spec.md` 4.3(상세 응답 모양)

**Interfaces:**
- Consumes: `risk.calc.price_range(p0, sigma_ann) -> tuple[float, float]`(약속 1), `score_as_of()`, `make_stock`.
- Produces (`queries.py`): `get_instrument(market: str, symbol: str) -> Instrument`(대문자 변환, 없거나 비활성이면 `Http404("없는 종목입니다.")` — Task 4가 쓴다), `latest_close(inst, as_of) -> float | None`(`as_of` 이전 365일 안 마지막 종가).
- Produces (`views.py`): `instrument_detail(request, market, symbol)`. 응답 `{"instrument": {market, symbol, name, currency, exchange, sector, is_etf, asset_class, risk_bucket, leveraged, listed_at}, "score": {SCORE_COLS..., "flags": [...]} | null, "forecast": {"sigma_ann", "method", "as_of", "price_range": [lo, hi] | null, "price", "range_method": "sym_normal"}, "fundamentals": {per, pbr, per_sector_pct, per_5y_pct, pbr_sector_pct, pbr_5y_pct, op_income_yoy, ma200_gap, ma200_days, "as_of"} | null, "as_of": "YYYY-MM-DD", "method": 점수 method | null}`.

- [ ] **Step 1: 테스트 작성** (`InstrumentDetailTests`):
  - `test_shape_and_price_range`: 종가 마지막 값 `100.0`, `VolForecast(sigma_ann=0.3, method="har@1")` → `forecast.price == 100.0`, `price_range == pytest.approx(list(price_range(100.0, 0.3)))`, 최상위 키 `{"instrument", "score", "forecast", "fundamentals", "as_of", "method"}`.
  - `test_symbol_is_case_insensitive`: `us/BRK.B`를 만들고 `/api/instruments/us/brk.b` → 200, `instrument.symbol == "BRK.B"`.
  - `test_missing_forecast_keeps_price`: 예측 없음 → `sigma_ann`·`method`·`price_range`가 `None`, `price == 100.0`.
  - `test_no_recent_price`: 마지막 종가가 `as_of` 400일 전 → `price is None`, `price_range is None`.
  - `test_fundamentals_row_or_null`: `Fundamentals(as_of=AS_OF, per=12.5, ma200_days=30)`이 있으면 그 값과 `"as_of": "2026-12-01"`, 없으면 `None`.
  - `test_unknown_inactive_bad_market_are_404`: `kr/999999`, 비활성 종목, `jp/005930` → 404와 `detail == "없는 종목입니다."`.
- [ ] **Step 2: 실패 확인** — Task 2 명령. Expected: 새 테스트 6개 실패.
- [ ] **Step 3: 구현** — `path("api/instruments/<str:market>/<str:symbol>", ...)`를 검색 경로 아래에 둔다(검색은 한 단계 경로라 겹치지 않는다). 명세서를 고친다.
- [ ] **Step 4: 통과 확인** — Expected: `test_instruments` 13 passed.
- [ ] **Step 5: 커밋** — `feat(backend): 종목 상세 API 추가`

### Task 4: 일봉·200일선과 공시

**Files:**
- Modify: `backend/market/views.py`, `backend/config/urls.py`, `backend/market/test_instruments.py`, `docs/spec.md` 4.3(`/prices`의 `from` 기본값·`ma200` 정의, `/disclosures` 응답)

**Interfaces:**
- Consumes: `get_instrument`.
- Produces: `instrument_prices(request, market, symbol)` → `[{"date", "close", "ma200"}]` 날짜 오름차순; `instrument_disclosures(request, market, symbol)` → 최근 20건 `[{"filed_at", "form", "title", "event_type", "url"}]`, `filed_at` 내림차순 다음 `source_id`.

- [ ] **Step 1: 테스트 작성** (`InstrumentSeriesTests`):
  - `test_ma200`: 종가 `1, 2, …, 250` → 응답 마지막 행 `ma200 == pytest.approx(150.5)`(51~250의 평균), 199번째 행(종가 199)은 `ma200 is None`, 200번째 행(종가 200)은 `100.5`.
  - `test_from_filters_after_window`: `from`을 250번째 날로 주면 행 하나이고 `ma200 == 150.5`(창은 `from` 앞 행도 쓴다).
  - `test_from_default_is_one_year`: 일봉 600 영업일 → 첫 행 날짜 ≥ 마지막 날짜 − 365일.
  - `test_bad_from_is_400`: `from=2026-13-01` → 400 `fields.from`.
  - `test_disclosures_latest_20`: 공시 25건 → 20건, 첫 행이 가장 늦은 `filed_at`, 키 집합이 위와 같다.
  - `test_series_404`: 없는 종목의 두 경로 → 404.
- [ ] **Step 2: 실패 확인** — Expected: 새 테스트 6개 실패.
- [ ] **Step 3: 구현** — `ma200`은 `Window(Avg("close"), order_by="date", frame=RowRange(start=-199, end=0))`와 같은 틀의 `Count`로 만들고 `Count < 200`이면 `None`. 윈도 주석으로 걸러도 Django가 바깥 쿼리로 감싸므로 `from` 필터가 창을 줄이지 않는다. 명세서를 고친다.
- [ ] **Step 4: 통과 확인** — Expected: `test_instruments` 19 passed, `manage.py test` 전체 통과.
- [ ] **Step 5: 커밋** — `feat(backend): 종목 일봉·200일선과 공시 API 추가`

### Task 5: 상장주식수 수집과 silver `share_count`

**Files:**
- Modify: `pipelines/spark/silver.py`(`share_count` 등록), `pipelines/dags/daily_kr.py`, `pipelines/dags/tests/test_daily.py`, `docs/spec.md` 2.3(silver 표), 2.4(`daily_kr` 순서, `kis_quotes.py`는 6단계 `quarterly_fin`)
- Create: `pipelines/spark/tests/test_silver_shares.py`

**Interfaces:**
- Produces: silver `share_count` 열 `market, symbol, date(date), shares(double), market_cap(double, fsc만), source('fsc' | 'kis_quote' | 'dei')`, 키 `(market, symbol, date, source)`에서 가장 최근 `dt`. `silver.share_count(spark, raw_root, market) -> DataFrame`.
  - 국내 `fsc`: `kr/fsc_stock/dt=*/YYYYMM.csv*`, `srtnCd`(앞에 `A`가 있으면 뗀다) → `symbol`, `basDt`(yyyyMMdd), `lstgStCnt`, `mrktTotAmt`.
  - `kis_quote`: `{market}/kis_quote/dt=*/quote_YYYYMMDD.csv`, 날짜는 파일 이름, 국내 `lstn_stcn`, 미국 `shar`. 값이 비거나 0이면 뺀다.
  - 미국 `dei`: `facts_major.csv`의 `taxonomy='dei' AND concept='EntityCommonStockSharesOutstanding' AND unit='shares'`, `date = end`, 같은 `(cik, end)`는 가장 늦은 `filed`. `_universe_us`로 티커에 붙이되 **티커가 하나인 CIK만**(정한 것 11).

- [ ] **Step 1: 수집 주소를 V2로 고치기** — `kr_fsc.py`의 `URL`을 `https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V2/getStockPriceInfo_V2`로 바꾼다(구버전 `…/service/GetStockSecuritiesInfoService/getStockPriceInfo`는 이 키로 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`, V2 경로에 구버전 작업 이름을 붙이면 `NO_OPENAPI_SERVICE_ERROR`. 2026-12-03 확인). 응답 필드 이름은 같다. 바꾼 이유를 `URL` 위에 한 줄 주석으로 남긴다. Run: `cd pipelines/collect; ..\..\.venv\Scripts\python.exe -c "from kr_fsc import fetch_day; from common import load_env, session; print(len(fetch_day(session(), load_env()['DATA_GO_KR_KEY'], '20261127')))"`. Expected: `2879`. 커밋 `fix(collect): 주식시세정보 수집 주소를 V2로 수정`.
- [ ] **Step 2: 전 기간 수집** — Run: `.venv\Scripts\python.exe pipelines\collect\kr_fsc.py`. Expected: `data/raw/kr/fsc_stock/`에 `202001.csv.gz`부터 이번 달까지 파일, `_meta.json`의 `files`가 월 수와 같다.
- [ ] **Step 3: 테스트 작성** (`write_raw`로 raw를 만든다):
  - `test_fsc_rows`: `srtnCd=A005930`, `basDt=20261127`, `lstgStCnt=5919637922`, `mrktTotAmt=300000000000000` → `("005930", date(2026,11,27), 5919637922.0, 3e14, "fsc")`.
  - `test_kis_quote_date_from_filename`: `quote_20261201.csv`의 미국 `shar` → `date(2026,12,1)`, `source == "kis_quote"`, `shar`가 빈 행은 없다.
  - `test_dei_single_ticker_cik_only`: AAPL(CIK 하나에 티커 하나)의 `dei` 두 분기는 두 행, BRK.A·BRK.B(같은 CIK)의 `dei`는 0행. 같은 `end`를 두 번 공시하면 늦은 `filed` 값.
- [ ] **Step 4: 실패 확인** — `pytest tests/test_silver_shares.py -q`. Expected: `AttributeError: module 'silver' has no attribute 'share_count'`.
- [ ] **Step 5: 구현** — `_raw_csv`·`_latest_dt`·`_universe_us`를 쓴다. `daily_kr`에 `kr_fsc = BashOperator(task_id="kr_fsc", bash_command=collect("kr_fsc.py", "{{ data_interval_end.in_timezone('Asia/Seoul').strftime('%Y%m') }}"))`를 `kr_dart` 다음에 체인한다. DAG 테스트의 태스크 순서 기대값에 `kr_fsc`를 넣는다. 키가 승인되지 않은 채 이 DAG가 돌면 `daily_kr` 전체가 멈추므로, Step 1이 통과한 뒤에 병합한다. 명세서를 고친다.
- [ ] **Step 6: 통과 확인** — Spark 테스트 3 passed, DAG 테스트 전체 통과.
- [ ] **Step 7: 커밋** — `feat(collect): 상장주식수 silver 표와 daily_kr 주식시세정보 수집 추가`

### Task 6: 시가총액(분할 보정·기준점 비율·발행사 합산)

**Files:**
- Create: `pipelines/spark/fundamentals.py`(이 태스크는 시가총액 함수만), `pipelines/spark/tests/test_fundamentals.py`

**Interfaces:**
- Consumes: silver `share_count`(Task 5), `price_daily`, `instrument`(`issuer_id` 포함).
- Produces:
  - `sample_dates(prices: DataFrame, as_of: str) -> list[str]` — 정한 것 15의 날짜(오름차순, 마지막이 `as_of`, 최대 61개, `as_of`가 월말이면 한 번만).
  - `split_adjusted(shares: DataFrame) -> DataFrame` — 입력·출력 열 `market, symbol, date, shares`. 정한 것 10.
  - `anchors(shares: DataFrame, prices: DataFrame, market: str) -> DataFrame` — 열 `symbol, date, cap`. 국내는 `fsc`의 `market_cap`과 스냅샷 `shares × close`, 미국은 `split_adjusted`(`dei`+스냅샷) `× close`.
  - `market_caps(anchors: DataFrame, prices: DataFrame, instrument: DataFrame, dates: list[str]) -> DataFrame` — 열 `market, symbol, date, cap, issuer_cap`. 정한 것 9·12.

- [ ] **Step 1: 테스트 작성**:
  - `test_sample_dates`: 2021-11~2026-12 영업일 일봉, `as_of="2026-12-01"` → 첫 값 `"2021-12-31"`, 마지막 두 값 `"2026-11-30"`, `"2026-12-01"`, 61개.
  - `test_split_is_adjusted`: 주식수 `100(2025-03-31), 102(2025-06-30), 410(2025-09-30)` → `[400.0, 408.0, 410.0]`(102→410이 4:1이라 앞 둘에 4를 곱한다).
  - `test_reverse_split_is_adjusted`: `1000 → 101`(1:10) → 앞 값 `100.0`.
  - `test_non_integer_jump_is_not_split`: `100 → 230` → 그대로 `[100.0, 230.0]`.
  - `test_anchor_scales_by_adjusted_close`: 기준점 `2026-01-02` 시가총액 `1000`, 그날 종가 `50`, `d` 종가 `60` → `cap == 1200.0`; `d`가 기준점보다 앞이고 다른 기준점이 없으면 뒤의 기준점으로 같은 계산.
  - `test_nearest_earlier_anchor_wins`: 기준점이 `d` 앞뒤에 하나씩이면 앞의 것.
  - `test_issuer_sum`: 같은 `issuer_id`의 두 종목 `cap` 300·700 → 두 행 모두 `issuer_cap == 1000.0`, `issuer_id`가 빈 종목은 `issuer_cap == cap`.
- [ ] **Step 2: 실패 확인** — `pytest tests/test_fundamentals.py -q`. Expected: `ModuleNotFoundError: No module named 'fundamentals'`.
- [ ] **Step 3: 구현** — 분할 배수는 `log(배수)`를 `Window.partitionBy(symbol).orderBy(date).rowsBetween(1, unboundedFollowing)`로 더해 `exp`로 곱한다. 기준점 고르기는 날짜 × 기준점 조인 후 `d` 이전 최대 날짜, 없으면 이후 최소 날짜(`row_number`). 정한 것 9~12의 이유를 주석으로 남긴다.
- [ ] **Step 4: 통과 확인** — Expected: 7 passed.
- [ ] **Step 5: 커밋** — `feat(model): 상장주식수로 발행사 시가총액 만들기 추가`

### Task 7: PER·PBR·백분위·영업이익 증가율·200일선과 `fundamentals.py` 실행

**Files:**
- Modify: `pipelines/spark/fundamentals.py`, `pipelines/spark/tests/test_fundamentals.py`, `docs/spec.md` 2.5(`fundamentals.py` 줄에 정한 것 9~17을 짧게, 자세한 값은 표 아래 목록으로)

**Interfaces:**
- Consumes: Task 6 함수, `risk_score.pct(raw, *groups)`, `risk_score.STALE_MONTHS`, `features.market_as_of`, `load_service_db._gold_as_of`.
- Produces:
  - `financial_values(fin: DataFrame, dates: list[str]) -> DataFrame` — 열 `market, symbol, date, ni_ttm, equity, op_income_yoy`. 정한 것 13·16.
  - `valuations(caps: DataFrame, fin_vals: DataFrame) -> DataFrame` — 열 `market, symbol, date, per, pbr`.
  - `percentiles(vals: DataFrame, instrument: DataFrame, as_of: str) -> DataFrame` — `as_of` 한 행씩, 열 `market, symbol, per, pbr, per_sector_pct, per_5y_pct, pbr_sector_pct, pbr_5y_pct`. 상수 `MIN_PEERS = 5`, `MIN_SAMPLES = 24`, `YEARS = 5`.
  - `trend(prices: DataFrame, as_of: str) -> DataFrame` — 열 `market, symbol, ma200_gap, ma200_days`. 상수 `MA_DAYS = 200`.
  - `build(instrument, prices, fin, shares, as_of, market) -> DataFrame` — 유니버스 전 종목, `OUT_COLS = ["market", "symbol", "as_of", "per", "pbr", "per_sector_pct", "per_5y_pct", "pbr_sector_pct", "pbr_5y_pct", "op_income_yoy", "ma200_gap", "ma200_days"]`.
  - `main()` — `--market`, `--as-of`. 쓰는 곳 `{GOLD}/fundamentals/as_of={as_of}/market={market}`, 출력 줄 `fundamentals market=kr as_of=… rows=… per=… ma200=…`(값이 있는 행 수).

- [ ] **Step 1: 테스트 작성**:
  - `test_ttm_per_and_pbr`: 네 분기 순이익 `10, 20, 30, 40`(분기 끝 2025-12-31~2026-09-30), 자본 `500`, `issuer_cap = 2000` → `per == 20.0`, `pbr == 4.0`.
  - `test_loss_and_negative_equity_are_null`: TTM `-5` → `per is None`; 자본 `-1` → `pbr is None`.
  - `test_missing_quarter_breaks_ttm`: 넷째 분기가 비거나 분기 간격이 맞지 않으면(첫째·넷째 차이 365일) `per is None`.
  - `test_stale_financials_are_null`: 최근 분기가 `as_of`보다 19개월 앞서면 `per`·`pbr`·`op_income_yoy`가 `None`.
  - `test_op_income_yoy`: 최근 분기 `120`, 1년 전 `100` → `0.2`; 1년 전이 `-50`이면 `None`.
  - `test_sector_pct_needs_five_peers`: 같은 업종 PER `10, 20, 30, 40, 50` → `[0, 25, 50, 75, 100]`; 4개 업종은 모두 `None`; 업종이 빈 종목은 `None`.
  - `test_5y_pct`: 표본 PER `1..30`이고 `as_of` 값이 `30` → `100.0`; 값 있는 표본이 23개면 `None`.
  - `test_trend`: 종가 `1..250` → `ma200_gap == pytest.approx(250 / 150.5 - 1)`, `ma200_days == 51`(`ma200`이 있는 200~250번째 행이 모두 위); 199행이면 둘 다 `None`.
  - `test_build_keeps_etf_with_trend_only`: ETF 행은 `per`~`op_income_yoy`가 `None`이고 `ma200_gap`은 있다. 출력 열이 `OUT_COLS`.
- [ ] **Step 2: 실패 확인** — Expected: `AttributeError`로 9개 실패.
- [ ] **Step 3: 구현** — 백분위는 `risk_score.pct`를 그대로 쓴다(업종: `pct(F.col("per"), "market", "sector")` 뒤 그룹 수 `< MIN_PEERS`면 `None`, 5년: 표본 행에 `pct(F.col("per"), "market", "symbol")` 뒤 `as_of` 행만). `main`은 `risk_score.main`과 같은 틀(시장별 `market_as_of`, 쓴 뒤 다시 읽어 개수 출력). 명세서 2.5를 고친다.
- [ ] **Step 4: 통과 확인** — Expected: `test_fundamentals.py` 16 passed.
- [ ] **Step 5: 실데이터 확인** — `dc exec airflow-scheduler` 안에서 `silver.py --table share_count` 후 `spark-submit … fundamentals.py`. Expected: 두 시장 출력 줄에서 국내 `per`가 있는 행이 보통주 수의 절반 이상, 삼성전자(`005930`) PER이 KIS 스냅샷 `per`(`data/raw/kr/kis_quote/quote_20261201.csv`)와 ±30% 안(분기 기준·발행사 합산 차이). 크게 다르면 원인을 찾아 정한 것에 적는다.
- [ ] **Step 6: 커밋** — `feat(model): fundamentals 잡(PER·PBR·백분위·200일선) 추가`

### Task 8: `batch_fundamentals` 적재와 DAG 연결

**Files:**
- Modify: `pipelines/spark/load_service_db.py`, `pipelines/spark/tests/test_load_risk_score.py`(→ 병합 함수 이름이 바뀌면 같이), `pipelines/dags/bootstrap.py`, `pipelines/dags/daily_kr.py`, `pipelines/dags/daily_us.py`, `pipelines/dags/tests/test_bootstrap.py`, `pipelines/dags/tests/test_daily.py`, `docs/spec.md` 2.4(`bootstrap`·`daily_*` 순서에 `fundamentals`), 2.5(`load_service_db.py` 줄, 완료 기준)

**Interfaces:**
- Produces: `_merge_as_of(cur, table: str, stg: str, cols: list[str], market: str, as_of: str) -> tuple[int, int]`(정한 것 19, 기존 `_merge_risk_score`를 대신한다), `FUNDAMENTALS_COLS`, 로더 `fundamentals(spark, market, full, as_of)`, `LOAD_ORDER` 끝에 `"fundamentals"`.

- [ ] **Step 1: 테스트 작성** — `test_load_risk_score.py`에 `batch_fundamentals` 임시 표와 `stg_fundamentals_kr`을 더하고 `test_fundamentals_merge_same_rules`: 같은 `as_of` 재적재 때 빠진 종목 행 삭제, 40일 전 `as_of` 삭제, upsert 값 갱신. DAG 테스트: bootstrap 체인 `risk_score → fundamentals → load_service_db`, daily 두 DAG도 `risk_score` 다음 `fundamentals`.
- [ ] **Step 2: 실패 확인** — Spark 적재 테스트(PostgreSQL 있는 컨테이너), DAG 테스트. Expected: 새 테스트 실패.
- [ ] **Step 3: 구현** — `risk_score` 로더도 `_merge_as_of`를 쓰게 바꾼다. DAG의 잡 튜플에 `"fundamentals"`를 `risk_score` 뒤에 넣는다. 명세서를 고친다.
- [ ] **Step 4: 통과 확인** — 두 테스트 전체 통과.
- [ ] **Step 5: 끝까지 돌려 확인** — `load_service_db.py --table fundamentals` 후 `curl -s localhost:8000/api/instruments/kr/005930`. Expected: `fundamentals.per`가 숫자, `ma200_gap`·`ma200_days`가 있다. `curl -s "localhost:8000/api/instruments?market=kr&sort=value" | head -c 400`이 거래대금 큰 종목부터.
- [ ] **Step 6: 커밋** — `feat(collect): batch_fundamentals 적재와 DAG fundamentals 태스크 추가`
