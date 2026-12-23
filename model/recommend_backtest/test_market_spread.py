import pandas as pd
import pytest

import market_spread as ms


def test_spread_reports_market_gap():
    kr = pd.DataFrame({"market": "kr", "as_of": "2020-01-31", "total": [float(i) for i in range(101)]})
    us = pd.DataFrame({"market": "us", "as_of": "2020-01-31", "total": [float(i) / 2 for i in range(101)]})
    out = ms.spread(pd.concat([kr, us])).set_index("as_of").loc["2020-01-31"]
    assert out["p90_kr"] == pytest.approx(90.0) and out["p90_us"] == pytest.approx(45.0)
    assert out["p95_kr"] == pytest.approx(95.0)
    assert out["gap_p90"] == pytest.approx(45.0)
    assert out["std_ratio"] == pytest.approx(2.0)


def test_verdict_flags_large_gap():
    s = pd.DataFrame({"gap_p90": [4.0, -4.0], "std_ratio": [1.0, 1.0]})
    assert ms.verdict(s)["large"]
    assert not ms.verdict(s.assign(gap_p90=[1.0, -2.0]))["large"]
    assert ms.verdict(s.assign(gap_p90=0.0, std_ratio=[1.4, 1.3]))["large"]


def test_liquid_keeps_top_half_per_market_day_with_duplicate_index():
    kr = pd.DataFrame({"market": "kr", "as_of": "2020-01-31", "symbol": list("abcd"), "value60": [1.0, 2.0, 3.0, 4.0]})
    us = pd.DataFrame({"market": "us", "as_of": "2020-01-31", "symbol": list("efgh"), "value60": [4.0, 3.0, 2.0, 1.0]})
    got = ms.liquid(pd.concat([kr, us]))
    assert sorted(got["symbol"]) == ["c", "d", "e", "f"]
