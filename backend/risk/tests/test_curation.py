"""큐레이션 계산(설계 6.3). 손으로 풀 수 있는 자산 1~3개 예제로 시험한다."""
import math
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
from django.test import SimpleTestCase

from risk.calc import correlation, group_risk_share, portfolio_risk
from risk.curation import (amount_for_weight, bundle_card, erc_weights, held_exclusions, joint_corr, limits_ok, max_weight,
                           min_sigma_weight, mix, rec_risk_score, select, size_card, slots, split)
from risk.profiles import PROFILES, Profile

NEUTRAL = PROFILES["neutral"]
# 한도를 풀어 σ 기준선만 보게 한 중립형
LOOSE = Profile(1.0, 1.0, 70, 0.15, 1.0, 1.0)


def weekly(seed, n=156):
    return pd.Series(np.random.default_rng(seed).normal(0, 0.03, n), index=pd.date_range("2023-01-06", periods=n, freq="W-FRI"))


class RecRiskScoreTests(SimpleTestCase):
    def test_rec_risk_score_weights_and_penalty(self):
        assert math.isclose(rec_risk_score(40, 20, 60, 7.4), 0.25 * 40 + 0.25 * 20 + 0.5 * 60 + 7.4)

    def test_rec_risk_score_renormalizes_missing(self):
        # 재무가 비면 하락·유동성 비중(0.25 + 0.25)으로만 나눈다(명세서 3.2 총점과 같은 방식)
        assert math.isclose(rec_risk_score(40, 20, None, None), (0.25 * 40 + 0.25 * 20) / 0.5)

    def test_rec_risk_score_caps_100_and_all_missing_none(self):
        assert rec_risk_score(100, 100, 100, 17.3) == 100
        assert rec_risk_score(None, None, None, 7.4) is None


class MoneyTests(SimpleTestCase):
    def test_amount_for_weight_from_cash(self):
        assert math.isclose(amount_for_weight(np.array([900.0, 100.0]), 1, 0.1), 100.0)

    def test_amount_for_weight_needs_new_money(self):
        assert math.isclose(amount_for_weight(np.array([900.0, 100.0]), 1, 0.2), 0.2 * 900 / 0.8)

    def test_mix_spends_cash_first(self):
        m = mix(np.array([900.0, 100.0]), 1, 225.0)
        assert math.isclose(m.total, 1125.0) and math.isclose(m.cash_used, 100.0)
        assert np.allclose(m.weights, [0.8, 0.0, 0.2])

    def test_mix_without_cash_is_new_money(self):
        m = mix(np.array([1000.0]), None, 100.0)
        assert math.isclose(m.total, 1100.0) and m.cash_used == 0
        assert np.allclose(m.weights, [1000 / 1100, 100 / 1100])

    def test_mix_weights_sum_to_one(self):
        assert math.isclose(mix(np.array([300.0, 500.0, 200.0]), 2, 50.0).weights.sum(), 1.0)


class SearchTests(SimpleTestCase):
    def test_max_weight_returns_cap_when_ok(self):
        assert max_weight(lambda w: True, 0.15) == 0.15

    def test_max_weight_finds_boundary(self):
        assert abs(max_weight(lambda w: w <= 0.0731, 0.15) - 0.0731) < 1e-4

    def test_min_sigma_weight_convex(self):
        assert abs(min_sigma_weight(lambda w: (w - 0.06) ** 2 + 0.1, 0.15) - 0.06) < 1e-4


