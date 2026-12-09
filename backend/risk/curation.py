"""큐레이션 계산(명세서 3.5 큐레이션, 설계 6.3). 비중·σ·수익률만 받아 DB 없이 시험한다.
후보 읽기는 risk.candidates, 응답 조립은 risk.views."""
import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from risk.calc import TOL, correlation, group_risk_share, portfolio_risk
from risk.profiles import Profile

# 설계 6.3 고르기 8번: 카드는 5장까지
LIMIT = 5
# 설계 6.3 수량 1번: 목표 변동성에 예측 오차 여유를 둔다
TARGET_MARGIN = 0.95
# 설계 6.1: 가격 변동은 포트폴리오 σ_p에 이미 들어 있어 빼고 하락·유동성·재무만 본다
REC_RISK_WEIGHTS = (0.25, 0.25, 0.5)
# 목표를 넘은 포트폴리오의 카드가 낮춰야 하는 최소 σ_p. 화면은 위험도를 소수 첫째 자리(0.1%p)로 써서 이보다 작게
# 줄면 '38.3% → 38.3%'로 보이고, 실제 데이터에서 1~2주짜리 그런 카드가 더 나은 후보의 자리를 차지했다(JMC-57)
MIN_DROP = 0.001


def rec_risk_score(s_drawdown, s_liquidity, s_financial, s_event) -> float | None:
    """추천용 위험 점수(설계 6.1). 명세서 3.2 총점처럼 값이 있는 갈래의 비중만으로 나누고 희석성 페널티를 더한다."""
    pairs = [(v, w) for v, w in zip((s_drawdown, s_liquidity, s_financial), REC_RISK_WEIGHTS) if v is not None]
    if not pairs:
        return None
    mean = sum(v * w for v, w in pairs) / sum(w for _, w in pairs)
    return min(100.0, mean + (s_event or 0.0))


def joint_corr(corr_held: np.ndarray, returns: pd.DataFrame, cand_returns: pd.Series) -> np.ndarray | None:
    """보유 자산(열 0..n-1) + 후보의 상관. 양의 준정부호가 아니면 σ를 믿을 수 없어 None(그 후보는 뺀다)."""
    n = returns.shape[1]
    # 후보 행만 '보유 + 그 후보'로 구한다. 후보 전체를 한 행렬에 넣으면 공통 구간이 줄고 수축이 커진다
    corr = correlation(pd.concat([returns, cand_returns.rename(n).to_frame()], axis=1))
    # 후보의 빈 주로 공통 구간이 52주 아래가 되면 보유 상관까지 0.3으로 채워져 효과가 부풀므로, 보유 블록은
    # evaluate 값을 그대로 쓴다(MR 리뷰). 그러면 sigma_before와 같은 기준에서 후보 효과만 비교한다
    corr[:n, :n] = corr_held
    if np.linalg.eigvalsh(corr).min() < -1e-9:
        return None
    return corr


def amount_for_weight(values: np.ndarray, cash: int | None, w: float) -> float:
    """편입 후 후보 비중이 w가 되는 원화 금액. 설계 6.3: 원화 현금에서 먼저 쓰고 모자란 몫은 새로 넣는 돈이다."""
    total = float(values.sum())
    krw = float(values[cash]) if cash is not None else 0.0
    if w * total <= krw:
        return w * total
    return w * (total - krw) / (1 - w)


@dataclass
class Mix:
    weights: np.ndarray  # 보유 자산 n개 + 후보(끝)
    total: float
    cash_used: float


def mix(values: np.ndarray, cash: int | None, amount: float) -> Mix:
    v = values.astype(float).copy()
    used = 0.0
    if cash is not None:
        used = min(amount, float(v[cash]))
        v[cash] -= used
    total = float(v.sum()) + amount
    return Mix(np.append(v, amount) / total, total, used)


