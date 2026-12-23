from datetime import date, datetime, timezone
from unittest import mock

import pandas as pd
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import FxDaily, PriceDaily, VolForecast
from portfolio.models import Portfolio, PortfolioSnapshot
from risk.data import Unavailable
from risk.tests.fixtures import AS_OF, make_fx, make_instrument
from risk.tests.test_evaluate import LOCMEM

URL = "/api/portfolio/performance"
TOP_KEYS = {"benchmark", "from", "as_of", "method", "series", "snapshots", "drawdowns", "summary", "price_range_krw",
            "target_sigma"}
STOCK = {"market": "kr", "symbol": "005930", "quantity": 100_000}
KRW = {"cash_currency": "KRW", "quantity": 100_000}


@override_settings(CACHES=LOCMEM)
class PerformanceApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(self.user)
        self.p = Portfolio.objects.create(user=self.user)
        make_instrument("kr", "005930", weeks=8, seed=1)
        make_instrument("kr", "069500", weeks=8, seed=2, is_etf=True)
        make_instrument("us", "SPY", weeks=8, seed=3, is_etf=True)
        make_fx(days=60)

    def snap(self, day: date, items, from_proposal=False):
        s = PortfolioSnapshot.objects.create(portfolio=self.p, items=items, from_proposal=from_proposal)
        PortfolioSnapshot.objects.filter(pk=s.pk).update(
            taken_at=datetime(day.year, day.month, day.day, 3, tzinfo=timezone.utc))

    def test_requires_login(self):
        self.client.logout()
        assert self.client.get(URL).status_code == 403

    def test_shape_and_values(self):
        self.snap(date(2026, 10, 20), [STOCK])
        self.snap(date(2026, 11, 3), [STOCK, KRW], from_proposal=True)
        r = self.client.get(URL)
        body = r.json()
        assert r.status_code == 200, body
        assert set(body) == TOP_KEYS
        assert body["method"] == "twr@1"
        assert body["benchmark"] == "kodex200" and body["from"] == "2026-10-20" and body["as_of"] == AS_OF.isoformat()
        assert len(body["series"]) == len(pd.bdate_range("2026-10-20", AS_OF))
        assert body["series"][0]["index"] == 1.0
        assert body["series"][0]["value_krw"] == body["series"][0]["benchmark_krw"]
        assert [s["from_proposal"] for s in body["snapshots"]] == [False, True]
        assert body["snapshots"][1]["date"] == "2026-11-03" and body["snapshots"][1]["flow_krw"] == 100_000
        assert set(body["summary"]) == {"portfolio", "benchmark"}
        assert len(body["price_range_krw"]) == 2

    def test_series_drawdown_matches_summary(self):
        # 차트의 가장 깊은 점과 주인공 숫자(최대 낙폭)가 같아야 한다. 입출금(현금 추가)은 낙폭에 섞이지 않는다
        self.snap(date(2026, 10, 20), [STOCK])
        self.snap(date(2026, 11, 3), [STOCK, {"cash_currency": "KRW", "quantity": 10**12}])
        body = self.client.get(URL).json()
        for key, who in (("drawdown", "portfolio"), ("benchmark_drawdown", "benchmark")):
            line = [s[key] for s in body["series"]]
            assert line[0] == 0 and max(line) <= 0
            assert min(line) == body["summary"][who]["max_drawdown"] < 0
        peak = 0
        for s in body["series"]:
            peak = max(peak, s["index"])
            self.assertAlmostEqual(s["drawdown"], s["index"] / peak - 1, places=3)

    def test_target_sigma_matches_evaluate(self):
        self.snap(date(2026, 10, 20), [STOCK, KRW])
        for profile in ("neutral", "stable"):
            self.user.risk_profile = profile
            self.user.save()
            want = self.client.post("/api/portfolio/evaluate", {"holdings": [STOCK, KRW], "risk_profile": profile},
                                    content_type="application/json").json()["profile"]["target_sigma"]
            self.assertAlmostEqual(self.client.get(URL).json()["target_sigma"], want, places=4)

    def test_target_sigma_null_without_index_forecast(self):
        self.snap(date(2026, 10, 20), [STOCK])
        with mock.patch("risk.performance_views._allocation", side_effect=Unavailable):
            body = self.client.get(URL).json()
        assert body["target_sigma"] is None and body["price_range_krw"]

    def test_from_rebases_index(self):
        self.snap(date(2026, 10, 20), [STOCK])
        body = self.client.get(URL, {"from": "2026-11-02"}).json()
        assert body["from"] == "2026-11-02" and body["series"][0]["date"] == "2026-11-02"
        assert body["series"][0]["index"] == 1.0

    def test_saved_after_last_close(self):
        # 종가는 AS_OF(11-17)까지인데 처음 저장이 그 뒤면 마지막 종가일 하나로 보여 준다
        self.snap(date(2026, 11, 20), [STOCK])
        body = self.client.get(URL).json()
        assert [s["date"] for s in body["series"]] == [AS_OF.isoformat()]
        assert body["series"][0]["index"] == 1.0 and body["snapshots"][0]["date"] == AS_OF.isoformat()

    def test_no_snapshot(self):
        body = self.client.get(URL).json()
        assert body["series"] == [] and body["summary"] is None and body["price_range_krw"] is None

    def test_from_after_last_day(self):
        self.snap(date(2026, 10, 20), [STOCK])
        r = self.client.get(URL, {"from": "2026-12-31"})
        assert r.status_code == 200 and r.json()["series"] == []

    def test_bad_params(self):
        assert "benchmark" in self.client.get(URL, {"benchmark": "nasdaq"}).json()["fields"]
        r = self.client.get(URL, {"from": "yesterday"})
        assert r.status_code == 400 and "from" in r.json()["fields"]

    def test_spy_in_krw(self):
        self.snap(date(2026, 10, 20), [STOCK])
        series = self.client.get(URL, {"benchmark": "spy"}).json()["series"]
        d1, d2 = date(2026, 11, 10), date(2026, 11, 11)
        line = {s["date"]: s["benchmark_krw"] for s in series}

        def krw(d):
            return (PriceDaily.objects.get(instrument__symbol="SPY", date=d).close
                    * FxDaily.objects.get(date=d).usdkrw)
        self.assertAlmostEqual(line[d2.isoformat()] / line[d1.isoformat()], krw(d2) / krw(d1), places=4)

    def test_series_usdkrw(self):
        # 리뷰 요청(MR !67): 달러 보기 토글이 금액을 그날 환율로 바꿀 수 있게 행마다 usdkrw를 싣는다
        self.snap(date(2026, 10, 20), [STOCK])
        series = self.client.get(URL).json()["series"]
        for row in series:
            self.assertAlmostEqual(row["usdkrw"], FxDaily.objects.get(date=row["date"]).usdkrw, places=2)

    def test_series_usdkrw_null_without_fx(self):
        # 환율이 없으면 가격표가 0으로 채운다. 0을 내면 화면이 나눌 때 무한대가 되므로 null로 낸다
        FxDaily.objects.all().delete()
        self.snap(date(2026, 10, 20), [STOCK])
        series = self.client.get(URL).json()["series"]
        assert series and all(row["usdkrw"] is None for row in series)

    def test_benchmark_without_prices_is_503(self):
        self.snap(date(2026, 10, 20), [STOCK])
        PriceDaily.objects.filter(instrument__symbol="069500").delete()
        r = self.client.get(URL)
        assert r.status_code == 503 and r.json() == {"detail": "벤치마크 시세가 아직 없습니다."}
        assert self.client.get(URL, {"benchmark": "spy"}).status_code == 200

    def test_price_range_matches_evaluate(self):
        # 가격 범위는 evaluate 전체를 돌리지 않고 3.3 계산만 하지만 값은 evaluate와 같아야 한다
        self.snap(date(2026, 10, 20), [STOCK, KRW])
        got = self.client.get(URL).json()["price_range_krw"]
        want = self.client.post("/api/portfolio/evaluate", {"holdings": [STOCK, KRW]},
                                content_type="application/json").json()["price_range_krw"]
        self.assertIsNotNone(got)
        self.assertEqual(got, want)


