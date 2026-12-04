import os

import pytest

# 적재 SQL은 실제 PostgreSQL 문법·제약에 기대므로 DB가 있는 컨테이너 안에서만 돈다
pytestmark = pytest.mark.skipif("POSTGRES_HOST" not in os.environ, reason="PostgreSQL 접속 정보가 없다")

AS_OF = "2026-12-05"
OLD = "2026-10-26"  # AS_OF - 40일


@pytest.fixture
def cur():
    from common import pg_connect

    conn = pg_connect()
    try:
        with conn.cursor() as c:
            # 임시 표는 같은 이름의 실제 표보다 먼저 찾아지고 연결이 끝나면 사라진다. 서비스 DB의 batch_*를 건드리지 않는다
            c.execute("CREATE TEMP TABLE batch_instrument (id serial PRIMARY KEY, market text, symbol text)")
            c.execute("CREATE TEMP TABLE batch_cluster (instrument_id int, as_of date, cluster_id varchar(60), "
                      "cluster_name varchar(100), method varchar(30), UNIQUE (instrument_id, as_of))")
            c.execute("CREATE TEMP TABLE stg_cluster_kr (market text, symbol text, as_of date, cluster_id text, "
                      "cluster_name text, method text)")
            c.execute("CREATE TEMP TABLE batch_cluster_candidate (cluster_id varchar(60), as_of date, instrument_id int, "
                      "rank smallint, UNIQUE (cluster_id, as_of, instrument_id))")
            c.execute("CREATE TEMP TABLE stg_cluster_candidate_kr (market text, symbol text, as_of date, cluster_id text, "
                      "rank int)")
            c.execute("INSERT INTO batch_instrument (market, symbol) VALUES ('kr', 'A'), ('kr', 'B'), ('us', 'C')")
            yield c
    finally:
        conn.rollback()
        conn.close()


def _candidate(cur, cluster_id, as_of, symbol, rank):
    cur.execute("INSERT INTO batch_cluster_candidate (cluster_id, as_of, instrument_id, rank) "
                "SELECT %s, %s, id, %s FROM batch_instrument WHERE symbol = %s", [cluster_id, as_of, rank, symbol])


def _candidate_rows(cur):
    cur.execute("SELECT c.cluster_id, c.as_of::text, i.symbol, c.rank FROM batch_cluster_candidate c "
                "JOIN batch_instrument i ON i.id = c.instrument_id ORDER BY 1, 2, 3")
    return cur.fetchall()


def test_cluster_rows_upsert_and_old_deleted(cur):
    from load_service_db import CLUSTER_COLS, _merge_as_of

    cur.execute("INSERT INTO batch_cluster SELECT id, %s, 'kr-3', '옛 이름', 'cluster@1' FROM batch_instrument "
                "WHERE symbol = 'A'", [OLD])
    cur.execute("INSERT INTO stg_cluster_kr VALUES ('kr', 'A', %s, 'kr-7', '반도체 · A', 'cluster@1')", [AS_OF])
    assert _merge_as_of(cur, "batch_cluster", "stg_cluster_kr", CLUSTER_COLS, "kr", AS_OF) == (1, 1)
    cur.execute("SELECT i.symbol, c.as_of::text, c.cluster_id FROM batch_cluster c "
                "JOIN batch_instrument i ON i.id = c.instrument_id")
    assert cur.fetchall() == [("A", AS_OF, "kr-7")]


def test_candidates_replace_same_as_of(cur):
    from load_service_db import _merge_candidates

    _candidate(cur, "kr-7", AS_OF, "B", 1)
    _candidate(cur, "kr-7", OLD, "B", 1)
    cur.execute("INSERT INTO stg_cluster_candidate_kr VALUES ('kr', 'A', %s, 'kr-7', 1)", [AS_OF])
    assert _merge_candidates(cur, "stg_cluster_candidate_kr", "kr", AS_OF) == (1, 2)
    assert _candidate_rows(cur) == [("kr-7", AS_OF, "A", 1)]


def test_candidates_other_market_untouched(cur):
    from load_service_db import _merge_candidates

    _candidate(cur, "us-1", AS_OF, "C", 1)
    _candidate(cur, "us-1", OLD, "C", 1)
    cur.execute("INSERT INTO stg_cluster_candidate_kr VALUES ('kr', 'A', %s, 'kr-7', 1)", [AS_OF])
    _merge_candidates(cur, "stg_cluster_candidate_kr", "kr", AS_OF)
    rows = _candidate_rows(cur)
    assert ("us-1", AS_OF, "C", 1) in rows and ("us-1", OLD, "C", 1) in rows
