from datetime import date

import numpy as np
import pandas as pd
import pytest

import recommend_score as rs


def _daily(closes, volumes=None, start="2025-01-01", symbol="A", market="kr"):
    days = pd.bdate_range(start, periods=len(closes))
    volumes = [100] * len(closes) if volumes is None else volumes
    return pd.DataFrame({
        "market": market, "symbol": symbol, "date": [d.date() for d in days],
        "close": [float(c) for c in closes], "volume": volumes, "value": [float(c) * v for c, v in zip(closes, volumes)],
    })


def _last(pdf):
    out = rs.price_signals(pdf, [pdf.date.iloc[-1]])
    assert len(out) == 1
    return out.iloc[0]


def test_gap_and_slope_on_linear_prices():
    closes = [100 + i for i in range(300)]
    r = _last(_daily(closes))
    assert r.gap20 == pytest.approx(closes[-1] / np.mean(closes[-20:]) - 1)
    assert r.gap60 == pytest.approx(closes[-1] / np.mean(closes[-60:]) - 1)
    assert r.slope60 > 0
    assert not r.ema


def test_volume_surge_switches_to_ema():
    closes = [100 + i + (i % 7) for i in range(300)]
    pdf = _daily(closes, [100] * 280 + [300] * 20)
    r = _last(pdf)
    assert r.ema
    ewm20 = pd.Series(closes, dtype=float).ewm(span=20, adjust=False).mean().iloc[-1]
    assert r.gap20 == pytest.approx(closes[-1] / ewm20 - 1)
    assert r.gap20 != pytest.approx(closes[-1] / np.mean(closes[-20:]) - 1)


def test_momentum_12_1():
    closes = [100.0] * 253
    closes[-22] = 120.0
    assert _last(_daily(closes)).momentum == pytest.approx(0.2)


def test_short_history_has_no_momentum():
    r = _last(_daily([100 + i for i in range(200)]))
    assert np.isnan(r.momentum)
    assert not np.isnan(r.gap60)


def test_breakout_and_breakdown():
    up = _last(_daily([300 - i for i in range(250)] + [400] * 3))
    assert up.breakout and not up.breakdown
    down = _last(_daily([100 + i for i in range(250)] + [10] * 3))
    assert down.breakdown and not down.breakout


def test_aligned():
    assert _last(_daily([100 + i for i in range(300)])).aligned
    assert not _last(_daily([400 - i for i in range(300)])).aligned


def test_zero_volume_rows_skipped():
    closes = [100 + i for i in range(300)]
    volumes = [100] * 300
    for i in range(269, 299):
        closes[i] = closes[268]
        volumes[i] = 0
    r = _last(_daily(closes, volumes))
    traded = closes[:269] + closes[299:]
    assert r.n_days == 270
    assert r.gap20 == pytest.approx(traded[-1] / np.mean(traded[-20:]) - 1)


def test_only_requested_dates():
    pdf = _daily([100 + i for i in range(100)])
    d1, d2 = pdf.date.iloc[50], pdf.date.iloc[99]
    saturday = date(2025, 1, 4)
    out = rs.price_signals(pdf, [d1, saturday, d2])
    assert sorted(out.as_of) == [d1, d2]
    assert list(out.columns) == rs.PRICE_OUT


def test_lookback_cut_matches_full_history():
    # 일일 배치는 PRICE_LOOKBACK_DAYS만 읽는다. 전체 이력으로 계산한 백테스트와 값이 같아야 한다(EMA 경로 포함)
    closes = [100 + 0.1 * i + (i % 7) for i in range(600)]
    pdf = _daily(closes, [100] * 580 + [300] * 20)
    last = pdf.date.iloc[-1]
    cut = pdf[pdf.date > last - pd.Timedelta(days=rs.PRICE_LOOKBACK_DAYS)]
    full, short = _last(pdf), _last(cut)
    assert full.ema and short.ema
    for c in ["gap20", "gap60", "slope60", "momentum"]:
        assert short[c] == pytest.approx(full[c], abs=1e-6), c


