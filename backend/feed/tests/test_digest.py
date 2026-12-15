"""종목·피드 요약(명세서 4.3 digest, 4.4 summary): 질의는 실제 ES 임시 색인(없으면 건너뜀), 뷰는 목으로 바꾼다."""
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.core.cache import cache
from django.test import TestCase

from feed import es as feed_es
from feed.tests.test_news import EsCase, news as _news
from market.models import Disclosure, Instrument

NOW = datetime.now(timezone.utc)


# 기사 시각을 NOW에서 잰다. 따로 now()를 부르면 0시간 전 기사가 NOW보다 늦어 lte NOW 창에서 가끔 빠졌다
# (ES 날짜는 밀리초라 NOW와 같은 밀리초면 통과, 경계를 넘으면 실패)
def news(*a, **k):
    return _news(*a, now=NOW, **k)


class NewsDigestQueryTests(EsCase):
    # A: 최근 24시간 6건, 그 앞 7일 안 7건, 9일 전 1건. B: 24시간 2건(문턱 5건 미만). C: 기사가 창 밖에만.
    # D: 24시간 6건인데 직전 7일이 3건뿐(수집을 막 시작한 종목)
    docs = ([news(i, "D", hours_ago=i) for i in range(6)] + [news(10 + i, "D", hours_ago=30 + i) for i in range(3)] + [news(i, "A", hours_ago=i) for i in range(6)] + [news(10 + i, "A", hours_ago=30 + 20 * i) for i in range(7)]
            + [news(30, "A", hours_ago=24 * 9)] + [news(i, "B", hours_ago=i) for i in range(2)]
            + [news(0, "C", hours_ago=24 * 20)])

    def test_counts_ratio_latest(self):
        d = feed_es.news_digest("kr", "A", NOW, index=self.index)
        # 앞 7건은 30~150시간 전이라 모두 7일 안이다. 9일 전 기사는 어느 창에도 들지 않는다
        assert (d["count_24h"], d["count_7d"]) == (6, 13)
        assert d["ratio"] == feed_es.ratio_of(6, 7) == 6.0
        assert d["latest_at"] == next(x for x in self.docs if x["symbol"] == "A")["published_at"]

    def test_below_threshold_has_no_ratio(self):
        assert feed_es.news_digest("kr", "B", NOW, index=self.index)["ratio"] is None
        # 직전 7일 자료가 적으면 배수가 튀므로 내지 않는다
        assert feed_es.news_digest("kr", "D", NOW, index=self.index)["ratio"] is None

    def test_latest_outside_window(self):
        d = feed_es.news_digest("kr", "C", NOW, index=self.index)
        assert (d["count_24h"], d["count_7d"], d["ratio"]) == (0, 0, None) and d["latest_at"] is not None
        assert feed_es.news_digest("kr", "Z", NOW, index=self.index)["latest_at"] is None

    def test_busy_symbols_only_given_pairs(self):
        assert [r["symbol"] for r in feed_es.busy_symbols([("kr", "A"), ("kr", "B"), ("kr", "D")], NOW,
                                                                    index=self.index)] == ["A"]
        assert feed_es.busy_symbols([("kr", "B")], NOW, index=self.index) == []
        assert feed_es.busy_symbols([], NOW, index=self.index) == []


def titled(i, symbol, title, hours_ago):
    return {**news(i, symbol, hours_ago=hours_ago), "title": title}


class StoriesQueryTests(EsCase):
    # E: 같은 이야기 3건(24시간 안) + 30시간 전 1건. F: E와 같은 이야기 1건, 다른 이야기 2건. G: 내 종목이 아님
    docs = ([titled(i, "E", "반도체 공장 미야기현 건설 추진", i) for i in range(3)] + [titled(9, "E", "반도체 공장 미야기현 건설", 30)]
            + [titled(0, "F", "반도체 공장 미야기현 추진 보도", 1)] + [titled(i, "F", "실적 발표 영업이익 증가", i) for i in (2, 3)]
            + [titled(i, "G", "실적 발표 영업이익 감소", i) for i in range(5)])

    def test_top_stories_last_24h_only(self):
        st = feed_es.top_stories("kr", "E", NOW, index=self.index)
        assert [(s["count"], s["doc_id"]) for s in st] == [(3, "dE0")]

    def test_feed_stories_mix_my_symbols(self):
        st = feed_es.feed_stories([("kr", "E"), ("kr", "F")], NOW, index=self.index)
        assert [(s["count"], [x["symbol"] for x in s["symbols"]]) for s in st] == [(4, ["E", "F"]), (2, ["F"])]
        assert feed_es.feed_stories([], NOW, index=self.index) == []


def row(i, title, symbol="005930"):
    return {"title": title, "url": f"u{i}", "doc_id": f"d{i}", "market": "kr", "symbol": symbol}


