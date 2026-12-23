from datetime import date

import pandas as pd
import pytest

import fundamentals as fd

PRICE_SCHEMA = "market string, symbol string, date date, close double, volume long"
SHARE_SCHEMA = "market string, symbol string, date date, shares double, market_cap double, source string"
INST_SCHEMA = "market string, symbol string, sector string, is_etf boolean, issuer_id string"


def _prices(spark, rows, market="us"):
    """rows: (symbol, 'YYYY-MM-DD', close)."""
    return spark.createDataFrame([(market, s, date.fromisoformat(d), float(c), 100) for s, d, c in rows], PRICE_SCHEMA)


def _shares(spark, rows, market="us"):
    """rows: (symbol, 'YYYY-MM-DD', shares, market_cap, source)."""
    return spark.createDataFrame(
        [(market, s, date.fromisoformat(d), sh, cap, src) for s, d, sh, cap, src in rows], SHARE_SCHEMA)


def _inst(spark, rows, market="us"):
    """rows: (symbol, sector, is_etf, issuer_id)."""
    return spark.createDataFrame([(market, *r) for r in rows], INST_SCHEMA)


def test_sample_dates(spark):
    days = pd.bdate_range("2021-11-01", "2026-12-01")
    prices = _prices(spark, [("A", d.date().isoformat(), 1.0) for d in days])
    got = fd.sample_dates(prices, "2026-12-01")
    assert len(got) == 61
    assert got[0] == "2021-12-31" and got[-2:] == ["2026-11-30", "2026-12-01"]


def _adjusted(spark, values):
    dates = ["2025-03-31", "2025-06-30", "2025-09-30"][: len(values)]
    df = fd.split_adjusted(_shares(spark, [("A", d, v, None, "dei") for d, v in zip(dates, values)]))
    return [r.shares for r in df.orderBy("date").collect()]


def test_split_is_adjusted(spark):
    assert _adjusted(spark, [100.0, 102.0, 410.0]) == pytest.approx([400.0, 408.0, 410.0])


def test_reverse_split_is_adjusted(spark):
    assert _adjusted(spark, [1000.0, 101.0]) == pytest.approx([100.0, 101.0])


def test_non_integer_jump_is_not_split(spark):
    assert _adjusted(spark, [100.0, 230.0]) == pytest.approx([100.0, 230.0])


def _caps(spark, anchors, prices, dates, inst=None):
    anc = spark.createDataFrame([(s, date.fromisoformat(d), float(c)) for s, d, c in anchors],
                                "symbol string, date date, cap double")
    inst = inst if inst is not None else _inst(spark, [("A", "IT", False, "1")])
    out = fd.market_caps(anc, _prices(spark, prices), inst, dates)
    return {(r.symbol, str(r.date)): r for r in out.collect()}


def test_anchor_scales_by_adjusted_close(spark):
    prices = [("A", "2026-01-02", 50.0), ("A", "2026-03-02", 60.0), ("A", "2025-12-01", 40.0)]
    got = _caps(spark, [("A", "2026-01-02", 1000.0)], prices, ["2025-12-01", "2026-03-02"])
    assert got[("A", "2026-03-02")].cap == pytest.approx(1200.0)
    # 앞에 기준점이 없으면 뒤의 기준점으로 같은 비율을 쓴다
    assert got[("A", "2025-12-01")].cap == pytest.approx(800.0)


def test_nearest_earlier_anchor_wins(spark):
    prices = [("A", "2026-01-02", 50.0), ("A", "2026-02-02", 50.0), ("A", "2026-03-02", 50.0)]
    got = _caps(spark, [("A", "2026-01-02", 1000.0), ("A", "2026-03-02", 3000.0)], prices, ["2026-02-02"])
    assert got[("A", "2026-02-02")].cap == pytest.approx(1000.0)


def test_cap_blank_across_price_jump(spark):
    days = [f"2026-01-{i:02d}" for i in range(1, 11)]
    # d5에 종가가 1/10로 뛴다. 수정주가에 반영되지 않은 역분할처럼 보이는 자리다
    prices = [("A", d, 10.0 if i < 4 else 1.0) for i, d in enumerate(days)]
    got = _caps(spark, [("A", days[-1], 100.0)], prices, days)
    assert all(got[("A", d)].cap is None for d in days[:4])
    assert all(got[("A", d)].cap == pytest.approx(100.0) for d in days[4:])


