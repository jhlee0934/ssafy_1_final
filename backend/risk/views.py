from dataclasses import dataclass

import numpy as np
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.views import IpThrottle
from market.recommend import trend_down
from risk.calc import TOL, PortfolioRisk, correlation, group_risk_share, portfolio_risk, warnings
from risk.candidates import Ranked, ranked_candidates
from risk.curation import TARGET_MARGIN, held_exclusions, joint_corr, select, size_card
from risk.data import Unavailable, load_assets
from risk.groups import Groups, fallback_group, group_assets
from risk.profiles import PROFILES
from risk.proposal import concentrate, rebalance, to_quantities
from risk.serializers import EvaluateSerializer

STOCK_FIELDS = ("market", "symbol", "name", "currency", "asset_class", "risk_bucket", "price", "quantity")
CASH_FIELDS = ("cash_currency", "currency", "asset_class", "risk_bucket", "quantity")
# 큐레이션 후보의 수익률을 한 번에 읽는 개수(설계 6.3 고르기 9번)
CHUNK = 10
# 계산해 보는 후보 수(명세서 3.5 큐레이션 6번. 이미 고른 가지라 건너뛴 후보는 세지 않는다). 카드가 나오지 않는
# 포트폴리오(목표를 넘었는데 현금이 많아 사면 σ가 오르기만 하는 등)에서 후보 전부를 읽으면 실제 데이터로 31초·쿼리 2천 개가 걸렸다(JMC-57 최종 리뷰). 100개면 묶음 10번 남짓, 약 1~2초다
MAX_TRIES = 100


class EvaluateThrottle(IpThrottle):
    # 로그인 없이 부르고 캐시가 비면 수백 ms가 드는 계산이라 IP마다 센다. 200ms 디바운스는 키 입력 간격이 200ms를 넘으면
    # 입력마다 부르므로, 천천히 1분 내내 고쳐도 닿지 않게 초당 5회(분당 300회)로 둔다
    scope = "evaluate"


class CurationThrottle(IpThrottle):
    # 후보를 최대 100개(MAX_TRIES) 읽어 수량을 탐색해 한 번에 1초 안팎 든다. 버튼으로만 부르므로 evaluate 한도를 같이 쓰면 IP 하나가 서버를 붙잡는다(MR 리뷰)
    scope = "curation"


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
    # 설계 6.6: 편집 표가 이 응답으로 그려지므로 보유 종목의 하락 전환을 여기 싣는다(쿼리 하나)
    down = trend_down([a["instrument_id"] for a in assets if "instrument_id" in a])

    rows = []
    for n, a in enumerate(assets):
        cash = "cash_currency" in a
        row = {f: a[f] for f in (CASH_FIELDS if cash else STOCK_FIELDS)}
        row.update(value_krw=round(a["value_krw"]), weight=float(weights[n]), sigma=float(a["sigma"]),
                   risk_share=float(result.risk_share[n]), color_ratio=float(result.color_ratio[n]),
                   cluster_id=ids[n], fallback=a["fallback"], role=groups.roles[n])
        if not cash:
            row["score"] = a["score"]
            ema = down.get(a["instrument_id"])
            row["trend_down"] = None if ema is None else {"ema": ema}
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

    def plan(check_assets: bool):
        steps, w = [], weights
        if before.sigma_p > profile.target_sigma + TOL:
            w = rebalance(w, before.sigma_p, cash, profile.target_sigma)
            steps.append("rebalance")
        step = concentrate(w, sigmas, corr, ids, cash, profile, check_assets)
        if step.ran:
            w = step.weights
            steps.append("concentration")
        if not steps:
            return steps, np.array([a["quantity"] for a in assets], dtype=float), weights, before, weights * p.total
        # 원화 1단위 값. 원화 현금은 수량이 원이라 1이다
        unit = np.array([1.0 if n == cash else a["value_krw"] / a["quantity"] for n, a in enumerate(assets)])
        q = to_quantities(unit, w, p.total, cash, np.array([_trade_step(a) for a in assets]))
        return steps, q, q * unit / p.total, portfolio_risk(q * unit / p.total, sigmas, corr, p.total), q * unit

    # 자산 한도의 '5개'는 응답 행 수다(명세서 3.6). 계산용 현금 칸은 돈이 옮겨져 새 행으로 나갈 때만 센다:
    # 그 행까지 5개면 조정안을 그대로 evaluate에 넣었을 때 자산 한도를 보기 때문이다
    check_assets = len(holdings) >= 5
    steps, q_after, w_after, after, values_after = plan(check_assets)
    if not check_assets and added_cash and len(holdings) + 1 >= 5 and q_after[cash] > 0:
        check_assets = True
        steps, q_after, w_after, after, values_after = plan(check_assets)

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


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([CurationThrottle])
def curation(request):
    s = EvaluateSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    key = s.validated_data.get("risk_profile") or getattr(request.user, "risk_profile", None) or "neutral"
    try:
        return Response(curate_holdings(s.validated_data["holdings"], key))
    except Unavailable:
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _load_candidates(rows: list[dict]) -> tuple[list[dict], dict, list[int]]:
    """후보를 수량 1로 평가한다(value_krw가 원화 환산 종가). 돌려주는 세 번째 값은 남은 rows의 위치."""
    keep = list(range(len(rows)))
    # 빼는 이유가 두 가지라 두 번 넘게 다시 부를 수 있다. 매번 keep이 줄어들므로 행 수 + 1번 안에 끝난다
    while keep:
        try:
            assets, meta = load_assets([rows[k] for k in keep])
            return assets, meta, keep
        except ValidationError as e:
            # 시세가 1년 넘게 없는 후보 하나 때문에 요청 전체가 400이 되면 안 된다. 오류 난 줄만 빼고 다시 부른다
            keep = [k for k, err in zip(keep, e.detail["holdings"]) if not err]
        except Unavailable:
            # 보유 종목은 이미 평가됐으니 남은 원인은 후보의 환율(미국 종목)이다. 미국 후보만 빼고 다시 부른다
            us_free = [k for k in keep if rows[k]["market"] != "us"]
            if us_free == keep:
                raise
            keep = us_free
    return [], {"returns": None}, []


