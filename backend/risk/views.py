import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.views import IpThrottle
from market.recommend import current_scores, trend_down
from market.sentiment import zone
from portfolio.models import pick_portfolio
from risk.allocation import (allocation_off, applied_allocation, asset_group, blended_f, current_allocation,
                             index_fill_shares, market_shares, stock_shift, target_sigma)
from risk.base import base_allocation
from risk.calc import TOL, PortfolioRisk, correlation, group_risk_share, portfolio_risk, warnings
from risk.candidates import Ranked, ranked_candidates, risky_holdings
from risk.curation import (LIMIT, TARGET_MARGIN, bundle_card, erc_weights, held_exclusions, joint_corr, select, size_card,
                           split)
from risk.data import Unavailable, index_sigmas, load_assets, previous_stock_weights, us_calm_ratio
from risk.groups import Groups, fallback_group, group_assets
from risk.profiles import (AUTO_MIN_CARDS, BOND_ETF, GROUPS, HYBRID_CARD_SHARE, INDEX_ETF, PROFILES, TEMPLATES,
                           US_INDEX_FALLBACK, Profile)
from risk.proposal import Step, Trim, concentrate, grow, preserve, to_quantities, trim
from risk.serializers import AllocationQuerySerializer, EvaluateSerializer, ProposalSerializer

STOCK_FIELDS = ("market", "symbol", "name", "currency", "asset_class", "risk_bucket", "price", "quantity")
CASH_FIELDS = ("cash_currency", "currency", "asset_class", "risk_bucket", "quantity")


class EvaluateThrottle(IpThrottle):
    # 로그인 없이 부르고 캐시가 비면 수백 ms가 드는 계산이라 IP마다 센다. 200ms 디바운스는 키 입력 간격이 200ms를 넘으면
    # 입력마다 부르므로, 천천히 1분 내내 고쳐도 닿지 않게 초당 5회(분당 300회)로 둔다
    scope = "evaluate"


class CurationThrottle(IpThrottle):
    # 후보를 최대 24개 읽어 수량을 탐색해 한 번에 1초 안팎 든다. 버튼으로만 부르므로 evaluate 한도를 같이 쓰면 IP 하나가 서버를 붙잡는다(MR 리뷰)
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
        return Response(evaluate_holdings(s.validated_data["holdings"], key, base_allocation(request.user, key)))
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


@dataclass
class Allocation:
    base: dict
    applied: dict
    current: dict
    f: float
    zone: str | None
    scores: dict
    shares: dict
    target_sigma: float

    def payload(self) -> dict:
        return {"base": self.base, "applied": self.applied, "current": self.current,
                "sentiment": {"score": self.f, "zone": self.zone,
                              "markets": {m: self.scores.get(m) for m in ("kr", "us")}},
                "market_share": self.shares}


def _allocation_for(assets: list[dict], values: np.ndarray, base: dict, profile: Profile) -> Allocation:
    """설계 2026-12-08 4.2·4.3: 심리 지수로 움직인 적용 비율과 시장 지수 σ × 성향 배수로 낸 목표."""
    shares = market_shares(assets)
    scores = current_scores()
    f = blended_f(scores, shares)
    # 미국 지수가 섞일 때만 SPY 이력을 읽는다
    calm = us_calm_ratio() if shares["us"] > 0 and "us" in scores else None
    current = current_allocation(values, [asset_group(a) for a in assets]) if values.sum() > 0 else None
    applied = applied_allocation(base, stock_shift(scores, shares, calm))
    sigmas, rho = index_sigmas(shares)
    return Allocation(base, applied, current, f, zone(f), scores, shares, target_sigma(sigmas, shares, profile, rho))


def _allocation(p: Prepared, base: dict, profile: Profile) -> Allocation:
    return _allocation_for(p.assets, p.weights * p.total, base, profile)


def evaluate_holdings(holdings: list[dict], profile_key: str, base: dict | None = None) -> dict:
    """명세서 3.4의 결과. GET·PUT /portfolio도 쓴다. Unavailable·ValidationError는 부르는 쪽이 처리한다."""
    profile = PROFILES[profile_key]
    p = _prepare(holdings)
    alloc = _allocation(p, base or dict(TEMPLATES[profile_key]), profile)
    assets, weights, total, groups = p.assets, p.weights, p.total, p.groups
    result = portfolio_risk(weights, p.sigmas, p.corr, total)
    ids, names = groups.ids, groups.names
    cluster_share = group_risk_share(result.risk_share, ids)
    cluster_weight = group_risk_share(weights, ids)
    methods = sorted({a["forecast_method"] for a in assets if a["forecast_method"]})
    # 설계 6.6: 편집 표가 이 응답으로 그려지므로 보유 종목의 하락 전환을 여기 싣는다(쿼리 하나)
    held = [a["instrument_id"] for a in assets if "instrument_id" in a]
    down = trend_down(held)
    # 서랍에서 조정안 전에 경고하려고 싣는다. 기준을 베끼지 않고 조정안과 같은 함수를 부른다(명세서 3.6 3번)
    risky = risky_holdings(held, profile)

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
            hit = risky.get(a["instrument_id"])
            row["risky"] = hit["reasons"] if hit else None
        rows.append(row)

    return {
        "as_of": p.meta["as_of"],
        "method": "+".join([*methods, "lw@1", *groups.methods]),
        "total_krw": round(total),
        "sigma_p": result.sigma_p,
        "monthly_loss_krw": round(result.monthly_loss_krw),
        "monthly_avg_loss_krw": round(result.monthly_avg_loss_krw),
        "price_range_krw": [round(v) for v in result.price_range_krw],
        "effective_n": result.effective_n,
        "diversification": result.diversification,
        "profile": {"target_sigma": alloc.target_sigma, "asset_limit": profile.asset_limit,
                    "cluster_limit": profile.cluster_limit},
        "warnings": [*warnings(result, assets, ids, profile, alloc.target_sigma),
                     *allocation_off(alloc.current, alloc.applied)],
        "allocation": alloc.payload(),
        "assets": rows,
        "clusters": [{"cluster_id": c, "name": names[c], "weight": cluster_weight[c], "risk_share": share,
                      "hub": groups.hubs[c], "parent_id": groups.parents[c][0], "parent_name": groups.parents[c][1]}
                     for c, share in cluster_share.items()],
    }


