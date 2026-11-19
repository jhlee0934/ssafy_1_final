from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


class UserManager(DjangoUserManager):
    # username을 없앴으므로 email로 만든다
    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("email은 필수입니다")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """로그인 ID는 email(명세서 4.2). 로그인 필드는 첫 마이그레이션 뒤에 바꾸기 어려워 지금 정한다.
    nickname, risk_profile, user_key는 가입 기능을 만드는 단계에서 더한다."""

    username = None
    email = models.EmailField(unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()
