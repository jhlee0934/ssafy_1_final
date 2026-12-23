"""종목 뉴스: 질의는 실제 ES 임시 색인(없으면 건너뜀), 뷰는 feed.es를 목으로 바꾼다."""
import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from elasticsearch import Elasticsearch, helpers

from feed import es as feed_es
from market.models import Instrument

NEWS_MAPPING = settings.ROOT / "infra" / "elasticsearch" / "news.json"


def news(i, symbol="005930", hours_ago=0, market="kr", now=None):
    t = (now or datetime.now(timezone.utc)) - timedelta(hours=hours_ago)
    return {"doc_id": f"d{symbol}{i}", "market": market, "symbol": symbol, "title": f"기사 {i}", "description": "요약",
            "link": f"https://n.news.naver.com/{i}", "originallink": f"https://press/{i}" if i % 2 else "",
            "published_at": t.isoformat()}


class EsCase(SimpleTestCase):
    docs: list[dict] = []

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.es = Elasticsearch(settings.ELASTICSEARCH_URL)
        if not NEWS_MAPPING.exists() or not cls.es.ping():
            raise cls.skipTest(cls, "Elasticsearch나 매핑 파일이 없다")
        cls.index = f"test-news-{uuid.uuid4().hex[:8]}"
        cls.es.indices.create(index=cls.index, **json.loads(NEWS_MAPPING.read_text(encoding="utf-8")))
        cls.addClassCleanup(cls.es.indices.delete, index=cls.index)
        helpers.bulk(cls.es, ({"_index": cls.index, "_id": f"{d['symbol']}:{d['doc_id']}", "_source": d}
                              for d in cls.docs), refresh=True)


class InstrumentNewsQueryTests(EsCase):
    docs = [news(i, hours_ago=i) for i in range(25)] + [news(0, symbol="000660")]

    def test_latest_first_limit_20(self):
        rows = feed_es.instrument_news("kr", "005930", index=self.index)
        assert len(rows) == 20
        assert rows[0]["title"] == "기사 0" and rows[1]["title"] == "기사 1"
        # 원문 링크가 있으면 원문을, 없으면 네이버 링크를 준다
        assert rows[1]["url"] == "https://press/1" and rows[0]["url"] == "https://n.news.naver.com/0"
        assert set(rows[0]) == {"title", "description", "url", "published_at", "doc_id"}


class InstrumentNewsViewTests(TestCase):
    def setUp(self):
        Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")

    def test_ok(self):
        with mock.patch("feed.es.instrument_news", return_value=[{"title": "t"}]) as m:
            r = self.client.get("/api/instruments/kr/005930/news")
        assert r.status_code == 200 and r.json() == [{"title": "t"}]
        m.assert_called_once_with("kr", "005930")

    def test_unknown_symbol(self):
        assert self.client.get("/api/instruments/kr/999999/news").status_code == 404

    def test_es_down(self):
        with mock.patch("feed.es.instrument_news", side_effect=feed_es.FeedUnavailable("뉴스 검색 서버에 연결할 수 없습니다.")):
            r = self.client.get("/api/instruments/kr/005930/news")
        assert r.status_code == 503 and r.json() == {"detail": "뉴스 검색 서버에 연결할 수 없습니다."}
