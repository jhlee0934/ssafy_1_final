from django.contrib.auth import get_user_model
from django.test import TestCase

from feed.models import UserEvent
from market.models import Instrument

URL = "/api/events"


class EventTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")

    def post(self, body):
        return self.client.post(URL, body, content_type="application/json")

    def test_requires_login(self):
        assert self.post({"event": "open_news", "market": "kr", "symbol": "005930"}).status_code == 403

    def test_saves_event(self):
        self.client.force_login(self.user)
        r = self.post({"event": "open_news", "market": "kr", "symbol": "005930", "doc_id": "abc"})
        assert r.status_code == 201, r.content
        e = UserEvent.objects.get()
        assert (e.user, e.event, e.market, e.symbol, e.doc_id) == (self.user, "open_news", "kr", "005930", "abc")

    def test_bad_event_and_unknown_symbol(self):
        self.client.force_login(self.user)
        r = self.post({"event": "like", "market": "kr", "symbol": "005930"})
        assert r.status_code == 400 and "event" in r.json()["fields"]
        r = self.post({"event": "open_news", "market": "kr", "symbol": "999999"})
        assert r.status_code == 400 and "symbol" in r.json()["fields"]
        assert not UserEvent.objects.exists()
