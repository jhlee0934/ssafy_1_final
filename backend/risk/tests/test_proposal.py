import numpy as np
from django.test import SimpleTestCase

from risk.calc import TOL, group_risk_share, portfolio_risk
from risk.profiles import PROFILES
from risk.proposal import concentrate, rebalance, to_quantities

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


def shares(w, s, c, ids):
    r = portfolio_risk(w, s, c, 1.0)
    return r, group_risk_share(r.risk_share, ids)


class RebalanceTests(SimpleTestCase):
    def test_rebalance_scales_to_target(self):
        w = rebalance(W, SIGMA_P, cash=2, target=0.14)
        assert np.allclose(w[:2], 0.5 * 0.14 / SIGMA_P) and np.isclose(w.sum(), 1.0)
        assert np.isclose(portfolio_risk(w, S, C, 1.0).sigma_p, 0.14)

    def test_spec_example_quantities(self):
        # 명세서 4.3: 34주씩, 원화 현금 1,600,000
        w = rebalance(W, SIGMA_P, cash=2, target=0.14)
        q = to_quantities(np.array([50_000, 50_000, 1]), w, 5_000_000, cash=2, step=np.array([1, 1, 0]))
        assert list(q) == [34, 34, 1_600_000]

    def test_fractional_quantity_not_floored_to_integer(self):
        q = to_quantities(np.array([100_000, 50_000, 1]), np.array([0.25, 0.25, 0.5]), 2_750_000,
                          cash=2, step=np.array([1e-6, 1, 0]))
        assert np.isclose(q[0], 6.875) and q[1] == 13 and q[2] == 2_750_000 - 6.875 * 100_000 - 13 * 50_000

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
        step = concentrate(w, s, c, ids, cash=4, profile=NEUTRAL, check_assets=False)
        g = shares(step.weights, s, c, ids)[1]
        assert step.ran and max(g.values()) <= 0.5 + TOL
        # 원화 현금은 받지 않는다
        assert np.isclose(step.weights[4], 0.1) and np.isclose(step.weights.sum(), 1.0)

    def test_two_groups_stop_near_balance(self):
        # 위험 묶음이 둘뿐이면 한쪽을 줄일수록 다른 쪽이 한도를 넘는다. 최대 초과가 더 줄지 않으면 멈춰
        # 50회 동안 번갈아 깎아 어느 한쪽이 거의 사라지는 일이 없게 한다
        w, s, c = np.array([0.3, 0.3, 0.3, 0.1]), np.array([0.4, 0.4, 0.1, 0.0]), corr_matrix(4)
        ids = ["A", "A", "B", "asset-cash"]
        step = concentrate(w, s, c, ids, cash=3, profile=NEUTRAL, check_assets=False)
        g = shares(step.weights, s, c, ids)[1]
        assert step.ran and max(g["A"], g["B"]) < 0.53 and step.weights[0] > 0.09

    def test_concentrate_never_cuts_krw_cash(self):
        # 원화 현금과 달러 현금은 같은 asset-cash 묶음이다. 그 묶음이 넘어도 원화 현금(σ 0)은 줄이지 않는다
        w, s, c = np.array([0.6, 0.3, 0.1]), np.array([0.08, 0.03, 0.0]), corr_matrix(3, rho=0.0)
        step = concentrate(w, s, c, ["asset-cash", "asset-bond", "asset-cash"], cash=2, profile=NEUTRAL,
                           check_assets=False)
        assert np.isclose(step.weights[2], 0.1) and step.weights[0] < 0.6

    def test_concentrate_stops_when_no_recipient(self):
        # 위험 자산이 모두 한 묶음이면 받을 곳이 없다
        step = concentrate(W, S, C, ["kr-7", "kr-7", "asset-cash"], cash=2, profile=STABLE, check_assets=False)
        assert not step.ran and np.allclose(step.weights, W)

    def test_concentration_can_push_sigma_over_target(self):
        # 묶음 A(σ 0.08, 서로 상관 0.9)가 위험을 거의 다 만들고, 받는 B는 σ 1.0이라 받을수록 σ_p가 커진다
        w = np.array([0.3, 0.3, 0.3, 0.005, 0.095])
        s = np.array([0.08, 0.08, 0.08, 1.0, 0.0])
        c = corr_matrix(5, rho=0.0, blocks={(0, 1): 0.9, (0, 2): 0.9, (1, 2): 0.9})
        ids = ["A", "A", "A", "B", "asset-cash"]
        assert portfolio_risk(w, s, c, 1.0).sigma_p <= STABLE.target_sigma
        step = concentrate(w, s, c, ids, cash=4, profile=STABLE, check_assets=False)
        assert step.ran and portfolio_risk(step.weights, s, c, 1.0).sigma_p > STABLE.target_sigma + TOL

    def test_no_asset_limit_under_five(self):
        # 자산 a의 위험 기여 0.36: 자산 한도(0.3)는 넘고 묶음 한도(0.5)는 넘지 않는다.
        # 위험 자산이 3개 이하면 하나당 평균 1/3이라 자산 한도를 지킬 수 없어 5개로 둔다
        w = np.array([0.18, 0.18, 0.18, 0.18, 0.18, 0.1])
        s, c = np.array([0.15, 0.1, 0.1, 0.1, 0.1, 0.0]), corr_matrix(6, rho=0.0)
        ids = ["a", "b", "c", "d", "e", "asset-cash"]
        r, g = shares(w, s, c, ids)
        assert NEUTRAL.asset_limit < r.risk_share[0] < NEUTRAL.cluster_limit
        assert not concentrate(w, s, c, ids, cash=5, profile=NEUTRAL, check_assets=False).ran
        step = concentrate(w, s, c, ids, cash=5, profile=NEUTRAL, check_assets=True)
        assert step.ran and portfolio_risk(step.weights, s, c, 1.0).risk_share[0] <= NEUTRAL.asset_limit + TOL
