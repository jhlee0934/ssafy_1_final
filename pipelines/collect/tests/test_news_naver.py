import hashlib

import pytest

import news_naver
from news_naver import doc_id, parse_items, query_name


def test_doc_id_is_sha1_of_link():
    assert doc_id("https://n.news.naver.com/a/1") == hashlib.sha1(b"https://n.news.naver.com/a/1").hexdigest()


def test_query_name():
    assert query_name("kr", "(주)셀트리온") == "셀트리온"
    assert query_name("kr", "에스케이하이닉스 주식회사") == "에스케이하이닉스"
    assert query_name("kr", "  삼성전자 ") == "삼성전자"
    assert query_name("us", "Apple Inc.") == "Apple"
    assert query_name("us", "Berkshire Hathaway Inc. Class B") == "Berkshire Hathaway"
    assert query_name("us", "KB Financial Group Inc") == "KB Financial"
    assert query_name("us", "Microsoft Corp") == "Microsoft"


def test_parse_items():
    item = {"title": "<b>삼성전자</b> &quot;HBM&quot; 공급", "description": "<b>d</b>", "link": "L", "originallink": "O",
            "pubDate": "Mon, 08 Dec 2026 09:30:00 +0900"}
    [row] = parse_items("kr", "005930", [item])
    assert row["title"] == '삼성전자 "HBM" 공급'
    assert row["description"] == "d"
    assert row["published_at"] == "2026-12-08T09:30:00+09:00"
    assert row["doc_id"] == doc_id("L") and row["symbol"] == "005930" and row["market"] == "kr"
    assert row["originallink"] == "O"


def test_too_many_targets_refused():
    with pytest.raises(SystemExit):
        news_naver.check_budget([("kr", str(i), "x") for i in range(news_naver.MAX_CALLS + 1)])
    news_naver.check_budget([("kr", "1", "x")])


def test_targets_all_dedupes_hot(monkeypatch, tmp_path):
    kr = tmp_path / "kr.csv"
    kr.write_text("stock_code,corp_code,corp_name,market,induty_code\n005930,1,삼성전자,KOSPI,264\n", encoding="utf-8")
    us = tmp_path / "us.csv"
    rows = "".join(f"US,USD,S{i},Name {i},NYSE,False,1,NYSE,{1000 - i},NYS\n" for i in range(400))
    us.write_text("market,currency,symbol,name,exchange,is_adr,cik,sec_exchange,assets,excd\n" + rows, encoding="utf-8")
    monkeypatch.setattr(news_naver, "UNIVERSE", {"kr": kr, "us": us})
    monkeypatch.setattr(news_naver, "targets_hot", lambda: [("kr", "005930", "삼성전자"), ("us", "S399", "Name 399")])
    got = news_naver.targets_all()
    assert len(got) == 1 + 300 + 1
    assert ("us", "S0", "Name 0") in got and ("us", "S399", "Name 399") in got


def test_targets_hot_retries_db_errors(monkeypatch):
    # 수집 태스크는 Airflow 재시도를 끄므로 DB 순간 끊김은 스크립트가 다시 해 본다(MR !68 리뷰)
    import psycopg2
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise psycopg2.OperationalError("connection refused")
        return [("kr", "005930", "삼성전자")]
    monkeypatch.setattr(news_naver, "_query_hot", flaky)
    monkeypatch.setattr(news_naver.time, "sleep", lambda s: None)
    assert news_naver.targets_hot() == [("kr", "005930", "삼성전자")] and len(calls) == 3


def test_targets_hot_gives_up_after_attempts(monkeypatch):
    import psycopg2

    def down():
        raise psycopg2.OperationalError("down")
    monkeypatch.setattr(news_naver, "_query_hot", down)
    monkeypatch.setattr(news_naver.time, "sleep", lambda s: None)
    with pytest.raises(psycopg2.OperationalError):
        news_naver.targets_hot(attempts=2)
