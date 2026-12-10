"""사용자별 알림(명세서 4.2, 4.5). Django만 쓴다."""
from django.conf import settings
from django.db import models


class Alert(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alerts")
    type = models.CharField(max_length=12)  # surge / stoploss / disclosure / checkup / urgent / sentiment
    # 급변·공시는 같은 alert_id가 여러 사용자에게 간다. 한 사용자 안에서만 유일하다
    alert_id = models.CharField(max_length=200)
    # 종목 행은 Spark가 지우지 않고 active=false로만 두므로(batch_instrument) 참조가 끊길 일이 없다
    instrument = models.ForeignKey("market.Instrument", on_delete=models.PROTECT, null=True)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "alert_id"], name="uq_alert_user_alert_id")]
        # GET /alerts가 사용자별 최근 50건을 읽는다
        indexes = [models.Index(fields=["user", "-created_at"], name="ix_alert_user_created")]
