from datetime import date, datetime, timezone

import pandas as pd
from django.contrib.auth import get_user_model
from django.test import TestCase

from market.models import FxDaily, PriceDaily
from portfolio.models import Portfolio, PortfolioSnapshot
from risk.performance_data import align_history, applied_day, load_prices_krw, load_snapshots
from risk.tests.fixtures import AS_OF, make_fx, make_instrument


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


class SnapshotTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.p = Portfolio.objects.create(user=user)

    def snap(self, taken_at, items, from_proposal=False):
        s = PortfolioSnapshot.objects.create(portfolio=self.p, items=items, from_proposal=from_proposal)
        # taken_at은 auto_now_add라 만든 뒤 고친다
        PortfolioSnapshot.objects.filter(pk=s.pk).update(taken_at=taken_at)

    def test_kst_date(self):
        self.snap(utc(2026, 12, 7, 23, 30), [{"cash_currency": "KRW", "quantity": 1}])
        assert load_snapshots(self.p).dates == [date(2026, 12, 8)]

    def test_same_day_last_wins(self):
        self.snap(utc(2026, 12, 8, 1), [{"cash_currency": "KRW", "quantity": 1}], from_proposal=True)
        self.snap(utc(2026, 12, 8, 2), [{"market": "kr", "symbol": "005930", "quantity": 3}])
        s = load_snapshots(self.p)
        assert s.dates == [date(2026, 12, 8)]
        assert s.holdings == [{"kr:005930": 3}]
        assert s.from_proposal == [True]
        assert s.items[0][0]["symbol"] == "005930"

    def test_empty(self):
        assert load_snapshots(self.p).dates == []

    def test_after_last_close_goes_to_last_day(self):
        cal = pd.DatetimeIndex(pd.bdate_range("2026-12-01", "2026-12-04"))
        self.snap(utc(2026, 12, 1, 1), [{"cash_currency": "KRW", "quantity": 1}])
        self.snap(utc(2026, 12, 8, 1), [{"cash_currency": "KRW", "quantity": 2}])
        h = align_history(load_snapshots(self.p), cal)
        assert [d for d, _ in h] == [cal[0], cal[-1]]
        assert h[-1][1] == {"cash:KRW": 2}
        assert applied_day(date(2026, 12, 6), cal) == cal[-1]
        assert applied_day(date(2026, 12, 2), cal) == cal[1]


class PricesTests(TestCase):
    def test_holiday_forward_fill(self):
        kr = make_instrument("kr", "005930", weeks=4)
        make_instrument("us", "SPY", weeks=4)
        make_fx(days=40)
        hole = date(2026, 11, 12)
        kept = PriceDaily.objects.get(instrument=kr, date=date(2026, 11, 11)).close
        PriceDaily.objects.filter(instrument=kr, date=hole).delete()
        t = load_prices_krw(["kr:005930", "us:SPY"], date(2026, 11, 3), AS_OF)
        assert pd.Timestamp(hole) in t.index
        assert t.loc[pd.Timestamp(hole), "kr:005930"] == kept

    def test_halted_keeps_last_close(self):
        # 거래정지로 시작일 앞 14일보다 오래 시세가 없어도 마지막 종가로 평가해야 재개일에 가짜 수익률이 안 생긴다
        kr = make_instrument("kr", "005930", weeks=8)
        make_instrument("kr", "069500", weeks=8, is_etf=True)
        make_fx(days=60)
        last = PriceDaily.objects.filter(instrument=kr, date__lte=date(2026, 10, 9)).order_by("-date").first()
        PriceDaily.objects.filter(instrument=kr, date__gt=last.date, date__lt=date(2026, 11, 16)).delete()
        t = load_prices_krw(["kr:005930", "kr:069500"], date(2026, 11, 2), AS_OF)
        assert t.loc[pd.Timestamp(2026, 11, 13), "kr:005930"] == last.close

    def test_us_price_in_krw(self):
        make_instrument("us", "SPY", weeks=4)
        make_fx(days=40)
        t = load_prices_krw(["us:SPY", "cash:USD", "cash:KRW"], date(2026, 11, 3), AS_OF)
        d = pd.Timestamp(AS_OF)
        fx = FxDaily.objects.get(date=AS_OF).usdkrw
        close = PriceDaily.objects.get(instrument__symbol="SPY", date=AS_OF).close
        self.assertAlmostEqual(t.loc[d, "us:SPY"], close * fx)
        self.assertAlmostEqual(t.loc[d, "cash:USD"], fx)
        assert t.loc[d, "cash:KRW"] == 1.0
        assert t.index.min() >= pd.Timestamp(2026, 11, 3) and t.index.max() == d
