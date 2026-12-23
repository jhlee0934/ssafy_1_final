import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from alerts import kafka
from portfolio.models import Holding, Portfolio
from risk.tests.fixtures import make_index_etfs, make_instrument
from risk.tests.test_evaluate import LOCMEM

URL = "/api/portfolio"
PW = "pw-123456789"


class FakeProducer:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def produce(self, topic, key, value, on_delivery=None):
        if self.fail:
            raise RuntimeError("broker down")
        self.sent.append((topic, key.decode(), json.loads(value)))

    def poll(self, timeout):
        return 0

    def flush(self, timeout):
        return 0


def stock(stop, symbol="005930"):
    return {"market": "kr", "symbol": symbol, "quantity": 10, "avg_price": 70000, "stop_price": stop}


@override_settings(CACHES=LOCMEM)
class StoplossPublishTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="a@example.com", password=PW)
        self.client.force_login(self.user)
        make_index_etfs(("kr",))
        make_instrument("kr", "005930", seed=1)
        make_instrument("kr", "000660", seed=2)
        self.producer = FakeProducer()
        patcher = mock.patch.object(kafka, "_producer", self.producer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def put(self, rows, portfolio=None):
        url = URL if portfolio is None else f"{URL}?portfolio={portfolio}"
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.put(url, {"holdings": rows}, content_type="application/json")
        assert r.status_code == 200, r.content
        return r

    def stops(self):
        return [(key, value["stop_price"]) for _, key, value in self.producer.sent]

    def test_put_publishes_changed_stop(self):
        self.put([stock(70000)])
        key = f"kr:005930:{self.user.user_key}"
        assert self.producer.sent == [("rule.stoploss", key, {"market": "kr", "symbol": "005930",
                                                              "user_key": self.user.user_key, "stop_price": 70000.0})]

    def test_put_same_stop_publishes_nothing(self):
        self.put([stock(70000)])
        self.producer.sent.clear()
        self.put([stock(70000)])
        assert self.producer.sent == []

    def test_put_removed_holding_publishes_null(self):
        self.put([stock(70000), stock(None, "000660")])
        self.producer.sent.clear()
        self.put([stock(None, "000660")])
        assert self.stops() == [(f"kr:005930:{self.user.user_key}", None)]

    def test_two_portfolios_publish_highest(self):
        self.put([stock(60000)])
        second = Portfolio.objects.create(user=self.user, name="둘째")
        self.put([stock(70000)], portfolio=second.id)
        assert self.stops()[-1][1] == 70000.0
        self.producer.sent.clear()
        with self.captureOnCommitCallbacks(execute=True):
            assert self.client.delete(f"/api/portfolios/{second.id}").status_code == 204
        assert self.stops() == [(f"kr:005930:{self.user.user_key}", 60000.0)]

    def test_lower_stop_in_other_portfolio_publishes_nothing(self):
        self.put([stock(70000)])
        second = Portfolio.objects.create(user=self.user, name="둘째")
        self.producer.sent.clear()
        self.put([stock(60000)], portfolio=second.id)
        assert self.producer.sent == []

    def test_withdraw_publishes_null_for_all(self):
        self.put([stock(70000), stock(50000, "000660")])
        self.producer.sent.clear()
        user_key = self.user.user_key
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete("/api/auth/me", {"current_password": PW}, content_type="application/json")
        assert r.status_code == 204, r.content
        assert sorted(self.stops()) == [(f"kr:000660:{user_key}", None), (f"kr:005930:{user_key}", None)]

    def test_kafka_down_does_not_fail_put(self):
        self.producer.fail = True
        with self.assertLogs("alerts.kafka", "WARNING"):
            self.put([stock(70000)])
        assert Holding.objects.get(instrument__symbol="005930").stop_price == 70000

    def test_sync_stoploss_republishes_all(self):
        self.put([stock(70000), stock(50000, "000660")])
        self.producer.sent.clear()
        call_command("sync_stoploss", stdout=mock.Mock())
        assert sorted(self.stops()) == [(f"kr:000660:{self.user.user_key}", 50000.0),
                                        (f"kr:005930:{self.user.user_key}", 70000.0)]
