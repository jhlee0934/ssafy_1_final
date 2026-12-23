"""종목 뉴스 요약(설계 docs/superpowers/specs/2026-12-21-news-llm-summary-design.md). Claude 호출과 ES 조회는 목으로 바꾼다."""
import json
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import anthropic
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
        _, count, _ = summary.build_input("가나", "kr", rows)
        assert count == 5

    def test_build_input_stories_then_extra(self):
        story = [row(i, title="삼성 HBM 공급 계약 체결 소식", doc=f"s{i}") for i in range(3)]
        rows = story + [row(10 + i) for i in range(10)]
        text, count, sources = summary.build_input("삼성전자", "kr", rows)
        assert count == 13
        assert "삼성 HBM 공급 계약 체결 소식" in text and "3건" in text
        extra = [r for r in rows[3:] if r["title"] in text]
        assert len(extra) == summary.MAX_EXTRA == 8
        # 묶음 대표 기사는 추가 목록에 다시 넣지 않는다
        assert text.count("삼성 HBM 공급 계약 체결 소식") == 1
        # 근거 출처는 프롬프트에 넣은 기사 그대로다: 묶음 대표 1건(3건짜리) + 추가 기사 8건, 프롬프트 순서
        assert sources[0] == {"title": "삼성 HBM 공급 계약 체결 소식", "url": "https://x/0", "doc_id": "s0", "count": 3}
        assert [(s["url"], s["doc_id"]) for s in sources[1:]] == [(r["url"], r["doc_id"]) for r in extra] and {s["count"] for s in sources[1:]} == {1}
        assert all(s["title"] in text for s in sources)

    def test_build_input_strips_html(self):
        rows = [row(0, title="<b>삼성</b> &quot;HBM&quot; 공급", desc="<b>요약</b> &amp; 설명")] + [row(i) for i in range(1, 5)]
        text, _, sources = summary.build_input("삼성전자", "kr", rows)
        assert "<b>" not in text and "&quot;" not in text and "&amp;" not in text
        assert '"HBM"' in text
        assert '삼성 "HBM" 공급' in [s["title"] for s in sources]

    def test_violates(self):
        # 권유형·판정만 막는다(2026-12-22 사용자 결정). 사실 서술의 '매수'·'안전'은 통과한다
        for bad in ["매수 의견이 늘었다", "저평가 구간이라는 분석", "목표가 상향이 이어졌다", "지금 매수하세요",
                    "매도 추천이 나왔다", "비중 확대를 권했다", "주가가 반등할 것으로 전망된다.",
                    "증권사들은 목표주가를 12만원으로 올렸다.", "주가 전망이 엇갈린다",
                    # 같은 권유를 풀어 쓴 꼴(최종 리뷰 지적)
                    "지금은 매수해야 할 때입니다.", "반도체 묶음 비중을 줄이세요.", "채권 비중을 늘리는 것이 좋습니다.",
                    "보유 종목을 정리하세요.", "매도할 때다"]:
            assert summary.violates(bad), bad
        for ok in ["외국인 순매수가 이어졌다", "공개매수를 발표했다", "자사주 매수 계획을 공시했다", "안전자산 선호가 커졌다",
                   "4분기 실적 전망치를 내놓았다", "실적 발표가 있었다", "주가가 3% 올랐다"]:
            assert not summary.violates(ok), ok

    def test_keep_lines(self):
        assert summary.keep_lines("- 실적이 늘었다.\n\n- 지금 매수하세요.\n  - 공장을 지었다.  ") == \
            ["- 실적이 늘었다.", "- 공장을 지었다."]

