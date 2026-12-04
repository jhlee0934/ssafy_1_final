from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings


class UserManagerTests(TestCase):
    def test_create_superuser_with_email_login(self):
        u = get_user_model().objects.create_superuser("A@Example.com", "pw-1234")
        assert u.email == "a@example.com"  # 대소문자만 다른 중복 가입을 막으려고 소문자로 저장한다
        assert u.is_staff and u.is_superuser
        assert u.check_password("pw-1234")

    def test_create_user_requires_email(self):
        with self.assertRaises(ValueError):
            get_user_model().objects.create_user("", "pw-1234")


# 로그인 스로틀 횟수가 dev Redis에 쌓여 테스트를 연달아 돌리면 429가 나지 않게 로컬 캐시를 쓴다
LOCAL_CACHE = override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})


@LOCAL_CACHE
class AuthApiTests(TestCase):
    def setUp(self):
        cache.clear()

    PW = "Qx7!market-vol"

    def post(self, path, data=None):
        return self.client.post(path, data or {}, content_type="application/json")

    def signup(self, email="a@example.com", **extra):
        body = {"email": email, "password": self.PW, "nickname": "지환", "risk_profile": "neutral", **extra}
        return self.post("/api/auth/signup", body)

    def test_signup_creates_user_and_logs_in(self):
        r = self.signup()
        assert r.status_code == 201, r.content
        assert set(r.json()) == {"email", "nickname", "risk_profile"}
        assert self.client.get("/api/auth/me").status_code == 200
        assert len(get_user_model().objects.get().user_key) == 32

    def test_signup_duplicate_email_case_insensitive(self):
        self.signup("A@Example.com")
        self.client.logout()
        r = self.signup("a@example.com")
        assert r.status_code == 400
        assert "email" in r.json()["fields"]

    def test_signup_rejects_weak_password(self):
        r = self.signup(password="1234")
        assert r.status_code == 400
        assert "password" in r.json()["fields"]

    def test_signup_rejects_unknown_profile(self):
        r = self.signup(risk_profile="yolo")
        assert r.status_code == 400
        assert "risk_profile" in r.json()["fields"]

    def test_login_wrong_password_is_generic_detail(self):
        self.signup()
        self.client.logout()
        r = self.post("/api/auth/login", {"email": "a@example.com", "password": "wrong-pass-1"})
        assert r.status_code == 400
        assert r.json() == {"detail": "이메일 또는 비밀번호가 맞지 않습니다."}

    def test_login_then_me(self):
        self.signup()
        self.client.logout()
        r = self.post("/api/auth/login", {"email": "A@example.com", "password": self.PW})
        assert r.status_code == 200, r.content
        assert self.client.get("/api/auth/me").json()["email"] == "a@example.com"

    def test_logout_then_me_is_403(self):
        self.signup()
        assert self.post("/api/auth/logout").status_code == 204
        assert self.client.get("/api/auth/me").status_code == 403

    def test_patch_profile_and_nickname(self):
        self.signup()
        r = self.client.patch("/api/auth/me", {"nickname": "새이름", "risk_profile": "stable"},
                              content_type="application/json")
        assert r.status_code == 200
        assert r.json()["nickname"] == "새이름" and r.json()["risk_profile"] == "stable"

    def test_patch_password_requires_current_and_keeps_session(self):
        self.signup()
        new = "Zr9!another-pass"
        r = self.client.patch("/api/auth/me", {"password": new}, content_type="application/json")
        assert r.status_code == 400 and "current_password" in r.json()["fields"]
        r = self.client.patch("/api/auth/me", {"password": new, "current_password": self.PW},
                              content_type="application/json")
        assert r.status_code == 200
        assert self.client.get("/api/auth/me").status_code == 200
        assert get_user_model().objects.get().check_password(new)

    def test_delete_requires_current_password(self):
        self.signup()
        r = self.client.delete("/api/auth/me", {"current_password": "wrong-pass-1"}, content_type="application/json")
        assert r.status_code == 400 and get_user_model().objects.exists()
        r = self.client.delete("/api/auth/me", {"current_password": self.PW}, content_type="application/json")
        assert r.status_code == 204 and not get_user_model().objects.exists()
        assert self.client.get("/api/auth/me").status_code == 403

    def test_user_key_is_hmac_of_email(self):
        from accounts.models import make_user_key
        assert make_user_key("A@x.com") == make_user_key("a@x.com")
        assert len(make_user_key("a@x.com")) == 32


