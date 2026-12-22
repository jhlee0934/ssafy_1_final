from functools import reduce
from operator import or_

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, Throttled, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from alerts.stoploss import publish_changes, stop_prices
from market.models import Instrument
from portfolio.csv_import import MAX_BYTES, CsvFileError, parse
from portfolio.models import Holding, Portfolio, PortfolioSnapshot, pick_portfolio
from portfolio.serializers import PortfolioNameSerializer, PortfolioSaveSerializer
from risk import diagnosis as ai_diagnosis
from risk.base import base_allocation
from risk.data import Unavailable
from risk.views import evaluate_holdings


def holding_row(h: Holding) -> dict:
    if h.cash_currency:
        return {"cash_currency": h.cash_currency, "quantity": h.quantity}
    i = h.instrument
    # DART 법인명 원문은 뒤에 공백이 붙어 온다(JMC-46 리뷰)
    return {"market": i.market, "symbol": i.symbol, "name": (i.name or "").strip() or None, "currency": i.currency,
            "is_etf": i.is_etf, "asset_class": i.asset_class, "quantity": h.quantity, "avg_price": h.avg_price,
            "stop_price": h.stop_price}


def to_holdings(rows: list[dict]) -> list[dict]:
    """holding_row 목록 → 평가·조정안 입력."""
    return [{k: r[k] for k in ("cash_currency", "quantity")} if "cash_currency" in r
            else {k: r[k] for k in ("market", "symbol", "quantity")} for r in rows]


def evaluate_rows(rows: list[dict], user) -> dict | None:
    if not rows:
        return None
    holdings = to_holdings(rows)
    # 배치 결과가 아직 없거나 저장해 둔 종목의 시세가 끊겨도 보유 목록은 보여 준다. 화면이 evaluate를 다시 불러 행 오류를 띄운다
    try:
        return evaluate_holdings(holdings, user.risk_profile, base_allocation(user, user.risk_profile))
    except (Unavailable, ValidationError):
        return None


def _response(user, portfolio: Portfolio | None) -> Response:
    rows = [holding_row(h) for h in portfolio.holdings.select_related("instrument")] if portfolio else []
    return Response({"id": portfolio.id if portfolio else None, "name": portfolio.name if portfolio else None,
                     "updated_at": portfolio.updated_at if portfolio else None, "holdings": rows,
                     "evaluation": evaluate_rows(rows, user)})


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def portfolio(request):
    chosen = pick_portfolio(request.user, request.query_params.get("portfolio"))
    if request.method == "GET":
        return _response(request.user, chosen)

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
        # 고른 포트폴리오는 잠금 전에 읽었다. 그 사이 다른 탭이 지웠으면 지워진 칸에 보유를 넣어 커밋 때 FK 500이 나므로 404로 끝낸다
        if chosen is not None and not Portfolio.objects.filter(pk=chosen.pk).exists():
            raise NotFound("포트폴리오가 없습니다.")
        # id 없이 처음 저장하면 기본 포트폴리오를 만든다(예전 호출과 같다). 잠금 뒤에 다시 읽어 두 탭이 둘을 만들지 않게 한다
        p = chosen or Portfolio.objects.filter(user=request.user).first() or Portfolio.objects.create(user=request.user)
        stops = stop_prices(user)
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
        publish_changes(user, stops)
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


def _summary(p: Portfolio) -> dict:
    return {"id": p.id, "name": p.name, "updated_at": p.updated_at}


def _save_name(p: Portfolio, name: str) -> None:
    p.name = name
    try:
        with transaction.atomic():
            p.save()
    except IntegrityError as e:
        # 같은 이름 검사를 먼저 하지 않는다. 두 요청이 동시에 통과할 수 있어 유일 제약에 맡긴다
        raise ValidationError({"name": ["같은 이름의 포트폴리오가 있습니다."]}) from e


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def portfolios(request):
    if request.method == "GET":
        return Response([_summary(p) for p in Portfolio.objects.filter(user=request.user)])
    s = PortfolioNameSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    p = Portfolio(user=request.user)
    _save_name(p, s.validated_data["name"])
    return Response(_summary(p), status=status.HTTP_201_CREATED)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def portfolio_detail(request, pk: int):
    p = pick_portfolio(request.user, str(pk))
    if request.method == "DELETE":
        # 보유·스냅숏도 함께 지운다(CASCADE). 성과 기록이 사라지므로 화면이 지우기 전에 확인을 받는다
        stops = stop_prices(request.user)
        p.delete()
        publish_changes(request.user, stops)
        return Response(status=status.HTTP_204_NO_CONTENT)
    s = PortfolioNameSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    _save_name(p, s.validated_data["name"])
    return Response(_summary(p))


class DiagnosisThrottle(UserRateThrottle):
    scope = "diagnosis"


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def diagnosis(request):
    # 명세서 4.6: 저장한 포트폴리오(?portfolio=)를 서버가 읽어 진단한다. 편집할 때마다 도는 평가와 달리 저장본마다 한 번이다
    chosen = pick_portfolio(request.user, request.query_params.get("portfolio"))
    rows = [holding_row(h) for h in chosen.holdings.select_related("instrument")] if chosen else []
    holdings = to_holdings(rows)
    now = timezone.now()
    try:
        if holdings:
            # 조정안 계산이 1초 안팎이라 캐시를 먼저 본다. 적중은 Claude를 부르지 않아 횟수에 세지 않는다
            hit = ai_diagnosis.cached(request.user, chosen, holdings)
            if hit is not None:
                return Response(hit)
            throttle = DiagnosisThrottle()
            if not throttle.allow_request(request, None):
                raise Throttled(throttle.wait())
        return Response(ai_diagnosis.get_diagnosis(request.user, chosen, holdings, now))
    except Unavailable:
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
