from django.contrib.auth import get_user_model
from django.test import TestCase


class UserManagerTests(TestCase):
    def test_create_superuser_with_email_login(self):
        u = get_user_model().objects.create_superuser("A@Example.com", "pw-1234")
        assert u.email == "A@example.com"  # 도메인만 소문자로 바꾼다(Django normalize_email)
        assert u.is_staff and u.is_superuser
        assert u.check_password("pw-1234")

    def test_create_user_requires_email(self):
        with self.assertRaises(ValueError):
            get_user_model().objects.create_user("", "pw-1234")
