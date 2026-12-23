"""요청마다 쓸 기준 비율(설계 2026-12-08 4.1)."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from risk.base import base_allocation
from risk.profiles import TEMPLATES


class BaseAllocationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789",
                                                         risk_profile="neutral", stock_pct=60, bond_pct=25, cash_pct=15)

    def test_template_for_anonymous(self):
        assert base_allocation(AnonymousUser(), "stable") == TEMPLATES["stable"]

    def test_saved_ratio_when_profile_matches(self):
        assert base_allocation(self.user, "neutral") == {"stock": .60, "bond": .25, "cash": .15}

    def test_template_when_previewing_other_profile(self):
        assert base_allocation(self.user, "aggressive") == TEMPLATES["aggressive"]

    def test_template_without_saved_ratio(self):
        self.user.stock_pct = self.user.bond_pct = self.user.cash_pct = None
        assert base_allocation(self.user, "neutral") == TEMPLATES["neutral"]
