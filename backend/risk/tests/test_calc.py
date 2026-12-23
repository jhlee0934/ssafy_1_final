import math

import numpy as np
import pandas as pd
from django.test import SimpleTestCase

from risk.calc import (
    PortfolioRisk, correlation, fx_adjusted_sigma, group_risk_share, limit_view, portfolio_risk, price_range,
    realized_vol, warnings, weekly_log_returns,
)
from risk.profiles import PROFILES, Profile


def df_with_lengths(lengths, constant=(), same_as=None, weeks=156):
    rng = np.random.default_rng(0)
    idx = pd.date_range(end="2026-11-13", periods=weeks, freq="W-FRI")
    data = {}
    for col, n in lengths.items():
        s = pd.Series(rng.normal(0, 0.03, weeks), index=idx)
        if col in constant:
            s[:] = 0.0
        s.iloc[: weeks - n] = np.nan
        data[col] = s
    for col, src in (same_as or {}).items():
        data[col] = data[src].copy()
    return pd.DataFrame(data)[list(lengths)]


class ProfileTests(SimpleTestCase):
    def test_profiles_match_spec_3_6(self):
        assert PROFILES["stable"] == Profile(0.20, 0.40, 60, 0.10, 0.6, 0.15)
        assert PROFILES["neutral"] == Profile(0.30, 0.50, 70, 0.15, 1.0, 0.25)
        assert PROFILES["aggressive"] == Profile(0.40, 0.60, 80, 0.20, 1.3, 0.35)


class PreparationTests(SimpleTestCase):
    def test_price_range_symmetric_normal(self):
        lo, hi = price_range(100.0, 0.3)
        assert round(lo, 4) == 87.0204 and round(hi, 4) == 114.9156

    def test_weekly_uses_last_trading_day_when_friday_closed(self):
        # 11-06(금)은 열렸고 11-13(금)은 휴장이라 둘째 주는 11-12(목) 종가로 끝난다
        closes = pd.Series([100, 101, 102, 103, 104, 110, 111, 112, 120], dtype=float,
                           index=pd.to_datetime(["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06",
                                                 "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12"]))
        r = weekly_log_returns(closes)
        assert list(r.index.strftime("%Y-%m-%d")) == ["2026-11-13"]
        assert np.isclose(r.iloc[0], math.log(120 / 104))

    def test_weekly_keeps_last_156(self):
        closes = pd.Series(range(1, 1500), index=pd.bdate_range("2020-01-01", periods=1499), dtype=float)
        assert len(weekly_log_returns(closes)) == 156

    def test_realized_vol_constant_growth_is_zero(self):
        closes = pd.Series([100 * 1.001 ** i for i in range(61)], index=pd.bdate_range("2026-01-01", periods=61))
        assert np.isclose(realized_vol(closes), 0.0, atol=1e-12)

    def test_fx_adjusted_sigma_scales_by_std_ratio(self):
        usd = pd.Series([0.01, -0.01, 0.01, -0.01])
        krw = pd.Series([0.02, -0.02, 0.02, -0.02])
        assert np.isclose(fx_adjusted_sigma(0.3, usd, krw), 0.6)

    def test_fx_adjusted_sigma_without_history_is_unchanged(self):
        assert fx_adjusted_sigma(0.3, pd.Series(dtype=float), pd.Series(dtype=float)) == 0.3

    def test_correlation_short_history_is_filled(self):
        corr = correlation(df_with_lengths({"a": 156, "b": 156, "c": 30}))
        assert corr.shape == (3, 3) and np.allclose(np.diag(corr), 1)
        assert corr[0, 2] == corr[2, 0] == corr[1, 2] == 0.3
        assert np.allclose(corr, corr.T)

    def test_correlation_constant_series_is_filled(self):
        corr = correlation(df_with_lengths({"a": 156, "b": 156}, constant=["b"]))
        assert corr[0, 1] == 0.3

    def test_correlation_identical_series_is_near_one(self):
        corr = correlation(df_with_lengths({"a": 156, "b": 156}, same_as={"b": "a"}))
        assert corr[0, 1] > 0.95


def risk_with_shares(shares, sigma_p=0.1):
    shares = np.array(shares)
    return PortfolioRisk(sigma_p=sigma_p, risk_share=shares, color_ratio=shares, monthly_loss_krw=0.0, monthly_avg_loss_krw=0.0,
                         price_range_krw=(1.0, 1.0), effective_n=1.0, diversification=0.0)


def stocks(n):
    return [{"market": "kr", "symbol": f"00000{i}"} for i in range(n)]