def test_issuer_sum(spark):
    inst = _inst(spark, [("A", "IT", False, "1"), ("B", "IT", False, "1"), ("C", "IT", False, None)])
    prices = [(s, "2026-01-02", 10.0) for s in "ABC"]
    got = _caps(spark, [("A", "2026-01-02", 300.0), ("B", "2026-01-02", 700.0), ("C", "2026-01-02", 50.0)],
                prices, ["2026-01-02"], inst)
    assert got[("A", "2026-01-02")].issuer_cap == pytest.approx(1000.0)
    assert got[("B", "2026-01-02")].issuer_cap == pytest.approx(1000.0)
    assert got[("C", "2026-01-02")].issuer_cap == pytest.approx(50.0)


def test_anchors_kr_uses_fsc_cap_and_quote_shares(spark):
    prices = _prices(spark, [("A", "2026-11-27", 50.0), ("A", "2026-12-01", 55.0)], "kr")
    shares = _shares(spark, [("A", "2026-11-27", 10.0, 600.0, "fsc"), ("A", "2026-12-01", 10.0, 560.0, "kis_quote")], "kr")
    got = {str(r.date): r.cap for r in fd.anchors(shares, prices, "kr").collect()}
    # fsc·스냅샷 모두 그날의 실제 시가총액을 그대로 쓴다
    assert got == {"2026-11-27": 600.0, "2026-12-01": 560.0}


def test_anchors_us_adjusts_split(spark):
    prices = _prices(spark, [("A", "2025-03-31", 10.0), ("A", "2025-09-30", 12.0)])
    shares = _shares(spark, [("A", "2025-03-31", 100.0, None, "dei"), ("A", "2025-09-30", 400.0, 4800.0, "kis_quote")])
    got = {str(r.date): r.cap for r in fd.anchors(shares, prices, "us").collect()}
    assert got["2025-03-31"] == pytest.approx(4000.0) and got["2025-09-30"] == pytest.approx(4800.0)


def test_anchors_us_split_after_last_snapshot(spark):
    # 스냅샷(실제 종가 12, 시총 1200) 뒤 2:1 분할로 일봉이 다시 수정돼 그날 수정종가가 6이 됐다
    prices = _prices(spark, [("A", "2025-03-31", 5.0), ("A", "2025-09-30", 6.0)])
    shares = _shares(spark, [("A", "2025-03-31", 100.0, None, "dei"), ("A", "2025-09-30", 100.0, 1200.0, "kis_quote")])
    got = {str(r.date): r.cap for r in fd.anchors(shares, prices, "us").collect()}
    # dei 주식수(분할 전 단위) × 수정종가에 스냅샷의 '실제 ÷ 수정' 비율 2를 곱해 단위를 맞춘다
    assert got["2025-09-30"] == pytest.approx(1200.0) and got["2025-03-31"] == pytest.approx(1000.0)


AS_OF = "2026-11-30"
FIN_SCHEMA = "market string, symbol string, period_end date, op_income double, net_income double, equity double"
Q4 = ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def _fin(spark, rows):
    """rows: (symbol, 'YYYY-MM-DD', op_income, net_income, equity)."""
    return spark.createDataFrame([("us", s, date.fromisoformat(d), op, ni, eq) for s, d, op, ni, eq in rows], FIN_SCHEMA)


def _fv(spark, rows, dates=(AS_OF,)):
    return {r.symbol: r for r in fd.financial_values(_fin(spark, rows), list(dates)).collect()}


def _val(spark, rows, issuer_cap=2000.0):
    fv = fd.financial_values(_fin(spark, rows), [AS_OF])
    caps = spark.createDataFrame([("us", "A", date.fromisoformat(AS_OF), issuer_cap, issuer_cap)],
                                 "market string, symbol string, date date, cap double, issuer_cap double")
    return fd.valuations(caps, fv).collect()[0]


