from datetime import date, timedelta
from unittest import mock

from django.test import SimpleTestCase, TestCase

from alerts.daily import (checkup_reasons, holds_market, is_transition, market_transition, sentiment_payload,
                          suspended_since, urgent_groups)
from market.models import Instrument, MarketSentiment, RiskScore

Z = {"EF": "extreme_fear", "F": "fear", "N": "neutral", "G": "greed", "EG": "extreme_greed"}


def zones(text):
    return [Z[k] for k in text.split()]


def evaluation(base=0.75, applied=0.81, current=None, total=38_333_333, warnings=(), assets=()):
    split = lambda stock: {"stock": stock, "bond": round(0.9 - stock, 4), "cash": 0.1}  # noqa: E731
    return {"total_krw": total, "warnings": list(warnings), "assets": list(assets),
            "allocation": {"base": split(base), "applied": split(applied),
                           "current": None if current is None else split(current)}}


class TransitionTests(SimpleTestCase):
    def test_table(self):
        cases = [("F EF", True), ("G EG", True), ("EF EF", False), ("G G G F F F F F", True),
                 ("G F F F F F F", False), ("G F F F F", False), ("G N F F F F F", True),
                 ("F N F F F F F", False), ("G F F N F F F", False), ("F F F F F", False),
                 ("F", False), ("", False), ("F F F F F G G G G G", True), ("G G N N N N N", False),
                 # 극단 구간도 같은 쪽으로 센다
                 ("G EF F F F F", True), ("EG F F F EF EF", True), ("EG F F F F EF EF", False)]
        for text, want in cases:
            with self.subTest(text):
                assert is_transition(zones(text)) is want


class RuleTests(SimpleTestCase):
    def test_checkup_reasons_in_order(self):
        e = evaluation(warnings=[{"type": "cluster_over_limit"}, {"type": "allocation_off"}])
        assert checkup_reasons(e, {1: {}}) == ["allocation", "risky", "concentration"]
        assert checkup_reasons(evaluation(warnings=[{"type": "asset_over_limit"}]), {}) == ["concentration"]

    def test_sigma_over_target_alone_is_no_reason(self):
        assert checkup_reasons(evaluation(warnings=[{"type": "sigma_over_target"}]), {}) == []

    def test_urgent_groups(self):
        out = urgent_groups(evaluation(applied=0.60, current=0.72))
        assert [g["group"] for g in out] == ["stock", "bond"]
        assert out[0] == {"group": "stock", "current": 0.72, "applied": 0.60}
        # 정확히 10%p는 안
        assert urgent_groups(evaluation(applied=0.60, current=0.70)) == []
        assert urgent_groups(evaluation(current=None)) == []

    def test_sentiment_payload(self):
        p = sentiment_payload(evaluation(0.75, 0.81), "us", "extreme_fear", 22.4)
        assert p == {"market": "us", "zone": "extreme_fear", "score": 22.4, "stock_from": 0.75, "stock_to": 0.81,
                     "cash_krw": 2_300_000}
        assert sentiment_payload(evaluation(0.60, 0.55, total=10_000_000), "kr", "greed", 70)["cash_krw"] == -500_000

    def test_sentiment_payload_drops_numbers_against_the_zone(self):
        for zone, applied in (("fear", 0.55), ("extreme_greed", 0.65)):
            p = sentiment_payload(evaluation(0.60, applied), "kr", zone, 30)
            assert (p["stock_from"], p["stock_to"], p["cash_krw"]) == (0.60, 0.60, 0)

    def test_holds_market(self):
        e = evaluation(assets=[{"market": "kr", "asset_class": "equity"}, {"market": "us", "asset_class": "cash"},
                               {"cash_currency": "USD"}])
        assert holds_market(e, "kr") and not holds_market(e, "us")


class DataRuleTests(TestCase):
    def test_suspended_since(self):
        inst = Instrument.objects.create(market="kr", symbol="005930", currency="KRW")
        for day, flag in ((1, True), (2, False), (3, True), (4, True)):
            RiskScore.objects.create(instrument=inst, as_of=date(2026, 12, day), suspended=flag, method="pct@1")
        assert suspended_since(inst.id) == date(2026, 12, 3)
        RiskScore.objects.create(instrument=inst, as_of=date(2026, 12, 5), suspended=False, method="pct@1")
        assert suspended_since(inst.id) is None
        assert suspended_since(inst.id + 1) is None

    def _scores(self, market, scores, last=date(2026, 12, 10)):
        for n, s in enumerate(reversed(scores)):
            MarketSentiment.objects.create(market=market, date=last - timedelta(days=n), score=s, score_5d=s, method="sent@1")

    def test_market_transition(self):
        self._scores("kr", [60, 40, 20])
        with mock.patch("alerts.daily.current_scores", return_value={"kr": 20}):
            assert market_transition("kr") == (date(2026, 12, 10), "extreme_fear", 20)

    def test_market_transition_none_without_change(self):
        self._scores("kr", [20, 20])
        with mock.patch("alerts.daily.current_scores", return_value={"kr": 20}):
            assert market_transition("kr") is None

    def test_stale_market_is_not_checked(self):
        self._scores("kr", [60, 40, 20])
        with mock.patch("alerts.daily.current_scores", return_value={}):
            assert market_transition("kr") is None
