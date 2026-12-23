from datetime import date
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from alerts.daily import run
from alerts.models import Alert
from alerts.tests.test_daily_rules import evaluation
from market.models import Instrument, RiskScore
from portfolio.models import Holding, Portfolio
from risk.tests.fixtures import make_index_etfs, make_instrument
from risk.tests.test_evaluate import LOCMEM

TODAY = date(2026, 12, 10)
KR = {"market": "kr", "asset_class": "equity"}
OFF = evaluation(applied=0.60, current=0.72, assets=[KR])  # 주식이 12%p 벗어남
FINE = evaluation(applied=0.60, current=0.62, assets=[KR])


class DailyRunTests(TestCase):
    def setUp(self):
        self.inst = Instrument.objects.create(market="kr", symbol="005930", currency="KRW", name="삼성전자 ")
        # 점검 기준일이 6개월 전이라 TODAY가 점검일이다
        self.user = self.make_user("a@example.com", base=date(2026, 6, 10))
        self.p = self.hold(self.user)
        self.patch("evaluate_rows", return_value=FINE)
        self.patch("risky_holdings", return_value={})
        self.patch("market_transition", return_value=None)

    def patch(self, name, **kwargs):
        p = mock.patch(f"alerts.daily.{name}", **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def make_user(self, email, base=TODAY):
        return get_user_model().objects.create_user(email=email, password="pw-123456789", check_base_date=base)

    def hold(self, user, name="기본 포트폴리오", inst=None):
        p = Portfolio.objects.create(user=user, name=name)
        Holding.objects.create(portfolio=p, instrument=inst or self.inst, quantity=1)
        return p

    def test_checkup_only_on_check_day(self):
        self.patch("evaluate_rows", return_value=evaluation(warnings=[{"type": "allocation_off"}], assets=[KR]))
        assert run(TODAY)["checkup"] == 1
        a = Alert.objects.get()
        assert (a.type, a.alert_id) == ("checkup", f"checkup:{self.p.id}:2026-12-10")
        assert a.payload == {"reasons": ["allocation"], "next_check": "2027-06-10", "portfolio_id": self.p.id,
                             "portfolio_name": "기본 포트폴리오"}
        Alert.objects.all().delete()
        assert run(date(2026, 12, 11))["checkup"] == 0

    def test_no_checkup_when_nothing_to_adjust(self):
        self.patch("evaluate_rows", return_value=evaluation(warnings=[{"type": "sigma_over_target"}], assets=[KR]))
        assert sum(run(TODAY).values()) == 0 and not Alert.objects.exists()

    def test_urgent_allocation_not_on_check_day_and_once_per_period(self):
        self.patch("evaluate_rows", return_value=OFF)
        assert run(TODAY)["urgent"] == 0  # 점검일 당일은 checkup 몫이다(이유가 없으면 아무것도 안 간다)
        assert run(date(2026, 12, 11))["urgent"] == 2  # 주식·채권이 함께 벗어난다
        a = Alert.objects.get(alert_id=f"urgent:allocation:{self.p.id}:stock:2026-12-10")
        assert a.payload == {"reason": "allocation", "group": "stock", "current": 0.72, "applied": 0.60,
                             "portfolio_id": self.p.id, "portfolio_name": "기본 포트폴리오"}
        assert run(date(2026, 12, 12))["urgent"] == 0

    def test_urgent_allocation_first_period_uses_base_date(self):
        other = self.make_user("b@example.com", base=date(2026, 12, 1))
        p = self.hold(other)
        self.patch("evaluate_rows", return_value=OFF)
        run(date(2026, 12, 11))
        assert Alert.objects.filter(alert_id=f"urgent:allocation:{p.id}:stock:2026-12-01").exists()

    def test_urgent_suspended_once_per_suspension(self):
        for day in (8, 9):
            RiskScore.objects.create(instrument=self.inst, as_of=date(2026, 12, day), suspended=True, method="pct@1")
        self.patch("risky_holdings", return_value={self.inst.id: {"reasons": ["suspended"], "rec_risk_score": None}})
        assert run(date(2026, 12, 11))["urgent"] == 1
        a = Alert.objects.get()
        assert a.alert_id == f"urgent:suspended:{self.p.id}:kr:005930:2026-12-08" and a.instrument == self.inst
        assert a.payload == {"reason": "suspended", "market": "kr", "symbol": "005930", "name": "삼성전자",
                             "portfolio_id": self.p.id, "portfolio_name": "기본 포트폴리오"}
        # '반영했어요'로 점검 기준일이 바뀌어도 같은 정지는 다시 알리지 않는다
        self.user.check_base_date = date(2026, 12, 11)
        self.user.save()
        assert run(date(2026, 12, 12))["urgent"] == 0

    def test_suspended_without_start_date_is_not_sent(self):
        # 위험 종목 판정과 정지 시작일이 서로 다른 기준일을 읽어 시작일을 못 찾으면 ':None' id로 굳히지 않고 보내지 않는다
        self.patch("risky_holdings", return_value={self.inst.id: {"reasons": ["suspended"], "rec_risk_score": None}})
        assert run(date(2026, 12, 11))["urgent"] == 0 and not Alert.objects.exists()

    def test_other_risky_reasons_do_not_alert(self):
        self.patch("risky_holdings", return_value={self.inst.id: {"reasons": ["rec_risk_over_cap"], "rec_risk_score": 90}})
        assert run(date(2026, 12, 11))["urgent"] == 0

    def test_sentiment_only_for_portfolios_holding_that_market(self):
        us = Instrument.objects.create(market="us", symbol="AAPL", currency="USD", name="Apple")
        us_only = self.hold(self.make_user("b@example.com"), inst=us)
        self.patch("market_transition", side_effect=lambda m: (date(2026, 12, 9), "extreme_fear", 22.4) if m == "kr" else None)
        self.patch("evaluate_rows", side_effect=lambda rows, user: evaluation(
            0.55, 0.55, assets=[{"market": rows[0]["market"], "asset_class": "equity"}]))
        assert run(date(2026, 12, 11))["sentiment"] == 1
        a = Alert.objects.get()
        assert a.alert_id == f"sentiment:{self.p.id}:kr:extreme_fear:2026-12-09"
        assert a.payload["zone"] == "extreme_fear" and a.payload["cash_krw"] == 0 and a.payload["portfolio_id"] == self.p.id
        assert not Alert.objects.filter(user=us_only.user).exists()

    def test_each_portfolio_checked_separately(self):
        second = self.hold(self.user, name="둘째")
        self.patch("evaluate_rows", return_value=OFF)
        run(date(2026, 12, 11))
        ids = set(Alert.objects.filter(payload__group="stock").values_list("payload__portfolio_id", flat=True))
        assert ids == {self.p.id, second.id}

    def test_rerun_same_day_adds_nothing(self):
        self.patch("evaluate_rows", return_value=OFF)
        first = run(date(2026, 12, 11))
        second = run(date(2026, 12, 11))
        assert first["urgent"] == 2 and sum(second.values()) == 0

    def test_empty_and_unevaluable_portfolios_are_skipped(self):
        Portfolio.objects.create(user=self.user, name="빈 것")
        none = self.hold(self.make_user("b@example.com"))
        boom = self.hold(self.make_user("c@example.com"))

        def evaluate(rows, user):
            if user == none.user:
                return None
            if user == boom.user:
                raise RuntimeError("boom")
            return OFF
        self.patch("evaluate_rows", side_effect=evaluate)
        with self.assertLogs("alerts.daily", "WARNING"):
            sent = run(date(2026, 12, 11))
        assert sent["skipped"] == 2 and sent["urgent"] == 2
        assert set(Alert.objects.values_list("user_id", flat=True)) == {self.user.id}

    def test_command_prints_counts(self):
        out = StringIO()
        call_command("daily_alerts", stdout=out)
        assert out.getvalue().strip() == "daily_alerts: checkup 0건, urgent 0건, sentiment 0건, skipped 0건"


@override_settings(CACHES=LOCMEM)
class DailyRunRealEvaluationTests(TestCase):
    def test_numbers_match_main_screen(self):
        cache.clear()
        make_index_etfs(("kr",))
        make_instrument("kr", "005930", seed=1)
        user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(user)
        # 주식만 담아 중립형 기준(55/30/15)에서 세 자산군이 모두 10%p 넘게 벗어난다
        body = {"holdings": [{"market": "kr", "symbol": "005930", "quantity": 10}]}
        assert self.client.put("/api/portfolio", body, content_type="application/json").status_code == 200
        screen = self.client.get("/api/portfolio").json()["evaluation"]["allocation"]
        assert run()["urgent"] == 3
        for a in Alert.objects.filter(type="urgent"):
            g = a.payload["group"]
            assert a.payload["current"] == screen["current"][g] and a.payload["applied"] == screen["applied"][g]
