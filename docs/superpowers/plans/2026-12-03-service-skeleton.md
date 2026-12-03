# 서비스 뼈대 (S3-1, JMC-41) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `service` 프로필로 postgres·redis·backend·frontend가 뜨고, 3단계의 API·화면 카드(S3-2~S3-7)가 그 위에 바로 올라갈 공통 바탕(DRF 설정, 오류 형식, `api.js`, 문구·용어 모음, 레이아웃, 라우트와 가드)이 생긴다.

**Architecture:** backend는 기존 `config` 프로젝트에 DRF·Redis 캐시·daphne를 더하고, 앱에 속하지 않는 공통 뷰(`health`, `csrf`, `/api` 404)는 `config/api.py`에 둔다. frontend는 Vite 개발 서버가 `/api`를 backend로 프록시해 같은 출처를 만들고(명세서 4.1), 화면은 아직 빈 자리표시 하나를 라우트마다 쓴다. 각 화면 카드가 자기 라우트의 컴포넌트를 바꿔 끼운다.

**Tech Stack:** Django 5.2, DRF 3.16, daphne 4.2, redis-py 6.2, Redis 7, Node 22, Vue 3.5, Vite 6, Vue Router 4, Pinia 3, ECharts 5 + vue-echarts 7

**Spec:** `docs/spec.md` 1(공통 규약)·2.1·4.1·4.3·5.1·5.2·5.5. 노션 카드 JMC-41의 완료 조건이 이 계획의 범위다.

## Global Constraints

- 오류 응답은 `{"detail": "..."}`(명세서 4.3). 입력 검증 오류만 `fields`(필드별 메시지)를 더한다.
- 인증은 Django 세션 쿠키와 CSRF 토큰. 개발 중에는 Vite 프록시로 같은 출처를 만든다(명세서 4.1). 프록시의 `changeOrigin`을 켜지 않는다.
- 목록은 페이지 단위, 기본 50건(명세서 4.3).
- 비밀값은 루트 `.env`에서만 읽고, 컨테이너에는 `env_file`로 넘긴다. 키 값을 출력하지 않는다.
- 문장 틀은 `src/copy.js` 한 곳. 판정어(좋다, 나쁘다, 안전하다, 싸다, 비싸다, 사라, 팔아라)를 쓰지 않는다. 등급 이름은 `매우 낮음`·`낮음`·`보통`·`높음`·`매우 높음`만(명세서 5.5).
- 등급 경계: 0~20 매우 낮음, 20~40 낮음, 40~60 보통, 60~80 높음, 80~100 매우 높음. 경계값은 위 등급(20.0은 낮음, 100은 매우 높음)(명세서 3.2).
- 면책 문구(그대로): "투자 권유가 아닌 참고용 정보이며, 과거 데이터 기준 예측은 실제와 다를 수 있습니다."
- fallback 문구(그대로): "데이터가 부족해 시장 평균으로 계산"
- 금액은 원화 정수와 천 단위 구분, 비율은 소수 첫째 자리(명세서 5.5).
- 호스트에 node가 없다. npm 명령은 `docker run --rm -v "$PWD/frontend:/app" -w /app node:22-alpine npm …`로 돌린다(아래 `npmd`).
- `dc` = 저장소 루트에서 `MSYS_NO_PATHCONV=1 docker compose -f infra/docker-compose.yml --env-file .env --profile service`.
- 커밋은 `<타입>(<영역>): <한글 요약>`, 태스크마다 한 커밋.

## 이미 해 둔 것 (12/03 세션, 커밋 전)

작업 폴더에 아래 변경이 있다. Task 1·3은 이것을 검증하고 커밋하는 데서 시작한다.

