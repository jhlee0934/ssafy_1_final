from datetime import date

import pandas as pd
from django.test import TestCase

from market.models import PriceDaily
from market.test_sentiment import make_sentiment
from risk.tests.fixtures import AS_OF, make_fx, make_instrument
from simulation.models import Simulation

DAYS = [d.date() for d in pd.bdate_range(end=AS_OF, periods=3)]
SERIES = [{"date": d.isoformat(), "value_krw": v, "index": v / 1000, "stock": 0.5, "bond": 0.3, "cash": 0.2}
          for d, v in zip(DAYS, (1000, 1100, 990))]
CHECKS = [{"date": DAYS[0].isoformat(), "applied": True, "error": None, "holdings": [{"cash_currency": "KRW",
                                                                                      "quantity": 1000}]}]


def make_run(profile="neutral", months=2, variant="managed", seed=10_000_000):
    return Simulation.objects.create(risk_profile=profile, seed_krw=seed, check_months=months, variant=variant,
                                     start=DAYS[0], end=DAYS[-1], method="sim@1", checks=CHECKS, series=SERIES,
                                     summary={"return": -0.01})


class SimulationApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_fx()
        for m, s in (("kr", "069500"), ("us", "SPY")):
            inst = make_instrument(m, s, forecast=False, is_etf=True, sector=None)
            PriceDaily.objects.filter(instrument=inst, date=DAYS[1]).update(close=200.0)
            PriceDaily.objects.filter(instrument=inst, date=DAYS[0]).update(close=100.0)
        for months in (2, 6, 12):
            make_run(months=months)
        make_run(profile="stable")
        cls.hold = make_run(months=0, variant="hold")
        make_sentiment("kr", DAYS[0], score_5d=40.0)
        make_sentiment("us", DAYS[1], score_5d=60.0)
        make_sentiment("kr", date(2020, 1, 2), score_5d=10.0)

    def test_list_hides_hold_and_filters(self):
        r = self.client.get("/api/simulations?risk_profile=neutral")
        assert r.status_code == 200, r.json()
        j = r.json()
        assert [x["check_months"] for x in j["results"]] == [2, 6, 12] and j["method"] == "sim@1"
        assert set(j["results"][0]) == {"id", "risk_profile", "seed_krw", "check_months", "start", "end", "summary"}

    def test_list_all_orders_by_profile(self):
        j = self.client.get("/api/simulations").json()
        assert [x["risk_profile"] for x in j["results"]] == ["stable", "neutral", "neutral", "neutral"]

    def test_list_bad_profile(self):
        assert self.client.get("/api/simulations?risk_profile=x").status_code == 400

    def test_detail_has_benchmark_and_sentiment(self):
        run = Simulation.objects.get(risk_profile="neutral", check_months=2)
        r = self.client.get(f"/api/simulations/{run.id}?benchmark=spy")
        assert r.status_code == 200, r.json()
        j = r.json()
        assert j["benchmark"] == "spy" and j["start"] == DAYS[0].isoformat()
        assert j["series"][0]["benchmark_krw"] == j["series"][0]["value_krw"] == 1000
        assert "holdings" not in j["checks"][0] and j["checks"][0]["applied"] is True
        assert j["sentiment"] == [{"date": DAYS[0].isoformat(), "kr": 40.0, "us": None},
                                  {"date": DAYS[1].isoformat(), "kr": None, "us": 60.0}]
        assert j["summary"]["portfolio"] == {"return": -0.01} and set(j["summary"]["benchmark"]) >= {"return"}
        assert isinstance(j["drawdowns"], list)

    def test_detail_default_benchmark_doubles(self):
        run = Simulation.objects.get(risk_profile="neutral", check_months=2)
        j = self.client.get(f"/api/simulations/{run.id}").json()
        # 국내 지수 ETF 종가가 100 → 200이 된 날 벤치마크 평가액도 두 배다
        assert j["benchmark"] == "kodex200" and j["series"][1]["benchmark_krw"] == 2000

    def test_detail_bad_benchmark(self):
        run = Simulation.objects.get(risk_profile="neutral", check_months=2)
        assert self.client.get(f"/api/simulations/{run.id}?benchmark=x").status_code == 400

    def test_detail_hold_is_404(self):
        assert self.client.get(f"/api/simulations/{self.hold.id}").status_code == 404
        assert self.client.get("/api/simulations/999999").status_code == 404
