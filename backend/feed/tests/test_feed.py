import json
import uuid
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from elasticsearch import Elasticsearch, helpers

from feed import es as feed_es
from feed.models import UserEvent
from feed.scoring import cap_per_symbol, dedupe, holding_weights, merge_symbols, symbol_weights
from feed.tests.test_news import news
from market.models import Disclosure, FxDaily, Instrument, PriceDaily, Watchlist
from portfolio.models import Holding, Portfolio
from risk.tests.test_evaluate import LOCMEM

ES_DIR = settings.ROOT / "infra" / "elasticsearch"


class WeightTests(SimpleTestCase):
    def test_symbol_weights(self):
        w = symbol_weights({"kr:005930": 0.6}, {"kr:005930", "us:AAPL"}, {"us:AAPL": 9})
        self.assertAlmostEqual(w["kr:005930"], 0.7)
        # 누른 횟수 9 × 0.05 = 0.45 → 상한 0.25
        self.assertAlmostEqual(w["us:AAPL"], 0.1 + 0.25)

    def test_zero_weight_dropped(self):
        assert symbol_weights({"kr:005930": 0.0}, set(), {}) == {}

    def test_duplicate_title_once(self):
        k = {"type": "news", "market": "kr", "symbol": "A"}
        items = [{**k, "title": "같은 제목", "score": 1.0}, {**k, "title": " 같은 제목 ", "score": 3.0}, {**k, "title": "다른", "score": 2.0}]
        assert [(i["title"].strip(), i["score"]) for i in dedupe(items)] == [("같은 제목", 3.0), ("다른", 2.0)]

    def test_same_title_other_symbol_kept(self):
        # 공시 제목은 양식 이름(10-Q, 분기보고서)이라 종목끼리 겹친다. 종목이 다르면 둘 다 보여야 한다
        items = [{"type": "disclosure", "market": "us", "symbol": s, "title": "10-Q", "score": 1.0} for s in ("AAPL", "MSFT")]
        assert len(dedupe(items)) == 2

    def test_same_article_in_two_symbols_merged(self):
        # 한 기사가 두 종목에 걸리면 한 항목에 종목 둘이 붙는다. 자리는 점수가 높은 쪽
        news_item = {"type": "news", "market": "kr", "title": "반도체 수출 증가", "url": "https://n/1"}
        filing = {"type": "disclosure", "market": "us", "title": "10-Q", "url": None}
        got = merge_symbols([{**news_item, "symbol": "A", "score": 3.0}, {**filing, "symbol": "X", "score": 2.5},
                             {**news_item, "symbol": "B", "score": 2.0}, {**filing, "symbol": "Y", "score": 1.0}])
        assert [(i["symbol"], [s["symbol"] for s in i["symbols"]]) for i in got] == [("A", ["A", "B"]), ("X", ["X"]), ("Y", ["Y"])]

    def test_cap_per_symbol(self):
        # 비중이 큰 종목의 새 기사가 많아도 한 종목이 피드를 다 차지하지 않는다
        # 공시는 뉴스와 따로 센다: 새 뉴스가 많아도 보유 종목 공시가 밀려나지 않는다
        items = ([{"type": "news", "market": "kr", "symbol": "A", "score": 10 - i} for i in range(8)]
                 + [{"type": "disclosure", "market": "kr", "symbol": "A", "score": 0.7},
                    {"type": "news", "market": "kr", "symbol": "B", "score": 0.5}])
        got = cap_per_symbol(items, 5)
        assert [(i["type"], i["symbol"]) for i in got] == [("news", "A")] * 5 + [("disclosure", "A"), ("news", "B")]


class HoldingWeightTests(TestCase):
    def test_holding_weights_include_cash(self):
        user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        p = Portfolio.objects.create(user=user)
        kr = Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")
        us = Instrument.objects.create(market="us", symbol="AAPL", currency="USD", name="Apple")
        PriceDaily.objects.create(instrument=kr, date=date(2026, 12, 1), close=1.0, volume=1, value=1)
        PriceDaily.objects.create(instrument=kr, date=date(2026, 12, 2), close=50_000.0, volume=1, value=1)
        PriceDaily.objects.create(instrument=us, date=date(2026, 12, 1), close=100.0, volume=1, value=1)
        FxDaily.objects.create(date=date(2026, 12, 1), usdkrw=1000.0)
        Holding.objects.create(portfolio=p, instrument=kr, quantity=80)            # 4,000,000
        Holding.objects.create(portfolio=p, instrument=us, quantity=20)            # 2,000 USD = 2,000,000
        Holding.objects.create(portfolio=p, cash_currency="USD", quantity=2_000)   # 2,000,000
        Holding.objects.create(portfolio=p, cash_currency="KRW", quantity=2_000_000)
        w = holding_weights(p.holdings.all())
        assert set(w) == {"kr:005930", "us:AAPL"}
        self.assertAlmostEqual(w["kr:005930"], 0.4)
        self.assertAlmostEqual(w["us:AAPL"], 0.2)

    def test_same_stock_in_two_portfolios_adds_up(self):
        user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        kr = Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")
        PriceDaily.objects.create(instrument=kr, date=date(2026, 12, 2), close=1_000.0, volume=1, value=1)
        a, b = Portfolio.objects.create(user=user, name="a"), Portfolio.objects.create(user=user, name="b")
        Holding.objects.create(portfolio=a, instrument=kr, quantity=10)           # 10,000
        Holding.objects.create(portfolio=b, instrument=kr, quantity=10)           # 10,000
        Holding.objects.create(portfolio=b, cash_currency="KRW", quantity=20_000)
        w = holding_weights(Holding.objects.filter(portfolio__user=user))
        self.assertAlmostEqual(w["kr:005930"], 0.5)


