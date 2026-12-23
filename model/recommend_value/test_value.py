from datetime import date

import pandas as pd
import pytest

from value import lagged_fin, score_value, total4, value_values

FIN_SCHEMA = "market string, symbol string, period_end date, net_income double, equity double"
CAP_SCHEMA = "market string, symbol string, date date, cap double, issuer_cap double"
FV_SCHEMA = "market string, symbol string, as_of date, ni_ttm double, equity double"


def _fin(spark, rows):
    return spark.createDataFrame([("kr", s, date.fromisoformat(d), float(ni), float(eq)) for s, d, ni, eq in rows], FIN_SCHEMA)


def test_lagged_fin_skips_recent_quarter(spark):
    rows = [("A", "2019-12-31", 10, 100), ("A", "2020-03-31", 20, 110), ("A", "2020-06-30", 30, 120),
            ("A", "2020-09-30", 40, 130), ("A", "2020-12-31", 50, 140)]
    # 기준일 2021-02-15, 지연 90일 → 2020-12-31 분기(+90 = 2021-03-31)는 아직 못 쓴다
    out = lagged_fin(_fin(spark, rows), ["2021-02-15"], 90).collect()[0]
    assert out.ni_ttm == 10 + 20 + 30 + 40
    assert out.equity == 130


def test_lagged_fin_needs_four_contiguous_quarters(spark):
    rows = [("A", "2019-09-30", 10, 100), ("A", "2020-03-31", 20, 110), ("A", "2020-06-30", 30, 120),
            ("A", "2020-09-30", 40, 130)]
    out = lagged_fin(_fin(spark, rows), ["2021-01-15"], 90).collect()[0]
    assert out.ni_ttm is None and out.equity == 130


def _vv(spark, ni, eq, issuer_cap):
    caps = spark.createDataFrame([("kr", "A", date(2021, 2, 15), issuer_cap, issuer_cap)], CAP_SCHEMA)
    fv = spark.createDataFrame([("kr", "A", date(2021, 2, 15), ni, eq)], FV_SCHEMA)
    return value_values(caps, fv).collect()[0]


def test_value_values_keep_negative(spark):
    r = _vv(spark, -50.0, -10.0, 1000.0)
    assert r.ep == pytest.approx(-0.05)
    assert r.bm == pytest.approx(-0.01)


def test_value_values_blank_on_missing_cap(spark):
    r = _vv(spark, 50.0, 10.0, None)
    assert r.ep is None and r.bm is None


def _group(rows):
    """rows: (symbol, issuer, sector, ep, bm)."""
    return pd.DataFrame(rows, columns=["symbol", "issuer", "sector", "ep", "bm"]).set_index("symbol", drop=False)


def test_sector_median_counts_issuer_once():
    # 업종 A 발행사 5개(G는 클래스주 둘). 발행사 기준 중앙값은 0.03(C). 종목 기준이면 G가 두 번 세져 0.04가 된다
    rows = [("A1", "A1", "A", 0.01, 0.1), ("B1", "B1", "A", 0.02, 0.1), ("C1", "C1", "A", 0.03, 0.1),
            ("GOOG", "G", "A", 0.05, 0.1), ("GOOGL", "G", "A", 0.05, 0.1), ("E1", "E1", "A", 0.04, 0.1)]
    s = score_value(_group(rows))
    assert s["GOOG"] == s["GOOGL"]
    # C1은 업종 중앙값과 같아 ep 편차 0. bm은 모두 같아 편차 0 → 시장 전체에서도 가운데
    assert s["C1"] == pytest.approx(50, abs=1e-6)


def test_small_sector_falls_back_to_market():
    # 업종 B는 2종목, B3는 업종 없음 → 시장 중앙값(0.03)을 뺀다. 업종 A는 5종목이라 자기 중앙값(0.03)
    rows = [("A1", "A1", "A", 0.01, 0.1), ("A2", "A2", "A", 0.02, 0.1), ("A3", "A3", "A", 0.03, 0.1),
            ("A4", "A4", "A", 0.04, 0.1), ("A5", "A5", "A", 0.05, 0.1),
            ("B1", "B1", "B", 0.03, 0.1), ("B2", "B2", "B", 0.09, 0.1), ("B3", "B3", None, 0.00, 0.1)]
    s = score_value(_group(rows))
    assert s["B1"] == pytest.approx(s["A3"])
    assert s["B2"] > s["A5"]


def test_score_value_uses_available_half():
    rows = [(f"S{i}", f"S{i}", None, 0.01 * i, None) for i in range(1, 8)]
    s = score_value(_group(rows))
    assert s.notna().all()


def test_total4_missing_fill_and_require_price():
    df = pd.DataFrame({"s_trend": [60, None], "s_momentum": [80, 70], "s_earnings": [None, 50], "s_value": [20, 50]})
    t = total4(df)
    assert t[0] == pytest.approx((60 + 80 + 50 + 20) / 4)
    assert pd.isna(t[1])


def _samples():
    rows = []
    for as_of in ["2019-01-31", "2023-01-31"]:
        for i in range(10):
            # total(세 갈래)과 total4(네 갈래)는 순위가 반대다. 수익률은 total4가 높을수록 크다
            rows.append({"market": "kr", "symbol": f"S{i}", "as_of": as_of, "value60": 1.0, "fwd_ret60": i / 100,
                         "fwd_mdd60": 0.1, "total": float(-i), "total4": float(i), "s_momentum": float(i * 10),
                         "s_value": float(100 - i * 10)})
    return pd.DataFrame(rows)


