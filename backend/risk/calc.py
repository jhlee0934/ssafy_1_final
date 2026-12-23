"""포트폴리오 위험 계산(명세서 3.3·3.4). DB를 읽지 않고 배열을 받아 숫자를 돌려준다(명세서 4.1)."""
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf

from risk.profiles import INDEX_GROUP, Profile

Z90 = 1.645
# 명세서 3.3·3.4: 20거래일을 연 252거래일로 환산
HORIZON = math.sqrt(20 / 252)
# 명세서 3.4: 평균 0인 정규분포에서 손실이 난 경우만 모은 평균은 표준편차의 √(2/π)배다. 전체 평균·중앙값은 0이라 쓸 수 없다
MEAN_LOSS = math.sqrt(2 / math.pi)


def price_range(p0: float, sigma_ann: float) -> tuple[float, float]:
    k = Z90 * sigma_ann * HORIZON
    return p0 * math.exp(-k), p0 * math.exp(k)


def weekly_log_returns(closes: pd.Series, weeks: int = 156) -> pd.Series:
    # 명세서 3.4: 두 시장의 장 마감 시각이 달라 주간(금요일, 휴장이면 그 주 마지막 거래일) 수익률로 상관을 잰다
    weekly = closes.resample("W-FRI").last().dropna()
    return np.log(weekly).diff().dropna().tail(weeks)


def realized_vol(closes: pd.Series, days: int = 60) -> float:
    return float(np.log(closes).diff().dropna().tail(days).std() * math.sqrt(252))


def fx_adjusted_sigma(sigma_usd: float, usd_returns: pd.Series, krw_returns: pd.Series) -> float:
    # 명세서 3.4의 4번: 달러 예측 변동성에 원화 환산 수익률과 달러 수익률의 표준편차 비율을 곱한다
    usd, krw = usd_returns.align(krw_returns, join="inner")
    if len(usd) < 2 or usd.std() == 0:
        return sigma_usd
    return float(sigma_usd * krw.std() / usd.std())


def correlation(returns: pd.DataFrame, min_weeks: int = 52, fill: float = 0.3) -> np.ndarray:
    n = returns.shape[1]
    corr = np.full((n, n), fill)
    np.fill_diagonal(corr, 1.0)
    # 표준편차가 0인 열(거래정지로 종가가 그대로)은 표준화가 0으로 나뉘므로 짧은 이력처럼 채운다
    long = [i for i, c in enumerate(returns.columns) if returns[c].count() >= min_weeks and returns[c].std() > 0]
    sub = returns.iloc[:, long].dropna()
    # 앞쪽에만 변동이 있고 공통 구간에서는 그대로인 열(장기 거래정지)도 있어서, 공통 구간에서 한 번 더 거른다
    moving = [k for k in range(sub.shape[1]) if sub.iloc[:, k].std() > 0]
    long, sub = [long[k] for k in moving], sub.iloc[:, moving]
    if len(long) >= 2 and len(sub) >= min_weeks:
        z = (sub - sub.mean()) / sub.std()
        cov = LedoitWolf().fit(z.to_numpy()).covariance_
        d = np.sqrt(np.diag(cov))
        corr[np.ix_(long, long)] = cov / np.outer(d, d)
    return corr


@dataclass
class PortfolioRisk:
    sigma_p: float
    risk_share: np.ndarray
    color_ratio: np.ndarray
    monthly_loss_krw: float
    monthly_avg_loss_krw: float
    price_range_krw: tuple[float, float]
    effective_n: float
    diversification: float


def portfolio_risk(weights: np.ndarray, sigmas: np.ndarray, corr: np.ndarray, total_krw: float) -> PortfolioRisk:
    cov = np.outer(sigmas, sigmas) * corr
    sigma_p = float(np.sqrt(max(weights @ cov @ weights, 0.0)))
    zeros = np.zeros_like(weights, dtype=float)
    # 원화 현금 100%처럼 σp = 0이면 위험 기여를 나눌 수 없으므로 모두 0으로 둔다
    risk_share = weights * (cov @ weights) / sigma_p**2 if sigma_p > 0 else zeros
    color_ratio = np.divide(risk_share, weights, out=zeros.copy(), where=(weights > 0) & (sigmas > 0))
    stand_alone = float(weights @ sigmas)
    lo, hi = price_range(total_krw, sigma_p)
    return PortfolioRisk(
        sigma_p=sigma_p,
        risk_share=risk_share,
        color_ratio=color_ratio,
        monthly_loss_krw=Z90 * sigma_p * HORIZON * total_krw,
        monthly_avg_loss_krw=MEAN_LOSS * sigma_p * HORIZON * total_krw,
        price_range_krw=(lo, hi),
        effective_n=float(1 / np.sum(weights**2)),
        diversification=1 - sigma_p / stand_alone if stand_alone > 0 else 0.0,
    )


def group_risk_share(values: np.ndarray, groups: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for v, g in zip(values, groups):
        out[g] = out.get(g, 0.0) + float(v)
    return out


# 명세서 4.3: 한도 비교의 허용 오차. evaluate와 proposal이 같은 판정을 써야 경고가 뜬 포트폴리오에 조정안이 빈 채로 나오지 않는다
TOL = 1e-9


def limit_view(risk_share: np.ndarray, ids: list[str]) -> tuple[np.ndarray, dict[str, float]]:
    """한도와 비교할 위험 기여: 자산 몫(지수 ETF 칸은 0)과 지수 묶음을 뺀 묶음별 합. 명세서 3.6: 시장 전체 지수 ETF는
    자산·묶음 한도를 보지 않는다. 경고·2단계·카드 검사가 이 함수 하나를 써야 같은 판정이 된다"""
    index = np.array([g == INDEX_GROUP for g in ids], dtype=bool)
    groups = group_risk_share(risk_share, ids)
    groups.pop(INDEX_GROUP, None)
    return np.where(index, 0.0, risk_share), groups


def warnings(result: PortfolioRisk, assets: list[dict], ids: list[str], profile: Profile,
             target_sigma: float, check_assets: bool | None = None) -> list[dict]:
    out = []
    shares, group_share = limit_view(result.risk_share, ids)
    if result.sigma_p > target_sigma + TOL:
        out.append({"type": "sigma_over_target"})
    # 명세서 3.6: 자산이 5개 미만이면 자산 한도를 지킬 수 없으므로 자산 경고를 내지 않는다.
    # proposal은 계산용 현금 칸을 붙이므로 사용자가 보낸 행 수로 정해 넘긴다
    if len(assets) >= 5 if check_assets is None else check_assets:
        for a, share in zip(assets, shares):
            if share > profile.asset_limit + TOL:
                # 달러 현금은 환율 변동성이 있어 한도를 넘을 수 있다. 현금 행은 통화로 가리킨다
                ident = ({"cash_currency": a["cash_currency"]} if "cash_currency" in a
                         else {"market": a["market"], "symbol": a["symbol"]})
                out.append({"type": "asset_over_limit", **ident})
    for cluster_id, share in group_share.items():
        if share > profile.cluster_limit + TOL:
            out.append({"type": "cluster_over_limit", "cluster_id": cluster_id})
    return out
