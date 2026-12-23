"""사용자 보유 자산(명세서 4.2). Django만 쓴다."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from rest_framework.exceptions import NotFound, ValidationError

DEFAULT_NAME = "기본 포트폴리오"


class Portfolio(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="portfolios")
    name = models.CharField(max_length=30, default=DEFAULT_NAME)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="uq_portfolio_user_name")]


def pick_portfolio(user, raw) -> Portfolio | None:
    """?portfolio=<id>로 고른 사용자 포트폴리오. 빼면 가장 먼저 만든 것(없으면 None)이라 id 없는 예전 호출도 그대로 돈다."""
    mine = Portfolio.objects.filter(user=user)
    if raw in (None, ""):
        return mine.first()
    if not str(raw).isdigit():
        raise ValidationError({"portfolio": ["포트폴리오 id는 숫자입니다."]})
    # 남의 포트폴리오도 없는 것과 같이 404로 답해 id가 있는지조차 알리지 않는다
    p = mine.filter(pk=int(raw)).first()
    if p is None:
        raise NotFound("포트폴리오가 없습니다.")
    return p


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
