from dataclasses import dataclass

import numpy as np
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.views import IpThrottle
from risk.calc import TOL, PortfolioRisk, correlation, group_risk_share, portfolio_risk, warnings
from risk.data import Unavailable, load_assets
from risk.groups import Groups, fallback_group, group_assets
from risk.profiles import PROFILES
from risk.proposal import concentrate, rebalance, to_quantities
from risk.serializers import EvaluateSerializer

STOCK_FIELDS = ("market", "symbol", "name", "currency", "asset_class", "risk_bucket", "price", "quantity")
CASH_FIELDS = ("cash_currency", "currency", "asset_class", "risk_bucket", "quantity")


class EvaluateThrottle(IpThrottle):
    # 로그인 없이 부르고 캐시가 비면 수백 ms가 드는 계산이라 IP마다 센다. 200ms 디바운스는 키 입력 간격이 200ms를 넘으면
    # 입력마다 부르므로, 천천히 1분 내내 고쳐도 닿지 않게 초당 5회(분당 300회)로 둔다
    scope = "evaluate"


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([EvaluateThrottle])
def evaluate(request):
    s = EvaluateSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    # 로그인 없이도 쓴다(주 화면 실시간 재계산). 투자성향은 요청값 → 로그인 사용자 값 → 중립형
    key = s.validated_data.get("risk_profile") or getattr(request.user, "risk_profile", None) or "neutral"
    try:
        return Response(evaluate_holdings(s.validated_data["holdings"], key))
    except Unavailable:
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


@dataclass
class Prepared:
    assets: list[dict]
    meta: dict
    weights: np.ndarray
    sigmas: np.ndarray
    corr: np.ndarray
    total: float
    groups: Groups


def _prepare(holdings: list[dict]) -> Prepared:
    """evaluate·proposal이 함께 쓰는 준비 단계. 두 응답의 비중·σ·묶음이 같아야 화면의 경고와 조정안이 맞는다."""
    assets, meta = load_assets(holdings)
    values = np.array([a["value_krw"] for a in assets], dtype=float)
    total = float(values.sum())
    # 수량은 0보다 커도 종가 × 수량이 float 하한 아래로 떨어지면 0이 되고, 비중이 NaN이라 500이 난다
    if total <= 0:
        raise ValidationError({"holdings": ["평가액 합계가 0입니다. 수량을 확인해 주세요."]})
    sigmas = np.array([a["sigma"] for a in assets], dtype=float)
    return Prepared(assets, meta, values / total, sigmas, correlation(meta["returns"]), total, group_assets(assets))


def evaluate_holdings(holdings: list[dict], profile_key: str) -> dict:
    """명세서 3.4의 결과. GET·PUT /portfolio도 쓴다. Unavailable·ValidationError는 부르는 쪽이 처리한다."""
    profile = PROFILES[profile_key]
    p = _prepare(holdings)
    assets, weights, total, groups = p.assets, p.weights, p.total, p.groups
    result = portfolio_risk(weights, p.sigmas, p.corr, total)
    ids, names = groups.ids, groups.names
    cluster_share = group_risk_share(result.risk_share, ids)
    cluster_weight = group_risk_share(weights, ids)
    methods = sorted({a["forecast_method"] for a in assets if a["forecast_method"]})

    rows = []
    for n, a in enumerate(assets):
        cash = "cash_currency" in a
        row = {f: a[f] for f in (CASH_FIELDS if cash else STOCK_FIELDS)}
        row.update(value_krw=round(a["value_krw"]), weight=float(weights[n]), sigma=float(a["sigma"]),
                   risk_share=float(result.risk_share[n]), color_ratio=float(result.color_ratio[n]),
                   cluster_id=ids[n], fallback=a["fallback"], role=groups.roles[n])
        if not cash:
            row["score"] = a["score"]
        rows.append(row)

    return {
        "as_of": p.meta["as_of"],
        "method": "+".join([*methods, "lw@1", *groups.methods]),
        "total_krw": round(total),
        "sigma_p": result.sigma_p,
        "monthly_loss_krw": round(result.monthly_loss_krw),
        "price_range_krw": [round(v) for v in result.price_range_krw],
        "effective_n": result.effective_n,
        "diversification": result.diversification,
        "profile": {"target_sigma": profile.target_sigma, "asset_limit": profile.asset_limit,
                    "cluster_limit": profile.cluster_limit},
        "warnings": warnings(result, assets, cluster_share, profile),
        "assets": rows,
        "clusters": [{"cluster_id": c, "name": names[c], "weight": cluster_weight[c], "risk_share": share,
                      "hub": groups.hubs[c], "parent_id": groups.parents[c][0], "parent_name": groups.parents[c][1]}
                     for c, share in cluster_share.items()],
    }


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([EvaluateThrottle])
def proposal(request):
    s = EvaluateSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    key = s.validated_data.get("risk_profile") or getattr(request.user, "risk_profile", None) or "neutral"
    try:
        return Response(propose_holdings(s.validated_data["holdings"], key))
    except Unavailable:
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _summary(result: PortfolioRisk, ids: list[str]) -> dict:
    # 명세서 4.3: max_risk_share는 자산과 묶음의 위험 기여 중 가장 큰 값
    shares = [*result.risk_share, *group_risk_share(result.risk_share, ids).values()]
    return {"sigma_p": result.sigma_p, "monthly_loss_krw": round(result.monthly_loss_krw),
            "max_risk_share": float(max(shares))}


