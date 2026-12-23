"""추천 점수 응답 모양(market/recommend.py). 상세·목록·큐레이션이 같은 모양을 쓴다."""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings

from market.fixtures import AS_OF, make_recommend, make_stock
from market.recommend import latest, payload, trend_down

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(CACHES=LOCMEM)
class RecommendTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_payload_splits_situations_and_keeps_null_branch(self):
        rs = make_recommend(make_stock("us", "AAPL"), total=72.5, s_trend=80.0, s_momentum=65.0, s_earnings=None,
                            situations="ma_breakout,earnings_growth", ema=False)
        assert payload(rs) == {
            "total": 72.5,
            "branches": [{"key": "trend", "score": 80.0, "weight": 1.0}, {"key": "momentum", "score": 65.0, "weight": 1.0},
                         {"key": "earnings", "score": None, "weight": 1.0}],
            "situations": ["ma_breakout", "earnings_growth"], "ema": False, "as_of": "2026-12-01", "method": "rec3@1",
        }

    def test_kr_payload_has_value_branch(self):
        # 명세서 3.9: 가치 갈래는 국내만이고 비중은 심리 지수와 관계없이 1이다
        from market.test_sentiment import make_sentiment
        make_sentiment("kr", score_5d=0.0)
        from market.recommend import current_weights
        rs = make_recommend(make_stock("kr", "005930"), s_value=70.0, method="rec4@1")
        branches = payload(rs, current_weights()["kr"])["branches"]
        assert [b["key"] for b in branches] == ["trend", "momentum", "earnings", "value"]
        assert branches[3] == {"key": "value", "score": 70.0, "weight": 1.0}

    def test_us_payload_has_three_branches(self):
        rs = make_recommend(make_stock("us", "AAPL"))
        assert [b["key"] for b in payload(rs)["branches"]] == ["trend", "momentum", "earnings"]

    def test_payload_empty_situations(self):
        assert payload(make_recommend(make_stock("kr", "005930")))["situations"] == []

    def test_latest_uses_market_latest_as_of(self):
        kr, us = make_stock("kr", "005930"), make_stock("us", "AAPL")
        make_recommend(kr, as_of=AS_OF - timedelta(days=1), total=10.0)
        make_recommend(kr, total=20.0)
        # 미국은 하루 늦은 as_of가 그 시장의 최신이다
        make_recommend(us, as_of=AS_OF - timedelta(days=1), total=30.0)
        got = latest([kr.id, us.id])
        assert {k: v.total for k, v in got.items()} == {kr.id: 20.0, us.id: 30.0}

    def test_trend_down_only_breakdown(self):
        a, b, c = make_stock("kr", "A"), make_stock("kr", "B"), make_stock("kr", "C")
        make_recommend(a, situations="ma_breakdown", ema=True)
        make_recommend(b, situations="ma_breakout")
        assert trend_down([a.id, b.id, c.id]) == {a.id: True}


