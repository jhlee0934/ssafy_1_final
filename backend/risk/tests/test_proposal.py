import numpy as np
from django.test import SimpleTestCase

from risk.calc import TOL, group_risk_share, portfolio_risk
from risk.profiles import BAND, PROFILES
from risk.proposal import ROUND_MARGIN, _worst, concentrate, grow, preserve, to_quantities, trim

NEUTRAL, STABLE = PROFILES["neutral"], PROFILES["stable"]


def corr_matrix(n, rho=0.3, blocks=None):
    """칸 n개 상관 행렬. 마지막 칸은 원화 현금(상관 0). blocks={(i, j): ρ}로 칸 쌍마다 덮어쓴다."""
    c = np.full((n, n), rho)
    c[-1, :] = c[:, -1] = 0.0
    for (i, j), v in (blocks or {}).items():
        c[i, j] = c[j, i] = v
    np.fill_diagonal(c, 1.0)
    return c


# 명세서 4.3 예시: 두 종목 σ 0.25, 상관 0.3, 50주 × 50,000원, 원화 현금 칸은 비어 있다
W = np.array([0.5, 0.5, 0.0])
S = np.array([0.25, 0.25, 0.0])
C = corr_matrix(3)
SIGMA_P = 0.25 * np.sqrt(0.65)


class PreserveTests(SimpleTestCase):
    def test_halves_the_cut_and_takes_it_back_from_growers(self):
        # A 60→20(절반이면 40), B 30→30, 지수 0→15, 현금 10→35. 되돌린 20은 늘어난 40(15+25)에서 비례로 뺀다
        v = preserve(np.array([60.0, 30, 0, 10]), np.array([20.0, 30, 15, 35]), {0: 1.0, 1: 1.0}, {0, 1}, 3)
        np.testing.assert_allclose(v, [40, 30, 7.5, 22.5])

    def test_keeps_one_share_and_never_exceeds_start(self):
        # 한 주 값 50인 A는 절반(30)이 아니라 한 주(50)를 남긴다. 한 주보다 적게 가진 B는 가진 만큼만 남긴다
        v = preserve(np.array([60.0, 20, 0]), np.array([0.0, 0, 80]), {0: 50.0, 1: 50.0}, {0, 1}, 2)
        np.testing.assert_allclose(v, [50, 20, 10])

    def test_cells_outside_floor_keep_the_full_cut(self):
        np.testing.assert_allclose(preserve(np.array([60.0, 40]), np.array([20.0, 80]), {}, {0}, 1), [20, 80])

    def test_my_stocks_never_grow(self):
        # A 60→20(절반이면 40), B 30→70은 30 그대로. 되돌린 20보다 막은 40이 커서 남은 20은 원화 현금에 둔다
        v = preserve(np.array([60.0, 30, 10]), np.array([20.0, 70, 10]), {0: 1.0, 1: 1.0}, {0, 1}, 2)
        np.testing.assert_allclose(v, [40, 30, 30])
        # 막은 몫(10)이 되돌린 몫(20)보다 작으면 모자란 10은 늘어난 지수 칸에서 뺀다
        v = preserve(np.array([60.0, 30, 0, 10]), np.array([20.0, 40, 30, 10]), {0: 1.0, 1: 1.0}, {0, 1}, 3)
        np.testing.assert_allclose(v, [40, 30, 20, 10])


def ALL_STOCK(n):
    """마지막 칸만 원화 현금이고 나머지는 모두 주식인 자산군 목록."""
    return ["stock"] * (n - 1) + ["cash"]


def shares(w, s, c, ids):
    r = portfolio_risk(w, s, c, 1.0)
    return r, group_risk_share(r.risk_share, ids)


STOCK2 = ["stock", "stock", "bond", "cash"]
APPLIED = {"stock": .60, "bond": .25, "cash": .15}


