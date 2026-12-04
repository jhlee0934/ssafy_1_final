"""조정안 계산(명세서 3.6). 비중·σ·상관 배열만 받아 DB 없이 손계산 예시로 시험한다. 응답 조립은 risk.views."""
from dataclasses import dataclass

import numpy as np

from risk.calc import TOL, group_risk_share, portfolio_risk
from risk.profiles import Profile

CUT = 0.95


def rebalance(weights: np.ndarray, sigma_p: float, cash: int, target: float) -> np.ndarray:
    """1단계: 원화 현금 외 비중을 목표 ÷ σ_p배로 줄이고 줄인 몫을 원화 현금 칸(cash)에 더한다."""
    w = weights * (target / sigma_p)
    w[cash] = weights[cash]
    w[cash] += 1.0 - w.sum()
    return w


@dataclass
class Step:
    weights: np.ndarray
    ran: bool


def _worst(weights, sigmas, corr, ids, profile: Profile, check_assets: bool) -> tuple[list[int] | None, float]:
    """한도를 가장 크게 넘는 자산 또는 묶음의 칸들과 그 초과량. 초과량이 같으면 자산이 먼저다(목록 순서)."""
    shares = portfolio_risk(weights, sigmas, corr, 1.0).risk_share
    best, excess = None, TOL
    if check_assets:
        for n, s in enumerate(shares):
            if s - profile.asset_limit > excess:
                best, excess = [n], s - profile.asset_limit
    for g, s in group_risk_share(shares, ids).items():
        if s - profile.cluster_limit > excess:
            best, excess = [n for n, i in enumerate(ids) if i == g], s - profile.cluster_limit
    return best, excess


def concentrate(weights: np.ndarray, sigmas: np.ndarray, corr: np.ndarray, ids: list[str], cash: int,
                profile: Profile, check_assets: bool, max_iter: int = 50) -> Step:
    """2단계: 가장 크게 넘는 대상을 5%(상대)씩 줄여 원화 현금이 아닌 나머지 칸에 비중 비례로 나눈다."""
    w, ran = weights.copy(), False
    target, excess = _worst(w, sigmas, corr, ids, profile, check_assets)
    for _ in range(max_iter):
        if target is None:
            break
        # 원화 현금은 달러 현금과 같은 asset-cash 묶음이지만 σ가 0이라 줄이지 않는다(명세서 3.6 "원화 현금 외")
        target = [n for n in target if n != cash]
        others = [n for n in range(len(w)) if n != cash and n not in target]
        pool = w[others].sum()
        # 위험 자산이 모두 대상 안에 있으면 받을 곳이 없다. 남은 초과는 remaining으로 나간다
        if pool <= 0:
            break
        cut = w.copy()
        freed = cut[target].sum() * (1 - CUT)
        cut[target] *= CUT
        cut[others] += freed * cut[others] / pool
        next_target, next_excess = _worst(cut, sigmas, corr, ids, profile, check_assets)
        # 위험 묶음이 둘뿐이면 한쪽을 줄일수록 다른 쪽이 넘어 번갈아 깎인다. 최대 초과가 줄지 않는 회차는 버리고 멈춘다
        if next_target is not None and next_excess >= excess - TOL:
            break
        w, target, excess, ran = cut, next_target, next_excess, True
    return Step(w, ran)


def to_quantities(unit_krw: np.ndarray, weights: np.ndarray, total: float, cash: int,
                  step: np.ndarray) -> np.ndarray:
    """제안 비중 → 제안 수량. 칸마다 거래 단위(step: 정수 주식 1, 소수 주식 1e-6, 달러 현금 0.01)로 내리고,
    남는 금액은 원화 현금 칸에 둔다(명세서 4.3)."""
    ideal = weights * total / unit_krw
    unit = np.where(step > 0, step, 1.0)
    # 34.0이 33.999999로 계산돼 한 주가 빠지지 않게 아주 작은 여유를 둔다
    q = np.where(step > 0, np.floor(ideal / unit + 1e-9) * unit, ideal)
    q[cash] = 0.0
    left = total - float(q @ unit_krw)
    # 명세서 4.3: 내림이면 0주가 되는 정수 주식 중 0.5주 이상만 1주로 올린다. 비싼 주식이 통째로 사라지지 않게.
    # 2단계 뒤에는 원화 현금이 받은 몫이 없어 남은 돈이 모자랄 수 있으므로, 남은 원화 현금으로 낼 수 있을 때만 올린다
    for n in np.flatnonzero((step == 1) & (q == 0) & (ideal >= 0.5 - 1e-9)):
        if left >= unit_krw[n]:
            q[n], left = 1.0, left - unit_krw[n]
    q[cash] = round(left)
    return q