def test_price_values_spark_wrapper(spark):
    pdf = pd.concat([_daily([100 + i for i in range(80)], symbol="A"), _daily([200 - i for i in range(80)], symbol="B")])
    as_of = pdf.date.iloc[79].isoformat()
    out = rs.price_values(spark.createDataFrame(pdf), [as_of]).toPandas()
    assert list(out.columns) == rs.PRICE_OUT
    assert sorted(out.symbol) == ["A", "B"]
    assert all(d == date.fromisoformat(as_of) for d in out.as_of)


FIN_SCHEMA = "market string, symbol string, period_end date, revenue double, op_income double"


def _fin(spark, ops, revs=None, start="2023-03-31", skip=()):
    """분기 영업이익 ops(오래된 순). skip에 든 위치의 분기는 행을 빼 분기 누락을 만든다."""
    ends = pd.date_range(start, periods=len(ops), freq="QE")
    revs = [100.0] * len(ops) if revs is None else revs
    rows = [("kr", "A", e.date(), float(r), float(o)) for i, (e, o, r) in enumerate(zip(ends, ops, revs)) if i not in skip]
    return spark.createDataFrame(rows, FIN_SCHEMA)


def _earn(spark, fin, d, lag=0):
    out = rs.earnings_values(rs.ttm(fin), [d], lag).collect()
    return out[0] if out else None


def test_growth_and_margin(spark):
    r = _earn(spark, _fin(spark, [5] * 8 + [10] * 4), "2026-01-15")
    assert r.growth == pytest.approx((40 - 20) / 400)
    assert r.margin == pytest.approx(0.1)
    assert r.as_of == date(2026, 1, 15)


def test_prior_loss_still_counts(spark):
    r = _earn(spark, _fin(spark, [5] * 4 + [-5] * 4 + [10] * 4), "2026-01-15")
    assert r.growth == pytest.approx((40 + 20) / 400)


def test_nonpositive_revenue_is_null(spark):
    r = _earn(spark, _fin(spark, [5] * 12, revs=[100.0] * 8 + [0.0] * 4), "2026-01-15")
    assert r.growth is None and r.margin is None


def test_gap_in_quarters_is_not_ttm(spark):
    r = _earn(spark, _fin(spark, [5] * 12, skip={10}), "2026-01-15")
    assert r.growth is None and r.margin is None


def test_lag_hides_unfiled_quarter(spark):
    fin = _fin(spark, [5] * 8 + [10] * 4)
    late = _earn(spark, fin, "2026-02-15", lag=rs.BACKTEST_LAG_DAYS)
    assert late.growth == pytest.approx((35 - 20) / 400) and late.margin == pytest.approx(35 / 400)
    now = _earn(spark, fin, "2026-02-15", lag=0)
    assert now.growth == pytest.approx((40 - 20) / 400)


def test_stale_financials_dropped(spark):
    # 마지막 분기 2024-06-30은 2026-01-31보다 19개월 앞선다
    assert _earn(spark, _fin(spark, [5] * 6), "2026-01-31") is None


def test_median_scores_50():
    assert rs.robust_score(pd.Series([1.0, 2, 3, 4, 5]))[2] == pytest.approx(50)


def test_outlier_clipped():
    from scipy.stats import norm

    x = pd.Series([1.0, 2, 3, 4, 1000])
    q1, med, q3 = x.quantile([0.25, 0.5, 0.75])
    iqr = q3 - q1
    got = rs.robust_score(x)
    assert got[4] == pytest.approx(norm.cdf((q3 + 1.5 * iqr - med) / iqr) * 100)
    assert rs.robust_score(pd.Series([1.0, 2, 3, 4, 2000]))[4] == pytest.approx(got[4])


def test_iqr_zero_falls_back_to_rank():
    got = rs.robust_score(pd.Series([0.0, 0, 0, 0, 0, 1]))
    assert got[5] == pytest.approx(100)
    assert got[:5].nunique() == 1 and got[0] < 100


def test_nan_kept():
    got = rs.robust_score(pd.Series([1.0, np.nan, 3, 4, 5]))
    assert np.isnan(got[1])
    assert got.dropna().tolist() == pytest.approx(rs.robust_score(pd.Series([1.0, 3, 4, 5])).tolist())


def test_rank_method():
    assert rs.robust_score(pd.Series([10.0, 20, 30]), "rank").tolist() == pytest.approx([0, 50, 100])