def max_weight(ok: Callable[[float], bool], cap: float, tol: float = 1e-4) -> float:
    """ok가 참인 [0, cap]의 가장 큰 비중. ok(0)은 참이라고 본다(넣기 전 포트폴리오가 기준선 안이다)."""
    if ok(cap):
        return cap
    lo, hi = 0.0, cap
    while hi - lo > tol:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def min_sigma_weight(sigma_at: Callable[[float], float], cap: float, kink: float | None = None,
                     tol: float = 1e-4) -> float:
    """[0, cap]에서 σ_p를 가장 낮추는 비중. kink는 원화 현금을 다 쓰는 비중이다. 비중이 w에 대해 kink 앞(현금을 씀)과
    뒤(기존 자산이 희석됨)에서 서로 다른 일차식이라 σ_p는 각 구간 안에서만 볼록하다. 구간마다 삼분 탐색해 더 낮은 쪽을 쓴다."""
    def search(lo, hi):
        while hi - lo > tol:
            m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
            lo, hi = (lo, m2) if sigma_at(m1) < sigma_at(m2) else (m1, hi)
        return (lo + hi) / 2

    edges = [0.0, *([kink] if kink is not None and 0 < kink < cap else []), cap]
    return min((search(a, b) for a, b in zip(edges, edges[1:])), key=sigma_at)


@dataclass
class Sized:
    quantity: int
    amount: float
    cash_used: float
    weight: float
    sigma_after: float


def limits_ok(weights: np.ndarray, sigmas: np.ndarray, corr: np.ndarray, ids: list[str], values: np.ndarray,
              profile: Profile, check_assets: bool, base_shares: np.ndarray, base_group: dict[str, float]) -> bool:
    """후보(끝 칸)를 넣은 weights가 묶음·자산 한도를 지키는지. values·base_shares·base_group은 넣기 전 보유 n개."""
    # 넣은 뒤 위험 자산 묶음이 2개 이하면 어느 묶음이든 위험의 절반 이상이라 묶음·자산 한도를 지킬 수 없다. 자산 5개
    # 미만에서 자산 한도를 보지 않는 것(명세서 3.6)과 같은 이유로 σ 기준선만 본다(명세서 3.5 큐레이션 8번)
    if len({g for g, v in zip(ids, values) if v > 0 and g != "asset-cash"} | {ids[-1]}) <= 2:
        return True
    r = portfolio_risk(weights, sigmas, corr, 1.0)
    # 넣기 전부터 한도를 넘은 자산·묶음은 넣은 뒤 더 커지지만 않으면 통과다. 아니면 집중 경고가 있는 포트폴리오에는
    # 어떤 카드도 나오지 않는다(JMC-57 계획 '정한 것' 2번)
    if any(s > max(profile.cluster_limit, base_group.get(g, 0.0)) + TOL
           for g, s in group_risk_share(r.risk_share, ids).items()):
        return False
    asset_limits = np.append(np.maximum(profile.asset_limit, base_shares), profile.asset_limit)
    return not (check_assets and np.any(r.risk_share > asset_limits + TOL))


def _base(values, sigmas, corr, ids):
    n = len(values)
    base = portfolio_risk(values / values.sum(), sigmas[:n], corr[:n, :n], 1.0)
    return base.risk_share, group_risk_share(base.risk_share, ids[:n])


def size_card(values: np.ndarray, cash: int | None, sigmas: np.ndarray, corr: np.ndarray, ids: list[str],
              price_krw: float, profile: Profile, check_assets: bool, sigma_before: float,
              target_sigma: float) -> Sized | None:
    """설계 6.3 수량: 이 후보만 넣었을 때 기준선을 지키는 주식 수. sigmas·corr·ids는 보유 n개 + 후보(끝)."""
    base_shares, base_group = _base(values, sigmas, corr, ids)

    def risk(weights):
        return portfolio_risk(weights, sigmas, corr, 1.0)

    def within(weights, check_sigma: bool) -> bool:
        if check_sigma and risk(weights).sigma_p > target_sigma * TARGET_MARGIN + TOL:
            return False
        return limits_ok(weights, sigmas, corr, ids, values, profile, check_assets, base_shares, base_group)

    def weights_at(w):
        return mix(values, cash, amount_for_weight(values, cash, w)).weights

    # 목표 × 0.95를 이미 넘었으면 기준선 탐색이 0주만 낸다. 그때는 σ_p를 가장 낮추는 비중을 쓴다(설계 6.3, 계획 1번)
    over = sigma_before > target_sigma * TARGET_MARGIN + TOL
    if over:
        kink = float(values[cash] / values.sum()) if cash is not None else None
        w = min_sigma_weight(lambda w: risk(weights_at(w)).sigma_p, profile.card_cap, kink)
    else:
        w = max_weight(lambda w: within(weights_at(w), True), profile.card_cap)
    # 34.0이 33.999999로 계산돼 한 주가 빠지지 않게 아주 작은 여유를 둔다(proposal.to_quantities와 같다)
    quantity = math.floor(amount_for_weight(values, cash, w) / price_krw + 1e-9)
    if quantity <= 0:
        return None
    m = mix(values, cash, quantity * price_krw)
    sigma_after = risk(m.weights).sigma_p
    # 묶음·자산 위험 기여는 비중에 단조가 아니어서 내림한 끝점을 다시 본다(설계 8절)
    ok = (sigma_after <= sigma_before - MIN_DROP and within(m.weights, False)) if over else within(m.weights, True)
    if not ok:
        return None
    return Sized(quantity, quantity * price_krw, m.cash_used, float(m.weights[-1]), sigma_after)


