from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from market.models import Instrument
from portfolio.models import Holding, Portfolio, PortfolioSnapshot


class ModelTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.portfolio = Portfolio.objects.create(user=self.user)
        self.inst = Instrument.objects.create(market="kr", symbol="005930", currency="KRW")

    def test_user_delete_cascades(self):
        Holding.objects.create(portfolio=self.portfolio, instrument=self.inst, quantity=10)
        PortfolioSnapshot.objects.create(portfolio=self.portfolio, items=[])
        self.user.delete()
        assert Portfolio.objects.count() == Holding.objects.count() == PortfolioSnapshot.objects.count() == 0

    def test_holding_needs_exactly_one_of_instrument_or_cash(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Holding.objects.create(portfolio=self.portfolio, quantity=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Holding.objects.create(portfolio=self.portfolio, instrument=self.inst, cash_currency="KRW", quantity=1)

    def test_same_cash_twice_is_rejected(self):
        Holding.objects.create(portfolio=self.portfolio, cash_currency="KRW", quantity=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Holding.objects.create(portfolio=self.portfolio, cash_currency="KRW", quantity=2)

    def test_same_instrument_twice_is_rejected(self):
        Holding.objects.create(portfolio=self.portfolio, instrument=self.inst, quantity=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Holding.objects.create(portfolio=self.portfolio, instrument=self.inst, quantity=2)
