import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

import cluster

D0 = date(2025, 1, 1)
PRICE_SCHEMA = "market string, symbol string, date date, close double, volume long, value double"
INST_SCHEMA = "market string, symbol string, name string, sector string, is_etf boolean"


def _day(i: int) -> date:
    return D0 + timedelta(days=i)


def _index(spark, n: int, rm=lambda i: 0.0):
    """지수 n일. rm(i)는 i일의 로그수익률(0일은 쓰지 않는다)."""
    close, rows = 100.0, []
    for i in range(n):
        if i:
            close *= math.exp(rm(i))
        rows.append((_day(i), close))
    return spark.createDataFrame(rows, "date date, close double")


def _prices(spark, series: dict, volume=None, value=None):
    """series: 종목 → {날짜 번호: 종가}. volume·value: 종목 → {날짜 번호: 값}, 없으면 100·1e6."""
    rows = []
    for sym, closes in series.items():
        for i, c in closes.items():
            vol = (volume or {}).get(sym, {}).get(i, 100)
            val = (value or {}).get(sym, {}).get(i, 1e6)
            rows.append(("kr", sym, _day(i), float(c), vol, float(val)))
    return spark.createDataFrame(rows, PRICE_SCHEMA)


def _inst(spark, *symbols, etf=()):
    return spark.createDataFrame([("kr", s, s, None, s in etf) for s in symbols], INST_SCHEMA)


WINDOW_DATES = [_day(i) for i in range(cluster.WINDOW + 1)]


def _by_symbol(df, col):
    out = {}
    for r in df.orderBy("symbol", "date").collect():
        out.setdefault(r.symbol, []).append(r[col])
    return out


def test_window_ends_at_index_last_day(spark):
    # 지수가 as_of보다 하루 짧으면(ECOS가 하루 늦은 날) 지수 마지막 날까지 253개
    d = cluster.window_dates(_index(spark, 300), _day(300).isoformat())
    assert len(d) == cluster.WINDOW + 1 and d[-1] == _day(299) and d == sorted(d)


def test_window_too_short_raises(spark):
    with pytest.raises(ValueError):
        cluster.window_dates(_index(spark, 100), _day(99).isoformat())


def test_index_close_by_market(spark):
    macro = spark.createDataFrame([("kospi", _day(0), 2500.0), ("kosdaq", _day(0), 800.0)],
                                  "series string, date date, value double")
    prices = _prices(spark, {"SPY": {0: 500, 1: 501}, "AAPL": {0: 200}}, volume={"SPY": {1: 0}})
    assert [r.close for r in cluster.index_close(macro, prices, "kr").collect()] == [2500.0]
    # 미국은 SPY의 거래량 있는 날만(장 전 자리표시 행을 거른다)
    assert [r.close for r in cluster.index_close(None, prices, "us").collect()] == [500.0]


def test_returns_are_log_and_etf_excluded(spark):
    closes = {i: 100 for i in range(252)} | {252: 110}
    r = _by_symbol(cluster.stock_returns(_prices(spark, {"A": closes, "E": closes}), _inst(spark, "A", "E", etf={"E"}),
                                         WINDOW_DATES), "r")
    assert len(r["A"]) == 252 and r["A"][-1] == pytest.approx(math.log(1.1)) and "E" not in r


def test_gap_return_dropped(spark):
    # 100일에 거래가 없으면 100일(99→100)과 101일(100→101) 수익률이 모두 없다
    closes = {i: 100 for i in range(253)}
    r = _by_symbol(cluster.stock_returns(_prices(spark, {"A": closes}, volume={"A": {100: 0}}), _inst(spark, "A"),
                                         WINDOW_DATES), "r")
    assert len(r["A"]) == 250


def test_eligibility_needs_200_returns(spark):
    # 끝 200일 일봉 → 수익률 199개, 끝 201일 → 200개
    p = _prices(spark, {"B199": {i: 100 for i in range(53, 253)}, "B200": {i: 100 for i in range(52, 253)}})
    r = _by_symbol(cluster.stock_returns(p, _inst(spark, "B199", "B200"), WINDOW_DATES), "r")
    assert set(r) == {"B200"}


