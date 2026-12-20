"""JMC-93 다중 팩터 선별·ERC·safe_concentrate 단위 테스트."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from erc import erc_weights, safe_concentrate, split_by_weights, split_fractional
from risk.calc import group_risk_share, portfolio_risk
from risk.profiles import PROFILES
from selection import (
    CandidateRow,
    composite_score,
    filter_investable_pool,
    rec_risk_clean,
    select_diversified,
)
from selection_v2 import filter_long_horizon_pool, score_long_horizon_pool


def _row(**overrides):
    base = {
        "market": "kr",
        "symbol": "005930",
        "cluster_id": "g-1",
        "parent_id": "gp-1",
        "style_id": "gs-1",
        "cap_krw": 1e14,
        "risk_total": 35.0,
        "s_drawdown": 30.0,
        "s_financial": 20.0,
        "s_event": 0.0,
        "suspended": False,
        "insufficient": False,
        "s_trend": 70.0,
        "s_momentum": 70.0,
        "s_earnings": 75.0,
        "s_value": 65.0,
        "situations": "ma_aligned",
    }
    base.update(overrides)
    return base


def test_rec_risk_clean_ignores_liquidity_and_adds_event():
    # 0.4 * 50 + 0.6 * 40 + 7.4 = 51.4
    assert rec_risk_clean(50.0, 40.0, 7.4) == pytest.approx(51.4)
    # 재무 결측 시 하락만 사용
    assert rec_risk_clean(50.0, None, 0.0) == pytest.approx(50.0)
    # 둘 다 결측이면 None
    assert rec_risk_clean(None, None, 0.0) is None
    # 상한 100
    assert rec_risk_clean(95.0, 95.0, 17.3) == 100.0


def test_composite_score_with_and_without_value():
    # Quality = mean(100 - 20, 80) = 80, TM = mean(60, 80) = 70, V = 60
    # 0.4*80 + 0.35*70 + 0.25*60 = 32 + 24.5 + 15 = 71.5
    assert composite_score(60.0, 80.0, 80.0, 20.0, 60.0) == pytest.approx(71.5)
    # Value 결측(미국): 0.5*80 + 0.5*70 = 75.0
    assert composite_score(60.0, 80.0, 80.0, 20.0, None) == pytest.approx(75.0)
    # 가격 갈래 결측이면 None
    assert composite_score(None, 80.0, 80.0, 20.0, 60.0) is None


def test_filter_investable_pool_hard_filters_and_top_cap():
    rows = [
        _row(symbol="A", cap_krw=300, s_trend=50, s_momentum=50, s_earnings=50, s_financial=50, s_value=50),
        _row(symbol="B", cap_krw=200, cluster_id="g-2", parent_id="gp-2", s_trend=85, s_momentum=85, s_earnings=85, s_financial=10, s_value=80),
        # 시총 3위 → top_cap_n=2에서 탈락
        _row(symbol="SMALL", cap_krw=50, cluster_id="g-3", parent_id="gp-3", s_trend=99, s_momentum=99, s_earnings=99, s_financial=1, s_value=99),
        # 희석 2건(11.8 이상) 하드 제외
        _row(symbol="DIL", cap_krw=500, cluster_id="g-4", parent_id="gp-4", s_event=17.3),
        # 자본잠식/극단 재무 위험(95 이상) 하드 제외
        _row(symbol="FIN", cap_krw=500, cluster_id="g-5", parent_id="gp-5", s_financial=96.0, s_drawdown=10.0),
        # ma_breakdown 제외
        _row(symbol="BRK", cap_krw=500, cluster_id="g-6", parent_id="gp-6", situations="ma_breakdown"),
    ]
    # top_cap_n=5로 DIL/FIN/BRK까지 시총 컷 통과시킨 뒤 하드 필터 검증, SMALL만 6위로 탈락
    pool = filter_investable_pool(pd.DataFrame(rows), rec_risk_cap=70.0, held_groups=set(), held_assets=set(), top_cap_n=5)
    symbols = [c.symbol for c in pool]
    assert set(symbols) == {"A", "B"}
    # 풀 안에서는 무조건 시총 1등(A)이 아니라 복합 점수가 높은 B가 앞선다
    ordered = select_diversified(pool, per_market=2)
    assert [c.symbol for c in ordered] == ["B", "A"]


def test_select_diversified_enforces_unique_cluster_and_parent_and_interleaves():
    pool = [
        CandidateRow("kr", "K1", "g-1", "gp-1", "gs-1", 100, 30, 90.0),
        CandidateRow("kr", "K2", "g-2", "gp-1", "gs-1", 90, 30, 88.0),  # 같은 parent gp-1
        CandidateRow("kr", "K3", "g-3", "gp-2", "gs-2", 80, 30, 80.0),
        CandidateRow("us", "U1", "g-4", "gp-3", "gs-1", 200, 30, 95.0),
        CandidateRow("us", "U2", "g-5", "gp-4", "gs-2", 150, 30, 85.0),
    ]
    picked = select_diversified(pool, per_market=2, tries_per_slot=1)
    # 1차에서 K1(gp-1), K3(gp-2) / U1(gp-3), U2(gp-4)가 번갈아 뽑힌다(K2는 같은 parent라 뒤로 밀림)
    assert [(c.market, c.symbol) for c in picked] == [("kr", "K1"), ("us", "U1"), ("kr", "K3"), ("us", "U2")]


def test_erc_weights_equalizes_risk_contributions_under_correlation():
    # 자산 0, 1은 높은 상관(0.85), 자산 2는 비상관(0.0), 변동성은 모두 동일(0.30)
    # 1/σ는 (1/3, 1/3, 1/3)을 주지만, ERC는 분산 효과가 큰 자산 2에 더 높은 비중을 줘 위험 기여를 정확히 1/3씩 맞춘다
    sigmas = np.array([0.30, 0.30, 0.30])
    corr = np.array([
        [1.0, 0.85, 0.0],
        [0.85, 1.0, 0.0],
        [0.0, 0.0, 1.0],
    ])
    w = erc_weights(sigmas, corr)
    assert pytest.approx(w.sum(), abs=1e-9) == 1.0
    assert w[2] > w[0] and w[0] == pytest.approx(w[1], abs=1e-4)
    # 위험 기여도 검증
    r = portfolio_risk(w, sigmas, corr, 1.0)
    assert np.allclose(r.risk_share, [1 / 3, 1 / 3, 1 / 3], atol=1e-4)


def test_split_by_weights_respects_budget_and_caps():
    q = split_by_weights(10_000_000, [0.5, 0.5], [100_000, 200_000], [3_000_000, 8_000_000])
    assert q[0] * 100_000 <= 3_000_000
    assert q[0] * 100_000 + q[1] * 200_000 <= 10_000_000
    assert q == [30, 35]


def test_safe_concentrate_does_not_dump_into_risky_or_near_limit_stock():
    # 실제 버그 재현 시나리오: 삼성(0)·하이닉스(1)가 한 묶음(g-kr-semi) 60% 초과,
    # 유일한 다른 주식인 NVDA(2)가 고변동(0.55)으로 이미 한도 근접 또는 위험 종목일 때
    # safe_concentrate는 NVDA로 몰아주지 않고 fallback(지수 ETF 3) 또는 현금(4)으로 보낸다
    profile = PROFILES["neutral"]  # asset_limit=0.30, cluster_limit=0.50
    w = np.array([0.25, 0.35, 0.15, 0.15, 0.10])  # 삼성, 하닉, NVDA, 지수ETF(fallback), 현금
    sigmas = np.array([0.35, 0.45, 0.55, 0.18, 0.0])
    corr = np.array([
        [1.0, 0.80, 0.35, 0.50, 0.0],
        [0.80, 1.0, 0.40, 0.50, 0.0],
        [0.35, 0.40, 1.0, 0.40, 0.0],
        [0.50, 0.50, 0.40, 1.0, 0.0],
        [0.0, 0.0, 0.0, 0.0, 1.0],
    ])
    ids = ["g-kr-semi", "g-kr-semi", "g-us-semi", "asset-equity", "asset-cash"]
    groups = ["stock", "stock", "stock", "stock", "cash"]

    step = safe_concentrate(
        w, sigmas, corr, ids, cash=4, profile=profile, check_assets=True, groups=groups,
        risky_idx=[2], fallback_idx=[3],
    )
    assert step.ran
    # 위험 종목 NVDA(2)의 비중은 절대 늘어나지 않는다
    assert step.weights[2] <= w[2] + 1e-9
    # 줄인 비중은 안전한 지수 ETF(3)로 이동했다
    assert step.weights[3] > w[3]
    # 조정 후 NVDA가 한도를 새로 깨지 않는다
    after = portfolio_risk(step.weights, sigmas, corr, 1.0)
    assert after.risk_share[2] <= profile.asset_limit + 1e-6
    assert group_risk_share(after.risk_share, ids)["g-kr-semi"] < group_risk_share(
        portfolio_risk(w, sigmas, corr, 1.0).risk_share, ids
    )["g-kr-semi"]


def test_split_fractional_exact_budget_and_caps():
    # 정수 주 반올림 없이 cap 제약과 합계를 정확히 지킨다
    alloc = split_fractional(10_000_000, [0.5, 0.5], [3_000_000, 8_000_000])
    assert alloc[0] == pytest.approx(3_000_000)
    assert alloc[1] == pytest.approx(7_000_000)
    assert sum(alloc) == pytest.approx(10_000_000)


def _v2_row(**overrides):
    base = {
        "market": "us",
        "symbol": "AAA",
        "sector": "IT",
        "cluster_id": "us-c1",
        "parent_id": "us-sec-IT",
        "style_id": "us-s1",
        "cap_krw": 1e14,
        "risk_total": 35.0,
        "s_drawdown": 25.0,
        "s_financial": 20.0,
        "s_event": 0.0,
        "suspended": False,
        "insufficient": False,
        "equity_nonpos": False,
        "ma_breakdown": False,
        "roe": 0.20,
        "op_margin": 0.25,
        "margin_std": 0.02,
        "pos_op_frac": 1.0,
        "ep": 0.06,
        "bm": 0.40,
        "sigma_ann": 0.22,
        "drawdown": 0.15,
    }
    base.update(overrides)
    return base


def test_selection_v2_scores_quality_value_lowvol_for_us_and_kr():
    # 미국 주식에서도 ROE·영업이익률·이익안정성·Value(E/P, B/M)·저변동성이 모두 반영된다
    rows = [
        _v2_row(symbol="QUAL", cluster_id="us-c1", parent_id="us-sec-IT", roe=0.35, op_margin=0.35, margin_std=0.01, pos_op_frac=1.0, s_financial=10.0, ep=0.09, bm=0.60, sigma_ann=0.16, drawdown=0.10),
        _v2_row(symbol="JUNK", cluster_id="us-c2", parent_id="us-sec-Health", sector="Health", roe=0.02, op_margin=0.03, margin_std=0.20, pos_op_frac=0.5, s_financial=70.0, ep=0.01, bm=0.08, sigma_ann=0.55, drawdown=0.45),
        _v2_row(symbol="NEG_EQ", cluster_id="us-c3", parent_id="us-sec-Cons", sector="Cons", equity_nonpos=True, s_financial=98.0),
    ]
    df = pd.DataFrame(rows)
    scored = score_long_horizon_pool(df, top_cap_n=10)
    q_row = scored[scored["symbol"] == "QUAL"].iloc[0]
    j_row = scored[scored["symbol"] == "JUNK"].iloc[0]
    assert q_row["s_quality_v2"] > j_row["s_quality_v2"]
    assert q_row["s_value_v2"] > j_row["s_value_v2"]
    assert q_row["s_lowvol_v2"] > j_row["s_lowvol_v2"]
    assert q_row["composite_v2"] > j_row["composite_v2"]

    # 하드 필터: 자본잠식 NEG_EQ는 제외, QUAL이 JUNK보다 앞선다
    pool = filter_long_horizon_pool(df, rec_risk_cap=70.0, held_groups=set(), held_assets=set(), top_cap_n=10)
    syms = [c.symbol for c in select_diversified(pool, per_market=2)]
    assert "NEG_EQ" not in syms
    assert syms[0] == "QUAL"
