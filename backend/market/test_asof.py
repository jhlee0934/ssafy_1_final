"""시뮬레이션의 시점 고정(market.asof.pinned). 고정한 날 이하의 배치 결과만 '최신'으로 읽어야 한다."""
from datetime import date

from django.core.cache import cache
from django.test import TestCase

from market.asof import pinned, pinned_day
from market.fixtures import make_recommend
from market.models import Cluster, Instrument, RiskScore, VolForecast
from market.queries import recommend_as_of, score_as_of
from market.sentiment import latest_sentiment
from market.test_sentiment import make_sentiment
from market.tree import cluster_as_of
from risk.data import latest_as_of

D0, D1, D2 = date(2020, 1, 1), date(2020, 3, 2), date(2020, 5, 4)
F1, F2 = date(2020, 2, 28), date(2020, 5, 1)


class PinnedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for market in ("kr", "us"):
            inst = Instrument.objects.create(market=market, symbol="A", currency="KRW" if market == "kr" else "USD")
            for day, friday in ((D1, F1), (D2, F2)):
                VolForecast.objects.create(instrument=inst, as_of=day, sigma_ann=0.3, method="har@1")
                RiskScore.objects.create(instrument=inst, as_of=day, total=50.0, method="pct4+dil@2")
                make_recommend(inst, as_of=day)
                Cluster.objects.create(instrument=inst, as_of=friday, cluster_id="g-1", method="cluster@2")
                make_sentiment(market, day)

    def setUp(self):
        cache.clear()

    def test_pinned_reads_on_or_before(self):
        with pinned(D1):
            self.assertEqual(pinned_day(), D1)
            self.assertEqual(latest_as_of(), {"kr": D1, "us": D1})
            self.assertEqual(recommend_as_of(), {"kr": D1, "us": D1})
            self.assertEqual(score_as_of(), {"kr": D1, "us": D1})
            self.assertEqual(cluster_as_of(), {"kr": F1, "us": F1})
            self.assertEqual(latest_sentiment()["kr"].date, D1)
        self.assertIsNone(pinned_day())
        self.assertEqual(latest_as_of(), {"kr": D2, "us": D2})

    def test_pinned_does_not_touch_cache(self):
        with pinned(D1):
            latest_as_of()
            cluster_as_of()
            recommend_as_of()
            score_as_of()
        for key in ("risk:as_of", "cluster:as_of", "market:recommend_as_of", "market:score_as_of"):
            self.assertIsNone(cache.get(key), key)

    def test_pinned_ignores_filled_cache(self):
        latest_as_of()
        cluster_as_of()
        with pinned(D1):
            self.assertEqual(latest_as_of(), {"kr": D1, "us": D1})
            self.assertEqual(cluster_as_of(), {"kr": F1, "us": F1})

    def test_pinned_before_any_rows_is_empty(self):
        with pinned(D0):
            self.assertEqual(latest_as_of(), {})
            self.assertEqual(cluster_as_of(), {})
            self.assertEqual(recommend_as_of(), {})
            self.assertEqual(latest_sentiment(), {})

    def test_nested_restores(self):
        with pinned(D2):
            with pinned(D1):
                self.assertEqual(pinned_day(), D1)
            self.assertEqual(pinned_day(), D2)
