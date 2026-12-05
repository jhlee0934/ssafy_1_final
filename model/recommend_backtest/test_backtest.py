import pandas as pd
import pytest

import backtest as bt


def test_month_ends_drop_tail():
    days = [d.date() for d in pd.bdate_range("2017-01-02", "2017-06-30")]
    got = bt.month_ends(days, "2017-01", 60)
    assert got == ["2017-01-31", "2017-02-28", "2017-03-31"]


def test_forward_return_and_drawdown():
    closes = [100.0, 90.0, 120.0] + [115.0] * 57 + [110.0, 130.0]
    days = [d.date() for d in pd.bdate_range("2020-01-01", periods=len(closes))]
    pdf = pd.DataFrame({"market": "kr", "symbol": "A", "date": days, "close": closes, "volume": 100})
    out = bt.forward(pdf, [days[0], days[-1]])
    assert len(out) == 1
    r = out.iloc[0]
    assert r.fwd_ret60 == pytest.approx(0.1)
    assert r.fwd_mdd60 == pytest.approx(0.1)


def _samples(n=10, value=1.0, ret=lambda t: t / 100, symbol="S"):
    return pd.DataFrame({"market": "kr", "method": "iqr", "as_of": "2020-01-31", "symbol": [f"{symbol}{i}" for i in range(n)],
                         "total": [float(i) for i in range(n)], "value60": value,
                         "fwd_ret60": [ret(i) for i in range(n)], "fwd_mdd60": 0.1})


def test_summarize_top20_vs_all():
    r = bt.summarize(_samples()).iloc[0]
    assert r.top_ret == pytest.approx(0.085)
    assert r.all_ret == pytest.approx(0.045)
    assert r.win_rate == pytest.approx(1.0)
    assert r.months == 1


def test_illiquid_excluded_from_population():
    base = bt.summarize(_samples())
    noisy = bt.summarize(pd.concat([_samples(), _samples(value=0.01, ret=lambda t: 10.0, symbol="X")]))
    pd.testing.assert_frame_equal(base, noisy)
