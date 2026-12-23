from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from market.models import Instrument, PriceDaily
from portfolio.models import Holding, Portfolio, PortfolioSnapshot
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
        assert r.status_code == 200 and r.json() == {"id": None, "name": None, "updated_at": None, "holdings": [],
                                                     "evaluation": None}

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


@override_settings(CACHES=LOCMEM)
class MultiPortfolioTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(self.user)
        make_index_etfs(("kr",))

    def create(self, name):
        return self.client.post("/api/portfolios", {"name": name}, content_type="application/json")

    def test_first_put_without_id_makes_default(self):
        assert self.client.put(URL, {"holdings": [KRW]}, content_type="application/json").status_code == 200
        assert self.client.get("/api/portfolios").json()[0]["name"] == "기본 포트폴리오"

    def test_each_portfolio_keeps_its_own_holdings(self):
        a, b = self.create("연금").json()["id"], self.create("여윳돈").json()["id"]
        usd = {"cash_currency": "USD", "quantity": 100}
        self.client.put(f"{URL}?portfolio={b}", {"holdings": [usd]}, content_type="application/json")
        self.client.put(f"{URL}?portfolio={a}", {"holdings": [KRW]}, content_type="application/json")
        assert self.client.get(f"{URL}?portfolio={b}").json()["holdings"] == [usd]
        # id를 빼면 가장 먼저 만든 포트폴리오다
        body = self.client.get(URL).json()
        assert body["id"] == a and body["name"] == "연금" and body["holdings"] == [KRW]
        assert PortfolioSnapshot.objects.filter(portfolio_id=b).count() == 1

    def test_other_users_portfolio_is_404(self):
        other = get_user_model().objects.create_user(email="b@example.com", password="pw-123456789")
        theirs = Portfolio.objects.create(user=other)
        assert self.client.get(f"{URL}?portfolio={theirs.id}").status_code == 404
        assert self.client.put(f"{URL}?portfolio={theirs.id}", {"holdings": [KRW]},
                               content_type="application/json").status_code == 404
        assert self.client.patch(f"/api/portfolios/{theirs.id}", {"name": "x"},
                                 content_type="application/json").status_code == 404
        assert self.client.delete(f"/api/portfolios/{theirs.id}").status_code == 404
        assert self.client.get(f"{URL}?portfolio=abc").status_code == 400

    def test_put_to_portfolio_deleted_meanwhile_is_404(self):
        # 다른 탭이 고른 포트폴리오를 지운 뒤 잠금을 얻은 경우: 지워진 칸에 보유를 넣지 않고 404로 끝낸다
        a = Portfolio.objects.create(user=self.user, name="연금")
        stale = Portfolio.objects.get(pk=a.pk)
        a.delete()
        with mock.patch("portfolio.views.pick_portfolio", return_value=stale):
            r = self.client.put(f"{URL}?portfolio={stale.pk}", {"holdings": [KRW]}, content_type="application/json")
        assert r.status_code == 404
        assert not Holding.objects.filter(portfolio_id=stale.pk).exists()

    def test_names_unique_per_user_without_count_limit(self):
        assert self.create("  연금  ").json()["name"] == "연금"
        r = self.create("연금")
        assert r.status_code == 400 and "name" in r.json()["fields"]
        assert self.create("   ").status_code == 400
        for i in range(15):
            assert self.create(f"p{i}").status_code == 201

    def test_rename_and_delete(self):
        a, b = self.create("연금").json()["id"], self.create("여윳돈").json()["id"]
        r = self.client.patch(f"/api/portfolios/{b}", {"name": "연금"}, content_type="application/json")
        assert r.status_code == 400
        r = self.client.patch(f"/api/portfolios/{b}", {"name": "단타"}, content_type="application/json")
        assert r.status_code == 200 and r.json()["name"] == "단타"
        self.client.put(f"{URL}?portfolio={a}", {"holdings": [KRW]}, content_type="application/json")
        assert self.client.delete(f"/api/portfolios/{a}").status_code == 204
        assert [p["id"] for p in self.client.get("/api/portfolios").json()] == [b]
        assert not Holding.objects.exists() and not PortfolioSnapshot.objects.exists()
