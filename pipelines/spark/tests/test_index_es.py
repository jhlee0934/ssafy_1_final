import os
import time
import uuid
from unittest import mock
from datetime import date, timedelta
from pathlib import Path

import pytest
from elasticsearch import Elasticsearch
from pyspark.sql import functions as F

import index_es

AS_OF = "2026-11-30"
D_AS_OF = date(2026, 11, 30)

PRICE_SCHEMA = "market string, symbol string, date date, close double, volume long, value double"
INSTRUMENT_SCHEMA = (
    "market string, symbol string, currency string, name string, exchange string, sector string, is_etf boolean, "
    "asset_class string, risk_bucket string, leveraged boolean, issuer_id string, listed_at date"
)
DOC_KEYS = {"market", "symbol", "name", "legal_name", "name_chosung", "currency", "exchange", "is_etf", "asset_class", "value_rank"}


def _row(symbol, days_ago, value, volume=100):
    return ("kr", symbol, D_AS_OF - timedelta(days=days_ago), 1000.0, volume, float(value))


def _prices(spark):
    rows = []
    # A: 최근 20행 평균 300
    rows += [_row("A", i, 300) for i in range(20)]
    # B: 최근 20행 평균 200. 그 앞의 큰 거래대금 5행과 as_of의 거래량 0 행을 세면 A보다 커진다
    rows += [_row("B", i + 1, 200) for i in range(20)]
    rows += [_row("B", i + 21, 1e9) for i in range(5)]
    rows.append(_row("B", 0, 1e9, volume=0))
    # D: 마지막 일봉이 as_of 400일 전
    rows.append(_row("D", 400, 1e9))
    return spark.createDataFrame(rows, PRICE_SCHEMA)


def _instrument(spark):
    def inst(symbol, name, is_etf=False, asset_class="equity"):
        return ("kr", symbol, "KRW", name, "KOSPI", None, is_etf, asset_class, "risky", False, None, None)

    # DART 법인명 원문처럼 뒤에 공백이 붙은 이름
    rows = [inst("A", "삼성전자   "), inst("B", "KODEX 200", True), inst("C", "시세없음ETF", True, "bond"), inst("D", "오래된종목")]
    return spark.createDataFrame(rows, INSTRUMENT_SCHEMA)


def test_chosung():
    assert index_es.chosung("삼성전자") == "ㅅㅅㅈㅈ"
    assert index_es.chosung("KODEX 국고채3년") == "KODEX ㄱㄱㅊ3ㄴ"
    assert index_es.chosung("Apple Inc.") is None and index_es.chosung(None) is None


def test_chosung_skips_corporate_markers():
    # 법인명(legal_name)에는 (주)·주식회사가 붙는다. 초성 검색은 회사 이름만으로 맞아야 한다
    assert index_es.chosung("(주)셀트리온") == "ㅅㅌㄹㅇ"
    assert index_es.chosung("삼성전자(주)") == "ㅅㅅㅈㅈ"
    assert index_es.chosung("에스케이스퀘어 주식회사") == "ㅇㅅㅋㅇㅅㅋㅇ"
    assert index_es.chosung("㈜한진칼") == "ㅎㅈㅋ"


def test_chosungs_cover_market_and_legal_names():
    assert index_es.chosungs("SK하이닉스", "에스케이하이닉스(주)") == ["SKㅎㅇㄴㅅ", "ㅇㅅㅋㅇㅎㅇㄴㅅ"]
    # 종목명에 한글이 없으면 법인명 초성만 남는다
    assert index_es.chosungs("NAVER", "네이버(주)") == ["ㄴㅇㅂ"]
    assert index_es.chosungs("삼성전자", "삼성전자(주)") == ["ㅅㅅㅈㅈ"]
    assert index_es.chosungs("Apple Inc.", None) is None


def test_value_ranks_use_recent_rows_with_volume(spark):
    r = {x.symbol: x.value_rank for x in index_es.value_ranks(_prices(spark), AS_OF).collect()}
    assert r == {"A": 1, "B": 2}


