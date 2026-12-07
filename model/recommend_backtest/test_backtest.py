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


def test_branch_weights_match_service():
    # backend/market/recommend.py branch_weights와 같은 세 기준점
    assert bt.branch_weights(0) == {"trend": 1.0, "momentum": 0.5, "earnings": 2.0}
    assert bt.branch_weights(50) == {"trend": 1.0, "momentum": 1.0, "earnings": 1.0}
    assert bt.branch_weights(100) == {"trend": 0.5, "momentum": 1.0, "earnings": 2.0}
    assert bt.branch_weights(None) == {"trend": 1.0, "momentum": 1.0, "earnings": 1.0}


def _branch_samples():
    return pd.DataFrame({"market": "kr", "method": "iqr", "as_of": "2020-01-31", "symbol": ["A", "B", "C"],
                         "total": [67.5, 60.0, None], "s_trend": [80.0, 80.0, None], "s_momentum": [40.0, 40.0, 40.0],
                         "s_earnings": [60.0, None, 60.0], "s_value": [70.0, 70.0, 70.0], "value60": 1.0,
                         "fwd_ret60": 0.0, "fwd_mdd60": 0.0})


def test_weighted_uses_month_end_score_5d():
    sent = pd.DataFrame({"market": "kr", "date": ["2020-01-30", "2020-02-03"], "score_5d": [0.0, 100.0]})
    out = bt.weighted(_branch_samples(), sent)
    # 기준일 이하 가장 최근 F=0: 추세 1, 모멘텀 0.5, 실적 2, 가치 1
    assert out["total"].iloc[0] == pytest.approx((80 + 0.5 * 40 + 2 * 60 + 70) / 4.5)
    # 실적이 비면 그 자리 50에 비중 1(명세서 3.9)
    assert out["total"].iloc[1] == pytest.approx((80 + 0.5 * 40 + 50 + 70) / 3.5)
    # 가격 갈래가 빠진 종목은 순위에 넣지 않는다
    assert pd.isna(out["total"].iloc[2])
    assert (out["method"] == "iqr+w").all()


def test_weighted_stale_sentiment_is_equal():
    sent = pd.DataFrame({"market": "kr", "date": ["2020-01-10"], "score_5d": [0.0]})
    out = bt.weighted(_branch_samples(), sent)
    assert out["total"].tolist()[:2] == [67.5, 60.0]


def test_weighted_us_has_no_value_branch():
    s = _branch_samples().assign(market="us", s_value=None)
    sent = pd.DataFrame({"market": "us", "date": ["2020-01-31"], "score_5d": [0.0]})
    assert bt.weighted(s, sent)["total"].iloc[0] == pytest.approx((80 + 0.5 * 40 + 2 * 60) / 3.5)


def test_weighted_keeps_rows_with_duplicate_index():
    # 표본 파일 여럿을 이어 붙이면 인덱스가 겹친다. 총점이 다른 행에 붙으면 안 된다
    a = _branch_samples()
    b = _branch_samples().assign(as_of="2020-02-28", symbol=["D", "E", "F"], s_trend=[10.0, 20.0, None])
    sent = pd.DataFrame({"market": "kr", "date": ["2020-01-31", "2020-02-28"], "score_5d": [0.0, 0.0]})
    both = bt.weighted(pd.concat([b, a]), sent)
    one = pd.concat([bt.weighted(b, sent), bt.weighted(a, sent)])
    assert both["symbol"].tolist() == one["symbol"].tolist()
    assert both["total"].tolist() == pytest.approx(one["total"].tolist(), nan_ok=True)
