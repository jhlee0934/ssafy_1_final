import hashlib
import hmac

from django.conf import settings
from django.db import migrations, models


def fill_user_key(apps, schema_editor):
    # 이 마이그레이션 전에 만든 사용자(superuser 등)에게도 가명 ID를 준다.
    # 계산식은 accounts.models.make_user_key를 복사해 둔다. 나중에 그 함수가 바뀌어도 이 마이그레이션은 그대로 돈다
    User = apps.get_model("accounts", "User")
    for u in User.objects.filter(user_key__isnull=True):
        u.user_key = hmac.new(settings.SECRET_KEY.encode(), u.email.lower().encode(), hashlib.sha256).hexdigest()[:32]
        u.save(update_fields=["user_key"])


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="nickname",
            field=models.CharField(blank=True, max_length=30),
        ),
        migrations.AddField(
            model_name="user",
            name="risk_profile",
            field=models.CharField(
                choices=[("stable", "안정형"), ("neutral", "중립형"), ("aggressive", "공격형")],
                default="neutral", max_length=10,
            ),
        ),
        # 기존 행이 있으면 바로 NOT NULL·UNIQUE로 더할 수 없어 세 단계로 나눈다
        migrations.AddField(
            model_name="user",
            name="user_key",
            field=models.CharField(editable=False, max_length=32, null=True),
        ),
        migrations.RunPython(fill_user_key, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user",
            name="user_key",
            field=models.CharField(editable=False, max_length=32, unique=True),
        ),
    ]
