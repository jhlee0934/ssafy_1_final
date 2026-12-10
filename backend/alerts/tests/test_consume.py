import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import DataError
from django.test import TestCase

from alerts.consume import commit_start, handle, run
from alerts.deliver import deliver
from alerts.models import Alert
from market.models import Disclosure, Instrument, Watchlist
from portfolio.models import Holding, Portfolio


def event(kind="surge", **over):
    msg = {"alert_id": f"{kind}:kr:005930:2026-12-10:down", "type": kind, "market": "kr", "currency": "KRW",
           "symbol": "005930", "user_key": None, "ts": "2026-12-10T01:00:00Z", "price": 70000.0, "day_return": -0.04,
           "sigma_daily": 0.012, "multiple": 3.3, "rv_intraday": 0.0, "stop_price": None, "replay": False}
    return {**msg, **over}


def disclosure(symbol="005930", market="kr", source_id="20261210000001"):
    return {"market": market, "symbol": symbol, "source_id": source_id, "form": "주요사항보고서", "title": "유상증자 결정",
            "event_type": "dilution", "filed_at": "2026-12-09T15:00:00Z", "url": "https://dart.fss.or.kr/x"}


class FakeMessage:
    def __init__(self, topic, value):
        self._topic, self._value = topic, value

    def topic(self):
        return self._topic

    def value(self):
        return self._value

    def error(self):
        return None

    def offset(self):
        return 0


class FakeConsumer:
    def __init__(self, messages):
        self.messages, self.commits = list(messages), 0

    def poll(self, timeout):
        return self.messages.pop(0) if self.messages else None

    def commit(self, message, asynchronous):
        self.commits += 1


