# 이 PC를 서버로 한 배포 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 이 PC에서 도는 `service`(+`realtime`) 프로필을 `https://pago.dpdns.org`로 바깥에 공개한다.

**Architecture:** 기존 `infra/docker-compose.yml`은 개발용으로 그대로 두고, `infra/docker-compose.prod.yml`을 덧씌워 frontend를 "빌드된 정적 파일 + nginx" 컨테이너로 바꾸고 `/api`·`/ws`를 backend(daphne)로 넘긴다. 바깥 연결은 Cloudflare Tunnel을 compose 서비스(`tunnel`, `cloudflare/cloudflared`)로 띄워 Docker가 켜지면 같이 뜨게 한다. Django 운영 설정(DEBUG, 허용 호스트, CSRF 출처, 보안 쿠키, 프록시 수)은 환경변수로 받고, 운영 값은 prod 덧씌우기 파일이 넣는다.

**Tech Stack:** Docker Compose v5(`!reset` 태그 사용), nginx 1.27-alpine, node 22-alpine(빌드 단계), Django 5 + daphne, cloudflared(원격 관리 터널, 토큰 방식)

**Spec:** 노션 JMC-80 카드(완료 조건 5개), 명세서 2.1(인프라)·4.1(구성). 도메인 `pago.dpdns.org`는 Cloudflare 존으로 위임 완료(NS `ganz`·`rachel.ns.cloudflare.com`).

## Global Constraints

- 개발용 실행(`docker compose -f infra/docker-compose.yml --env-file .env --profile service up`)과 `manage.py test`는 지금과 똑같이 돌아야 한다. 새 환경변수가 없으면 지금 값(`DEBUG=1`, `ALLOWED_HOSTS=localhost,127.0.0.1`, `NUM_PROXIES=0`)이 된다.
- 바깥에서 들어오는 입구는 터널 하나다. 호스트에 새로 여는 포트는 `127.0.0.1:8090`(nginx, 로컬 확인용) 하나이고 `0.0.0.0`으로 열지 않는다. Airflow·Kibana·ES·Flink는 공개하지 않는다.
- 비밀값(`CLOUDFLARE_TUNNEL_TOKEN`, `DJANGO_SECRET_KEY`)은 `.env`에만 두고 커밋하지 않는다. `.env.example`에는 이름과 설명만.
- 주석 규칙(CLAUDE.md): 이유만, 한글, 명세서 근거는 절 번호.
- 화면 문구는 바꾸지 않는다.

## Review Focus

1. **로그인·가입 POST의 CSRF**: `https://pago.dpdns.org`에서 보낸 POST가 403 없이 통과해야 하고, 다른 Origin은 403이어야 한다. → Task 1 테스트 `test_prod_env_sets_csrf_and_secure_cookies`, Task 3 Step 6 curl 확인.
2. **알림 WebSocket(`wss://…/ws/alerts/`)**: nginx가 Upgrade 헤더를 넘기지 않거나 60초 무응답에 끊으면 알림이 조용히 멈춘다. → Task 2 nginx 설정의 `/ws/` 블록(`proxy_read_timeout 1h`), Task 4 Step 5 브라우저 확인.
3. **새로고침·딥링크(`/portfolio`, `/stocks/005930`)**: nginx가 404를 내면 안 되고 `index.html`을 줘야 한다. → Task 2 Step 5.
4. **로그인 시도 제한(throttle)이 모든 사용자를 한 사람으로 세는 문제**: 프록시 뒤에서 `NUM_PROXIES=0`이면 전부 nginx 주소로 세어 한 명이 10번 틀리면 모두 막힌다. → nginx가 `X-Forwarded-For`를 `CF-Connecting-IP`(없으면 접속 주소) 하나로 덮어쓰고 Django `NUM_PROXIES=1`. Task 1·2.
5. **재부팅 후 복구**: Docker Desktop은 Windows에 로그인해야 뜬다. 모든 서비스에 `restart: unless-stopped`가 있어야 로그인 후 사이트가 다시 열린다. → Task 3 Step 1, Task 4 Step 6.

---

## File Structure

