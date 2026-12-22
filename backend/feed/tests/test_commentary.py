"""종목 AI 해설(설계 docs/superpowers/specs/2026-12-22-ai-commentary-diagnosis-design.md '종목 해설'). Claude와 ES는 목으로 바꾼다."""
import re
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from feed import commentary, summary
from feed.es import KST, FeedUnavailable
from market.fixtures import AS_OF, make_stock
from market.models import RiskScore, VolForecast

NOW = datetime(2026, 12, 2, 9, tzinfo=KST)
UNTIL = datetime(2026, 12, 2, 1, tzinfo=KST)
LLM = "변동성 갈래가 위험 점수를 끌어올리는 구조입니다."
NEWS = {"count_24h": 12, "count_7d": 30, "ratio": 3.2, "latest_at": None}


class PureTests(SimpleTestCase):
    def test_numbers_ok(self):
        facts = "위험 점수 62.4점, 예측 변동성 연 38%, 업종 중앙값 27%, 거래대금 1,234,000원"
        for ok in ["62점입니다", "62.4점입니다", "연 38%입니다", "1,234,000원입니다", "숫자 없음", "-38% 수준"]:
            assert summary.numbers_ok(ok, facts), ok
        for bad in ["45%입니다", "62.41점입니다"]:
            assert not summary.numbers_ok(bad, facts), bad

    def test_rule_lines_describe_structure(self):
        # 화면에 이미 있는 점수·비율을 다시 읽지 않고 그 뜻을 쓴다(2026-12-22 사용자 결정)
        f = {"name": "가나", "grade": 4, "branches": {"vol": 70.0, "drawdown": 40.0}, "penalty": None, "suspended": False,
             "sigma_ann": 0.38, "sector_median": 0.27, "ma200_gap": -0.05, "ma200_days": 30,
             "events": [("희석성 공시", 1), ("감사인 변경", 1)], "news_ratio": 3.2,
             "news_until": UNTIL}
        lines = commentary.rule_lines(f)
        assert lines == ["위험 점수에서 가장 큰 몫을 차지하는 것은 변동성 갈래입니다.",
                         "같은 업종보다 훨씬 크게 출렁이는 편입니다.",
                         "최근 한 달 사이 희석성 공시·감사인 변경이 있었습니다."]
        assert commentary.rule_lines({**f, "events": [("희석성 공시", 2)]})[2] == "최근 한 달 사이 희석성 공시가 있었습니다."
        assert not any(summary.violates(s) for s in lines)
        # 규칙 문장의 숫자도 사실 글에 있어야 한다(LLM 문장과 같은 기준)
        assert all(summary.numbers_ok(s, commentary.facts_text(f)) for s in lines)


    def test_news_names_window_end(self):
        # 기사 창은 01시 회차라 해설(점수 기준일마다 한 번)보다 먼저 넘어간다. '최근 24시간'이라 쓰면 하루 넘게 틀린다
        f = {"name": "가나", "grade": 3, "branches": {}, "penalty": None, "suspended": False, "sigma_ann": 0.3,
             "sector_median": None, "ma200_gap": None, "ma200_days": None, "events": [], "news_ratio": 3.2,
             "news_until": UNTIL}
        text = commentary.facts_text(f)
        assert "12월 2일 01시까지 24시간 기사량: 평소보다 크게 많음" in text and "최근 24시간" not in text
        assert commentary.rule_lines(f) == ["위험 등급은 '보통'입니다.", "가격 출렁임은 잔잔한 편입니다.",
                                            "12월 2일 01시까지 24시간 기사가 평소보다 많았습니다."]
        assert all(summary.numbers_ok(s, text) for s in commentary.rule_lines(f))

    def test_event_penalty_is_not_a_branch(self):
        # 명세서 3.2: 희석성 공시는 갈래 평균이 아니라 총점에 더하는 페널티(0~17.3점)다. 70/40 경계로 읽으면 늘 '낮음'이 된다
        f = {"name": "가나", "grade": 2, "branches": {"vol": 20.0, "drawdown": 25.0, "liquidity": 10.0, "financial": 15.0},
             "penalty": 17.3, "suspended": False, "sigma_ann": None, "sector_median": None, "ma200_gap": None,
             "ma200_days": None, "events": [], "news_ratio": None, "news_until": UNTIL}
        text = commentary.facts_text(f)
        assert "갈래별 위험: 변동성 위험 낮음, 하락 위험 낮음, 유동성 위험 낮음, 재무 위험 낮음" in text and "공시 위험" not in text
        assert "최근 한 해 희석성 공시로 위험 점수에 페널티가 더해짐" in text
        # 총점 = 갈래 평균 + 페널티라 갈래 몫은 값/갈래 수(하락 6.25)이고 페널티(17.3)가 더 크다
        assert commentary.rule_lines(f)[0] == "위험 점수에서 가장 큰 몫을 차지하는 것은 희석성 공시 페널티입니다."
        assert "페널티" not in commentary.facts_text({**f, "penalty": 0.0})

    def test_rule_uses_same_bounds_as_facts(self):
        # 같은 종목인데 Claude를 못 쓴 날만 설명이 달라지지 않게 사실 글과 같은 경계를 쓴다
        f = {"name": "가나", "grade": 3, "branches": {}, "penalty": None, "suspended": False, "sigma_ann": 0.38,
             "sector_median": 0.37, "ma200_gap": 0.1, "ma200_days": None, "events": [], "news_ratio": 1.1,
             "news_until": UNTIL}
        assert "같은 업종과 비슷하게 출렁이는 편" in commentary.facts_text(f)
        assert commentary.rule_lines(f)[1:] == ["같은 업종과 비슷하게 출렁이는 편입니다.", "주가는 200일 이동평균보다 위에 있습니다."]
        assert commentary.rule_lines({**f, "news_ratio": 0.5})[2] == "12월 2일 01시까지 24시간 기사가 평소보다 적었습니다."

    def test_facts_text_without_figures(self):
        # 숫자가 사실 글에 있으면 LLM이 그대로 읽는다(실제 호출로 확인). 서버가 미리 말로 풀어 주고, 숫자 검사가 숫자 든 줄을 뺀다
        f = {"name": "가나", "grade": 4, "branches": {"vol": 70.0, "drawdown": 40.0, "liquidity": 0.0},
             "penalty": None, "suspended": False, "sigma_ann": 0.38, "sector_median": 0.27, "ma200_gap": -0.05, "ma200_days": 30,
             "events": [("희석성 공시", 2)], "news_ratio": 1.0, "news_until": UNTIL}
        text = commentary.facts_text(f)
        for part in ["위험 등급: '높음'", "갈래별 위험: 변동성 위험 높음, 하락 위험 중간, 유동성 위험 낮음",
                     "같은 업종보다 훨씬 크게 출렁이는 편", "주가는 200일 이동평균보다 조금 아래, 몇 주째",
                     "최근 한 달 주의 공시: 희석성 공시 여러 건", "기사량: 평소 수준"]:
            assert part in text, part
        assert not re.search(r"\d+\s*(%|점|건|배|거래일)", text)
        assert not summary.numbers_ok("- 위험 점수는 62점입니다.", text)

    def test_long_three_lines_kept(self):
        # 해석 문장은 숫자 읽기보다 길다. 프롬프트(90자 안쪽)를 조금 넘긴 세 줄도 버리지 않는다
        line = "- " + "가" * 128
        assert len(commentary.summary.llm_lines("\n".join([line] * 3), "", 3)) == 3
        assert len("\n".join([line] * 3)) <= commentary.MAX_CHARS


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m")
class GetCommentaryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.inst = make_stock("kr", "005930", name="가나전자", total=62.4, grade=4, s_vol=70.0)
        VolForecast.objects.create(instrument=self.inst, as_of=AS_OF, sigma_ann=0.38, method="har@1")
        self.news = mock.patch("feed.es.news_digest", return_value=NEWS).start()
        self.call = mock.patch("feed.summary.call_claude", return_value=f"- {LLM}").start()
        self.addCleanup(mock.patch.stopall)

    def get(self, as_of=AS_OF):
        return commentary.get_commentary(self.inst, as_of, NOW)

    def test_shape_and_llm(self):
        r = self.get()
        assert set(r) == {"lines", "source", "reason", "as_of", "generated_at", "model", "method"}
        assert r["lines"] == [LLM] and r["source"] == "llm"
        assert r["as_of"] == AS_OF.isoformat() and r["method"] == "commentary@2"
        # 사실 글에 기사 배수가 들어간다
        assert "12월 2일 01시까지 24시간 기사량: 평소보다 크게 많음" in self.call.call_args.args[0]

    def test_recent_window_line_dropped(self):
        # 해설은 다음 점수 기준일까지(주말이면 사흘) 캐시돼 '최근 24시간'이 틀린 말이 된다. '24'가 사실 글에 있어 숫자 검사도 지난다
        self.call.return_value = f"- 최근 24시간 기사량이 평소보다 많습니다.\n- {LLM}"
        assert self.get()["lines"] == [LLM]
        assert "'최근'으로 바꾸지 않는다" in commentary.SYSTEM_PROMPT

    def test_uses_ai_share_of_daily_limit(self):
        from feed import summary as s
        with mock.patch.object(s, "_generate", wraps=s._generate) as g:
            self.get()
        assert g.call_args.kwargs["share"] == s.AI_SHARE < 1

    def test_no_score_reason(self):
        RiskScore.objects.filter(instrument=self.inst).update(total=None)
        r = self.get()
        assert (r["lines"], r["reason"]) == (None, "no_score")
        assert self.call.call_count == 0

    def test_llm_lines_filtered(self):
        self.call.return_value = f"- {LLM}\n- 지금 매수하세요.\n- 위험 점수는 62점입니다."
        assert self.get()["lines"] == [LLM]

    def test_all_filtered_falls_back_to_rule(self):
        self.call.return_value = "- 지금 매수하세요.\n- 변동성은 연 91%입니다."
        r = self.get()
        assert r["source"] == "rule" and r["lines"][0] == "위험 점수에서 가장 큰 몫을 차지하는 것은 변동성 갈래입니다."

    @override_settings(ANTHROPIC_API_KEY="")
    def test_no_key_rule_and_short_cache(self):
        r = self.get()
        assert r["source"] == "rule" and self.call.call_count == 0
        assert cache.get(commentary.key("kr", "005930", AS_OF)) == r

    def test_cached_by_score_as_of(self):
        self.get()
        self.get()
        assert self.call.call_count == 1
        later = AS_OF + timedelta(days=1)
        RiskScore.objects.create(instrument=self.inst, as_of=later, total=63.0, grade=4, method="pct4+dil@2")
        assert self.get(later)["as_of"] == later.isoformat()
        assert self.call.call_count == 2

    def test_es_down_drops_news_fact(self):
        self.news.side_effect = FeedUnavailable
        f = commentary.build_facts(self.inst, AS_OF, NOW)
        assert f["news_ratio"] is None
        assert self.get()["source"] == "llm"


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m")
class CommentaryViewTests(TestCase):
    URL = "/api/instruments/kr/005930/commentary"

    def setUp(self):
        cache.clear()
        make_stock("kr", "005930", total=62.4, grade=4)
        mock.patch("feed.es.news_digest", return_value=NEWS).start()
        self.call = mock.patch("feed.summary.call_claude", return_value=f"- {LLM}").start()
        self.addCleanup(mock.patch.stopall)

    def test_requires_login(self):
        assert self.client.get(self.URL).status_code in (401, 403)
        assert self.call.call_count == 0

    def test_logged_in(self):
        self.client.force_login(get_user_model().objects.create_user("u@example.com", "pw-1234"))
        r = self.client.get(self.URL)
        assert r.status_code == 200 and r.json()["lines"] == [LLM]
        assert self.client.get("/api/instruments/kr/999999/commentary").status_code == 404
