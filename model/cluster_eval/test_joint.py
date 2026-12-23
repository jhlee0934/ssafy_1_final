import numpy as np
import pytest

import joint

W = 120


def panel():
    rng = np.random.default_rng(0)
    n = 6
    close = np.exp(np.cumsum(rng.normal(0, 0.03, (W, n)), axis=0))
    value = np.tile(np.arange(1.0, n + 1), (W, 1))
    value[: W - 105] = 1000.0  # 창 밖 주는 평균에 들어가지 않아야 한다
    close[: W - 30, 2] = np.nan  # 창 안에 29주뿐 → 빠진다
    return {
        "weeks": np.arange(W).astype("datetime64[W]").astype("datetime64[D]"),
        "symbol": np.array(["A", "B", "C", "X", "Y", "Z"]), "market": np.array(["kr", "kr", "kr", "us", "us", "us"]),
        "name": np.array(["a", "b", "c", "x", "y", "z"]), "sector": np.array(["반도체", "", "금융", "IT", "IT", ""]),
        "code3": np.array(["264", "", "641", "367", "367", "367"]), "adr": np.array([False, False, False, False, True, False]),
        "close": close, "value": value, "points": np.array([W - 10, W - 1]),
        "cap": np.array([[1e12, 2e12, 3e12, np.nan, np.nan, np.nan]] * 2),
        "cap_us_real": np.array([np.nan, np.nan, np.nan, 5e9, 6e9, 7e9]), "fx": np.array([1300.0, 1400.0]),
    }


def test_universe_at_excludes_adr():
    _, u = joint.universe_at(panel(), -1)
    assert "Y" not in set(u.symbol) and list(u.market) == ["kr", "kr", "us", "us"]


def test_universe_at_us_cap_proxy_is_window_mean_value():
    _, u = joint.universe_at(panel(), -1)
    caps = dict(zip(u.symbol, u.cap_krw))
    # 설계 5.7: 미국 과거 시가총액 대신 창(105주) 평균 거래대금. 원화 환산은 그 시점 환율
    assert caps["X"] == pytest.approx(4.0 * 1400.0) and caps["A"] == 1e12
    _, real = joint.universe_at(panel(), -1, "real")
    assert dict(zip(real.symbol, real.cap_krw))["Z"] == pytest.approx(7e9 * 1400.0)
    with pytest.raises(ValueError):
        joint.universe_at(panel(), 0, "real")


def test_universe_at_uses_105_weeks_ending_at_point():
    E, u = joint.universe_at(panel(), -1)
    assert E.shape == (4, 104) and "C" not in set(u.symbol)
    assert u.sector[1] is None and u.code3[1] is None and u.name[0] == "a"
    E0, u0 = joint.universe_at(panel(), 0)
    # 앞 시점은 C의 종가가 더 적다(19주). 창이 그 시점에서 끝난다
    assert E0.shape == (4, 104) and "C" not in set(u0.symbol)


def members(rows):
    import pandas as pd
    return pd.DataFrame(rows, columns=["market", "symbol", "cluster_id", "parent_id", "role"])


def test_market_ari_splits_joint_ids():
    # 설계 5.7: 합동 군집을 시장별 종목으로 잘라 ARI를 잰다. 핵심 소속만 센다
    prev = members([("kr", "A", "g-1", "gp-1", "core"), ("kr", "B", "g-1", "gp-1", "hub"), ("kr", "C", "g-2", "gp-1", "core"),
                    ("kr", "D", "g-2", "gp-1", "core"), ("us", "X", "g-1", "gp-1", "core"), ("us", "Y", "g-2", "gp-1", "core")])
    cur = members([("kr", "A", "g-5", "gp-1", "core"), ("kr", "B", "g-5", "gp-1", "core"), ("kr", "C", "g-6", "gp-1", "core"),
                   ("kr", "D", "g-6", "gp-1", "weak"), ("us", "X", "g-5", "gp-1", "core"), ("us", "Y", "g-5", "gp-1", "core")])
    assert joint.market_ari(prev, cur, "kr") == 1.0  # D는 약한 소속이라 빠지고, 이름이 달라도 나뉨이 같다
    assert joint.market_ari(prev, cur, "us") == 0.0
    assert joint.market_ari(prev, cur, "kr", "parent_id") == 1.0
    assert joint.market_ari(prev.iloc[:1], cur, "kr") is None


def test_top100_share():
    from cluster_tree import Universe

    u = Universe(symbol=np.array(["A", "B", "C", "X"]), market=np.array(["kr", "kr", "kr", "us"]),
                 name=np.array([None] * 4, dtype=object), sector=np.array([None] * 4, dtype=object),
                 code3=np.array([None] * 4, dtype=object), cap_krw=np.array([3.0, 2.0, 1.0, np.nan]))
    m = members([("kr", "A", "g-1", "gp-1", "core"), ("kr", "C", "g-1", "gp-1", "weak")])
    assert joint.top100_share(m, u, "kr", top=2) == 0.5  # 상위 2(A, B) 중 A만 군집에 든다(약한 소속도 센다)
    assert joint.top100_share(m, u, "us", top=2) == 0.0


def test_month_of_point():
    # 매월 첫 거래일 이하 마지막 금요일 → 그 첫 거래일의 달
    assert joint.month_of(np.datetime64("2026-11-27")) == "2026-12"
    assert joint.month_of(np.datetime64("2026-05-01")) == "2026-05"
