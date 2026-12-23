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


DCA = "/api/simulations/dca"


class DcaApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_fx()
        make_instrument("kr", "005930", weeks=60, forecast=False, seed=1)
        make_instrument("us", "AAPL", weeks=60, forecast=False, seed=4)
        for m, s in (("kr", "069500"), ("us", "SPY")):
            make_instrument(m, s, weeks=60, forecast=False, is_etf=True, sector=None)

    def get(self, **q):
        return self.client.get(DCA, {"market": "kr", "symbol": "005930", "start": "2026-01", "mode": "amount",
                                     "amount": "300000", **q})

    def test_shape_amount_mode(self):
        r = self.get()
        body = r.json()
        assert r.status_code == 200, body
        assert body["method"] == "dca@1" and body["mode"] == "amount" and body["amount_krw"] == 300000
        assert body["start"] == "2026-01-01" and body["buys"] == 11  # 2026-01 ~ 2026-11
        last = body["series"][-1]
        assert last["paid_krw"] == 300000 * 11 == body["summary"]["portfolio"]["paid_krw"]
        assert body["series"][0]["value_krw"] == body["series"][0]["benchmark_krw"] == 300000
        p = body["summary"]["portfolio"]
        assert abs(p["gain"] - (p["final_krw"] / p["paid_krw"] - 1)) < 1e-3
        assert set(body["summary"]["benchmark"]) == {"final_krw", "paid_krw", "gain", "volatility", "max_drawdown"}

    def test_share_mode_ignores_amount(self):
        body = self.get(mode="share", amount="1").json()
        assert body["amount_krw"] is None and body["summary"]["portfolio"]["shares"] == body["buys"]
        assert body["summary"]["portfolio"]["cash_krw"] == 0

    def test_us_stock_paid_in_krw(self):
        body = self.get(market="us", symbol="AAPL", mode="share", benchmark="spy").json()
        # 1주 값은 원화 환산이라 달러 종가(100 근처)보다 훨씬 크다
        assert body["series"][0]["paid_krw"] > 10_000

    def test_late_listing_reports_real_start(self):
        body = self.get(start="2016-01").json()
        assert body["start"] == body["series"][0]["date"] > "2016-01-31"

    def test_start_without_prices_400(self):
        r = self.get(start="2027-01")
        assert r.status_code == 400 and "start" in r.json()["fields"]

    def test_bad_inputs_400(self):
        for q, field in (({"mode": "x"}, "mode"), ({"start": "2026-1-01"}, "start"), ({"amount": "9999"}, "amount"),
                         ({"amount": "abc"}, "amount"), ({"symbol": ""}, "symbol")):
            r = self.get(**q)
            assert r.status_code == 400 and field in r.json()["fields"], (q, r.json())

    def test_unknown_instrument_404(self):
        assert self.get(symbol="999999").status_code == 404

    def test_benchmark_missing_503(self):
        PriceDaily.objects.filter(instrument__symbol="069500").delete()
        assert self.get().status_code == 503

    def test_benchmark_closed_on_first_buy_uses_previous_close(self):
        # 미국 종목의 첫 매수일이 한국 휴장일이면 KODEX 200은 그 전 거래일 종가로 채워야 한다(503이 아니다)
        PriceDaily.objects.filter(instrument__symbol="069500", date=date(2026, 1, 1)).delete()
        r = self.get(market="us", symbol="AAPL", mode="share")
        assert r.status_code == 200, r.json()
        first = r.json()["series"][0]
        assert first["date"] == "2026-01-01" and first["benchmark_krw"] == first["paid_krw"]
