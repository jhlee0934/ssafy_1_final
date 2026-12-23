"""조정안 계산(명세서 3.6). 비중·σ·상관 배열만 받아 DB 없이 손계산 예시로 시험한다. 응답 조립은 risk.views."""
from dataclasses import dataclass

import numpy as np

from risk.allocation import current_allocation
from risk.calc import TOL, limit_view, portfolio_risk
from risk.profiles import BAND, Profile

CUT = 0.95
# 명세서 3.6 2번: 자산·묶음 한도의 90%에 이미 닿은 칸은 줄인 몫을 받지 않는다. 받으면 그 칸이 새로 한도를 넘어
# 다음 회차에 다시 깎인다(JMC-93 2차 실험 V1: 편중 시작 한도 위반 −24%, 평균 MDD +1.4%p)
HEADROOM = 0.90
# 2단계가 원화 현금으로 보낼 때 허용 폭 경계에서 남겨 두는 여유. 그 뒤 수량을 정수 주로 맞추면 한 행이 반 주까지
# 움직여, 경계에 붙여 두면 비율 경고가 새로 생긴다(1천만 원에 14만 원 주식이면 반 주 0.7%p)
ROUND_MARGIN = 0.01


@dataclass
class Trim:
    values: np.ndarray
    fill: dict[str, float]
    sold: float
    trimmed: list[str]
    # 쓸 원화가 모자라 못 채운 금액(필요 − 채울 금액). 조정안이 unplaced로 알린다
    short: dict[str, float]


def _cut(values: np.ndarray, idx: list[int], amount: float, weights: np.ndarray) -> None:
    """amount를 idx 칸에서 weights 비례로 덜어낸다(values를 바꾼다). 칸 평가액을 넘는 몫은 남은 칸에
    같은 방식으로 다시 나누고, 남은 칸의 가중치가 모두 0이면 평가액 비례로 바꾼다."""
    active = [n for n in idx if values[n] > TOL]
    while amount > TOL and active:
        w = np.maximum(weights[active], 0.0)
        if w.sum() <= TOL:
            w = values[active].copy()
        take = np.minimum(values[active], amount * w / w.sum())
        values[active] -= take
        amount -= take.sum()
        active = [n for n in active if values[n] > TOL]


def trim(values: np.ndarray, groups: list[str], cash: int, applied: dict[str, float], prev: dict[int, float] | None,
         risk_share: np.ndarray, band: float = BAND) -> Trim:
    """조정안 1단계 앞부분(설계 4.4 1번): 넘치는 주식·채권을 덜어 원화 현금 칸에 더하고, 모자란 자산군의 채울 금액을 낸다.
    prev는 칸 번호 → 직전 from_proposal 스냅숏의 주식 자산군 안 비중, None이면 스냅숏이 없다."""
    v = values.astype(float).copy()
    total = float(v.sum())
    cur = current_allocation(v, groups)
    sold, trimmed = 0.0, []
    # 현금만 폭 밖으로 모자라면 주식·채권이 각각 폭 안이어도 적용 비율을 넘는 몫을 덜어 채운다.
    # 아니면 조정안이 evaluate가 낸 현금 allocation_off를 풀지 못한다(탐욕 구간에서 적용 현금이 오를 때 흔하다)
    cash_short = applied["cash"] - cur["cash"] > band + TOL
    for g in ("stock", "bond"):
        amount = (cur[g] - applied[g]) * total
        if cur[g] - applied[g] <= (TOL if cash_short else band + TOL):
            continue
        idx = [n for n, x in enumerate(groups) if x == g]
        if g == "stock" and prev is not None:
            stock_sum = float(v[idx].sum())
            # 계획 결정 2: 덜고 난 주식 합을 기준으로 해야 되돌린 뒤 비중이 직전 비중과 같아진다
            goal = {n: w * (stock_sum - amount) for n, w in prev.items() if n in idx}
            grown = sorted((n for n in goal if v[n] / stock_sum > prev[n] + TOL),
                           key=lambda n: v[n] / stock_sum - prev[n], reverse=True)
            left = amount
            for n in grown:
                take = min(left, v[n] - goal[n])
                v[n] -= take
                left -= take
            # 남은 몫은 새로 산 종목까지 포함한 주식 전체에서 평가액 비례로 던다
            _cut(v, idx, left, v.copy())
        elif g == "stock":
            # 계획 결정 1: 스냅숏이 없으면 양의 위험 기여에 비례해 던다
            _cut(v, idx, amount, risk_share)
        else:
            _cut(v, idx, amount, v.copy())
        sold += amount
        trimmed.append(g)
    v[cash] += sold
    # 설계 4.4: 현금군은 판 돈을 더하기 전 값으로 세고, 적용 비율을 넘는 몫 중 원화 현금만 쓴다(환전은 제안하지 않는다)
    spend = sold + min(float(values[cash]), max(0.0, cur["cash"] * total - applied["cash"] * total))
    need = {g: (applied[g] - cur[g]) * total for g in ("stock", "bond") if applied[g] - cur[g] > band + TOL}
    scale = min(1.0, spend / sum(need.values())) if need else 1.0
    return Trim(v, {g: x * scale for g, x in need.items()}, sold, trimmed,
                {g: x * (1 - scale) for g, x in need.items()})