| 파일 | 할 일 |
|---|---|
| `backend/config/settings.py` (수정) | 운영 설정 5개를 환경변수로 받는다 |
| `backend/config/tests.py` (수정) | 설정을 하위 프로세스로 불러 값 확인 |
| `infra/backend/Dockerfile` (수정) | 코드를 이미지에 복사(운영은 바인드 마운트 없이 돈다. 개발은 마운트가 덮어써서 영향 없음) |
| `infra/frontend/Dockerfile` (새) | node로 `npm ci && npm run build` → nginx 이미지에 `dist/`와 설정 복사 |
| `infra/frontend/nginx.conf` (새) | 정적 파일, SPA fallback, `/api`·`/ws` 프록시, 실제 IP·프로토콜 헤더 |
| `frontend/.dockerignore` (새) | `node_modules`, `dist`, `.vite` 제외 |
| `infra/docker-compose.prod.yml` (새) | frontend 교체, backend 운영 환경변수·마운트 제거, `restart`, `tunnel` 서비스 |
| `.env.example` (수정) | `DEPLOY_HOST`, `CLOUDFLARE_TUNNEL_TOKEN` |
| `README.md`, `docs/spec.md` 2.1·4.1 (수정) | 운영 실행·터널 설정·PC 전원 설정 |

---

### Task 1: Django 운영 설정을 환경변수로

**Files:**
- Modify: `backend/config/settings.py:40-41`(DEBUG·ALLOWED_HOSTS), `:141`(NUM_PROXIES)
- Test: `backend/config/tests.py`

**Interfaces:**
- Produces(Task 3이 넣는 환경변수):
  - `DJANGO_DEBUG` = `"0"`/`"1"` (기존, 기본 `"1"`)
  - `DJANGO_ALLOWED_HOSTS` = 쉼표 목록, 기본 `"localhost,127.0.0.1"`
  - `DJANGO_CSRF_TRUSTED_ORIGINS` = 쉼표 목록, 기본 빈 값 → `[]`
  - `DJANGO_SECURE_COOKIES` = `"1"`이면 `SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True`, `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`. 기본 `"0"`이면 셋 다 Django 기본값
  - `DJANGO_NUM_PROXIES` = 정수, 기본 `"0"` → `REST_FRAMEWORK["NUM_PROXIES"]`

- [ ] **Step 1: 실패하는 테스트 작성** — `backend/config/tests.py`에 `DeploySettingsTests` 추가. 헬퍼 `_settings(env: dict) -> dict`가 `subprocess.run([sys.executable, "-c", <코드>], cwd=BASE_DIR, env={**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings", **env})`로 `django.conf.settings`를 불러 아래 값을 JSON으로 출력·파싱한다(설정은 import 때 한 번 계산돼 같은 프로세스에서는 바꿀 수 없어서 하위 프로세스를 쓴다).

```python
def test_defaults_keep_dev_behavior(self):
    s = _settings({})
    assert s["DEBUG"] is True
    assert s["ALLOWED_HOSTS"] == ["localhost", "127.0.0.1"]
    assert s["CSRF_TRUSTED_ORIGINS"] == []
    assert s["SESSION_COOKIE_SECURE"] is False
    assert s["SECURE_PROXY_SSL_HEADER"] is None
    assert s["NUM_PROXIES"] == 0

def test_prod_env_sets_csrf_and_secure_cookies(self):
    s = _settings({"DJANGO_DEBUG": "0", "DJANGO_ALLOWED_HOSTS": "pago.dpdns.org, localhost",
                   "DJANGO_CSRF_TRUSTED_ORIGINS": "https://pago.dpdns.org",
                   "DJANGO_SECURE_COOKIES": "1", "DJANGO_NUM_PROXIES": "1"})
    assert s["DEBUG"] is False
    assert s["ALLOWED_HOSTS"] == ["pago.dpdns.org", "localhost"]
    assert s["CSRF_TRUSTED_ORIGINS"] == ["https://pago.dpdns.org"]
    assert s["SESSION_COOKIE_SECURE"] is True and s["CSRF_COOKIE_SECURE"] is True
    assert s["SECURE_PROXY_SSL_HEADER"] == ["HTTP_X_FORWARDED_PROTO", "https"]
    assert s["NUM_PROXIES"] == 1
```

- [ ] **Step 2: 실패 확인**

Run: `docker compose -f infra/docker-compose.yml --env-file .env --profile service exec backend python manage.py test config.tests.DeploySettingsTests`
Expected: `test_prod_env_sets_csrf_and_secure_cookies` FAIL(ALLOWED_HOSTS가 고정값)

- [ ] **Step 3: `settings.py` 구현** — `_csv(key: str, default: str) -> list[str]`(쉼표로 나눠 공백 제거, 빈 항목 버림)를 `env()` 아래에 두고 위 Interfaces의 다섯 값을 채운다. `NUM_PROXIES` 위 기존 주석의 "배포 때 … 바꿔야" 문장은 "운영(prod 덧씌우기)은 nginx가 실제 IP 하나만 넘겨 1을 넣는다"로 고친다.

