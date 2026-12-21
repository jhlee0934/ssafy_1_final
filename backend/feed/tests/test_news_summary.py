"""종목 뉴스 요약(설계 docs/superpowers/specs/2026-12-21-news-llm-summary-design.md). OpenAI 호출과 ES 조회는 목으로 바꾼다."""
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import requests
from django.core.cache import cache
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from feed import es, summary
from feed.es import KST, FeedUnavailable
from market.models import Instrument


def row(i: int, title: str = None, doc: str = None, desc: str = "설명", symbol: str = "A") -> dict:
    return {"title": title or f"기사{i} 고유낱말{i} 다른낱말{i}", "description": desc, "doc_id": doc or f"d{i}",
            "market": "kr", "symbol": symbol, "url": f"https://x/{i}",
            "published_at": (datetime(2026, 12, 21, 9, tzinfo=KST) - timedelta(minutes=i)).isoformat()}


class PureTests(SimpleTestCase):
    def test_summary_day_boundary(self):
        before = datetime(2026, 12, 21, 1, 59, tzinfo=KST)
        at = datetime(2026, 12, 21, 2, 0, tzinfo=KST)
        assert summary.summary_day(before) == date(2026, 12, 20)
        assert summary.summary_day(at) == date(2026, 12, 21)
        # UTC로 들어와도 KST로 본다(17:00 UTC = 다음 날 02:00 KST)
        assert summary.summary_day(datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc)) == date(2026, 12, 21)
        assert summary.next_boundary(before) == at
        assert summary.next_boundary(at) == at + timedelta(days=1)

    def test_build_input_counts_distinct_docs(self):
        rows = [row(0, doc="same"), row(0, doc="same", symbol="B")] + [row(i) for i in range(1, 5)]
        _, count = summary.build_input("가나", "kr", rows)
        assert count == 5

    def test_build_input_stories_then_extra(self):
        story = [row(i, title="삼성 HBM 공급 계약 체결 소식", doc=f"s{i}") for i in range(3)]
        rows = story + [row(10 + i) for i in range(10)]
        text, count = summary.build_input("삼성전자", "kr", rows)
        assert count == 13
        assert "삼성 HBM 공급 계약 체결 소식" in text and "3건" in text
        extra = [r for r in rows[3:] if r["title"] in text]
        assert len(extra) == summary.MAX_EXTRA == 8
        # 묶음 대표 기사는 추가 목록에 다시 넣지 않는다
        assert text.count("삼성 HBM 공급 계약 체결 소식") == 1

    def test_build_input_strips_html(self):
        rows = [row(0, title="<b>삼성</b> &quot;HBM&quot; 공급", desc="<b>요약</b> &amp; 설명")] + [row(i) for i in range(1, 5)]
        text, _ = summary.build_input("삼성전자", "kr", rows)
        assert "<b>" not in text and "&quot;" not in text and "&amp;" not in text
        assert '"HBM"' in text

    def test_violates(self):
        for bad in ["매수 의견이 늘었다", "저평가 구간이라는 분석", "목표가 상향이 이어졌다",
                    "증권사들은 목표주가를 12만원으로 올렸다.", "목표 주가가 낮아졌다", "주가가 반등할 것으로 전망된다.",
                    "주가는 상승할 것으로 보인다", "주가 전망이 엇갈린다"]:
            assert summary.violates(bad), bad
        for ok in ["실적 발표가 있었다", "4분기 실적 전망치를 내놓았다", "주가가 3% 올랐다"]:
            assert not summary.violates(ok), ok

NOW = datetime(2026, 12, 21, 9, tzinfo=KST)


@override_settings(OPENAI_API_KEY="k", OPENAI_MODEL="m", NEWS_SUMMARY_DAILY_LIMIT=2)
class GetSummaryTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.rows = mock.patch("feed.es.recent_rows", return_value=[row(i) for i in range(6)]).start()
        self.call = mock.patch("feed.summary.call_openai", return_value="실적 발표 기사가 많았다.").start()
        self.addCleanup(mock.patch.stopall)

    def get(self, symbol="A", now=NOW):
        return summary.get_summary("kr", symbol, "가나", now)

    def test_few_articles_no_call(self):
        self.rows.return_value = [row(i) for i in range(4)]
        r = self.get()
        assert (r["summary"], r["reason"], r["count"]) == (None, "few_articles", 4)
        # 화면 문구가 기준 건수를 박아 두지 않도록 응답에 넣는다
        assert r["min_count"] == es.MIN_24H
        assert self.call.call_count == 0

    def test_same_day_calls_once(self):
        a, b = self.get(), self.get(now=NOW + timedelta(hours=10))
        assert self.call.call_count == 1
        assert a["summary"] == b["summary"] == "실적 발표 기사가 많았다."
        assert a["reason"] is None and a["count"] == 6 and a["method"] == "news-summary@1" and a["model"] == "m"

    def test_next_day_calls_again(self):
        self.get()
        self.get(now=datetime(2026, 12, 22, 2, 0, tzinfo=KST))
        assert self.call.call_count == 2

    def test_banned_output_not_cached(self):
        self.call.return_value = "매수 의견이 많다."
        assert self.get()["reason"] == "unavailable"
        assert self.get()["reason"] == "unavailable"
        assert self.call.call_count == 1

    def test_rejected_output_not_retried_same_day(self):
        # 금지어 거절은 같은 기사로 다시 불러도 대개 또 걸린다. 10분마다 다시 부르면 하루 상한을 태운다
        self.call.return_value = "매수 의견이 많다."
        # 쉼(10분)은 실제 시계로 흐르므로 0으로 두어 쉼과 상관없이 그날 캐시로 막히는지 본다
        with mock.patch("feed.summary.BACKOFF_SECONDS", 0):
            self.get()
            assert self.get(now=NOW + timedelta(hours=3))["reason"] == "unavailable"
        assert self.call.call_count == 1

    def test_few_articles_rechecked_within_day(self):
        # 기사 부족은 OpenAI를 안 부르므로 짧게만 캐시한다. 새벽에 연 종목이 그날 기사가 쌓여도 요약 없이 굳지 않게 한다
        self.rows.return_value = [row(i) for i in range(4)]
        # 캐시 만료는 실제 시계로 흐르므로 0으로 두어 하루 캐시가 아님을 본다
        with mock.patch("feed.summary.FEW_ARTICLES_TTL", 0):
            assert self.get()["reason"] == "few_articles"
        self.rows.return_value = [row(i) for i in range(6)]
        assert self.get(now=NOW + timedelta(hours=2))["summary"] == "실적 발표 기사가 많았다."

    def test_too_long_not_cached(self):
        self.call.return_value = "가" * (summary.MAX_CHARS + 1)
        r = self.get()
        assert (r["summary"], r["reason"]) == (None, "unavailable")

    def test_daily_limit(self):
        assert [self.get(s)["reason"] for s in ("A", "B", "C")] == [None, None, "daily_limit"]
        assert self.call.call_count == 2

    @override_settings(OPENAI_MODEL="")
    def test_missing_key_disables(self):
        assert self.get()["reason"] == "unavailable"
        assert self.call.call_count == 0

    def test_es_down_is_unavailable(self):
        self.rows.side_effect = FeedUnavailable("x")
        assert self.get()["reason"] == "unavailable"

    def test_waiter_gives_up(self):
        cache.add(summary._key("kr", "A", NOW) + ":lock", 1, 60)
        with mock.patch("feed.summary.LOCK_WAIT", 0.1):
            assert self.get()["reason"] == "unavailable"
        assert self.call.call_count == 0