@LOCAL_CACHE
class AuthSafetyTests(TestCase):
    def setUp(self):
        cache.clear()
        get_user_model().objects.create_user(email="a@example.com", password="Qx7!market-vol")

    def test_login_without_csrf_token_is_rejected(self):
        c = Client(enforce_csrf_checks=True)
        r = c.post("/api/auth/login", {"email": "a@example.com", "password": "Qx7!market-vol"}, content_type="application/json")
        assert r.status_code == 403

    def test_login_with_csrf_token_works(self):
        c = Client(enforce_csrf_checks=True)
        c.get("/api/csrf")
        token = c.cookies["csrftoken"].value
        r = c.post("/api/auth/login", {"email": "a@example.com", "password": "Qx7!market-vol"},
                   content_type="application/json", HTTP_X_CSRFTOKEN=token)
        assert r.status_code == 200

    def test_signup_without_csrf_token_is_rejected(self):
        c = Client(enforce_csrf_checks=True)
        r = c.post("/api/auth/signup", {"email": "b@example.com", "password": "Qx7!market-vol"}, content_type="application/json")
        assert r.status_code == 403

    def test_logout_when_session_expired_is_ok(self):
        assert self.client.post("/api/auth/logout").status_code == 204

    def test_login_is_throttled(self):
        codes = [self.client.post("/api/auth/login", {"email": "a@example.com", "password": "wrong"},
                                  content_type="application/json").status_code for _ in range(11)]
        assert codes[:10] == [400] * 10 and codes[10] == 429

    def _wrong_logins(self, n, **headers):
        return [self.client.post("/api/auth/login", {"email": "a@example.com", "password": "wrong"},
                                 content_type="application/json", **headers).status_code for _ in range(n)]

    def test_login_is_throttled_for_logged_in_attacker(self):
        get_user_model().objects.create_user(email="evil@example.com", password="Qx7!market-vol")
        self.client.post("/api/auth/login", {"email": "evil@example.com", "password": "Qx7!market-vol"},
                         content_type="application/json")
        assert self._wrong_logins(10)[-1] == 429

    def test_spoofed_forwarded_for_does_not_reset_throttle(self):
        codes = [self._wrong_logins(1, HTTP_X_FORWARDED_FOR=f"10.0.0.{i}")[0] for i in range(11)]
        assert codes[10] == 429

    def test_inactive_user_cannot_login(self):
        get_user_model().objects.filter(email="a@example.com").update(is_active=False)
        r = self.client.post("/api/auth/login", {"email": "a@example.com", "password": "Qx7!market-vol"},
                             content_type="application/json")
        assert r.status_code == 400 and r.json()["detail"] == "이메일 또는 비밀번호가 맞지 않습니다."

    def test_non_object_body_is_400_not_500(self):
        for body in (["a@example.com"], "text", 1):
            r = self.client.post("/api/auth/login", body, content_type="application/json")
            assert r.status_code == 400, body
        self.client.force_login(get_user_model().objects.get())
        r = self.client.delete("/api/auth/me", ["x"], content_type="application/json")
        assert r.status_code == 400 and "current_password" in r.json()["fields"]

    def test_concurrent_duplicate_signup_is_400(self):
        # 다른 요청이 validate_email 검사를 통과한 뒤 같은 이메일을 먼저 저장한 경우
        from unittest import mock

        from accounts.serializers import SignupSerializer
        with mock.patch.object(SignupSerializer, "validate_email", lambda self, v: v):
            r = self.client.post("/api/auth/signup", {"email": "a@example.com", "password": "Qx7!market-vol"},
                                 content_type="application/json")
        assert r.status_code == 400 and r.json()["fields"] == {"email": ["이미 가입한 이메일입니다."]}

    def test_signup_is_throttled(self):
        codes = [self.client.post("/api/auth/signup", {"email": "a@example.com", "password": "Qx7!market-vol"},
                                  content_type="application/json").status_code for _ in range(11)]
        assert codes[:10] == [400] * 10 and codes[10] == 429


class UserKeyTests(TestCase):
    def test_plain_create_fills_user_key(self):
        from accounts.models import make_user_key
        User = get_user_model()
        a = User.objects.create(email="x@example.com")
        User.objects.create(email="y@example.com")
        assert a.user_key == make_user_key("x@example.com")