- [ ] **Step 4: 통과 확인** — Step 2 명령, 이어서 전체 `python manage.py test`. Expected: 모두 PASS(기존 테스트 수 그대로 + 2)

- [ ] **Step 5: 커밋**

```bash
git add backend/config/settings.py backend/config/tests.py
git commit -m "feat(backend): 운영 배포 설정을 환경변수로 받도록 추가"
```

---

### Task 2: 프론트 운영 이미지(nginx)

**Files:**
- Create: `infra/frontend/Dockerfile`, `infra/frontend/nginx.conf`, `frontend/.dockerignore`

**Interfaces:**
- Consumes: Task 1의 `NUM_PROXIES=1`(nginx가 `X-Forwarded-For`를 한 값으로 덮어씀), `SECURE_PROXY_SSL_HEADER`(nginx가 `X-Forwarded-Proto`를 넘김)
- Produces: 이미지 `jmc-frontend:prod`, 컨테이너 포트 80. compose 네트워크에서 `backend:8000`으로 프록시

- [ ] **Step 1: `frontend/.dockerignore`** — `node_modules`, `dist`, `.vite`

- [ ] **Step 2: `infra/frontend/Dockerfile`** — 빌드 컨텍스트는 저장소 루트(`frontend/`와 `infra/frontend/nginx.conf`를 둘 다 읽는다). 1단계 `node:22-alpine`에서 `frontend/package*.json` 복사 → `npm ci` → 나머지 복사 → `npm run build`. 2단계 `nginx:1.27-alpine`에 `dist/` → `/usr/share/nginx/html`, `nginx.conf` → `/etc/nginx/conf.d/default.conf`.

- [ ] **Step 3: `infra/frontend/nginx.conf`** — 이 값들이 정해져 있다:

```nginx
# Cloudflare가 넣은 실제 접속 IP. 로컬에서 바로 붙으면(127.0.0.1:8090) 헤더가 없어 접속 주소를 쓴다
map $http_cf_connecting_ip $client_ip { default $http_cf_connecting_ip; "" $remote_addr; }
# 터널은 https로 받아 http로 넘긴다. 로컬 확인용 http 접속은 헤더가 없어 http로 둔다
map $http_x_forwarded_proto $fwd_proto { default $http_x_forwarded_proto; "" $scheme; }
map $http_upgrade $connection_upgrade { default upgrade; "" close; }
```

`server { listen 80; }` 안에: 공통 `proxy_set_header Host $host; X-Forwarded-For $client_ip; X-Forwarded-Proto $fwd_proto;`. `location /api`와 `location /ws/`는 `proxy_pass http://backend:8000;`, `/ws/`는 `proxy_http_version 1.1; Upgrade $http_upgrade; Connection $connection_upgrade; proxy_read_timeout 1h;`. `location /assets/`는 `expires 1y; add_header Cache-Control "public, immutable";`. `location /`는 `try_files $uri /index.html;`이고 `index.html`은 캐시하지 않는다(`add_header Cache-Control "no-cache"`). 각 비표준 값 위에 이유 주석 한 줄(`X-Forwarded-For`를 덮어쓰는 이유 = Review Focus 4).

- [ ] **Step 4: 빌드·문법 확인**

Run: `docker build -f infra/frontend/Dockerfile -t jmc-frontend:prod .` 이어서 `docker run --rm --add-host backend:127.0.0.1 jmc-frontend:prod nginx -t`
Expected: 빌드 성공, `syntax is ok` / `test is successful`

- [ ] **Step 5: SPA fallback 확인** — `docker run --rm -d -p 127.0.0.1:8091:80 --add-host backend:127.0.0.1 --name fe-test jmc-frontend:prod` 후 `curl -s -o /dev/null -w "%{http_code} %{content_type}" http://127.0.0.1:8091/portfolio`
Expected: `200 text/html`. 끝나면 `docker rm -f fe-test`

- [ ] **Step 6: 커밋**

```bash
git add frontend/.dockerignore infra/frontend
git commit -m "feat(infra): 빌드된 프론트를 nginx로 내보내는 운영 이미지 추가"
```

---

### Task 3: 운영 compose 덧씌우기와 터널 서비스

