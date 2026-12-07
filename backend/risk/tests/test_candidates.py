"""큐레이션 후보의 거르기와 줄 세우기(설계 6.3 거르기 1~4번, 고르기 6번)."""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import RecommendScore, RiskScore
from risk.candidates import ranked_candidates
from risk.profiles import PROFILES
from risk.tests.fixtures import AS_OF, make_candidate, make_cluster, make_instrument, make_recommend

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
NEUTRAL = PROFILES["neutral"]


@override_settings(CACHES=LOCMEM)
class RankedCandidateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.seed = 0

    def cand(self, symbol, cluster_id, *, market="kr", rec=60.0, risk=(20.0, 20.0, 20.0), **score_cols):
        self.seed += 1
        inst = make_instrument(market, symbol, seed=self.seed, s_drawdown=risk[0], s_liquidity=risk[1],
                               s_financial=risk[2], **score_cols)
        make_cluster(inst, cluster_id, f"묶음 {cluster_id}", method="cluster@2")
        make_candidate(inst, cluster_id, 1)
        make_recommend(inst, as_of=AS_OF, total=rec)
        return inst

    def symbols(self, profile=NEUTRAL):
        return [r.cand.symbol for r in ranked_candidates(set(), set(), profile)]

    def test_orders_by_recommend_total_then_market_symbol(self):
        self.cand("B", "g-1", rec=70.0)
        self.cand("A", "g-2", rec=70.0)
        self.cand("MU", "g-3", market="us", rec=70.0)
        self.cand("C", "g-4", rec=90.0)
        assert self.symbols() == ["C", "A", "B", "MU"]

    def test_excludes_suspended_insufficient_and_missing_scores(self):
        self.cand("OK", "g-1")
        self.cand("HALT", "g-2", suspended=True)
        self.cand("NEW", "g-3", insufficient=True)
        RecommendScore.objects.filter(instrument=self.cand("NOREC", "g-4")).update(total=None)
        RiskScore.objects.filter(instrument=self.cand("NORISK", "g-5")).update(total=None)
        self.cand("NOBRANCH", "g-6", risk=(None, None, None))
        assert self.symbols() == ["OK"]

    def test_excludes_ma_breakdown(self):
        # 하락 전환 문구(설계 6.6)는 보유 종목용이라 추천 카드에 '60일 평균 아래로 내려섰다'를 달지 않는다
        self.cand("UP", "g-1")
        RecommendScore.objects.filter(instrument=self.cand("DOWN", "g-2", rec=90.0)).update(
            situations="momentum_12_1_high,ma_breakdown")
        assert self.symbols() == ["UP"]

    def test_rec_risk_cap_by_profile(self):
        # 0.25 × 80 + 0.25 × 40 + 0.5 × 70 = 65: 안정형(60)은 빼고 중립형(70)은 남긴다
        self.cand("R", "g-1", risk=(80.0, 40.0, 70.0))
        assert self.symbols(PROFILES["stable"]) == [] and self.symbols(NEUTRAL) == ["R"]

    def test_uses_latest_as_of_per_market(self):
        inst = self.cand("A", "g-1", rec=40.0)
        # 옛 as_of의 높은 추천 점수와 위험 정지는 보지 않는다
        make_recommend(inst, as_of=AS_OF - timedelta(days=1), total=99.0)
        RiskScore.objects.create(instrument=inst, as_of=AS_OF - timedelta(days=1), total=10.0, suspended=True,
                                 method="pct@1")
        got = ranked_candidates(set(), set(), NEUTRAL)
        assert [(r.cand.symbol, r.recommend["total"]) for r in got] == [("A", 40.0)]

    def test_ranked_exposes_branch_for_select(self):
        self.cand("A", "g-1")
        r = ranked_candidates(set(), set(), NEUTRAL)[0]
        assert r.branch == "g-1" and r.cluster_id == "g-1"

    def test_order_uses_sentiment_weighted_total(self):
        # 설계 6.5: 극단적 공포(F = 0)면 실적 비중이 2배가 되어, 균등이면 앞서던 모멘텀 종목을 실적 종목이 앞선다
        from market.test_sentiment import make_sentiment
        RecommendScore.objects.filter(instrument=self.cand("MOM", "g-1", rec=70.0)).update(
            s_trend=60.0, s_momentum=100.0, s_earnings=50.0)
        RecommendScore.objects.filter(instrument=self.cand("EARN", "g-2", rec=66.7)).update(
            s_trend=60.0, s_momentum=40.0, s_earnings=100.0)
        assert self.symbols() == ["MOM", "EARN"]
        make_sentiment("kr", score_5d=0.0)
        assert self.symbols() == ["EARN", "MOM"]
