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
    assert _merge_sentiment(cur, "stg_market_sentiment_kr", "kr") == 2
    # 거시 원천이 과거 값을 고치면 다음 회차가 같은 날짜를 새 값으로 덮는다
    _stage(cur, [("2026-11-24", 10.0), ("2026-11-25", 30.0), ("2026-11-26", 40.0)])
    assert _merge_sentiment(cur, "stg_market_sentiment_kr", "kr") == 3
    cur.execute("SELECT date::text, score, s_junk FROM batch_market_sentiment ORDER BY date")
    assert cur.fetchall() == [("2026-11-24", 10.0, None), ("2026-11-25", 30.0, None), ("2026-11-26", 40.0, None)]


def test_merge_deletes_dates_missing_from_gold(cur):
    from load_service_db import _merge_sentiment

    cur.execute("INSERT INTO batch_market_sentiment (market, date, score) VALUES ('us', '2026-11-24', 1.0)")
    _stage(cur, [("2026-11-24", 10.0), ("2026-11-25", 20.0), ("2026-11-26", 30.0)])
    _merge_sentiment(cur, "stg_market_sentiment_kr", "kr")
    # 매일 전 기간을 다시 계산하므로, 원천이 늦어져 gold에서 빠진 날짜는 서비스에서도 빠져야 한다
    _stage(cur, [("2026-11-25", 20.0), ("2026-11-26", 30.0)])
    _merge_sentiment(cur, "stg_market_sentiment_kr", "kr")
    cur.execute("SELECT market, date::text FROM batch_market_sentiment ORDER BY market, date")
    assert cur.fetchall() == [("kr", "2026-11-25"), ("kr", "2026-11-26"), ("us", "2026-11-24")]


def test_merge_keeps_rows_when_gold_is_empty(cur):
    from load_service_db import _merge_sentiment

    _stage(cur, [("2026-11-24", 10.0)])
    _merge_sentiment(cur, "stg_market_sentiment_kr", "kr")
    _stage(cur, [])
    assert _merge_sentiment(cur, "stg_market_sentiment_kr", "kr") == 0
    cur.execute("SELECT count(*) FROM batch_market_sentiment")
    assert cur.fetchone() == (1,)
