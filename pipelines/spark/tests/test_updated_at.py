"""서비스 원본의 변경 시각과 변경분 색인(명세서 2.7, 4.2)."""
import os
import uuid

import pytest

# 병합 SQL은 실제 PostgreSQL 문법·제약에 기대므로 DB가 있는 컨테이너 안에서만 돈다
pytestmark = pytest.mark.skipif("POSTGRES_HOST" not in os.environ, reason="PostgreSQL 접속 정보가 없다")

INST = """market text, symbol text, currency text, name text, exchange text, sector text, is_etf boolean, asset_class text,
    risk_bucket text, leveraged boolean, listed_at date"""


@pytest.fixture
def conn():
    from common import pg_connect

    c = pg_connect()
    try:
        with c.cursor() as cur:
            # 임시 표가 같은 이름의 실제 표보다 먼저 찾아진다. index_disclosure가 rollback을 하므로 여기서 커밋해 두고,
            # 임시 표는 연결이 끝나면 사라진다
            cur.execute(f"""CREATE TEMP TABLE batch_instrument (id serial PRIMARY KEY, {INST}, active boolean DEFAULT true,
                updated_at timestamptz NOT NULL DEFAULT now(), UNIQUE (market, symbol))""")
            cur.execute(f"CREATE TEMP TABLE stg_i ({INST})")
            cur.execute("""CREATE TEMP TABLE batch_disclosure (id serial, instrument_id int, filed_at timestamptz, form text,
                title text, event_type text, source_id text, url text, updated_at timestamptz NOT NULL DEFAULT now(),
                UNIQUE (instrument_id, source_id))""")
            cur.execute("""CREATE TEMP TABLE stg_d (market text, symbol text, filed_at date, form text, title text,
                event_type text, source_id text, url text)""")
            cur.execute("INSERT INTO stg_i (market, symbol, currency, name) VALUES ('kr', 'A', 'KRW', '가'), ('kr', 'B', 'KRW', '나')")
            cur.execute("INSERT INTO batch_instrument (market, symbol, currency, name) SELECT market, symbol, currency, name FROM stg_i")
            cur.execute("""INSERT INTO stg_d VALUES ('kr', 'A', current_date - 3, '보고서', '제목 1', NULL, '1', NULL),
                ('kr', 'B', current_date - 3, '보고서', '제목 2', NULL, '2', NULL)""")
        c.commit()
        yield c
    finally:
        c.rollback()
        c.close()


def _age(conn, table):
    # 한 트랜잭션 안의 now()는 같으므로, 병합 전 시각을 과거로 밀어 두고 바뀐 행을 가린다
    with conn.cursor() as cur:
        cur.execute(f"UPDATE {table} SET updated_at = '2000-01-01'")


def _touched(conn, table, key):
    with conn.cursor() as cur:
        cur.execute(f"SELECT {key} FROM {table} WHERE updated_at > '2000-01-02' ORDER BY 1")
        return [r[0] for r in cur.fetchall()]


def test_merge_instrument_touches_only_changed_rows(conn):
    from load_service_db import _merge_instrument

    with conn.cursor() as cur:
        # leveraged·is_etf처럼 양쪽이 비어 있는 열은 같은 것으로 본다
        _age(conn, "batch_instrument")
        assert _merge_instrument(cur, "stg_i", "kr") == (0, 0)
        assert _touched(conn, "batch_instrument", "symbol") == []
        cur.execute("UPDATE stg_i SET name = '새 이름' WHERE symbol = 'A'")
        cur.execute("DELETE FROM stg_i WHERE symbol = 'B'")
        # 이름이 바뀐 종목과 유니버스에서 빠진 종목
        assert _merge_instrument(cur, "stg_i", "kr") == (1, 1)
        assert _touched(conn, "batch_instrument", "symbol") == ["A", "B"]
        # 이미 꺼진 종목은 다시 건드리지 않고, 돌아오면 바뀐 것으로 본다
        _age(conn, "batch_instrument")
        assert _merge_instrument(cur, "stg_i", "kr") == (0, 0)
        cur.execute("INSERT INTO stg_i (market, symbol, currency, name) VALUES ('kr', 'B', 'KRW', '나')")
        assert _merge_instrument(cur, "stg_i", "kr") == (1, 0)
        assert _touched(conn, "batch_instrument", "symbol") == ["B"]


def test_merge_disclosure_touches_only_changed_rows(conn):
    from load_service_db import _merge_disclosure

    with conn.cursor() as cur:
        assert _merge_disclosure(cur, "stg_d", "kr") == 2
        _age(conn, "batch_disclosure")
        assert _merge_disclosure(cur, "stg_d", "kr") == 0
        assert _touched(conn, "batch_disclosure", "source_id") == []
        # 비어 있던 유형이 채워지는 것도 변경이다(이벤트가 공시보다 늦게 잡히는 경우)
        cur.execute("UPDATE stg_d SET event_type = 'dilution' WHERE source_id = '2'")
        assert _merge_disclosure(cur, "stg_d", "kr") == 1
        assert _touched(conn, "batch_disclosure", "source_id") == ["2"]


