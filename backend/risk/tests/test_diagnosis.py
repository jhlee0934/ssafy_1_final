"""포트폴리오 AI 진단(설계 docs/superpowers/specs/2026-12-22-ai-commentary-diagnosis-design.md '포트폴리오 진단').
평가·조정안 계산은 목으로 바꾸고, 캐시 키·문장·뷰를 본다."""
import re
from datetime import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.exceptions import ValidationError

from feed import summary
from feed.es import KST
from market.fixtures import AS_OF, make_stock
from market.models import VolForecast
from portfolio.models import Holding, Portfolio
from market import names
from risk import diagnosis

NOW = datetime(2026, 12, 2, 9, tzinfo=KST)
LLM = "위험이 반도체 묶음에 쏠려 함께 흔들릴 수 있는 구조입니다."
EV = {"as_of": {"kr": "2026-12-01"}, "sigma_p": 0.25, "monthly_loss_krw": 1234567,
      "profile": {"target_sigma": 0.2, "asset_limit": 0.35, "cluster_limit": 0.5},
      "warnings": [{"type": "sigma_over_target"}, {"type": "cluster_over_limit", "cluster_id": "g-1"}],
      "allocation": {"current": {"stock": 0.8, "bond": 0.1, "cash": 0.1}, "applied": {"stock": 0.6, "bond": 0.3, "cash": 0.1}},
      "assets": [{"market": "kr", "symbol": "005930", "name": "가나전자", "risk_share": 0.7},
                 {"cash_currency": "KRW", "risk_share": 0.0}],
      "clusters": [{"cluster_id": "g-2", "name": "은행", "risk_share": 0.2},
                   {"cluster_id": "g-1", "name": "반도체", "risk_share": 0.7}]}
SAME = {"stock": 0.8, "bond": 0.1, "cash": 0.1}
BEFORE = {"sigma_p": 0.25, "monthly_loss_krw": 1234567, "max_risk_share": 0.7}
PROP = {"nothing_to_do": True, "steps": [], "risky": [], "remaining": [], "allocation": {"before": SAME, "after": SAME},
        "before": BEFORE, "after": BEFORE,
        "assets": [{"market": "kr", "symbol": "005930", "name": "가나전자", "weight_before": 0.12, "weight_after": 0.12}]}
MOVE = {**PROP, "nothing_to_do": False, "steps": [{"symbol": "005930"}],
        "allocation": {"before": SAME, "after": {"stock": 0.6, "bond": 0.3, "cash": 0.1}},
        "after": {"sigma_p": 0.15, "monthly_loss_krw": 1000000, "max_risk_share": 0.4},
        "assets": [{"market": "kr", "symbol": "005930", "name": "가나전자", "weight_before": 0.12, "weight_after": 0.04}]}