class ConsumeTests(TestCase):
    def setUp(self):
        # run()이 테스트의 DB 연결(트랜잭션)을 닫지 않게 한다
        patcher = mock.patch("alerts.consume.close_old_connections")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.inst = Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자   ")
        self.a = self.user("a@example.com")
        self.b = self.user("b@example.com")

    def user(self, email):
        return get_user_model().objects.create_user(email=email, password="pw-123456789")

    def hold(self, user, inst=None, stop=None, name="기본 포트폴리오"):
        p, _ = Portfolio.objects.get_or_create(user=user, name=name)
        return Holding.objects.create(portfolio=p, instrument=inst or self.inst, quantity=1, stop_price=stop)

    def test_surge_goes_to_every_holder_once(self):
        self.hold(self.a)
        self.hold(self.a, name="둘째")
        self.hold(self.b)
        assert handle("alert.event", event()) == 2
        a = Alert.objects.get(user=self.a)
        assert a.type == "surge" and a.instrument == self.inst and a.alert_id == "surge:kr:005930:2026-12-10:down"
        assert a.payload == {"market": "kr", "symbol": "005930", "name": "삼성전자", "currency": "KRW",
                             "price": 70000.0, "day_return": -0.04, "multiple": 3.3}

    def test_surge_with_null_numbers(self):
        Instrument.objects.filter(pk=self.inst.pk).update(name=None)
        self.hold(self.a)
        assert handle("alert.event", event(day_return=None, multiple=None)) == 1
        p = Alert.objects.get().payload
        assert p["day_return"] is None and p["multiple"] is None and p["name"] is None

    def test_stoploss_goes_to_user_key_only(self):
        self.hold(self.a, stop=71000)
        self.hold(self.b, stop=71000)
        msg = event("stoploss", user_key=self.a.user_key, stop_price=71000.0)
        assert handle("alert.event", msg) == 1
        a = Alert.objects.get()
        assert a.user == self.a
        assert a.payload == {"market": "kr", "symbol": "005930", "name": "삼성전자", "currency": "KRW",
                             "price": 70000.0, "stop_price": 71000.0}

    def test_stoploss_dropped_when_stop_removed(self):
        self.hold(self.a, stop=None)
        with self.assertLogs("alerts.consume", "WARNING"):
            assert handle("alert.event", event("stoploss", user_key=self.a.user_key, stop_price=71000.0)) == 0
            assert handle("alert.event", event("stoploss", user_key="nobody", stop_price=71000.0)) == 0
        assert not Alert.objects.exists()

    def test_disclosure_holder_and_watcher_once(self):
        self.hold(self.a)
        Watchlist.objects.create(user=self.a, instrument=self.inst)
        Watchlist.objects.create(user=self.b, instrument=self.inst)
        assert handle("disclosure.new", disclosure()) == 2
        a = Alert.objects.get(user=self.a)
        assert a.alert_id == "disclosure:kr:20261210000001" and a.type == "disclosure"
        assert a.payload == {"market": "kr", "symbol": "005930", "name": "삼성전자", "title": "유상증자 결정",
                             "url": "https://dart.fss.or.kr/x", "form": "주요사항보고서"}
        d = Disclosure.objects.get()
        assert d.event_type == "dilution" and d.filed_at.isoformat() == "2026-12-09T15:00:00+00:00"

    def test_disclosure_same_filing_two_tickers_once(self):
        brk_a = Instrument.objects.create(market="us", symbol="BRK.A", currency="USD", name="Berkshire A")
        brk_b = Instrument.objects.create(market="us", symbol="BRK.B", currency="USD", name="Berkshire B")
        self.hold(self.a, brk_a)
        self.hold(self.a, brk_b)
        first = handle("disclosure.new", disclosure("BRK.A", "us", "0001067983-26-000001"))
        second = handle("disclosure.new", disclosure("BRK.B", "us", "0001067983-26-000001"))
        assert (first, second) == (1, 0)
        assert Alert.objects.count() == 1 and Disclosure.objects.count() == 2

    def test_disclosure_existing_row_still_alerts(self):
        self.hold(self.a)
        handle("disclosure.new", disclosure())
        Alert.objects.all().delete()
        assert handle("disclosure.new", disclosure()) == 1
        assert Disclosure.objects.count() == 1

    def test_unknown_symbol_and_bad_message_are_skipped(self):
        self.hold(self.a)
        bad = [("alert.event", event(symbol="999999")), ("alert.event", event(type="other")),
               ("alert.event", {k: v for k, v in event().items() if k != "alert_id"}), ("alert.event", ["x"]),
               ("disclosure.new", disclosure(symbol="999999")), ("disclosure.new", {"market": "kr", "symbol": "005930"}),
               ("disclosure.new", {**disclosure(), "filed_at": "어제"})]
        with self.assertLogs("alerts.consume", "WARNING"):
            assert [handle(t, m) for t, m in bad] == [0] * len(bad)
        assert not Alert.objects.exists() and not Disclosure.objects.exists()

    def test_skip_log_leaves_out_user_key(self):
        # 손절선이 지워진 뒤 오는 알림은 날마다 건너뛴다. 그 기록에 user_key(값과 alert_id 끝)가 남지 않아야 한다
        msg = event("stoploss", user_key=self.a.user_key, stop_price=71000.0,
                    alert_id=f"stoploss:kr:005930:2026-12-10:{self.a.user_key}")
        with self.assertLogs("alerts.consume", "WARNING") as logs:
            handle("alert.event", msg)
        assert "005930" in logs.output[0] and str(self.a.user_key) not in logs.output[0]

    def test_duplicate_event_delivers_once(self):
        self.hold(self.a)
        assert [handle("alert.event", event()), handle("alert.event", event())] == [1, 0]

    def _run(self, messages):
        consumer = FakeConsumer(messages)
        run(consumer, stop=lambda: not consumer.messages)
        return consumer

    def test_run_commits_each_message_and_skips_bad_json(self):
        self.hold(self.a)
        with self.assertLogs("alerts.consume", "WARNING"):
            consumer = self._run([FakeMessage("alert.event", json.dumps(event()).encode()),
                                  FakeMessage("alert.event", b"{not json")])
        assert consumer.commits == 2 and Alert.objects.count() == 1

    def test_run_does_not_commit_on_handler_error(self):
        consumer = FakeConsumer([FakeMessage("alert.event", json.dumps(event()).encode())])
        with mock.patch("alerts.consume.handle", side_effect=RuntimeError("db down")), self.assertRaises(RuntimeError):
            run(consumer)
        assert consumer.commits == 0

    def test_run_skips_message_the_db_rejects(self):
        # 표의 열 길이를 넘는 값 같은 메시지는 다시 읽어도 똑같이 실패한다. 건너뛰지 않으면 컨슈머가 그 자리에서 되풀이해 죽는다
        self.hold(self.a)
        too_long = disclosure(source_id="9" * 41)
        with mock.patch("alerts.deliver._send") as send, self.assertLogs("alerts.consume", "WARNING"), \
                self.captureOnCommitCallbacks(execute=True):
            consumer = self._run([FakeMessage("disclosure.new", json.dumps(too_long).encode()),
                                  FakeMessage("alert.event", json.dumps(event()).encode())])
        assert consumer.commits == 2 and Alert.objects.count() == 1 and send.call_count == 1

    def test_run_skips_values_that_fail_every_time(self):
        # 메시지 값만으로 나는 오류: 문자열이어야 할 type이 목록, DB로 보낼 수 없는 글자(짝 없는 서로게이트)
        self.hold(self.a)
        bad = [event(type=["surge"]), disclosure(source_id="\ud800")]
        with self.assertLogs("alerts.consume", "WARNING"):
            consumer = self._run([FakeMessage("alert.event", json.dumps(bad[0]).encode()),
                                  FakeMessage("disclosure.new", json.dumps(bad[1]).encode()),
                                  FakeMessage("alert.event", json.dumps(event()).encode())])
        assert consumer.commits == 3 and Alert.objects.count() == 1

    def test_run_saves_a_message_all_or_nothing(self):
        # 받는 사람 둘 중 둘째에서 실패하면 첫째의 알림도 저장·전송되지 않는다(건너뛴 메시지가 반만 남지 않게)
        self.hold(self.a)
        self.hold(self.b)
        calls = []

        def second_fails(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise DataError("value too long")
            return deliver(*args, **kwargs)

        with mock.patch("alerts.consume.deliver", side_effect=second_fails), mock.patch("alerts.deliver._send") as send, \
                self.assertLogs("alerts.consume", "WARNING"), self.captureOnCommitCallbacks(execute=True):
            consumer = self._run([FakeMessage("alert.event", json.dumps(event()).encode())])
        assert consumer.commits == 1 and not Alert.objects.exists() and not send.called

    def test_run_stops_on_code_error(self):
        # 메시지 탓이 아닌 오류(코드 버그)까지 건너뛰면 알림이 소리 없이 사라진다. 멈춰서 드러나게 한다
        consumer = FakeConsumer([FakeMessage("alert.event", json.dumps(event()).encode())])
        with mock.patch("alerts.consume.handle", side_effect=TypeError("bug")), self.assertRaises(TypeError):
            run(consumer)
        assert consumer.commits == 0


class FakePartition:
    def __init__(self, topic, offset, error=None):
        self.topic, self.offset, self.error = topic, offset, error


class StartConsumer:
    """커밋한 자리(committed)와 토픽의 끝(get_watermark_offsets)을 정해 둔 가짜."""

    def __init__(self, committed, ends):
        self._committed, self._ends, self.committed_offsets = committed, ends, None

    def committed(self, partitions, timeout):
        return [FakePartition(p.topic, *self._committed[p.topic]) if isinstance(self._committed[p.topic], tuple)
                else FakePartition(p.topic, self._committed[p.topic]) for p in partitions]

    def get_watermark_offsets(self, partition, timeout):
        return 0, self._ends[partition.topic]

    def commit(self, offsets, asynchronous):
        self.committed_offsets = {p.topic: p.offset for p in offsets}


class CommitStartTests(TestCase):
    def test_only_partitions_without_commit_get_the_end(self):
        # -1001은 Kafka가 '커밋한 자리 없음'으로 돌려주는 값(OFFSET_INVALID)
        consumer = StartConsumer({"alert.event": 10, "disclosure.new": -1001}, {"alert.event": 30, "disclosure.new": 89})
        commit_start(consumer, [FakePartition("alert.event", -1001), FakePartition("disclosure.new", -1001)])
        assert consumer.committed_offsets == {"disclosure.new": 89}

    def test_nothing_to_commit(self):
        consumer = StartConsumer({"alert.event": 10}, {"alert.event": 30})
        commit_start(consumer, [FakePartition("alert.event", -1001)])
        assert consumer.committed_offsets is None

    def test_failed_lookup_is_not_taken_for_no_commit(self):
        # 조회가 실패한 파티션도 offset이 음수로 온다. 그것을 '커밋 없음'으로 보고 끝을 커밋하면 밀린 메시지를 건너뛴다
        consumer = StartConsumer({"alert.event": (-1001, "broker error")}, {"alert.event": 30})
        commit_start(consumer, [FakePartition("alert.event", -1001)])
        assert consumer.committed_offsets is None
