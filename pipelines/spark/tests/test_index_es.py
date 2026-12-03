import os
import uuid
from datetime import date, timedelta

import pytest
from elasticsearch import Elasticsearch

import index_es

AS_OF = "2026-11-30"
D_AS_OF = date(2026, 11, 30)

PRICE_SCHEMA = "market string, symbol string, date date, close double, volume long, value double"
INSTRUMENT_SCHEMA = (
    "market string, symbol string, currency string, name string, exchange string, sector string, is_etf boolean, "
    "asset_class string, risk_bucket string, leveraged boolean, issuer_id string, listed_at date"
)
DOC_KEYS = {"market", "symbol", "name", "name_chosung", "currency", "exchange", "is_etf", "asset_class", "value_rank"}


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

    rows = [inst("A", "삼성전자"), inst("B", "KODEX 200", True), inst("C", "시세없음ETF", True, "bond"), inst("D", "오래된종목")]
    return spark.createDataFrame(rows, INSTRUMENT_SCHEMA)


def test_chosung():
    assert index_es.chosung("삼성전자") == "ㅅㅅㅈㅈ"
    assert index_es.chosung("KODEX 국고채3년") == "KODEX ㄱㄱㅊ3ㄴ"
    assert index_es.chosung("Apple Inc.") is None and index_es.chosung(None) is None


def test_chosung_skips_corporate_markers():
    # 국내 종목명은 DART 법인명이라 (주)·주식회사가 붙는다. 초성 검색은 회사 이름만으로 맞아야 한다
    assert index_es.chosung("(주)셀트리온") == "ㅅㅌㄹㅇ"
    assert index_es.chosung("삼성전자(주)") == "ㅅㅅㅈㅈ"
    assert index_es.chosung("에스케이스퀘어 주식회사") == "ㅇㅅㅋㅇㅅㅋㅇ"
    assert index_es.chosung("㈜한진칼") == "ㅎㅈㅋ"


def test_value_ranks_use_recent_rows_with_volume(spark):
    r = {x.symbol: x.value_rank for x in index_es.value_ranks(_prices(spark), AS_OF).collect()}
    assert r == {"A": 1, "B": 2}


def test_documents_drop_instruments_without_recent_prices(spark):
    docs = index_es.documents(_instrument(spark), _prices(spark), AS_OF)
    assert {d["symbol"] for d in docs} == {"A", "B"}
    a = next(d for d in docs if d["symbol"] == "A")
    assert set(a) == DOC_KEYS
    assert a["name_chosung"] == index_es.chosung(a["name"]) == "ㅅㅅㅈㅈ"
    assert a["value_rank"] == 1 and a["is_etf"] is False and a["currency"] == "KRW"
    b = next(d for d in docs if d["symbol"] == "B")
    assert b["name_chosung"] is None and b["is_etf"] is True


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
    first = index_es.publish(client, [doc("kr", "A"), doc("kr", "X")], alias, stamp="1")
    second = index_es.publish(client, [doc("kr", "A")], alias, stamp="2")
    assert list(client.indices.get_alias(name=alias)) == [second]
    assert not client.indices.exists(index=first)
    assert client.count(index=alias)["count"] == 1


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
