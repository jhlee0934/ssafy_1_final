"""자산 비율 템플릿과 적용 비율(설계 2026-12-08 4.1~4.3·4.8). 계산은 DB 없이 손계산 값으로, SPY 이력을 읽는 us_calm_ratio만 DB로 시험한다."""
from datetime import date

import numpy as np
import pandas as pd
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from market.models import Instrument, PriceDaily, VolForecast
from risk.allocation import (allocation_off, applied_allocation, asset_group, blended_f, current_allocation,
                             index_fill_shares, last_check_date, market_shares, next_check_date, stock_shift, target_sigma)
from risk.data import us_calm_ratio
from risk.profiles import CALM_LOOKBACK, CALM_WINDOW, PROFILES, TEMPLATES
from risk.tests.test_evaluate import LOCMEM


def shift(f):
    # 시장 하나뿐이고 누르지 않을 때의 주식 이동폭(설계 4.2): Δ = −(F − 50) / 50 × 10%p
    return -(f - 50) / 50 * 0.10


class AppliedAllocationTests(SimpleTestCase):
    def check(self, got, stock, bond, cash):
        for g, v in (("stock", stock), ("bond", bond), ("cash", cash)):
            self.assertAlmostEqual(got[g], v, places=9, msg=g)

    def test_greed_moves_stock_to_cash(self):
        # 설계 2의 예: 탐욕 78이면 공격형 주식 75% → 69%
        self.check(applied_allocation(TEMPLATES["aggressive"], shift(78)), 0.694, 0.15, 0.156)

    def test_fear_moves_cash_to_stock(self):
        self.check(applied_allocation(TEMPLATES["aggressive"], shift(22)), 0.806, 0.15, 0.044)

    def test_fear_takes_from_bond_when_cash_runs_out(self):
        self.check(applied_allocation({"stock": .85, "bond": .10, "cash": .05}, shift(0)), 0.95, 0.05, 0.0)

    def test_stock_clamped_at_zero_gives_cash_only_what_moved(self):
        self.check(applied_allocation({"stock": .05, "bond": .45, "cash": .50}, shift(100)), 0.0, 0.45, 0.55)

    def test_neutral_f_keeps_base(self):
        self.check(applied_allocation(TEMPLATES["neutral"], 0.0), 0.55, 0.30, 0.15)


class SentimentAndShareTests(SimpleTestCase):
    def test_blended_f_weights_by_market_share(self):
        self.assertAlmostEqual(blended_f({"kr": 78, "us": 40}, {"kr": .25, "us": .75}), 49.5)

    def test_missing_market_counts_as_50(self):
        self.assertAlmostEqual(blended_f({"kr": 78}, {"kr": .5, "us": .5}), 64)

    def test_market_shares_ignore_cash(self):
        assets = [
            {"market": "kr", "symbol": "A", "asset_class": "equity", "value_krw": 300.0},
            {"market": "us", "symbol": "B", "asset_class": "bond", "value_krw": 100.0},
            {"cash_currency": "KRW", "asset_class": "cash", "value_krw": 600.0},
        ]
        shares = market_shares(assets)
        self.assertAlmostEqual(shares["kr"], 0.75)
        self.assertAlmostEqual(shares["us"], 0.25)

    def test_index_fill_shares_ignore_bonds(self):
        bond = {"market": "kr", "asset_class": "bond", "value_krw": 300.0}
        assert index_fill_shares([bond]) == {"kr": .5, "us": .5}
        assert index_fill_shares([bond, {"market": "us", "asset_class": "equity", "value_krw": 10.0}]) == {"kr": 0, "us": 1}

    def test_index_fill_shares_count_360750_as_us(self):
        held = [{"market": "kr", "symbol": s, "asset_class": "equity", "value_krw": 100.0} for s in ("069500", "360750")]
        assert index_fill_shares(held) == {"kr": .5, "us": .5}
        # 목표 변동성·심리 지수에 쓰는 시장 몫은 상장 시장 그대로다
        assert market_shares(held) == {"kr": 1, "us": 0}

    def test_market_shares_default_half(self):
        assert market_shares([{"cash_currency": "KRW", "asset_class": "cash", "value_krw": 600.0}]) == {"kr": .5, "us": .5}

    def test_asset_group(self):
        assert asset_group({"cash_currency": "KRW", "asset_class": "cash"}) == "cash"
        assert asset_group({"cash_currency": "USD", "asset_class": "cash"}) == "cash"
        assert asset_group({"market": "kr", "asset_class": "cash"}) == "cash"
        assert asset_group({"market": "kr", "asset_class": "bond"}) == "bond"
        for cls in ("equity", "commodity", "other", None):
            assert asset_group({"market": "kr", "asset_class": cls}) == "stock", cls

    def test_current_allocation(self):
        got = current_allocation(np.array([600.0, 300.0, 100.0]), ["stock", "bond", "cash"])
        assert got == {"stock": .6, "bond": .3, "cash": .1}


