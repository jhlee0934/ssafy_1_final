from datetime import date
from unittest import mock

import pandas as pd
from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import PriceDaily
from market.test_sentiment import make_sentiment
from risk.tests.fixtures import AS_OF, make_candidate, make_cluster, make_fx, make_index_etfs, make_instrument, make_recommend
from simulation.engine import State, apply, due, record, run_check, states

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


def set_close(inst, value):
    row = PriceDaily.objects.filter(instrument=inst).order_by("-date").first()
    row.close = value
    row.save()


class ApplyTests(TestCase):
    def test_apply_from_response(self):
        holdings, prev = apply({"assets": [
            {"market": "kr", "symbol": "A", "asset_class": "equity", "quantity_after": 10, "weight_after": 0.3},
            {"market": "us", "symbol": "B", "asset_class": "equity", "quantity_after": 0, "weight_after": 0.0},
            {"market": "kr", "symbol": "114260", "asset_class": "bond", "quantity_after": 5, "weight_after": 0.5},
            {"cash_currency": "KRW", "quantity_after": 2000, "weight_after": 0.2}]})
        assert holdings == [{"market": "kr", "symbol": "A", "asset_class": "equity", "quantity": 10},
                            {"market": "kr", "symbol": "114260", "asset_class": "bond", "quantity": 5},
                            {"cash_currency": "KRW", "quantity": 2000}]
        assert prev == {("kr", "A"): 1.0}

    def test_apply_without_stock_has_no_prev(self):
        _, prev = apply({"assets": [{"cash_currency": "KRW", "quantity_after": 2000, "weight_after": 1.0}]})
        assert prev is None

    def test_warning_only_result_is_not_applied(self):
        # 경고(remaining)만 있고 거래가 없는 조정안은 반영으로 세지 않고, 직전 조정 비중도 그대로 둔다(설계 4.4 덜기 기준)
        result = {"nothing_to_do": False, "steps": [], "remaining": [{"type": "sigma_over_target"}],
                  "assets": [{"market": "kr", "symbol": "A", "asset_class": "equity", "quantity_before": 10,
                              "quantity_after": 10, "weight_after": 1.0, "diff_krw": 0}]}
        s = State("neutral", 1, 2, "managed", holdings=[{"market": "kr", "symbol": "A", "quantity": 10}],
                  prev={("kr", "A"): 0.5, ("kr", "B"): 0.5})
        with mock.patch("simulation.engine.propose_holdings", return_value=result):
            run_check(s, date(2020, 3, 2))
        assert s.checks[0]["applied"] is False and s.checks[0]["remaining"] == ["sigma_over_target"]
        assert s.prev == {("kr", "A"): 0.5, ("kr", "B"): 0.5}

    def test_due(self):
        assert [due(State("neutral", 1, 6, "managed"), k) for k in range(7)] == [1, 0, 0, 1, 0, 0, 1]
        assert [due(State("neutral", 1, 2, "managed"), k) for k in range(3)] == [1, 1, 1]
        assert [due(State("neutral", 1, 0, "hold"), k) for k in range(3)] == [1, 0, 0]

    def test_states(self):
        got = states(["neutral", "stable"], [3_000_000])
        assert len(got) == 2 * 3 + 2
        assert {(s.check_months, s.variant) for s in got} == {(2, "managed"), (6, "managed"), (12, "managed"), (0, "hold")}
        assert got[0].holdings == [{"cash_currency": "KRW", "quantity": 3_000_000}]
        assert got[0].holdings is not got[1].holdings

    def test_index_states_follow_cycles(self):
        got = states(["neutral"], [3_000_000], variants=("index",))
        assert [(s.check_months, s.variant) for s in got] == [(2, "index"), (6, "index"), (12, "index")]
        assert [due(got[1], k) for k in range(4)] == [1, 0, 0, 1]


