import hashlib

import pytest

import news_match
import news_naver
from news_match import latin_variants
from news_naver import doc_id, load_alias, match_terms, parse_items, query_name, relevant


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
    # 나스닥 종목 마스터 이름에 붙어 오는 증권 종류(Common Stock, ADS, (The))
    assert query_name("us", "Johnson & Johnson Common Stock") == "Johnson & Johnson"
    assert query_name("us", "JP Morgan Chase & Co. Common Stock") == "JP Morgan Chase"
    assert query_name("us", "Procter & Gamble Company (The) Common Stock") == "Procter & Gamble"
    assert query_name("us", "Mizuho Financial Group, Inc. Sponsored ADR (Japan)") == "Mizuho Financial"
    assert query_name("us", "Alphabet Inc. - Class C Capital Stock") == "Alphabet"
    assert query_name("us", "The Cigna Group Common Stock") == "Cigna"
    assert query_name("us", "DB Gold Short ETN due February 15, 2038") == "DB Gold Short ETN"
    assert query_name("us", "First Commonwealth Financial Corporation Common Stock") == "First Commonwealth Financial"


def test_match_terms_uses_alias_and_base_name():
    assert match_terms("kr", "에스케이하이닉스(주)", ("SK하이닉스", ["하이닉스"])) == ["sk하이닉스", "하이닉스", "에스케이하이닉스"]
    assert match_terms("us", "Bank of America Corporation Common Stock", None) == ["bankofamerica"]


def test_latin_variants_for_hangul_spelled_letters():
    # 기사는 DART 이름(피아이첨단소재)이 아니라 PI첨단소재로 쓴다
    assert latin_variants("피아이첨단소재") == ["PI첨단소재"]
    assert "HLB글로벌" in latin_variants("에이치엘비글로벌")
    assert latin_variants("이마트") == []
    assert "kbi동양철관" in match_terms("kr", "케이비아이동양철관(주)", None)
    assert match_terms("kr", None, None) == []


def test_relevant_ignores_spacing_and_case():
    terms = match_terms("kr", "(주)엘지에너지솔루션", ("LG에너지솔루션", ["LG엔솔"]))
    assert relevant({"title": "LG 에너지솔루션, 북미 공장", "description": ""}, terms)
    assert relevant({"title": "", "description": "lg엔솔 수주"}, terms)
    # 네이버가 형태소로 쪼개 돌려준 기사(서울평가정보 → '정보')는 이름이 없어 버린다
    assert not relevant({"title": "정부, 모두의 AI 지원", "description": "정보 유출"}, match_terms("kr", "서울평가정보(주)", None))


def test_relevant_does_not_join_title_and_description():
    assert not relevant({"title": "주가 KT", "description": "G 상승"}, ["kt&g"])
    assert not relevant({"title": "SK", "description": "하이닉스"}, ["sk하이닉스"])


def test_main_searches_alias_and_drops_unrelated(monkeypatch, tmp_path):
    item = lambda title, link: {"title": title, "description": "", "link": link, "originallink": "",
                                "pubDate": "Mon, 08 Dec 2026 09:30:00 +0900"}
    queries = []

    def fake_fetch(s, limiter, query):
        queries.append(query)
        return [item("현대차 판매", "a"), item("모두의 AI 정보", "b")]
    monkeypatch.setattr(news_naver, "load_env", lambda: {"NAVER_CLIENT_ID": "x", "NAVER_CLIENT_SECRET": "y"})
    monkeypatch.setattr(news_naver, "targets_hot", lambda: [("kr", "005380", "현대자동차(주)")])
    monkeypatch.setattr(news_naver, "fetch", fake_fetch)
    monkeypatch.setattr(news_naver, "raw_dir", lambda m, src: tmp_path)
    metas = {}
    monkeypatch.setattr(news_naver, "write_meta", lambda m, src, info: metas.update({m: info}))
    news_naver.main("hot")
    assert queries == ["현대차"]
    [out] = tmp_path.glob("*.csv.gz")
    assert list(news_naver.pd.read_csv(out)["link"]) == ["a"]
    assert metas["kr"]["dropped"] == 1 and metas["kr"]["rows"] == 1


def test_alias_table_loads():
    alias = load_alias()
    assert alias[("kr", "005380")] == ("현대차", ["현대자동차"])
    assert alias[("us", "AAPL")] == ("애플", [])
    assert all(q for q, _ in alias.values())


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


def test_targets_hot_retries_db_errors(monkeypatch, tmp_path):
    # 수집 태스크는 Airflow 재시도를 끄므로 DB 순간 끊김은 스크립트가 다시 해 본다(MR !68 리뷰)
    import psycopg2
    calls = []
    # 실제 유니버스의 법인명(삼성전자(주))으로 바뀌지 않게 한다
    monkeypatch.setitem(news_naver.UNIVERSE, "kr", tmp_path / "none.csv")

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


def test_hot_targets_use_legal_name_for_kr_stocks(tmp_path, monkeypatch):
    uni = tmp_path / "_universe.csv"
    uni.write_text("stock_code,corp_code,corp_name,stock_name,market,induty_code\n"
                   "035900,00258689,(주)제이와이피엔터테인먼트,JYP Ent.,KOSDAQ,59201\n", encoding="utf-8")
    monkeypatch.setitem(news_naver.UNIVERSE, "kr", uni)
    monkeypatch.setattr(news_naver, "_query_hot", lambda: [
        ("kr", "035900", "JYP Ent."), ("kr", "069500", "KODEX 200"), ("us", "AAPL", "Apple Inc. - Common Stock")])
    # 유니버스에 없는 ETF와 미국 종목은 DB 이름 그대로다
    assert news_naver.targets_hot() == [
        ("kr", "035900", "(주)제이와이피엔터테인먼트"), ("kr", "069500", "KODEX 200"), ("us", "AAPL", "Apple Inc. - Common Stock")]


def test_kr_legal_names_missing_file(tmp_path):
    assert news_match.kr_legal_names(tmp_path / "none.csv") == {}
