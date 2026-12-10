import os

import pytest

# 적재 SQL은 실제 PostgreSQL 문법·제약에 기대므로 DB가 있는 컨테이너 안에서만 돈다
pytestmark = pytest.mark.skipif("POSTGRES_HOST" not in os.environ, reason="PostgreSQL 접속 정보가 없다")

AS_OF = "2026-12-05"
OLD = "2026-10-16"  # AS_OF - 50일, 군집 보관 기간(40일)보다 오래됨
PREV = "2026-10-31"  # AS_OF - 35일, 매월 첫 일요일 배치의 직전 기준일 금요일


@pytest.fixture
def cur():
    from common import pg_connect

    conn = pg_connect()
    try:
        with conn.cursor() as c:
            # 임시 표는 같은 이름의 실제 표보다 먼저 찾아지고 연결이 끝나면 사라진다. 서비스 DB의 batch_*를 건드리지 않는다
            c.execute("CREATE TEMP TABLE batch_instrument (id serial PRIMARY KEY, market text, symbol text)")
            c.execute("CREATE TEMP TABLE batch_cluster (instrument_id int, as_of date, cluster_id varchar(60), "
                      "cluster_name varchar(100), method varchar(30), role varchar(10) NOT NULL DEFAULT 'core', "
                      "parent_id varchar(60), parent_name varchar(100), fit double precision, cap_krw double precision, "
                      "UNIQUE (instrument_id, as_of))")
            c.execute("CREATE TEMP TABLE stg_cluster_kr (market text, symbol text, as_of date, cluster_id text, "
                      "cluster_name text, method text, role text, parent_id text, parent_name text, fit double precision, "
                      "cap_krw double precision)")
            c.execute("CREATE TEMP TABLE batch_cluster_meta (id serial, as_of date, node_id varchar(60), kind varchar(10), "
                      "parent_id varchar(60), name varchar(100), hub varchar(30), cohesion double precision, "
                      "lift double precision, size_kr int, size_us int, top text, links text, near text, UNIQUE (as_of, node_id))")
            c.execute("CREATE TEMP TABLE stg_cluster_meta (as_of date, node_id text, kind text, parent_id text, name text, "
                      "hub text, cohesion double precision, lift double precision, size_kr int, size_us int, top text, links text, "
                      "near text)")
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

    cur.execute("INSERT INTO batch_cluster SELECT id, %s, 'g-3', '옛 이름', 'cluster@2' FROM batch_instrument "
                "WHERE symbol = 'A'", [OLD])
    cur.execute("INSERT INTO stg_cluster_kr VALUES ('kr', 'A', %s, 'g-7', '반도체 · A', 'cluster@2', 'core', 'gp-1', '반도체', "
                "0.4, 3.5e14)", [AS_OF])
    assert _merge_as_of(cur, "batch_cluster", "stg_cluster_kr", CLUSTER_COLS, "kr", AS_OF) == (1, 1)
    cur.execute("SELECT i.symbol, c.as_of::text, c.cluster_id, c.fit, c.cap_krw FROM batch_cluster c "
                "JOIN batch_instrument i ON i.id = c.instrument_id")
    assert cur.fetchall() == [("A", AS_OF, "g-7", 0.4, 3.5e14)]


