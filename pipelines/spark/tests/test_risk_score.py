from datetime import date, timedelta

from pyspark.sql import functions as F

import risk_score

AS_OF = "2026-11-30"
D_AS_OF = date(2026, 11, 30)

PRICE_SCHEMA = "market string, symbol string, date date, close double, volume long, value double"
FIN_SCHEMA = "market string, symbol string, period_end date, op_income double, liabilities double, equity double"


def _prices(spark, series: dict, volume=None, value=None):
    """series: 종목 → 종가 목록(마지막이 as_of). volume·value: 종목 → 같은 길이 목록, 없으면 100·1e6."""
    rows = []
    for sym, closes in series.items():
        n = len(closes)
        for i, c in enumerate(closes):
            vol = volume[sym][i] if volume and sym in volume else 100
            val = value[sym][i] if value and sym in value else 1e6
            rows.append(("kr", sym, D_AS_OF - timedelta(days=n - 1 - i), float(c), vol, float(val)))
    return spark.createDataFrame(rows, PRICE_SCHEMA)


def _by_symbol(df):
    return {r.symbol: r for r in df.collect()}


def test_drawdown_of_known_series(spark):
    r = _by_symbol(risk_score.price_values(_prices(spark, {"A": [100, 120, 60, 90]}), AS_OF))["A"]
    assert abs(r.drawdown - 0.5) < 1e-12


def test_drawdown_uses_last_252_rows(spark):
    r = _by_symbol(risk_score.price_values(_prices(spark, {"A": [200] + [100] * 299}), AS_OF))["A"]
    assert r.drawdown == 0.0


def test_drawdown_window_skips_zero_volume_rows(spark):
    # 장기 정지: 정지 전 낙폭(200→100)이 거래량 0인 300행에 밀려나지 않는다
    closes = [200, 100] + [100] * 300
    vols = [100, 100] + [0] * 300
    r = _by_symbol(risk_score.price_values(_prices(spark, {"A": closes}, volume={"A": vols}), AS_OF))["A"]
    assert abs(r.drawdown - 0.5) < 1e-12
    assert r.suspended is True


def test_suspended_only_when_as_of_has_no_traded_bar(spark):
    p = _prices(spark, {"A": [100] * 3, "B": [100] * 3}, volume={"B": [100, 100, 0]})
    rows = _by_symbol(risk_score.price_values(p, AS_OF))
    assert rows["A"].suspended is False
    assert rows["B"].suspended is True


def test_rows_after_as_of_are_ignored(spark):
    p = _prices(spark, {"A": [100, 100]}).unionByName(
        spark.createDataFrame([("kr", "A", D_AS_OF + timedelta(days=1), 50.0, 0, 0.0)], PRICE_SCHEMA)
    )
    r = _by_symbol(risk_score.price_values(p, AS_OF))["A"]
    assert r.drawdown == 0.0
    assert r.n_days == 2


def test_n_days_counts_only_traded_days(spark):
    vols = [0] * 15 + [100] * 55
    r = _by_symbol(risk_score.price_values(_prices(spark, {"A": [100] * 70}, volume={"A": vols}), AS_OF))["A"]
    assert r.n_days == 55


def test_zero_value_liquidity_is_lowest_not_null(spark):
    p = _prices(spark, {"A": [100] * 60, "B": [100] * 60}, value={"A": [0.0] * 60})
    rows = _by_symbol(risk_score.price_values(p, AS_OF))
    assert rows["A"].liquidity == 0.0
    assert rows["A"].liquidity < rows["B"].liquidity


def _fin(spark, rows):
    return spark.createDataFrame([("kr", *r) for r in rows], FIN_SCHEMA)


def test_financial_uses_latest_quarter_up_to_as_of(spark):
    f = _fin(spark, [
        ("A", date(2026, 9, 30), 10.0, 200.0, 100.0),
        ("A", date(2026, 6, 30), 10.0, 50.0, 100.0),
        ("A", date(2026, 12, 31), 10.0, 900.0, 100.0),
    ])
    r = _by_symbol(risk_score.financial_values(f, AS_OF))["A"]
    assert r.debt_ratio == 2.0
    assert r.equity_nonpos is False


