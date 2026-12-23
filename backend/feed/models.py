"""활동 로그(명세서 4.3 POST /events). 피드의 누른 횟수를 여기서 센다. 같은 활동은 user.event로도 나간다."""
from django.conf import settings
from django.db import models


class UserEvent(models.Model):
    EVENTS = [("open_news", "뉴스 원문 열기"), ("open_disclosure", "공시 원문 열기")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    event = models.CharField(max_length=20, choices=EVENTS)
    market = models.CharField(max_length=2)
    symbol = models.CharField(max_length=20)
    doc_id = models.CharField(max_length=64, null=True, blank=True)
    ts = models.DateTimeField(auto_now_add=True)

    class Meta:
        # 피드가 사용자별 최근 30일을 센다
        indexes = [models.Index(fields=["user", "ts"])]