class RecordTests(TestCase):
    def test_record_keeps_top_stock_weight(self):
        def row(symbol, w, **kw):
            return {"market": "kr", "symbol": symbol, "asset_class": "equity", "is_etf": False, "weight_after": w,
                    "diff_krw": 0, **kw}
        cash = {"cash_currency": "KRW", "currency": "KRW", "weight_after": 0.58, "diff_krw": 0}
        assets = [row("A", 0.12), row("B", 0.30), cash]
        assert record(date(2020, 1, 2), {"assets": assets}, None, True, [])["top_weight"] == 0.30
        assert record(date(2020, 1, 2), {"assets": [cash]}, None, True, [])["top_weight"] is None


class IndexVariantTests(TestCase):
    """지수 변형: 첫 점검에 성향의 주식 몫을 KODEX 200·SPY에 반씩 사고, 조정안에는 카드를 넘기지 않는다."""

    def run_checks(self, s, days):
        prices = pd.DataFrame({"kr:069500": [30_000.0], "us:SPY": [400_000.0]}, index=pd.to_datetime(["2020-01-02"]))
        result = {"assets": []}
        with mock.patch("simulation.engine.load_prices_krw", return_value=prices), \
                mock.patch("simulation.engine.propose_holdings", return_value=result) as propose:
            for d in days:
                run_check(s, d)
        return propose

    def test_first_check_buys_index_etfs_and_takes_no_cards(self):
        s = State("neutral", 10_000_000, 2, "index")
        propose = self.run_checks(s, [date(2020, 1, 2)])
        holdings, profile, _, _ = propose.call_args.args
        # 중립 주식 55%의 반 2,750,000원: KODEX 200 91주(2,730,000원), SPY 6주(2,400,000원), 나머지 원화
        assert holdings == [{"market": "kr", "symbol": "069500", "quantity": 91},
                            {"market": "us", "symbol": "SPY", "quantity": 6},
                            {"cash_currency": "KRW", "quantity": 4_870_000}]
        assert propose.call_args.kwargs == {"cards": []}

    def test_later_checks_do_not_buy_again(self):
        s = State("neutral", 10_000_000, 2, "index")
        propose = self.run_checks(s, [date(2020, 1, 2), date(2020, 3, 2)])
        assert len(propose.call_args_list) == 2
        # 거래 없는 조정안이라 보유는 첫 점검에 산 그대로다
        assert propose.call_args_list[1].args[0] == s.checks[0]["holdings"]
        assert propose.call_args.kwargs == {"cards": []}

    def test_managed_still_gets_cards_from_service(self):
        s = State("neutral", 10_000_000, 2, "managed")
        propose = self.run_checks(s, [date(2020, 1, 2)])
        assert propose.call_args.args[0] == [{"cash_currency": "KRW", "quantity": 10_000_000}]
        assert propose.call_args.kwargs == {"cards": None}

    def test_fill_mode_reaches_service_except_index(self):
        managed, hold, index = states(["neutral"], [10_000_000], ("managed", "hold", "index"), "auto", (2,))
        propose = self.run_checks(managed, [date(2020, 1, 2)])
        assert propose.call_args.kwargs == {"cards": None, "fill_mode": "auto"}
        assert hold.fill_mode == "auto"
        # 지수 변형은 cards=[]라 auto면 hybrid로 풀려 비교의 전제가 바뀐다
        assert index.fill_mode == "stock"