class AllocationOffTests(SimpleTestCase):
    def test_band_boundary_is_inside(self):
        assert allocation_off({"stock": .60, "bond": .25, "cash": .15}, {"stock": .55, "bond": .30, "cash": .15}) == []

    def test_allocation_off_lists_groups_in_order(self):
        off = allocation_off({"stock": .82, "bond": .09, "cash": .09}, {"stock": .69, "bond": .15, "cash": .16})
        assert [w["group"] for w in off] == ["stock", "bond", "cash"]
        assert off[0] == {"type": "allocation_off", "group": "stock", "current": .82, "applied": .69}


class StockShiftTests(SimpleTestCase):
    # 스터디 2026-12-08 결정: 국내는 공포 쪽 이동을 끄고, 미국은 평소 σ ÷ 현재 σ(1 이하)로 누른다
    KR, US = {"kr": 1.0, "us": 0.0}, {"kr": 0.0, "us": 1.0}

    def test_kr_fear_side_is_off(self):
        assert stock_shift({"kr": 22}, self.KR, None) == 0.0

    def test_kr_greed_side_stays(self):
        self.assertAlmostEqual(stock_shift({"kr": 78}, self.KR, None), -0.056)

    def test_us_damped_by_calm_ratio(self):
        self.assertAlmostEqual(stock_shift({"us": 22}, self.US, 0.5), 0.028)
        self.assertAlmostEqual(stock_shift({"us": 78}, self.US, 0.5), -0.028)

    def test_us_calm_ratio_capped_at_one_or_missing(self):
        self.assertAlmostEqual(stock_shift({"us": 22}, self.US, 2.0), 0.056)
        self.assertAlmostEqual(stock_shift({"us": 22}, self.US, None), 0.056)

    def test_mixed_by_market_share(self):
        # 국내 공포는 0, 미국 공포 0.056 × 0.5(몫) × 0.8(누르기)
        self.assertAlmostEqual(stock_shift({"kr": 22, "us": 22}, {"kr": .5, "us": .5}, 0.8), 0.0224)

    def test_missing_market_does_not_move(self):
        assert stock_shift({}, {"kr": .5, "us": .5}, 0.5) == 0.0


class TargetSigmaTests(SimpleTestCase):
    def test_target_sigma_by_market_multiplier(self):
        # 국내 σ 0.2는 상한(안정 15·중립 25%) 아래라 배수만 곱한다
        # 상관 1이면 두 시장 항의 단순 합이다
        shares = {"kr": .75, "us": .25}
        self.assertAlmostEqual(target_sigma({"kr": .2, "us": .2}, shares, PROFILES["neutral"], 1.0), 0.2125)
        self.assertAlmostEqual(target_sigma({"kr": .2, "us": .2}, shares, PROFILES["stable"], 1.0), 0.1275)

    def test_kr_term_capped(self):
        # 국내 σ 0.5 × 배수가 상한을 넘으면 상한(안정 15·중립 25·공격 35%)을 쓴다. 미국은 상한이 없다
        shares = {"kr": .75, "us": .25}
        self.assertAlmostEqual(target_sigma({"kr": .5, "us": .4}, shares, PROFILES["neutral"], 1.0), .75 * .25 + .25 * .5)
        self.assertAlmostEqual(target_sigma({"kr": .5}, {"kr": 1.0, "us": 0.0}, PROFILES["aggressive"], 1.0), 0.35)
        self.assertAlmostEqual(target_sigma({"kr": .5}, {"kr": 1.0, "us": 0.0}, PROFILES["stable"], 1.0), 0.15)

    def test_mixed_target_keeps_diversification(self):
        # 시장 사이 상관이 1보다 낮으면 σ_p처럼 목표도 분산 효과만큼 낮아진다
        shares = {"kr": .5, "us": .5}
        a, b = .5 * .2, .5 * .2 * 1.25
        self.assertAlmostEqual(target_sigma({"kr": .2, "us": .2}, shares, PROFILES["neutral"], 0.0), (a * a + b * b) ** .5)
        self.assertAlmostEqual(target_sigma({"kr": .2, "us": .2}, shares, PROFILES["neutral"], 0.4),
                               (a * a + b * b + 2 * .4 * a * b) ** .5)

    def test_single_market_target_ignores_correlation(self):
        for rho in (0.0, 0.5, 1.0):
            self.assertAlmostEqual(target_sigma({"kr": .2}, {"kr": 1.0, "us": 0.0}, PROFILES["neutral"], rho), 0.2)
            self.assertAlmostEqual(target_sigma({"us": .2}, {"kr": 0.0, "us": 1.0}, PROFILES["neutral"], rho), 0.25)