NOW = datetime(2026, 12, 21, 9, tzinfo=KST)


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m", NEWS_SUMMARY_DAILY_LIMIT=2)
class GetSummaryTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.rows = mock.patch("feed.es.recent_rows", return_value=[row(i) for i in range(6)]).start()
        self.call = mock.patch("feed.summary.call_claude", return_value="실적 발표 기사가 많았다.").start()
        self.addCleanup(mock.patch.stopall)

    def get(self, symbol="A", now=NOW):
        return summary.get_summary("kr", symbol, "가나", now)

    def test_few_articles_no_call(self):
        self.rows.return_value = [row(i) for i in range(4)]
        r = self.get()
        assert (r["summary"], r["reason"], r["count"]) == (None, "few_articles", 4)
        assert r["sources"] == []
        # 화면 문구가 기준 건수를 박아 두지 않도록 응답에 넣는다
        assert r["min_count"] == es.MIN_24H
        assert self.call.call_count == 0

    def test_same_hour_calls_once(self):
        a, b = self.get(), self.get(now=NOW + timedelta(minutes=19))
        assert self.call.call_count == 1
        assert a["summary"] == b["summary"] == "실적 발표 기사가 많았다."
        assert a["reason"] is None and a["count"] == 6 and a["method"] == "news-summary@1" and a["model"] == "m"
        assert a["sources"] and a["sources"] == b["sources"] and all(s["title"] in self.call.call_args.args[0] for s in a["sources"])

    def test_next_hour_calls_again(self):
        # 09:00은 09시 회차 색인 전(HH:20 전)이라 08시까지 24시간, 09:20부터 09시까지 24시간으로 새로 만든다
        a = self.get()
        assert a["to"] == datetime(2026, 12, 21, 8, tzinfo=KST).isoformat()
        assert self.rows.call_args.args == ("kr", "A", datetime(2026, 12, 21, 8, tzinfo=KST))
        b = self.get(now=NOW + timedelta(minutes=20))
        assert b["to"] == datetime(2026, 12, 21, 9, tzinfo=KST).isoformat()
        assert self.call.call_count == 2

    def test_banned_output_not_cached(self):
        self.call.return_value = "매수 의견이 많다."
        assert self.get()["reason"] == "unavailable"
        assert self.get()["reason"] == "unavailable"
        assert self.call.call_count == 1

    def test_rejected_output_not_retried_same_hour(self):
        # 금지어 거절은 같은 기사로 다시 불러도 대개 또 걸린다. 10분마다 다시 부르면 하루 상한을 태운다
        self.call.return_value = "매수 의견이 많다."
        # 쉼(10분)은 실제 시계로 흐르므로 0으로 두어 쉼과 상관없이 그날 캐시로 막히는지 본다
        with mock.patch("feed.summary.BACKOFF_SECONDS", 0):
            self.get()
            assert self.get(now=NOW + timedelta(minutes=10))["reason"] == "unavailable"
        assert self.call.call_count == 1

    def test_few_articles_rechecked_within_hour(self):
        # 기사 부족은 Claude를 안 부르므로 짧게만 캐시한다. 새벽에 연 종목이 그날 기사가 쌓여도 요약 없이 굳지 않게 한다
        self.rows.return_value = [row(i) for i in range(4)]
        # 캐시 만료는 실제 시계로 흐르므로 0으로 두어 하루 캐시가 아님을 본다
        with mock.patch("feed.summary.FEW_ARTICLES_TTL", 0):
            assert self.get()["reason"] == "few_articles"
        self.rows.return_value = [row(i) for i in range(6)]
        assert self.get(now=NOW + timedelta(minutes=10))["summary"] == "실적 발표 기사가 많았다."

    def test_banned_line_dropped(self):
        self.call.return_value = "- 실적이 늘었다.\n- 지금 매수하세요.\n- 공장을 지었다."
        assert self.get()["summary"] == "- 실적이 늘었다.\n- 공장을 지었다."

    def test_all_lines_banned_unavailable(self):
        self.call.return_value = "- 목표가 상향.\n- 매도 추천."
        r = self.get()
        assert (r["summary"], r["reason"]) == (None, "unavailable")
        assert r["sources"] == []
        self.get(now=NOW + timedelta(minutes=10))
        assert self.call.call_count == 1

    def test_too_long_not_cached(self):
        self.call.return_value = "가" * (summary.MAX_CHARS + 1)
        r = self.get()
        assert (r["summary"], r["reason"]) == (None, "unavailable")

    def test_daily_limit(self):
        assert [self.get(s)["reason"] for s in ("A", "B", "C")] == [None, None, "daily_limit"]
        assert self.call.call_count == 2

    @override_settings(ANTHROPIC_MODEL="")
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
        # 기다리는 쪽은 기사도 읽지 않는다(첫 화면 브리핑에 몰린 요청이 조회를 되풀이하지 않게)
        self.rows.assert_not_called()

    def test_failure_refunds_daily_limit(self):
        # Claude API가 꺼져 실패가 쌓여도, 살아난 뒤 그날 요약이 daily_limit으로 막히지 않는다(상한 2)
        self.call.side_effect = summary.SummaryUnavailable("x")
        with mock.patch("feed.summary.BACKOFF_SECONDS", 0):
            for minute in (0, 1, 2):
                assert self.get(now=NOW + timedelta(minutes=minute))["reason"] == "unavailable"
        self.call.side_effect = None
        assert [self.get(s, now=NOW + timedelta(minutes=5))["reason"] for s in ("B", "C")] == [None, None]


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m")
class CallClaudeTests(SimpleTestCase):
    def create(self, text="요약 문장.", stop_reason="end_turn", exc=None):
        msg = mock.Mock(stop_reason=stop_reason, content=[mock.Mock(type="text", text=text)])
        return mock.patch("feed.summary.anthropic.Anthropic", **{"return_value.messages.create.side_effect": exc,
                                                                 "return_value.messages.create.return_value": msg})

    def test_ok(self):
        with self.create(text=" 요약 문장. ") as c:
            assert summary.call_claude("입력") == "요약 문장."
        assert c.call_args.kwargs == {"api_key": "k", "timeout": summary.TIMEOUT, "max_retries": 0}
        kw = c.return_value.messages.create.call_args.kwargs
        # 생각 토큰이 max_tokens를 먼저 쓰지 않게 끈다
        assert kw["model"] == "m" and kw["max_tokens"] == summary.MAX_TOKENS
        # 생각 끄기는 effort high 이하에서만 받는다
        assert kw["thinking"] == {"type": "disabled"} and kw["output_config"] == {"effort": "low"}
        assert kw["system"] == summary.SYSTEM_PROMPT

    def test_truncated_or_refused_output_is_unavailable(self):
        for reason in ("max_tokens", "refusal"):
            with self.create(stop_reason=reason), self.assertRaises(summary.SummaryUnavailable):
                summary.call_claude("입력")

    def test_errors_are_unavailable(self):
        req = mock.Mock()
        errors = (anthropic.APIStatusError("boom k", response=mock.Mock(status_code=500, headers={}), body=None),
                  anthropic.APITimeoutError(request=req), anthropic.APIConnectionError(request=req),
                  anthropic.APIResponseValidationError(response=mock.Mock(status_code=200, headers={}), body=None))
        for ctx in [self.create(text="  ")] + [self.create(exc=e) for e in errors]:
            with ctx, self.assertRaises(summary.SummaryUnavailable) as e:
                summary.call_claude("입력")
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
        # 캐시된 요약은 Claude를 부르지 않으므로 같은 종목을 여러 번 열어도 429가 나지 않는다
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