@override_settings(CACHES=LOCMEM)
class RunCheckTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_index_etfs(("kr", "us"))
        make_fx()
        set_close(make_instrument("kr", "114260", is_etf=True, asset_class="bond", sector=None, sigma=0.05, seed=40),
                  10_000)
        set_close(make_instrument("us", "AGG", is_etf=True, asset_class="bond", sector=None, sigma=0.05, seed=41), 100)
        for n, (m, s) in enumerate([("kr", "C1"), ("kr", "C2"), ("kr", "C3"), ("us", "U1"), ("us", "U2")]):
            inst = make_instrument(m, s, sigma=0.2, sector=s, seed=n + 1, s_drawdown=20.0, s_liquidity=20.0,
                                   s_financial=20.0)
            set_close(inst, 10_000 if m == "kr" else 50)
            make_cluster(inst, f"g-{n + 1}", f"묶음 {n + 1}", parent_id=f"gp-{n + 1}", parent_name=f"가지 {n + 1}")
            make_candidate(inst, f"g-{n + 1}", 1)
            make_recommend(inst, as_of=AS_OF, total=60.0, situations="ma_breakout")
        for m in ("kr", "us"):
            make_sentiment(m, AS_OF, score=50.0, score_5d=50.0)

    def setUp(self):
        cache.clear()

    def test_all_cash_start_buys(self):
        s = State("neutral", 10_000_000, 2, "managed")
        run_check(s, AS_OF)
        c = s.checks[0]
        assert c["applied"] and c["error"] is None, c
        assert any("symbol" in h for h in s.holdings), s.holdings
        assert c["trades"] and c["date"] == AS_OF.isoformat()
        assert set(c) >= {"as_of", "steps", "allocation", "sentiment", "market_share", "target_sigma", "sigma", "cards",
                          "remaining", "unplaced", "holdings", "nothing_to_do"}
        assert c["holdings"] == s.holdings
        assert s.prev is not None and abs(sum(s.prev.values()) - 1) < 1e-9
        # 중립형 템플릿 55/30/15(심리 50이라 그대로)를 카드와 기준 채권 ETF로 채운다
        # 카드끼리 고르게 나눈 뒤 누적 한도에 걸려 덜 담긴 몫은 늘릴 보유 주식이 없어 남는다(JMC-89 계획 '정한 것' 10번)
        assert abs(c["allocation"]["after"]["stock"] - 0.55) < 0.02
        assert sum(u["amount_krw"] for u in c["unplaced"]) < 0.02 * 10_000_000, c["unplaced"]

    def test_index_variant_fills_stock_with_index_etfs_only(self):
        # RESULT.md '카드 vs 지수'의 전제: cards=[]면 카드가 붙지 않고, 주식 몫은 가진 지수 ETF가 채운다
        # 첫 매수 바로 뒤에는 주식 몫이 이미 차 있어 카드를 찾지 않는다. 주식이 모자란 두 번째 점검으로 시험한다
        s = State("neutral", 10_000_000, 2, "index", checks=[{"date": "2020-01-02"}],
                  holdings=[{"market": "kr", "symbol": "069500", "quantity": 1},
                            {"market": "us", "symbol": "SPY", "quantity": 1},
                            {"cash_currency": "KRW", "quantity": 10_000_000}])
        run_check(s, AS_OF)
        c = s.checks[-1]
        assert c["error"] is None and c["applied"] and c["cards"] == [], c
        assert {h.get("symbol") for h in s.holdings} - {None} <= {"069500", "SPY", "114260", "AGG"}, s.holdings
        assert abs(c["allocation"]["after"]["stock"] - 0.55) < 0.03, c["allocation"]
        qty = {h.get("symbol"): h["quantity"] for h in s.holdings}
        assert qty["069500"] > 1 and qty["SPY"] > 1, qty

    def test_second_check_same_day_does_nothing(self):
        s = State("neutral", 10_000_000, 2, "managed")
        run_check(s, AS_OF)
        before = [dict(h) for h in s.holdings]
        run_check(s, AS_OF)
        assert s.checks[1]["nothing_to_do"] and not s.checks[1]["applied"] and s.holdings == before, s.checks[1]

    def test_small_seed_does_not_raise(self):
        s = State("neutral", 3_000_000, 2, "managed")
        run_check(s, AS_OF)
        assert s.checks[0]["error"] is None

    def test_missing_price_recorded_as_error(self):
        s = State("neutral", 10_000_000, 2, "managed")
        s.holdings = [{"market": "kr", "symbol": "NOPRICE", "quantity": 1}, {"cash_currency": "KRW", "quantity": 1000}]
        run_check(s, AS_OF)
        assert s.checks[0]["error"] and not s.checks[0]["applied"]
        assert s.holdings[0]["symbol"] == "NOPRICE"
