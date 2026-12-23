import numpy as np
import pandas as pd
from django.test import SimpleTestCase

from risk.performance import asset_key, benchmark_line, compare, drawdown_periods, stats, valuation

D = list(pd.bdate_range("2026-03-02", periods=5))
D1, D2 = D[0], D[1]


def prices(cols: dict) -> pd.DataFrame:
    n = len(next(iter(cols.values())))
    return pd.DataFrame(cols, index=D[:n], dtype=float)


def series(values) -> pd.Series:
    return pd.Series(values, index=D[:len(values)], dtype=float)


class AssetKeyTests(SimpleTestCase):
    def test_keys(self):
        assert asset_key({"market": "kr", "symbol": "005930"}) == "kr:005930"
        assert asset_key({"cash_currency": "USD", "quantity": 1}) == "cash:USD"


class ValuationTests(SimpleTestCase):
    def test_twr_with_deposit(self):
        v = valuation([(D1, {"kr:A": 10}), (D2, {"kr:A": 20})], prices({"kr:A": [100, 110, 99]}))
        assert list(v.value) == [1000, 2200, 1980]
        assert list(v.flows) == [1000, 1100, 0]
        assert np.allclose(v.index, [1.0, 1.1, 0.99])

    def test_benchmark_line_adds_same_flows(self):
        v = valuation([(D1, {"kr:A": 10}), (D2, {"kr:A": 20})], prices({"kr:A": [100, 110, 99]}))
        assert list(benchmark_line(v, series([50, 55, 55]))) == [1000, 2200, 2200]

    def test_usd_cash_and_cash_only(self):
        v = valuation([(D1, {"cash:KRW": 1000, "cash:USD": 1})],
                      prices({"cash:KRW": [1, 1, 1], "cash:USD": [1400, 1500, 1500]}))
        assert list(v.value) == [2400, 2500, 2500]
        self.assertAlmostEqual(v.index.iloc[-1], 2500 / 2400)

    def test_rows_before_first_snapshot_ignored(self):
        v = valuation([(D2, {"kr:A": 1})], prices({"kr:A": [100, 110, 121]}))
        assert list(v.value.index) == D[1:3]
        assert np.allclose(v.index, [1.0, 1.1])

    def test_sold_out_then_rebought(self):
        # 전부 판 날 다음 수익률은 나눌 값이 0이라 0으로 둔다
        v = valuation([(D[0], {"kr:A": 1}), (D[1], {"cash:KRW": 0.0}), (D[2], {"kr:A": 1})],
                      prices({"kr:A": [100, 110, 120], "cash:KRW": [1, 1, 1]}))
        assert np.allclose(v.index, [1.0, 1.1, 1.1])


class DrawdownTests(SimpleTestCase):
    def test_drawdown_periods(self):
        got = drawdown_periods(series([1.0, 0.94, 0.97, 1.01, 0.9]))
        assert [(p["start"], p["end"]) for p in got] == [(D[1], D[1]), (D[4], D[4])]
        self.assertAlmostEqual(got[0]["depth"], -0.06)
        self.assertAlmostEqual(got[1]["depth"], 0.9 / 1.01 - 1)

    def test_stats(self):
        s = stats(series([1.0, 1.1, 0.99]))
        self.assertAlmostEqual(s["return"], -0.01)
        self.assertAlmostEqual(s["max_drawdown"], -0.1)
        self.assertAlmostEqual(s["volatility"], np.std(np.diff(np.log([1.0, 1.1, 0.99])), ddof=1) * np.sqrt(252))
        assert stats(series([1.0]))["volatility"] is None


class CompareTests(SimpleTestCase):
    def weekly(self, n=60, seed=0):
        idx = pd.date_range("2025-01-03", periods=n, freq="W-FRI")
        return pd.Series(np.random.default_rng(seed).normal(0, 0.02, n), index=idx)

    def daily(self, n=300, seed=0):
        idx = pd.bdate_range("2025-01-01", periods=n)
        return pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.01, n))), index=idx)

    def test_compare_self_is_one(self):
        w, d = self.weekly(), self.daily()
        got = compare(np.array([1.0]), w.to_frame(0), w, d.to_frame(0), d)
        self.assertAlmostEqual(got["beta"], 1.0)
        self.assertAlmostEqual(got["correlation"], 1.0)
        self.assertAlmostEqual(got["max_drawdown"]["portfolio"], got["max_drawdown"]["benchmark"])
        assert got["max_drawdown"]["portfolio"] < 0

    def test_common_start_and_cash(self):
        w = self.weekly()
        short = w.iloc[20:] * 0.5
        # 원화 현금 열은 수익률이 없어 전부 결측이다(risk.data.load_assets)
        frame = pd.concat([w, short, pd.Series(dtype=float)], axis=1, keys=[0, 1, 2])
        d = self.daily()
        daily = pd.concat([d, d, pd.Series(1.0, index=d.index)], axis=1, keys=[0, 1, 2])
        got = compare(np.array([0.4, 0.4, 0.2]), frame, w, daily, d)
        assert got["common_start"] == w.index[20]
        self.assertAlmostEqual(got["beta"], 0.4 + 0.4 * 0.5)
