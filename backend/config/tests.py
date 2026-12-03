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