- `backend/requirements.txt`: `djangorestframework>=3.16,<3.17`, `daphne>=4.2,<4.3`, `redis>=6.2,<6.3`
- `backend/config/settings.py`: `INSTALLED_APPS` 맨 앞 `daphne`, `rest_framework`. `ASGI_APPLICATION`. `CACHES`(RedisCache, `REDIS_URL` 기본 `redis://127.0.0.1:6379/0`). `REST_FRAMEWORK`(SessionAuthentication, 기본 권한 IsAuthenticated, JSONRenderer만, PageNumberPagination 50, `EXCEPTION_HANDLER = config.api.exception_handler`)
- `backend/config/api.py`: `exception_handler`, `health`, `csrf`, `not_found`
- `backend/config/urls.py`: `api/health`, `api/csrf`, 맨 끝 `re_path(r"^api/", not_found)`
- `backend/config/tests.py`: 테스트 5개(아래 Task 1)
- `infra/backend/Dockerfile`, `infra/docker-compose.yml`의 `redis`·`backend`·`frontend` 서비스와 `frontend-node-modules` 볼륨
- `frontend/`: `package.json`, `vite.config.js`, `index.html`, `src/main.js`, `src/api.js`
- `docs/spec.md` 2.1·4.3, `README.md` 수정(Task 1 Step 5, Task 3 Step 6·7)

## Review Focus

1. **backend가 꺼져 있거나 재시작 중**: 화면이 흰 화면으로 죽지 않는다. `api()`는 `ApiError(0, '서버에 연결하지 못했습니다.')`를 던지고, 가드는 로그아웃 상태로 보고, 바닥글은 "서버 연결 안 됨"을 띄운다 → Task 2 `guard.test.js`의 `fetchMe 실패면 로그아웃으로 본다`, Task 3 Step 5.
2. **로그아웃 상태에서 보호 경로 직접 진입**(`/portfolio?x=1` 북마크): `/login?next=/portfolio?x=1`로 가고 원래 경로가 보존된다 → Task 2 `guard.test.js`의 `보호 경로는 next를 붙여 로그인으로`.
3. **첫 POST에 CSRF 쿠키가 아직 없음**: `api()`가 `/api/csrf`를 먼저 불러 쿠키를 받고 `X-CSRFToken`을 붙인다. 403이 나지 않는다 → Task 1 `test_csrf_endpoint_sets_cookie`. DRF는 로그인한 요청에만 CSRF를 검사하므로 브라우저 흐름 확인은 로그인이 생기는 S3-2에서 한다.
4. **등급 경계값과 빈 점수**(0, 19.99, 20.0, 100, `null`): 명세서 3.2대로 매기고 `null`은 등급 없음 → Task 2 `copy.test.js`의 `gradeOf 경계`.
5. **없는 경로**: 없는 `/api/...`는 HTML이 아니라 `{"detail"}` 404, 없는 화면 경로는 '없는 페이지' 자리표시 → Task 1 `test_unknown_api_path_is_json_detail`, Task 2 라우트 `/:pathMatch(.*)*`.

---

### Task 1: backend 공통 API와 redis·backend 컨테이너

**Files:**
- Modify(작성됨): `backend/requirements.txt`, `backend/config/settings.py`, `backend/config/urls.py`, `infra/docker-compose.yml`(redis·backend)
- Create(작성됨): `backend/config/api.py`, `backend/config/tests.py`, `infra/backend/Dockerfile`
- Modify: `docs/spec.md` 4.3

**Interfaces:**
- Produces:
  - `GET /api/health` → 200 `{"status": "ok", "db": true, "redis": true}`, 하나라도 실패면 503 `{"status": "degraded", ...}`. 로그인 없이 호출.
  - `GET /api/csrf` → 204, `csrftoken` 쿠키를 심는다.
  - 없는 `/api/*` → 404 `{"detail": "없는 API 경로입니다."}`
  - 검증 오류 → `{"detail": "입력값을 확인해 주세요.", "fields": {<필드>: [<메시지>]}}`
  - 새 앱의 API는 `config/urls.py`에서 `re_path(r"^api/", ...)` **위에** `path("api/<앱>/", include(...))`로 더한다. 기본 권한이 IsAuthenticated이므로 로그인 없이 부를 뷰는 `AllowAny`를 명시한다.

- [ ] **Step 1: 테스트 확인** — `backend/config/tests.py`에 이미 있는 다섯 개: `test_health_reports_db_and_redis`, `test_health_is_503_when_redis_down`(`config.api._redis_ok`를 mock), `test_unknown_api_path_is_json_detail`(`POST /api/nope` → 404, 키는 `detail`뿐), `test_csrf_endpoint_sets_cookie`(204, `csrftoken` 쿠키), `test_validation_error_keeps_fields_under_detail`.
- [ ] **Step 2: redis·backend를 띄운다**

  Run: `dc up -d --build postgres redis backend` 후 `dc ps`
  Expected: 세 서비스 모두 `healthy`. backend 로그에 마이그레이션 적용과 daphne 시작이 보인다.

  jmc batch 스택의 postgres가 이미 떠 있으면 같은 컨테이너를 쓴다(같은 compose 프로젝트 `jmc`).
