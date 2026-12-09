from datetime import date, timedelta

import pandas as pd
import pytest
from pyspark.sql import Row

import cluster

PRICE_SCHEMA = "market string, symbol string, date date, close double, volume long, value double"


def test_as_of_friday_uses_earlier_market():
    # 설계 5.1: 두 시장 모두 데이터가 있는 마지막 금요일. 미국이 하루 늦게 들어온 주는 그 전 금요일로 당긴다
    assert cluster.as_of_friday(date(2026, 12, 4), date(2026, 12, 3)) == date(2026, 11, 27)
    assert cluster.as_of_friday(date(2026, 12, 5), date(2026, 12, 4)) == date(2026, 12, 4)
    assert cluster.as_of_friday(date(2026, 12, 7), date(2026, 12, 8)) == date(2026, 12, 4)


def test_weekly_closes_takes_last_trading_day(spark):
    rows = [
        ("kr", "A", date(2026, 11, 13), 90.0, 100, 1.0),    # 창 밖 주
        ("kr", "A", date(2026, 11, 16), 100.0, 100, 1.0),
        ("kr", "A", date(2026, 11, 26), 110.0, 100, 1.0),
        ("kr", "A", date(2026, 11, 27), 120.0, 0, 0.0),     # 거래량 0 자리표시 행은 종가로 쓰지 않는다
    ]
    prices = spark.createDataFrame(rows, PRICE_SCHEMA)
    got = cluster.weekly_closes(prices, spark.createDataFrame([("A",)], "symbol string"), date(2026, 11, 27), 2)
    assert sorted((r.week, r.close) for r in got.collect()) == [(date(2026, 11, 20), 100.0), (date(2026, 11, 27), 110.0)]


def test_weekly_closes_window_length(spark):
    as_of = date(2026, 11, 27)
    rows = [("kr", "A", as_of - timedelta(weeks=i), 100.0 + i, 100, 1.0) for i in range(200)]
    got = cluster.weekly_closes(spark.createDataFrame(rows, PRICE_SCHEMA), spark.createDataFrame([("A",)], "symbol string"), as_of)
    weeks = sorted(r.week for r in got.collect())
    assert len(weeks) == cluster.WEEKS + 1 and weeks[-1] == as_of


def test_members_by_market():
    # 설계 5.5: 합동 결과를 종목의 시장대로 두 파티션에 나눠 쓴다. 한쪽이 비어도 두 키를 모두 준다
    m = pd.DataFrame({"market": ["kr", "kr", "us"], "symbol": ["005930", "000660", "MU"]})
    parts = cluster.members_by_market(m)
    assert list(parts["kr"].symbol) == ["005930", "000660"] and list(parts["us"].symbol) == ["MU"]
    assert len(cluster.members_by_market(m[m.market == "kr"])["us"]) == 0


def test_prev_numbers_core_only():
    # 약한 소속은 경계에서 흔들려 번호 결정에 넣지 않는다(설계 5.3의 7번)
    rows = [Row(market="kr", symbol="000660", cluster_id="g-7", parent_id="gp-2", role="hub", method="cluster@2"),
            Row(market="us", symbol="MU", cluster_id="g-7", parent_id="gp-2", role="weak", method="cluster@2")]
    assert cluster.prev_numbers(rows) == ({"kr:000660": 7}, {"kr:000660": 2})


def test_cluster_targets_drop_etf_and_us_investment_companies(spark):
    # SEC는 폐쇄형 펀드·BDC 같은 투자회사에 SIC를 주지 않아 업종 코드가 빈 문자열이다(2026-12-07 미국 380종목)
    inst = spark.createDataFrame(
        [("A", False, ""), ("B", False, "3674"), ("C", False, None), ("D", True, "3674")],
        "symbol string, is_etf boolean, industry_code string")
    assert sorted(r.symbol for r in cluster.cluster_targets(inst, "us").collect()) == ["B", "C"]
    assert sorted(r.symbol for r in cluster.cluster_targets(inst, "kr").collect()) == ["A", "B", "C"]


def test_empty_adr_table_fails(spark):
    with pytest.raises(ValueError):
        cluster.adr_symbols(spark.createDataFrame([], "us_symbol string, kr_symbol string"))
    table = spark.createDataFrame([("TSM", "005930")], "us_symbol string, kr_symbol string")
    assert cluster.adr_symbols(table) == ["TSM"]


def test_plain_gives_python_types():
    # Spark의 pickle 역직렬화가 numpy 스칼라를 받지 못해 트리 노드 쓰기가 멈췄다(2026-12-07 monthly_cluster)
    import numpy as np
    got = [cluster._plain(v) for v in (np.float64(0.31), np.str_("g-1"), np.int64(3), np.float32("nan"), None, "x")]
    assert got == [0.31, "g-1", 3, None, None, "x"]
    assert [type(v) for v in got[:3]] == [float, str, int]


INST_SCHEMA = "symbol string, is_etf boolean, asset_class string"


def test_etf_targets_equity_non_broad_only(spark):
    # 결정(2026-12-08): 시장 전체 지수 ETF와 채권·원자재 ETF는 대체 묶음에 남는다
    inst = spark.createDataFrame([("A", False, "equity"), ("SOXX", True, "equity"), ("SPY", True, "equity"),
                                  ("TLT", True, "bond"), ("GLD", True, "commodity")], INST_SCHEMA)
    category = spark.createDataFrame([("us", "SOXX", "false"), ("us", "SPY", "true"), ("us", "TLT", "false"),
                                      ("us", "GLD", "false")], "market string, symbol string, broad string")
    assert sorted(r.symbol for r in cluster.etf_targets(inst, category).collect()) == ["SOXX"]


def test_etf_targets_require_broad_column(spark):
    # HDFS ref의 분류표가 옛것이면 조용히 모든 ETF를 붙이거나 빼지 않고 멈춘다
    inst = spark.createDataFrame([("SOXX", True, "equity")], INST_SCHEMA)
    category = spark.createDataFrame([("us", "SOXX")], "market string, symbol string")
    with pytest.raises(ValueError, match="broad"):
        cluster.etf_targets(inst, category)


def test_prev_numbers_ignore_etf_role():
    # ETF는 군집 번호를 물려받는 데 쓰지 않는다
    rows = [Row(market="kr", symbol="000660", cluster_id="g-7", parent_id="gp-2", role="hub", method="cluster@2"),
            Row(market="us", symbol="SOXX", cluster_id="g-7", parent_id="gp-2", role="etf", method="cluster@2")]
    assert cluster.prev_numbers(rows) == ({"kr:000660": 7}, {"kr:000660": 2})
