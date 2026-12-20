"""장기 보유(3년)용 우량 다중 팩터 선별 모듈(JMC-93 2차 정밀 실험 M3).

설계·계획서: docs/superpowers/plans/2026-12-20-multifactor-erc-backtest.md 5.3절.
단기 모멘텀을 제거(0%)하고, 시장별 시총 상위 200 풀 내에서
Quality(45%: ROE·영업이익률·이익안정성·저부채) + Value(30%: 한·미 업종대비 E/P·B/M)
+ Low-Vol(25%: 저변동성·저낙폭)로 장기 우량 종목을 뽑는다.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from selection import (
    DILUTION_HARD_CUT,
    FINANCIAL_HARD_CUT,
    TOP_CAP_N,
    CandidateRow,
    rec_risk_clean,
    select_diversified,
)

# 5.3절 사전 고정 팩터 가중치 (단기 모멘텀 = 0%)
W_QUALITY = 0.45
W_VALUE = 0.30
W_LOWVOL = 0.25
MIN_SECTOR_PEERS = 5


def _is_valid(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _rank_pct(s: pd.Series, ascending: bool = True, average: bool = False) -> pd.Series:
    """0~100 순위 백분위(null 유지). ascending=True면 값이 클수록 100에 가까움."""
    valid = s.dropna()
    out = pd.Series(np.nan, index=s.index, dtype=float)
    n = len(valid)
    if n == 0:
        return out
    if n == 1:
        out.loc[valid.index] = 50.0
        return out
    method = "average" if average else "min"
    ranks = valid.rank(method=method, ascending=ascending)
    out.loc[valid.index] = (ranks - 1.0) / (n - 1.0) * 100.0
    return out


def _sector_or_market_pct(df: pd.DataFrame, col: str) -> pd.Series:
    """시장×업종 내 백분위(피어 5개 미만 업종은 시장 전체 백분위 폴백)."""
    out = pd.Series(np.nan, index=df.index, dtype=float)
    for _, mg in df.groupby("market"):
        mkt_pct = _rank_pct(mg[col], ascending=True)
        out.loc[mg.index] = mkt_pct
        if "sector" not in mg.columns:
            continue
        for sec, sg in mg.groupby("sector", dropna=True):
            if int(sg[col].notna().sum()) >= MIN_SECTOR_PEERS:
                out.loc[sg.index] = _rank_pct(sg[col], ascending=True)
    return out


def score_long_horizon_pool(df: pd.DataFrame, top_cap_n: int = TOP_CAP_N) -> pd.DataFrame:
    """시장별 시총 상위 top_cap_n 풀에서 Quality·Value·Low-Vol 및 복합 점수(composite_v2)를 부여한다."""
    if df.empty:
        return df.copy()
    work = df[df["cap_krw"].notna() & (df["cap_krw"] > 0)].copy()
    if work.empty:
        return work

    work["cap_rank"] = work.groupby("market")["cap_krw"].rank(ascending=False, method="first")
    work = work[work["cap_rank"] <= top_cap_n].copy()

    # 1) Quality (45%): ROE, 영업이익률, 이익안정성(변동↓ & 흑자비율↑), 재무건전성(100 - s_financial)
    pct_roe = pd.Series(np.nan, index=work.index, dtype=float)
    pct_opm = pd.Series(np.nan, index=work.index, dtype=float)
    pct_mstd = pd.Series(np.nan, index=work.index, dtype=float)
    pct_pfrac = pd.Series(np.nan, index=work.index, dtype=float)
    pct_lvol = pd.Series(np.nan, index=work.index, dtype=float)
    pct_ldd = pd.Series(np.nan, index=work.index, dtype=float)

    for _, mg in work.groupby("market"):
        idx = mg.index
        pct_roe.loc[idx] = _rank_pct(mg["roe"], ascending=True)
        pct_opm.loc[idx] = _rank_pct(mg["op_margin"], ascending=True)
        pct_mstd.loc[idx] = _rank_pct(mg["margin_std"], ascending=False)
        pct_pfrac.loc[idx] = _rank_pct(mg["pos_op_frac"], ascending=True, average=True)
        pct_lvol.loc[idx] = _rank_pct(mg["sigma_ann"], ascending=False)
        pct_ldd.loc[idx] = _rank_pct(mg["drawdown"], ascending=False)

    pct_stab = pd.concat([pct_mstd, pct_pfrac], axis=1).mean(axis=1)
    pct_health = 100.0 - work["s_financial"]

    work["s_quality_v2"] = pd.concat([pct_roe, pct_opm, pct_stab, pct_health], axis=1).mean(axis=1)

    # 2) Value (30%, 한·미 동일): 업종 대비 E/P·B/M
    pct_ep = _sector_or_market_pct(work, "ep")
    pct_bm = _sector_or_market_pct(work, "bm")
    work["s_value_v2"] = pd.concat([pct_ep, pct_bm], axis=1).mean(axis=1)

    # 3) Low-Vol / Defense (25%): 저변동·저낙폭
    work["s_lowvol_v2"] = pd.concat([pct_lvol, pct_ldd], axis=1).mean(axis=1)

    # 복합 점수: Quality와 Low-Vol 필수, Value 결측 시 가용 가중치 재정규화
    q = work["s_quality_v2"]
    v = work["s_value_v2"]
    lv = work["s_lowvol_v2"]
    has_q_lv = q.notna() & lv.notna()
    has_v = v.notna()
    w_q_nov = W_QUALITY / (W_QUALITY + W_LOWVOL)
    w_lv_nov = W_LOWVOL / (W_QUALITY + W_LOWVOL)

    work["composite_v2"] = np.where(
        has_q_lv & has_v,
        W_QUALITY * q + W_VALUE * v + W_LOWVOL * lv,
        np.where(has_q_lv, w_q_nov * q + w_lv_nov * lv, np.nan),
    )
    return work


def filter_long_horizon_pool(
    df: pd.DataFrame,
    rec_risk_cap: float,
    held_groups: set[str],
    held_assets: set[tuple[str, str]],
    top_cap_n: int = TOP_CAP_N,
) -> list[CandidateRow]:
    """5.3절: 대형 풀(상위 200) 하드 필터 + 장기 우량 다중 팩터 점수로 후보 풀을 만든다."""
    scored = score_long_horizon_pool(df, top_cap_n=top_cap_n)
    if scored.empty:
        return []

    out: list[CandidateRow] = []
    for r in scored.itertuples(index=False):
        if (r.market, r.symbol) in held_assets:
            continue
        if r.cluster_id in held_groups:
            continue
        if bool(r.suspended) or bool(r.insufficient) or not _is_valid(r.risk_total):
            continue
        if bool(getattr(r, "equity_nonpos", False)):
            continue
        if bool(getattr(r, "ma_breakdown", False)):
            continue
        ev = float(r.s_event) if _is_valid(r.s_event) else 0.0
        if ev >= DILUTION_HARD_CUT - 1e-9:
            continue
        if _is_valid(r.s_financial) and float(r.s_financial) >= FINANCIAL_HARD_CUT:
            continue
        rr = rec_risk_clean(r.s_drawdown, r.s_financial, r.s_event)
        if rr is None or rr > rec_risk_cap:
            continue
        if not _is_valid(r.composite_v2):
            continue
        parent = r.parent_id if _is_valid(r.parent_id) else None
        style = r.style_id if _is_valid(r.style_id) else None
        out.append(
            CandidateRow(
                market=r.market,
                symbol=r.symbol,
                cluster_id=r.cluster_id,
                parent_id=parent,
                style_id=style,
                cap_krw=float(r.cap_krw),
                risk_total=float(r.risk_total),
                composite=float(r.composite_v2),
            )
        )
    return out


__all__ = [
    "W_QUALITY",
    "W_VALUE",
    "W_LOWVOL",
    "score_long_horizon_pool",
    "filter_long_horizon_pool",
    "select_diversified",
]
