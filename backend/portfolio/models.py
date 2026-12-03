"""사용자 보유 자산(명세서 4.2). Django만 쓴다."""
from django.conf import settings
from django.db import models
from django.db.models import Q


class Portfolio(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="portfolio")
    updated_at = models.DateTimeField(auto_now=True)


class Holding(models.Model):
    portfolio = models.ForeignKey(Portfolio, on_delete=models.CASCADE, related_name="holdings")
    # 배치 표는 Spark가 지우지 않고 active로 남긴다(market.models). 사용자 행이 가리키는 종목이 사라지지 않게 막는다
    instrument = models.ForeignKey("market.Instrument", on_delete=models.PROTECT, null=True)
    cash_currency = models.CharField(max_length=3, null=True)  # KRW / USD, 현금 행만
    quantity = models.FloatField()  # 현금이면 금액
    avg_price = models.FloatField(null=True)
    stop_price = models.FloatField(null=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(instrument__isnull=False, cash_currency__isnull=True)
                | Q(instrument__isnull=True, cash_currency__isnull=False),
                name="holding_stock_xor_cash",
            ),
            models.UniqueConstraint(fields=["portfolio", "instrument"], condition=Q(instrument__isnull=False),
                                    name="uq_holding_instrument"),
            models.UniqueConstraint(fields=["portfolio", "cash_currency"], condition=Q(cash_currency__isnull=False),
                                    name="uq_holding_cash"),
        ]


class PortfolioSnapshot(models.Model):
    portfolio = models.ForeignKey(Portfolio, on_delete=models.CASCADE, related_name="snapshots")
    taken_at = models.DateTimeField(auto_now_add=True)
    items = models.JSONField()  # 저장한 보유 목록 그대로(PUT /portfolio의 holdings)
    from_proposal = models.BooleanField(default=False)