def mrow(i: int, title: str, symbol: str = "A") -> dict:
    return {**row(i, title=title, doc=f"m{i}", symbol=symbol), "description": None}


def market_day(n_story: int = 25, n_other: int = 0) -> list[dict]:
    """같은 이야기 기사 n_story건 + 따로 노는 기사 n_other건. 이야기는 종목 여섯에 나눈다: 한 종목에 몰리면 그 낱말이
    그 종목 '어디에나 있는 낱말'로 걸러져 묶이지 않는다(es.STORY_COMMON)."""
    story = [mrow(i, "반도체 수출 호조 이어져 업황 회복", symbol="ABCDEF"[i % 6]) for i in range(n_story)]
    return story + [mrow(100 + i, f"기사{i} 고유낱말{i} 다른낱말{i}") for i in range(n_other)]


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m", NEWS_SUMMARY_DAILY_LIMIT=5)
class GetBriefingTests(TestCase):
    def setUp(self):
        cache.clear()
        Instrument.objects.create(market="kr", symbol="A", currency="KRW", name="가나전자")
        Instrument.objects.create(market="kr", symbol="B", currency="KRW", name="다라반도체")
        self.rows = mock.patch("feed.es.market_rows", return_value=market_day()).start()
        self.call = mock.patch("feed.summary.call_claude", return_value="반도체 수출 기사가 많았다.").start()
        self.addCleanup(mock.patch.stopall)

    def test_window_ends_at_full_run_and_names_stocks(self):
        b = summary.get_briefing("kr", NOW)
        assert b["summary"] == "반도체 수출 기사가 많았다." and b["market"] == "kr"
        assert b["method"] == summary.BRIEFING_METHOD and b["min_count"] == summary.BRIEFING_MIN
        # 09:00 요청은 아직 09시 회차 색인 전(HH:20 전)이라 창 끝이 08시다
        assert b["to"] == datetime(2026, 12, 21, 8, tzinfo=KST).isoformat()
        assert self.rows.call_args.args == ("kr", datetime(2026, 12, 21, 8, tzinfo=KST))
        prompt, system, max_tokens = self.call.call_args.args
        assert "가나전자" in prompt and "다라반도체" in prompt and "25건" in prompt
        assert b["sources"] == [{"title": "반도체 수출 호조 이어져 업황 회복", "url": "https://x/0", "doc_id": "m0", "count": 25}]
        assert system == summary.BRIEFING_SYSTEM_PROMPT and max_tokens == summary.BRIEFING_MAX_TOKENS

    def test_same_hour_calls_once_next_hour_again(self):
        summary.get_briefing("kr", NOW)
        summary.get_briefing("kr", NOW + timedelta(minutes=19))
        assert self.call.call_count == 1
        # 09:20부터는 09시까지 창으로 새로 만든다
        assert summary.get_briefing("kr", NOW + timedelta(minutes=20))["to"] == datetime(2026, 12, 21, 9, tzinfo=KST).isoformat()
        assert self.call.call_count == 2

    def test_same_hour_cached_and_separate_from_stock_summary(self):
        summary.get_briefing("kr", NOW)
        summary.get_briefing("kr", NOW + timedelta(minutes=10))
        assert self.call.call_count == 1
        # 종목 'kr:A' 요약과 캐시 키가 겹치지 않는다
        with mock.patch("feed.es.recent_rows", return_value=[row(i) for i in range(6)]):
            summary.get_summary("kr", "A", "가나전자", NOW)
        assert self.call.call_count == 2

    def test_few_articles_no_call(self):
        self.rows.return_value = market_day(n_story=5, n_other=10)
        b = summary.get_briefing("kr", NOW)
        assert b["reason"] == "few_articles" and b["count"] == 15 and b["summary"] is None
        self.call.assert_not_called()

    def test_no_story_no_call(self):
        # 기사는 많아도 묶인 이야기가 없으면 보낼 것이 없다
        self.rows.return_value = market_day(n_story=0, n_other=30)
        assert summary.get_briefing("kr", NOW)["reason"] == "few_articles"
        self.call.assert_not_called()

    def test_claude_failure_backs_off(self):
        self.call.side_effect = summary.SummaryUnavailable("x")
        b = summary.get_briefing("kr", NOW)
        # 요약이 안 나갔으면 근거 출처도 주지 않는다
        assert b["reason"] == "unavailable" and b["sources"] == []
        assert summary.get_briefing("kr", NOW + timedelta(minutes=1))["reason"] == "unavailable"
        assert self.call.call_count == 1

    def test_capped_pool_is_flagged(self):
        assert summary.get_briefing("kr", NOW)["capped"] is False
        with mock.patch("feed.es.BRIEFING_POOL", 25):
            assert summary.get_briefing("us", NOW)["capped"] is True

    def test_banned_output_rejected(self):
        self.call.return_value = "반도체주 매수 의견이 늘었다."
        b = summary.get_briefing("kr", NOW)
        assert b["summary"] is None and b["reason"] == "unavailable"


