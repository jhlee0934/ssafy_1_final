"""상관 반영 리스크 패리티(ERC) 비중 배분 및 2단계 집중 완화 안전장치(JMC-93).

설계·계획서: docs/superpowers/plans/2026-12-20-multifactor-erc-backtest.md 2.3~2.4절.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize

from risk.calc import TOL, group_risk_share, portfolio_risk
from risk.profiles import Profile

CUT = 0.95
# 2.4절: 한도의 90% 이상에 이미 도달한 자산·묶음은 2단계 집중 완화 수신 후보에서 제외한다
SAFE_HEADROOM = 0.90


def erc_weights(sigmas: Sequence[float], corr: np.ndarray) -> np.ndarray:
    """Spinu(2013) 볼록 최적화로 위험 기여도 w_i (Σw)_i 가 균등한 비중 w (Σw=1, w>0)를 구한다.

    공분산이 비정상(비양정치·0 분산)이거나 수렴하지 않으면 1/σ 역비중으로 폴백한다.
    """
    s = np.asarray(sigmas, dtype=float)
    n = len(s)
    if n == 0:
        return np.zeros(0, dtype=float)
    if n == 1:
        return np.ones(1, dtype=float)
    inv = np.where(s > TOL, 1.0 / np.maximum(s, TOL), 0.0)
    fallback = inv / inv.sum() if inv.sum() > TOL else np.full(n, 1.0 / n)

    c = np.asarray(corr, dtype=float)
    if c.shape != (n, n) or not np.all(np.isfinite(c)) or np.any(s <= TOL):
        return fallback
    cov = np.outer(s, s) * c
    cov = 0.5 * (cov + cov.T)
    eig_min = float(np.linalg.eigvalsh(cov).min())
    if eig_min <= 1e-12:
        # 미세 수치 오차는 대각 릿지로 안정화하고, 심하게 비정상이면 1/σ 폴백
        if eig_min < -1e-6:
            return fallback
        cov = cov + np.eye(n) * (1e-10 - eig_min)

    # Spinu(2013): min_{x>0} 0.5 x^T Σ x - (1/n) Σ ln(x_i) → (Σx)_i = 1/(n x_i) → x_i (Σx)_i = 1/n
    b = 1.0 / n

    def obj_and_grad(x: np.ndarray) -> tuple[float, np.ndarray]:
        sx = cov @ x
        val = 0.5 * float(x @ sx) - b * float(np.sum(np.log(x)))
        grad = sx - b / x
        return val, grad

    x0 = fallback / math.sqrt(max(float(fallback @ cov @ fallback), 1e-12))
    res = minimize(
        obj_and_grad,
        x0,
        method="L-BFGS-B",
        jac=True,
        bounds=[(1e-10, None)] * n,
        options={"ftol": 1e-14, "gtol": 1e-12, "maxiter": 500},
    )
    if not res.success or not np.all(np.isfinite(res.x)) or np.any(res.x <= 0):
        return fallback
    return res.x / float(np.sum(res.x))


def split_fractional(
    budget: float,
    weights: Sequence[float],
    caps: Sequence[float],
) -> list[float]:
    """정수 주 제약 없이 budget을 비중(weights)과 card_cap 상한(caps)에 맞춰 연속 원화 금액으로 배분한다."""
    n = len(weights)
    if n == 0 or budget <= TOL:
        return [0.0] * n
    w = [max(float(x), 0.0) for x in weights]
    target, free, rest = [0.0] * n, set(range(n)), float(budget)
    while free:
        wsum = sum(w[i] for i in free)
        if wsum <= TOL:
            break
        over = {i for i in free if rest * w[i] / wsum > caps[i]}
        if not over:
            for i in free:
                target[i] = rest * w[i] / wsum
            break
        for i in over:
            target[i] = float(caps[i])
            rest -= float(caps[i])
        free -= over
    return target


def split_by_weights(
    budget: float,
    weights: Sequence[float],
    prices: Sequence[float],
    caps: Sequence[float],
) -> list[int]:
    """임의의 양수 비중(ERC 또는 1/σ)으로 budget을 card_cap·정수 주 제약 하에 나눈다(curation.split과 같은 반올림)."""
    n = len(weights)
    if n == 0 or budget <= TOL:
        return [0] * n
    target = split_fractional(budget, weights, caps)

    ok = [i for i in range(n) if prices[i] <= caps[i] + 1e-9]
    q = [1 if i in ok and sum(prices[j] for j in ok) <= budget + 1e-9 else 0 for i in range(n)]
    left = budget - sum(q[i] * prices[i] for i in range(n))
    for i in sorted(range(n), key=lambda i: (-prices[i], i)):
        extra = math.floor(max(0.0, min(target[i], caps[i], q[i] * prices[i] + left) - q[i] * prices[i]) / prices[i] + 1e-9)
        q[i] += extra
        left -= extra * prices[i]
    while True:
        room = [i for i in range(n) if prices[i] <= left + 1e-9 and (q[i] + 1) * prices[i] <= caps[i] + 1e-9]
        if not room:
            return q
        i = max(room, key=lambda i: (target[i] - q[i] * prices[i], -i))
        q[i] += 1
        left -= prices[i]


@dataclass
class Step:
    weights: np.ndarray
    ran: bool


def _worst(weights, sigmas, corr, ids, profile: Profile, check_assets: bool) -> tuple[list[int] | None, float]:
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


def safe_concentrate(
    weights: np.ndarray,
    sigmas: np.ndarray,
    corr: np.ndarray,
    ids: list[str],
    cash: int,
    profile: Profile,
    check_assets: bool,
    groups: list[str],
    risky_idx: Sequence[int] = (),
    fallback_idx: Sequence[int] = (),
    max_iter: int = 50,
) -> Step:
    """2.4절: 한도 초과 묶음·자산을 5%씩 줄이되, 위험 종목이나 한도 90% 이상 근접 종목에는 옮기지 않는다.

    안전한 보유 주식 수신처가 없으면 fallback_idx(지수 ETF 등, 있으면) 또는 원화 현금(cash)으로 보낸다.
    """
    risky_set = set(risky_idx)
    fb_set = set(fallback_idx)
    w, ran = weights.astype(float).copy(), False
    target, excess = _worst(w, sigmas, corr, ids, profile, check_assets)
    for _ in range(max_iter):
        if target is None:
            break
        target = [n for n in target if groups[n] != "cash"]
        if not target:
            break
        cur_shares = portfolio_risk(w, sigmas, corr, 1.0).risk_share
        cur_groups = group_risk_share(cur_shares, ids)
        cut = w.copy()
        for g in {groups[n] for n in target}:
            mine = [n for n in target if groups[n] == g]
            # 안전한 수신 후보: 같은 자산군, 비현금, 비타깃, 비위험 종목, 자산·묶음 한도 90% 미만
            others = [
                n for n in range(len(w))
                if groups[n] == g
                and n != cash
                and n not in target
                and n not in risky_set
                and (not check_assets or cur_shares[n] < SAFE_HEADROOM * profile.asset_limit)
                and cur_groups.get(ids[n], 0.0) < SAFE_HEADROOM * profile.cluster_limit
            ]
            freed = cut[mine].sum() * (1.0 - CUT)
            cut[mine] *= CUT
            pool = w[others].sum()
            if pool > TOL:
                cut[others] += freed * w[others] / pool
            else:
                # 안전한 보유 주식이 없으면 fallback_idx(지수 ETF 등) 중 같은 자산군으로, 없으면 현금으로
                fb = [n for n in fb_set if groups[n] == g and n not in target]
                if fb:
                    fb_pool = w[fb].sum()
                    if fb_pool > TOL:
                        cut[fb] += freed * w[fb] / fb_pool
                    else:
                        cut[fb] += freed / len(fb)
                else:
                    cut[cash] += freed
        next_target, next_excess = _worst(cut, sigmas, corr, ids, profile, check_assets)
        if next_target is not None and next_excess >= excess - TOL:
            break
        w, target, excess, ran = cut, next_target, next_excess, True
    return Step(w, ran)
