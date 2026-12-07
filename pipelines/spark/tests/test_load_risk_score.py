import os

import pytest

# 적재 SQL은 실제 PostgreSQL 문법·제약에 기대므로 DB가 있는 컨테이너 안에서만 돈다
pytestmark = pytest.mark.skipif("POSTGRES_HOST" not in os.environ, reason="PostgreSQL 접속 정보가 없다")

AS_OF = "2026-12-01"
OLD = "2026-10-22"  # AS_OF - 40일
SCORE_COLS = """total float8, grade smallint, s_vol float8, s_drawdown float8, s_liquidity float8,
    s_financial float8, s_event float8, new_listing boolean, insufficient boolean, suspended boolean, method text"""

FUND_COLS = """per float8, pbr float8, per_sector_pct float8, per_5y_pct float8, pbr_sector_pct float8,
    pbr_5y_pct float8, op_income_yoy float8, ma200_gap float8, ma200_days int"""


@pytest.fixture
def cur():
    from common import pg_connect

    conn = pg_connect()
    try:
        with conn.cursor() as c:
            # 임시 표는 같은 이름의 실제 표보다 먼저 찾아지고 연결이 끝나면 사라진다. 서비스 DB의 batch_*를 건드리지 않는다
            c.execute("CREATE TEMP TABLE batch_instrument (id serial PRIMARY KEY, market text, symbol text)")
            c.execute(f"CREATE TEMP TABLE batch_risk_score (instrument_id int, as_of date, {SCORE_COLS}, "
                      "UNIQUE (instrument_id, as_of))")
            c.execute(f"CREATE TEMP TABLE stg_risk_score_kr (market text, symbol text, as_of date, {SCORE_COLS})")
            c.execute(f"CREATE TEMP TABLE batch_fundamentals (instrument_id int, as_of date, {FUND_COLS}, "
                      "UNIQUE (instrument_id, as_of))")
            c.execute(f"CREATE TEMP TABLE stg_fundamentals_kr (market text, symbol text, as_of date, {FUND_COLS})")
            c.execute("INSERT INTO batch_instrument (market, symbol) VALUES ('kr', 'A'), ('kr', 'B'), ('us', 'C')")
            yield c
    finally:
        conn.rollback()
        conn.close()


def _score_row(cur, symbol, as_of, total):
    cur.execute(
        "INSERT INTO batch_risk_score (instrument_id, as_of, total, method) "
        "SELECT id, %s, %s, 'pct4@1' FROM batch_instrument WHERE symbol = %s",
        [as_of, total, symbol],
    )


def _stage(cur, symbol, total):
    cur.execute("DELETE FROM stg_risk_score_kr")
    cur.execute(
        "INSERT INTO stg_risk_score_kr (market, symbol, as_of, total, grade, new_listing, insufficient, method) "
        "VALUES ('kr', %s, %s, %s, 3, false, false, 'pct4@1')",
        [symbol, AS_OF, total],
    )


def _rows(cur):
    cur.execute(
        "SELECT i.symbol, r.as_of::text, r.total FROM batch_risk_score r "
        "JOIN batch_instrument i ON i.id = r.instrument_id ORDER BY 1, 2"
    )
    return cur.fetchall()


def test_merge_deletes_old_and_dropped_rows_only_in_this_market(cur):
    from load_service_db import RISK_SCORE_COLS, _merge_as_of

    _score_row(cur, "A", OLD, 1.0)
    _score_row(cur, "C", OLD, 1.0)
    # B는 같은 as_of에 이미 들어가 있었지만 이번 gold에서는 빠졌다(유니버스 이탈)
    _score_row(cur, "B", AS_OF, 1.0)
    _stage(cur, "A", 50.0)
    assert _merge_as_of(cur, "batch_risk_score", "stg_risk_score_kr", RISK_SCORE_COLS, "kr", AS_OF) == (1, 2)
    assert _rows(cur) == [("A", AS_OF, 50.0), ("C", OLD, 1.0)]


def test_merge_same_as_of_twice_overwrites(cur):
    from load_service_db import RISK_SCORE_COLS, _merge_as_of

    _stage(cur, "A", 50.0)
    _merge_as_of(cur, "batch_risk_score", "stg_risk_score_kr", RISK_SCORE_COLS, "kr", AS_OF)
    _stage(cur, "A", 60.0)
    _merge_as_of(cur, "batch_risk_score", "stg_risk_score_kr", RISK_SCORE_COLS, "kr", AS_OF)
    assert _rows(cur) == [("A", AS_OF, 60.0)]


def test_fundamentals_merge_same_rules(cur):
    from load_service_db import FUNDAMENTALS_COLS, _merge_as_of

    def stage(symbol, per):
        cur.execute("DELETE FROM stg_fundamentals_kr")
        cur.execute("INSERT INTO stg_fundamentals_kr (market, symbol, as_of, per, ma200_days) VALUES ('kr', %s, %s, %s, 3)",
                    [symbol, AS_OF, per])

    def rows():
        cur.execute("SELECT i.symbol, f.as_of::text, f.per FROM batch_fundamentals f "
                    "JOIN batch_instrument i ON i.id = f.instrument_id ORDER BY 1, 2")
        return cur.fetchall()

    cur.execute("INSERT INTO batch_fundamentals (instrument_id, as_of, per) SELECT id, %s, 1 FROM batch_instrument "
                "WHERE symbol IN ('A', 'C')", [OLD])
    cur.execute("INSERT INTO batch_fundamentals (instrument_id, as_of, per) SELECT id, %s, 1 FROM batch_instrument "
                "WHERE symbol = 'B'", [AS_OF])
    stage("A", 10.0)
    assert _merge_as_of(cur, "batch_fundamentals", "stg_fundamentals_kr", FUNDAMENTALS_COLS, "kr", AS_OF) == (1, 2)
    stage("A", 12.0)
    _merge_as_of(cur, "batch_fundamentals", "stg_fundamentals_kr", FUNDAMENTALS_COLS, "kr", AS_OF)
    assert rows() == [("A", AS_OF, 12.0), ("C", OLD, 1.0)]


REC_COLS = """total float8, s_trend float8, s_momentum float8, s_earnings float8, s_value float8, ema boolean,
    situations text, method text"""


def test_recommend_reload_same_as_of_with_value(cur):
    from load_service_db import RECOMMEND_SCORE_COLS, _merge_as_of

    cur.execute(f"CREATE TEMP TABLE batch_recommend_score (instrument_id int, as_of date, {REC_COLS}, "
                "UNIQUE (instrument_id, as_of))")
    cur.execute(f"CREATE TEMP TABLE stg_recommend_score_kr (market text, symbol text, as_of date, {REC_COLS})")

    def stage(rows):
        cur.execute("DELETE FROM stg_recommend_score_kr")
        for symbol, s_value in rows:
            cur.execute("INSERT INTO stg_recommend_score_kr (market, symbol, as_of, total, s_value, ema, method) "
                        "VALUES ('kr', %s, %s, 60, %s, false, 'rec4@1')", [symbol, AS_OF, s_value])
        return _merge_as_of(cur, "batch_recommend_score", "stg_recommend_score_kr", RECOMMEND_SCORE_COLS, "kr", AS_OF)

    stage([("A", 70.0), ("B", 30.0)])
    # 같은 as_of를 다시 넣으면 그날 gold에서 빠진 B는 지운다
    assert stage([("A", 75.0)]) == (1, 1)
    cur.execute("SELECT i.symbol, r.s_value FROM batch_recommend_score r JOIN batch_instrument i ON i.id = r.instrument_id")
    assert cur.fetchall() == [("A", 75.0)]