def test_previous_month_kept_for_joint_as_of(cur):
    # 군집 기준일은 28일이나 35일 간격이다. 한 시장만 적재된 달에 두 시장 공통 기준일(직전 달)이 남아 있어야 한다
    from load_service_db import CLUSTER_COLS, CLUSTER_KEEP_DAYS, _merge_as_of, _merge_candidates, _merge_meta

    cur.execute("INSERT INTO batch_cluster SELECT id, %s, 'g-3', '전달', 'cluster@2' FROM batch_instrument "
                "WHERE symbol = 'A'", [PREV])
    cur.execute("INSERT INTO batch_cluster_meta (as_of, node_id, kind, name, size_kr, size_us, top) VALUES "
                "(%s, 'g-3', 'theme', '전달', 1, 0, '')", [PREV])
    _candidate(cur, "g-3", PREV, "A", 1)
    cur.execute("INSERT INTO stg_cluster_kr VALUES ('kr', 'A', %s, 'g-3', '이번 달', 'cluster@2', 'core', NULL, NULL)",
                [AS_OF])
    cur.execute("INSERT INTO stg_cluster_candidate_kr VALUES ('kr', 'A', %s, 'g-3', 1)", [AS_OF])
    assert _merge_as_of(cur, "batch_cluster", "stg_cluster_kr", CLUSTER_COLS, "kr", AS_OF,
                        keep_days=CLUSTER_KEEP_DAYS)[1] == 0
    assert _merge_candidates(cur, "stg_cluster_candidate_kr", "kr", AS_OF)[1] == 0
    assert _merge_meta(cur, "stg_cluster_meta", AS_OF)[1] == 0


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


def test_cluster_load_writes_role_and_parent(cur):
    from load_service_db import CLUSTER_COLS, _merge_as_of

    cur.execute("INSERT INTO stg_cluster_kr VALUES ('kr', 'A', %s, 'g-3', '반도체 · A', 'cluster@2', 'hub', 'gp-1', "
                "'반도체 · A'), ('kr', 'B', %s, 'g-3', '반도체 · A', 'cluster@2', 'weak', 'gp-1', '반도체 · A')",
                [AS_OF, AS_OF])
    _merge_as_of(cur, "batch_cluster", "stg_cluster_kr", CLUSTER_COLS, "kr", AS_OF)
    cur.execute("SELECT i.symbol, c.cluster_id, c.role, c.parent_id FROM batch_cluster c "
                "JOIN batch_instrument i ON i.id = c.instrument_id ORDER BY 1")
    assert cur.fetchall() == [("A", "g-3", "hub", "gp-1"), ("B", "g-3", "weak", "gp-1")]


def test_meta_replaced_same_as_of(cur):
    # 설계 5.5: 트리 노드는 as_of마다 통째로 바꾼다. 시장마다 두 번 불려도 결과가 같다
    from load_service_db import _merge_meta

    cur.execute("INSERT INTO batch_cluster_meta (as_of, node_id, kind, name, size_kr, size_us, top) VALUES "
                "(%s, 'g-9', 'theme', '옛', 1, 0, ''), (%s, 'g-1', 'theme', '아주 옛', 1, 0, '')", [AS_OF, OLD])
    cur.execute("INSERT INTO stg_cluster_meta VALUES (%s, 'gp-1', 'parent', NULL, '상위', 'kr:A', NULL, NULL, 2, 0, 'kr:A', NULL, "
                "NULL),"
                " (%s, 'g-3', 'industry', 'gp-1', '하위', 'kr:A', 0.3, 4.2, 2, 0, 'kr:A,kr:B', '0-1:0.512', 'g-5:0.210')",
                [AS_OF, AS_OF])
    assert _merge_meta(cur, "stg_cluster_meta", AS_OF) == (2, 2)
    assert _merge_meta(cur, "stg_cluster_meta", AS_OF) == (2, 2)
    cur.execute("SELECT node_id, parent_id, links, near FROM batch_cluster_meta ORDER BY 1")
    assert cur.fetchall() == [("g-3", "gp-1", "0-1:0.512", "g-5:0.210"), ("gp-1", None, None, None)]


def test_orphan_candidates_counted(spark):
    # 후보는 같은 as_of 군집의 핵심 소속이어야 한다. 아니면 큐레이션이 다른 실행의 후보를 이 군집 ID로 읽는다
    from load_service_db import orphan_candidates

    clusters = spark.createDataFrame([("g-1", "A", "core"), ("g-1", "B", "weak")], "cluster_id string, symbol string, role string")
    ok = spark.createDataFrame([("g-1", "A")], "cluster_id string, symbol string")
    bad = spark.createDataFrame([("g-1", "A"), ("g-2", "C"), ("g-1", "B")], "cluster_id string, symbol string")
    assert orphan_candidates(clusters, ok) == 0
    assert orphan_candidates(clusters, bad) == 2