class PureBriefingTests(SimpleTestCase):
    def test_slot_crosses_day_and_year(self):
        # 00:10 KST는 아직 00시 회차 전이라 전날 23시 창이고, 00:20에 끝난다
        now = datetime(2027, 1, 1, 0, 10, tzinfo=KST)
        assert summary.summary_slot(now) == datetime(2026, 12, 31, 23, tzinfo=KST)
        assert summary.slot_expire(summary.summary_slot(now), now) == 600
        # UTC로 들어와도 KST 정각으로 자른다
        utc = datetime(2026, 12, 21, 15, 20, tzinfo=timezone.utc)
        assert summary.summary_slot(utc) == datetime(2026, 12, 22, 0, tzinfo=KST)
        assert summary.slot_expire(summary.summary_slot(utc), utc) == 3600

    def test_fact_title_story_kept(self):
        # 순매수 시황은 사실 서술이라 이제 브리핑에 싣는다(권유형만 막는다, 2026-12-22)
        rows = [mrow(i, "외국인 반도체주 순매수 행진 이어져", symbol="ABCDEF"[i % 6]) for i in range(30)]
        rows += [mrow(100 + i, "전력망 투자 확대 계획 발표", symbol="ABCDEF"[i % 6]) for i in range(10)]
        prompt, count, n, _ = summary.build_briefing_input("kr", rows, {})
        assert n == 2 and "전력망" in prompt and "순매수" in prompt and count == 40

    def test_market_rows_only_title_hits(self):
        with mock.patch("feed.es.search", return_value={"hits": {"hits": []}}) as s:
            es.market_rows("us", NOW)
        assert '{"term": {"title_hit": true}}' in json.dumps(s.call_args.args[1]["query"])

    def test_briefing_input_falls_back_to_symbol(self):
        prompt, count, n, sources = summary.build_briefing_input("kr", market_day(), {("kr", "A"): "가나전자"})
        assert sources == [{"title": "반도체 수출 호조 이어져 업황 회복", "url": "https://x/0", "doc_id": "m0", "count": 25}]
        assert "가나전자" in prompt and "B" in prompt and count == 25 and n == 1

    def test_story_groups_top(self):
        rows = []
        for k in range(5):
            rows += [mrow(10 * k + i, f"주제{k} 핵심낱말{k} 공통어휘{k}") for i in range(3)]
        assert len(es.story_groups(rows)) == es.STORY_TOP == 3
        assert len(es.story_groups(rows, top=8)) == 5


