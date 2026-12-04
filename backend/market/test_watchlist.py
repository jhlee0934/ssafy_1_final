"""GET/POST/DELETE /api/watchlist."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from market.models import Instrument, Watchlist

URL = "/api/watchlist"


class WatchlistTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.a = User.objects.create_user("a@example.com", "pw-1234")
        self.b = User.objects.create_user("b@example.com", "pw-1234")
        Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")
        Instrument.objects.create(market="us", symbol="BRK.B", currency="USD", name="Berkshire B")

    def send(self, method, market, symbol):
        return getattr(self.client, method)(URL, {"market": market, "symbol": symbol}, content_type="application/json")

    def test_requires_login(self):
        assert self.client.get(URL).status_code == 403

    def test_add_list_remove(self):
        self.client.force_login(self.a)
        r = self.send("post", "kr", "005930")
        assert r.status_code == 201, r.content
        assert r.json() == [{"market": "kr", "symbol": "005930", "name": "삼성전자"}]
        r = self.send("post", "us", "brk.b")
        assert [row["symbol"] for row in r.json()] == ["005930", "BRK.B"]
        r = self.send("delete", "kr", "005930")
        assert r.status_code == 200
        assert r.json() == [{"market": "us", "symbol": "BRK.B", "name": "Berkshire B"}]
        assert self.client.get(URL).json() == r.json()

    def test_add_twice_is_idempotent(self):
        self.client.force_login(self.a)
        self.send("post", "kr", "005930")
        assert self.send("post", "kr", "005930").status_code == 200
        assert Watchlist.objects.count() == 1

    def test_other_users_list_is_separate(self):
        self.client.force_login(self.a)
        self.send("post", "kr", "005930")
        self.client.force_login(self.b)
        assert self.client.get(URL).json() == []

    def test_unknown_symbol_is_400(self):
        self.client.force_login(self.a)
        r = self.send("post", "kr", "999999")
        assert r.status_code == 400 and "symbol" in r.json()["fields"]
        r = self.send("post", "jp", "005930")
        assert r.status_code == 400 and "market" in r.json()["fields"]

    def test_limit(self):
        insts = Instrument.objects.bulk_create(
            Instrument(market="kr", symbol=f"{n:06d}", currency="KRW", name=f"종목{n}") for n in range(1, 101)
        )
        Watchlist.objects.bulk_create(Watchlist(user=self.a, instrument=i) for i in insts)
        self.client.force_login(self.a)
        r = self.send("post", "kr", "005930")
        assert r.status_code == 400
        assert r.json()["detail"] == "관심 종목은 100개까지 담을 수 있습니다."

    def test_remove_missing_is_ok(self):
        self.client.force_login(self.a)
        assert self.send("delete", "kr", "005930").status_code == 200

    def test_remove_delisted(self):
        # 담은 뒤 유니버스에서 빠진 종목(active=false)도 목록에서 지울 수 있어야 한다
        self.client.force_login(self.a)
        self.send("post", "kr", "005930")
        Instrument.objects.filter(symbol="005930").update(active=False)
        r = self.send("delete", "kr", "005930")
        assert r.status_code == 200 and r.json() == []
        assert self.send("post", "kr", "005930").status_code == 400

    def test_add_locks_user_row(self):
        # 동시 담기로 한도를 넘지 않게 사용자 행을 잠근다. 잠금 줄이 빠지면 여기서 잡힌다
        self.client.force_login(self.a)
        with CaptureQueriesContext(connection) as q:
            assert self.send("post", "kr", "005930").status_code == 201
        user_table = get_user_model()._meta.db_table
        assert any("FOR UPDATE" in x["sql"] and user_table in x["sql"] for x in q.captured_queries)

    def test_concurrent_add_is_not_500(self):
        # 두 탭이 동시에 담으면 한쪽은 '없음'을 본 뒤 만들다 유일 제약에 걸린다. 그 순간을 흉내 낸다
        self.client.force_login(self.a)
        self.send("post", "kr", "005930")
        with mock.patch("django.db.models.query.QuerySet.exists", return_value=False):
            r = self.send("post", "kr", "005930")
        assert r.status_code == 200 and Watchlist.objects.count() == 1