def test_equity_nonpositive_flag(spark):
    r = _by_symbol(risk_score.financial_values(_fin(spark, [("A", date(2026, 9, 30), 10.0, 200.0, 0.0)]), AS_OF))["A"]
    assert r.debt_ratio is None
    assert r.equity_nonpos is True


def test_loss_quarters_counts_consecutive_from_latest(spark):
    ends = [date(2026, 9, 30), date(2026, 6, 30), date(2026, 3, 31), date(2025, 12, 31)]
    f = _fin(spark, [("A", e, op, 100.0, 100.0) for e, op in zip(ends, [-1.0, -2.0, 3.0, -4.0])])
    assert _by_symbol(risk_score.financial_values(f, AS_OF))["A"].loss_quarters == 2


def test_loss_quarters_when_every_quarter_is_a_loss(spark):
    # 적자가 끊긴 분기가 없으면 분기 수 전체를 센다(따로 도는 식이다)
    f = _fin(spark, [("A", date(2026, 9, 30), -1.0, 100.0, 100.0), ("A", date(2026, 6, 30), -2.0, 100.0, 100.0)])
    assert _by_symbol(risk_score.financial_values(f, AS_OF))["A"].loss_quarters == 2


def test_loss_quarters_null_when_latest_op_income_missing(spark):
    f = _fin(spark, [("A", date(2026, 9, 30), None, 200.0, 100.0), ("A", date(2026, 6, 30), -1.0, 200.0, 100.0)])
    r = _by_symbol(risk_score.financial_values(f, AS_OF))["A"]
    assert r.loss_quarters is None
    assert r.debt_ratio == 2.0


def test_stale_financial_is_dropped(spark):
    f = _fin(spark, [("A", date(2025, 4, 30), 10.0, 200.0, 100.0), ("B", date(2026, 9, 30), 10.0, 200.0, 100.0)])
    rows = _by_symbol(risk_score.financial_values(f, AS_OF))
    assert "A" not in rows
    assert "B" in rows


# ---- 점수: silver 모양이 아니라 원값 DataFrame을 직접 만들어 score에 넣는다 ----

INST_SCHEMA = "market string, symbol string, sector string, is_etf boolean"
PV_SCHEMA = "market string, symbol string, n_days long, drawdown double, liquidity double, suspended boolean"
FV_SCHEMA = "market string, symbol string, debt_ratio double, equity_nonpos boolean, loss_quarters int"
VOL_SCHEMA = "market string, symbol string, as_of date, sigma_ann double, method string"
SYMS = ["A", "B", "C", "D", "E"]


def _score(spark, inst=None, pv=None, fv=(), vol=None, dilution=None):
    """기본: 비금융 주식 A~E, n_days 300, drawdown 0.1~0.5, liquidity 5~1(E가 가장 낮다).

    dilution: (종목, 건수) 목록. None이면 페널티 없이 부른다.
    """
    inst = inst if inst is not None else [(s, "제조", False) for s in SYMS]
    pv = pv if pv is not None else [(s, 300, 0.1 * (i + 1), 5.0 - i) for i, s in enumerate(SYMS)]
    df = risk_score.score(
        spark.createDataFrame([("kr", *r) for r in inst], INST_SCHEMA),
        # pv 행은 (종목, n_days, drawdown, liquidity[, suspended]). suspended를 빼면 거짓
        spark.createDataFrame([("kr", *r, *(() if len(r) == 5 else (False,))) for r in pv], PV_SCHEMA),
        spark.createDataFrame([("kr", *r) for r in fv], FV_SCHEMA),
        None if vol is None else spark.createDataFrame(
            [("kr", s, D_AS_OF, v, "har@1") for s, v in vol], VOL_SCHEMA
        ),
        AS_OF,
        None if dilution is None else spark.createDataFrame(
            [("kr", s, n) for s, n in dilution], "market string, symbol string, dilution_365 long"
        ),
    )
    return df, _by_symbol(df)


def _col(rows, name, syms=SYMS):
    return [getattr(rows[s], name) for s in syms]


