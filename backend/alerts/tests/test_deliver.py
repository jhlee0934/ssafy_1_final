from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from alerts.deliver import deliver, serialize
from alerts.models import Alert


def make_user(email="a@example.com"):
    return get_user_model().objects.create_user(email=email, password="pw-123456789")


class DeliverTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_same_alert_id_saved_once(self):
        with mock.patch("alerts.deliver._send") as send, self.captureOnCommitCallbacks(execute=True):
            first = deliver(self.user.id, "surge", "surge:kr:005930:2026-12-10:up", {"price": 1})
            second = deliver(self.user.id, "surge", "surge:kr:005930:2026-12-10:up", {"price": 2})
        assert isinstance(first, Alert) and second is None
        assert Alert.objects.count() == 1
        # 전송도 한 번이고, 보낸 것은 저장한 한 건의 모양이다
        send.assert_called_once_with(self.user.id, serialize(first))

    def test_same_alert_id_goes_to_each_user(self):
        other = make_user("b@example.com")
        assert deliver(self.user.id, "disclosure", "disclosure:kr:1", {}) is not None
        assert deliver(other.id, "disclosure", "disclosure:kr:1", {}) is not None
        assert Alert.objects.count() == 2

    def test_send_failure_keeps_row(self):
        layer = mock.Mock()
        layer.group_send.side_effect = RuntimeError("redis down")
        with mock.patch("alerts.deliver.get_channel_layer", return_value=layer), \
                self.assertLogs("alerts.deliver", "WARNING"), self.captureOnCommitCallbacks(execute=True):
            deliver(self.user.id, "surge", "x", {})
        assert Alert.objects.count() == 1

    def test_serialize_shape(self):
        a = deliver(self.user.id, "surge", "x", {"price": 1})
        out = serialize(a)
        assert set(out) == {"id", "type", "payload", "created_at", "read_at"}
        assert out["id"] == a.id and out["type"] == "surge" and out["payload"] == {"price": 1}
        assert out["read_at"] is None and out["created_at"].endswith("Z")