def test_documents_drop_instruments_without_recent_prices(spark):
    docs = index_es.documents(_instrument(spark), _prices(spark), AS_OF)
    assert {d["symbol"] for d in docs} == {"A", "B"}
    a = next(d for d in docs if d["symbol"] == "A")
    assert set(a) == DOC_KEYS
    assert a["name"] == "삼성전자" and a["name_chosung"] == ["ㅅㅅㅈㅈ"]
    # legal_name 열이 없는 시장 파티션(옛 silver)도 색인한다
    assert a["legal_name"] is None
    assert a["value_rank"] == 1 and a["is_etf"] is False and a["currency"] == "KRW"
    b = next(d for d in docs if d["symbol"] == "B")
    assert b["name_chosung"] is None and b["is_etf"] is True


def test_documents_carry_trimmed_legal_name(spark):
    inst = _instrument(spark).withColumn("legal_name", F.when(F.col("symbol") == "A", "네이버(주) "))
    a = next(d for d in index_es.documents(inst, _prices(spark), AS_OF) if d["symbol"] == "A")
    assert a["legal_name"] == "네이버(주)" and a["name_chosung"] == ["ㅅㅅㅈㅈ", "ㄴㅇㅂ"]


def test_documents_raise_when_market_has_none(spark):
    # 한 시장만 비어도 별칭을 옮기면 그 시장 종목이 검색에서 통째로 사라진다
    with pytest.raises(RuntimeError):
        index_es.documents(_instrument(spark), _prices(spark).where("symbol = 'D'"), AS_OF)


def doc(market, symbol):
    return {"market": market, "symbol": symbol, "name": f"종목{symbol}", "name_chosung": "ㅈㅁ", "currency": "KRW",
            "exchange": "KOSPI", "is_etf": False, "asset_class": "equity", "value_rank": 1}


@pytest.fixture
def es():
    client = Elasticsearch(os.environ.get("ELASTICSEARCH_URL", "http://127.0.0.1:9200"))
    if not client.ping():
        pytest.skip("Elasticsearch가 떠 있지 않다")
    alias = f"test-instrument-{uuid.uuid4().hex[:8]}"
    yield client, alias
    for name in client.indices.get(index=f"{alias}-*", allow_no_indices=True):
        client.indices.delete(index=name)


def test_publish_replaces_previous_documents(es):
    client, alias = es
    first = index_es.publish(client, [doc("kr", s) for s in "ABCDEFGHIX"], alias, stamp="1")
    # 10건 → 9건은 허용 범위(10%) 안이다
    second = index_es.publish(client, [doc("kr", s) for s in "ABCDEFGHI"], alias, stamp="2")
    assert list(client.indices.get_alias(name=alias)) == [second]
    assert not client.indices.exists(index=first)
    assert client.count(index=alias)["count"] == 9


def test_publish_refuses_sharp_drop(es):
    # silver가 덜 쓰여 종목이 크게 줄면 별칭을 옮기지 않아 검색에서 종목이 사라지지 않는다
    client, alias = es
    first = index_es.publish(client, [doc("kr", s) for s in "ABCDEFGHIJ"], alias, stamp="1")
    # 급감은 새 색인을 만들기 전에 본다(빈 색인 생성과 대량 적재를 하지 않는다)
    with mock.patch.object(client.indices, "create", wraps=client.indices.create) as create:
        with pytest.raises(RuntimeError, match="줄었다"):
            index_es.publish(client, [doc("kr", s) for s in "ABCDE"], alias, stamp="2")
    create.assert_not_called()
    assert list(client.indices.get_alias(name=alias)) == [first]


def test_publish_keeps_old_alias_on_bad_docs(es):
    client, alias = es
    first = index_es.publish(client, [doc("kr", "A")], alias, stamp="1")
    with pytest.raises(ValueError):
        index_es.publish(client, [], alias, stamp="2")
    # 매핑이 dynamic strict라 모르는 필드가 있으면 bulk가 실패한다
    with pytest.raises(Exception):
        index_es.publish(client, [{**doc("kr", "B"), "unknown": 1}], alias, stamp="3")
    assert list(client.indices.get_alias(name=alias)) == [first]
    assert not client.indices.exists(index=f"{alias}-3")