@pytest.fixture
def es(monkeypatch):
    from elasticsearch import Elasticsearch

    import index_es

    client = Elasticsearch(os.environ.get("ELASTICSEARCH_URL", "http://127.0.0.1:9200"))
    if not client.ping():
        pytest.skip("Elasticsearch가 떠 있지 않다")
    alias = f"test-disclosure-{uuid.uuid4().hex[:8]}"
    # 새 색인 이름은 초 단위라 연달아 만들면 겹친다. Docker 시계가 뒤로 가기도 해서 기다리는 대신 이름을 따로 준다
    publish = index_es.publish
    monkeypatch.setattr(index_es, "publish", lambda *a, **k: publish(*a, **k, stamp=uuid.uuid4().hex[:8]))
    yield client, alias
    for name in client.indices.get(index=f"{alias}-*", allow_no_indices=True):
        client.indices.delete(index=name)


def _load(conn):
    from load_service_db import _merge_disclosure

    with conn.cursor() as cur:
        _merge_disclosure(cur, "stg_d", "kr")
    conn.commit()


def _sql(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()


def test_index_disclosure_sends_only_changes(conn, es):
    import index_es

    client, alias = es
    _load(conn)
    assert index_es.index_disclosure(client, conn, alias=alias) == {"mode": "full", "docs": 2, "db": 2, "es": 2}
    first = list(client.indices.get_alias(name=alias))
    # 같은 내용을 다시 적재하면 넣을 것이 없다
    _load(conn)
    assert index_es.index_disclosure(client, conn, alias=alias) == {"mode": "changed", "docs": 0, "db": 2, "es": 2}

    _sql(conn, "UPDATE stg_d SET title = '고친 제목' WHERE source_id = '1'")
    _sql(conn, "INSERT INTO stg_d VALUES ('kr', 'A', current_date, '보고서', '새 공시', NULL, '3', NULL)")
    _load(conn)
    assert index_es.index_disclosure(client, conn, alias=alias) == {"mode": "changed", "docs": 2, "db": 3, "es": 3}
    assert client.get(index=alias, id="kr:A:1")["_source"]["title"] == "고친 제목"
    assert list(client.indices.get_alias(name=alias)) == first  # 색인을 새로 만들지 않았다

    full = index_es.index_disclosure(client, conn, full=True, alias=alias)
    assert full == {"mode": "full", "docs": 3, "db": 3, "es": 3}
    assert list(client.indices.get_alias(name=alias)) != first


def test_index_disclosure_drops_expired(conn, es):
    import index_es

    client, alias = es
    _load(conn)
    index_es.index_disclosure(client, conn, alias=alias)
    # 하루가 지나 1년 창을 벗어난 공시: DB 조건에서 빠지고 색인에서도 지워진다
    _sql(conn, "UPDATE batch_disclosure SET filed_at = now() - interval '400 days' WHERE source_id = '1'")
    client.update(index=alias, id="kr:A:1", doc={"filed_at": "2001-01-01T00:00:00+00:00"}, refresh=True)
    assert index_es.index_disclosure(client, conn, alias=alias) == {"mode": "changed", "docs": 0, "db": 1, "es": 1}


def test_index_disclosure_rebuilds_when_counts_differ(conn, es):
    import index_es

    client, alias = es
    # 10% 넘게 줄면 멈추는 publish의 안전장치에 걸리지 않을 만큼 넣는다
    _sql(conn, "INSERT INTO stg_d SELECT 'kr', 'A', current_date, '보고서', '공시', NULL, 'n' || g, NULL "
               "FROM generate_series(1, 18) g")
    _load(conn)
    index_es.index_disclosure(client, conn, alias=alias)
    # es_sink가 넣은 유니버스 밖 회사의 공시. DB에는 실리지 않는다
    client.index(index=alias, id="kr:Z:7", refresh=True, document={
        "market": "kr", "symbol": "Z", "source_id": "7", "title": "남은 공시", "filed_at": index_es.datetime.now().isoformat()})
    assert index_es.index_disclosure(client, conn, alias=alias) == {"mode": "full", "docs": 20, "db": 20, "es": 20}
    assert not client.exists(index=alias, id="kr:Z:7")


def test_index_disclosure_rebuilds_when_rules_change(conn, es, monkeypatch):
    import index_es

    client, alias = es
    _load(conn)
    index_es.index_disclosure(client, conn, alias=alias)
    monkeypatch.setattr(index_es, "NOISE_FORMS", {"다른 양식"})
    assert index_es.index_disclosure(client, conn, alias=alias)["mode"] == "full"


def test_index_disclosure_waits_for_open_load(conn, es):
    """색인할 때 아직 커밋하지 않은 적재의 행은 updated_at이 그 색인보다 앞선다. 다음 회차가 놓치면 안 된다."""
    import index_es
    from common import pg_connect

    client, alias = es
    _load(conn)
    loader = pg_connect()
    try:
        with loader.cursor() as cur:
            cur.execute("SELECT now()")
            started = cur.fetchone()[0]
        index_es.index_disclosure(client, conn, alias=alias)
    finally:
        loader.rollback()
        loader.close()
    # 임시 표는 다른 연결에서 보이지 않으므로, 그 적재가 커밋한 결과를 같은 시각으로 넣는다
    with conn.cursor() as cur:
        cur.execute("INSERT INTO batch_disclosure (instrument_id, filed_at, form, title, source_id, updated_at) "
                    "VALUES (1, now(), '보고서', '늦은 커밋', '9', %s)", [started])
    conn.commit()
    index_es.index_disclosure(client, conn, alias=alias)
    assert client.exists(index=alias, id="kr:A:9")
