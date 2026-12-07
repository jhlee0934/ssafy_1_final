"""시장 심리 지수(명세서 3.10, 4.3 GET /market/sentiment)."""
from datetime import date

from django.db import IntegrityError
from django.test import TestCase

from market.models import MarketSentiment


def make_sentiment(market="kr", day=date(2026, 12, 4), **kw):
    fields = {"score": 38.2, "score_5d": 41.0, "s_momentum": 20.0, "s_strength": 35.5, "s_breadth": 44.1,
              "s_volatility": 30.0, "s_junk": None, "s_safe_haven": 61.2, "method": "sent@1", **kw}
    return MarketSentiment.objects.create(market=market, date=day, **fields)


class SentimentModelTests(TestCase):
    def test_unique_market_date(self):
        make_sentiment()
        with self.assertRaises(IntegrityError):
            make_sentiment()


class ZoneTests(TestCase):
    def test_zone_boundaries(self):
        from market.sentiment import zone
        self.assertEqual(zone(24.9), "extreme_fear")
        self.assertEqual(zone(25), "fear")
        self.assertEqual(zone(45), "neutral")
        self.assertEqual(zone(55), "greed")
        self.assertEqual(zone(75), "extreme_greed")
        self.assertEqual(zone(100), "extreme_greed")
        self.assertIsNone(zone(None))


class SentimentApiTests(TestCase):
    URL = "/api/market/sentiment"

    def test_latest_per_market(self):
        make_sentiment("kr", date(2026, 12, 3), score=10.0)
        make_sentiment("kr", date(2026, 12, 4))
        make_sentiment("us", date(2026, 12, 3), score=80.0, score_5d=77.0, s_junk=50.0)
        r = self.client.get(self.URL)
        self.assertEqual(r.status_code, 200)
        kr, us = r.json()["kr"], r.json()["us"]
        self.assertEqual(kr, {
            "date": "2026-12-04", "score": 38.2, "score_5d": 41.0, "zone": "fear",
            "indicators": [{"key": "momentum", "score": 20.0}, {"key": "strength", "score": 35.5},
                           {"key": "breadth", "score": 44.1}, {"key": "volatility", "score": 30.0},
                           {"key": "junk", "score": None}, {"key": "safe_haven", "score": 61.2}],
            "method": "sent@1",
        })
        self.assertEqual((us["date"], us["zone"], us["indicators"][4]["score"]), ("2026-12-03", "extreme_greed", 50.0))

    def test_one_market_missing(self):
        make_sentiment("kr")
        r = self.client.get(self.URL)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["us"])

    def test_no_rows_503(self):
        r = self.client.get(self.URL)
        self.assertEqual(r.status_code, 503)
        self.assertIn("detail", r.json())

    def test_anonymous_allowed_and_get_only(self):
        make_sentiment("kr")
        self.assertEqual(self.client.get(self.URL).status_code, 200)
        self.assertEqual(self.client.post(self.URL).status_code, 405)