@api_view(["POST"])
@permission_classes([AllowAny])
# 카드 묶음을 위해 큐레이션처럼 후보를 읽어 1초 안팎 든다(설계 4.4 1번)
@throttle_classes([CurationThrottle])
def proposal(request):
    s = ProposalSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    key = s.validated_data.get("risk_profile") or getattr(request.user, "risk_profile", None) or "neutral"
    # 되돌리기 기준은 지금 편집 중인 포트폴리오(?portfolio=)의 마지막 '반영했어요' 저장이다
    portfolio = (pick_portfolio(request.user, request.query_params.get("portfolio"))
                 if request.user.is_authenticated else None)
    ratios = s.validated_data.get("base_allocation")
    base = {g: ratios[g] / 100 for g in GROUPS} if ratios else base_allocation(request.user, key)
    try:
        return Response(propose_holdings(s.validated_data["holdings"], key, base,
                                         previous_stock_weights(portfolio), s.validated_data.get("cards"),
                                         s.validated_data["fill_mode"], s.validated_data["preserve_holdings"],
                                         s.validated_data.get("new_money_krw")))
    except Unavailable:
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _summary(result: PortfolioRisk, ids: list[str]) -> dict:
    # 명세서 4.3: max_risk_share는 자산과 묶음의 위험 기여 중 가장 큰 값
    shares = [*result.risk_share, *group_risk_share(result.risk_share, ids).values()]
    return {"sigma_p": result.sigma_p, "monthly_loss_krw": round(result.monthly_loss_krw),
            "monthly_avg_loss_krw": round(result.monthly_avg_loss_krw),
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


@dataclass
class _Book:
    """조정안 1단계에서 카드·기준 채권 칸을 붙여 가며 고치는 금액·σ·상관·묶음·수익률(칸 순서가 모두 같다)."""
    values: np.ndarray
    sigmas: np.ndarray
    corr: np.ndarray
    ids: list
    groups: list
    returns: pd.DataFrame
    assets: list
    cash: int

    def add(self, asset: dict, returns: pd.Series, corr: np.ndarray, cluster_id: str, group: str, amount: float) -> int:
        n = len(self.values)
        self.values = np.append(self.values, amount)
        self.values[self.cash] -= amount
        self.sigmas = np.append(self.sigmas, asset["sigma"])
        self.corr = corr
        self.ids.append(cluster_id)
        self.groups.append(group)
        self.assets.append(asset)
        self.returns = pd.concat([self.returns, returns.rename(n).to_frame()], axis=1)
        return n

    def drop(self, n: int) -> None:
        """add로 붙인 n번 칸을 없앤다. 그 뒤 칸의 번호가 하나씩 당겨진다. 금액은 부르는 쪽이 옮긴다."""
        self.values, self.sigmas = np.delete(self.values, n), np.delete(self.sigmas, n)
        self.corr = np.delete(np.delete(self.corr, n, axis=0), n, axis=1)
        for xs in (self.ids, self.groups, self.assets):
            del xs[n]
        self.returns = self.returns.drop(columns=self.returns.columns[n])
        self.returns.columns = range(len(self.values))


@dataclass
class _Plan:
    book: _Book
    steps: list
    q: np.ndarray
    unit: np.ndarray
    after: PortfolioRisk
    cards: list
    unplaced: list
    benchmark: bool
    fill_mode: str | None


def _ident(asset: dict) -> dict:
    return {"cash_currency": asset["cash_currency"]} if "cash_currency" in asset else \
        {"market": asset["market"], "symbol": asset["symbol"]}


def propose_holdings(holdings: list[dict], profile_key: str, base: dict | None = None,
                     prev: dict | None = None, cards: list[dict] | None = None, fill_mode: str = "stock",
                     preserve_holdings: bool = False, new_money: int | None = None) -> dict:
    """설계 2026-12-08 4.4의 조정안(비율 맞추기 → 같은 자산군 집중 완화 → 위험 종목 → 변동성 점검).
    prev는 직전 조정 스냅숏의 주식 비중, cards는 사용자가 고른 카드, fill_mode는 모자란 주식 몫을 채우는 방식(명세서 3.6 1번).
    기본값 stock은 성과 시뮬레이션(simulation.engine)이 예전 결과를 그대로 내게 둔 것이고, API 기본은 auto다.
    preserve_holdings는 '내 종목 유지' 절충안이다(명세서 3.6): fill_mode와 상관없이 core로 채운다.
    new_money는 추가 투자다(명세서 3.6): 덜기·집중 완화 없이 이 돈만 base 비율대로 나눠 담는다.
    Unavailable·ValidationError는 부르는 쪽이 처리한다."""
    if preserve_holdings:
        fill_mode = "core"
    profile = PROFILES[profile_key]
    p = _prepare(holdings)
    base = base or dict(TEMPLATES[profile_key])
    alloc = _allocation(p, base, profile)
    assets, ids, sigmas, corr = list(p.assets), list(p.groups.ids), p.sigmas, p.corr
    values, returns = p.weights * p.total, p.meta["returns"]

    cash = next((n for n, a in enumerate(assets) if a.get("cash_currency") == "KRW"), None)
    added_cash = cash is None
    if added_cash:
        # 원화 현금 행이 없어도 덜고 채우는 돈이 늘 같은 칸을 지나게 σ 0, 금액 0인 칸을 붙인다(상관은 σ가 0이라 무관)
        virtual = {"cash_currency": "KRW", "currency": "KRW", "asset_class": "cash", "is_etf": False, "sector": None,
                   "quantity": 0, "value_krw": 0.0, "sigma": 0.0, "forecast_method": None}
        assets.append(virtual)
        ids.append(fallback_group(virtual)[0])
        values, sigmas = np.append(values, 0.0), np.append(sigmas, 0.0)
        corr = np.pad(corr, (0, 1))
        corr[-1, -1] = 1.0
        returns = returns.copy()
        # 원화 현금 행처럼 수익률이 없는 열이다. 카드의 상관(joint_corr)이 칸 수와 열 수가 같다고 본다
        returns[len(assets) - 1] = np.nan
        cash = len(assets) - 1
    n0, groups = len(assets), [asset_group(a) for a in assets]
    before = portfolio_risk(values / p.total, sigmas, corr, p.total)

    risky = risky_holdings([a["instrument_id"] for a in assets if "instrument_id" in a], profile)
    growable = [n for n, a in enumerate(assets) if a.get("instrument_id") not in risky]
    prev_cells = None if prev is None else {
        n: prev[(a["market"], a["symbol"])] for n, a in enumerate(assets)
        if "market" in a and (a["market"], a["symbol"]) in prev}
    total = p.total + (new_money or 0)
    if new_money:
        # 새 돈을 모두 원화 현금에 둔 장부에서 채우기 시작한다. 현금 몫은 그 칸에 남아 채울 것이 없다.
        # 지금 보유에서 모자란 만큼으로 나누지 않는다: 주식이 이미 많으면 사용자가 정한 주식 몫이 0이 된다
        funded = values.copy()
        funded[cash] += new_money
        t = Trim(funded, {g: base[g] * new_money for g in ("stock", "bond") if base[g] * new_money > TOL}, 0.0, [], {})
    else:
        t = trim(values, groups, cash, alloc.applied, prev_cells, before.risk_share)

    held = {(a["market"], a["symbol"]) for a in p.assets if "market" in a}
    ranked = []
    # 명세서 3.6 1번: core는 카드를 쓰지 않으므로 후보를 읽지 않고, 보낸 cards도 검사하지 않는다
    if fill_mode != "core" and ("stock" in t.fill or cards):
        ranked = ranked_candidates(held_exclusions(p.groups.ids, before.risk_share, profile.cluster_limit), held,
                                   profile)
    chosen = None
    if cards is not None and fill_mode != "core":
        index = {(r.cand.market, r.cand.symbol): r for r in ranked}
        errors = [{} if (c["market"], c["symbol"]) in index else {"symbol": ["지금 고를 수 있는 후보가 아닙니다."]}
                  for c in cards]
        if any(errors):
            raise ValidationError({"cards": errors})
        chosen = [index[(c["market"], c["symbol"])] for c in cards]
    loader = _Candidates(ranked)

    def fresh() -> _Book:
        return _Book(t.values.copy(), sigmas, corr, list(ids), list(groups), returns, list(assets), cash)

    def build(check_assets: bool) -> _Plan:
        book = fresh()
        # 설계 4.4 1번: 쓸 원화가 모자라 덜 채운 금액은 원화 현금에도 없으니 이유만 알린다(외화 현금은 환전을 제안하지 않는다)
        picked, benchmark = [], False
        unplaced = [{"group": g, "amount_krw": round(x), "reason": "no_krw_cash"} for g, x in t.short.items() if x > 0.5]
        need = t.fill.get("stock", 0.0)
        mode = fill_mode if need > TOL else None
        index_left, us_rest = 0.0, 0.0
        index_shares = index_fill_shares(p.assets)

        def with_index():
            # 명세서 3.6 1번: 지수 몫을 먼저 담고 카드 한도를 본다. 카드를 먼저 담으면 채권·현금뿐인 장부에서 카드 몇 장이
            # 위험을 거의 다 차지해 묶음 한도에 걸리고, 못 담은 카드 몫까지 지수 ETF로 갔다
            b = fresh()
            unread, added, us = _add_benchmark(b, (1 - HYBRID_CARD_SHARE) * need, index_shares, INDEX_ETF, "stock")
            # 정수 주 밖 자투리도 카드를 고르는 동안은 나중에 담을 자리(360750, 안 되면 SPY)에 둔다. 미국 몫이 SPY 한 주보다 작은
            # 소액 구성에서는 지수 몫이 통째로 빠진 장부가 되기 때문이다. 360750은 채권 뒤에 붙여야 해서 고른 뒤에 되돌린다
            n, start = len(b.values), b.values.copy()
            if us > TOL:
                _add_us_remainder(b, us)
            new_cell, moved = len(b.values) > n, b.values[:n] - start
            got, rest = _bundle_cards(b, ranked, chosen, loader, HYBRID_CARD_SHARE * need, profile, check_assets)
            b.values[:n] -= moved
            if new_cell:
                # 비중 0인 칸으로 남기면 뒤에 붙는 종목의 상관 계산에 끼어든다
                b.drop(n)
                for c in got:
                    c["_cell"] -= 1
            return b, got, rest, added, unread, us

        # cards를 보냈으면 사용자가 카드를 고른 것이라 hybrid다. 화면이 auto로 받은 hybrid에서 카드 하나를 빼고 다시 부르면
        # 남은 한 장이 2장 미만이라 core가 되어, 빼지 않은 카드까지 사라졌다(리뷰 지적)
        if mode == "auto" and chosen is not None:
            mode = "hybrid"
        if mode == "auto":
            # hybrid와 같은 카드 묶음으로 판정해, auto가 hybrid를 고르면 카드가 반드시 2장 이상 담긴다
            trial = with_index()
            mode = "hybrid" if len(trial[1]) >= AUTO_MIN_CARDS else "core"
        elif mode == "hybrid":
            trial = with_index()
        # left는 아직 담지 않은 금액이다. hybrid는 지수 몫을 이미 담아 카드로 못 담은 금액만 남는다
        left = need
        if mode == "hybrid":
            book, picked, left, benchmark, index_left, us_rest = trial
        elif mode == "stock":
            picked, left = _bundle_cards(book, ranked, chosen, loader, need, profile, check_assets)

        if left > TOL and mode == "stock":
            # 설계 4.4 1번: 카드로 다 못 채운 금액은 가진 주식을 같은 비율로 늘린다. 위험 종목은 늘리지 않는다
            grown = grow(book.values, [n for n in growable if n < n0 and groups[n] == "stock"], left, cash)
            if grown is None:
                unplaced.append({"group": "stock", "amount_krw": round(left), "reason": "no_growable"})
            else:
                book.values = grown
        elif left > TOL:
            # 명세서 3.6 1번: core·hybrid는 카드 몫 밖을 시장 몫대로 지수 ETF에 담는다
            left, added, us_rest = _add_benchmark(book, left, index_shares, INDEX_ETF, "stock", us_rest)
            benchmark = benchmark or added
            index_left += left
        if index_left > TOL:
            unplaced.append({"group": "stock", "amount_krw": round(index_left), "reason": "no_growable"})
        need = t.fill.get("bond", 0.0)
        if need > TOL:
            bonds = [n for n in range(n0) if groups[n] == "bond"]
            if bonds:
                grown = grow(book.values, [n for n in bonds if n in growable], need, cash)
                if grown is None:
                    unplaced.append({"group": "bond", "amount_krw": round(need), "reason": "no_growable"})
                else:
                    book.values = grown
            else:
                left_bond, added, _ = _add_benchmark(book, need, alloc.shares, BOND_ETF, "bond")
                benchmark = benchmark or added
                if left_bond > TOL:
                    unplaced.append({"group": "bond", "amount_krw": round(left_bond), "reason": "no_growable"})
        if us_rest > TOL:
            us_rest, added = _add_us_remainder(book, us_rest)
            benchmark = benchmark or added
            if us_rest > TOL:
                unplaced.append({"group": "stock", "amount_krw": round(us_rest), "reason": "no_growable"})

        start = np.pad(values, (0, len(book.values) - len(values)))
        steps = ["allocation"] if np.abs(book.values - start).sum() > 0.5 else []
        unit = np.array([1.0 if n == cash else a["value_krw"] / a["quantity"] for n, a in enumerate(book.assets)])
        trade = np.array([_trade_step(a) for a in book.assets])
        if new_money:
            # 늘어난 금액만 거래 단위로 맞춘다. 전체를 다시 맞추면 정수 주 반올림이 원래 있던 원화 현금까지 쓴다
            q = np.array([a["quantity"] if n < n0 else 0.0 for n, a in enumerate(book.assets)], dtype=float)
            q += to_quantities(unit, np.maximum(book.values - start, 0.0) / new_money, new_money, cash, trade)
            after = portfolio_risk(q * unit / total, book.sigmas, book.corr, total)
            return _Plan(book, ["new_money"], q, unit, after, picked, unplaced, benchmark, mode)
        # 위험 묶음이 2개 이하면 어느 묶음이든 위험의 절반 안팎이라 같은 자산군 안에서 한도를 맞출 수 없고, 줄인 몫이
        # 원화 현금으로 가 방금 맞춘 비율만 되돌린다. 큐레이션과 같은 이유로(명세서 3.5 큐레이션 8번) 2단계를 건너뛰고
        # 묶음 경고는 remaining에 남긴다
        risky_groups = {g for g, x in zip(book.ids, book.values) if x > 0 and g != "asset-cash"}
        risky_cells = {n for n, a in enumerate(book.assets) if a.get("instrument_id") in risky}
        step = (concentrate(book.values / total, book.sigmas, book.corr, book.ids, cash, profile, check_assets,
                            book.groups, risky_cells, alloc.applied) if len(risky_groups) > 2 else Step(book.values / total, False))
        if step.ran:
            steps.append("concentration")
        if not steps:
            q = np.array([a["quantity"] for a in book.assets], dtype=float)
            return _Plan(book, steps, q, unit, before, picked, unplaced, benchmark, mode)
        weights = step.weights if step.ran else book.values / total
        if preserve_holdings:
            # 위험 종목은 절반 상한에서 뺀다: 이미 덜기로 한 몫을 되돌리면 같은 화면의 위험 경고와 엇갈린다
            mine = {n: unit[n] / total for n in range(n0) if groups[n] == "stock" and n not in risky_cells}
            fixed = {n for n in range(n0) if groups[n] == "stock" and not book.assets[n].get("is_etf")}
            weights = preserve(start / total, weights, mine, fixed, cash)
        q = to_quantities(unit, weights, total, cash, trade)
        after = portfolio_risk(q * unit / total, book.sigmas, book.corr, total)
        return _Plan(book, steps, q, unit, after, picked, unplaced, benchmark, mode)

    # 자산 한도의 '5개'는 응답 행 수다(명세서 3.6). 붙인 카드·기준 채권과 새 원화 현금 행은 돈이 들어가 행으로
    # 나갈 때만 센다: 그 행까지 5개면 조정안을 그대로 evaluate에 넣었을 때 자산 한도를 보기 때문이다
    check_assets = len(holdings) >= 5
    plan = build(check_assets)
    new_rows = int(np.sum(plan.q[n0:] > 0)) + int(added_cash and plan.q[cash] > 0)
    if not check_assets and len(holdings) + new_rows >= 5:
        check_assets = True
        plan = build(check_assets)

    book, q, unit = plan.book, plan.q, plan.unit
    values_after = q * unit
    start = np.pad(values, (0, len(book.values) - len(values)))
    weights_before = start / p.total
    rows = []
    # 명세서 4.3: 원화 현금 행이 없었으면 제안 현금이 생길 때만 끝에 새 행으로 낸다. 붙인 칸도 0주면 내지 않는다
    show_new_cash = added_cash and q[cash] > 0
    for n, a in enumerate(book.assets):
        if (added_cash and n == cash and not show_new_cash) or (n >= n0 and q[n] <= 0):
            continue
        row = ({"cash_currency": a["cash_currency"], "currency": a["currency"]} if "cash_currency" in a
               else {f: a[f] for f in ("market", "symbol", "name", "currency", "is_etf", "asset_class")})
        row.update(weight_before=float(weights_before[n]), weight_after=float(values_after[n] / total),
                   quantity_before=0 if n >= n0 else _request_number(a["quantity"]),
                   # 추가 투자에서 그대로 둔 행은 소수 6자리로 자르지 않는다. 자르면 가진 수량이 줄어든 것으로 나온다
                   quantity_after=_request_number(q[n]) if new_money and n < n0 and q[n] == a["quantity"] else _number(q[n]),
                   diff_krw=round(values_after[n] - start[n]))
        rows.append(row)

    after = plan.after
    after_alloc = current_allocation(values_after, book.groups)
    remaining = warnings(after, book.assets, book.ids, profile, alloc.target_sigma, check_assets=check_assets)
    for item in remaining:
        if item["type"] == "sigma_over_target":
            # 설계 4.4 4번: 강제로 줄이지 않고 위험 기여가 큰 자산 3개를 짚는다
            item["top"] = [_ident(book.assets[k]) for k in np.argsort(-after.risk_share)[:3]
                           if after.risk_share[k] > 0]
    remaining += allocation_off(after_alloc, alloc.applied)
    risky_rows = [{"market": a["market"], "symbol": a["symbol"], "name": a["name"], **risky[a["instrument_id"]]}
                  for a in p.assets if a.get("instrument_id") in risky]
    picked_cards = [{**{k: v for k, v in c.items() if not k.startswith("_")},
                     "quantity": _number(q[c["_cell"]]), "amount_krw": round(values_after[c["_cell"]])}
                    for c in plan.cards if q[c["_cell"]] > 0]
    picked_keys = {(c["market"], c["symbol"]) for c in picked_cards}
    group_of = np.array(book.groups)
    fill = {g: max(0, round(float(values_after[group_of == g].sum() - start[group_of == g].sum()))) for g in GROUPS}

    methods = sorted({a["forecast_method"] for a in book.assets if a.get("forecast_method")})
    group_methods = list(p.groups.methods)
    card_methods = sorted({c["_method"] for c in plan.cards} | {c["_rec"] for c in plan.cards})
    # 명세서 1절 방법 기록: 카드 묶음 비중을 1/σ에서 ERC로 바꿨으므로 카드를 담은 응답에 표시한다(3.5)
    if plan.cards:
        card_methods.append("erc@1")
    # 명세서 4.3: 새로 생긴 현금 행과 기준 채권 ETF도 대체 묶음이라 sector_fallback이 붙는다
    if (show_new_cash or plan.benchmark) and "sector_fallback" not in group_methods:
        group_methods.append("sector_fallback")
    payload = alloc.payload()
    return {
        "as_of": p.meta["as_of"],
        "method": "+".join([*methods, "lw@1", *group_methods, *card_methods]),
        "steps": plan.steps,
        "nothing_to_do": not plan.steps and not risky_rows and not remaining,
        "unresolved": bool(remaining),
        "remaining": remaining,
        "allocation": {"base": payload["base"], "applied": payload["applied"], "before": payload["current"],
                       "after": after_alloc, "sentiment": payload["sentiment"],
                       "market_share": payload["market_share"]},
        "target_sigma": alloc.target_sigma,
        "fill": fill,
        "fill_mode": plan.fill_mode,
        "cards": picked_cards,
        "alternatives": [{k: v for k, v in _card_info(r, None).items() if not k.startswith("_")}
                         for r in ranked if (r.cand.market, r.cand.symbol) not in picked_keys][:LIMIT],
        "unplaced": plan.unplaced,
        "risky": risky_rows,
        "before": _summary(before, ids),
        "after": _summary(after, book.ids),
        "assets": rows,
    }


def _bundle_cards(book: _Book, ranked: list[Ranked], chosen: list[Ranked] | None, loader: "_Candidates", left: float,
                  profile, check_assets: bool) -> tuple[list[dict], float]:
    """조정안 1단계의 카드 묶음(설계 2026-12-15 4.2): 고른 카드에 left를 위험 기여가 같아지는 비중(ERC)으로 먼저 나누고(split)
    고른 순서대로 담는다. 담은 카드와 남은 금액을 돌려준다."""
    seen = {}

    def feasible(r: Ranked):
        # 카드를 넣기 전 장부로 본다. 아무 카드도 넣지 않은 장부에서 담을 수 없는 후보는 고르지 않는다
        if id(r) not in seen:
            got = loader.get(r)
            ok = None
            if got is not None and got[0]["sigma"] > 0:
                a, rets = got
                jc = joint_corr(book.corr, book.returns, rets)
                if jc is not None and bundle_card(book.values, book.cash, np.append(book.sigmas, a["sigma"]), jc,
                                                  [*book.ids, r.cluster_id], a["value_krw"], profile, check_assets,
                                                  left) is not None:
                    ok = (r, a, rets)
            seen[id(r)] = ok
        return seen[id(r)]

    cap = profile.card_cap * float(book.values.sum())
    room = left

    def fits(r: Ranked):
        # 앞 칸 카드의 한 주 값을 떼고 남은 돈으로 한 주를 못 사면 그 칸의 다음 후보를 본다(설계 4.1 '담을 수 없을 때').
        # 고른 카드마다 한 주는 살 수 있어 split이 0주를 내지 않는다. 0주가 나면 다시 고르던 반복은 앞서 담긴
        # 대표까지 탈락시켰다(리뷰 지적)
        nonlocal room
        got = feasible(r)
        if got is None or got[1]["value_krw"] > min(room, cap):
            return None
        room -= got[1]["value_krw"]
        return got

    # 사용자가 고른 카드는 다시 고르지 않는다. 한 주씩 다 살 돈이 없으면 split이 0주를 내고 그 카드는 빠진다
    cards = select(ranked, fits) if chosen is None else [x for x in map(feasible, chosen) if x is not None]
    weights = []
    if cards:
        # 카드끼리 상관은 보유 자산과 같은 읽기(156주 Ledoit-Wolf)로 낸다. 짧은 이력 카드는 0.3으로 채워진다
        corr = correlation(pd.concat([rets.rename(k) for k, (_, _, rets) in enumerate(cards)], axis=1))
        weights = erc_weights([a["sigma"] for _, a, _ in cards], corr)
    q = split(left, weights, [a["value_krw"] for _, a, _ in cards], [cap] * len(cards))

    picked = []
    for (r, a, rets), n in zip(cards, q):
        if n == 0:
            continue
        jc = joint_corr(book.corr, book.returns, rets)
        if jc is None:
            continue
        # 누적 한도 검사는 앞서 담은 카드를 넣은 장부로 한다. 걸리면 덜 담고, 덜 담긴 금액은 가진 주식 늘리기로 간다(정한 것 10번)
        got = bundle_card(book.values, book.cash, np.append(book.sigmas, a["sigma"]), jc, [*book.ids, r.cluster_id],
                          a["value_krw"], profile, check_assets, n * a["value_krw"])
        if got is None:
            continue
        left -= got.amount
        picked.append({**_card_info(r, a), "_cell": book.add(a, rets, jc, r.cluster_id, "stock", got.amount)})
    return picked, left


def _load_one(market: str, symbol: str) -> tuple[dict, pd.Series] | None:
    try:
        loaded, meta = load_assets([{"market": market, "symbol": symbol, "quantity": 1}])
    except (ValidationError, Unavailable):
        return None
    return loaded[0], meta["returns"][0]


def _add_benchmark(book: _Book, need: float, shares: dict, etfs: dict, group: str,
                   us_rest: float = 0.0) -> tuple[float, bool, float]:
    """기준 ETF(채권은 BOND_ETF, 주식은 지수 ETF INDEX_ETF)에 need를 시장 몫대로 담는다(명세서 3.6 1번).
    못 담은 금액, 새 행을 붙였는지, 미국 지수 몫 중 SPY 정수 주 밖 자투리(_add_us_remainder가 담는다)를 돌려준다.
    us_rest는 앞서 부른 때의 자투리다. 이번 미국 몫과 합쳐 SPY 정수 주를 다시 센다(미국 몫이 없으면 그대로 돌려준다)."""
    markets = [m for m in ("kr", "us") if shares.get(m, 0) > 0]
    weight = sum(shares[m] for m in markets)
    left, added, rest = need, False, us_rest
    for m in markets:
        amount = need * shares[m] / weight
        got = _load_one(m, etfs[m])
        if group == "stock" and m == "us":
            # 명세서 3.6 1번: SPY는 정수 주만 담는다. 자투리를 그대로 두면 정수 주로 맞출 때 원화 현금에 남아
            # 소액 포트폴리오의 주식 비율이 10%p 넘게 모자랐다(SPY 1.37주어치 → 1주)
            amount, left = amount + rest, left + rest
            whole = 0.0 if got is None else math.floor(amount / got[0]["value_krw"] + 1e-9) * got[0]["value_krw"]
            rest, left, amount = amount - whole, left - (amount - whole), whole
        if got is None or amount <= 0:
            # 기준 ETF 시세가 없으면 그 금액은 원화 현금에 남는다(unplaced)
            continue
        new = _place(book, got, amount, group)
        if new is not None:
            added |= new
            left -= amount
    return left, added, rest


def _add_us_remainder(book: _Book, rest: float) -> tuple[float, bool]:
    """SPY 정수 주 밖 자투리를 국내 상장 S&P 500 ETF(360750)에 담는다(명세서 3.6 1번). 360750 한 주보다 작거나 붙이지 못하면
    SPY에 두어 반올림에 맡긴다. 채권 기준 ETF 뒤에 부른다: 360750은 SPY와 거의 같은 열이라 먼저 붙이면 뒤에 붙는 채권 ETF의
    상관행렬이 양의 준정부호를 벗어나 빠졌다(실데이터 5천만 원 hybrid에서 AGG 750만 원이 현금에 남음)."""
    for market, symbol in (US_INDEX_FALLBACK, ("us", INDEX_ETF["us"])):
        got = _load_one(market, symbol)
        if got is None or ((market, symbol) == US_INDEX_FALLBACK and got[0]["value_krw"] > rest):
            continue
        new = _place(book, got, rest, "stock")
        if new is not None:
            return 0.0, new
    return rest, False


def _place(book: _Book, got: tuple[dict, pd.Series], amount: float, group: str) -> bool | None:
    """기준 ETF 한 칸에 amount를 담는다. 이미 있는 행(가진 행이나 이번에 붙인 행)이면 그 행을 늘린다(같은 자산이 두 행이면
    편집 표에 반영할 때 겹친다). 새 행을 붙였으면 True, 있는 행을 늘렸으면 False, 상관을 못 구해 못 담았으면 None."""
    a, rets = got
    held = next((n for n, b in enumerate(book.assets) if (b.get("market"), b.get("symbol"))
                 == (a["market"], a["symbol"])), None)
    if held is not None:
        book.values[held] += amount
        book.values[book.cash] -= amount
        return False
    jc = joint_corr(book.corr, book.returns, rets)
    if jc is None:
        return None
    book.add(a, rets, jc, fallback_group(a)[0], group, amount)
    return True


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([CurationThrottle])
def curation(request):
    s = EvaluateSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    key = s.validated_data.get("risk_profile") or getattr(request.user, "risk_profile", None) or "neutral"
    try:
        return Response(curate_holdings(s.validated_data["holdings"], key, base_allocation(request.user, key)))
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


class _Candidates:
    """줄 선 후보의 (자산, 주간 수익률). 큐레이션과 조정안 카드 묶음이 같이 쓴다."""

    def __init__(self, ranked: list[Ranked]):
        self.ranked = ranked
        self.loaded: dict[int, tuple[dict, object] | None] | None = None

    def get(self, r: Ranked) -> tuple[dict, object] | None:
        """시세가 없어 못 읽은 후보는 None."""
        if self.loaded is None:
            # 줄 선 후보는 많아야 24개(2시장 × 4칸 × 3개, 설계 2026-12-15 4.1)라 처음 부를 때 한 번에 읽는다
            ranked = self.ranked
            assets, meta, keep = _load_candidates(
                [{"market": x.cand.market, "symbol": x.cand.symbol, "quantity": 1} for x in ranked])
            self.loaded = {id(x): None for x in ranked}
            self.loaded.update({id(ranked[k]): (assets[col], meta["returns"][col]) for col, k in enumerate(keep)})
        return self.loaded[id(r)]


def _card_info(r: Ranked, asset: dict | None) -> dict:
    """카드·대체 후보의 공통 칸. asset이 없으면(읽지 않은 대체 후보) 이름·가격을 뺀다."""
    c = r.cand
    info = {"market": c.market, "symbol": c.symbol, "cluster_id": c.cluster_id, "cluster_name": c.cluster_name,
            "style_name": c.branch_name, "score": r.score, "grade": r.grade,
            "recommend": r.recommend, "_method": c.method, "_rec": r.recommend["method"]}
    if asset is not None:
        info.update(name=asset["name"], price=asset["price"])
    return info


def curate_holdings(holdings: list[dict], profile_key: str, base: dict | None = None) -> dict:
    """명세서 3.5 큐레이션과 4.3의 응답. Unavailable·ValidationError는 부르는 쪽이 처리한다."""
    profile = PROFILES[profile_key]
    p = _prepare(holdings)
    target = _allocation(p, base or dict(TEMPLATES[profile_key]), profile).target_sigma
    risk_before = portfolio_risk(p.weights, p.sigmas, p.corr, p.total)
    sigma_before = risk_before.sigma_p
    values = p.weights * p.total
    cash = next((n for n, a in enumerate(p.assets) if a.get("cash_currency") == "KRW"), None)
    held = {(a["market"], a["symbol"]) for a in p.assets if "market" in a}
    ranked = ranked_candidates(held_exclusions(p.groups.ids, risk_before.risk_share, profile.cluster_limit), held,
                               profile)
    # 자산 한도의 '5개'(명세서 3.6)는 후보를 넣은 뒤의 행 수로 센다
    check_assets = len(holdings) + 1 >= 5
    loader = _Candidates(ranked)

    def try_card(r: Ranked) -> dict | None:
        got = loader.get(r)
        if got is None:
            return None
        a, returns = got
        corr = joint_corr(p.corr, p.meta["returns"], returns)
        if corr is None:
            return None
        sized = size_card(values, cash, np.append(p.sigmas, a["sigma"]), corr, [*p.groups.ids, r.cluster_id],
                          a["value_krw"], profile, check_assets, sigma_before, target)
        if sized is None:
            return None
        return {
            **_card_info(r, a), "currency": a["currency"], "parent_id": r.cand.parent_id,
            "parent_name": r.cand.parent_name, "quantity": sized.quantity, "amount_krw": round(sized.amount), "cash_used_krw": round(sized.cash_used),
            "new_money_krw": round(sized.amount) - round(sized.cash_used), "weight": sized.weight,
            "sigma_after": sized.sigma_after, "_forecast": a["forecast_method"],
        }

    chosen = select(ranked, try_card)
    over_target = sigma_before > target * TARGET_MARGIN + TOL
    # 설계 4.5: '현금을 먼저'(cash_first)가 가리키던 같은 비율 줄이기가 없어졌다. 남은 현금은 조정안의 비율 맞추기가 정한다
    empty_reason = None if chosen else "none_found"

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


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([EvaluateThrottle])
def allocation_preview(request):
    """설계 4.6: '내 정보'에서 저장 전 비율로 적용 비율과 목표를 미리 본다."""
    q = AllocationQuerySerializer(data=request.query_params)
    q.is_valid(raise_exception=True)
    key = q.validated_data.get("risk_profile") or getattr(request.user, "risk_profile", None) or "neutral"
    ratios = q.validated_data.get("ratios")
    base = {g: ratios[g] / 100 for g in GROUPS} if ratios else base_allocation(request.user, key)
    assets, values = [], np.zeros(0)
    portfolio = (pick_portfolio(request.user, request.query_params.get("portfolio"))
                 if request.user.is_authenticated else None)
    if portfolio is not None:
        rows = [{"cash_currency": h.cash_currency, "quantity": h.quantity} if h.cash_currency
                else {"market": h.instrument.market, "symbol": h.instrument.symbol, "quantity": h.quantity}
                for h in portfolio.holdings.select_related("instrument")]
        try:
            assets, _ = load_assets(rows) if rows else ([], None)
        except (Unavailable, ValidationError):
            # 시장 몫만 쓰므로 저장 포트폴리오를 못 읽으면 반반으로 미리 본다
            assets = []
        values = np.array([a["value_krw"] for a in assets], dtype=float)
    try:
        alloc = _allocation_for(assets, values, base, PROFILES[key])
    except Unavailable:
        return Response({"detail": "배치 결과가 아직 없습니다."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    body = alloc.payload()
    return Response({"applied": body["applied"], "target_sigma": alloc.target_sigma, "sentiment": body["sentiment"],
                     "market_share": body["market_share"]})