class NewsBriefingViewTests(TestCase):
    def test_public_and_validates_market(self):
        with mock.patch("feed.summary.get_briefing", return_value={"summary": "요약"}) as g:
            r = self.client.get("/api/news/briefing?market=us")
            assert r.status_code == 200 and r.json() == {"summary": "요약"}
            assert g.call_args.args[0] == "us"
            assert self.client.get("/api/news/briefing?market=jp").status_code == 400
            assert self.client.get("/api/news/briefing").status_code == 400


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m", NEWS_SUMMARY_DAILY_LIMIT=2)
class GenerateHookTests(SimpleTestCase):
    """해설·진단이 함께 쓰는 _generate 인자(설계 2026-12-22-ai-commentary-diagnosis-design.md '공용 생성 틀')."""

    def setUp(self):
        cache.clear()
        self.call = mock.patch("feed.summary.call_claude", return_value="- 한 줄").start()
        self.addCleanup(mock.patch.stopall)
        self.fetch = mock.Mock(return_value=("p", {}, None))

    def gen(self, key="k1", **kw):
        return summary._generate(key, NOW, {"x": 1}, self.fetch, "sys", 100, 300, 3600, **kw)

    @staticmethod
    def rule(reason, base):
        return {**base, "rule": True, "reason": reason}

    @override_settings(ANTHROPIC_MODEL="")
    def test_fallback_used_and_cached_when_key_missing(self):
        r = self.gen(fallback=self.rule, fallback_ttl=600)
        assert r == {"x": 1, "rule": True, "reason": "unavailable"}
        assert cache.get("k1") == r
        assert self.fetch.call_count == 0

    def test_finish_none_falls_back_and_caches(self):
        r = self.gen(finish=lambda text: None, fallback=self.rule)
        assert r["rule"] is True and r["reason"] == "unavailable"
        assert cache.get("k1") == r
        assert self.call.call_count == 1

    def test_finish_result_merged(self):
        r = self.gen(finish=lambda text: {"lines": [text]})
        assert r["lines"] == ["- 한 줄"] and r["x"] == 1 and r["generated_at"]

    def test_fetch_reason_short_circuits(self):
        self.fetch.return_value = ("p", {"count": 1}, "no_score")
        r = self.gen()
        assert r["reason"] == "no_score" and r["count"] == 1
        assert self.call.call_count == 0

    def test_daily_limit_uses_fallback(self):
        rs = [self.gen(key=k, fallback=self.rule, fallback_ttl=600) for k in ("a", "b", "c")]
        assert rs[2] == {"x": 1, "rule": True, "reason": "daily_limit"}
        assert self.call.call_count == 2

    @override_settings(NEWS_SUMMARY_DAILY_LIMIT=10)
    def test_share_leaves_room_for_news(self):
        # 해설·진단이 상한을 다 쓰면 규칙 문장 대체가 없는 요약·브리핑 칸이 빈다(MR !113 리뷰). 해설·진단은 몫까지만 쓴다
        rs = [self.gen(key=f"ai{i}", fallback=self.rule, share=0.7) for i in range(9)]
        assert [r.get("reason") for r in rs].count("daily_limit") == 2 and self.call.call_count == 7
        # 막힌 시도는 횟수에서 되돌려 요약·브리핑 몫(3회)을 갉아먹지 않는다
        assert [self.gen(key=f"news{i}").get("reason") for i in range(4)] == [None, None, None, "daily_limit"]