NEWS_COLS = "doc_id,market,symbol,title,description,link,originallink,published_at\n"


def news_row(doc_id, symbol, published_at, market="kr"):
    return {"doc_id": doc_id, "market": market, "symbol": symbol, "title": f"기사 {doc_id}", "description": "요약",
            "link": f"https://n.news.naver.com/{doc_id}", "originallink": "", "published_at": published_at}


def test_news_docs_from_files(tmp_path):
    import gzip

    for name, n in (("a.csv.gz", 2), ("b.csv.gz", 1)):
        rows = "".join(f"d{name}{i},kr,005930,제목,요약,L{i},,2026-12-08T09:30:00+09:00\n" for i in range(n))
        with gzip.open(tmp_path / name, "wt", encoding="utf-8") as f:
            f.write(NEWS_COLS + rows)
    docs = index_es.news_docs(sorted(tmp_path.glob("*.csv.gz")))
    assert len(docs) == 3
    assert docs[0]["published_at"] == "2026-12-08T09:30:00+09:00" and docs[0]["symbol"] == "005930"
    assert docs[0]["originallink"] == ""


def test_recent_news_files_skip_indexed(tmp_path):
    d = tmp_path / "kr" / "news"
    d.mkdir(parents=True)
    now = time.time()
    for name, age in (("old.csv.gz", 30 * 3600), ("done.csv.gz", 2 * 3600), ("new.csv.gz", 600)):
        (d / name).write_bytes(b"")
        os.utime(d / name, (now - age, now - age))
    assert [p.name for p in index_es.recent_news_files(tmp_path, 24)] == ["done.csv.gz", "new.csv.gz"]
    since = (d / "done.csv.gz").stat().st_mtime
    assert [p.name for p in index_es.recent_news_files(tmp_path, 24, since)] == ["new.csv.gz"]


@pytest.fixture
def news_index(es):
    client, alias = es
    index = f"{alias}-news"
    yield client, index
    if client.indices.exists(index=index):
        client.indices.delete(index=index)


def _now_iso(days_ago=0):
    from datetime import datetime, timezone

    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def test_same_link_two_symbols(news_index):
    # 한 기사가 두 종목 검색에 걸리면 종목마다 따로 보여야 한다
    client, index = news_index
    index_es.upsert_news(client, [news_row("x", "005930", _now_iso()), news_row("x", "006400", _now_iso())], index)
    assert client.count(index=index)["count"] == 2


def test_upsert_is_idempotent_and_prunes(news_index):
    client, index = news_index
    docs = [news_row("a", "005930", _now_iso()), news_row("old", "005930", _now_iso(31))]
    assert index_es.upsert_news(client, docs, index) == 2
    index_es.upsert_news(client, [news_row("a", "005930", _now_iso())], index)
    client.indices.refresh(index=index)
    ids = sorted(h["_source"]["doc_id"] for h in client.search(index=index, size=10)["hits"]["hits"])
    assert ids == ["a"]


def test_mark_title_hit_on_old_index(news_index):
    # 칸이 생기기 전 매핑으로 만든 색인에도 칸을 더하고, 제목에 이름이 있는 기사만 True로 채운다
    import json
    import sys
    sys.path.append(str(Path(index_es.__file__).resolve().parents[1] / "collect"))
    client, index = news_index
    old = json.loads(index_es.NEWS_MAPPING.read_text(encoding="utf-8"))
    del old["mappings"]["properties"]["title_hit"]
    client.indices.create(index=index, **old)
    title, desc, unknown = (news_row(d, s, _now_iso()) for d, s in [("t", "NVDA"), ("d", "NVDA"), ("u", "ZZZZ")])
    for r in (title, desc, unknown):
        r["market"] = "us"
    title["title"], desc["title"], desc["description"] = "엔비디아 실적 발표", "구광모 신년사", "엔비디아와 협력"
    # 새 파일이 없는 회차처럼 upsert_news(매핑 갱신)를 거치지 않고 옛 색인에 바로 들어 있는 기사
    from elasticsearch import helpers
    helpers.bulk(client, ({"_index": index, "_id": r["doc_id"], "_source": r} for r in (title, desc, unknown)), refresh=True)
    names = {("us", "NVDA"): "NVIDIA Corporation - Common Stock"}
    assert index_es.mark_title_hit(client, names, index) == 3
    got = {h["_source"]["doc_id"]: h["_source"]["title_hit"] for h in client.search(index=index, size=10)["hits"]["hits"]}
    assert got == {"t": True, "d": False, "u": False}
    # 이미 채운 기사는 다시 보지 않는다
    assert index_es.mark_title_hit(client, names, index) == 0
    # 이름 표가 비면 모두 False로 박지 않고 멈춘다
    with pytest.raises(RuntimeError):
        index_es.mark_title_hit(client, {}, index)