**Files:**
- Create: `infra/docker-compose.prod.yml`
- Modify: `infra/backend/Dockerfile`(`COPY backend /opt/project/backend` 한 줄 + 이유 주석), `.env.example`

**Interfaces:**
- Consumes: Task 1 환경변수, Task 2 이미지·포트 80
- Produces: 실행 명령 `docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file .env --profile service --profile realtime up -d --build`. 로컬 확인 주소 `http://localhost:8090`. `.env` 새 항목 `DEPLOY_HOST`(예: `pago.dpdns.org`), `CLOUDFLARE_TUNNEL_TOKEN`

- [ ] **Step 1: `infra/docker-compose.prod.yml` 작성** — 서비스별로:
  - `frontend`: `build: {context: .., dockerfile: infra/frontend/Dockerfile}`, `image: jmc-frontend:prod`, `command: !reset null`, `working_dir: !reset null`, `environment: !reset {}`, `volumes: !reset []`, `ports: !override ["127.0.0.1:8090:80"]`, healthcheck `wget -q -O /dev/null http://127.0.0.1/`, `restart: unless-stopped`
  - `backend`: `volumes: !override`로 `.env`(ro)·`./elasticsearch`(ro)만 남긴다(코드 마운트 제거). `environment`에 `DJANGO_DEBUG: "0"`, `DJANGO_ALLOWED_HOSTS: "${DEPLOY_HOST:?…},localhost,127.0.0.1"`(healthcheck는 `localhost`로 부르고 nginx는 Host를 원래 값으로 넘긴다), `DJANGO_CSRF_TRUSTED_ORIGINS: "https://${DEPLOY_HOST}"`, `DJANGO_SECURE_COOKIES: "1"`, `DJANGO_NUM_PROXIES: "1"`, `restart: unless-stopped`
  - `alerts-consumer`: `volumes: !override`로 `.env`만(코드는 이미지에서)
  - `redis`, `elasticsearch`: `restart: unless-stopped`
  - `tunnel`(새): `image: cloudflare/cloudflared:<Step 2에서 정한 버전>`, `profiles: [service]`, `command: tunnel --no-autoupdate run`, `environment: TUNNEL_TOKEN: ${CLOUDFLARE_TUNNEL_TOKEN:?…}`, `depends_on: frontend (service_started)`, `restart: unless-stopped`. 포트를 열지 않는다
  - 파일 맨 위 주석: 실행 명령, 개발 파일 위에 덧씌운다는 것, 바깥 입구는 tunnel 하나

- [ ] **Step 2: cloudflared 버전 고정** — `docker run --rm cloudflare/cloudflared:latest --version`으로 나온 버전을 태그로 쓴다(이미지는 Cloudflare 공식 Docker Hub 이미지)

- [ ] **Step 3: `.env.example`** — Django 절 아래에 `# ===== 배포(이 PC를 서버로, README '배포') =====`, `DEPLOY_HOST=`(설명: 공개 주소, 예 pago.dpdns.org), `CLOUDFLARE_TUNNEL_TOKEN=`(설명: Cloudflare 대시보드 Networks → Tunnels에서 만든 터널의 토큰, 사람마다 다름)

- [ ] **Step 4: 설정 합치기 확인**

Run: `docker compose -f infra/docker-compose.yml -f infra/docker-compose.prod.yml --env-file .env --profile service config --services` 와 같은 명령의 `config`에서 frontend 부분
Expected: 서비스 목록에 `tunnel` 포함, frontend에 `volumes`·`command` 없음, ports `127.0.0.1:8090`

- [ ] **Step 5: 터널 없이 띄우기** — `.env`에 `DEPLOY_HOST=pago.dpdns.org` 추가, 토큰은 아직 없으니 `tunnel`만 빼고 `up -d --build backend frontend` 
Run: `curl -s http://localhost:8090/api/health` → `{"status": "ok", ...}`, `curl -s -o /dev/null -w "%{http_code}" http://localhost:8090/stocks/005930` → `200`

- [ ] **Step 6: CSRF·Host 확인(Review Focus 1)**
  - `curl -s -o /dev/null -w "%{http_code}" -H "Host: evil.example" http://localhost:8090/api/health` → `400`
  - `/api/csrf`로 쿠키를 받은 뒤 `X-CSRFToken`과 `Origin: https://pago.dpdns.org`, `Host: pago.dpdns.org`, `X-Forwarded-Proto: https`로 `POST /api/auth/login`(틀린 비밀번호) → `400`/`401`(403이 아니면 CSRF 통과). 같은 요청을 `Origin: https://evil.example`로 → `403`