def test_report_splits_methods_and_periods():
    from experiment import report

    r = report(_samples())
    o = r["overall"].set_index("method")
    assert set(o.index) == {"rec3", "rec4"}
    assert o.loc["rec4", "diff_ret"] > o.loc["rec3", "diff_ret"]
    assert set(r["periods"]["period"]) == {"2017-2021", "2022-2026"}
    assert r["corr"].iloc[0]["corr"] == pytest.approx(-1.0)


def _inv(n, frgn=50, orgn=50, tr=1e9, sym="A", end="2021-03-31"):
    days = pd.bdate_range(end=end, periods=n).strftime("%Y-%m-%d")
    return pd.DataFrame({"symbol": sym, "date": days, "frgn_ntby_tr_pbmn": frgn, "orgn_ntby_tr_pbmn": orgn,
                         "acml_tr_pbmn": tr})


def _short(values, sym="A", end="2021-03-31", tr=1e9):
    days = pd.bdate_range(end=end, periods=len(values)).strftime("%Y-%m-%d")
    return pd.DataFrame({"symbol": sym, "date": days, "ssts_tr_pbmn_rlim": values, "acml_tr_pbmn": tr})


def test_flow_values_units_and_window():
    from flow import flow_values

    # 순매수 대금은 백만 원, 거래대금은 원: (50 + 50) × 1e6 ÷ 1e9 = 0.1. 창 밖(앞쪽 5일)의 큰 값은 섞이지 않는다
    inv = pd.concat([_inv(5, frgn=1e6, end="2021-03-03"), _inv(20)])
    sh = _short([1.0] * 60 + [3.0] * 20)
    r = flow_values(inv, sh, ["2021-03-31"]).iloc[0]
    assert r.net_buy20 == pytest.approx(0.1)
    assert r.short_chg20 == pytest.approx(2.0)


def test_short_chg20_blank_when_sparse():
    from flow import flow_values

    sh = _short([1.0] * 60 + [None] * 11 + [3.0] * 9)
    r = flow_values(_inv(20), sh, ["2021-03-31"]).iloc[0]
    assert pd.isna(r.short_chg20)


def test_score_flow_higher_buying_and_falling_short_score_higher():
    from flow import score_flow

    pdf = pd.DataFrame({"net_buy20": [0.1, 0.0, -0.1, 0.05, -0.05], "short_chg20": [-1.0, 0.0, 1.0, -0.5, 0.5]})
    s = score_flow(pdf)
    assert s.iloc[0] > s.iloc[1] > s.iloc[2]


def test_flow_totals_add_fifth_branch_with_missing_as_50():
    from flow import flow_totals

    pdf = pd.DataFrame({"total": [60.0, 60.0, None], "total4": [55.0, 55.0, None], "s_flow": [80.0, None, 90.0]})
    r = flow_totals(pdf)
    # 세 갈래·네 갈래 균등 평균에 s_flow 한 갈래를 더한다. 비면 실적·가치처럼 50, 추세·모멘텀이 없는 행은 그대로 비운다
    assert r["total3f"].tolist()[:2] == pytest.approx([65.0, 57.5])
    assert r["total4f"].tolist()[:2] == pytest.approx([60.0, 54.0])
    assert pd.isna(r["total3f"].iloc[2]) and pd.isna(r["total4f"].iloc[2])


def test_outside_short_bans_drops_ban_months():
    from flow import outside_short_bans

    # 금지가 끝난 뒤에도 공매도 비중 변화의 앞 80거래일(약 120 달력일)이 금지 기간에 걸리는 달은 뺀다
    pdf = pd.DataFrame({"as_of": ["2020-02-28", "2020-03-31", "2021-05-31", "2021-07-30", "2021-09-30",
                                  "2023-11-30", "2025-06-30", "2025-08-29"]})
    assert outside_short_bans(pdf)["as_of"].tolist() == ["2020-02-28", "2021-09-30", "2025-08-29"]


def test_report_takes_methods():
    from experiment import report

    s = _samples().assign(total3f=lambda d: d["total"])
    o = report(s, {"rec3": "total", "rec3+flow": "total3f"}, corr_col=None)
    assert set(o["overall"]["method"]) == {"rec3", "rec3+flow"}
    assert "corr" not in o


def test_halt_days_count_as_missing():
    from flow import flow_values

    # 거래정지일은 KIS가 빈 값이 아니라 0으로 준다. 20일 중 11일이 정지면 두 값 모두 비워야 한다
    inv = pd.concat([_inv(9), _inv(11, frgn=0, orgn=0, tr=0, end="2021-04-15")])
    sh = pd.concat([_short([1.0] * 69), _short([0.0] * 11, end="2021-04-15", tr=0)])
    r = flow_values(inv, sh, ["2021-04-15"]).iloc[0]
    assert pd.isna(r.net_buy20) and pd.isna(r.short_chg20)


def test_issuer_keeps_class_row_with_values():
    rows = [("A1", "A1", "A", 0.01, 0.1), ("B1", "B1", "A", 0.02, 0.2), ("C1", "C1", "A", 0.03, 0.3),
            ("E1", "E1", "A", 0.04, 0.4), ("GOOG", "G", "A", None, None), ("GOOGL", "G", "A", 0.05, 0.5)]
    s = score_value(_group(rows))
    assert not pd.isna(s["GOOG"]) and s["GOOG"] == s["GOOGL"]