@override_settings(OPENAI_API_KEY="k", OPENAI_MODEL="m")
class CallOpenAiTests(SimpleTestCase):
    def post(self, status=200, body=None, text=None, exc=None):
        resp = mock.Mock(status_code=status)
        resp.json.side_effect = ValueError("not json") if text is not None else None
        resp.json.return_value = body
        return mock.patch("feed.summary.requests.post", side_effect=exc, return_value=resp)

    def test_ok(self):
        with self.post(body={"choices": [{"message": {"content": " 요약 문장. "}}]}) as p:
            assert summary.call_openai("입력") == "요약 문장."
        kw = p.call_args.kwargs
        # max_tokens는 추론 계열 모델이 거절한다. max_completion_tokens는 지금 채팅 모델이 모두 받는다
        assert kw["json"]["model"] == "m" and kw["json"]["max_completion_tokens"] == summary.MAX_TOKENS
        assert "max_tokens" not in kw["json"]
        assert kw["timeout"] == summary.TIMEOUT and kw["headers"]["Authorization"] == "Bearer k"

    def test_truncated_output_is_unavailable(self):
        body = {"choices": [{"message": {"content": "문장이 중간에"}, "finish_reason": "length"}]}
        with self.post(body=body), self.assertRaises(summary.SummaryUnavailable):
            summary.call_openai("입력")

    def test_malformed_response_is_unavailable(self):
        for ctx in (self.post(body={"choices": []}), self.post(text="<html>"), self.post(status=500, body={}),
                    self.post(exc=requests.Timeout("t"))):
            with ctx, self.assertRaises(summary.SummaryUnavailable) as e:
                summary.call_openai("입력")
            assert "k" not in str(e.exception).split()


class NewsSummaryViewTests(TestCase):
    URL = "/api/instruments/kr/005930/news-summary"

    def setUp(self):
        self.user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자")

    def test_requires_login(self):
        # 세션 인증이라 로그인 안 한 요청은 403이다(다른 로그인 필요 API와 같다)
        assert self.client.get(self.URL).status_code == 403

    def test_unknown_instrument_404(self):
        self.client.force_login(self.user)
        assert self.client.get("/api/instruments/kr/999999/news-summary").status_code == 404

    def test_per_user_throttle(self):
        # 한 계정이 종목을 돌며 하루 상한을 다 쓰면 모두가 그날 요약을 못 본다
        self.client.force_login(self.user)
        with mock.patch("feed.summary.get_summary", return_value={"summary": None}), \
                mock.patch("feed.views.NewsSummaryThrottle.get_rate", return_value="2/hour"):
            codes = [self.client.get(self.URL).status_code for _ in range(3)]
        assert codes == [200, 200, 429]

    def test_cache_hit_not_throttled(self):
        # 캐시된 요약은 OpenAI를 부르지 않으므로 같은 종목을 여러 번 열어도 429가 나지 않는다
        self.client.force_login(self.user)
        body = {"summary": "요약", "reason": None}
        with mock.patch("feed.summary.cached", return_value=body), \
                mock.patch("feed.summary.get_summary") as g, \
                mock.patch("feed.views.NewsSummaryThrottle.get_rate", return_value="2/hour"):
            codes = [self.client.get(self.URL).status_code for _ in range(4)]
        assert codes == [200] * 4 and not g.called

    def test_returns_summary(self):
        self.client.force_login(self.user)
        body = {"summary": "요약", "reason": None, "count": 6, "method": "news-summary@1"}
        with mock.patch("feed.summary.get_summary", return_value=body) as g:
            r = self.client.get(self.URL)
        assert r.status_code == 200 and r.json() == body
        assert g.call_args.args[:3] == ("kr", "005930", "삼성전자")
