from functools import reduce
from operator import or_

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from market.models import Instrument
from portfolio.csv_import import MAX_BYTES, CsvFileError, parse
from portfolio.models import Holding, Portfolio, PortfolioSnapshot
from portfolio.serializers import PortfolioSaveSerializer
from risk.base import base_allocation
from risk.data import Unavailable
from risk.views import evaluate_holdings


def _row(h: Holding) -> dict:
    if h.cash_currency:
        return {"cash_currency": h.cash_currency, "quantity": h.quantity}
    i = h.instrument
    # DART 법인명 원문은 뒤에 공백이 붙어 온다(JMC-46 리뷰)
    return {"market": i.market, "symbol": i.symbol, "name": (i.name or "").strip() or None, "currency": i.currency,
            "is_etf": i.is_etf, "asset_class": i.asset_class, "quantity": h.quantity, "avg_price": h.avg_price,
            "stop_price": h.stop_price}


def _evaluation(rows: list[dict], user) -> dict | None:
    if not rows:
        return None
    holdings = [{k: r[k] for k in ("cash_currency", "quantity")} if "cash_currency" in r
                else {k: r[k] for k in ("market", "symbol", "quantity")} for r in rows]
    # 배치 결과가 아직 없거나 저장해 둔 종목의 시세가 끊겨도 보유 목록은 보여 준다. 화면이 evaluate를 다시 불러 행 오류를 띄운다
    try:
        return evaluate_holdings(holdings, user.risk_profile, base_allocation(user, user.risk_profile))
    except (Unavailable, ValidationError):
        return None


def _response(user, portfolio: Portfolio | None) -> Response:
    rows = [_row(h) for h in portfolio.holdings.select_related("instrument")] if portfolio else []
    return Response({"updated_at": portfolio.updated_at if portfolio else None, "holdings": rows,
                     "evaluation": _evaluation(rows, user)})


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def portfolio(request):
    if request.method == "GET":
        return _response(request.user, Portfolio.objects.filter(user=request.user).first())

    s = PortfolioSaveSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    rows = s.validated_data["holdings"]
    stock_rows = [r for r in rows if "cash_currency" not in r]
    found = {}
    if stock_rows:
        q = reduce(or_, (Q(market=r["market"], symbol=r["symbol"]) for r in stock_rows))
        found = {(i.market, i.symbol): i for i in Instrument.objects.filter(q)}
    errors = [{} if "cash_currency" in r or (r["market"], r["symbol"]) in found else {"symbol": ["없는 종목입니다."]}
              for r in rows]
    if any(errors):
        raise ValidationError({"holdings": errors})

    with transaction.atomic():
        # 두 탭이 동시에 저장하면 get_or_create와 지우고 다시 넣기가 엇갈려 유일 제약 500이 난다. 사용자 행을 잠가 차례로 저장한다
        user = get_user_model().objects.select_for_update().filter(pk=request.user.pk).first()
        p, _ = Portfolio.objects.get_or_create(user=request.user)
        p.holdings.all().delete()
        Holding.objects.bulk_create(
            Holding(portfolio=p, cash_currency=r["cash_currency"], quantity=r["quantity"]) if "cash_currency" in r
            else Holding(portfolio=p, instrument=found[(r["market"], r["symbol"])], quantity=r["quantity"],
                         avg_price=r.get("avg_price"), stop_price=r.get("stop_price"))
            for r in rows
        )
        PortfolioSnapshot.objects.create(portfolio=p, items=rows, from_proposal=s.validated_data["from_proposal"])
        if s.validated_data["from_proposal"]:
            # 설계 4.8: '반영했어요'로 저장한 날부터 점검 주기를 다시 센다
            user.check_base_date = timezone.localdate()
            user.save(update_fields=["check_base_date"])
        # auto_now는 save()에서만 갱신된다. 보유 행만 바꾼 저장도 저장 시각을 남긴다
        p.save(update_fields=["updated_at"])
    # 명세서 4.3의 rule.stoploss 발행은 Kafka가 생기는 5단계에 붙인다
    return _response(request.user, p)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def import_csv(request):
    f = request.FILES.get("file")
    if f is None:
        raise ValidationError({"file": ["파일을 올려 주세요."]})
    try:
        # 1MB를 넘는지 알 만큼만 읽는다
        rows, errors = parse(f.read(MAX_BYTES + 1))
    except CsvFileError as e:
        raise ValidationError({"file": [str(e)]}) from e
    return Response({"rows": rows, "errors": errors})