class NextCheckDateTests(SimpleTestCase):
    def test_next_check_skips_past_dates(self):
        assert next_check_date(date(2026, 1, 10), 6, date(2026, 12, 8)) == date(2027, 1, 10)

    def test_next_check_today_counts(self):
        assert next_check_date(date(2026, 6, 8), 6, date(2026, 12, 8)) == date(2026, 12, 8)

    def test_next_check_month_end_does_not_drift(self):
        assert next_check_date(date(2026, 8, 31), 6, date(2026, 12, 8)) == date(2027, 2, 28)
        assert next_check_date(date(2026, 8, 31), 6, date(2027, 3, 1)) == date(2027, 8, 31)


# 개발 서버와 같은 Redis를 쓰면 setUp의 clear가 그 캐시를 지우고 테스트 기준일 값(calm:us:*, risk:as_of)이 남는다
@override_settings(CACHES=LOCMEM)
class UsCalmRatioTests(TestCase):
    def setUp(self):
        cache.clear()
        self.spy = Instrument.objects.create(market="us", symbol="SPY", currency="USD", name="SPY", is_etf=True,
                                             asset_class="equity", risk_bucket="risky")
        days = pd.bdate_range(end="2020-06-30", periods=CALM_LOOKBACK + CALM_WINDOW + 1)
        # 일간 로그수익률을 ±1%로 번갈아 두다 마지막 20일만 ±2%로 둔다: 평소 20일 σ는 현재의 절반
        sign = np.where(np.arange(len(days) - 1) % 2 == 0, 1.0, -1.0)
        rets = np.where(np.arange(len(days) - 1) < CALM_LOOKBACK, 0.01, 0.02) * sign
        closes = 100 * np.exp(np.concatenate([[0.0], np.cumsum(rets)]))
        PriceDaily.objects.bulk_create(PriceDaily(instrument=self.spy, date=d.date(), close=float(c))
                                       for d, c in zip(days, closes))
        VolForecast.objects.create(instrument=self.spy, as_of=days[-1].date(), sigma_ann=0.2, method="har@1")

    def test_normal_over_current(self):
        # 평소 = 직전 252개 창의 중앙값(앞 19개 창만 ±2%가 섞인다), 현재 = 마지막 창
        self.assertAlmostEqual(us_calm_ratio(), 0.5)

    def test_short_history_is_none(self):
        PriceDaily.objects.filter(instrument=self.spy).order_by("date").first().delete()
        assert us_calm_ratio() is None


class LastCheckDateTests(SimpleTestCase):
    def test_today_counts(self):
        assert last_check_date(date(2026, 6, 8), 6, date(2026, 12, 8)) == date(2026, 12, 8)

    def test_none_before_first_check(self):
        assert last_check_date(date(2026, 6, 8), 6, date(2026, 12, 7)) is None

    def test_latest_past_check(self):
        assert last_check_date(date(2026, 1, 10), 2, date(2026, 12, 8)) == date(2026, 11, 10)

    def test_month_end_does_not_drift(self):
        assert last_check_date(date(2026, 8, 31), 6, date(2027, 3, 1)) == date(2027, 2, 28)
        assert last_check_date(date(2026, 8, 31), 6, date(2027, 8, 31)) == date(2027, 8, 31)
