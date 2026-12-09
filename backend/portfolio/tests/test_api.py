from datetime import date

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from market.models import Instrument, PriceDaily
from portfolio.models import Holding, PortfolioSnapshot
from risk.tests.fixtures import make_index_etfs, make_instrument
from risk.tests.test_evaluate import LOCMEM

URL = "/api/portfolio"
STOCK = {"market": "kr", "symbol": "005930", "quantity": 10, "avg_price": 70000, "stop_price": None}
KRW = {"cash_currency": "KRW", "quantity": 1_000_000}


@override_settings(CACHES=LOCMEM)
class PortfolioApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(self.user)
        make_index_etfs(("kr",))

    def put(self, body):
        return self.client.put(URL, body, content_type="application/json")

    def test_requires_login(self):
        self.client.logout()
        assert self.client.get(URL).status_code == 403

    def test_get_empty(self):
        r = self.client.get(URL)
        assert r.status_code == 200 and r.json() == {"updated_at": None, "holdings": [], "evaluation": None}

    def test_put_then_get_roundtrip(self):
        make_instrument("kr", "005930")
        r = self.put({"holdings": [STOCK, KRW]})
        body = r.json()
        assert r.status_code == 200, body
        assert body["holdings"][0] == {**STOCK, "name": "종목005930", "currency": "KRW", "is_etf": False,
                                       "asset_class": "equity"}
        assert body["holdings"][1] == KRW
        assert body["evaluation"]["total_krw"] > 0 and body["updated_at"]
        again = self.client.get(URL).json()
        assert again["holdings"] == body["holdings"]
        snap = PortfolioSnapshot.objects.get()
        assert snap.items == [STOCK, KRW] and snap.from_proposal is False

    def test_put_from_proposal_moves_check_base_date(self):
        make_instrument("kr", "005930")
        get_user_model().objects.update(check_base_date=date(2026, 1, 1))
        assert self.put({"holdings": [STOCK, KRW], "from_proposal": True}).status_code == 200
        self.user.refresh_from_db()
        assert self.user.check_base_date == timezone.localdate()

    def test_put_without_from_proposal_keeps_check_base_date(self):
        make_instrument("kr", "005930")
        get_user_model().objects.update(check_base_date=date(2026, 1, 1))
        assert self.put({"holdings": [STOCK, KRW]}).status_code == 200
        self.user.refresh_from_db()
        assert self.user.check_base_date == date(2026, 1, 1)

    def test_put_empty_clears(self):
        make_instrument("kr", "005930")
        self.put({"holdings": [STOCK]})
        r = self.put({"holdings": []})
        assert r.status_code == 200 and r.json()["holdings"] == [] and r.json()["evaluation"] is None
        assert self.client.get(URL).json()["holdings"] == []

    def test_put_unknown_symbol_row_error(self):
        make_instrument("kr", "005930")
        self.put({"holdings": [STOCK]})
        r = self.put({"holdings": [STOCK, {"market": "kr", "symbol": "999999", "quantity": 1}]})
        assert r.status_code == 400 and r.json()["fields"]["holdings"] == [{}, {"symbol": ["없는 종목입니다."]}]
        assert Holding.objects.count() == 1

    def test_cash_row_rejects_avg_price(self):
        r = self.put({"holdings": [{**KRW, "avg_price": 1}]})
        assert r.status_code == 400 and r.json()["fields"]["holdings"][0]

    def test_duplicate_row(self):
        make_instrument("kr", "005930")
        r = self.put({"holdings": [STOCK, STOCK]})
        assert r.status_code == 400 and "symbol" in r.json()["fields"]["holdings"][1]

    def test_get_evaluation_null_when_unavailable(self):
        make_instrument("us", "AAPL", forecast=False)
        r = self.put({"holdings": [{"market": "us", "symbol": "AAPL", "quantity": 1}]})
        assert r.status_code == 200 and r.json()["evaluation"] is None
        assert self.client.get(URL).json()["evaluation"] is None

    def test_get_evaluation_null_when_saved_stock_lost_prices(self):
        inst = make_instrument("kr", "005930")
        assert self.put({"holdings": [STOCK]}).status_code == 200
        # 저장한 뒤 시세가 끊기면 evaluate가 행 오류(ValidationError)를 내지만 GET은 목록을 그대로 준다
        PriceDaily.objects.filter(instrument=inst).delete()
        cache.clear()
        body = self.client.get(URL).json()
        assert body["evaluation"] is None and [h["symbol"] for h in body["holdings"]] == ["005930"]

    def test_put_locks_user_row(self):
        # 두 탭 동시 저장이 유일 제약 500을 내지 않게 사용자 행을 잠근다. 잠금 줄이 빠지면 여기서 잡힌다
        with CaptureQueriesContext(connection) as q:
            assert self.put({"holdings": [KRW]}).status_code == 200
        user_table = get_user_model()._meta.db_table
        assert any("FOR UPDATE" in x["sql"] and user_table in x["sql"] for x in q.captured_queries)

    def test_name_is_stripped(self):
        Instrument.objects.create(market="kr", symbol="005950", currency="KRW", name="(주)이수화학   ")
        r = self.put({"holdings": [{"market": "kr", "symbol": "005950", "quantity": 1}]})
        assert r.status_code == 200 and r.json()["holdings"][0]["name"] == "(주)이수화학"