def _trade_step(asset: dict) -> float:
    """제안 수량을 내리는 단위. 원화 현금은 0(내리지 않고 남는 금액을 받는다)."""
    if asset.get("cash_currency") == "KRW":
        return 0.0
    if "cash_currency" in asset:
        return 0.01
    # 명세서 4.3: 수량이 소수인 행은 소수로 거래하는 종목이라 정수로 내리지 않는다. 소수 6자리까지 남긴다
    return 1.0 if float(asset["quantity"]).is_integer() else 1e-6


def _number(q) -> int | float:
    # 요청 수량은 FloatField라 50.0으로 들어온다. 정수면 int로 내야 수량 전후가 같은 모양이다
    q = float(q)
    return int(q) if q.is_integer() else round(q, 6)


def _request_number(q) -> int | float:
    # 요청 수량은 자르지 않고 그대로 돌려준다. 화면의 '현재' 수량이 사용자가 넣은 값과 같아야 한다
    return int(q) if float(q).is_integer() else q


def propose_holdings(holdings: list[dict], profile_key: str) -> dict:
    """명세서 3.6의 조정안과 4.3의 응답. Unavailable·ValidationError는 부르는 쪽이 처리한다."""
    profile = PROFILES[profile_key]
    p = _prepare(holdings)
    assets, ids, weights, sigmas, corr = list(p.assets), list(p.groups.ids), p.weights, p.sigmas, p.corr
    # 자산 한도의 '5개'는 사용자가 보낸 행 수다. 아래에서 붙이는 계산용 현금 칸은 세지 않는다
    check_assets = len(holdings) >= 5

    cash = next((n for n, a in enumerate(assets) if a.get("cash_currency") == "KRW"), None)
    added_cash = cash is None
    if added_cash:
        # 원화 현금 행이 없어도 1·2단계가 늘 같은 칸으로 돈을 옮기게 σ 0, 비중 0인 칸을 붙인다(상관은 σ가 0이라 무관)
        virtual = {"cash_currency": "KRW", "currency": "KRW", "asset_class": "cash", "is_etf": False, "sector": None,
                   "quantity": 0, "value_krw": 0.0, "sigma": 0.0}
        assets.append(virtual)
        ids.append(fallback_group(virtual)[0])
        weights, sigmas = np.append(weights, 0.0), np.append(sigmas, 0.0)
        corr = np.pad(corr, (0, 1))
        corr[-1, -1] = 1.0
        cash = len(assets) - 1

    before = portfolio_risk(weights, sigmas, corr, p.total)
    steps, w = [], weights
    if before.sigma_p > profile.target_sigma + TOL:
        w = rebalance(w, before.sigma_p, cash, profile.target_sigma)
        steps.append("rebalance")
    step = concentrate(w, sigmas, corr, ids, cash, profile, check_assets)
    if step.ran:
        w = step.weights
        steps.append("concentration")

    quantities = [a["quantity"] for a in assets]
    if steps:
        # 원화 1단위 값. 원화 현금은 수량이 원이라 1이다
        unit = np.array([1.0 if n == cash else a["value_krw"] / a["quantity"] for n, a in enumerate(assets)])
        q_after = to_quantities(unit, w, p.total, cash, np.array([_trade_step(a) for a in assets]))
        values_after = q_after * unit
        w_after = values_after / p.total
        after = portfolio_risk(w_after, sigmas, corr, p.total)
    else:
        q_after, w_after, after = np.array(quantities, dtype=float), weights, before
        values_after = weights * p.total

    rows = []
    # 명세서 4.3: 원화 현금 행이 없었으면 제안 현금이 생길 때만 끝에 새 행으로 낸다
    show_new_cash = added_cash and q_after[cash] > 0
    for n, a in enumerate(assets):
        if added_cash and n == cash and not show_new_cash:
            continue
        cash_row = "cash_currency" in a
        row = ({"cash_currency": a["cash_currency"], "currency": a["currency"]} if cash_row
               else {f: a[f] for f in ("market", "symbol", "name", "currency")})
        q = q_after[n]
        row.update(weight_before=float(weights[n]), weight_after=float(w_after[n]),
                   quantity_before=_request_number(a["quantity"]), quantity_after=_number(q),
                   diff_krw=round(values_after[n] - weights[n] * p.total))
        rows.append(row)

    methods = sorted({a["forecast_method"] for a in assets if a.get("forecast_method")})
    group_methods = list(p.groups.methods)
    # 명세서 4.3: 새로 생긴 현금 행도 대체 묶음이라 sector_fallback이 붙는다
    if show_new_cash and "sector_fallback" not in group_methods:
        group_methods.append("sector_fallback")
    remaining = warnings(after, assets, group_risk_share(after.risk_share, ids), profile, check_assets=check_assets)
    return {
        "as_of": p.meta["as_of"],
        "method": "+".join([*methods, "lw@1", *group_methods]),
        "steps": steps,
        "unresolved": bool(remaining),
        "remaining": remaining,
        "before": _summary(before, ids),
        "after": _summary(after, ids),
        "assets": rows,
    }