- [ ] **Step 3: 전체 backend 테스트**

  Run: `dc exec -T backend python manage.py test`
  Expected: 기존 `accounts`·`market` 테스트를 포함해 모두 OK
- [ ] **Step 4: 호스트에서 확인**

  Run: `curl -s localhost:8001/api/health` / `curl -s -X POST localhost:8001/api/nope`
  Expected: `{"status":"ok","db":true,"redis":true}` / `{"detail":"없는 API 경로입니다."}`
- [x] **Step 5: 명세서 4.3 수정** — 표에 `GET /health`(DB·Redis 상태, 로그인 없이), `GET /csrf`(CSRF 쿠키 발급, 첫 쓰기 요청 전) 두 줄을 더하고, "오류는 `{"detail": "..."}`" 문장 뒤에 "입력 검증 오류는 `fields`에 필드별 메시지를 더한다"를 붙인다.
- [ ] **Step 6: 커밋**

  ```bash
  git add backend infra/backend infra/docker-compose.yml docs/spec.md
  git commit -m "feat(infra): service 프로필에 redis·backend와 DRF 공통 API 추가"
  ```
  compose의 `frontend` 서비스 정의도 이 커밋에 함께 들어간다(같은 파일). 동작 확인은 Task 3에서 한다.

---

### Task 2: frontend 뼈대 (문구·용어, 레이아웃, 라우트와 가드)

**Files:**
- Modify(작성됨): `frontend/package.json`(`"test": "node --test \"src/**/*.test.js\""` 스크립트 추가)
- Create: `frontend/src/copy.js`, `frontend/src/copy.test.js`, `frontend/src/glossary.js`, `frontend/src/styles.css`, `frontend/src/App.vue`, `frontend/src/components/AppLayout.vue`, `frontend/src/components/Term.vue`, `frontend/src/components/Disclaimer.vue`, `frontend/src/views/PlaceholderView.vue`, `frontend/src/stores/auth.js`, `frontend/src/router/index.js`, `frontend/src/router/guard.js`, `frontend/src/router/guard.test.js`
- Create: `frontend/package-lock.json`(`npmd npm install`이 만든다)

**Interfaces:**
- Consumes: `api(path, {method, body, signal})`, `ApiError{status, detail, fields}` (`src/api.js`, 작성됨). Task 1의 `/api/health`.
- Produces:
  - `copy.js`: `GRADE_NAMES`(5개 배열), `gradeOf(score: number|null) -> 1..5|null`, `gradeName(score) -> string|null`, `formatKrw(n: number) -> "1,730,000원"`, `formatPct(ratio: number) -> "15.2%"`(0.152 입력), `DISCLAIMER`, `FALLBACK_NOTE`
  - `glossary.js`: `GLOSSARY: Record<key, {term: string, desc: string}>`. 키: `volatility`, `risk_share`, `max_drawdown`, `beta`, `per`, `pbr`, `leverage`, `monthly_loss`, `effective_n`, `diversification`, `risk_score`, `price_range`. 설명은 명세서 3.2~3.4의 정의를 쉬운 말로, 판정어 없이 쓴다.
  - `<Term k="volatility">변동성</Term>`: 슬롯 글자에 점선 밑줄, 마우스를 올리거나 키보드로 포커스하면 `GLOSSARY[k].desc` 툴팁(`role="tooltip"`, `aria-describedby`로 연결). 없는 키면 슬롯 글자만 보인다.
  - `<Disclaimer />`: `DISCLAIMER`를 작은 글씨로.
  - `useAuthStore()`: state `user: object|null`, `loaded: boolean`. action `fetchMe()`: `GET /auth/me` 성공이면 `user`에 넣고, 어떤 `ApiError`든 `user = null`. 둘 다 `loaded = true`. S3-2가 `login`·`logout`·`signup` action을 더한다.
  - `guard.js`: `resolveRoute(to: {fullPath, meta}, user: object|null) -> true | {path, query?}`
    - `meta.requiresAuth`이고 `user`가 없으면 `{path: '/login', query: {next: to.fullPath}}`
    - `meta.guestOnly`이고 `user`가 있으면 `{path: '/portfolio'}`
    - 그 밖은 `true`
  - 라우트(`meta.title`은 자리표시 화면 제목):

    | 경로 | name | meta |
    | --- | --- | --- |
    | `/` | `home` | `guestOnly`(로그인하면 `/portfolio`로, 명세서 5.2) |
    | `/signup` | `signup` | `guestOnly` |
    | `/login` | `login` | `guestOnly` |
    | `/me` | `me` | `requiresAuth` |
    | `/portfolio` | `portfolio` | `requiresAuth` |
    | `/portfolio/performance` | `performance` | `requiresAuth` |
    | `/stocks` | `stocks` | |
    | `/stocks/:market/:symbol` | `stock` | |
    | `/feed` | `feed` | `requiresAuth` |
    | `/alerts` | `alerts` | `requiresAuth` |
    | `/:pathMatch(.*)*` | `not-found` | 제목 "없는 페이지" |

    `router.beforeEach`는 `auth.loaded`가 거짓이면 `await auth.fetchMe()` 뒤 `resolveRoute(to, auth.user)`를 돌려준다.
  - CSS 변수(`styles.css` `:root`): `--grade-1: #3b7dd8; --grade-2: #5fa8c9; --grade-3: #c9a83a; --grade-4: #e0803c; --grade-5: #d1453b;`. 등급 색은 언제나 등급 이름 글자와 함께 쓴다(명세서 5.5).