class TrimTests(SimpleTestCase):
    def check(self, got, want):
        assert len(got) == len(want), (got, want)
        for g, w in zip(got, want):
            self.assertAlmostEqual(float(g), w, places=6)

    def test_trim_reverts_grown_stock_first(self):
        t = trim(np.array([600., 200., 50., 150.]), STOCK2, 3, APPLIED, {0: .5, 1: .5}, np.zeros(4))
        self.check(t.values, [400, 200, 50, 350])
        self.assertAlmostEqual(t.sold, 200, places=6)
        assert t.fill.keys() == {"bond"} and t.trimmed == ["stock"]
        self.assertAlmostEqual(t.fill["bond"], 200, places=6)

    def test_trim_reverts_then_proportional(self):
        # 0번만 커졌다(.875 > .85). 되돌림 목표 .85 × 600 = 510이라 190을 덜고, 남은 10은 510:100으로 나눈다
        t = trim(np.array([700., 100., 50., 150.]), STOCK2, 3, APPLIED, {0: .85, 1: .15}, np.zeros(4))
        self.check(t.values, [510 - 10 * 510 / 610, 100 - 10 * 100 / 610, 50, 350])

    def test_new_stock_only_in_proportional_part(self):
        # 2번은 직전 스냅숏 뒤에 산 종목이다. 되돌림(1번 .25 > .2 → 목표 120, 80 덜기)에서는 줄지 않고
        # 남은 120을 400:120:200으로 나누는 단계에서만 준다
        t = trim(np.array([400., 200., 200., 50., 150.]), ["stock", "stock", "stock", "bond", "cash"], 4, APPLIED,
                 {0: .8, 1: .2}, np.zeros(5))
        self.check(t.values, [400 - 120 * 400 / 720, 120 - 120 * 120 / 720, 200 - 120 * 200 / 720, 50, 350])

    def test_short_cash_trims_classes_inside_band(self):
        # 주식 +4.2%p·채권 +3.8%p는 각각 폭 안이지만 현금이 −8%p라 경고가 난다. 둘 다 적용 비율까지 덜어 현금을 채운다
        neutral = {"stock": .55, "bond": .30, "cash": .15}
        t = trim(np.array([592., 338., 70.]), ["stock", "bond", "cash"], 2, neutral, None, np.array([1., 0., 0.]))
        self.check(t.values, [550, 300, 150])
        assert t.trimmed == ["stock", "bond"] and t.fill == {}
        # 현금이 정확히 5%p 모자라면 폭 안이라 덜지 않는다
        t = trim(np.array([580., 320., 100.]), ["stock", "bond", "cash"], 2, neutral, None, np.array([1., 0., 0.]))
        self.check(t.values, [580, 320, 100])
        assert t.trimmed == []

    def test_trim_without_snapshot_follows_risk_share(self):
        t = trim(np.array([600., 200., 200.]), ["stock", "stock", "cash"], 2, {"stock": .60, "bond": 0., "cash": .40},
                 None, np.array([.9, .1, 0.]))
        self.check(t.values, [420, 180, 400])

    def test_risk_share_overflow_moves_to_next(self):
        # 0번 몫 190이 평가액 100을 넘어 남은 90을 1번이 진다
        t = trim(np.array([100., 700., 200.]), ["stock", "stock", "cash"], 2, {"stock": .60, "bond": 0., "cash": .40},
                 None, np.array([.95, .05, 0.]))
        self.check(t.values, [0, 600, 400])

    def test_zero_risk_share_falls_back_to_value(self):
        t = trim(np.array([600., 200., 200.]), ["stock", "stock", "cash"], 2, {"stock": .60, "bond": 0., "cash": .40},
                 None, np.array([0., -.1, 0.]))
        self.check(t.values, [450, 150, 400])

    def test_trim_skips_group_at_band(self):
        # 차이 정확히 5%p는 허용 폭 안이다(경계 포함)
        t = trim(np.array([600., 250., 150.]), ["stock", "bond", "cash"], 2, {"stock": .55, "bond": .30, "cash": .15},
                 None, np.zeros(3))
        assert t.sold == 0 and t.fill == {} and t.trimmed == []
        self.check(t.values, [600, 250, 150])

    def test_bond_trimmed_proportionally(self):
        t = trim(np.array([300., 300., 100., 300.]), ["stock", "bond", "bond", "cash"], 3,
                 {"stock": .30, "bond": .30, "cash": .40}, None, np.zeros(4))
        self.check(t.values, [300, 225, 75, 400])
        assert t.trimmed == ["bond"]

    def test_cash_within_band_still_funds_fill(self):
        t = trim(np.array([490., 320., 190.]), ["stock", "bond", "cash"], 2, {"stock": .55, "bond": .30, "cash": .15},
                 None, np.zeros(3))
        assert t.sold == 0 and t.fill.keys() == {"stock"}
        self.assertAlmostEqual(t.fill["stock"], 40, places=6)

    def test_usd_cash_is_not_spent(self):
        # 현금군 190 중 원화는 30뿐이다. 달러 현금은 환전을 제안하지 않으므로 쓰지 않는다
        t = trim(np.array([490., 320., 30., 160.]), ["stock", "bond", "cash", "cash"], 2,
                 {"stock": .55, "bond": .30, "cash": .15}, None, np.zeros(4))
        self.assertAlmostEqual(t.fill["stock"], 30, places=6)

    def test_short_groups_scaled_when_money_short(self):
        # 주식 .40(적용 .50), 채권 .10(.20), 현금 .50(.30): 필요 100 + 100, 쓸 돈 min(500, 500 − 300) = 200 …
        # 원화 현금을 100만 두고 나머지 400은 달러라 쓸 돈 100 → 50씩
        t = trim(np.array([400., 100., 100., 400.]), ["stock", "bond", "cash", "cash"], 2,
                 {"stock": .50, "bond": .20, "cash": .30}, None, np.zeros(4))
        self.assertAlmostEqual(t.fill["stock"], 50, places=6)
        self.assertAlmostEqual(t.fill["bond"], 50, places=6)
        self.assertAlmostEqual(t.short["stock"], 50, places=6)