def test_ttm_per_and_pbr(spark):
    r = _val(spark, [("A", d, 1.0, ni, 500.0) for d, ni in zip(Q4, [10.0, 20.0, 30.0, 40.0])])
    assert r.per == pytest.approx(20.0) and r.pbr == pytest.approx(4.0)


def test_loss_and_negative_equity_are_null(spark):
    r = _val(spark, [("A", d, 1.0, ni, -1.0) for d, ni in zip(Q4, [10.0, -20.0, 0.0, 5.0])])
    assert r.per is None and r.pbr is None


def test_missing_quarter_breaks_ttm(spark):
    r = _val(spark, [("A", d, 1.0, ni, 500.0) for d, ni in zip(Q4, [10.0, None, 30.0, 40.0])])
    assert r.per is None and r.pbr == pytest.approx(4.0)
    # 분기 하나가 빠져 가장 최근 네 분기가 1년에 걸친다(첫째·넷째 차이 365일)
    gap = ["2025-09-30", "2026-03-31", "2026-06-30", "2026-09-30"]
    assert _val(spark, [("A", d, 1.0, 10.0, 500.0) for d in gap]).per is None


def test_stale_financials_are_null(spark):
    # as_of보다 19개월 앞선 분기가 마지막이면 재무 자료가 없는 것으로 본다(명세서 3.2와 같은 18개월)
    rows = [("A", d, 1.0, 10.0, 500.0) for d in ["2024-04-30", "2024-07-31", "2024-10-31", "2025-01-31", "2025-04-30"]]
    r = _val(spark, rows)
    assert r.per is None and r.pbr is None
    assert "A" not in _fv(spark, rows)  # 증가율도 없다


def test_op_income_yoy(spark):
    base = [("A", "2025-09-30", 100.0, 1.0, 1.0), ("A", "2026-09-30", 120.0, 1.0, 1.0)]
    assert _fv(spark, base)["A"].op_income_yoy == pytest.approx(0.2)
    loss = [("A", "2025-09-30", -50.0, 1.0, 1.0), ("A", "2026-09-30", 120.0, 1.0, 1.0)]
    assert _fv(spark, loss)["A"].op_income_yoy is None


VAL_SCHEMA = "market string, symbol string, date date, per double, pbr double"


def _pct(spark, vals, inst):
    v = spark.createDataFrame([("us", s, date.fromisoformat(d), per, per) for s, d, per in vals], VAL_SCHEMA)
    return {r.symbol: r for r in fd.percentiles(v, _inst(spark, inst), AS_OF).collect()}


def test_sector_pct_needs_five_peers(spark):
    it = [(f"I{n}", AS_OF, float(n * 10)) for n in range(1, 6)]
    x = [(f"X{n}", AS_OF, float(n)) for n in range(1, 5)]
    inst = [(s, "IT", False, s) for s, _, _ in it] + [(s, "X", False, s) for s, _, _ in x] + [("N", None, False, "N")]
    got = _pct(spark, it + x + [("N", AS_OF, 1.0)], inst)
    assert [got[f"I{n}"].per_sector_pct for n in range(1, 6)] == pytest.approx([0, 25, 50, 75, 100])
    assert got["I3"].pbr_sector_pct == pytest.approx(50.0)
    assert all(got[f"X{n}"].per_sector_pct is None for n in range(1, 5)) and got["N"].per_sector_pct is None


def test_5y_pct(spark):
    days = pd.bdate_range(end=AS_OF, periods=30)
    full = [("A", d.date().isoformat(), float(n + 1)) for n, d in enumerate(days)]
    assert _pct(spark, full, [("A", "IT", False, "A")])["A"].per_5y_pct == pytest.approx(100.0)
    # 값이 있는 표본이 23개면 위치를 내지 않는다
    sparse = [(s, d, v if n >= 7 else None) for n, (s, d, v) in enumerate(full)]
    assert _pct(spark, sparse, [("A", "IT", False, "A")])["A"].per_5y_pct is None