- [ ] **Step 1: 실패하는 테스트 작성** — `node:test`와 `node:assert/strict`만 쓴다(추가 의존성 없음).

  `src/copy.test.js`:
  ```js
  test('gradeOf 경계', () => {
    assert.equal(gradeOf(0), 1); assert.equal(gradeOf(19.99), 1)
    assert.equal(gradeOf(20), 2); assert.equal(gradeOf(80), 5)
    assert.equal(gradeOf(100), 5); assert.equal(gradeOf(null), null)
    assert.equal(gradeName(40), '보통')
  })
  test('금액·비율 형식', () => {
    assert.equal(formatKrw(1730000), '1,730,000원'); assert.equal(formatKrw(1234.6), '1,235원')
    assert.equal(formatPct(0.152), '15.2%'); assert.equal(formatPct(0.15), '15.0%')
  })
  test('문구에 판정어가 없다', () => {
    const all = [DISCLAIMER, FALLBACK_NOTE, ...GRADE_NAMES, ...Object.values(GLOSSARY).map((g) => g.desc)].join(' ')
    for (const w of ['좋', '나쁘', '안전', '싸', '비싸', '사라', '팔아라']) assert.ok(!all.includes(w), w)
  })
  ```
  `src/router/guard.test.js`:
  ```js
  test('보호 경로는 next를 붙여 로그인으로', () => {
    assert.deepEqual(resolveRoute({ fullPath: '/portfolio?x=1', meta: { requiresAuth: true } }, null),
      { path: '/login', query: { next: '/portfolio?x=1' } })
  })
  test('로그인 사용자는 guestOnly에서 주 화면으로', () => {
    assert.deepEqual(resolveRoute({ fullPath: '/', meta: { guestOnly: true } }, { email: 'a@b.c' }), { path: '/portfolio' })
  })
  test('공개 경로는 통과', () => {
    assert.equal(resolveRoute({ fullPath: '/stocks', meta: {} }, null), true)
  })
  ```
  `fetchMe 실패면 로그아웃으로 본다`: 스토어는 Pinia라 node 단위 테스트를 두지 않고, Task 3 Step 5에서 S3-2 전의 `/api/auth/me`(404)로 확인한다.
- [ ] **Step 2: 실패 확인**

  Run: `npmd npm install` 후 `npmd npm test`
  Expected: 모듈이 없어 FAIL
- [ ] **Step 3: `copy.js`·`glossary.js`·`guard.js` 구현** — `gradeOf`는 `Math.min(5, Math.floor(score / 20) + 1)`, `formatKrw`는 `Math.round` 뒤 `toLocaleString('ko-KR')`.
- [ ] **Step 4: 테스트 통과 확인**

  Run: `npmd npm test`
  Expected: 6개 PASS