class GrowTests(SimpleTestCase):
    def test_grow_proportional_and_none(self):
        v = np.array([400., 100., 0., 500.])
        assert np.allclose(grow(v, [0, 1], 50, 3), [440, 110, 0, 450])
        assert np.allclose(v, [400, 100, 0, 500])
        assert grow(v, [], 50, 3) is None
        assert grow(v, [2], 50, 3) is None


class QuantityTests(SimpleTestCase):
    def test_spec_example_quantities(self):
        # 두 종목을 목표 14%까지 같은 비율로 줄인 비중(34.72주) → 반올림해 35주씩, 원화 현금 1,500,000
        w = np.array([0.5, 0.5, 0.0]) * (0.14 / SIGMA_P)
        w[2] = 1.0 - w.sum()
        q = to_quantities(np.array([50_000, 50_000, 1]), w, 5_000_000, cash=2, step=np.array([1, 1, 0]))
        assert list(q) == [35, 35, 1_500_000]

    def test_fractional_quantity_not_floored_to_integer(self):
        q = to_quantities(np.array([100_000, 50_000, 1]), np.array([0.25, 0.25, 0.5]), 2_750_000,
                          cash=2, step=np.array([1e-6, 1, 0]))
        # 정수 행은 13.75주 → 14주, 소수 행은 자르지 않는다
        assert np.isclose(q[0], 6.875) and q[1] == 14 and q[2] == 2_750_000 - 6.875 * 100_000 - 14 * 50_000

    def test_fractional_and_usd_are_cut_to_their_step(self):
        # 소수 주식은 소수 6자리, 달러 현금은 센트까지. 잘린 차액은 원화 현금으로 간다
        q = to_quantities(np.array([300_000.0, 1_400.0, 1]), np.array([0.1, 0.1, 0.8]), 1_000_000,
                          cash=2, step=np.array([1e-6, 0.01, 0]))
        assert np.isclose(q[0], 0.333333) and np.isclose(q[1], 71.42)
        assert q[2] == round(1_000_000 - 0.333333 * 300_000 - 71.42 * 1_400)

    def test_half_share_rounds_up(self):
        # 명세서 4.3 "0.5주 이상이면 1주". np.round는 0.5를 짝수(0)로 보낸다
        q = to_quantities(np.array([1_000_000, 1]), np.array([0.05, 0.95]), 10_000_000, cash=1,
                          step=np.array([1, 0]))
        assert list(q) == [1, 9_000_000]

    def test_rounding_up_never_makes_cash_negative(self):
        # 2단계 뒤에는 원화 현금이 받은 몫이 없어 올림 비용을 낼 돈이 내림 자투리뿐이다. 모자라면 0주로 둔다
        q = to_quantities(np.array([1_000_000, 100_000, 1]), np.array([0.35, 0.65, 0.0]), 2_000_000,
                          cash=2, step=np.array([1, 1e-6, 0]))
        assert q[0] == 0 and q[2] >= 0 and np.isclose(q[1], 13)

    def test_expensive_share_rounds_to_nearest(self):
        # 1주 130만 원짜리 1.98주를 1주로 내리면 비중 3%p가 원화 현금으로 가 1단계에서 맞춘 비율이 허용 폭 밖으로 나간다
        q = to_quantities(np.array([1_300_000, 1]), np.array([0.066, 0.934]), 39_000_000, cash=1, step=np.array([1, 0]))
        assert list(q) == [2, 39_000_000 - 2_600_000]

    def test_rounding_up_prefers_zero_rows_then_larger_shortfall(self):
        # 남은 현금으로 한 주만 올릴 수 있으면 0주가 될 행(0.6주)이 먼저다. 그다음은 모자란 금액이 큰 행이다
        # 소수 주식 행(77%)이 남은 돈을 거의 다 써 올림에 쓸 현금이 130만 원뿐이다
        q = to_quantities(np.array([1_000_000, 1_000_000, 100_000, 1]), np.array([0.06, 0.17, 0.77, 0.0]), 10_000_000,
                          cash=3, step=np.array([1, 1, 1e-6, 0]))
        assert list(q[:2]) == [1, 1] and q[3] == 300_000
        # 1.6주(모자란 금액 60만 원)와 2.9주(9만 원), 남은 현금 105만 원: 금액이 큰 1.6주를 먼저 올린다(비율에 더 크게 듣는다)
        q = to_quantities(np.array([1_000_000, 100_000, 1_000, 1]), np.array([0.16, 0.029, 0.775, 0.036]), 10_000_000,
                          cash=3, step=np.array([1, 1, 1e-6, 0]))
        assert list(q[:2]) == [2, 2] and q[3] == 50_000

    def test_sub_one_share_rounds_to_nearest(self):
        # 내림이면 0주가 되는 행만 반올림한다: 0.6주 → 1주, 0.4주 → 0주
        q = to_quantities(np.array([1_000_000, 1_000_000, 1]), np.array([0.06, 0.04, 0.9]), 10_000_000,
                          cash=2, step=np.array([1, 1, 0]))
        assert list(q[:2]) == [1, 0] and q[2] == 10_000_000 - 1_000_000


