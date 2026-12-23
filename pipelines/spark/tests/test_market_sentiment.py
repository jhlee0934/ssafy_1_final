import numpy as np
import pandas as pd
import pytest

import market_sentiment as ms

N = 400


def _days(n=N):
    return [d.date() for d in pd.bdate_range("2024-01-01", periods=n)]


def _inputs(greed=True, market="us", n=N):
    """greed면 모든 지표가 날마다 탐욕 쪽으로 움직이는 입력. 아니면 거꾸로."""
    t = np.arange(n, dtype=float)
    sign = 1 if greed else -1
    days = _days(n)
    breadth = pd.DataFrame({
        "date": days, "n_active": 1000,
        "n_high": t if greed else 0.0, "n_low": 0.0 if greed else t,
        "up_value": 100 + t if greed else 100.0, "down_value": 100.0 if greed else 100 + t,
    })
    # 성장률이 점점 커지게(작아지게) 해서 이평선 이격·20일 수익률도 한 방향으로 움직인다
    index = 100 * np.exp(sign * 1e-5 * t ** 2)
    series = {"index": index, "bond": np.full(n, 3.0)}
    if market == "us":
        series["vol"] = 30 * np.exp(-sign * 1e-5 * t ** 2)
        series["junk"] = 5 - sign * 0.001 * t
    names = ms.SERIES[market]
    macro = pd.concat([pd.DataFrame({"series": names[k], "date": days, "value": v}) for k, v in series.items()])
    return breadth, macro


def test_rolling_pct_matches_spec_formula():
    x = pd.Series(range(300), dtype=float)
    up = ms.rolling_pct(x)
    assert up.iloc[-1] == 100.0
    assert ms.rolling_pct(x[::-1].reset_index(drop=True)).iloc[-1] == 0.0
    assert up.iloc[:125].isna().all() and not np.isnan(up.iloc[125])
    assert ms.rolling_pct(pd.Series([1.0, 2.0, 2.0]), window=3, min_periods=3).iloc[-1] == 50.0


def test_safe_haven_bond_return():
    index = pd.Series([100.0] * 21)
    yld = pd.Series([3.0] * 20 + [4.0])
    raw = ms._safe_haven(index, yld)
    assert raw.iloc[-1] == pytest.approx(0 - (0.03 * 20 / 252 - 8 * 0.01))
    assert raw.iloc[:20].isna().all()


def test_sentiment_greed_and_fear():
    greed = ms.sentiment(*_inputs(True), "us").iloc[-1]
    assert greed["score"] > 75
    assert all(greed[f"s_{k}"] > 50 for k in ms.INDICATORS)
    assert ms.sentiment(*_inputs(False), "us").iloc[-1]["score"] < 25


def test_output_columns():
    out = ms.sentiment(*_inputs(), "us")
    assert list(out.columns) == ms.OUT_COLS
    assert (out["market"] == "us").all() and (out["method"] == ms.METHOD).all()
    assert out["date"].is_monotonic_increasing and out["score"].notna().all()


def test_inverted_indicators():
    breadth, macro = _inputs(True)
    vix = macro["series"] == "VIXCLS"
    t = np.arange(N, dtype=float)
    macro.loc[vix, "value"] = 30 * np.exp(1e-5 * t ** 2)
    assert ms.sentiment(breadth, macro, "us").iloc[-1]["s_volatility"] == 0.0


def test_kr_has_no_junk():
    out = ms.sentiment(*_inputs(True, "kr"), "kr")
    assert out["s_junk"].isna().all()
    last = out.iloc[-1]
    others = [last[f"s_{k}"] for k in ms.INDICATORS if k != "junk"]
    assert not any(np.isnan(others))
    assert last["score"] == pytest.approx(np.mean(others))


def test_macro_stale_drops_indicator_only():
    breadth, macro = _inputs(True)
    cut = macro["date"] > _days()[-11]
    macro = macro[~((macro["series"] == "VIXCLS") & cut)]
    last = ms.sentiment(breadth, macro, "us").iloc[-1]
    assert np.isnan(last["s_volatility"]) and not np.isnan(last["score"])


def test_kospi_stale_drops_rows_only_for_those_dates():
    # 명세서 3.10(D15): 국내는 KOSPI가 늦으면 지표가 셋 미만이라 그날 행이 없고, 그 앞 행은 남는다
    breadth, macro = _inputs(True, "kr")
    days = _days()
    macro = macro[~((macro["series"] == "kospi") & (macro["date"] > days[-11]))]
    out = ms.sentiment(breadth, macro, "kr")
    stale = days[-11 + 6:]  # 7일 허용 안(5영업일)은 앞 값으로 채워진다
    assert not set(stale) & set(out["date"])
    assert out["date"].iloc[-1] < stale[0] and len(out) > 100


def test_score_needs_three_indicators():
    breadth, macro = _inputs(True)
    assert ms.sentiment(breadth, macro.iloc[0:0], "us").empty


def test_score_5d_is_five_row_mean():
    out = ms.sentiment(*_inputs(), "us")
    assert out["score_5d"].iloc[-1] == pytest.approx(out["score"].tail(5).mean())
    assert out["score_5d"].iloc[:4].isna().all() and not np.isnan(out["score_5d"].iloc[4])


# ---- Spark: 시장 폭 ----

def _prices(spark, rows):
    return spark.createDataFrame(pd.DataFrame(rows, columns=["market", "symbol", "date", "close", "volume", "value"]))


def _series(symbol, closes, volumes=None):
    days = _days(len(closes))
    volumes = volumes or [10] * len(closes)
    return [("kr", symbol, d, float(c), v, 100.0) for d, c, v in zip(days, closes, volumes)]


def _instrument(spark, etf=()):
    return spark.createDataFrame([("kr", s, s in etf) for s in "ABC"], "market string, symbol string, is_etf boolean")


def _by_date(df):
    return {r["date"]: r for r in df.collect()}


def test_breadth_counts_highs_lows_and_value(spark):
    rows = _series("A", range(1, 261)) + _series("B", range(260, 0, -1))
    out = _by_date(ms.breadth_daily(_prices(spark, rows), _instrument(spark)))
    last = out[_days(260)[-1]]
    assert (last.n_active, last.n_high, last.n_low, last.up_value, last.down_value) == (2, 1, 1, 100.0, 100.0)
    assert out[_days(260)[250]].n_active == 0


def test_breadth_skips_zero_volume(spark):
    closes = list(range(1, 261)) + [260]
    rows = _series("A", closes, [10] * 260 + [0]) + _series("B", range(261, 0, -1))
    last = _by_date(ms.breadth_daily(_prices(spark, rows), _instrument(spark)))[_days(261)[-1]]
    assert (last.n_active, last.n_high, last.up_value) == (1, 0, 0.0)


def test_breadth_excludes_etf(spark):
    rows = _series("A", range(1, 261)) + _series("C", range(1, 261))
    last = _by_date(ms.breadth_daily(_prices(spark, rows), _instrument(spark, etf={"C"})))[_days(260)[-1]]
    assert (last.n_active, last.n_high, last.up_value) == (1, 1, 100.0)


def test_spark_rows_turn_nan_into_null(spark):
    # pandas NaN이 Spark에서 NaN double로 남으면 DB를 거쳐 API JSON에 NaN이 실린다(국내 s_junk는 늘 비어 있다)
    out = ms.sentiment(*_inputs(True, "kr"), "kr").tail(1)
    row = spark.createDataFrame(*ms.spark_rows(out)).collect()[0]
    assert row["s_junk"] is None and row["score"] is not None and row["method"] == ms.METHOD
