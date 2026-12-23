from datetime import date, datetime, timedelta, timezone
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from feed import summary
from market.models import PriceDaily
from portfolio.models import Portfolio, PortfolioSnapshot
from risk import performance_summary as ps
from risk.tests.fixtures import make_fx, make_instrument
from risk.tests.test_evaluate import LOCMEM

URL = "/api/portfolio/performance/summary"
STOCK = {"market": "kr", "symbol": "005930", "quantity": 100}
LLM = "- 지수보다 얕게 내려갔습니다.\n- 출렁임은 기준 안에 있습니다.\n- 조정안을 반영한 기록이 있습니다."


def perf(**over):
    day = lambda d, mine, bench: {"date": d, "drawdown": mine, "benchmark_drawdown": bench}  # noqa: E731
    return {"benchmark": "kodex200", "from": "2022-01-03", "as_of": "2026-12-08", "target_sigma": 0.215,
            "series": [day("2022-01-03", 0, 0), day("2022-09-30", -0.098, -0.28), day("2023-07-03", -0.01, -0.1),
                       day("2026-11-02", -0.199, -0.505), day("2026-12-08", -0.174, -0.437)],
            "snapshots": [{"date": "2022-01-03", "from_proposal": True}, {"date": "2023-07-03", "from_proposal": True},
                          {"date": "2024-01-02", "from_proposal": False}, {"date": "2026-11-02", "from_proposal": True}],
            "drawdowns": [{"start": "2022-01-27", "end": "2023-04-03", "depth": -0.098},
                          {"start": "2026-07-01", "end": "2026-12-08", "depth": -0.199}],
            "summary": {"portfolio": {"return": 0.494, "volatility": 0.104, "max_drawdown": -0.199},
                        "benchmark": {"return": 1.294, "volatility": 0.329, "max_drawdown": -0.505}}, **over}


class FactsTests(SimpleTestCase):
    def test_facts_text(self):
        text = ps.facts_text(ps.facts(perf(), "중립형"))
        assert "조회 기간: 2022년 1월부터 2026년 12월까지" in text
        assert "가장 깊었던 낙폭(비교 지수와 견줌): 절반도 안 됨" in text
        assert "중립형 목표 기준과 견줌): 기준보다 여유 있음" in text
        # 지수보다 못한 점도 사실로 넘긴다
        assert "기간 수익률: 이익, 비교 지수보다 낮음" in text
        assert "2026년 7월~2026년 12월" in text and "아직 이어지는 중, 구간 안에 반영한 조정안 2026년 11월" in text
        # 첫 스냅숏과 직접 저장은 조정안으로 세지 않는다
        assert "조정안 반영: 2번" in text
        # 화면에 있는 비율은 넘기지 않는다
        assert "%" not in text and "19.9" not in text

    def test_rule_lines(self):
        lines = ps.rule_lines(ps.facts(perf(), "중립형"))
        assert lines == ["가장 깊었던 낙폭은 비교 지수와 견줘 절반도 안 되는 수준입니다.",
                         "가장 크게 내려간 구간은 2026년 7월에 시작했고, 아직 이어지고 있습니다.",
                         "실현 변동성은 지금 시장으로 정한 중립형 목표 기준 안에 있습니다.",
                         "이 기간에 조정안을 2번 반영했습니다."]
        assert not any(summary.violates(x) for x in lines)

    def test_worse_than_benchmark_and_missing_values(self):
        p = perf(target_sigma=None, drawdowns=[], snapshots=[{"date": "2022-01-03", "from_proposal": True}])
        p["summary"] = {"portfolio": {"return": -0.2, "volatility": None, "max_drawdown": -0.3},
                        "benchmark": {"return": 0.1, "volatility": None, "max_drawdown": 0.0}}
        f = ps.facts(p, "중립형")
        assert "더 큰 수준" in ps.rule_lines(f)[0] and len(ps.rule_lines(f)) == 3
        text = ps.facts_text(f)
        assert "손실, 비교 지수보다 낮음" in text and "출렁임" not in text and "조정안 반영: 없음" in text