@override_settings(CACHES=LOCMEM)
class BranchWeightTests(TestCase):
    """설계 6.5: 시장 심리 지수의 5일 평균 F로 갈래 비중을 연속으로 바꾼다."""

    def setUp(self):
        cache.clear()

    def test_branch_weights_anchor_points(self):
        from market.recommend import branch_weights
        self.assertEqual(branch_weights(0), {"trend": 1.0, "momentum": 0.5, "earnings": 2.0})
        self.assertEqual(branch_weights(50), {"trend": 1.0, "momentum": 1.0, "earnings": 1.0})
        self.assertEqual(branch_weights(100), {"trend": 0.5, "momentum": 1.0, "earnings": 2.0})
        self.assertEqual(branch_weights(75), {"trend": 0.75, "momentum": 1.0, "earnings": 1.5})
        self.assertEqual(branch_weights(None), {"trend": 1.0, "momentum": 1.0, "earnings": 1.0})

    def test_no_sentiment_equal_weights(self):
        from market.recommend import current_weights
        rs = make_recommend(make_stock("kr", "005930"), total=61.0, s_trend=80.0, s_momentum=60.0, s_earnings=43.0)
        out = payload(rs, current_weights().get("kr"))
        self.assertEqual(out["total"], 61.0)
        self.assertEqual([b["weight"] for b in out["branches"]], [1.0, 1.0, 1.0, 1.0])

    def test_weighted_total(self):
        from market.recommend import current_weights
        from market.test_sentiment import make_sentiment
        make_sentiment("kr", score_5d=0.0)
        rs = make_recommend(make_stock("kr", "005930"), total=67.5, s_trend=80.0, s_momentum=60.0, s_earnings=40.0,
                            s_value=90.0)
        out = payload(rs, current_weights()["kr"])
        self.assertAlmostEqual(out["total"], (1 * 80 + 0.5 * 60 + 2 * 40 + 1 * 90) / 4.5)
        self.assertEqual([b["weight"] for b in out["branches"]], [1.0, 0.5, 2.0, 1.0])

    def test_missing_earnings_weight_stays_one(self):
        # 명세서 3.9: 실적이 비면 50으로 두는 값에 심리 지수 비중을 곱하지 않는다(모르는 값이 총점을 끌지 않게)
        from market.recommend import current_weights
        from market.test_sentiment import make_sentiment
        make_sentiment("us", score_5d=0.0)
        rs = make_recommend(make_stock("us", "AAPL"), total=63.3, s_trend=80.0, s_momentum=60.0, s_earnings=None)
        out = payload(rs, current_weights()["us"])
        self.assertAlmostEqual(out["total"], 64.0)
        self.assertEqual([b["weight"] for b in out["branches"]], [1.0, 0.5, 1.0])

    def test_weighted_total_keeps_null_total(self):
        from market.test_sentiment import make_sentiment
        make_sentiment("kr", score_5d=0.0)
        rs = make_recommend(make_stock("kr", "005930"), total=None, s_trend=None, s_momentum=60.0)
        from market.recommend import current_weights
        self.assertIsNone(payload(rs, current_weights()["kr"])["total"])

    def test_stale_sentiment_falls_back_to_equal(self):
        # 명세서 3.9: 추천 as_of보다 10일 넘게 늦은 지수는 버린다
        from market.recommend import current_weights
        from market.test_sentiment import make_sentiment
        make_recommend(make_stock("kr", "005930"))
        make_sentiment("kr", AS_OF - timedelta(days=11), score_5d=0.0)
        make_sentiment("us", AS_OF - timedelta(days=11), score_5d=0.0)
        make_recommend(make_stock("us", "MU"))
        with self.assertLogs("market.recommend", "WARNING") as logs:
            self.assertEqual(current_weights(), {})
            current_weights()
        # 같은 날짜의 낡은 지수는 요청마다가 아니라 한 번만 알린다
        self.assertEqual(len(logs.records), 2)
        self.assertIn("kr", logs.output[0])

    def test_current_scores_skip_null_and_stale(self):
        # 설계 2026-12-08 4.2: 적용 비율도 갈래 비중과 같은 지수를 읽는다. 5일 평균이 비거나 오래된 시장은 뺀다
        from market.recommend import current_scores
        from market.test_sentiment import make_sentiment
        make_recommend(make_stock("kr", "005930"))
        make_recommend(make_stock("us", "MU"))
        make_sentiment("kr", AS_OF, score_5d=None)
        make_sentiment("us", AS_OF - timedelta(days=11), score_5d=70.0)
        with self.assertLogs("market.recommend", "WARNING"):
            self.assertEqual(current_scores(), {})
        make_sentiment("kr", AS_OF + timedelta(days=1), score_5d=62.0)
        # 같은 날짜의 낡은 지수는 한 번만 알리므로 두 번째 호출은 로그 없이 지나간다
        self.assertEqual(current_scores(), {"kr": 62.0})

    def test_recent_sentiment_is_used(self):
        from market.recommend import current_weights
        from market.test_sentiment import make_sentiment
        make_recommend(make_stock("kr", "005930"))
        make_sentiment("kr", AS_OF - timedelta(days=10), score_5d=0.0)
        # 추천 행이 없는 시장은 비교할 기준일이 없어 지수를 그대로 둔다(그 시장에 다시 매길 추천도 없다)
        make_sentiment("us", AS_OF - timedelta(days=30), score_5d=100.0)
        weights = current_weights()
        self.assertEqual(weights["kr"]["earnings"], 2.0)
        self.assertEqual(weights["us"]["trend"], 0.5)
