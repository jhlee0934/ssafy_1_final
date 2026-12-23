import pandas as pd
from django.test import SimpleTestCase

from risk.performance import valuation
from simulation.dca import buy_days, dca_history

KEY = "kr:005930"
DAYS = pd.bdate_range("2026-01-01", "2026-04-30")


def closes(values=None, index=DAYS):
    return pd.Series(values if values is not None else [1000.0] * len(index), index=index)


class DcaTests(SimpleTestCase):
    def test_buy_days_first_trading_day_each_month(self):
        got = buy_days(closes(), pd.Timestamp("2026-01-01"))
        assert list(got.strftime("%Y-%m-%d")) == ["2026-01-01", "2026-02-02", "2026-03-02", "2026-04-01"]

    def test_starts_at_first_listed_month(self):
        late = closes(index=pd.bdate_range("2026-03-10", "2026-04-30"))
        got = buy_days(late, pd.Timestamp("2026-01-01"))
        assert list(got.strftime("%Y-%m-%d")) == ["2026-03-10", "2026-04-01"]

    def test_buy_days_skip_zero_price(self):
        s = closes()
        s[pd.Timestamp("2026-02-02")] = 0.0
        assert pd.Timestamp("2026-02-03") in buy_days(s, pd.Timestamp("2026-01-01"))

    def test_share_mode_adds_one_each_month(self):
        h = dca_history(closes(), pd.Timestamp("2026-01-01"), "share", KEY)
        assert [q[KEY] for _, q in h] == [1, 2, 3, 4]
        assert all(q["cash:KRW"] == 0 for _, q in h)

    def test_amount_mode_integer_shares_and_carry(self):
        # 2,500원씩, 1,000원짜리: 2주 + 500 → 3주(500+2500=3000) + 0 → ...
        h = dca_history(closes(), pd.Timestamp("2026-01-01"), "amount", KEY, amount_krw=2500)
        assert [(q[KEY], q["cash:KRW"]) for _, q in h] == [(2, 500), (5, 0), (7, 500), (10, 0)]

    def test_amount_below_price_carries_cash(self):
        h = dca_history(closes([3000.0] * len(DAYS)), pd.Timestamp("2026-01-01"), "amount", KEY, amount_krw=1000)
        assert [(q[KEY], q["cash:KRW"]) for _, q in h] == [(0, 1000), (0, 2000), (1, 0), (1, 1000)]
        prices = pd.DataFrame({KEY: [3000.0] * len(DAYS), "cash:KRW": 1.0}, index=DAYS)
        v = valuation(h, prices)
        assert v.flows[h[0][0]] == 1000 and v.index.notna().all()

    def test_flows_equal_paid_amount(self):
        h = dca_history(closes(), pd.Timestamp("2026-01-01"), "amount", KEY, amount_krw=2500)
        prices = pd.DataFrame({KEY: 1000.0, "cash:KRW": 1.0}, index=DAYS)
        v = valuation(h, prices)
        assert v.flows[v.flows != 0].tolist() == [2500.0] * 4