@override_settings(CACHES=LOCMEM, ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m")
class SummaryApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(self.user)
        self.p = Portfolio.objects.create(user=self.user)
        make_instrument("kr", "005930", weeks=8, seed=1)
        make_instrument("kr", "069500", weeks=8, seed=2, is_etf=True)
        make_instrument("us", "SPY", weeks=8, seed=3, is_etf=True)
        make_fx(days=60)
        self.call = mock.patch("feed.summary.call_claude", return_value=LLM).start()
        self.addCleanup(mock.patch.stopall)

    def snap(self, day=date(2026, 10, 20)):
        s = PortfolioSnapshot.objects.create(portfolio=self.p, items=[STOCK])
        PortfolioSnapshot.objects.filter(pk=s.pk).update(taken_at=datetime(day.year, day.month, day.day, 3, tzinfo=timezone.utc))

    def test_requires_login(self):
        self.client.logout()
        assert self.client.get(URL).status_code == 403

    def test_shape_and_cache(self):
        self.snap()
        r = self.client.get(URL).json()
        assert set(r) == {"lead", "lines", "source", "reason", "from", "as_of", "whole", "benchmark", "portfolio",
                          "generated_at", "model", "method"}
        assert r["lead"] == "지수보다 얕게 내려갔습니다." and len(r["lines"]) == 2 and r["source"] == "llm"
        with mock.patch("risk.performance_views._performance") as compute:
            assert self.client.get(URL).json() == r
        assert compute.call_count == 0 and self.call.call_count == 1

    def test_key_follows_inputs(self):
        self.snap()
        for q in ({}, {"benchmark": "spy"}, {"from": "2026-11-02"}):
            self.client.get(URL, q)
        assert self.call.call_count == 3
        # 성향을 바꾸면 목표 기준이, 저장하면 이력이 바뀐다
        self.user.risk_profile = "stable"
        self.user.save()
        self.client.get(URL)
        assert self.call.call_count == 4
        self.snap(date(2026, 11, 3))
        self.client.get(URL)
        assert self.call.call_count == 5

    def test_from_before_history_shares_whole_period(self):
        # 이력(10-20부터)보다 긴 기간은 전체와 같은 구간이라 한 번만 만든다
        self.snap()
        whole = self.client.get(URL).json()
        assert whole["whole"] is True
        for day in ("2023-12-08", "2026-06-08", "2026-10-20"):
            assert self.client.get(URL, {"from": day}).json() == whole
        assert self.call.call_count == 1
        assert self.client.get(URL, {"from": "2026-10-21"}).json()["whole"] is False
        assert self.call.call_count == 2

    def test_key_follows_other_market_close(self):
        # 국내 휴장일에 미국 종가만 들어와도 차트의 마지막 날이 바뀌므로, KODEX 200으로 본 요약도 새로 만든다
        self.snap()
        self.client.get(URL)
        row = PriceDaily.objects.filter(instrument__symbol="SPY").latest("date")
        row.pk, row.date = None, row.date + timedelta(days=1)
        row.save(force_insert=True)
        self.client.get(URL)
        assert self.call.call_count == 2

    def test_falls_back_to_rule_lines(self):
        self.snap()
        # 화면 숫자를 옮긴 줄과 권유 줄이 빠져 핵심과 풀이를 채우지 못한다
        self.call.return_value = "- 낙폭은 19.87%였습니다.\n- 지금 매수하세요.\n- 출렁임은 기준 안입니다."
        r = self.client.get(URL).json()
        assert r["source"] == "rule" and r["lead"].startswith("가장 깊었던 낙폭은") and len(r["lines"]) >= 2

    def test_dropped_lead_or_causal_claim(self):
        self.snap()
        rest = "- 둘째 줄입니다.\n- 셋째 줄입니다.\n- 넷째 줄입니다."
        # 핵심 줄만 걸러지면 풀이 줄을 핵심 자리에 올리지 않는다
        self.call.return_value = f"- 낙폭은 지수의 40% 수준입니다.\n{rest}"
        assert self.client.get(URL).json()["source"] == "rule"
        # 조정 효과를 단정한 줄은 빠지고 나머지로 요약한다
        self.call.return_value = f"- 핵심 줄입니다.\n- 조정안을 반영한 덕분에 낙폭이 줄었습니다.\n{rest}"
        r = self.client.get(URL, {"benchmark": "spy"}).json()
        assert (r["source"], r["lead"]) == ("llm", "핵심 줄입니다.") and not any("덕분" in x for x in r["lines"])

    @override_settings(ANTHROPIC_API_KEY="")
    def test_no_key(self):
        self.snap()
        r = self.client.get(URL).json()
        assert (r["source"], r["reason"]) == ("rule", "unavailable") and self.call.call_count == 0

    def test_empty_and_short(self):
        r = self.client.get(URL).json()
        assert (r["lead"], r["lines"], r["reason"]) == (None, None, "empty")
        self.snap(date(2026, 11, 20))
        assert self.client.get(URL).json()["reason"] == "short_history"
        assert self.call.call_count == 0

    def test_bad_params_and_others_portfolio(self):
        assert self.client.get(URL, {"benchmark": "x"}).status_code == 400
        other = Portfolio.objects.create(user=get_user_model().objects.create_user("b@example.com", "pw-123456789"))
        assert self.client.get(URL, {"portfolio": other.id}).status_code == 404