class SizeCardTests(SimpleTestCase):
    def sized(self, values, cash, sigmas, corr, ids, price, profile=NEUTRAL, check_assets=False, target=0.14):
        held = np.asarray(values, dtype=float)
        w = held / held.sum()
        s = np.asarray(sigmas, dtype=float)
        c = np.asarray(corr, dtype=float)
        n = len(held)
        before = math.sqrt(max((w * s[:n]) @ c[:n, :n] @ (w * s[:n]), 0.0))
        return size_card(held, cash, s, c, ids, price, profile, check_assets, before, target), before

    def test_size_card_within_target_hits_sigma_line(self):
        # 주식(σ 0.10) 900만 원 + 원화 현금 100만 원, 후보 σ 0.70 상관 0. 목표 14% × 0.95 = 13.3%에서 멈춘다
        got, _ = self.sized([9e6, 1e6], 1, [0.10, 0.0, 0.70], np.eye(3), ["g-1", "asset-cash", "g-2"], 1000.0,
                            profile=LOOSE)
        assert got.sigma_after <= 0.133 + 1e-9 and abs(got.sigma_after - 0.133) < 1e-3
        assert math.isclose(got.cash_used, 1e6) and got.quantity == math.floor(got.amount / 1000.0)

    def test_size_card_respects_cluster_limit(self):
        # 위험 묶음이 넣은 뒤 3개라 묶음 한도를 본다(2개 이하면 보지 않는다: 명세서 3.5 큐레이션 8번)
        got, _ = self.sized([4.5e6, 4.5e6, 1e6], 2, [0.10, 0.10, 0.0, 0.70], np.eye(4),
                            ["g-1", "g-3", "asset-cash", "g-2"], 1000.0)
        share = (got.weight * 0.70) ** 2 / got.sigma_after**2
        assert share <= NEUTRAL.cluster_limit + 1e-6

    def test_cash_only_portfolio_sizes_by_target(self):
        # 원화 현금만: 후보 하나의 σ_p = w × 0.40. 0.133 ÷ 0.40 = 0.3325가 카드 상한 15%보다 커서 15%
        got, before = self.sized([1e7], 0, [0.0, 0.40], np.eye(2), ["asset-cash", "g-2"], 10_000.0)
        assert before == 0
        assert got.quantity == 150 and math.isclose(got.cash_used, 1.5e6) and math.isclose(got.sigma_after, 0.06)

    def test_cash_plus_one_small_holding_keeps_size(self):
        # 설계 10절(2026-12-07 결정): 현금만 있다가 작은 주식 1주를 더했다고 카드가 끊기거나 크게 줄지 않는다
        q0, _ = self.sized([1e7], 0, [0.0, 0.30], np.eye(2), ["asset-cash", "g-2"], 10_000.0)
        q1, _ = self.sized([1e7, 7e4], 0, [0.0, 0.30, 0.30], np.eye(3), ["asset-cash", "g-1", "g-2"], 10_000.0)
        assert q1 is not None and q1.quantity >= 0.9 * q0.quantity

    def test_size_card_zero_share_is_none(self):
        got, _ = self.sized([9e6, 1e6], 1, [0.10, 0.0, 0.30], np.eye(3), ["g-1", "asset-cash", "g-2"], 1e9)
        assert got is None

    def test_size_card_over_target_lowers_sigma(self):
        # 주식 σ 0.30 하나(현금 없음)는 목표선 13.3%를 넘는다. 상관 0인 σ 0.10 후보는 σ를 낮춘다
        got, before = self.sized([1e7], None, [0.30, 0.10], np.eye(2), ["g-1", "g-2"], 1000.0)
        assert got is not None and got.sigma_after < before and got.cash_used == 0
        assert got.weight <= NEUTRAL.card_cap + 1e-9

    def test_size_card_over_target_needs_lower_sigma(self):
        # 같은 주식과 상관 1이고 더 출렁이는 후보는 넣을수록 σ가 오르기만 해 0주 → None
        got, _ = self.sized([1e7], None, [0.30, 0.60], np.ones((2, 2)), ["g-1", "g-2"], 1000.0)
        assert got is None

    def test_size_card_over_target_needs_visible_drop(self):
        # σ 0.30 주식과 상관 0.99인 같은 σ 후보는 15%를 넣어도 σ가 0.04%p만 준다. 화면(소수 첫째 자리)에서는
        # '30.0% → 30.0%'라 카드가 되지 못한다
        corr = np.array([[1.0, 0.99], [0.99, 1.0]])
        got, before = self.sized([1e7], None, [0.30, 0.30], corr, ["g-1", "g-2"], 1000.0)
        assert before - 0.30 < 1e-12 and got is None

    def test_over_target_min_sigma_past_cash_kink(self):
        # 현금을 다 쓰는 비중(0.1)에서 σ_p(w)가 꺾여 [0, 카드 상한] 전체로는 볼록하지 않다. 0 근처의 국소 최소에
        # 머물지 않고 상한 끝(45.0% → 42.6%)을 찾아야 한다(최종 리뷰 재현)
        got, before = self.sized([9e6, 1e6], 1, [0.5, 0.0, 0.2], np.eye(3), ["g-1", "asset-cash", "g-2"], 1000.0)
        assert math.isclose(before, 0.45) and got is not None and got.sigma_after < 0.43

    def test_size_card_allows_preexisting_cluster_excess_if_not_worse(self):
        # 같은 군집 g-1의 두 주식이 위험의 100%(한도 50% 초과)여도, 다른 군집 후보가 그 몫을 줄이면 카드가 나온다
        corr = np.array([[1, 0.5, 0, 0], [0.5, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)
        got, _ = self.sized([5e6, 5e6, 1e7], 2, [0.2, 0.2, 0.0, 0.2], corr, ["g-1", "g-1", "asset-cash", "g-2"], 1000.0)
        assert got is not None and got.quantity > 0


def flat_corr(n, rho=0.3):
    """칸 n개 상관 행렬. 원화 현금 칸은 σ가 0이라 상관값이 결과에 영향을 주지 않는다."""
    c = np.full((n, n), rho)
    np.fill_diagonal(c, 1.0)
    return c


class BundleCardTests(SimpleTestCase):
    # 주식 100만 원(σ .2) + 원화 현금 100만 원, 후보 σ .2·1만 원. 위험 묶음이 둘뿐이라 한도는 보지 않는다
    VALUES = np.array([1_000_000.0, 1_000_000.0])
    IDS = ["A", "asset-cash", "B"]

    def bundle(self, budget, sigma=0.2):
        return bundle_card(self.VALUES, 1, np.array([0.2, 0.0, sigma]), flat_corr(3), self.IDS, 10_000, NEUTRAL,
                           False, budget)

    def test_bundle_budget_binds(self):
        b = self.bundle(200_000)
        assert b.quantity == 20 and b.amount == 200_000 and b.cash_used == 200_000

    def test_bundle_card_cap_binds(self):
        # 0.15 × 200만 원 = 30만 원
        assert self.bundle(500_000).quantity == 30

    def test_bundle_ignores_target_sigma(self):
        s = np.array([0.2, 0.0, 0.9])
        before = portfolio_risk(self.VALUES / self.VALUES.sum(), s[:2], flat_corr(2), 1.0).sigma_p
        assert size_card(self.VALUES, 1, s, flat_corr(3), self.IDS, 10_000, NEUTRAL, False, before, 0.05) is None
        b = self.bundle(200_000, sigma=0.9)
        assert b.quantity == 20 and b.sigma_after > before

    def test_bundle_respects_cumulative_cluster_limit(self):
        # A·B·C 세 묶음(C는 앞서 담은 카드) + 원화 현금, 후보도 C. C의 위험 기여가 한도 50%에서 멈춘다
        values = np.array([300_000.0, 300_000.0, 150_000.0, 250_000.0])
        sigmas = np.array([0.1, 0.1, 0.3, 0.0, 0.3])
        ids = ["A", "B", "C", "asset-cash", "C"]
        corr = flat_corr(5)
        b = bundle_card(values, 3, sigmas, corr, ids, 1_000, NEUTRAL, False, 150_000)
        assert b is not None and 0 < b.quantity < 150

        def ok(q):
            w = mix(values, 3, q * 1_000.0).weights
            base = portfolio_risk(values / values.sum(), sigmas[:4], corr[:4, :4], 1.0)
            return limits_ok(w, sigmas, corr, ids, values, NEUTRAL, False, base.risk_share,
                             group_risk_share(base.risk_share, ids[:4]))

        assert ok(b.quantity) and not ok(b.quantity + 1)


class IndexLimitTests(SimpleTestCase):
    def test_limits_ok_ignores_index_group(self):
        # 안정형 묶음 한도 40%. 지수 칸(41.9%)과 상관 0.95인 후보를 넣으면 지수 묶음이 42.3%로 올라 예전에는 막혔다.
        # 명세서 3.6: 지수 묶음은 한도를 보지 않으므로 통과다
        values = np.array([300_000.0, 250_000.0, 250_000.0, 200_000.0])
        sigmas = np.array([0.2, 0.2, 0.2, 0.0, 0.3])
        corr = np.eye(5)
        corr[0, 4] = corr[4, 0] = 0.95
        ids = ["asset-index", "A", "B", "asset-cash", "C"]
        base = portfolio_risk(values / values.sum(), sigmas[:4], corr[:4, :4], 1.0)
        w = mix(values, 3, 20_000.0).weights
        assert limits_ok(w, sigmas, corr, ids, values, PROFILES["stable"], False, base.risk_share,
                         group_risk_share(base.risk_share, ids[:4]))


class JointCorrTests(SimpleTestCase):
    def test_held_block_keeps_evaluate_corr(self):
        # 후보의 빈 주 때문에 공통 구간이 52주 아래로 줄어도 보유 자산끼리의 상관은 evaluate 값 그대로다
        base = weekly(1)
        held = pd.concat([base.iloc[-60:], (base + weekly(3) * 0.1).iloc[-60:]], axis=1, keys=[0, 1])
        corr_held = correlation(held)
        assert corr_held[0, 1] > 0.9
        cand = weekly(2)
        cand.iloc[-10:] = np.nan
        want = np.full((3, 3), 0.3)
        want[:2, :2] = corr_held
        np.fill_diagonal(want, 1.0)
        assert np.allclose(joint_corr(corr_held, held, cand), want)

    def test_not_psd_returns_none(self):
        held = pd.concat([weekly(1), weekly(3)], axis=1, keys=[0, 1])
        corr_held = np.array([[1.0, -1.0], [-1.0, 1.0]])
        assert joint_corr(corr_held, held, weekly(2).iloc[-30:]) is None


def c(symbol, market, branch, cap, held=False):
    return SimpleNamespace(symbol=symbol, market=market, branch=branch, cap_krw=cap, held=held)


def names(items):
    return [x.symbol for x in items]


class SlotsTests(SimpleTestCase):
    def test_slots_biggest_per_slot_interleaved(self):
        pool = [c("B", "kr", "gs-1", 200), c("A", "kr", "gs-1", 300), c("C", "kr", "gs-2", 250),
                c("Y", "us", "gs-2", 100), c("X", "us", "gs-1", 900)]
        assert names(slots(pool)) == ["A", "B", "X", "C", "Y"]

    def test_slots_skips_slot_when_biggest_is_held(self):
        pool = [c("A", "kr", "gs-1", 300, held=True), c("B", "kr", "gs-1", 200), c("C", "kr", "gs-2", 100)]
        assert names(slots(pool)) == ["C"]

    def test_slots_drops_held_runner_up_within_three(self):
        pool = [c(s, "kr", "gs-1", cap, held=(s == "B")) for s, cap in zip("ABCDE", (500, 400, 300, 200, 100))]
        assert names(slots(pool)) == ["A", "C"]

    def test_slots_four_per_market(self):
        pool = [c(str(k), "kr", f"gp-{k}", 10 - k) for k in range(6)]
        assert names(slots(pool)) == ["0", "1", "2", "3"]

    def test_slots_ignores_missing_cap(self):
        pool = [c("A", "kr", "gs-1", None), c("B", "kr", "gs-1", 10), c("Z", "us", "gs-1", None)]
        assert names(slots(pool)) == ["B"]


class SelectTests(SimpleTestCase):
    ORDERED = [c("A", "kr", "gs-1", 3), c("B", "kr", "gs-1", 2), c("X", "us", "gs-1", 9)]

    def test_select_one_per_market_slot(self):
        assert select(self.ORDERED, lambda x: x.symbol) == ["A", "X"]

    def test_select_falls_back_within_slot(self):
        assert select(self.ORDERED, lambda x: None if x.symbol == "A" else x.symbol) == ["B", "X"]

    def test_select_stops_at_limit(self):
        calls = []
        assert select(self.ORDERED, lambda x: calls.append(x.symbol) or x.symbol, limit=1) == ["A"] and calls == ["A"]


class HeldExclusionTests(SimpleTestCase):
    def test_small_held_subcluster_not_excluded(self):
        # 설계 10절(2026-12-07 결정): 보유 하위 군집은 위험 기여가 군집 한도의 절반 이상일 때만 후보에서 뺀다
        ids = ["g-1", "g-2", "asset-cash"]
        assert held_exclusions(ids, np.array([0.05, 0.95, 0.0]), 0.5) == {"g-2"}
        assert held_exclusions(ids, np.array([0.30, 0.70, 0.0]), 0.5) == {"g-1", "g-2"}


INF = float("inf")


class SplitTests(SimpleTestCase):
    def test_equal_sigma_equal_amounts(self):
        assert split(1000, [1, 1], [100, 100], [INF, INF]) == [5, 5]

    def test_inverse_sigma_ratio(self):
        # σ 0.2와 0.4 → 몫 2 : 1
        assert split(300, [1 / 0.2, 1 / 0.4], [10, 10], [INF, INF]) == [20, 10]

    def test_card_cap_overflow_goes_to_others(self):
        assert split(300, [1, 1], [10, 10], [50, INF]) == [5, 25]

    def test_expensive_card_is_sized_first(self):
        # 목표 200씩. 싼 카드부터 채우면 250짜리 한 주를 살 돈이 남지 않는다
        assert split(400, [1, 1], [250, 50], [INF, INF]) == [1, 3]

    def test_rounds_down_when_closer(self):
        assert split(250, [1, 1], [100, 100], [INF, INF]) == [1, 1]

    def test_leftover_goes_one_share_at_a_time(self):
        assert split(280, [1, 1], [100, 10], [INF, INF]) == [1, 18]

    def test_every_card_gets_a_share_when_budget_allows(self):
        # 리뷰 재현: 반올림으로 비싼 카드부터 정하면 앞 카드가 목표보다 올려 잡아 5.5만 원 대표가 0주가 됐다
        prices = [55_000, 450_000, 200_000, 330_000, 250_000, 80_000]
        q = split(1_500_000, [1 / s for s in (.30, .30, .45, .28, .30, .28)], prices, [INF] * 6)
        assert min(q) >= 1 and sum(n * p for n, p in zip(q, prices)) <= 1_500_000, q

    def test_nothing_affordable(self):
        assert split(90, [1, 1], [100, 200], [INF, INF]) == [0, 0]

    def test_never_exceeds_budget_or_cap(self):
        q = split(1_000_000, [5, 3, 2], [70_000, 33_000, 410_000], [400_000, 400_000, 400_000])
        spent = [n * p for n, p in zip(q, (70_000, 33_000, 410_000))]
        assert sum(spent) <= 1_000_000 and all(x <= 400_000 for x in spent) and q[2] == 0


class ErcWeightsTests(SimpleTestCase):
    def contributions(self, w, s, c):
        cov = np.outer(s, s) * c
        rc = w * (cov @ w)
        return rc / rc.sum()

    def test_equal_risk_contributions(self):
        # 두 카드가 서로 닮고(상관 0.8) 셋째가 따로 놀면 1/σ는 닮은 둘에 위험을 몰아준다. ERC는 셋을 같게 맞춘다
        s = np.array([0.2, 0.2, 0.2])
        c = np.array([[1.0, 0.8, 0.0], [0.8, 1.0, 0.0], [0.0, 0.0, 1.0]])
        w = erc_weights(s, c)
        assert np.isclose(w.sum(), 1.0) and np.allclose(self.contributions(w, s, c), 1 / 3, atol=1e-6)
        assert w[2] > w[0] and np.isclose(w[0], w[1])

    def test_uncorrelated_matches_inverse_sigma(self):
        # 상관이 0이면 ERC 비중은 1/σ 비중과 같다
        s = np.array([0.1, 0.2, 0.4])
        w = erc_weights(s, np.eye(3))
        assert np.allclose(w, (1 / s) / (1 / s).sum(), atol=1e-6)

    def test_falls_back_to_inverse_sigma(self):
        # 카드가 하나이거나 공분산이 양정치가 아니면(상관 1인 두 카드) 1/σ 비중을 쓴다
        assert np.allclose(erc_weights([0.3], np.eye(1)), [1.0])
        s = np.array([0.1, 0.3])
        assert np.allclose(erc_weights(s, np.ones((2, 2))), [0.75, 0.25])

    def test_judges_solution_not_success_flag(self):
        # 선 탐색이 ABNORMAL(success=False)로 끝나도 위험 기여가 고르면 그 해를 쓰고, 고르지 않으면 1/σ로 돌아간다
        s, c = np.array([0.1, 0.2, 0.4]), np.array([[1.0, 0.8, 0.0], [0.8, 1.0, 0.0], [0.0, 0.0, 1.0]])
        good = erc_weights(s, c)
        assert not np.allclose(good, [4 / 7, 2 / 7, 1 / 7])
        with patch("risk.curation.minimize", return_value=SimpleNamespace(x=good * 7, success=False)):
            assert np.allclose(erc_weights(s, c), good)
        with patch("risk.curation.minimize", return_value=SimpleNamespace(x=np.ones(3), success=True)):
            assert np.allclose(erc_weights(s, c), [4 / 7, 2 / 7, 1 / 7])