class ConcentrateTests(SimpleTestCase):
    def test_concentrate_cuts_largest_excess_group(self):
        # 묶음 A(σ 0.4 두 종목)가 위험 대부분을 만들고 B·C(σ 0.1)가 받는다.
        # 위험 묶음이 둘뿐이면 A를 줄이는 순간 B가 50%를 넘어 둘 사이를 오가므로(명세서 알고리즘대로) 셋으로 둔다
        w, s, c = np.array([0.3, 0.3, 0.15, 0.15, 0.1]), np.array([0.4, 0.4, 0.1, 0.1, 0.0]), corr_matrix(5)
        ids = ["A", "A", "B", "C", "asset-cash"]
        assert shares(w, s, c, ids)[1]["A"] > 0.5
        step = concentrate(w, s, c, ids, cash=4, profile=NEUTRAL, check_assets=False, groups=ALL_STOCK(5))
        g = shares(step.weights, s, c, ids)[1]
        assert step.ran and max(g.values()) <= 0.5 + TOL
        # 원화 현금은 받지 않는다
        assert np.isclose(step.weights[4], 0.1) and np.isclose(step.weights.sum(), 1.0)

    def test_two_groups_stop_near_balance(self):
        # 위험 묶음이 둘뿐이면 한쪽을 줄일수록 다른 쪽이 한도를 넘는다. 최대 초과가 더 줄지 않으면 멈춰
        # 50회 동안 번갈아 깎아 어느 한쪽이 거의 사라지는 일이 없게 한다
        w, s, c = np.array([0.3, 0.3, 0.3, 0.1]), np.array([0.4, 0.4, 0.1, 0.0]), corr_matrix(4)
        ids = ["A", "A", "B", "asset-cash"]
        step = concentrate(w, s, c, ids, cash=3, profile=NEUTRAL, check_assets=False, groups=ALL_STOCK(4))
        g = shares(step.weights, s, c, ids)[1]
        assert step.ran and max(g["A"], g["B"]) < 0.53 and step.weights[0] > 0.09

    def test_concentrate_never_cuts_krw_cash(self):
        # 원화 현금과 달러 현금은 같은 asset-cash 묶음이다. 그 묶음이 넘어도 현금군은 줄이지 않는다:
        # 원화 현금은 σ 0이고, 달러 현금을 줄여 원화로 보내면 환전 제안이 된다
        w, s, c = np.array([0.6, 0.3, 0.1]), np.array([0.08, 0.03, 0.0]), corr_matrix(3, rho=0.0)
        step = concentrate(w, s, c, ["asset-cash", "asset-bond", "asset-cash"], cash=2, profile=NEUTRAL,
                           check_assets=False, groups=["cash", "bond", "cash"])
        assert not step.ran and np.allclose(step.weights, w)

    def test_concentrate_stops_when_cash_does_not_help(self):
        # 위험 자산이 모두 한 묶음이면 줄인 몫이 원화 현금으로 가도 그 묶음의 위험 기여 비율은 그대로라 멈춘다
        step = concentrate(W, S, C, ["kr-7", "kr-7", "asset-cash"], cash=2, profile=STABLE, check_assets=False,
                           groups=ALL_STOCK(3))
        assert not step.ran and np.allclose(step.weights, W)

    def test_concentration_can_push_sigma_over_target(self):
        # 묶음 A(σ 0.08, 서로 상관 0.9)가 위험을 거의 다 만들고, 받는 B·C는 σ 1.0이라 받을수록 σ_p가 커진다.
        # 받는 칸이 하나면 그 칸이 한도의 90%에 닿은 뒤 현금이 받아 σ_p가 오르지 않으므로 둘로 둔다
        w = np.array([0.3, 0.3, 0.3, 0.005, 0.005, 0.09])
        s = np.array([0.08, 0.08, 0.08, 1.0, 1.0, 0.0])
        c = corr_matrix(6, rho=0.0, blocks={(0, 1): 0.9, (0, 2): 0.9, (1, 2): 0.9})
        ids = ["A", "A", "A", "B", "C", "asset-cash"]
        assert portfolio_risk(w, s, c, 1.0).sigma_p <= 0.08
        step = concentrate(w, s, c, ids, cash=5, profile=STABLE, check_assets=False, groups=ALL_STOCK(6))
        assert step.ran and portfolio_risk(step.weights, s, c, 1.0).sigma_p > 0.08 + TOL

    def test_no_asset_limit_under_five(self):
        # 자산 a의 위험 기여 0.36: 자산 한도(0.3)는 넘고 묶음 한도(0.5)는 넘지 않는다.
        # 위험 자산이 3개 이하면 하나당 평균 1/3이라 자산 한도를 지킬 수 없어 5개로 둔다
        w = np.array([0.18, 0.18, 0.18, 0.18, 0.18, 0.1])
        s, c = np.array([0.15, 0.1, 0.1, 0.1, 0.1, 0.0]), corr_matrix(6, rho=0.0)
        ids = ["a", "b", "c", "d", "e", "asset-cash"]
        r, g = shares(w, s, c, ids)
        assert NEUTRAL.asset_limit < r.risk_share[0] < NEUTRAL.cluster_limit
        assert not concentrate(w, s, c, ids, cash=5, profile=NEUTRAL, check_assets=False, groups=ALL_STOCK(6)).ran
        step = concentrate(w, s, c, ids, cash=5, profile=NEUTRAL, check_assets=True, groups=ALL_STOCK(6))
        assert step.ran and portfolio_risk(step.weights, s, c, 1.0).risk_share[0] <= NEUTRAL.asset_limit + TOL

    def test_concentrate_keeps_freed_weight_in_class(self):
        # 주식 A·B가 한 묶음(위험 대부분), 주식 D는 다른 묶음, 채권 C. 줄인 몫은 같은 주식인 D로만 간다
        w = np.array([0.3, 0.3, 0.1, 0.2, 0.1])
        s, c = np.array([0.4, 0.4, 0.1, 0.05, 0.0]), corr_matrix(5)
        ids = ["A", "A", "D", "asset-bond", "asset-cash"]
        groups = ["stock", "stock", "stock", "bond", "cash"]
        assert shares(w, s, c, ids)[1]["A"] > 0.5
        step = concentrate(w, s, c, ids, cash=4, profile=NEUTRAL, check_assets=False, groups=groups)
        assert step.ran and step.weights[2] > 0.1
        assert np.isclose(step.weights[3], 0.2) and np.isclose(step.weights[4], 0.1)
        assert np.isclose(step.weights[:3].sum(), 0.7)

    def test_concentrate_sends_to_cash_without_same_class(self):
        # 주식이 모두 묶음 A 안이라 같은 자산군에 받을 곳이 없다: 원화 현금이 받고 채권은 그대로다
        w = np.array([0.4, 0.4, 0.1, 0.1])
        s, c = np.array([0.4, 0.4, 0.05, 0.0]), corr_matrix(4)
        ids = ["A", "A", "asset-bond", "asset-cash"]
        _, g0 = shares(w, s, c, ids)
        step = concentrate(w, s, c, ids, cash=3, profile=STABLE, check_assets=False,
                           groups=["stock", "stock", "bond", "cash"])
        _, g1 = shares(step.weights, s, c, ids)
        assert step.ran and step.weights[3] > 0.1 and np.isclose(step.weights[2], 0.1)
        assert g1["A"] < g0["A"]

    def test_concentrate_skips_risky_receiver(self):
        # 묶음 A를 줄인 몫은 B·C가 받는데, B가 위험 종목이면 C만 받는다(3번이 경고하는 종목을 늘리지 않게)
        w, s, c = np.array([0.3, 0.3, 0.15, 0.15, 0.1]), np.array([0.4, 0.4, 0.1, 0.1, 0.0]), corr_matrix(5)
        ids = ["A", "A", "B", "C", "asset-cash"]
        step = concentrate(w, s, c, ids, cash=4, profile=NEUTRAL, check_assets=False, groups=ALL_STOCK(5), risky={2})
        assert step.ran and np.isclose(step.weights[2], 0.15) and step.weights[3] > 0.15

    def test_index_cell_is_never_target(self):
        # 명세서 3.6: 지수 ETF 칸은 위험 기여가 한도를 넘어도 줄일 대상이 아니다
        w, s = np.array([0.6, 0.1, 0.1, 0.1, 0.1]), np.array([0.3, 0.1, 0.1, 0.1, 0.0])
        c, ids = corr_matrix(5, rho=0.0), ["asset-index", "g1", "g2", "g3", "asset-cash"]
        assert shares(w, s, c, ids)[1]["asset-index"] > NEUTRAL.cluster_limit
        assert _worst(w, s, c, ids, NEUTRAL, True)[0] is None

    def test_index_cell_receives_when_peers_near_limit(self):
        # g1(36%)이 자산 한도 30%를 넘고, g2(32%)는 90%(27%)에 닿아 받지 않는다. 지수 칸(32%)은 한도 대상이 아니라 받는다.
        # 지수 칸이 받으므로 원화 현금 경로를 쓰지 않는다
        w, s = np.array([0.2426, 0.2288, 0.2288, 0.3]), np.array([0.2, 0.2, 0.2, 0.0])
        c, ids = corr_matrix(4, rho=0.0), ["g1", "g2", "asset-index", "asset-cash"]
        groups = ["stock", "stock", "stock", "cash"]
        step = concentrate(w, s, c, ids, cash=3, profile=NEUTRAL, check_assets=True, groups=groups)
        assert step.ran and step.weights[0] < 0.2426 and step.weights[2] > 0.2288
        assert step.weights[1] <= 0.2288 + TOL and np.isclose(step.weights[3], 0.3)

    def test_concentrate_skips_receiver_in_cluster_near_limit(self):
        # 묶음 A(0.54)가 군집 한도 0.5를 넘고, 묶음 B(0.46)는 한도 안이지만 90%(0.45)에 닿았다. 자산 한도를 안 봐도 B는 받지 않는다
        w, s = np.array([0.3, 0.3, 0.25, 0.05, 0.1]), np.array([0.3, 0.3, 0.47, 0.02, 0.0])
        c, ids = corr_matrix(5, rho=0.0), ["A", "A", "B", "C", "asset-cash"]
        _, g = shares(w, s, c, ids)
        assert g["A"] > NEUTRAL.cluster_limit and 0.9 * NEUTRAL.cluster_limit <= g["B"] < NEUTRAL.cluster_limit
        step = concentrate(w, s, c, ids, cash=4, profile=NEUTRAL, check_assets=False, groups=ALL_STOCK(5))
        assert step.ran and np.isclose(step.weights[2], 0.25) and step.weights[3] > 0.05

    def test_concentrate_bounds_cash_when_all_receivers_excluded(self):
        # 주식 A를 줄인 몫을 받을 주식이 위험 종목 B와 비중 0인 C뿐이다. 원화 현금이 받되 주식은 55%에서 허용 폭(5%p)까지만
        # 줄고(끝까지 보내면 31%), B는 늘지 않는다
        w, s = np.array([0.40, 0.15, 0.0, 0.30, 0.15]), np.array([0.30, 0.30, 0.30, 0.06, 0.0])
        c, ids = corr_matrix(5, rho=0.0, blocks={(0, 1): 0.3}), ["cA", "cB", "cC", "asset-bond", "asset-cash"]
        groups = ["stock", "stock", "stock", "bond", "cash"]
        assert shares(w, s, c, ids)[1]["cA"] > NEUTRAL.cluster_limit
        step = concentrate(w, s, c, ids, cash=4, profile=NEUTRAL, check_assets=False, groups=groups, risky={1})
        stock = step.weights[:3].sum()
        assert step.ran and 0.55 - BAND + ROUND_MARGIN - TOL <= stock < 0.55 - 0.03 and np.isclose(step.weights[1], 0.15)
        assert step.weights[2] == 0 and np.isclose(step.weights[3], 0.30)

    def test_concentrate_band_follows_applied_not_start(self):
        # 1단계가 폭 안이라 손대지 않은 주식 51% / 원화 19%(적용 55 / 15). 시작 기준이면 4%p를 더 보내 둘 다 폭 밖이
        # 되지만, 적용 기준으로 현금은 이미 상한(15 + 5 − 1%p 여유)이라 보내지 않는다
        w, s = np.array([0.36, 0.15, 0.30, 0.19]), np.array([0.30, 0.30, 0.06, 0.0])
        c, ids = corr_matrix(4, rho=0.0, blocks={(0, 1): 0.3}), ["cA", "cB", "asset-bond", "asset-cash"]
        step = concentrate(w, s, c, ids, cash=3, profile=NEUTRAL, check_assets=False, groups=["stock", "stock", "bond", "cash"],
                           risky={1}, applied={"stock": 0.55, "bond": 0.30, "cash": 0.15})
        assert not step.ran and np.allclose(step.weights, w)

    def test_concentrate_cash_route_respects_cash_cap_and_margin(self):
        # 주식은 적용 비율 55%라 4%p를 내줄 수 있지만, 채권이 26%로 덜 채워져 원화가 이미 19%(상한)라 보내지 않는다
        s, c = np.array([0.30, 0.30, 0.06, 0.0]), corr_matrix(4, rho=0.0, blocks={(0, 1): 0.3})
        ids = ["cA", "cB", "asset-bond", "asset-cash"]
        kw = dict(cash=3, profile=NEUTRAL, check_assets=False, groups=["stock", "stock", "bond", "cash"], risky={1},
                  applied={"stock": 0.55, "bond": 0.30, "cash": 0.15})
        w = np.array([0.40, 0.15, 0.26, 0.19])
        step = concentrate(w, s, c, ids, **kw)
        assert not step.ran and np.allclose(step.weights, w)
        # 여유 없이 경계(50%)까지 보내면 정수 주로 맞출 때 폭 밖으로 밀린다. 주식은 경계 + 1%p 위에 멈춘다
        step = concentrate(np.array([0.348, 0.202, 0.30, 0.15]), s, c, ids, **kw)
        assert step.ran and step.weights[:2].sum() >= 0.51 - TOL

    def test_concentrate_uses_cash_within_band_when_receiver_reaches_headroom(self):
        # 위험 종목 없이 cB가 받다가 군집 한도의 90%에 닿는다. 남은 초과는 원화 현금으로 1~2%p만 옮겨 둘 다 한도 안에 든다
        w, s = np.array([0.30, 0.40, 0.10, 0.05, 0.15]), np.array([0.06, 0.35, 0.30, 0.30, 0.0])
        c = corr_matrix(5, rho=0.2, blocks={(0, 1): 0.0, (0, 2): 0.0, (0, 3): 0.0, (2, 3): 0.7})
        ids = ["asset-bond", "cA", "cB", "cB", "asset-cash"]
        step = concentrate(w, s, c, ids, cash=4, profile=NEUTRAL, check_assets=False,
                           groups=["bond", "stock", "stock", "stock", "cash"])
        _, g = shares(step.weights, s, c, ids)
        assert step.ran and g["cA"] <= NEUTRAL.cluster_limit and g["cB"] <= NEUTRAL.cluster_limit
        assert 0.55 - BAND <= step.weights[1:4].sum() < 0.55

    def test_concentrate_skips_receiver_near_limit(self):
        # 자산 a(0.53)가 자산 한도 0.3을 넘고, b(0.29)는 한도 안이지만 90%(0.27)에 닿았다. b는 받지 않는다
        w = np.array([0.18, 0.18, 0.18, 0.18, 0.18, 0.1])
        s, c = np.array([0.15, 0.11, 0.05, 0.05, 0.05, 0.0]), corr_matrix(6, rho=0.0)
        ids = ["a", "b", "c", "d", "e", "asset-cash"]
        r, _ = shares(w, s, c, ids)
        assert 0.9 * NEUTRAL.asset_limit <= r.risk_share[1] < NEUTRAL.asset_limit
        step = concentrate(w, s, c, ids, cash=5, profile=NEUTRAL, check_assets=True, groups=ALL_STOCK(6))
        assert step.ran and step.weights[1] <= 0.18 + TOL and step.weights[2] > 0.18
