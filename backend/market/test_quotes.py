"""POST /api/instruments/quotes: 처음 구성 화면의 원화 환산가."""
from datetime import timedelta

from django.test import TestCase

from market.models import PriceDaily
from risk.tests.fixtures import AS_OF, make_fx, make_index_etfs, make_instrument


class QuotesTests(TestCase):
    URL = "/api/instruments/quotes"

    def setUp(self):
        self.kr = make_instrument("kr", "114260", weeks=2, is_etf=True, asset_class="bond")
        self.us = make_instrument("us", "MSFT", weeks=2)
        make_fx(rate=1400.0)
        self.close(self.kr, 110_000)
        self.close(self.us, 421.37)

    def close(self, inst, value):
        PriceDaily.objects.filter(instrument=inst, date=AS_OF).update(close=value)

    def post(self, *items):
        return self.client.post(self.URL, {"items": [{"market": m, "symbol": s} for m, s in items]},
                                content_type="application/json")

    def test_prices_in_krw(self):
        r = self.post(("us", "msft"), ("kr", "114260"))
        assert r.status_code == 200, r.content
        body = r.json()
        assert body["as_of"] == {"kr": AS_OF.isoformat(), "us": AS_OF.isoformat()}
        assert abs(body["usdkrw"] - 1400) < 1e-6
        us, kr = body["items"]
        assert (us["symbol"], us["price"], us["price_krw"]) == ("MSFT", 421.37, 589918)
        assert (kr["price_krw"], kr["is_etf"], kr["asset_class"]) == (110_000, True, "bond")

    def test_matches_evaluate_value(self):
        # 장바구니가 쓰는 가격과 evaluate의 평가액이 다르면 남은 예산과 저장 뒤 총액이 어긋난다
        make_index_etfs()
        q = self.post(("us", "MSFT")).json()["items"][0]["price_krw"]
        e = self.client.post("/api/portfolio/evaluate", {"holdings": [{"market": "us", "symbol": "MSFT", "quantity": 1}]},
                             content_type="application/json")
        assert e.status_code == 200, e.content
        assert e.json()["assets"][0]["value_krw"] == q

    def test_skips_unknown_and_stale(self):
        PriceDaily.objects.filter(instrument=self.us).update(close=1)
        PriceDaily.objects.filter(instrument=self.us, date__gt=AS_OF - timedelta(days=400)).delete()
        body = self.post(("kr", "999999"), ("us", "MSFT"), ("kr", "114260"), ("kr", "114260")).json()
        assert [i["symbol"] for i in body["items"]] == ["114260"]

    def test_rejects_empty_and_bad_market(self):
        assert self.post().status_code == 400
        assert self.post(("jp", "7203")).status_code == 400
