from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import Client, TransactionTestCase

from alerts.consumers import AlertConsumer
from alerts.deliver import deliver, serialize


def _socket(user):
    c = WebsocketCommunicator(AlertConsumer.as_asgi(), "/ws/alerts/")
    c.scope["user"] = user
    return c


# on_commit이 실제로 돌아야 전송이 나가므로 TestCase(트랜잭션으로 감쌈)가 아니라 TransactionTestCase다
class AlertSocketTests(TransactionTestCase):
    def setUp(self):
        users = get_user_model().objects
        self.user = users.create_user(email="a@example.com", password="pw-123456789")
        self.other = users.create_user(email="b@example.com", password="pw-123456789")

    async def test_anonymous_is_rejected(self):
        connected, _ = await _socket(AnonymousUser()).connect()
        assert connected is False

    async def test_logged_in_receives_alert(self):
        c = _socket(self.user)
        connected, _ = await c.connect()
        assert connected
        a = await sync_to_async(deliver)(self.user.id, "surge", "x", {"price": 1})
        assert await c.receive_json_from() == serialize(a)
        await c.disconnect()

    async def test_other_user_receives_nothing(self):
        c = _socket(self.user)
        await c.connect()
        await sync_to_async(deliver)(self.other.id, "surge", "x", {"price": 1})
        assert await c.receive_nothing()
        await c.disconnect()

    async def test_browser_messages_are_ignored(self):
        c = _socket(self.user)
        await c.connect()
        await c.send_json_to({"anything": 1})
        assert await c.receive_nothing()
        await c.disconnect()

    # 아래는 config.asgi의 실제 경로(Origin 검사 → 세션 인증 → 라우팅)를 거친다. 위 테스트는 사용자를 직접 넣어 이 둘을 건너뛴다
    async def _connect(self, origin=None, login=None):
        from config.asgi import application

        headers = [(b"origin", origin)] if origin else []
        if login:
            client = Client()
            await sync_to_async(client.force_login)(login)
            headers.append((b"cookie", f"sessionid={client.cookies['sessionid'].value}".encode()))
        c = WebsocketCommunicator(application, "/ws/alerts/", headers=headers)
        connected, _ = await c.connect()
        if connected:
            await c.disconnect()
        return connected

    async def test_session_cookie_from_allowed_origin_connects(self):
        assert await self._connect(b"http://localhost", self.user) is True

    async def test_no_session_is_rejected(self):
        assert await self._connect(b"http://localhost") is False

    async def test_other_origin_is_rejected_even_with_session(self):
        assert await self._connect(b"http://evil.example", self.user) is False

    async def test_missing_origin_is_rejected(self):
        assert await self._connect(None, self.user) is False