class GroupTitlesTests(TestCase):
    def test_groups_same_story_and_drops_common_words(self):
        rows = [row(0, "삼성전자, 2027년형 AI TV 스포츠 모드 8개 종목으로 확대"),
                row(1, "삼성전자, 2027년형 삼성 AI TV에 스포츠 모드 적용한다"),
                row(2, "삼성전자 노조 파업 예고"),
                row(3, "삼성전자 AI TV 스포츠 모드 공개"),
                row(4, "삼성전자 노조 파업 돌입 예고"),
                row(5, "삼성전자 신고가")] + [row(10 + i, f"삼성전자 소식{i} 단신{i}") for i in range(10)]
        got = feed_es.group_titles(rows)
        # '삼성전자'는 모든 제목에 있어 묶는 근거가 아니다('신고가'만 남아 빠진다). 한 건뿐인 이야기는 빠지고, 대표는 묶음의 가장 최근 기사
        assert [(g["doc_id"], g["count"]) for g in got] == [("d0", 3), ("d2", 2)]
        assert got[0] == {"title": rows[0]["title"], "url": "u0", "doc_id": "d0", "market": "kr", "symbol": "005930",
                          "count": 3, "symbols": [{"market": "kr", "symbol": "005930"}]}

    def test_same_article_in_two_symbols_counts_once(self):
        # 한 기사가 두 종목에 따로 색인돼도 기사 1건이다(1건짜리 이야기는 보이지 않는다)
        rows = [row(0, "삼성전자 SK하이닉스 메모리 가격 인상", "005930"), row(0, "삼성전자 SK하이닉스 메모리 가격 인상", "000660")]
        assert feed_es.group_titles(rows) == []
        rows.append(row(1, "메모리 가격 인상 전망", "000660"))
        st = feed_es.group_titles(rows)[0]
        assert st["count"] == 2 and st["symbol"] == "005930"
        assert st["symbols"] == [{"market": "kr", "symbol": "000660"}, {"market": "kr", "symbol": "005930"}]

    def test_common_words_counted_per_symbol(self):
        # 종목 다섯이 섞이면 각 이름은 전체의 20%라 전체로 세면 안 걸러진다. 종목마다 세면 이름만으로는 묶이지 않는다
        rows = [row(10 * k + j, f"종목{k} 회사{k} 소식{k}{j}", f"S{k}") for k in range(5) for j in range(8)]
        assert feed_es.group_titles(rows) == []

    def test_story_lists_symbols_by_count(self):
        # 피드는 여러 종목 기사를 함께 묶는다. 종목은 그 이야기 기사가 많은 순
        rows = [row(0, "뉴욕증시 AI 투자 불안 하락 마감", "NVDA"), row(1, "뉴욕증시 AI 투자 우려 하락", "000660"),
                row(2, "뉴욕증시 AI 투자 하락 마감", "000660")]
        assert feed_es.group_titles(rows)[0]["symbols"] == [{"market": "kr", "symbol": "000660"}, {"market": "kr", "symbol": "NVDA"}]

    def test_empty_and_top_limit(self):
        assert feed_es.group_titles([]) == []
        rows = [row(10 * k + j, f"이야기{k} 사건{k} 내용{j}") for k in range(5) for j in range(2)]
        assert len(feed_es.group_titles(rows)) == feed_es.STORY_TOP


class DigestViewTests(TestCase):
    URL = "/api/instruments/kr/005930/digest"

    def setUp(self):
        cache.clear()
        self.inst = Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")
        for days, ev, title in [(1, "dilution", "유상증자결정"), (3, "dilution", "전환사채"), (2, "shelf", "일괄신고"),
                                (0, None, "분기보고서"), (40, "dilution", "옛 증자")]:
            Disclosure.objects.create(instrument=self.inst, filed_at=NOW - timedelta(days=days), form="f",
                                      title=title, event_type=ev, source_id=title)

    def test_disclosures_and_news(self):
        news_part = {"count_24h": 6, "count_7d": 12, "ratio": 6.0, "latest_at": "x"}
        story = [{"title": "t", "url": "u", "doc_id": "d", "count": 3}]
        with mock.patch("feed.es.news_digest", return_value=dict(news_part)) as m, \
                mock.patch("feed.es.top_stories", return_value=story):
            body = self.client.get(self.URL).json()
        assert m.call_args.args[:2] == ("kr", "005930")
        assert body["news"] == {**news_part, "stories": story} and body["method"] == "digest@1" and body["as_of"]
        d = body["disclosures"]
        # 30일 안 4건, 가장 최근은 종류 없는 분기보고서. 종류별은 건수와 가장 최근 건
        assert d["count"] == 4 and d["days"] == 30 and d["latest"]["title"] == "분기보고서"
        ev = {e["event_type"]: (e["count"], e["latest"]["title"]) for e in d["events"]}
        assert ev == {"dilution": (2, "유상증자결정"), "shelf": (1, "일괄신고")}

    def test_es_down_still_gives_disclosures(self):
        with mock.patch("feed.es.news_digest", side_effect=feed_es.FeedUnavailable("x")):
            r = self.client.get(self.URL)
        assert r.status_code == 200 and r.json()["news"] is None and r.json()["disclosures"]["count"] == 4

    def test_cached_for_a_minute_but_not_when_es_down(self):
        part = {"count_24h": 0, "count_7d": 0, "ratio": None, "latest_at": None}
        with mock.patch("feed.es.news_digest", side_effect=feed_es.FeedUnavailable("x")):
            self.client.get(self.URL)
        with mock.patch("feed.es.news_digest", return_value=dict(part)) as m, mock.patch("feed.es.top_stories", return_value=[]):
            self.client.get(self.URL)
            self.client.get(self.URL)
        # ES가 꺼진 응답은 캐시하지 않아 다음 요청이 다시 묻고, 그 응답은 두 번째 요청에 다시 쓴다
        assert m.call_count == 1

    def test_unknown_symbol_404(self):
        assert self.client.get("/api/instruments/kr/999999/digest").status_code == 404
