from unittest import mock

from django.test import TestCase


class HealthTests(TestCase):
    def test_health_reports_db_and_redis(self):
        with mock.patch("config.api._redis_ok", return_value=True):
            r = self.client.get("/api/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok", "db": True, "redis": True}

    def test_health_is_503_when_redis_down(self):
        with mock.patch("config.api._redis_ok", return_value=False):
            r = self.client.get("/api/health")
        assert r.status_code == 503
        assert r.json()["redis"] is False


class ApiErrorFormatTests(TestCase):
    def test_unknown_api_path_is_json_detail(self):
        r = self.client.post("/api/nope", {})
        assert r.status_code == 404
        assert set(r.json()) == {"detail"}

    def test_csrf_endpoint_sets_cookie(self):
        r = self.client.get("/api/csrf")
        assert r.status_code == 204
        assert "csrftoken" in r.cookies

    def test_validation_error_keeps_fields_under_detail(self):
        from rest_framework.exceptions import ValidationError

        from config.api import exception_handler
        r = exception_handler(ValidationError({"email": ["필수"]}), {})
        assert r.data == {"detail": "입력값을 확인해 주세요.", "fields": {"email": ["필수"]}}


class ListValidationErrorTests(TestCase):
    def test_list_validation_error_uses_first_message(self):
        from rest_framework.exceptions import ValidationError

        from config.api import exception_handler
        assert exception_handler(ValidationError("메시지"), {}).data == {"detail": "메시지"}


_SETTINGS_PROBE = """
import json, django
django.setup()
from django.conf import settings as s
print(json.dumps({"DEBUG": s.DEBUG, "ALLOWED_HOSTS": s.ALLOWED_HOSTS, "CSRF_TRUSTED_ORIGINS": s.CSRF_TRUSTED_ORIGINS,
                  "SESSION_COOKIE_SECURE": s.SESSION_COOKIE_SECURE, "CSRF_COOKIE_SECURE": s.CSRF_COOKIE_SECURE,
                  "SECURE_PROXY_SSL_HEADER": s.SECURE_PROXY_SSL_HEADER, "NUM_PROXIES": s.REST_FRAMEWORK["NUM_PROXIES"]}))
"""


def _settings(extra_env: dict) -> dict:
    # 설정은 import 때 한 번 계산돼 같은 프로세스에서는 환경변수를 바꿔도 다시 읽지 않는다. 하위 프로세스로 새로 불러온다
    import json
    import os
    import subprocess
    import sys

    from django.conf import settings
    keys = ("DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS", "DJANGO_CSRF_TRUSTED_ORIGINS", "DJANGO_SECURE_COOKIES", "DJANGO_NUM_PROXIES")
    env = {k: v for k, v in os.environ.items() if k not in keys}
    env.update({"DJANGO_SETTINGS_MODULE": "config.settings", **extra_env})
    out = subprocess.run([sys.executable, "-c", _SETTINGS_PROBE], cwd=settings.BASE_DIR, env=env,
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


class DeploySettingsTests(TestCase):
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