- [ ] **Step 5: 화면 쪽 구현** — `styles.css`, `App.vue`(`<AppLayout><RouterView/></AppLayout>`), `AppLayout.vue`, `Term.vue`, `Disclaimer.vue`, `PlaceholderView.vue`(`route.meta.title`과 "준비 중" 한 줄), `stores/auth.js`, `router/index.js`. 바닥글은 처음 뜰 때 `/api/health`를 한 번 불러 "서버 연결됨"/"서버 연결 안 됨"을 보여 준다(프록시 확인용).
  - `AppLayout`: 머리글에 서비스 이름(`/`로), 메뉴(포트폴리오·종목·뉴스·공시·알림), 오른쪽에 로그인 상태(`user`가 있으면 '내 정보', 없으면 '로그인'). 검색창 자리는 비활성 입력칸(`placeholder="종목 검색"`)으로 두고 S3-3이 `<SearchBox>`로 바꾼다.
  - vue-echarts는 의존성만 넣고 등록하지 않는다. 차트를 처음 쓰는 카드(S3-3)가 등록한다.
- [ ] **Step 6: 빌드 확인**

  Run: `npmd npm run build`
  Expected: `dist/` 생성, 경고 없이 끝남(`dist/`는 `.gitignore`에 있다)
- [ ] **Step 7: 커밋**

  ```bash
  git add frontend
  git commit -m "feat(frontend): Vue 뼈대와 라우트·가드·문구 모음 추가"
  ```

---

### Task 3: frontend 컨테이너, 프록시 확인, 문서

**Files:**
- Modify: `docs/spec.md` 2.1, `README.md`('환경 준비' 4번 뒤)
- 확인만: `infra/docker-compose.yml`의 `frontend`, `frontend/vite.config.js`

**Interfaces:**
- Consumes: Task 1의 backend, Task 2의 frontend

- [ ] **Step 1: service 프로필 전체를 띄운다**

  Run: `dc up -d --build` 후 `dc ps`
  Expected: postgres·redis·backend·frontend 모두 `healthy`(frontend는 첫 `npm ci` 때문에 1~2분)
- [ ] **Step 2: 프록시로 같은 출처 확인**

  Run: `curl -s localhost:5173/api/health`
  Expected: `{"status":"ok","db":true,"redis":true}`
- [ ] **Step 3: 화면 확인** — 브라우저로 `http://localhost:5173/`, `/stocks`, `/stocks/kr/005930`, `/없는경로`를 연다.
  Expected: 레이아웃과 각 제목이 보이고, 바닥글에 "서버 연결됨".
- [ ] **Step 4: 가드 확인** — `http://localhost:5173/portfolio?x=1`을 연다.
  Expected: `/login?next=/portfolio?x=1`로 바뀐다(S3-2 전이라 `/api/auth/me`가 404 → 로그아웃으로 본다. Review Focus 1·2).
- [ ] **Step 5: backend가 꺼진 경우** — `dc stop backend` 뒤 화면을 새로 고친다.
  Expected: 흰 화면이 아니라 레이아웃이 보이고 바닥글에 "서버 연결 안 됨". 확인 뒤 `dc start backend`.
- [x] **Step 6: 명세서 2.1 수정** — "지금은 `batch` 프로필과 postgres만 정의돼 있고 나머지는 6장의 단계에 맞춰 더한다"를 "`batch` 프로필과 `service` 프로필의 postgres·redis·backend·frontend가 정의돼 있고, elasticsearch·kibana와 `realtime`은 6장의 단계에 맞춰 더한다"로 바꾼다. 표 아래에 한 줄: "backend는 뜰 때 `migrate`를 적용하고 daphne로 8000번을, frontend는 Vite 개발 서버로 5173번을 연다. 둘 다 코드 폴더를 붙여 고치면 바로 반영된다(frontend는 Windows 바인드 마운트라 폴링)."
- [x] **Step 7: README 수정** — '환경 준비' 4번(batch) 뒤에 service 프로필 띄우는 명령과 주소 표(`http://localhost:5173` 화면, `http://localhost:8001/api/health` API)를 넣는다. 5번의 호스트 `migrate` 안내는 service 프로필 없이 batch만 쓸 때로 남긴다.
- [ ] **Step 8: 커밋**

  ```bash
  git add docs/spec.md README.md
  git commit -m "docs(infra): service 프로필 실행법과 명세서 2.1 반영"
  ```