def test_residual_removes_index(spark):
    rm = lambda i: 0.01 * math.sin(0.7 * i)  # noqa: E731
    closes, c = {0: 100.0}, 100.0
    for i in range(1, 253):
        c *= math.exp(0.001 + 2 * rm(i))
        closes[i] = c
    ret = cluster.stock_returns(_prices(spark, {"A": closes}), _inst(spark, "A"), WINDOW_DATES)
    res = _by_symbol(cluster.residuals(ret, _index(spark, 253, rm), WINDOW_DATES), "resid")
    assert len(res["A"]) == 252 and max(abs(x) for x in res["A"]) < 1e-12


def test_avg_value_skips_zero_volume(spark):
    p = _prices(spark, {"A": {0: 1, 1: 1, 2: 1}}, volume={"A": {1: 0}}, value={"A": {0: 100, 1: 999, 2: 300}})
    v = {r.symbol: r.value_avg for r in cluster.avg_value(p, [_day(0), _day(1), _day(2)]).collect()}
    assert v["A"] == pytest.approx(200.0)


def _orthonormal(k: int, t: int = cluster.WINDOW, seed: int = 0):
    # 평균 0이고 서로 직교하는 k줄: 표본 상관을 정확히 원하는 값으로 만들 수 있다
    x = np.random.default_rng(seed).standard_normal((t, k))
    q, _ = np.linalg.qr(x - x.mean(axis=0))
    return q.T


def test_insignificant_corr_is_zero():
    # n=252면 5% 임계 상관이 약 0.124다. 0.10은 0으로, 0.20은 그대로 남는다
    a, b, c = _orthonormal(3)
    x10 = 0.10 * a + math.sqrt(1 - 0.10**2) * b
    x20 = 0.20 * a + math.sqrt(1 - 0.20**2) * c
    rho = cluster.partial_corr(np.vstack([a, x10, x20]))
    assert rho[0, 1] == 0.0 and rho[0, 2] == pytest.approx(0.20) and np.allclose(np.diag(rho), 1)


def test_zero_variance_row_has_no_nan():
    (a,) = _orthonormal(1)
    assert not np.isnan(cluster.partial_corr(np.vstack([a, np.zeros(cluster.WINDOW)]))).any()


def test_two_blocks_cluster_apart():
    rng = np.random.default_rng(1)
    f1, f2 = rng.standard_normal((2, cluster.WINDOW))
    m = np.vstack([f + 0.3 * rng.standard_normal(cluster.WINDOW) for f in [f1] * 4 + [f2] * 4])
    lab = cluster.cluster_labels(m, 2)
    assert len(set(lab[:4])) == 1 and len(set(lab[4:])) == 1 and lab[0] != lab[4]


def test_cohesion_separates_tight_block_from_unrelated():
    # 명세서 3.5: 군집 안 평균 잔차 상관. 촘촘한 묶음은 기준을 넘고, 서로 무관한 종목을 모은 군집과 한 종목 군집은 못 넘는다
    rng = np.random.default_rng(3)
    f = rng.standard_normal(cluster.WINDOW)
    tight = [f + 0.3 * rng.standard_normal(cluster.WINDOW) for _ in range(4)]
    m = np.vstack(tight + list(rng.standard_normal((6, cluster.WINDOW))) + [np.zeros(cluster.WINDOW)])
    coh = cluster.cohesion(m, np.array([1] * 4 + [2] * 6 + [3]))
    assert coh[1] > 0.8 and abs(coh[2]) < cluster.MIN_COHESION
    assert not coh[3] >= cluster.MIN_COHESION


def test_assign_drops_low_cohesion_without_taking_numbers():
    # 기준 미만 군집(라벨 1)의 종목은 빠지고 번호도 차지하지 않아, 남은 군집이 가장 작은 번호 1을 받는다
    numbers, ari, n_common = cluster.assign(["A", "B", "C", "D"], np.array([2, 2, 1, 1]), {1: 0.05, 2: 0.5}, {})
    assert numbers == {"A": 1, "B": 1} and ari is None and n_common == 0


def test_assign_inherits_and_compares_kept_only():
    # E·F는 직전 군집에 있었지만 이번에 기준 미만 군집(라벨 3)이라 번호도, 일치도 비교에도 들지 않는다
    prev = {"A": 7, "B": 7, "C": 3, "D": 3, "E": 5, "F": 5}
    numbers, ari, n_common = cluster.assign(list("ABCDEF"), np.array([1, 1, 2, 2, 3, 3]), {1: 0.3, 2: 0.3, 3: 0.05}, prev)
    assert numbers == {"A": 7, "B": 7, "C": 3, "D": 3} and ari == pytest.approx(1.0) and n_common == 4


