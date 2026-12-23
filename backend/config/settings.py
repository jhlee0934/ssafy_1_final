"""Django 설정. 비밀값과 DB 접속 정보는 루트 .env(명세서 1장)에서 읽는다."""
import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT = BASE_DIR.parent


def _load_env() -> dict[str, str]:
    # pipelines/collect/common.py의 load_env()와 같은 방식. 의존성을 늘리지 않으려고 직접 파싱한다
    path = ROOT / ".env"
    if not path.exists():
        return {}
    env = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env


_FILE_ENV = _load_env()


def env(key: str, default: str = "") -> str:
    # 환경변수가 .env보다 먼저다. 호스트에서 POSTGRES_HOST=127.0.0.1로 덮어쓰기 위해서다
    # (localhost는 Windows에서 ::1을 먼저 시도하는데 Compose가 5432를 127.0.0.1에만 열어 접속이 오래 멈춘다)
    return os.environ.get(key) or _FILE_ENV.get(key) or default


def _csv(key: str, default: str = "") -> list[str]:
    return [v.strip() for v in env(key, default).split(",") if v.strip()]


# user_key(명세서 4.2)가 이 키의 HMAC이라, 저장소에 공개된 기본값으로 돌면 이메일만 알아도 가명 ID를 계산할 수 있다.
# 그래서 기본값을 두지 않고 .env에 없으면 뜨지 않게 한다
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured(".env에 DJANGO_SECRET_KEY를 넣어 주세요(README '환경 준비')")
DEBUG = env("DJANGO_DEBUG", "1") == "1"
# 운영 값은 infra/docker-compose.prod.yml이 넣는다. 비어 있으면 개발용(localhost) 그대로다
ALLOWED_HOSTS = _csv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = _csv("DJANGO_CSRF_TRUSTED_ORIGINS")
if env("DJANGO_SECURE_COOKIES", "0") == "1":
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    # 터널이 https를 받아 nginx·daphne에는 http로 넘긴다. nginx가 넘긴 원래 프로토콜을 믿어야 CSRF Origin 검사가 https로 맞는다
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    # runserver도 daphne(ASGI)로 돌게 맨 앞에 둔다
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "channels",
    "accounts",
    "market",
    "risk",
    "feed",
    "portfolio",
    "simulation",
    "alerts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB"),
        "USER": env("POSTGRES_USER"),
        "PASSWORD": env("POSTGRES_PASSWORD"),
        "HOST": env("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env("POSTGRES_PORT", "5432"),
        # DB가 응답하지 않을 때 헬스체크와 요청이 무한정 붙잡히지 않게 한다(libpq 최소 2초)
        "OPTIONS": {"connect_timeout": 3},
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        # compose 안에서는 redis://redis:6379/0을 넣는다. 호스트에서 돌 때는 Compose가 연 127.0.0.1 포트로 붙는다
        "LOCATION": env("REDIS_URL", "redis://127.0.0.1:6379/0"),
        # 기본값은 타임아웃이 없어 Redis가 응답하지 않으면 요청이 끝없이 붙잡힌다(일시정지로 재면 헬스체크 60초+ → 2초)
        "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 2},
    }
}
# manage.py test가 서비스와 같은 Redis를 쓰면 테스트 DB의 기준일(2020년)이 서비스 캐시에 남아 evaluate가 500을 내고,
# 테스트의 cache.clear()가 서비스 캐시를 비운다. 테스트는 프로세스 안 캐시만 쓴다
# 명세서 4.5: 알림 WebSocket의 채널 레이어. 캐시와 같은 Redis를 쓴다
CHANNEL_LAYERS = {"default": {"BACKEND": "channels_redis.core.RedisChannelLayer",
                              "CONFIG": {"hosts": [env("REDIS_URL", "redis://127.0.0.1:6379/0")]}}}
if sys.argv[1:2] == ["test"]:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

# compose 안에서는 kafka:9092를 넣는다. 호스트에서는 Compose가 연 127.0.0.1:9094(명세서 2.1)
KAFKA_BOOTSTRAP = env("KAFKA_BOOTSTRAP", "127.0.0.1:9094")

# compose 안에서는 http://elasticsearch:9200을 넣는다. 호스트에서 돌 때는 Compose가 연 127.0.0.1 포트로 붙는다
ELASTICSEARCH_URL = env("ELASTICSEARCH_URL", "http://127.0.0.1:9200")

# 파이프라인 단계별 건수(market/pipeline_status.py)가 HDFS /lake를 WebHDFS로 센다. compose 안에서는 namenode:9870
WEBHDFS_URL = env("WEBHDFS_URL", "http://127.0.0.1:9870")

# 종목 뉴스 요약(feed/summary.py). 키나 모델이 비면 요약을 끈다. 모델은 코드에 박지 않고 .env에서 고른다
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", "")
# 뉴스 요약·브리핑·종목 해설·포트폴리오 진단이 함께 센다(2026-12-22 사용자 결정, 200은 매시 요약만으로도 빠듯했다)
NEWS_SUMMARY_DAILY_LIMIT = int(env("NEWS_SUMMARY_DAILY_LIMIT", "1000"))

REST_FRAMEWORK = {
    # 명세서 4.1: 인증은 Django 세션 쿠키와 CSRF 토큰
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "config.api.exception_handler",
    # 비밀번호 추측을 늦춘다. IP마다 셈하고 횟수는 CACHES(Redis)에 둔다
    "DEFAULT_THROTTLE_RATES": {"login": "10/min", "signup": "10/min", "evaluate": "300/min", "curation": "10/min",
                               # 뉴스 요약: 캐시된 종목은 공짜지만 새 종목마다 Claude를 부른다(사용자마다 센다)
                               "news_summary": "60/hour",
                               # 종목 해설·포트폴리오 진단도 새로 만들 때만 Claude를 부른다(사용자마다 센다)
                               "commentary": "60/hour", "diagnosis": "30/hour",
                               # 성과 요약은 기간 네 가지 × 벤치마크 둘마다 따로 만든다
                               "performance_summary": "60/hour"},
    # 0이면 X-Forwarded-For를 무시하고 접속 주소(REMOTE_ADDR)로 센다. 꾸민 헤더로 횟수를 피하지 못하게 한다.
    # 운영(prod 덧씌우기)은 nginx가 실제 접속 IP 하나만 넘겨 1을 넣는다. 그래야 사용자마다 따로 센다
    "NUM_PROXIES": int(env("DJANGO_NUM_PROXIES", "0")),
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ko-kr"
# 저장은 UTC, 화면에서만 KST로 바꾼다(명세서 1장)
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
# 종목 로고(market/logos.py). 폴더가 없으면 모두 404이고 화면은 자리만 비운다
LOGO_DIR = ROOT / "data" / "serve" / "logos"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
