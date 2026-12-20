"""대형·우량 풀 하드 필터, 다중 팩터 선별, 분산 슬롯(JMC-93).

설계·계획서: docs/superpowers/plans/2026-12-20-multifactor-erc-backtest.md 2.1~2.2절.
순수 함수로 두어 단위 테스트와 롤링 백테스트가 같은 코드를 쓴다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

# 2.1절: 유동성은 거래대금 상위 50% 하드 필터(cluster_candidate)로 이미 분리했으므로 하락·재무만 본다
CLEAN_RISK_WEIGHTS = (0.4, 0.6)
# 희석성 공시 2건 이상(국내 17.3, 미국 11.8) 및 재무 위험 최하위 5% 하드 제외
DILUTION_HARD_CUT = 11.8
FINANCIAL_HARD_CUT = 95.0
TOP_CAP_N = 200
MISSING_QUALITY = 50.0


def _is_valid(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def rec_risk_clean(s_drawdown: float | None, s_financial: float | None, s_event: float | None) -> float | None:
    """유동성을 분리한 추천용 위험 점수. 값이 있는 갈래 가중평균 + 희석 페널티(상한 100)."""
    pairs = [(float(v), w) for v, w in zip((s_drawdown, s_financial), CLEAN_RISK_WEIGHTS) if _is_valid(v)]
    if not pairs:
        return None
    mean = sum(v * w for v, w in pairs) / sum(w for _, w in pairs)
    ev = float(s_event) if _is_valid(s_event) else 0.0
    return min(100.0, mean + ev)


def composite_score(
    s_trend: float | None,
    s_momentum: float | None,
    s_earnings: float | None,
    s_financial: float | None,
    s_value: float | None,
) -> float | None:
    """대형·우량 풀 내 다중 팩터 복합 점수(0~100).

    - Quality: 재무 건전성(100 - s_financial)과 수익성·성장(s_earnings)의 가용 평균(결측 시 50)
    - Trend·Momentum: s_trend와 s_momentum의 평균(둘 다 필수)
    - Value: s_value (있으면 0.40 Q + 0.35 TM + 0.25 V, 없으면 0.50 Q + 0.50 TM)
    """
    if not (_is_valid(s_trend) and _is_valid(s_momentum)):
        return None
    tm = 0.5 * (float(s_trend) + float(s_momentum))
    q_parts = []
    if _is_valid(s_financial):
        q_parts.append(100.0 - float(s_financial))
    if _is_valid(s_earnings):
        q_parts.append(float(s_earnings))
    quality = sum(q_parts) / len(q_parts) if q_parts else MISSING_QUALITY
    if _is_valid(s_value):
        return 0.40 * quality + 0.35 * tm + 0.25 * float(s_value)
    return 0.50 * quality + 0.50 * tm


@dataclass(frozen=True)
class CandidateRow:
    market: str
    symbol: str
    cluster_id: str
    parent_id: str | None
    style_id: str | None
    cap_krw: float
    risk_total: float
    composite: float


def filter_investable_pool(
    df: pd.DataFrame,
    rec_risk_cap: float,
    held_groups: set[str],
    held_assets: set[tuple[str, str]],
    top_cap_n: int = TOP_CAP_N,
) -> list[CandidateRow]:
    """2.1~2.2절: 유동성 분리·부실/급락/희석 하드 제외·시장별 시총 상위 N 풀 제한 후 복합 점수 계산.

    df는 cluster_candidate 기준으로 risk_score·recommend_score·cluster를 조인한 DataFrame이다.
    필수 열: market, symbol, cluster_id, parent_id, style_id, cap_krw, risk_total,
            s_drawdown, s_financial, s_event, suspended, insufficient,
            s_trend, s_momentum, s_earnings, s_value, situations.
    """
    if df.empty:
        return []
    work = df.copy()
    work = work[work["cap_krw"].notna() & (work["cap_krw"] > 0)]
    if work.empty:
        return []
    # 시장별 원화 시가총액 상위 top_cap_n 풀로 먼저 제한(소형 잡주 쏠림 방지)
    work["cap_rank"] = work.groupby("market")["cap_krw"].rank(ascending=False, method="first")
    work = work[work["cap_rank"] <= top_cap_n]

    out: list[CandidateRow] = []
    for r in work.itertuples(index=False):
        if (r.market, r.symbol) in held_assets:
            continue
        if r.cluster_id in held_groups:
            continue
        if bool(r.suspended) or bool(r.insufficient) or not _is_valid(r.risk_total):
            continue
        situations = str(r.situations) if _is_valid(r.situations) else ""
        if "ma_breakdown" in situations.split(","):
            continue
        ev = float(r.s_event) if _is_valid(r.s_event) else 0.0
        if ev >= DILUTION_HARD_CUT - 1e-9:
            continue
        if _is_valid(r.s_financial) and float(r.s_financial) >= FINANCIAL_HARD_CUT:
            continue
        rr = rec_risk_clean(r.s_drawdown, r.s_financial, r.s_event)
        if rr is None or rr > rec_risk_cap:
            continue
        comp = composite_score(r.s_trend, r.s_momentum, r.s_earnings, r.s_financial, r.s_value)
        if comp is None:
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
                composite=comp,
            )
        )
    return out


def select_diversified(pool: list[CandidateRow], per_market: int = 4, tries_per_slot: int = 3) -> list[CandidateRow]:
    """시장별 복합 점수 내림차순으로 같은 하위·상위 군집 중복을 막으며 국내·미국 번갈아 줄 세운다.

    각 슬롯에서 담지 못할 때(1주 가격 초과·한도 초과) 대체 후보를 볼 수 있도록 per_market × tries_per_slot까지 남긴다.
    """
    by_market: dict[str, list[CandidateRow]] = {}
    for market in sorted({c.market for c in pool}):
        ranked = sorted(
            (c for c in pool if c.market == market),
            key=lambda c: (-c.composite, -c.cap_krw, c.symbol),
        )
        picked: list[CandidateRow] = []
        used_clusters: set[str] = set()
        used_parents: set[str] = set()
        # 1차: 하위·상위 군집이 모두 겹치지 않는 최상위 후보
        for c in ranked:
            if c.cluster_id in used_clusters:
                continue
            if c.parent_id is not None and c.parent_id in used_parents:
                continue
            picked.append(c)
            used_clusters.add(c.cluster_id)
            if c.parent_id is not None:
                used_parents.add(c.parent_id)
            if len(picked) >= per_market * tries_per_slot:
                break
        # 2차: 상위 군집 수가 부족할 때만 하위 군집만 안 겹치게 보충
        if len(picked) < per_market * tries_per_slot:
            for c in ranked:
                if c.cluster_id in used_clusters:
                    continue
                picked.append(c)
                used_clusters.add(c.cluster_id)
                if len(picked) >= per_market * tries_per_slot:
                    break
        by_market[market] = picked

    # 국내 1등, 미국 1등, 국내 2등, 미국 2등 순으로 번갈아 배치
    out: list[CandidateRow] = []
    max_len = max((len(v) for v in by_market.values()), default=0)
    markets = sorted(by_market)
    for k in range(max_len):
        for m in markets:
            if k < len(by_market[m]):
                out.append(by_market[m][k])
    return out