def grow(values: np.ndarray, idx: list[int], amount: float, cash: int) -> np.ndarray | None:
    """idx 칸을 평가액 비례로 amount만큼 늘리고 원화 현금 칸에서 뺀다. 늘릴 칸이 없으면 None."""
    base = values[idx].sum() if idx else 0.0
    if base <= TOL:
        return None
    v = values.astype(float).copy()
    v[idx] += amount * values[idx] / base
    v[cash] -= amount
    return v


@dataclass
class Step:
    weights: np.ndarray
    ran: bool


def _worst(weights, sigmas, corr, ids, profile: Profile, check_assets: bool) -> tuple[list[int] | None, float]:
    """한도를 가장 크게 넘는 자산 또는 묶음의 칸들과 그 초과량. 초과량이 같으면 자산이 먼저다(목록 순서).
    지수 ETF 칸·묶음은 한도 대상이 아니라 고르지 않는다(명세서 3.6)."""
    shares, group_shares = limit_view(portfolio_risk(weights, sigmas, corr, 1.0).risk_share, ids)
    best, excess = None, TOL
    if check_assets:
        for n, s in enumerate(shares):
            if s - profile.asset_limit > excess:
                best, excess = [n], s - profile.asset_limit
    for g, s in group_shares.items():
        if s - profile.cluster_limit > excess:
            best, excess = [n for n, i in enumerate(ids) if i == g], s - profile.cluster_limit
    return best, excess


def concentrate(weights: np.ndarray, sigmas: np.ndarray, corr: np.ndarray, ids: list[str], cash: int,
                profile: Profile, check_assets: bool, groups: list[str], risky: set[int] = frozenset(),
                applied: dict[str, float] | None = None, max_iter: int = 50) -> Step:
    """2단계: 가장 크게 넘는 대상을 5%(상대)씩 줄여 같은 자산군의 다른 칸(원화 현금 제외)에 비중 비례로 나눈다.
    위험 종목(risky, 칸 번호)과 한도의 90%에 닿은 칸은 받지 않는다. 그래서 받을 칸이 모두 빠지면 원화 현금 칸이
    받되, 자산군 비율이 적용 비율(applied, 없으면 시작 비율)에서 허용 폭 안에 남는 데까지만 받는다. 같은 자산군에
    다른 칸이 아예 없으면 원화 현금 칸이 받는다(설계 4.4 2번: 1단계에서 맞춘 비율을 틀지 않게)."""
    w, ran = weights.copy(), False

    def share(x, g):
        return x[[n for n in range(len(x)) if groups[n] == g]].sum()

    start = {g: share(weights, g) for g in set(groups)}
    applied = applied or start
    # 1단계가 폭 안으로 못 맞춘 자산군은 시작보다 더 밀지 않는다(바닥은 시작 이하, 현금 상한은 시작 이상)
    floor = {g: min(v, applied[g] - BAND + ROUND_MARGIN) for g, v in start.items()}
    cash_cap = max(start.get("cash", 0.0), applied.get("cash", 0.0) + BAND - ROUND_MARGIN)
    target, excess = _worst(w, sigmas, corr, ids, profile, check_assets)
    for _ in range(max_iter):
        if target is None:
            break
        # 현금군은 줄이지 않는다. 원화 현금은 σ가 0이고, 달러 현금·머니마켓 ETF를 줄여 원화로 보내면 환전 제안이 된다(설계 4.4)
        target = [n for n in target if groups[n] != "cash"]
        # 지수 ETF 칸은 한도 대상이 아니라(명세서 3.6) 90% 규칙으로 빠지지 않는다. 그래서 다른 주식이 모두 빠져도 지수 칸이 받고,
        # 원화 현금 경로는 같은 자산군에 지수 칸도 없을 때만 쓴다
        shares, near = limit_view(portfolio_risk(w, sigmas, corr, 1.0).risk_share, ids)
        cut = w.copy()
        for g in {groups[n] for n in target}:
            mine = [n for n in target if groups[n] == g]
            peers = [n for n in range(len(w)) if groups[n] == g and n != cash and n not in target]
            # 위험 종목은 3번이 경고만 하는 종목이라, 2단계가 늘리면 같은 화면의 경고와 엇갈린다
            others = [n for n in peers if n not in risky
                      and not (check_assets and shares[n] >= HEADROOM * profile.asset_limit)
                      and near.get(ids[n], 0.0) < HEADROOM * profile.cluster_limit]
            freed = cut[mine].sum() * (1 - CUT)
            pool = w[others].sum()
            # 같은 자산군에 칸은 있는데 위 규칙으로 모두 빠지면(비중 0인 칸만 남아도 같다) 현금으로 보내되 허용 폭 안에서만.
            # 끝까지 보내면 건전 1 + 위험 1 + 채권 보유에서 중립형 주식 55%가 31%가 되어 1에서 맞춘 비율을 되돌리고,
            # 막기만 하면 폭 안의 작은 이동(1~2%p)으로 풀리던 초과까지 남는다. 못 푼 초과는 remaining에 남는다
            if peers and pool <= TOL and (share(cut, g) - freed < floor[g] - TOL
                                          or share(cut, "cash") + freed > cash_cap + TOL):
                continue
            cut[mine] *= CUT
            if pool > TOL:
                cut[others] += freed * w[others] / pool
            else:
                cut[cash] += freed
        next_target, next_excess = _worst(cut, sigmas, corr, ids, profile, check_assets)
        # 위험 묶음이 둘뿐이면 한쪽을 줄일수록 다른 쪽이 넘어 번갈아 깎인다. 최대 초과가 줄지 않는 회차는 버리고 멈춘다
        if next_target is not None and next_excess >= excess - TOL:
            break
        w, target, excess, ran = cut, next_target, next_excess, True
    return Step(w, ran)