def _approx(actual, expected):
    return len(actual) == len(expected) and all(
        (a is None and e is None) or (a is not None and e is not None and abs(a - e) < 1e-9)
        for a, e in zip(actual, expected)
    )


def test_pct_formula_and_ties(spark):
    df = spark.createDataFrame([("g", v, i) for i, v in enumerate([1.0, 2.0, 2.0, 3.0, 4.0, None])],
                               "g string, v double, i int")
    out = [r.p for r in df.select("i", risk_score.pct(F.col("v"), "g").alias("p")).orderBy("i").collect()]
    assert _approx(out, [0, 25, 25, 75, 100, None])


def test_pct_single_value_is_zero(spark):
    df = spark.createDataFrame([("g", 7.0)], "g string, v double")
    assert df.select(risk_score.pct(F.col("v"), "g").alias("p")).first().p == 0


def test_grade_boundaries(spark):
    totals = [0.0, 19.99, 20.0, 40 - 1e-9, 79.99, 80.0, 100.0, None]
    df = spark.createDataFrame([(i, t) for i, t in enumerate(totals)], "i int, total double")
    out = [r.g for r in df.select("i", risk_score.grade_of(F.col("total")).alias("g")).orderBy("i").collect()]
    # 40 - 1e-9: 갈래 평균의 부동소수 오차가 아래 등급으로 떨어지지 않는지
    assert out == [1, 1, 2, 3, 4, 5, 5, None]


def test_pct_average_ties(spark):
    df = spark.createDataFrame([("g", v, i) for i, v in enumerate([1.0, 2.0, 2.0, 3.0, 4.0, None])],
                               "g string, v double, i int")
    out = [r.p for r in df.select("i", risk_score.pct(F.col("v"), "g", average=True).alias("p")).orderBy("i").collect()]
    # 2, 2는 순위 2와 3의 평균 2.5를 받는다
    assert _approx(out, [0, 37.5, 37.5, 75, 100, None])


def test_loss_quarters_uses_average_rank(spark):
    # 흑자 기업(0분기) 셋이 0점에 몰리지 않고 동점 구간의 가운데 백분위를 받는다
    fv = [(s, None, False, n) for s, n in zip(SYMS, [0, 0, 0, 1, 3])]
    _, rows = _score(spark, fv=fv)
    assert _approx(_col(rows, "s_financial"), [25, 25, 25, 75, 100])


def test_without_dilution_counts_event_is_empty(spark):
    _, rows = _score(spark)
    assert _col(rows, "s_event") == [None] * 5


def test_dilution_penalty_tiers_added_to_total(spark):
    base = _by_symbol(_score(spark)[0])
    # A는 행이 없어 0건, B 0건, C 1건, D 2건, E 5건
    _, rows = _score(spark, dilution=[("B", 0), ("C", 1), ("D", 2), ("E", 5)])
    p0, p1, p2 = risk_score.DILUTION_PENALTY["kr"]
    assert _approx(_col(rows, "s_event"), [p0, p0, p1, p2, p2])
    # 페널티는 갈래 순위를 바꾸지 않고 총점에만 더한다
    assert _col(rows, "s_drawdown") == _col(base, "s_drawdown")
    assert _approx([rows[s].total for s in "ABCD"], [base[s].total + p for s, p in zip("ABCD", [p0, p0, p1, p2])])


def test_dilution_penalty_total_capped_at_100(spark):
    # E는 하락·유동성 모두 100점이라 페널티를 더해도 100에서 멈춘다
    _, rows = _score(spark, dilution=[("E", 3)])
    assert rows["E"].total == 100.0 and rows["E"].grade == 5


def test_dilution_penalty_skips_etf_and_insufficient(spark):
    inst = [(s, "제조", s == "E") for s in SYMS] + [("F", "제조", False)]
    pv = [(s, 300, 0.1 * (i + 1), 5.0 - i) for i, s in enumerate(SYMS)] + [("F", 59, 0.5, 1.0)]
    _, rows = _score(spark, inst=inst, pv=pv, dilution=[("E", 2), ("F", 2)])
    assert rows["E"].s_event is None
    assert rows["F"].s_event is None and rows["F"].total is None