- [ ] **Step 7: 개발용이 그대로인지 확인** — 덧씌우기 없이 `docker compose -f infra/docker-compose.yml --env-file .env --profile service up -d` 후 `http://localhost:5173` 200, `http://localhost:8001/api/health` 200. 확인 뒤 운영 쪽으로 다시 올린다

- [ ] **Step 8: 커밋**

```bash
git add infra/docker-compose.prod.yml infra/backend/Dockerfile .env.example
git commit -m "feat(infra): 운영 compose 덧씌우기와 Cloudflare 터널 서비스 추가"
```

---

### Task 4: 터널 연결과 바깥 확인 (사람 단계 포함)

**Files:** 없음(설정은 Cloudflare 대시보드와 `.env`)

**Interfaces:**
- Consumes: Task 3의 `tunnel` 서비스, `CLOUDFLARE_TUNNEL_TOKEN`, compose 네트워크 안 주소 `http://frontend:80`

- [ ] **Step 1: Cloudflare 존 활성 확인** — 대시보드에서 `pago.dpdns.org`가 Active인지. 아니면 "Check nameservers now"

- [ ] **Step 2: 터널 생성(브라우저)** — Cloudflare 대시보드 Networks → Tunnels → Create tunnel → Cloudflared, 이름 `pago-local`. 설치 안내 화면의 토큰(명령 안 `--token` 뒤 값)을 사용자가 `.env`의 `CLOUDFLARE_TUNNEL_TOKEN`에 넣는다(Claude는 토큰을 화면에 옮겨 적지 않는다)

- [ ] **Step 3: Public hostname 연결** — 같은 터널의 Published application routes(또는 Public Hostname)에 hostname `pago.dpdns.org`(서브도메인 비움), Service `HTTP`, URL `frontend:80`. 저장하면 Cloudflare가 DNS CNAME을 자동으로 만든다

- [ ] **Step 4: 터널 올리기**

Run: 운영 실행 명령(Task 3 Interfaces) 후 `docker compose … logs tunnel --tail 20`
Expected: `Registered tunnel connection` 4줄 근처. `curl -s https://pago.dpdns.org/api/health` → `{"status": "ok"…}`

- [ ] **Step 5: 휴대폰 LTE 확인(사람)** — `https://pago.dpdns.org`에서 가입 → 로그인 → 포트폴리오에 종목 추가·삭제 → 새로고침해도 유지. PC 브라우저 개발자도구 Network에서 `wss://pago.dpdns.org/ws/alerts/`가 101로 붙어 있는지

- [ ] **Step 6: 재부팅 확인(사람)** — Docker Desktop 설정 "Start Docker Desktop when you sign in to your computer" 켬. PC 재부팅 → 로그인 → 3분 안에 `https://pago.dpdns.org` 열림

- [ ] **Step 7: 카드 진행 메모** — 결과 한 줄을 JMC-80 진행 메모에 남긴다

---

### Task 5: 문서

**Files:**
- Modify: `README.md`('환경 준비' 아래 새 절 `## 배포(이 PC를 서버로)`), `docs/spec.md` 2.1(표 아래 운영 덧씌우기 한 항목)·4.1(인증 항목에 "운영은 nginx가 같은 출처를 만든다" 한 문장)

- [ ] **Step 1: README 절** — 담을 것: 실행 명령, 로컬 확인 주소 `http://localhost:8090`, `.env`의 `DEPLOY_HOST`·`CLOUDFLARE_TUNNEL_TOKEN`, 터널 만드는 순서(Task 4 Step 2~3), 도메인 출처(DigitalPlat `pago.dpdns.org`, 만료 2027-12-11, 네임서버 Cloudflare), PC 전원 설정(절전 안 함, 덮개 닫아도 동작, Docker Desktop 로그인 시 시작, Windows 로그인 필요), 공개하지 않는 것(Airflow·Kibana·ES·Flink), 내리는 명령

- [ ] **Step 2: 명세서 2.1·4.1** — 위 두 문장. 2.1 표의 frontend 칸 "Vite 개발 서버 또는 nginx 정적 파일"은 그대로 맞으니 두고, 항목 목록에 `infra/docker-compose.prod.yml`(frontend를 nginx 정적 이미지로, backend 운영 환경변수, `tunnel`)을 더한다

- [ ] **Step 3: 커밋**

```bash
git add README.md docs/spec.md
git commit -m "docs: 이 PC를 서버로 한 배포 절차를 README와 명세서에 반영"
```