def disclosure(i, symbol, days_ago):
    t = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {"market": "kr", "symbol": symbol, "title": f"공시 {i}", "form": "A", "event_type": None,
            "source_id": str(i), "url": f"https://dart/{i}", "filed_at": t.isoformat()}


class FeedEsCase(SimpleTestCase):
    """news_docs로 임시 news 색인, 공시 1건으로 임시 disclosure 색인을 만든다. 테스트는 하위 클래스에 둔다."""
    news_docs: list[dict] = []

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.es = Elasticsearch(settings.ELASTICSEARCH_URL)
        if not (ES_DIR / "news.json").exists() or not cls.es.ping():
            raise cls.skipTest(cls, "Elasticsearch나 매핑 파일이 없다")
        tag = uuid.uuid4().hex[:8]
        cls.news, cls.disc = f"test-news-{tag}", f"test-disclosure-{tag}"
        for index, mapping, docs in (
            (cls.news, "news.json", cls.news_docs),
            (cls.disc, "disclosure.json", [disclosure(5, "BIG", 1)]),
        ):
            cls.es.indices.create(index=index, **json.loads((ES_DIR / mapping).read_text(encoding="utf-8")))
            cls.addClassCleanup(cls.es.indices.delete, index=index)
            helpers.bulk(cls.es, ({"_index": index, "_source": d} for d in docs), refresh=True)


class FeedQueryTests(FeedEsCase):
    news_docs = [news(1, "BIG", hours_ago=1), news(2, "SMALL", hours_ago=1), news(3, "BIG", hours_ago=24 * 10),
                 news(4, "OTHER", hours_ago=1)]

    def test_order_by_weight_and_recency(self):
        items = feed_es.feed({"kr:BIG": 0.8, "kr:SMALL": 0.2}, news_index=self.news, disclosure_index=self.disc)
        titles = [i["title"] for i in items]
        # 대상 밖 종목(OTHER)은 나오지 않는다. 비중 큰 종목의 어제 기사 > 비중 작은 종목의 어제 기사 > 10일 전 기사
        assert "기사 4" not in titles
        assert titles.index("기사 1") < titles.index("기사 2") < titles.index("기사 3")
        disc = next(i for i in items if i["type"] == "disclosure")
        assert disc["url"] == "https://dart/5" and disc["symbol"] == "BIG"
        assert {"type", "market", "symbol", "title", "url", "published_at", "doc_id", "score"} <= set(items[0])


class FeedPerSymbolTests(FeedEsCase):
    # 비중 큰 종목의 새 기사가 후보 상위를 다 채워도, 종목마다 상위 몇 건씩 받아 작은 종목이 빠지지 않는다
    news_docs = [news(10 + i, "BIG", hours_ago=0) for i in range(8)] + [news(2, "SMALL", hours_ago=1)]

    def test_per_symbol_limit(self):
        items = feed_es.feed({"kr:BIG": 0.9, "kr:SMALL": 0.1}, size=5, news_index=self.news,
                             disclosure_index=self.disc)
        news_items = [i for i in items if i["type"] == "news"]
        assert sum(i["symbol"] == "BIG" for i in news_items) == feed_es.PER_SYMBOL
        assert any(i["symbol"] == "SMALL" for i in news_items)