def test_market_without_penalty_leaves_event_empty(spark, monkeypatch):
    monkeypatch.setattr(risk_score, "DILUTION_PENALTY", {"us": (0.0, 1.0, 2.0)})
    base = _by_symbol(_score(spark)[0])
    _, rows = _score(spark, dilution=[("C", 2)])
    assert rows["C"].s_event is None and rows["C"].total == base["C"].total


EV_SCHEMA = "market string, symbol string, filed_at date, event_type string, source_id string"


def test_event_counts_window_and_distinct_filings(spark):
    ev = spark.createDataFrame([
        ("kr", "A", D_AS_OF, "dilution", "1"),
        # 같은 공시가 유형 둘로 들어와도 한 건
        ("kr", "A", D_AS_OF - timedelta(days=10), "dilution", "2"),
        ("kr", "A", D_AS_OF - timedelta(days=10), "dilution", "2"),
        # 365일 경계: 364일 전은 들고 365일 전은 빠진다
        ("kr", "A", D_AS_OF - timedelta(days=364), "dilution", "3"),
        ("kr", "A", D_AS_OF - timedelta(days=365), "dilution", "4"),
        ("kr", "A", D_AS_OF + timedelta(days=1), "dilution", "5"),
        ("kr", "A", D_AS_OF, "shelf", "6"),
        ("kr", "B", D_AS_OF, "late_filing", "7"),
    ], EV_SCHEMA)
    out = {r.symbol: r.dilution_365 for r in risk_score.event_counts(ev, AS_OF).collect()}
    assert out == {"A": 3}


def test_liquidity_lower_is_riskier(spark):
    _, rows = _score(spark)
    assert rows["E"].s_liquidity == 100
    assert rows["A"].s_liquidity == 0


def test_financial_sector_ranked_separately(spark):
    inst = [("F1", "금융", False), ("F2", "금융", False), ("A", "제조", False), ("B", "제조", False), ("C", "제조", False)]
    pv = [(s, 300, 0.1, 1.0) for s, _, _ in inst]
    # 연속 적자를 전체 순위로 매기면 F2의 그 백분위가 62.5가 되어 s_financial이 81.25가 된다
    fv = [("F1", 10.0, False, 1), ("F2", 20.0, False, 2), ("A", 1.0, False, 1), ("B", 2.0, False, 2), ("C", 3.0, False, 3)]
    _, rows = _score(spark, inst=inst, pv=pv, fv=fv)
    assert _approx(_col(rows, "s_financial", ["F1", "F2", "A", "B", "C"]), [0, 100, 0, 50, 100])


def test_null_sector_is_ranked_with_non_financials(spark):
    inst = [("A", "제조", False), ("B", "제조", False), ("C", None, False), ("F1", "금융", False)]
    pv = [(s, 300, 0.1, 1.0) for s, _, _ in inst]
    fv = [("A", 1.0, False, None), ("B", 2.0, False, None), ("C", 3.0, False, None), ("F1", 100.0, False, None)]
    _, rows = _score(spark, inst=inst, pv=pv, fv=fv)
    assert rows["C"].s_financial == 100


def test_equity_nonpositive_is_100_and_counted_in_n(spark):
    fv = [("A", 1.0, False, None), ("B", 2.0, False, None), ("C", 3.0, False, None),
          ("D", None, True, None), ("E", None, True, None)]
    _, rows = _score(spark, fv=fv)
    assert _approx(_col(rows, "s_financial"), [0, 25, 50, 100, 100])


def test_debt_ratio_ties_keep_min_rank(spark):
    # 평균 순위는 연속 적자 지표에만 쓴다. 부채비율 동점은 명세서 3.2의 최소 순위 그대로(평균 순위면 37.5)
    fv = [(s, d, False, None) for s, d in zip(SYMS, [1.0, 2.0, 2.0, 3.0, 4.0])]
    _, rows = _score(spark, fv=fv)
    assert _approx(_col(rows, "s_financial"), [0, 25, 25, 75, 100])


def test_financial_with_only_one_submetric(spark):
    fv = [(s, float(i + 1), False, 0 if s != "E" else None) for i, s in enumerate(SYMS)]
    _, rows = _score(spark, fv=fv)
    assert rows["E"].s_financial == 100