class FactsTests(SimpleTestCase):
    def test_facts_text_has_structure_and_direction(self):
        text = diagnosis.facts_text(diagnosis.facts(EV, MOVE))
        for part in ["전체 출렁임: 투자성향 기준을 넘음", "자산군(기준과 비교): 주식 많이 높음, 채권 많이 낮음, 현금 비슷",
                     "위험 쏠림(묶음): 반도체 절반 넘게(묶음 한도 넘음), 은행 눈에 띄는 몫",
                     "위험 쏠림(자산): 가나전자 절반 넘게", "조정안 뒤 자산군: 주식 낮춤, 채권 높임",
                     "조정안 뒤 예상 출렁임: 크게 줄어듦", "조정안 뒤 월간 예상 손실: 조금 줄어듦"]:
            assert part in text, part
        # 숫자가 있으면 LLM이 그대로 읽는다(실제 호출로 확인). 종목별 비중도 넘기지 않는다(트리맵이 보여 준다)
        assert not re.search(r"\d", text)

    def test_rule_lines_describe_structure(self):
        f = diagnosis.facts(EV, MOVE)
        lines = diagnosis.rule_lines(f)
        assert lines == ["전체 출렁임이 투자성향 기준을 넘습니다.", "위험이 가장 많이 몰린 묶음은 반도체입니다.",
                         "조정안은 주식 비중을 낮추고 채권 비중을 높이는 방향입니다."]
        assert not any(summary.violates(s) for s in lines)
        assert all(summary.numbers_ok(s, diagnosis.facts_text(f)) for s in lines)

    def test_rule_nothing_to_do(self):
        ev = {**EV, "sigma_p": 0.15, "clusters": []}
        assert diagnosis.rule_lines(diagnosis.facts(ev, PROP)) == [
            "전체 출렁임은 투자성향 기준 안에 있습니다.", "위험이 가장 많이 몰린 자산은 가나전자입니다.",
            "조정안에는 지금 바꿀 것이 없습니다."]

    def test_names_shortened_like_screen(self):
        # 화면(frontend/src/stocks.js shortName, copy.js groupName)과 같은 이름을 쓴다
        assert names.short_name("삼성전자(주)", "kr") == "삼성전자"
        assert names.short_name("주식회사 탑엔지니어링", "kr") == "탑엔지니어링"
        assert names.short_name("Apple Inc. - Common Stock", "us") == "Apple Inc."
        assert names.short_name("Alphabet Inc. - Class A Common Stock", "us") == "Alphabet Inc. (A)"
        assert names.short_name("SPDR S&P 500 ETF Trust", "us") == "SPDR S&P 500 ETF Trust"
        assert names.group_parts("g-1", "반도체·전자 · Applied Materials, Micron Technology") == \
            ("반도체·전자", "Applied Materials, Micron Technology")
        assert names.group_parts("asset-index", None) == ("시장 지수 ETF", None)
        assert names.group_parts("asset-what", None) == ("기타", None)
        assert names.group_parts("kr-solo-000000", "가나(주)") == ("가나", None)
        ev = {**EV, "assets": [{"market": "kr", "symbol": "005930", "name": "가나전자(주)", "risk_share": 0.7}],
              "clusters": [{"cluster_id": "g-1", "name": "반도체·전자 · 가나전자, 다라", "risk_share": 0.7}]}
        f = diagnosis.facts(ev, PROP)
        assert f["top"][0][0] == "가나전자" and f["clusters"][0][0] == "반도체·전자"
        assert "반도체·전자 절반 넘게(묶음 한도 넘음, 대표 종목 가나전자, 다라)" in diagnosis.facts_text(f)

    def test_same_name_groups_get_market(self):
        # 화면 groupLabel처럼 이름이 겹치면 업종 대체 묶음에 시장을 붙인다
        ev = {**EV, "warnings": [], "clusters": [
            {"cluster_id": "g-1", "name": "반도체·전자 · A, B", "risk_share": 0.5},
            {"cluster_id": "kr-sector-반도체·전자", "name": "반도체·전자", "risk_share": 0.2}]}
        assert [c[0] for c in diagnosis.facts(ev, PROP)["clusters"]] == ["반도체·전자", "반도체·전자 (국내)"]

    def test_rule_within_stocks(self):
        prop = {**PROP, "nothing_to_do": False, "steps": [{"symbol": "005930"}]}
        assert diagnosis.rule_lines(diagnosis.facts(EV, prop))[2] == \
            "조정안은 자산군 비율은 그대로 두고 종목 사이에 위험을 나누는 방향입니다."


    def test_no_quantity_change(self):
        # nothing_to_do는 바꿀 것·위험 종목·남는 초과가 모두 없을 때만 참이다(risk/views.py). 수량을 안 바꾸고 초과만 남는 조정안도 있다
        prop = {**PROP, "nothing_to_do": False, "remaining": [{"type": "sigma_over_target"}]}
        f = diagnosis.facts(EV, prop)
        text = diagnosis.facts_text(f)
        assert "조정안: 수량 변화 없음(남는 초과·위험 종목만 짚음)" in text and "조정안 뒤 자산군" not in text
        assert "조정안 뒤에도 예상 변동성이 목표를 넘는다" in text
        assert diagnosis.rule_lines(f)[2] == "조정안은 수량을 바꾸지 않고 주의할 점만 짚습니다."

    def test_change_from_zero(self):
        # 원화 현금만 담으면 조정 전 변동성·손실이 0이다. 채우면 늘어난다
        assert diagnosis._change(0, 0.1) == "늘어남" and diagnosis._change(0, 0) == "비슷"


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m")
class GetDiagnosisTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        self.inst = make_stock("kr", "005930")
        # 캐시 키가 예측 기준일(risk.data.latest_as_of)을 읽는다
        VolForecast.objects.create(instrument=self.inst, as_of=AS_OF, sigma_ann=0.38)
        self.p = Portfolio.objects.create(user=self.user, name="기본")
        Holding.objects.create(portfolio=self.p, instrument=self.inst, quantity=10)
        self.ev = mock.patch("risk.diagnosis.evaluate_holdings", return_value=EV).start()
        self.prop = mock.patch("risk.diagnosis.propose_holdings", return_value=PROP).start()
        self.call = mock.patch("feed.summary.call_claude", return_value=f"- {LLM}").start()
        self.addCleanup(mock.patch.stopall)

    def holdings(self):
        return [{"market": "kr", "symbol": "005930", "quantity": h.quantity} for h in self.p.holdings.all()]

    def get(self):
        return diagnosis.get_diagnosis(self.user, self.p, self.holdings(), NOW)

    def test_shape_and_llm(self):
        r = self.get()
        assert set(r) == {"lines", "source", "reason", "as_of", "portfolio", "generated_at", "model", "method"}
        assert r["lines"] == [LLM] and r["source"] == "llm" and r["portfolio"] == self.p.id
        assert r["method"] == "diagnosis@2" and r["as_of"] == EV["as_of"]
        # 조정안은 방향만 넘긴다
        assert "조정안: 바꿀 것 없음" in self.call.call_args.args[0]
        assert self.prop.call_args.args[5] == "auto"

    def test_key_changes_with_profile(self):
        k = diagnosis.cache_key(self.user, self.p, self.holdings())
        assert diagnosis.cache_key(self.user, self.p, self.holdings()) == k
        self.user.risk_profile = "stable" if self.user.risk_profile != "stable" else "aggressive"
        assert diagnosis.cache_key(self.user, self.p, self.holdings()) != k
        self.user.refresh_from_db()
        Holding.objects.filter(portfolio=self.p).update(quantity=11)
        assert diagnosis.cache_key(self.user, self.p, self.holdings()) != k

    def test_key_follows_calc_dates(self):
        # 평가·조정안이 실제로 읽는 날짜(예측·추천 점수·묶음)가 바뀌면 키도 바뀌어야 조정안 API와 숫자가 맞는다
        k = diagnosis.cache_key(self.user, self.p, self.holdings())
        for name, value in [("latest_as_of", {"kr": "2099-01-01"}), ("recommend_as_of", {"kr": "2099-01-01"}),
                            ("cluster_as_of", {"kr": "2099-01-01", "us": "2099-01-01"})]:
            with mock.patch(f"risk.diagnosis.{name}", return_value=value):
                assert diagnosis.cache_key(self.user, self.p, self.holdings()) != k, name

    def test_uses_ai_share_of_daily_limit(self):
        with mock.patch.object(summary, "_generate", wraps=summary._generate) as g:
            self.get()
        assert g.call_args.kwargs["share"] == summary.AI_SHARE < 1

    def test_cached_skips_compute(self):
        self.get()
        self.get()
        assert self.ev.call_count == self.prop.call_count == self.call.call_count == 1

    @override_settings(ANTHROPIC_API_KEY="")
    def test_no_key_rule_lines(self):
        r = self.get()
        assert r["source"] == "rule" and r["lines"][0] == "전체 출렁임이 투자성향 기준을 넘습니다."

    def test_invalid_holdings_reason(self):
        self.ev.side_effect = ValidationError({"holdings": ["x"]})
        r = self.get()
        assert (r["lines"], r["reason"]) == (None, "invalid_holdings") and "proposal_lines" not in r

    def test_empty(self):
        r = diagnosis.get_diagnosis(self.user, self.p, [], NOW)
        assert r["reason"] == "empty" and self.ev.call_count == 0