@override_settings(CACHES=LOCMEM)
class BenchmarkApiTests(TestCase):
    URL = "/api/portfolio/benchmark"

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="b@example.com", password="pw-123456789")
        self.client.force_login(self.user)

    def post(self, body):
        return self.client.post(self.URL, body, content_type="application/json")

    def test_requires_login(self):
        self.client.logout()
        assert self.post({"holdings": [KRW]}).status_code == 403

    def test_api_shape(self):
        make_instrument("kr", "005930", seed=1)
        make_instrument("kr", "069500", seed=2, is_etf=True)
        r = self.post({"holdings": [{"market": "kr", "symbol": "005930", "quantity": 1000}, KRW]})
        body = r.json()
        assert r.status_code == 200, body
        assert body["method"].endswith("lw@1+bench@1")
        assert set(body) == {"benchmark", "method", "as_of", "common_start", "sigma_ratio", "beta", "correlation",
                             "max_drawdown", "equity_weight"}
        assert body["benchmark"] == "kodex200"
        assert body["equity_weight"]["benchmark"] == 1.0 and 0 < body["equity_weight"]["portfolio"] < 1
        assert set(body["max_drawdown"]) == {"portfolio", "benchmark"}

    def test_bad_benchmark(self):
        r = self.post({"holdings": [KRW], "benchmark": "nasdaq"})
        assert r.status_code == 400 and "benchmark" in r.json()["fields"]

    def test_cash_only(self):
        make_instrument("kr", "069500", seed=2, is_etf=True)
        body = self.post({"holdings": [KRW]}).json()
        assert body["beta"] is None and body["correlation"] is None and body["sigma_ratio"] == 0

    def test_missing_benchmark_is_503_not_holdings_400(self):
        make_instrument("kr", "005930", seed=1)
        r = self.post({"holdings": [{"market": "kr", "symbol": "005930", "quantity": 1}]})
        assert r.status_code == 503 and r.json() == {"detail": "벤치마크 시세가 아직 없습니다."}

    def test_zero_benchmark_sigma_gives_null_ratio(self):
        make_instrument("kr", "005930", seed=1)
        make_instrument("kr", "069500", seed=2, is_etf=True)
        VolForecast.objects.filter(instrument__symbol="069500").update(sigma_ann=0.0)
        r = self.post({"holdings": [{"market": "kr", "symbol": "005930", "quantity": 1}]})
        assert r.status_code == 200 and r.json()["sigma_ratio"] is None

    def test_api_503(self):
        make_instrument("kr", "069500", seed=2, is_etf=True)
        make_instrument("us", "AAPL", forecast=False)
        r = self.post({"holdings": [{"market": "us", "symbol": "AAPL", "quantity": 1}]})
        assert r.status_code == 503 and r.json() == {"detail": "배치 결과가 아직 없습니다."}
