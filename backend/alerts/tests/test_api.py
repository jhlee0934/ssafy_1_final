from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from alerts.models import Alert

URL = "/api/alerts"


class AlertApiTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.user = users.create_user(email="a@example.com", password="pw-123456789")
        self.other = users.create_user(email="b@example.com", password="pw-123456789")
        self.client.force_login(self.user)

    def make(self, user, n, minutes_ago=0):
        a = Alert.objects.create(user=user, type="surge", alert_id=f"a{n}", payload={"n": n})
        Alert.objects.filter(pk=a.pk).update(created_at=timezone.now() - timedelta(minutes=minutes_ago))
        return a

    def test_list_is_newest_first_and_capped(self):
        for n in range(55):
            self.make(self.user, n, minutes_ago=n)
        body = self.client.get(URL).json()
        assert len(body) == 50
        assert [r["payload"]["n"] for r in body[:3]] == [0, 1, 2]
        assert set(body[0]) == {"id", "type", "payload", "created_at", "read_at"}

    def test_list_only_mine(self):
        self.make(self.user, 1)
        self.make(self.other, 2)
        assert [r["payload"]["n"] for r in self.client.get(URL).json()] == [1]

    def test_patch_marks_read_once(self):
        a = self.make(self.user, 1)
        first = self.client.patch(f"{URL}/{a.id}")
        assert first.status_code == 200 and first.json()["read_at"] is not None
        second = self.client.patch(f"{URL}/{a.id}")
        assert second.json()["read_at"] == first.json()["read_at"]

    def test_patch_other_users_alert_is_404(self):
        a = self.make(self.other, 1)
        assert self.client.patch(f"{URL}/{a.id}").status_code == 404
        a.refresh_from_db()
        assert a.read_at is None

    def test_anonymous_is_rejected(self):
        self.client.logout()
        assert self.client.get(URL).status_code == 403
        assert self.client.patch(f"{URL}/1").status_code == 403