def curate_holdings(holdings: list[dict], profile_key: str) -> dict:
    """명세서 3.5 큐레이션과 4.3의 응답. Unavailable·ValidationError는 부르는 쪽이 처리한다."""
    profile = PROFILES[profile_key]
    p = _prepare(holdings)
    risk_before = portfolio_risk(p.weights, p.sigmas, p.corr, p.total)
    sigma_before = risk_before.sigma_p
    values = p.weights * p.total
    cash = next((n for n, a in enumerate(p.assets) if a.get("cash_currency") == "KRW"), None)
    held = {(a["market"], a["symbol"]) for a in p.assets if "market" in a}
    held_branches = {p.groups.parents[g][0] or g for g in p.groups.ids}
    ranked = ranked_candidates(held_exclusions(p.groups.ids, risk_before.risk_share, profile.cluster_limit), held,
                               profile)
    # 자산 한도의 '5개'(명세서 3.6)는 후보를 넣은 뒤의 행 수로 센다
    check_assets = len(holdings) + 1 >= 5
    loaded: dict[int, tuple[dict, object] | None] = {}

    def load(k: int) -> tuple[dict, object] | None:
        """k번째 후보의 (자산, 주간 수익률). 시세가 없어 못 읽은 후보는 None."""
        if k not in loaded:
            # 설계 6.3 고르기 9번: 전 후보의 수익률을 읽지 않는다. 카드 5장에 보통 한두 묶음이면 찬다.
            # select는 회차마다 보유 가지 후보만 또는 그 밖 후보만 시도하므로 같은 쪽 후보로 묶는다. 위치대로 묶으면
            # 시도가 수백 위치에 흩어져 묶음 읽기가 70번(7초)을 넘었다(4단계 최종 리뷰)
            side = ranked[k].branch in held_branches
            idx = [j for j in range(k, len(ranked))
                   if j not in loaded and (ranked[j].branch in held_branches) == side][:CHUNK]
            assets, meta, keep = _load_candidates(
                [{"market": ranked[j].cand.market, "symbol": ranked[j].cand.symbol, "quantity": 1} for j in idx])
            loaded.update({j: None for j in idx})
            loaded.update({idx[n]: (assets[col], meta["returns"][col]) for col, n in enumerate(keep)})
        return loaded[k]

    position = {id(r): k for k, r in enumerate(ranked)}

    def try_card(r: Ranked) -> dict | None:
        got = load(position[id(r)])
        if got is None:
            return None
        a, returns = got
        corr = joint_corr(p.corr, p.meta["returns"], returns)
        if corr is None:
            return None
        sized = size_card(values, cash, np.append(p.sigmas, a["sigma"]), corr, [*p.groups.ids, r.cluster_id],
                          a["value_krw"], profile, check_assets, sigma_before)
        if sized is None:
            return None
        c = r.cand
        return {
            "market": c.market, "symbol": c.symbol, "name": a["name"], "currency": a["currency"],
            "cluster_id": c.cluster_id, "cluster_name": c.cluster_name, "parent_id": c.parent_id,
            "parent_name": c.parent_name, "branch": "held" if r.branch in held_branches else "new",
            "score": r.score, "grade": r.grade, "recommend": r.recommend, "price": a["price"],
            "quantity": sized.quantity, "amount_krw": round(sized.amount), "cash_used_krw": round(sized.cash_used),
            "new_money_krw": round(sized.amount) - round(sized.cash_used), "weight": sized.weight,
            "sigma_after": sized.sigma_after,
            "_forecast": a["forecast_method"], "_method": c.method, "_rec": r.recommend["method"],
        }

    chosen = select(ranked, held_branches, try_card, max_tries=MAX_TRIES)
    over_target = sigma_before > profile.target_sigma * TARGET_MARGIN + TOL
    empty_reason = None
    if not chosen:
        # 명세서 4.3: 목표를 넘은 채 원화 현금이 남았으면 카드보다 그 현금을 위험 낮추는 데 먼저 쓰는 쪽이 맞다
        empty_reason = "cash_first" if over_target and cash is not None and values[cash] > 0 else "none_found"

    methods = sorted({a["forecast_method"] for a in p.assets if a["forecast_method"]}
                     | {x["_forecast"] for x in chosen if x["_forecast"]})
    clusters = sorted({m for m in p.groups.methods if m != "sector_fallback"} | {x["_method"] for x in chosen})
    fallback = ["sector_fallback"] if "sector_fallback" in p.groups.methods else []
    recs = sorted({x["_rec"] for x in chosen})
    return {
        "as_of": p.meta["as_of"],
        "method": "+".join([*methods, "lw@1", *clusters, *fallback, *recs]),
        "sigma_before": sigma_before,
        "over_target": over_target,
        "items": [{k: v for k, v in x.items() if not k.startswith("_")} for x in chosen],
        "empty_reason": empty_reason,
    }
