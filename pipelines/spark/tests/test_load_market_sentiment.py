import os

import pytest

# 적재 SQL은 실제 PostgreSQL 문법·제약에 기대므로 DB가 있는 컨테이너 안에서만 돈다
pytestmark = pytest.mark.skipif("POSTGRES_HOST" not in os.environ, reason="PostgreSQL 접속 정보가 없다")

COLS = """score float8, score_5d float8, s_momentum float8, s_strength float8, s_breadth float8,
    s_volatility float8, s_junk float8, s_safe_haven float8, method text"""


@pytest.fixture
def cur():
    from common import pg_connect

    conn = pg_connect()
    try:
        with conn.cursor() as c:
            # 임시 표는 같은 이름의 실제 표보다 먼저 찾아진다. 서비스 DB의 batch_market_sentiment를 건드리지 않는다
            c.execute(f"CREATE TEMP TABLE batch_market_sentiment (market text, date date, {COLS}, UNIQUE (market, date))")
            c.execute(f"CREATE TEMP TABLE stg_market_sentiment_kr (market text, date date, {COLS})")
            yield c
    finally:
        conn.rollback()
        conn.close()


def _stage(cur, rows):
    cur.execute("DELETE FROM stg_market_sentiment_kr")
    for date, score in rows:
        cur.execute("INSERT INTO stg_market_sentiment_kr (market, date, score, s_junk, method) "
                    "VALUES ('kr', %s, %s, NULL, 'sent@1')", [date, score])


def test_merge_upserts_by_market_date(cur):
    from load_service_db import _merge_sentiment

    _stage(cur, [("2026-11-24", 10.0), ("2026-11-25", 20.0)])
    assert _merge_sentiment(cur, "stg_market_sentiment_kr") == 2
    # 거시 원천이 과거 값을 고치면 다음 회차가 같은 날짜를 새 값으로 덮는다
    _stage(cur, [("2026-11-25", 30.0), ("2026-11-26", 40.0)])
    assert _merge_sentiment(cur, "stg_market_sentiment_kr") == 2
    cur.execute("SELECT date::text, score, s_junk FROM batch_market_sentiment ORDER BY date")
    assert cur.fetchall() == [("2026-11-24", 10.0, None), ("2026-11-25", 30.0, None), ("2026-11-26", 40.0, None)]