def test_stock_without_financial(spark):
    fv = [(s, float(i + 1), False, None) for i, s in enumerate(SYMS[:4])]
    _, rows = _score(spark, fv=fv)
    e = rows["E"]
    assert e.s_financial is None
    assert abs(e.total - (e.s_drawdown + e.s_liquidity) / 2) < 1e-9


def test_total_is_mean_of_four_branches(spark):
    fv = [(s, float(5 - i), False, None) for i, s in enumerate(SYMS)]
    vol = [(s, 0.1 * (i + 1)) for i, s in enumerate(SYMS)]
    _, rows = _score(spark, fv=fv, vol=vol)
    # B: 변동 25, 하락 25, 유동성 25, 재무 75
    assert abs(rows["B"].total - 37.5) < 1e-9


def test_etf_has_no_financial(spark):
    inst = [(s, "제조", s == "E") for s in SYMS]
    fv = [(s, float(i + 1), False, None) for i, s in enumerate(SYMS)]
    vol = [(s, 0.1 * (i + 1)) for i, s in enumerate(SYMS)]
    _, rows = _score(spark, inst=inst, fv=fv, vol=vol)
    e = rows["E"]
    assert e.s_financial is None
    assert abs(e.total - (e.s_vol + e.s_drawdown + e.s_liquidity) / 3) < 1e-9


def test_without_vol_forecast_total_uses_rest(spark):
    fv = [(s, float(i + 1), False, None) for i, s in enumerate(SYMS)]
    _, rows = _score(spark, fv=fv)
    assert _col(rows, "s_vol") == [None] * 5
    # B: 하락 25, 유동성 25, 재무 25
    assert abs(rows["B"].total - 25.0) < 1e-9


def test_vol_forecast_ranked(spark):
    _, rows = _score(spark, vol=[(s, 0.1 * (i + 1)) for i, s in enumerate(SYMS)])
    assert _approx(_col(rows, "s_vol"), [0, 25, 50, 75, 100])


def test_insufficient_excluded_from_n(spark):
    inst = [(s, "제조", False) for s in SYMS + ["F"]]
    pv = [(s, 300, 0.1 * (i + 1), 5.0 - i) for i, s in enumerate(SYMS)] + [("F", 59, 0.99, 0.0)]
    _, rows = _score(spark, inst=inst, pv=pv, fv=[("F", 9.0, False, 9)])
    f = rows["F"]
    assert f.insufficient is True and f.new_listing is True
    assert [f.total, f.grade, f.s_vol, f.s_drawdown, f.s_liquidity, f.s_financial, f.s_event] == [None] * 7
    assert _approx(_col(rows, "s_drawdown"), [0, 25, 50, 75, 100])


def test_no_price_rows_is_insufficient(spark):
    inst = [(s, "제조", False) for s in SYMS + ["G"]]
    _, rows = _score(spark, inst=inst)
    g = rows["G"]
    assert g.insufficient is True and g.new_listing is True and g.suspended is True
    assert [g.total, g.s_drawdown, g.s_liquidity, g.s_event] == [None] * 4


def test_new_listing_flag(spark):
    pv = [(s, 300 if s != "E" else 200, 0.1 * (i + 1), 5.0 - i) for i, s in enumerate(SYMS)]
    _, rows = _score(spark, pv=pv)
    e = rows["E"]
    assert e.new_listing is True and e.insufficient is False
    assert e.total is not None


def test_symbol_not_in_instrument_is_dropped(spark):
    pv = [(s, 300, 0.1 * (i + 1), 5.0 - i) for i, s in enumerate(SYMS)] + [("Z", 300, 0.99, 0.0)]
    _, rows = _score(spark, pv=pv)
    assert "Z" not in rows
    assert _approx(_col(rows, "s_drawdown"), [0, 25, 50, 75, 100])


def test_output_columns(spark):
    df, rows = _score(spark)
    assert df.columns == risk_score.OUT_COLS
    assert {r.method for r in rows.values()} == {"pct4+dil@2"}
    assert {r.as_of for r in rows.values()} == {D_AS_OF}