def held_exclusions(ids: list[str], contributions: np.ndarray, cluster_limit: float) -> set[str]:
    """후보에서 뺄 보유 묶음: 위험 기여가 군집 한도의 절반 이상인 것만(명세서 3.5 큐레이션 5번)."""
    # 1주만 가진 하위 군집까지 빼면 그 군집의 더 나은 후보가 사라진다. 한도의 절반이면 카드 하나로 넘을 수 있는 거리다
    share = group_risk_share(contributions, ids)
    return {g for g, s in share.items() if s >= 0.5 * cluster_limit}


def select(ordered: list, held_branches: set[str], try_card: Callable[[object], dict | None],
           limit: int = LIMIT, max_tries: int | None = None) -> list[dict]:
    """설계 6.3 고르기 7·8번. 보유하지 않은 가지에서 가지마다 하나, 모자라면 보유한 가지에서 하위 군집마다 하나.
    limit장이 차거나 try_card를 max_tries번 불렀으면 남은 후보는 계산하지 않는다(고르기 9번)."""
    out, tries = [], 0
    for held in (False, True):
        taken = set()
        for c in ordered:
            if len(out) == limit:
                return out
            if (c.branch in held_branches) != held:
                continue
            key = c.cluster_id if held else c.branch
            if key in taken:
                continue
            if tries == max_tries:
                return out
            tries += 1
            card = try_card(c)
            if card is not None:
                taken.add(key)
                out.append(card)
    return out


def bundle_card(values: np.ndarray, cash: int, sigmas: np.ndarray, corr: np.ndarray, ids: list[str], price_krw: float,
                profile: Profile, check_assets: bool, budget: float) -> Sized | None:
    """조정안 카드 묶음의 한 장(설계 4.4 1번): 총액을 고정하고 원화 현금에서 budget 안으로 담는다. 변동성 목표는
    보지 않고(4단계에서 경고만 한다) 묶음·자산 한도와 카드 상한만 지킨다. values 등은 앞서 담은 카드를 포함한다."""
    total = float(values.sum())
    base_shares, base_group = _base(values, sigmas, corr, ids)
    # 원화 현금보다 많이 담으면 mix가 새 돈을 넣어 총액이 바뀐다. budget은 원화 현금 안이지만 한 번 더 막는다
    cap = min(profile.card_cap, budget / total, float(values[cash]) / total)

    def ok(weights):
        return limits_ok(weights, sigmas, corr, ids, values, profile, check_assets, base_shares, base_group)

    w = max_weight(lambda w: ok(mix(values, cash, w * total).weights), cap)
    quantity = math.floor(w * total / price_krw + 1e-9)
    if quantity <= 0:
        return None
    m = mix(values, cash, quantity * price_krw)
    # 묶음·자산 위험 기여는 비중에 단조가 아니어서 내림한 끝점을 다시 본다(size_card와 같다)
    if not ok(m.weights):
        return None
    return Sized(quantity, quantity * price_krw, m.cash_used, float(m.weights[-1]),
                 portfolio_risk(m.weights, sigmas, corr, 1.0).sigma_p)
