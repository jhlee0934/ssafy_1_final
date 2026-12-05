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
        rs = make_recommend(make_stock("kr", "005930"), total=72.5, s_trend=80.0, s_momentum=65.0, s_earnings=None,
                            situations="ma_breakout,earnings_growth", ema=False)
        assert payload(rs) == {
            "total": 72.5,
            "branches": [{"key": "trend", "score": 80.0}, {"key": "momentum", "score": 65.0},
                         {"key": "earnings", "score": None}],
            "situations": ["ma_breakout", "earnings_growth"], "ema": False, "as_of": "2026-12-01", "method": "rec3@1",
        }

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