@override_settings(CACHES=LOCMEM)
class FeedViewTests(TestCase):
    URL = "/api/feed"

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        self.inst = Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")

    def test_requires_login(self):
        assert self.client.get(self.URL).status_code == 403

    def test_watch_and_clicks_feed_weights(self):
        self.client.force_login(self.user)
        Watchlist.objects.create(user=self.user, instrument=self.inst)
        UserEvent.objects.create(user=self.user, event="open_news", market="kr", symbol="005930")
        item = {"type": "news", "market": "kr", "symbol": "005930", "title": "t", "url": "u",
                "published_at": "2026-12-08T00:00:00+00:00", "doc_id": "d", "score": 1.0}
        busy = [{"market": "kr", "symbol": "005930", "count_24h": 9, "ratio": 3.0}]
        story = {"title": "t", "url": "u", "doc_id": "d", "count": 4, "symbols": [{"market": "kr", "symbol": "005930"}]}
        with mock.patch("feed.es.feed", return_value=[item]) as m, \
                mock.patch("feed.es.busy_symbols", return_value=busy) as b, \
                mock.patch("feed.es.feed_stories", return_value=[story]) as st:
            body = self.client.get(self.URL).json()
        (weights,), _ = m.call_args
        self.assertAlmostEqual(weights["kr:005930"], 0.1 + 0.05)
        assert body["fallback"] is False and body["method"] == "feed@1"
        assert body["results"] == [{**item, "name": "삼성전자",
                                    "symbols": [{"market": "kr", "symbol": "005930", "name": "삼성전자"}]}]
        # 요약은 내 종목(보유·즐겨찾기)만 본다
        assert b.call_args.args[0] == [("kr", "005930")]
        assert body["summary"]["busy"] == [{**busy[0], "name": "삼성전자"}]
        assert body["summary"]["events"] == [] and body["summary"]["event_days"] == 7
        # 이야기도 내 종목 기사만 묶고, 종목 이름을 붙여 준다
        assert st.call_args.args[0] == [("kr", "005930")]
        assert body["summary"]["stories"] == [{**story, "symbols": [{"market": "kr", "symbol": "005930", "name": "삼성전자"}]}]

    def test_summary_events_latest_per_symbol_within_7_days(self):
        self.client.force_login(self.user)
        Watchlist.objects.create(user=self.user, instrument=self.inst)
        now = datetime.now(timezone.utc)
        for days, ev, title in [(1, "dilution", "유상증자결정"), (2, "shelf", "일괄신고"), (9, "dilution", "옛 증자"),
                                (0, None, "분기보고서")]:
            Disclosure.objects.create(instrument=self.inst, filed_at=now - timedelta(days=days), form="f",
                                      title=title, event_type=ev, source_id=title)
        with mock.patch("feed.es.feed", return_value=[]), mock.patch("feed.es.busy_symbols", return_value=[]), \
                mock.patch("feed.es.feed_stories", return_value=[]):
            body = self.client.get(self.URL).json()
        # 종류 없는 공시는 빼고, 한 종목은 가장 최근 주의 공시 하나만
        assert [(e["symbol"], e["event_type"], e["title"]) for e in body["summary"]["events"]] == [
            ("005930", "dilution", "유상증자결정")]

    def test_summary_failure_keeps_list(self):
        self.client.force_login(self.user)
        Watchlist.objects.create(user=self.user, instrument=self.inst)
        item = {"type": "news", "market": "kr", "symbol": "005930", "title": "t", "url": "u",
                "published_at": "2026-12-08T00:00:00+00:00", "doc_id": "d", "score": 1.0}
        with mock.patch("feed.es.feed", return_value=[item]), mock.patch("feed.es.busy_symbols", return_value=[]), \
                mock.patch("feed.es.feed_stories", side_effect=feed_es.FeedUnavailable("x")):
            r = self.client.get(self.URL)
        # 요약은 덧붙인 칸이라 실패해도 목록은 200으로 준다
        assert r.status_code == 200 and r.json()["summary"] is None and len(r.json()["results"]) == 1

    def test_fallback_has_no_summary(self):
        self.client.force_login(self.user)
        with mock.patch("feed.es.attention", return_value=[]), mock.patch("feed.es.feed", return_value=[]):
            assert self.client.get(self.URL).json()["summary"] is None

    def test_cash_only_falls_back(self):
        self.client.force_login(self.user)
        p = Portfolio.objects.create(user=self.user)
        Holding.objects.create(portfolio=p, cash_currency="KRW", quantity=1_000_000)
        rank = [{"market": "kr", "symbol": "005930", "count_24h": 9, "ratio": 3.0}]
        with mock.patch("feed.es.attention", return_value=rank), mock.patch("feed.es.feed", return_value=[]) as m:
            body = self.client.get(self.URL).json()
        assert body["fallback"] is True
        assert m.call_args.args[0] == {"kr:005930": 1.0}

    def test_es_down(self):
        self.client.force_login(self.user)
        Watchlist.objects.create(user=self.user, instrument=self.inst)
        with mock.patch("feed.es.feed", side_effect=feed_es.FeedUnavailable("x")):
            assert self.client.get(self.URL).status_code == 503