class PortfolioRiskTests(SimpleTestCase):
    def test_perfect_correlation_sigma_is_weighted_sum(self):
        r = portfolio_risk(np.array([0.5, 0.5]), np.array([0.2, 0.4]), np.ones((2, 2)), 1_000_000)
        assert np.isclose(r.sigma_p, 0.3) and np.isclose(r.diversification, 0.0)

    def test_krw_cash_only_is_zero_without_division(self):
        r = portfolio_risk(np.array([1.0]), np.array([0.0]), np.eye(1), 1_000_000)
        assert r.sigma_p == 0 and r.monthly_loss_krw == 0 and r.monthly_avg_loss_krw == 0 and r.price_range_krw == (1_000_000, 1_000_000)
        assert r.risk_share.tolist() == [0.0] and r.color_ratio.tolist() == [0.0] and r.diversification == 0

    def test_two_asset_hand_example(self):
        # w=(0.6,0.4), σ=(0.2,0.3), ρ=0.5 → σp² = 0.0144 × 3 = 0.0432
        corr = np.array([[1, 0.5], [0.5, 1]])
        r = portfolio_risk(np.array([0.6, 0.4]), np.array([0.2, 0.3]), corr, 1_000_000)
        assert np.isclose(r.sigma_p, 0.207846, atol=1e-6)
        assert np.allclose(r.risk_share, [0.5, 0.5])
        assert np.allclose(r.color_ratio, [0.833333, 1.25], atol=1e-6)
        assert np.isclose(r.effective_n, 1.923077, atol=1e-6)
        assert np.isclose(r.diversification, 0.133975, atol=1e-6)
        assert np.isclose(r.monthly_loss_krw, 96321.34, atol=0.01)
        # 207846.10 × √(20/252) × √(2/π)
        assert np.isclose(r.monthly_avg_loss_krw, 46719.34, atol=0.01)
        assert np.allclose(r.price_range_krw, (908172.14, 1101112.84), atol=0.01)

    def test_risk_share_sums_to_one_with_cash(self):
        corr = np.array([[1, 0.2, 0.3], [0.2, 1, 0.3], [0.3, 0.3, 1]])
        r = portfolio_risk(np.array([0.3, 0.5, 0.2]), np.array([0.25, 0.4, 0.0]), corr, 1.0)
        assert np.isclose(r.risk_share.sum(), 1.0) and r.color_ratio[2] == 0

    def test_group_risk_share_sums_by_group(self):
        g = group_risk_share(np.array([0.2, 0.5, 0.3]), ["x", "y", "x"])
        assert list(g) == ["x", "y"] and np.allclose(list(g.values()), [0.5, 0.5])


class WarningTests(SimpleTestCase):
    neutral = PROFILES["neutral"]

    def test_no_asset_warning_under_five_assets(self):
        r = risk_with_shares([0.9, 0.05, 0.03, 0.02])
        w = warnings(r, stocks(4), ["kr-sector-반도체", *["kr-sector-은행"] * 3], self.neutral, 0.14)
        assert not any(x["type"] == "asset_over_limit" for x in w)
        assert {"type": "cluster_over_limit", "cluster_id": "kr-sector-반도체"} in w

    def test_asset_warning_names_market_and_symbol(self):
        r = risk_with_shares([0.35, 0.2, 0.15, 0.15, 0.15])
        w = warnings(r, stocks(5), ["a", "b", "b", "c", "c"], self.neutral, 0.14)
        assert w == [{"type": "asset_over_limit", "market": "kr", "symbol": "000000"}]

    def test_limit_boundary_uses_tolerance(self):
        # 명세서 4.3: 부동소수 오차로 경계값이 흔들리지 않게 1e-9 허용 오차로 판정한다
        r = risk_with_shares([0.5 + 1e-12, 0.5 - 1e-12], 0.14 + 1e-12)
        assert warnings(r, stocks(2), ["a", "b"], self.neutral, 0.14) == []

    def test_sigma_over_target(self):
        assert {"type": "sigma_over_target"} in warnings(risk_with_shares([1.0], 0.15), stocks(1), ["asset-index"],
                                                         self.neutral, 0.14)
        assert warnings(risk_with_shares([1.0], 0.14), stocks(1), ["asset-index"], self.neutral, 0.14) == []

    def test_limit_view_drops_index_group(self):
        shares, groups = limit_view(np.array([0.5, 0.3, 0.2]), ["asset-index", "g1", "g1"])
        assert np.allclose(shares, [0.0, 0.3, 0.2]) and groups == {"g1": 0.5}

    def test_warnings_skip_index_rows_and_group(self):
        # 명세서 3.6: 시장 전체 지수 ETF는 자산·묶음 한도를 보지 않는다(σ_p에는 들어간다)
        r = risk_with_shares([0.7, 0.3])
        assert warnings(r, stocks(2), ["asset-index", "g1"], self.neutral, 0.14, check_assets=True) == []


class ReviewRegressionTests(SimpleTestCase):
    def test_correlation_constant_only_in_common_window_is_filled(self):
        # b는 앞쪽에만 변동이 있고 최근 60주는 그대로, c는 60주 이력: 공통 구간에서 b의 표준편차가 0이다
        df = df_with_lengths({"a": 156, "b": 156, "c": 60})
        df["b"] = df["a"]
        df.iloc[-60:, 1] = 0.0
        corr = correlation(df)
        assert corr[0, 1] == corr[1, 2] == 0.3 and not np.isnan(corr).any()

    def test_asset_warning_for_cash_names_currency(self):
        assets = [{"cash_currency": "USD"}, *stocks(4)]
        w = warnings(risk_with_shares([0.35, 0.2, 0.15, 0.15, 0.15]), assets, ["asset-cash", "a", "b", "c", "d"],
                     PROFILES["neutral"], 0.14)
        assert w == [{"type": "asset_over_limit", "cash_currency": "USD"}]