def test_assign_ari_needs_two_common():
    # 공통 종목이 하나면 ARI의 분모가 0/0이라 비교하지 않는다
    _, ari, n_common = cluster.assign(["A", "B"], np.array([1, 1]), {1: 0.3}, {"A": 4})
    assert ari is None and n_common == 1


def test_assign_raises_when_nothing_left():
    # 모두 빠진 채 성공하면 적재가 그날 행을 지우고 Django가 지난달 군집을 최신으로 읽는다
    with pytest.raises(RuntimeError):
        cluster.assign(["A", "B"], np.array([1, 2]), {1: float("nan"), 2: 0.01}, {})
    with pytest.raises(RuntimeError):
        cluster.assign([], np.array([], dtype=int), {}, {})


def test_k_capped_by_n():
    m3 = np.random.default_rng(2).standard_normal((3, cluster.WINDOW))
    assert sorted(cluster.cluster_labels(m3, 25)) == [1, 2, 3]


def test_inherit_ids_follows_overlap():
    prev = {"A": 7, "B": 7, "C": 3, "D": 3}
    new = {"A": 1, "B": 1, "C": 2, "D": 2, "E": 3}
    assert cluster.inherit_ids(new, prev) == {1: 7, 2: 3, 3: 1}


def test_inherit_ids_unique():
    # 새 두 군집이 모두 직전 7번과 가장 많이 겹쳐도 7번은 한 번만 간다
    assert cluster.inherit_ids({"A": 1, "B": 1, "C": 2}, {"A": 7, "B": 7, "C": 7}) == {1: 7, 2: 1}


def test_inherit_ids_without_prev():
    assert cluster.inherit_ids({"A": 2, "B": 1}, {}) == {1: 1, 2: 2}


def test_adjusted_rand_known_values():
    assert cluster.adjusted_rand([0, 0, 1, 1], [1, 1, 0, 0]) == pytest.approx(1.0)
    # scikit-learn 문서의 예: 4/7
    assert cluster.adjusted_rand([0, 0, 1, 1], [0, 0, 1, 2]) == pytest.approx(4 / 7)
    assert cluster.adjusted_rand([0, 0, 0], [5, 5, 5]) == 1.0


def _members(rows):
    return pd.DataFrame(rows, columns=["number", "symbol", "name", "sector", "value_avg"])


def test_name_uses_top_sector_and_top3_value():
    names = cluster.name_clusters(_members([
        (1, "005930", "삼성전자", "반도체", 900.0), (1, "000660", "SK하이닉스", "반도체", 800.0),
        (1, "042700", "한미반도체", "반도체", 300.0), (1, "009150", "삼성전기", "전자부품", 100.0),
        (2, "035420", "NAVER", "인터넷", 50.0),
    ]))
    assert names == {1: "반도체 · 삼성전자, SK하이닉스, 한미반도체", 2: "인터넷 · NAVER"}


def test_name_without_sector():
    # 업종이 모두 비면 종목 이름만, 이름이 없으면 종목 코드
    names = cluster.name_clusters(_members([(1, "A", "A사", None, 2.0), (1, "B", None, None, 1.0)]))
    assert names[1] == "A사, B"


def test_name_truncated_to_100():
    names = cluster.name_clusters(_members([(1, s, s * 60, "업종", 1.0) for s in "ABC"]))
    assert len(names[1]) == cluster.NAME_MAX


def test_tight_blocks_stay_apart_among_unrelated_stocks():
    # 명세서 3.5의 4번: 유의하지 않은 상관을 0으로 두면 무관한 종목끼리 거리가 모두 같아진다.
    # 평균 연결은 이들을 묶음에 이어 붙이다 서로 다른 묶음을 합쳤다(실데이터에선 국내 95%가 한 군집). Ward는 묶음을 지킨다
    rng = np.random.default_rng(5)
    f = rng.standard_normal((3, cluster.WINDOW))
    blocks = [f[i] + 0.5 * rng.standard_normal(cluster.WINDOW) for i in range(3) for _ in range(4)]
    lab = cluster.cluster_labels(np.vstack(blocks + list(rng.standard_normal((30, cluster.WINDOW)))), 4)
    groups = [set(lab[i:i + 4]) for i in (0, 4, 8)]
    assert all(len(g) == 1 for g in groups) and len(set.union(*groups)) == 3