def test_title_hit_rule_on_new_docs():
    # 새 기사는 색인할 때 칸을 넣는다(upsert가 문서를 통째로 바꿔, 뒤에 채우면 다시 받은 기사의 칸이 지워진다)
    hit = index_es._title_hit_rule({("us", "NVDA"): "NVIDIA Corporation - Common Stock"})
    assert hit("us", "NVDA", "엔비디아 실적 발표") is True
    assert hit("us", "NVDA", "구광모 신년사") is False
    assert hit("us", "ZZZZ", "아무 기사") is False


def test_prune_news_counts_then_deletes_irrelevant(news_index):
    import sys
    sys.path.append(str(Path(index_es.__file__).resolve().parents[1] / "collect"))
    client, index = news_index
    hit, miss, unknown = (news_row(d, s, _now_iso()) for d, s in [("hit", "005930"), ("miss", "005930"), ("u", "999999")])
    hit["title"], miss["title"], unknown["title"] = "삼성전자 실적", "모두의 AI 정보", "아무 기사"
    index_es.upsert_news(client, [hit, miss, unknown], index)
    names = {("kr", "005930"): "삼성전자(주)"}
    assert index_es.prune_news(client, names, index)["irrelevant"] == 1
    assert client.count(index=index)["count"] == 3
    assert index_es.prune_news(client, names, index, apply=True)["deleted"] == 1
    # 이름을 모르는 종목(999999)은 남긴다
    left = sorted(h["_source"]["doc_id"] for h in client.search(index=index, size=10)["hits"]["hits"])
    assert left == ["hit", "u"]


def test_publish_custom_key(es):
    client, alias = es
    mapping = index_es.MAPPING_PATH.with_name("disclosure.json")
    docs = [{"market": "kr", "symbol": "005930", "title": f"공시 {i}", "form": "A", "event_type": None,
             "source_id": str(i), "url": None, "filed_at": "2026-12-01T00:00:00+00:00"} for i in range(2)]
    index_es.publish(client, docs, alias, stamp="1", mapping=mapping,
                     doc_key=lambda d: f"{d['market']}:{d['symbol']}:{d['source_id']}")
    assert client.count(index=alias)["count"] == 2


def test_disclosure_docs_drop_structured_notes():
    # 은행 구조화채권 투자설명서(424B2)가 1년치 공시의 3분의 2라 피드가 그것으로 찬다. 희석성 공모(424B1·4·5)는 남긴다
    from datetime import datetime, timezone

    class Cur:
        description = [type("C", (), {"name": n}) for n in
                       ("market", "symbol", "title", "form", "event_type", "source_id", "url", "filed_at")]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def execute(self, sql, params):
            # 걸러 내기는 DB가 한다(1년치의 3분의 2를 가져와 버리지 않게). 양식이 비어 있는 공시는 남긴다
            assert "<> ALL" in sql and "COALESCE(d.form" in sql
            Cur.noise = set(params[1])

        def fetchall(self):
            t = datetime(2026, 12, 1, tzinfo=timezone.utc)
            forms = ("424B2", "424B3", "FWP", "424B5", "10-Q")
            return [("us", "JPM", f, f, None, f, None, t) for f in forms if f not in Cur.noise]

    conn = type("Conn", (), {"cursor": lambda self: Cur()})()
    assert [d["form"] for d in index_es.disclosure_docs(conn)] == ["424B5", "10-Q"]
    assert Cur.noise == {"424B2", "424B3", "FWP"}
