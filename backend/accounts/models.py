import hashlib
import hmac

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


def make_user_key(email: str) -> str:
    # 명세서 4.2: Kafka·ES에는 이메일 대신 이 가명 ID만 싣는다. 가입 때 한 번 계산해 저장하므로
    # 나중에 SECRET_KEY가 바뀌어도 기존 사용자의 키는 그대로다
    return hmac.new(settings.SECRET_KEY.encode(), email.lower().encode(), hashlib.sha256).hexdigest()[:32]


class UserManager(DjangoUserManager):
    # username을 없앴으므로 email로 만든다
    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("email은 필수입니다")
        # 대소문자만 다른 이메일로 두 번 가입하지 못하게 소문자로 저장한다
        email = self.normalize_email(email).lower()
        user = self.model(email=email, user_key=make_user_key(email), **extra_fields)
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
    """로그인 ID는 email(명세서 4.2)."""

    class RiskProfile(models.TextChoices):
        # 명세서 3.6: 목표 변동성 8% / 14% / 22%
        STABLE = "stable", "안정형"
        NEUTRAL = "neutral", "중립형"
        AGGRESSIVE = "aggressive", "공격형"

    username = None
    email = models.EmailField(unique=True)
    nickname = models.CharField(max_length=30, blank=True)
    risk_profile = models.CharField(max_length=10, choices=RiskProfile.choices, default=RiskProfile.NEUTRAL)
    user_key = models.CharField(max_length=32, unique=True, editable=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def save(self, *args, **kwargs):
        # 매니저를 거치지 않는 User.objects.create()도 빈 user_key로 unique 제약에 걸리지 않게 여기서 채운다
        if not self.user_key:
            self.user_key = make_user_key(self.email)
        super().save(*args, **kwargs)
