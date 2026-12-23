from datetime import datetime, timezone
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from feed import es as feed_es
from feed.tests.test_news import EsCase, news
from market.models import Instrument
from risk.tests.test_evaluate import LOCMEM


class RankTests(SimpleTestCase):
    def test_ratio_and_threshold(self):
        rows = feed_es.rank_attention([("kr", "A", 10, 7), ("kr", "B", 4, 0), ("kr", "C", 6, 0)])
        assert [(r["symbol"], r["ratio"]) for r in rows] == [("C", 42.0), ("A", 10.0)]
        assert rows[1] == {"market": "kr", "symbol": "A", "count_24h": 10, "ratio": 10.0}

    def test_top10(self):
        rows = feed_es.rank_attention([("kr", str(i), 5 + i, 7) for i in range(15)])
        assert len(rows) == 10 and rows[0]["symbol"] == "14"


class AnchorTests(SimpleTestCase):
    # 01시 전체 회차만 모든 종목을 받으므로 창 끝을 그 회차에 맞춘다. 아니면 보유·관심 종목만 매시 쌓여 랭킹이 치우친다
    def test_anchor_is_last_full_run(self):
        kst = feed_es.KST
        assert feed_es.anchor(datetime(2026, 12, 8, 15, 0, tzinfo=kst)) == datetime(2026, 12, 8, 1, 0, tzinfo=kst)
        # 01시 회차의 색인이 끝나기 전(02시 전)에는 전날 회차를 쓴다
        assert feed_es.anchor(datetime(2026, 12, 8, 1, 30, tzinfo=kst)) == datetime(2026, 12, 7, 1, 0, tzinfo=kst)
        assert feed_es.anchor(datetime(2026, 12, 8, 2, 0, tzinfo=kst)) == datetime(2026, 12, 8, 1, 0, tzinfo=kst)
        # 자정과 01시 사이는 전날 회차
        assert feed_es.anchor(datetime(2026, 12, 8, 0, 30, tzinfo=kst)) == datetime(2026, 12, 7, 1, 0, tzinfo=kst)
        # 실제로는 UTC 시각이 들어온다(17:30Z = 다음 날 02:30 KST)
        assert feed_es.anchor(datetime(2026, 12, 7, 17, 30, tzinfo=timezone.utc)) == datetime(2026, 12, 8, 1, 0, tzinfo=kst)


class AttentionQueryTests(EsCase):
    # A: 최근 24시간 6건, 그 전 7일 안 7건. B: 24시간 5건. 9일 전 기사는 세지 않는다
    docs = ([news(i, "A", hours_ago=i) for i in range(6)] + [news(10 + i, "A", hours_ago=30 + 20 * i) for i in range(7)]
            + [news(i, "B", hours_ago=i) for i in range(5)] + [news(99, "A", hours_ago=24 * 9)])

    def test_counts(self):
        rows = feed_es.attention(index=self.index, now=datetime.now(timezone.utc))
        assert [(r["symbol"], r["count_24h"]) for r in rows] == [("B", 5), ("A", 6)]
        self.assertAlmostEqual(rows[1]["ratio"], 6.0)


@override_settings(CACHES=LOCMEM)
class AttentionViewTests(TestCase):
    def setUp(self):
        cache.clear()
        Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")
        Instrument.objects.create(market="kr", symbol="000660", currency="KRW", name="에스케이하이닉스")
        Instrument.objects.create(market="us", symbol="AAPL", currency="USD", name="Apple Inc.")

    RANK = [{"market": "us", "symbol": "AAPL", "count_24h": 9, "ratio": 3.0},
            {"market": "kr", "symbol": "000660", "count_24h": 6, "ratio": 2.0}]

    def test_ranking_cached(self):
        # as_of는 응답 시각이 아니라 집계 창의 끝(직전 01시 전체 회차)이다
        end = datetime(2026, 12, 8, 1, 0, tzinfo=feed_es.KST)
        with mock.patch("feed.es.attention", return_value=self.RANK) as m,                 mock.patch("feed.es.anchor", return_value=end):
            body = self.client.get("/api/ranking/attention").json()
            self.client.get("/api/ranking/attention")
        assert m.call_count == 1 and m.call_args.kwargs["now"] == end
        assert body["method"] == "attention@1" and body["as_of"] == "2026-12-08T01:00:00+09:00"
        assert body["results"][0] == {**self.RANK[0], "name": "Apple Inc."}

    def test_ranking_es_down(self):
        with mock.patch("feed.es.attention", side_effect=feed_es.FeedUnavailable("x")):
            assert self.client.get("/api/ranking/attention").status_code == 503


@override_settings(CACHES=LOCMEM)
class SortAttentionTests(TestCase):
    def setUp(self):
        from market.fixtures import make_stock

        cache.clear()
        for s in ("000001", "000002", "000003"):
            make_stock("kr", s)

    def symbols(self, **params):
        r = self.client.get("/api/instruments", {"sort": "attention", **params})
        assert r.status_code == 200, r.content
        return [row["symbol"] for row in r.json()["results"]]

    def test_sort_attention(self):
        rank = [{"market": "kr", "symbol": "000003", "count_24h": 9, "ratio": 3.0},
                {"market": "kr", "symbol": "000002", "count_24h": 6, "ratio": 5.0}]
        with mock.patch("feed.es.attention", return_value=rank):
            assert self.symbols() == ["000002", "000003", "000001"]

    def test_sort_attention_without_es(self):
        with mock.patch("feed.es.attention", side_effect=feed_es.FeedUnavailable("x")):
            assert self.symbols() == ["000001", "000002", "000003"]