@override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="m")
class DiagnosisViewTests(TestCase):
    URL = "/api/portfolio/diagnosis"

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user("a@example.com", "pw-1234")
        self.p = Portfolio.objects.create(user=self.user, name="기본")
        inst = make_stock("kr", "005930")
        VolForecast.objects.create(instrument=inst, as_of=AS_OF, sigma_ann=0.38)
        Holding.objects.create(portfolio=self.p, instrument=inst, quantity=10)
        mock.patch("risk.diagnosis.evaluate_holdings", return_value=EV).start()
        mock.patch("risk.diagnosis.propose_holdings", return_value=PROP).start()
        self.call = mock.patch("feed.summary.call_claude", return_value=f"- {LLM}").start()
        self.addCleanup(mock.patch.stopall)

    def test_requires_login(self):
        assert self.client.get(self.URL).status_code in (401, 403)
        assert self.call.call_count == 0

    def test_logged_in_and_others_portfolio(self):
        self.client.force_login(self.user)
        r = self.client.get(self.URL, {"portfolio": self.p.id})
        assert r.status_code == 200 and r.json()["lines"] == [LLM]
        other = Portfolio.objects.create(user=get_user_model().objects.create_user("b@example.com", "pw-1234"))
        assert self.client.get(self.URL, {"portfolio": other.id}).status_code == 404
