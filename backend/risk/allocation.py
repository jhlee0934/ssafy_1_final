"""자산 비율 템플릿 계산(설계 2026-12-08 4.1~4.3·4.8). DB를 읽지 않는다. 비율은 0~1 소수이고 키는 profiles.GROUPS다."""
from datetime import date

import numpy as np
from dateutil.relativedelta import relativedelta

from risk.calc import TOL
from risk.profiles import BAND, GROUPS, SENTIMENT_SHIFT, US_INDEX_FALLBACK, Profile, sigma_mult

MARKETS = ("kr", "us")


def asset_group(asset: dict) -> str:
    # 설계 4.1: ETF는 그릇이라 안에 든 자산으로 센다. 원자재·그 밖은 주식처럼 위험 자산이다
    if "cash_currency" in asset or asset.get("asset_class") == "cash":
        return "cash"
    return "bond" if asset.get("asset_class") == "bond" else "stock"


def current_allocation(values: np.ndarray, groups: list[str]) -> dict[str, float]:
    total = float(values.sum())
    return {g: float(sum(v for v, x in zip(values, groups) if x == g)) / total for g in GROUPS}


def market_shares(assets: list[dict]) -> dict[str, float]:
    # 설계 4.2: 국내·미국 몫은 가진 주식·채권의 시장별 평가액 비율이다. 현금은 시장이 없다
    held = {m: sum(a["value_krw"] for a in assets if asset_group(a) != "cash" and a.get("market") == m) for m in MARKETS}
    total = sum(held.values())
    if total <= 0:
        return {"kr": 0.5, "us": 0.5}
    return {m: held[m] / total for m in MARKETS}


def index_fill_shares(assets: list[dict]) -> dict[str, float]:
    """새로 채우는 주식 지수 ETF를 나눌 시장 몫(명세서 3.6 1번). 가진 주식만 본다: 채권까지 세면 기본 국내 채권만 담은
    처음 구성이 국내 100%가 되어 주식 몫이 모두 KODEX 200으로 갔다. 주식이 없으면 반반이다.
    360750은 조정안이 SPY 대신 담아 준 미국 몫이라 미국으로 센다. 상장 시장대로 국내로 세면 돈을 더 넣을 때마다 국내로 기운다."""
    return market_shares([{**a, "market": "us"} if (a.get("market"), a.get("symbol")) == US_INDEX_FALLBACK else a
                          for a in assets if asset_group(a) == "stock"])


def blended_f(scores: dict[str, float], shares: dict[str, float]) -> float:
    # 설계 4.2: 지수가 없는 시장은 움직이지 않는 값(50)으로 본다
    return sum(shares[m] * scores.get(m, 50.0) for m in MARKETS)


def stock_shift(scores: dict[str, float], shares: dict[str, float], us_calm: float | None) -> float:
    """주식 기준 비율을 움직일 폭 Σ 시장몫 × Δ_m, Δ_m = −(F_m − 50) / 50 × 10%p(설계 4.2).
    2026-12-08 심리·변동성 스터디(정훈 결정): 국내는 공포-평온 뒤 수익이 기준보다 낮아(54개 조합 모두) 공포 쪽(주식을
    늘리는 쪽) 이동을 끄고, 미국은 역발상을 두되 지금 변동성이 평소보다 높으면 평소 σ ÷ 현재 σ(us_calm, 1 이하)만큼 누른다.
    지수가 없는 시장은 움직이지 않는다."""
    out = 0.0
    for m in MARKETS:
        if m not in scores:
            continue
        delta = -(scores[m] - 50) / 50 * SENTIMENT_SHIFT
        if m == "kr":
            delta = min(delta, 0.0)
        elif us_calm is not None:
            delta *= min(1.0, us_calm)
        out += shares[m] * delta
    return out


def applied_allocation(base: dict[str, float], shift: float) -> dict[str, float]:
    stock = min(max(base["stock"] + shift, 0.0), 1.0)
    # 설계 4.2: 주식에서 움직인 몫은 현금이 받고, 공포 쪽에서 현금이 바닥나면 남은 몫은 채권에서 가져온다
    moved = stock - base["stock"]
    cash = base["cash"] - moved
    bond = base["bond"] + min(cash, 0.0)
    return {"stock": stock, "bond": bond, "cash": max(cash, 0.0)}


def allocation_off(current: dict[str, float], applied: dict[str, float], band: float = BAND) -> list[dict]:
    # 설계 4.3: 정확히 허용 폭이면 안으로 본다
    return [{"type": "allocation_off", "group": g, "current": current[g], "applied": applied[g]}
            for g in GROUPS if abs(current[g] - applied[g]) > band + TOL]


def target_sigma(index_sigma: dict[str, float], shares: dict[str, float], profile: Profile, rho: float) -> float:
    def term(m):
        if shares[m] <= 0:
            return 0.0
        t = index_sigma[m] * sigma_mult(profile, m)
        # 국내 지수 σ는 공포-고변동 때 치솟아(꼬리 낙폭 −28%) 목표가 같이 오르면 경고가 꺼진다. 상한을 넘으면 경고만 한다
        return shares[m] * (min(t, profile.kr_sigma_cap) if m == "kr" else t)
    a, b = term("kr"), term("us")
    # σ_p에는 시장 사이 분산 효과가 있는데 목표가 단순 합이면 섞은 포트폴리오만 경고까지 여유가 생긴다.
    # 두 지수를 섞은 포트폴리오의 σ로 맞춘다(설계 4.3, 2026-12-08 섞인 포트폴리오 경고 스터디)
    return float(np.sqrt(max(a * a + b * b + 2 * rho * a * b, 0.0)))


def next_check_date(base: date, months: int, today: date) -> date:
    k = 1
    # 기준일에서 매번 새로 더한다. 앞 결과에 이어 더하면 8/31 → 2/28 → 8/28처럼 줄어든 날이 굳는다
    while (d := base + relativedelta(months=k * months)) < today:
        k += 1
    return d


def last_check_date(base: date, months: int, today: date) -> date | None:
    """기준일 + k × 주기(k ≥ 1) 중 오늘 이하인 가장 늦은 날. 아직 첫 점검일 전이면 None."""
    last, k = None, 1
    # next_check_date와 같이 기준일에서 매번 새로 더한다(월말이 굳지 않게)
    while (d := base + relativedelta(months=k * months)) <= today:
        last, k = d, k + 1
    return last