END = "2026-06-30"
INST_SCHEMA = "market string, symbol string, is_etf boolean"


def _ending(closes, symbol, volumes=None):
    days = pd.bdate_range(end=END, periods=len(closes))
    volumes = [100] * len(closes) if volumes is None else volumes
    return pd.DataFrame({"market": "kr", "symbol": symbol, "date": [d.date() for d in days],
                         "close": [float(c) for c in closes], "volume": volumes,
                         "value": [float(c) * v for c, v in zip(closes, volumes)]})


def _universe(spark):
    series = [_ending([100 + k * i + (i % 5) for i in range(300)], f"S{n}") for n, k in enumerate([-0.2, -0.1, 0.1, 0.2, 0.3])]
    series += [
        _ending([100 + 0.15 * i for i in range(300)], "E"),  # ETF
        _ending([100 + i for i in range(40)], "SHORT"),
        _ending([100 + 0.05 * i + (i % 3) for i in range(200)], "YOUNG"),
        _ending([300 - i for i in range(277)] + [400] * 3, "JUMP", [100] * 260 + [300] * 20),
    ]
    prices = spark.createDataFrame(pd.concat(series, ignore_index=True))
    inst = spark.createDataFrame([("kr", s, s == "E") for s in ["S0", "S1", "S2", "S3", "S4", "E", "SHORT", "YOUNG", "JUMP"]],
                                 INST_SCHEMA)
    ends = pd.date_range("2023-03-31", periods=12, freq="QE")
    fin = spark.createDataFrame(
        [("kr", s, e.date(), 100.0, float(base + (i // 4) * step))
         for s, base, step in [("S0", 5, 1), ("S1", 5, 3), ("S2", 2, 2), ("S3", 8, -1), ("S4", 1, 4)]
         for i, e in enumerate(ends)],
        FIN_SCHEMA)
    return inst, prices, fin


@pytest.fixture(scope="module")
def built(spark):
    inst, prices, fin = _universe(spark)
    return rs.build(inst, prices, fin, [END]).toPandas().set_index("symbol")


def test_etf_and_short_history_excluded(built):
    assert "E" not in built.index and "SHORT" not in built.index
    assert {"S0", "S4", "YOUNG", "JUMP"} <= set(built.index)
    assert set(built.reset_index().columns) == set(rs.BUILD_COLS)


def test_total_is_equal_mean(built):
    r = built.loc["S3"]
    assert r.total == pytest.approx(np.mean([r.s_trend, r.s_momentum, r.s_earnings]))


def test_total_without_earnings(built):
    r = built.loc["JUMP"]
    assert np.isnan(r.s_earnings)
    assert r.total == pytest.approx(np.mean([r.s_trend, r.s_momentum, rs.MISSING_EARNINGS]))


def test_total_without_momentum(built):
    r = built.loc["YOUNG"]
    assert np.isnan(r.s_momentum) and np.isnan(r.total) and not np.isnan(r.s_trend)


def test_situations_keys(built):
    keys = built.loc["JUMP"].situations.split(",")
    assert "ma_breakout_volume" in keys and "ma_breakout" not in keys
    assert built.loc["JUMP"].ema
    every = ",".join(s for s in built.situations if isinstance(s, str))
    assert "buy" not in every and "sell" not in every
    assert set(every.split(",")) <= set(rs.SITUATIONS)


def test_same_function_for_many_dates(spark, built):
    inst, prices, fin = _universe(spark)
    mid = pd.bdate_range(end=END, periods=30)[0].date().isoformat()
    two = rs.build(inst, prices, fin, [mid, END]).toPandas()
    assert (two.groupby("symbol").size().loc[["S0", "S4", "JUMP"]] == 2).all()
    last = two[two.as_of == date.fromisoformat(END)].set_index("symbol").sort_index()
    assert last.total.tolist() == pytest.approx(built.sort_index().total.tolist(), nan_ok=True)


def test_total_score_value_branch():
    # 명세서 3.9: 국내는 네 갈래 평균, 미국은 세 갈래. 실적·가치가 비면 총점에서만 50
    df = pd.DataFrame({"s_trend": [40.0, 40.0], "s_momentum": [60.0, 60.0], "s_earnings": [80.0, np.nan],
                       "s_value": [100.0, np.nan]})
    assert rs.total_score(df, value=True).tolist() == pytest.approx([70.0, 50.0])
    assert rs.total_score(df, value=False).tolist() == pytest.approx([60.0, 50.0])


CAP_SCHEMA = "market string, symbol string, date date, cap double, issuer_cap double"
VFIN_SCHEMA = "market string, symbol string, period_end date, revenue double, op_income double, net_income double, equity double"


def test_build_with_caps_scores_value(spark):
    inst, prices, _ = _universe(spark)
    inst = inst.selectExpr("*", "'반도체' AS sector", "CAST(NULL AS string) AS issuer_id")
    ends = pd.date_range("2023-03-31", periods=12, freq="QE")
    fin = spark.createDataFrame(
        [("kr", s, e.date(), 100.0, float(5 + i), float(n + 1), 100.0 * (n + 1))
         for n, s in enumerate(["S0", "S1", "S2", "S3", "S4"]) for i, e in enumerate(ends)], VFIN_SCHEMA)
    caps = spark.createDataFrame([("kr", s, date.fromisoformat(END), 1000.0, 1000.0)
                                  for s in ["S0", "S1", "S2", "S3", "S4", "YOUNG", "JUMP"]], CAP_SCHEMA)
    got = rs.build(inst, prices, fin, [END], caps=caps).toPandas().set_index("symbol")
    assert got.loc[["S0", "S4"], "s_value"].notna().all() and got.loc["S4", "s_value"] > got.loc["S0", "s_value"]
    r = got.loc["S2"]
    assert r.total == pytest.approx(np.mean([r.s_trend, r.s_momentum, r.s_earnings, r.s_value]))
    assert np.isnan(got.loc["JUMP", "s_value"]) and set(got.method) == {rs.METHOD_VALUE}


def test_build_without_caps_has_no_value(built):
    assert built.s_value.isna().all() and set(built.method) == {rs.METHOD}


FY_SCHEMA = "market string, symbol string, period_end date, revenue double, op_income double"


def test_annual_only_issuer_gets_ttm(spark):
    # 명세서 3.9: 분기 손익이 없는 발행사(20-F)는 연간 값을 TTM으로, 1년 전 연간으로 성장률을 낸다
    fin = spark.createDataFrame([("us", "A", date(2025, 12, 31), None, None)], FIN_SCHEMA)
    fy = spark.createDataFrame([("us", "A", date(2024, 12, 31), 100.0, 10.0),
                                ("us", "A", date(2025, 12, 31), 100.0, 30.0)], FY_SCHEMA)
    r = rs.earnings_values(rs.ttm(fin, fy), ["2026-06-30"]).collect()[0]
    assert (r.growth, r.margin) == pytest.approx((0.2, 0.3))


def test_quarterly_issuer_ignores_annual(spark):
    ends = pd.date_range("2024-03-31", periods=8, freq="QE")
    fin = spark.createDataFrame([("us", "Q", e.date(), 100.0, float(i)) for i, e in enumerate(ends)], FIN_SCHEMA)
    fy = spark.createDataFrame([("us", "Q", date(2025, 12, 31), 400.0, 999.0)], FY_SCHEMA)
    r = rs.earnings_values(rs.ttm(fin, fy), ["2026-03-31"]).collect()[0]
    assert r.margin == pytest.approx((4 + 5 + 6 + 7) / 400)


def test_ttm_accepts_16_week_fourth_quarter(spark):
    # PEP처럼 12·12·12·16주로 나누는 회사는 4분기(16주)가 첫 분기일 때 첫째·넷째 끝 차이가 252일이다
    ends = [date(2024, 12, 28), date(2025, 3, 22), date(2025, 6, 14), date(2025, 9, 6),
            date(2025, 12, 27), date(2026, 3, 21), date(2026, 6, 13), date(2026, 9, 5)]
    fin = spark.createDataFrame([("us", "P", e, 100.0, 10.0) for e in ends], FIN_SCHEMA)
    r = rs.earnings_values(rs.ttm(fin), ["2026-11-30"]).collect()[0]
    assert r.margin == pytest.approx(0.1)