def preserve(start: np.ndarray, values: np.ndarray, floor: dict[int, float], fixed: set[int], cash: int) -> np.ndarray:
    """'내 종목 유지' 절충안(명세서 3.6): floor의 칸(가진 주식 칸 → 한 주 값)은 원래 던 금액의 절반까지만, 한 주는 남기고 던다.
    fixed(가진 개별 종목 칸)는 늘리지 않는다: 집중 완화가 옮겨 담은 몫을 그대로 두면 지수·채권·현금으로만 맞춘다는 안이
    고른 종목을 더 사라고 하고 변동성이 오히려 오른다. 되돌린 금액은 그 밖에 늘어난 칸에서 비례로 빼고, 남으면 원화 현금에 둔다."""
    v = values.astype(float).copy()
    for n, unit in floor.items():
        if v[n] < start[n]:
            v[n] = max((start[n] + v[n]) / 2, min(start[n], unit))
    for n in fixed:
        v[n] = min(v[n], start[n])
    over = v.sum() - values.sum()
    if over <= 0:
        v[cash] -= over
        return v
    grown = np.maximum(v - start, 0.0)
    # 총액이 그대로라 되돌린 금액은 남은 늘어난 칸의 합보다 클 수 없다. 음수 칸이 생기지 않는다
    if grown.sum() > TOL:
        v -= grown * over / grown.sum()
    return v


def to_quantities(unit_krw: np.ndarray, weights: np.ndarray, total: float, cash: int,
                  step: np.ndarray) -> np.ndarray:
    """제안 비중 → 제안 수량. 칸마다 거래 단위(step: 정수 주식 1, 소수 주식 1e-6, 달러 현금 0.01)로 내리고(정수 주식은 반올림),
    남는 금액은 원화 현금 칸에 둔다(명세서 4.3)."""
    ideal = weights * total / unit_krw
    unit = np.where(step > 0, step, 1.0)
    # 34.0이 33.999999로 계산돼 한 주가 빠지지 않게 아주 작은 여유를 둔다
    q = np.where(step > 0, np.floor(ideal / unit + 1e-9) * unit, ideal)
    q[cash] = 0.0
    left = total - float(q @ unit_krw)
    # 명세서 4.3: 정수 주식은 반올림한다(0.5주 이상이면 한 주 더). 내리기만 하면 비싼 주식의 자투리가 모두 원화 현금으로 가
    # 1단계에서 맞춘 비율이 허용 폭 밖으로 밀린다(1주 130만 원짜리 1.98주 → 1주면 3%p). 남은 원화 현금으로 낼 수 있을 때만
    # 올리고, 돈이 모자라면 0주가 될 행(종목이 통째로 사라지지 않게) → 모자란 금액이 큰 행 순서로 올린다
    short = ideal - q
    ups = np.flatnonzero((step == 1) & (short >= 0.5 - 1e-9))
    for n in sorted(ups, key=lambda n: (q[n] > 0, -short[n] * unit_krw[n])):
        if left >= unit_krw[n]:
            q[n], left = q[n] + 1.0, left - unit_krw[n]
    q[cash] = round(left)
    return q
