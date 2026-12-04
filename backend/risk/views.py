import numpy as np
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.views import IpThrottle
from risk.calc import correlation, group_risk_share, portfolio_risk, warnings
from risk.data import Unavailable, load_assets
from risk.profiles import PROFILES
from risk.serializers import EvaluateSerializer

STOCK_FIELDS = ("market", "symbol", "name", "currency", "asset_class", "risk_bucket", "price", "quantity")
CASH_FIELDS = ("cash_currency", "currency", "asset_class", "risk_bucket", "quantity")


class EvaluateThrottle(IpThrottle):
    # 로그인 없이 부르고 캐시가 비면 수백 ms가 드는 계산이라 IP마다 센다. 200ms 디바운스는 키 입력 간격이 200ms를 넘으면
    # 입력마다 부르므로, 천천히 1분 내내 고쳐도 닿지 않게 초당 5회(분당 300회)로 둔다
    scope = "evaluate"


def _group(asset: dict) -> tuple[str, str | None]:
    # 명세서 3.5의 6번: 군집(4단계) 전에는 주식은 업종, ETF·현금은 asset_class로 묶는다. 이름 없는 묶음은 copy.js가 붙인다
    if "cash_currency" not in asset and not asset["is_etf"] and asset["sector"]:
        return f"{asset['market']}-sector-{asset['sector']}", asset["sector"]
    return f"asset-{asset['asset_class'] or 'other'}", None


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


def evaluate_holdings(holdings: list[dict], profile_key: str) -> dict:
    """명세서 3.4의 결과. GET·PUT /portfolio도 쓴다. Unavailable·ValidationError는 부르는 쪽이 처리한다."""
    profile = PROFILES[profile_key]
    assets, meta = load_assets(holdings)

    values = np.array([a["value_krw"] for a in assets], dtype=float)
    total = float(values.sum())
    # 수량은 0보다 커도 종가 × 수량이 float 하한 아래로 떨어지면 0이 되고, 비중이 NaN이라 500이 난다
    if total <= 0:
        raise ValidationError({"holdings": ["평가액 합계가 0입니다. 수량을 확인해 주세요."]})
    weights = values / total
    sigmas = np.array([a["sigma"] for a in assets], dtype=float)
    result = portfolio_risk(weights, sigmas, correlation(meta["returns"]), total)

    groups = [_group(a) for a in assets]
    ids = [g[0] for g in groups]
    names = dict(groups)
    cluster_share = group_risk_share(result.risk_share, ids)
    cluster_weight = group_risk_share(weights, ids)
    methods = sorted({a["forecast_method"] for a in assets if a["forecast_method"]})

    rows = []
    for n, a in enumerate(assets):
        cash = "cash_currency" in a
        row = {f: a[f] for f in (CASH_FIELDS if cash else STOCK_FIELDS)}
        row.update(value_krw=round(a["value_krw"]), weight=float(weights[n]), sigma=float(a["sigma"]),
                   risk_share=float(result.risk_share[n]), color_ratio=float(result.color_ratio[n]),
                   cluster_id=ids[n], fallback=a["fallback"])
        if not cash:
            row["score"] = a["score"]
        rows.append(row)

    return {
        "as_of": meta["as_of"],
        "method": "+".join([*methods, "lw@1", "sector_fallback"]),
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
        "clusters": [{"cluster_id": c, "name": names[c], "weight": cluster_weight[c], "risk_share": share}
                     for c, share in cluster_share.items()],
    }