def test_trend(spark):
    days = pd.bdate_range(end=AS_OF, periods=250)
    prices = _prices(spark, [("A", d.date().isoformat(), float(n + 1)) for n, d in enumerate(days)])
    r = fd.trend(prices, AS_OF).collect()[0]
    assert r.ma200_gap == pytest.approx(250 / 150.5 - 1) and r.ma200_days == 51
    short = _prices(spark, [("A", d.date().isoformat(), 1.0) for d in days[-199:]])
    r = fd.trend(short, AS_OF).collect()[0]
    assert r.ma200_gap is None and r.ma200_days is None


def test_build_keeps_etf_with_trend_only(spark):
    days = pd.bdate_range(end=AS_OF, periods=250)
    prices = _prices(spark, [("E", d.date().isoformat(), 10.0) for d in days])
    inst = _inst(spark, [("E", None, True, None)])
    shares = _shares(spark, [])
    fin = _fin(spark, [])
    out = fd.build(inst, prices, fin, shares, AS_OF, "us")
    assert out.columns == fd.OUT_COLS
    r = out.collect()[0]
    assert r.per is None and r.pbr is None and r.per_5y_pct is None and r.op_income_yoy is None
    assert r.ma200_gap == pytest.approx(0.0) and r.ma200_days == 51 and str(r.as_of) == AS_OF


def test_issuer_cap_null_when_sibling_missing(spark):
    # 형제 종목 하나의 시가총액을 모르면 합을 작게 잡지 않고 비운다(PER이 절반으로 나오지 않게)
    inst = _inst(spark, [("A", "IT", False, "1"), ("B", "IT", False, "1")])
    got = _caps(spark, [("A", "2026-01-02", 300.0)], [("A", "2026-01-02", 10.0), ("B", "2026-01-02", 10.0)],
                ["2026-01-02"], inst)
    assert got[("A", "2026-01-02")].issuer_cap is None


def test_same_day_anchor_prefers_fsc(spark):
    prices = _prices(spark, [("A", "2026-12-01", 55.0)], "kr")
    shares = _shares(spark, [("A", "2026-12-01", 10.0, 600.0, "fsc"), ("A", "2026-12-01", 10.0, 560.0, "kis_quote")], "kr")
    assert [r.cap for r in fd.anchors(shares, prices, "kr").collect()] == [600.0]


def test_build_blanks_price_metrics_after_long_suspension(spark):
    # 마지막 종가가 as_of보다 1년 넘게 앞서면 상세 API의 종가처럼(명세서 4.3의 365일) 가격 지표를 비운다
    days = pd.bdate_range(end="2025-06-30", periods=250)
    prices = _prices(spark, [("S", d.date().isoformat(), 10.0) for d in days])
    shares = _shares(spark, [("S", "2025-06-30", 100.0, 1000.0, "kis_quote")])
    fin = _fin(spark, [("S", d, 1.0, 10.0, 500.0) for d in Q4])
    r = fd.build(_inst(spark, [("S", "IT", False, "S")]), prices, fin, shares, AS_OF, "us").collect()[0]
    assert r.per is None and r.pbr is None and r.ma200_gap is None and r.ma200_days is None


def test_sector_pct_counts_issuer_once(spark):
    # GOOG·GOOGL처럼 한 회사의 클래스주는 같은 PER이라 업종 안 위치에서 한 표로 센다
    vals = [("G1", AS_OF, 10.0), ("G2", AS_OF, 10.0)] + [(f"I{n}", AS_OF, float(10 + n * 10)) for n in range(1, 5)]
    inst = [("G1", "IT", False, "G"), ("G2", "IT", False, "G")] + [(f"I{n}", "IT", False, f"I{n}") for n in range(1, 5)]
    got = _pct(spark, vals, inst)
    assert [got[s].per_sector_pct for s in ["G1", "G2", "I1", "I2", "I3", "I4"]] == pytest.approx([0, 0, 25, 50, 75, 100])


def test_zero_market_cap_is_not_an_anchor(spark):
    prices = _prices(spark, [("A", "2026-12-01", 55.0)], "kr")
    shares = _shares(spark, [("A", "2026-12-01", 10.0, 0.0, "fsc")], "kr")
    # 시가총액 0은 값이 없는 것으로 보고 주식수 × 종가로 대신한다
    assert [r.cap for r in fd.anchors(shares, prices, "kr").collect()] == [550.0]
