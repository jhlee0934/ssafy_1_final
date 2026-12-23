from datetime import date, datetime
from unittest.mock import patch

import numpy as np

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from market.models import Instrument, PriceDaily, VolForecast
from portfolio.models import Portfolio, PortfolioSnapshot
from risk.tests.fixtures import AS_OF, make_candidate, make_cluster, make_fx, make_index_etfs, make_instrument, make_recommend

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
TOP_KEYS = {"as_of", "method", "steps", "nothing_to_do", "unresolved", "remaining", "allocation", "target_sigma",
            "fill", "fill_mode", "cards", "alternatives", "unplaced", "risky", "before", "after", "assets"}
ROW_KEYS = {"market", "symbol", "name", "currency", "is_etf", "asset_class", "weight_before", "weight_after", "quantity_before",
            "quantity_after", "diff_krw"}
CASH_KEYS = {"cash_currency", "currency", "weight_before", "weight_after", "quantity_before", "quantity_after",
             "diff_krw"}
CARD_KEYS = {"market", "symbol", "name", "cluster_id", "cluster_name", "style_name", "score", "grade", "recommend", "price",
             "quantity", "amount_krw"}
# 직전 from_proposal 스냅숏 날짜. 픽스처 일봉(영업일)에 있는 날이다
SNAP_DAY = date(2026, 5, 19)


def set_close(inst, value, day=None):
    # 픽스처 종가는 난수 경로라 금액을 맞춰야 하는 테스트는 종가를 정해 둔다(day가 없으면 마지막 종가)
    rows = PriceDaily.objects.filter(instrument=inst)
    row = rows.get(date=day) if day else rows.order_by("-date").first()
    row.close = value
    row.save()


def set_path(inst, seed, like=None, noise=0.005):
    """종가 경로를 통째로 다시 쓴다. 마지막 종가는 1,000원. like가 있으면 그 종목 경로에 작은 잡음만 더해 상관이 높다.
    set_close로 마지막 날만 바꾸면 모든 후보가 같은 주에 크게 뛰어, 카드끼리 상관이 그 한 주로 정해진다"""
    rows = list(PriceDaily.objects.filter(instrument=inst).order_by("date"))
    rng = np.random.default_rng(seed)
    if like is None:
        path = np.exp(np.cumsum(rng.normal(0, 0.02, len(rows))))
    else:
        base = [p.close for p in PriceDaily.objects.filter(instrument=like).order_by("date")]
        path = np.array(base) * np.exp(np.cumsum(rng.normal(0, noise, len(rows))))
    for r, c in zip(rows, path / path[-1] * 1_000):
        r.close = float(c)
    PriceDaily.objects.bulk_update(rows, ["close"])


def stock(symbol, quantity, market="kr"):
    return {"market": market, "symbol": symbol, "quantity": quantity}


def krw(amount):
    return {"cash_currency": "KRW", "quantity": amount}


def bond(amount):
    # 기준 채권 ETF 114260은 setUp에서 1만 원으로 둔다
    return stock("114260", amount // 10_000)


def ident(row):
    return row.get("symbol") or row["cash_currency"]


class ProposalApiBase(TestCase):
    def setUp(self):
        cache.clear()
        # 국내 지수 σ 0.3 × 중립형 배수 1.0 = 목표 30%. 심리 지수가 없으면 F 50이라 적용 비율 = 템플릿(55/30/15)
        make_index_etfs(("kr",))
        set_close(make_instrument("kr", "114260", is_etf=True, asset_class="bond", sector=None, sigma=0.05, seed=40),
                  10_000)
        self.seed = 0

    def kr(self, symbol, price=1_000, *, sigma=0.1, sector=None, **kw):
        self.seed += 1
        inst = make_instrument("kr", symbol, sigma=sigma, sector=sector or symbol, seed=self.seed, **kw)
        set_close(inst, price)
        return inst

    def candidate(self, symbol, cluster_id, parent, rec=60.0, *, sigma=0.2, price=1_000, cap=1e12):
        inst = self.kr(symbol, price, sigma=sigma, s_drawdown=20.0, s_liquidity=20.0, s_financial=20.0)
        make_cluster(inst, cluster_id, f"묶음 {cluster_id}", parent_id=parent, parent_name=f"가지 {parent}", cap_krw=cap)
        make_candidate(inst, cluster_id, 1)
        make_recommend(inst, as_of=AS_OF, total=rec, situations="ma_breakout")
        return inst

    def post(self, holdings, profile="neutral", **extra):
        # 이 클래스는 카드 채우기(stock) 동작을 본다. 다른 모드는 FillModeApiTests
        body = {"holdings": holdings, "risk_profile": profile, "fill_mode": "stock", **extra}
        return self.client.post("/api/portfolio/proposal", body, content_type="application/json")

    def body(self, holdings, profile="neutral", **extra):
        r = self.post(holdings, profile, **extra)
        assert r.status_code == 200, r.json()
        return r.json()

    def rows(self, body):
        return {ident(a): a for a in body["assets"]}

    def template_rows(self):
        # 주식 27.5% × 2 + 채권 30% + 원화 15% = 중립형 템플릿 그대로(총 100만 원)
        self.kr("A")
        self.kr("B")
        return [stock("A", 275), stock("B", 275), bond(300_000), krw(150_000)]


@override_settings(CACHES=LOCMEM)
class ProposalApiTests(ProposalApiBase):
    def test_response_shape(self):
        b = self.body(self.template_rows())
        assert set(b) == TOP_KEYS
        assert set(b["before"]) == {"sigma_p", "monthly_loss_krw", "monthly_avg_loss_krw", "max_risk_share"}
        assert set(b["allocation"]) == {"base", "applied", "before", "after", "sentiment", "market_share"}
        assert set(b["fill"]) == {"stock", "bond", "cash"}
        assert set(b["assets"][0]) == ROW_KEYS and set(b["assets"][3]) == CASH_KEYS
        # 요청 수량은 float로 들어오지만 정수면 제안 수량과 같은 모양(int)으로 낸다
        assert isinstance(b["assets"][0]["quantity_before"], int) and isinstance(b["assets"][0]["quantity_after"], int)
        self.assertAlmostEqual(b["target_sigma"], 0.25)

    def test_nothing_to_do(self):
        b = self.body(self.template_rows())
        assert b["nothing_to_do"] is True and b["steps"] == [] and b["cards"] == [] and b["risky"] == []
        assert all(a["quantity_after"] == a["quantity_before"] and a["diff_krw"] == 0 for a in b["assets"])

    def test_stock_over_trims_into_bond_and_cash(self):
        # 주식 82 / 채권 9 / 현금 9 → 주식 27만 원을 덜어 채권 21만 원을 채우고 6만 원은 원화 현금에 남는다
        self.kr("A")
        self.kr("B")
        b = self.body([stock("A", 410), stock("B", 410), bond(90_000), krw(90_000)])
        rows = self.rows(b)
        assert "allocation" in b["steps"] and b["nothing_to_do"] is False
        assert rows["A"]["diff_krw"] < 0 and rows["B"]["diff_krw"] < 0 and rows["114260"]["diff_krw"] == 210_000
        assert b["fill"]["bond"] == 210_000
        assert abs(sum(a["diff_krw"] for a in b["assets"])) <= len(b["assets"])
        self.assertAlmostEqual(b["allocation"]["after"]["stock"], 0.55, places=2)

    def grown_rows(self):
        # 주식 70(A 40 · B·C·D 10씩) / 채권 20 / 현금 10 → 주식 15만 원을 던다. A는 σ가 낮아 덜고 난 뒤 쏠림이 없다
        self.kr("A", sigma=0.05)
        for s in "BCD":
            self.kr(s)
        return [stock("A", 400), *(stock(s, 100) for s in "BCD"), bond(200_000), krw(100_000)]

    def test_snapshot_trims_grown_stock_first(self):
        # 직전 조정 때 네 종목 같은 비중(스냅숏 날 종가 1,000원 × 100주씩), 지금 A만 400주로 커졌다 → A만 던다
        user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(user)
        rows = self.grown_rows()
        for s in "ABCD":
            set_close(Instrument.objects.get(market="kr", symbol=s), 1_000, SNAP_DAY)
        snap = PortfolioSnapshot.objects.create(portfolio=Portfolio.objects.create(user=user), from_proposal=True,
                                                items=[stock(s, 100) for s in "ABCD"])
        snap.taken_at = timezone.make_aware(datetime(2026, 5, 19, 12))
        snap.save()
        after = {k: v["quantity_after"] for k, v in self.rows(self.body(rows)).items()}
        assert (after["A"], after["B"], after["C"], after["D"]) == (250, 100, 100, 100), after

    def test_snapshot_comes_from_chosen_portfolio(self):
        # 스냅숏은 두 번째 포트폴리오에만 있다. 그 포트폴리오를 고를 때만 되돌리기 기준이 된다
        user = get_user_model().objects.create_user(email="a@example.com", password="pw-123456789")
        self.client.force_login(user)
        rows = self.grown_rows()
        for s in "ABCD":
            set_close(Instrument.objects.get(market="kr", symbol=s), 1_000, SNAP_DAY)
        Portfolio.objects.create(user=user, name="첫째")
        second = Portfolio.objects.create(user=user, name="둘째")
        snap = PortfolioSnapshot.objects.create(portfolio=second, from_proposal=True,
                                                items=[stock(s, 100) for s in "ABCD"])
        snap.taken_at = timezone.make_aware(datetime(2026, 5, 19, 12))
        snap.save()
        first_after = {k: v["quantity_after"] for k, v in self.rows(self.body(rows)).items()}
        assert max(first_after["B"], first_after["C"], first_after["D"]) < 100, first_after
        r = self.client.post(f"/api/portfolio/proposal?portfolio={second.id}",
                             {"holdings": rows, "risk_profile": "neutral"}, content_type="application/json")
        after = {k: v["quantity_after"] for k, v in self.rows(r.json()).items()}
        assert (after["A"], after["B"], after["C"], after["D"]) == (250, 100, 100, 100), after

    def test_without_snapshot_trims_by_risk(self):
        # 같은 보유라도 스냅숏이 없으면 위험 기여 비례로 덜어 B·C·D도 준다
        after = {k: v["quantity_after"] for k, v in self.rows(self.body(self.grown_rows())).items()}
        assert after["A"] < 400 and max(after["B"], after["C"], after["D"]) < 100, after

    def test_stock_short_gets_card_bundle(self):
        # 주식 0 / 채권 30 / 현금 70 → 주식 55만 원을 채운다. 카드 상한 15%라 C1은 15만 원까지
        self.candidate("C1", "g-2", "gp-2")
        b = self.body([bond(300_000), krw(700_000)])
        assert [c["symbol"] for c in b["cards"]] == ["C1"] and set(b["cards"][0]) == CARD_KEYS
        assert b["cards"][0]["amount_krw"] == 150_000
        last = b["assets"][-1]
        assert last["symbol"] == "C1" and last["quantity_before"] == 0 and last["quantity_after"] == 150, b
        assert sum(c["amount_krw"] for c in b["cards"]) <= b["fill"]["stock"]
        assert b["method"].split("+")[-1] == "erc@1"
        # 나머지 40만 원은 늘릴 보유 주식이 없어 원화 현금에 남는다
        assert b["unplaced"] == [{"group": "stock", "amount_krw": 400_000, "reason": "no_growable"}]

    def small_fill_rows(self):
        # 주식 45 / 채권 30 / 현금 25 → 주식 10만 원을 채운다. 카드 상한(15만 원)에 걸리지 않는 크기다
        self.kr("A")
        self.kr("B")
        return [stock("A", 225), stock("B", 225), bond(300_000), krw(250_000)]

    def test_cards_sized_by_inverse_sigma(self):
        # 설계 2026-12-15 4.2: σ 0.2와 0.4 → 금액 2 : 1
        rows = self.small_fill_rows()
        self.candidate("C1", "g-2", "gp-2", sigma=0.2)
        self.candidate("C2", "g-3", "gp-3", sigma=0.4)
        cards = {c["symbol"]: c["amount_krw"] for c in self.body(rows)["cards"]}
        assert 1.8 <= cards["C1"] / cards["C2"] <= 2.2, cards

    def test_chosen_cards_are_also_sized_by_inverse_sigma(self):
        rows = self.small_fill_rows()
        self.candidate("C1", "g-2", "gp-2", sigma=0.2)
        self.candidate("C2", "g-3", "gp-3", sigma=0.4)
        chosen = [{"market": "kr", "symbol": "C2"}, {"market": "kr", "symbol": "C1"}]
        cards = {c["symbol"]: c["amount_krw"] for c in self.body(rows, cards=chosen)["cards"]}
        assert 1.8 <= cards["C1"] / cards["C2"] <= 2.2, cards


    def test_cards_sized_by_erc_with_correlated_pair(self):
        # σ가 같은 세 장 중 C1·C2가 서로 닮았다(상관 ≈ 0.9). 1/σ면 1 : 1 : 1이지만 ERC는 따로 노는 C3에 더 준다
        # (두 장이면 ERC와 1/σ가 늘 같아 위 두 테스트로는 차이가 드러나지 않는다)
        rows = self.small_fill_rows()
        c1 = self.candidate("C1", "g-2", "gp-2")
        c2 = self.candidate("C2", "g-3", "gp-3")
        c3 = self.candidate("C3", "g-4", "gp-4")
        set_path(c1, seed=11)
        set_path(c2, seed=12, like=c1)
        set_path(c3, seed=13)
        cards = {c["symbol"]: c["amount_krw"] for c in self.body(rows)["cards"]}
        assert set(cards) == {"C1", "C2", "C3"}, cards
        assert cards["C3"] >= 1.2 * max(cards["C1"], cards["C2"]), cards

    def test_leader_gets_a_share_when_fill_allows(self):
        # 몫은 3.3만 원씩이라 8만 원 대표는 몫보다 비싸지만, 채울 10만 원으로 셋 다 한 주씩 살 수 있으면 대표를 담는다(리뷰 지적)
        rows = self.small_fill_rows()
        self.candidate("BIG", "g-2", "gp-2", price=80_000, cap=2e12)
        self.candidate("SMALL", "g-3", "gp-2")
        self.candidate("O1", "g-4", "gp-3")
        self.candidate("O2", "g-5", "gp-4")
        assert sorted(c["symbol"] for c in self.body(rows)["cards"]) == ["BIG", "O1", "O2"]

    def test_leader_beyond_left_money_falls_back_to_next_in_slot(self):
        # 더 큰 칸의 대표(3만 원)가 먼저 한 주 값을 잡으면 남은 7만 원으로 8만 원 대표를 못 사서 그 칸의 2등으로 간다
        rows = self.small_fill_rows()
        self.candidate("TOP", "g-4", "gp-3", price=30_000, cap=3e12)
        self.candidate("BIG", "g-2", "gp-2", price=80_000, cap=2e12)
        self.candidate("SMALL", "g-3", "gp-2")
        got = sorted(c["symbol"] for c in self.body(rows)["cards"])
        assert got == ["SMALL", "TOP"], got

    def test_fill_smaller_than_any_share_gives_no_cards(self):
        self.candidate("C1", "g-2", "gp-2", price=600_000)
        b = self.body([bond(300_000), krw(700_000)])
        assert b["cards"] == []
        assert any(u["group"] == "stock" and u["reason"] == "no_growable" for u in b["unplaced"]), b["unplaced"]

    def test_chosen_cards_replace_auto(self):
        self.candidate("C1", "g-2", "gp-2", rec=80.0)
        self.candidate("C2", "g-3", "gp-3", rec=60.0)
        assert [c["symbol"] for c in self.body([bond(300_000), krw(700_000)])["cards"]] == ["C1", "C2"]
        b = self.body([bond(300_000), krw(700_000)], cards=[{"market": "kr", "symbol": "C2"}])
        assert [c["symbol"] for c in b["cards"]] == ["C2"]
        assert "C1" in [x["symbol"] for x in b["alternatives"]]

    def test_empty_cards_grows_held_stocks(self):
        # 주식 20 / 채권 30 / 현금 50 → 모자란 35만 원을 카드 없이 A·B에 반씩 채운다
        self.kr("A")
        self.kr("B")
        self.candidate("C1", "g-2", "gp-2")
        b = self.body([stock("A", 100), stock("B", 100), bond(300_000), krw(500_000)], cards=[])
        rows = self.rows(b)
        assert b["cards"] == [] and rows["A"]["quantity_after"] == rows["B"]["quantity_after"] == 275, b
        assert "erc@1" not in b["method"].split("+")

    def test_two_risky_groups_skip_concentration(self):
        # 주식 하나 + 채권이면 묶음 한도를 같은 자산군 안에서 맞출 수 없다. 비율 맞추기 결과를 현금으로 되돌리지 않는다
        self.kr("A")
        b = self.body([stock("A", 200), bond(300_000), krw(500_000)], cards=[])
        assert b["steps"] == ["allocation"] and self.rows(b)["A"]["quantity_after"] == 550
        assert {"type": "cluster_over_limit", "cluster_id": "kr-sector-A"} in b["remaining"]

    def test_unknown_card_is_400(self):
        self.kr("A")
        r = self.post([stock("A", 200), bond(300_000), krw(500_000)], cards=[{"market": "kr", "symbol": "NOPE"}])
        assert r.status_code == 400 and "symbol" in r.json()["fields"]["cards"][0]

    def test_too_many_cards_is_400(self):
        r = self.post([krw(1_000)], cards=[{"market": "kr", "symbol": f"C{k}"} for k in range(9)])
        assert r.status_code == 400 and "cards" in r.json()["fields"]

    def test_unplaced_when_no_growable_stock(self):
        # A는 거래정지라 늘리지 않는다. 후보도 없어 35만 원은 원화 현금에 남는다
        self.kr("A", sigma=0.05, suspended=True)
        b = self.body([stock("A", 200), bond(300_000), krw(500_000)])
        assert b["unplaced"] == [{"group": "stock", "amount_krw": 350_000, "reason": "no_growable"}]
        assert [(x["symbol"], x["reasons"]) for x in b["risky"]] == [("A", ["suspended"])]
        assert self.rows(b)["KRW"]["diff_krw"] == 0, b

    def test_bond_benchmark_when_no_bond_held(self):
        # 채권 0 / 현금 40: 쓸 돈은 적용 현금 15%를 넘는 25만 원이라 기준 채권 ETF 25주
        self.kr("A")
        self.kr("B")
        b = self.body([stock("A", 300), stock("B", 300), krw(400_000)])
        last = b["assets"][-1]
        assert last["symbol"] == "114260" and last["quantity_before"] == 0 and last["quantity_after"] == 25

    def test_risky_listed_without_changing_quantity(self):
        self.kr("A", s_drawdown=84.0, s_liquidity=84.0, s_financial=84.0)
        self.kr("B")
        b = self.body([stock("A", 275), stock("B", 275), bond(300_000), krw(150_000)])
        assert b["risky"] == [{"market": "kr", "symbol": "A", "name": "종목A", "reasons": ["rec_risk_over_cap"],
                               "rec_risk_score": 84.0}]
        assert b["nothing_to_do"] is False and self.rows(b)["A"]["quantity_after"] == 275

    def test_sigma_over_target_names_top3(self):
        self.kr("A", sigma=1.5)
        self.kr("B", sigma=1.5)
        b = self.body([stock("A", 275), stock("B", 275), bond(300_000), krw(150_000)])
        over = [r for r in b["remaining"] if r["type"] == "sigma_over_target"]
        assert len(over) == 1 and 1 <= len(over[0]["top"]) <= 3
        assert {"market": "kr", "symbol": "A"} in over[0]["top"]

    def test_krw_short_reported(self):
        # 주식 20 / 채권 30 / 원화 5 / 달러 45: 주식이 35%p 모자라지만 쓸 원화는 5만 원뿐이라 30만 원을 못 채운다(환전은 제안하지 않는다)
        make_fx()
        self.kr("A")
        self.kr("B")
        b = self.body([stock("A", 100), stock("B", 100), bond(300_000), krw(50_000),
                       {"cash_currency": "USD", "quantity": 450_000 / 1400}])
        assert {"group": "stock", "amount_krw": 300_000, "reason": "no_krw_cash"} in b["unplaced"], b["unplaced"]

    def test_usd_cash_never_moved_to_krw(self):
        # 달러 현금이 자산 한도를 넘어도 2단계가 줄여 원화 현금으로 보내지 않는다(환전 제안이 된다)
        make_fx()
        for s in "ABCD":
            self.kr(s, sigma=0.01)
        rows = [*(stock(s, 140) for s in "ABCD"), bond(300_000), krw(150_000), {"cash_currency": "USD", "quantity": 300}]
        b = self.body(rows)
        usd = self.rows(b)["USD"]
        assert usd["quantity_after"] == usd["quantity_before"] == 300, b

    def test_usd_cash_untouched(self):
        make_fx()
        self.kr("A")
        self.kr("B")
        b = self.body([stock("A", 410), stock("B", 410), bond(90_000), krw(90_000),
                       {"cash_currency": "USD", "quantity": 100}])
        usd = self.rows(b)["USD"]
        assert usd["quantity_after"] == usd["quantity_before"] == 100

    def test_quantity_before_keeps_request_precision(self):
        make_fx()
        make_index_etfs(("us",))
        make_instrument("us", "AAPL", sigma=0.6, seed=1)
        b = self.body([stock("AAPL", 0.1234567, market="us"), krw(1_000_000)])
        assert b["assets"][0]["quantity_before"] == 0.1234567

    def test_concentration_moves_within_stocks(self):
        # 비율은 템플릿 그대로인데 A(σ 0.4)가 위험 대부분이다. 줄인 A 몫은 같은 주식인 B로만 간다
        self.kr("A", sigma=0.4)
        self.kr("B", sigma=0.05)
        b = self.body([stock("A", 400), stock("B", 150), bond(300_000), krw(150_000)])
        rows = self.rows(b)
        assert b["steps"] == ["concentration"], b
        assert b["after"]["max_risk_share"] < b["before"]["max_risk_share"]
        assert rows["A"]["diff_krw"] < 0 < rows["B"]["diff_krw"] and rows["114260"]["diff_krw"] == 0


    def test_concentration_skips_risky_receiver(self):
        # A(σ 0.4)를 줄인 몫을 받을 주식은 B·C인데, B는 위험 종목이라 C만 받는다(명세서 3.6 2번)
        self.kr("A", sigma=0.4)
        self.kr("B", sigma=0.05, s_drawdown=84.0, s_liquidity=84.0, s_financial=84.0)
        self.kr("C", sigma=0.05)
        b = self.body([stock("A", 400), stock("B", 75), stock("C", 75), bond(300_000), krw(150_000)])
        rows = self.rows(b)
        assert "concentration" in b["steps"] and [x["symbol"] for x in b["risky"]] == ["B"], b
        assert rows["A"]["diff_krw"] < 0 and rows["B"]["diff_krw"] == 0 < rows["C"]["diff_krw"], b

    def test_concentration_keeps_stocks_within_band_when_only_risky_can_receive(self):
        # 건전 A + 위험 B + 채권: A를 줄인 몫을 받을 주식이 없다. 원화 현금이 받되 주식 비율이 허용 폭 안에 남는 데까지만
        self.kr("A", sigma=0.4)
        self.kr("B", sigma=0.3, s_drawdown=84.0, s_liquidity=84.0, s_financial=84.0)
        b = self.body([stock("A", 400), stock("B", 150), bond(300_000), krw(150_000)])
        rows = self.rows(b)
        assert "concentration" in b["steps"] and rows["A"]["diff_krw"] < 0 and rows["B"]["diff_krw"] == 0, b
        assert "allocation_off" not in {r["type"] for r in b["remaining"]}, b["remaining"]
        assert {"type": "cluster_over_limit", "cluster_id": "kr-sector-A"} in b["remaining"], b["remaining"]

    def test_new_cash_row_appended(self):
        # 원화 현금 행이 없어도 덜어낸 돈은 새 원화 현금 행으로 나간다
        self.kr("A")
        b = self.body([stock("A", 1_000)])
        cash = self.rows(b)["KRW"]
        assert cash["quantity_before"] == 0 and cash["weight_before"] == 0.0 and cash["quantity_after"] > 0
        assert "sector_fallback" in b["method"].split("+")

    def test_new_rows_count_toward_five(self):
        # 명세서 3.6: 새 행(원화 현금·기준 채권)까지 5행이 넘으면 그 결과로 evaluate를 부를 때처럼 자산 한도도 본다
        self.kr("HOT", sigma=0.9)
        for k in range(3):
            self.kr(f"S{k}", sigma=0.2)
        b = self.body([stock("HOT", 1_000), *(stock(f"S{k}", 1_000) for k in range(3))], profile="stable")
        assert len(b["assets"]) >= 5
        after = [{**({"cash_currency": a["cash_currency"]} if "cash_currency" in a
                     else {"market": a["market"], "symbol": a["symbol"]}), "quantity": a["quantity_after"]}
                 for a in b["assets"] if a["quantity_after"] > 0]
        ev = self.client.post("/api/portfolio/evaluate", {"holdings": after, "risk_profile": "stable"},
                              content_type="application/json").json()
        missing = [w for w in ev["warnings"] if w["type"] == "asset_over_limit" and w not in b["remaining"]]
        assert missing == []

    def test_errors_match_evaluate(self):
        assert self.post([{"quantity": 1}]).status_code == 400
        self.kr("A")
        VolForecast.objects.all().delete()
        assert self.post([stock("A", 1)]).status_code == 503


class IndexEtfBase(ProposalApiBase):
    """지수 ETF 세 개와 환율을 갖춘 준비. 채우기 모드와 추가 투자 테스트가 함께 쓴다."""

    def setUp(self):
        super().setUp()
        self.index = Instrument.objects.get(market="kr", symbol="069500")
        set_close(self.index, 10_000)
        # 가진 주식이 없으면 지수 몫을 국내·미국에 반씩 나눈다. 미국 몫은 SPY(7만 원)나 360750(2만 원)에 담긴다
        make_fx()
        make_index_etfs(("us",))
        self.spy = Instrument.objects.get(market="us", symbol="SPY")
        set_close(self.spy, 50)
        set_close(make_instrument("kr", "360750", is_etf=True, sector=None, sigma=0.2, seed=70), 20_000)

    def index_krw(self, body):
        rows = self.rows(body)
        return {"kr": rows["069500"]["diff_krw"], "us": sum(rows[s]["diff_krw"] for s in ("SPY", "360750") if s in rows)}

    def post(self, holdings, profile="neutral", **extra):
        return self.client.post("/api/portfolio/proposal", {"holdings": holdings, "risk_profile": profile, **extra},
                                content_type="application/json")

    def four_candidates(self, price=1_000):
        for k in range(4):
            self.candidate(f"C{k}", f"g-{k + 2}", f"gp-{k + 2}", price=price)


@override_settings(CACHES=LOCMEM)
class FillModeApiTests(IndexEtfBase):
    """명세서 3.6 1번 채우기 모드."""

    def short_rows(self):
        # 주식 0 / 채권 30 / 현금 70 → 주식 55만 원을 채운다
        return [bond(300_000), krw(700_000)]

    def test_default_is_auto(self):
        r = self.post(self.short_rows())
        assert r.status_code == 200 and r.json()["fill_mode"] in ("core", "hybrid"), r.json()

    def test_core_fills_with_index_etf(self):
        self.four_candidates()
        b = self.body(self.short_rows(), fill_mode="core")
        rows = self.rows(b)
        assert b["fill_mode"] == "core" and b["cards"] == [] and b["alternatives"] == []
        assert rows["069500"]["quantity_before"] == 0 and abs(sum(self.index_krw(b).values()) - 550_000) <= 30_000, b
        assert "allocation_off" not in {w["type"] for w in b["remaining"]}, b["remaining"]

    def test_core_grows_held_index_row(self):
        b = self.body([stock("069500", 10), bond(300_000), krw(600_000)], fill_mode="core")
        index_rows = [a for a in b["assets"] if a.get("symbol") == "069500"]
        assert len(index_rows) == 1 and index_rows[0]["quantity_after"] > index_rows[0]["quantity_before"] == 10, b

    def test_preserve_holdings_keeps_my_stocks(self):
        # 후보가 있어도 카드를 쓰지 않고, 가진 주식은 전체 조정안보다 적게 덜며 한 종목도 사라지지 않는다
        self.four_candidates()
        self.kr("A", sigma=0.6)
        self.kr("B")
        rows = [stock("A", 600), stock("B", 200), bond(100_000), krw(100_000)]
        full = self.rows(self.body(rows, fill_mode="core"))
        b = self.body(rows, fill_mode="hybrid", preserve_holdings=True)
        kept = self.rows(b)
        assert full["A"]["quantity_after"] < 600
        for s, q0 in (("A", 600), ("B", 200)):
            cut, half = q0 - full[s]["quantity_after"], q0 - kept[s]["quantity_after"]
            assert kept[s]["quantity_after"] >= 1 and half <= max(cut, 0) / 2 + 1, (s, cut, half)
        assert b["cards"] == [] and abs(sum(a["diff_krw"] for a in b["assets"])) <= len(b["assets"])

    def test_preserve_holdings_forces_core(self):
        self.four_candidates()
        b = self.body(self.short_rows(), fill_mode="hybrid", preserve_holdings=True)
        assert b["fill_mode"] == "core" and b["cards"] == []

    def test_base_allocation_applies_to_this_call_only(self):
        ratios = {"stock": 20, "bond": 30, "cash": 50}
        b = self.body(self.short_rows(), fill_mode="core", base_allocation=ratios)
        self.assertAlmostEqual(b["allocation"]["base"]["stock"], 0.2)
        assert abs(b["allocation"]["after"]["stock"] - 0.2) < 0.02
        self.assertAlmostEqual(self.body(self.short_rows())["allocation"]["base"]["stock"], 0.55)

    def test_base_allocation_must_sum_to_100(self):
        r = self.post(self.short_rows(), base_allocation={"stock": 20, "bond": 30, "cash": 40})
        assert r.status_code == 400 and "base_allocation" in r.json()["fields"], r.json()

    def test_core_ignores_invalid_cards(self):
        b = self.body(self.short_rows(), fill_mode="core", cards=[{"market": "kr", "symbol": "ZZZ"}])
        assert b["fill_mode"] == "core" and b["cards"] == []

    def test_core_small_us_budget_uses_360750(self):
        # 미국 몫(약 2할)이 SPY 한 주(2천 달러 = 280만 원)보다 작아 국내 상장 360750(2만 원)으로 채운다
        set_close(self.spy, 2_000)
        self.kr("A")
        us = make_instrument("us", "U1", sigma=0.2, sector="tech", seed=71)
        set_close(us, 100)
        b = self.body([stock("A", 100), stock("U1", 1, market="us"), bond(300_000), krw(600_000)], fill_mode="core")
        symbols = {a.get("symbol") for a in b["assets"]}
        assert "360750" in symbols and "SPY" not in symbols, b["assets"]
        assert self.rows(b)["360750"]["quantity_after"] > 0

    def test_core_spy_remainder_goes_to_360750(self):
        # 미국 몫이 SPY 1.37주어치면 정수 주로 내릴 때 0.37주(약 26만 원)가 원화 현금에 남아 주식 비율이 13%p 모자랐다.
        # SPY는 정수 주만 담고 자투리는 360750으로 채워, 남는 현금이 360750 한 주 값보다 작아야 한다
        set_close(self.spy, 500)
        us = make_instrument("us", "U1", sigma=0.2, sector="tech", seed=71)
        set_close(us, 100)
        b = self.body([stock("U1", 1, market="us"), krw(1_860_000)], fill_mode="core")
        rows = self.rows(b)
        assert rows["SPY"]["quantity_after"] >= 1 and rows["360750"]["quantity_after"] > 0, b["assets"]
        alloc = b["allocation"]
        assert alloc["applied"]["stock"] - alloc["after"]["stock"] < 20_000 / 2_000_000 + 1e-9, alloc

    def us_remainder_setup(self):
        # 미국 지수 몫 약 96만 원 = SPY(400달러 = 56만 원) 1.7주어치. 자투리가 0.5주를 넘어야 SPY 행이 둘로 나뉠 때
        # 두 번째 행도 반올림으로 1주가 되어 응답에 보인다
        set_close(self.spy, 400)
        set_close(make_instrument("us", "AGG", is_etf=True, asset_class="bond", sector=None, sigma=0.05, seed=72), 100)
        set_close(make_instrument("us", "U1", sigma=0.2, sector="tech", seed=71), 100)
        return [stock("U1", 1, market="us"), krw(1_860_000)]

    def test_spy_remainder_added_after_bond_etf(self):
        # 360750은 SPY와 거의 같은 열이라 먼저 붙이면 뒤에 붙는 채권 ETF의 상관행렬이 양의 준정부호를 벗어나
        # joint_corr에서 빠졌다(실데이터 5천만 원 hybrid에서 AGG 750만 원이 현금에 남음). 자투리는 채권 뒤에 붙인다
        b = self.body(self.us_remainder_setup(), fill_mode="core")
        order = [a.get("symbol") for a in b["assets"]]
        assert "AGG" in order and "360750" in order and order.index("AGG") < order.index("360750"), order

    def test_spy_remainder_to_spy_when_360750_unplaceable(self):
        # 360750을 붙이지 못하면 자투리는 예전처럼 SPY에 두어 원화 현금 unplaced로 빠지지 않는다
        from risk import views
        real_load, real_jc, blocked = views._load_one, views.joint_corr, []

        def load(market, symbol):
            got = real_load(market, symbol)
            if symbol == "360750" and got:
                blocked.append(got[1])
            return got

        def jc(corr, returns, cand):
            return None if any(cand is r for r in blocked) else real_jc(corr, returns, cand)

        with patch.object(views, "_load_one", load), patch.object(views, "joint_corr", jc):
            b = self.body(self.us_remainder_setup(), fill_mode="core")
        assert "360750" not in self.rows(b) and self.rows(b)["SPY"]["quantity_after"] >= 1, b["assets"]
        # rows()는 종목 코드로 합쳐 보여 주므로, 이번에 붙인 SPY 행을 늘리지 않고 SPY 행을 하나 더 만들어도 위 검사는 통과한다
        assert [a.get("symbol") for a in b["assets"]].count("SPY") == 1, b["assets"]
        assert [u for u in b["unplaced"] if u["group"] == "stock"] == [], b["unplaced"]

    def test_index_split_ignores_held_bonds(self):
        # 국내 채권만 담은 처음 구성에서 채권까지 시장 몫으로 세면 주식 몫이 모두 KODEX 200으로 갔다
        for mode in ("core", "hybrid"):
            self.assert_half(self.index_krw(self.body(self.short_rows(), fill_mode=mode)))

    def assert_half(self, got):
        assert abs(got["kr"] - got["us"]) <= 40_000 and min(got.values()) > 0, got

    def test_index_split_stays_half_after_adding_money(self):
        # 조정안대로 KODEX 200과 360750을 반씩 가진 뒤 현금을 더 넣어도 국내로 기울지 않는다
        set_close(self.spy, 1_000)
        b = self.body([stock("069500", 20), stock("360750", 10), bond(300_000), krw(1_000_000)], fill_mode="core")
        self.assert_half(self.index_krw(b))

    def test_index_split_follows_held_stocks(self):
        # 가진 주식이 국내뿐이면 미국 채권이 있어도 지수 몫은 국내로 간다
        set_close(make_instrument("us", "AGG", is_etf=True, asset_class="bond", sector=None, sigma=0.05, seed=72), 100)
        self.kr("A")
        b = self.body([stock("A", 100), stock("AGG", 2, market="us"), krw(600_000)], fill_mode="core")
        got = self.index_krw(b)
        assert got["kr"] > 0 and got["us"] == 0, got

    def test_card_limits_checked_with_index_in_book(self):
        # 카드를 채권·현금뿐인 장부에 먼저 담으면 묶음 한도에 걸려 카드 몫 30%를 못 채우고 지수 ETF로 넘어갔다
        # 둘째 카드는 한 주(8만 원, σ 0.6)만으로 첫 카드보다 위험이 훨씬 커서, 지수 몫이 없으면 군집 한도 50%를 넘는다
        self.candidate("C0", "g-2", "gp-2", cap=2e12)
        self.candidate("C1", "g-3", "gp-3", sigma=0.6, price=80_000)
        b = self.body(self.short_rows(), fill_mode="hybrid")
        cards = sum(c["amount_krw"] for c in b["cards"])
        assert cards >= 0.25 * b["fill"]["stock"], (cards, b["fill"], b["cards"])

    def test_card_limits_count_us_index_below_one_spy_share(self):
        # 가진 주식이 미국뿐이고 지수 몫이 SPY 한 주(140만 원)보다 작으면, 자투리를 빼고 본 장부는 채권·현금·1주뿐이라 카드가 막혔다
        set_close(self.spy, 1_000)
        set_close(make_instrument("us", "U1", sigma=0.2, sector="tech", seed=71), 1)
        self.candidate("C0", "g-2", "gp-2", cap=2e12)
        self.candidate("C1", "g-3", "gp-3", sigma=0.6, price=80_000)
        b = self.body([stock("U1", 1, market="us"), *self.short_rows()], fill_mode="hybrid")
        cards, rows = sum(c["amount_krw"] for c in b["cards"]), self.rows(b)
        assert cards >= 0.25 * b["fill"]["stock"], (cards, b["fill"])
        # 카드를 고르는 동안만 쓴 SPY 칸은 남지 않고 자투리는 360750에 담긴다
        assert "SPY" not in rows and rows["360750"]["quantity_after"] > 0, b["assets"]
        assert abs(sum(a["diff_krw"] for a in b["assets"])) <= len(b["assets"])

    def test_new_card_stays_in_limit_when_remainder_goes_to_360750(self):
        # 실데이터에서 360750의 예측 변동성은 SPY의 절반이다. 자투리를 SPY로 보고 카드를 고르면 새로 권한 카드가 한도를 넘었다
        set_close(self.spy, 1_000)
        VolForecast.objects.filter(instrument=self.spy).update(sigma_ann=0.6)
        VolForecast.objects.filter(instrument__symbol="360750").update(sigma_ann=0.1)
        set_close(make_instrument("us", "U1", sigma=0.2, sector="tech", seed=71), 1)
        self.candidate("C0", "g-2", "gp-2", cap=2e12)
        self.candidate("C1", "g-3", "gp-3", sigma=0.6, price=80_000)
        b = self.body([stock("U1", 1, market="us"), *self.short_rows()], fill_mode="hybrid")
        over = [w for w in b["remaining"] if w["type"] in ("asset_over_limit", "cluster_over_limit")]
        assert not {c["symbol"] for c in b["cards"]} & {w.get("symbol") for w in over} and "C1" not in self.rows(b), (over, b["cards"])

    def test_hybrid_splits_70_30(self):
        self.four_candidates()
        b = self.body(self.short_rows(), fill_mode="hybrid")
        cards = sum(c["amount_krw"] for c in b["cards"])
        assert b["fill_mode"] == "hybrid" and len(b["cards"]) >= 2, b
        assert cards <= 0.3 * b["fill"]["stock"] + 1_000, (cards, b["fill"])
        assert sum(self.index_krw(b).values()) >= 0.65 * b["fill"]["stock"], b
        assert "erc@1" in b["method"].split("+")

    def test_auto_picks_hybrid_when_two_cards_fit(self):
        self.four_candidates()
        b = self.body(self.short_rows())
        assert b["fill_mode"] == "hybrid" and len(b["cards"]) >= 2, b

    def test_auto_picks_core_when_cards_too_expensive(self):
        # 카드 몫 16.5만 원으로 10만 원짜리 두 장을 한 주씩 살 수 없다
        self.four_candidates(price=100_000)
        b = self.body(self.short_rows())
        assert b["fill_mode"] == "core" and b["cards"] == [], b

    def test_auto_with_chosen_cards_stays_hybrid(self):
        # 화면이 auto로 받은 hybrid에서 카드 하나를 빼면 남은 한 장을 cards로 다시 부른다. 2장 미만이라고 core로 바꾸면
        # 사용자가 뺀 적 없는 카드까지 사라진다(리뷰 지적). cards를 보냈으면 사용자가 카드를 고른 것이라 hybrid다
        self.four_candidates()
        b = self.body(self.short_rows(), cards=[{"market": "kr", "symbol": "C0"}])
        assert b["fill_mode"] == "hybrid" and [c["symbol"] for c in b["cards"]] == ["C0"], b

    def test_fill_mode_null_without_stock_shortage(self):
        assert self.body(self.template_rows())["fill_mode"] is None

    def test_invalid_fill_mode(self):
        r = self.post(self.short_rows(), fill_mode="all_in")
        assert r.status_code == 400 and "fill_mode" in r.json()["fields"]

    def test_concentration_sends_to_held_index_etf(self):
        # 건전 A + 위험 B + 지수 ETF + 채권: A를 줄인 몫은 위험 종목 B가 아니라 지수 ETF가 받고, 원화 현금으로 가지 않는다
        set_close(self.index, 1_000)
        self.kr("A", sigma=0.4)
        self.kr("B", sigma=0.3, s_drawdown=84.0, s_liquidity=84.0, s_financial=84.0)
        b = self.body([stock("A", 400), stock("B", 75), stock("069500", 75), bond(300_000), krw(150_000)])
        rows = self.rows(b)
        assert "concentration" in b["steps"] and rows["A"]["diff_krw"] < 0 < rows["069500"]["diff_krw"], b
        assert rows["B"]["diff_krw"] == 0 and abs(rows["KRW"]["diff_krw"]) < 2_000, b


@override_settings(CACHES=LOCMEM)
class NewMoneyApiTests(IndexEtfBase):
    """명세서 3.6 '추가 투자': 기존 행은 줄이지 않고 새 돈만 기준 비율대로 나눠 담는다."""

    def add(self, holdings, amount, **extra):
        b = self.body(holdings, **{"fill_mode": "core", "new_money_krw": amount, **extra})
        assert b["steps"] == ["new_money"], b
        for a in b["assets"]:
            assert a["quantity_after"] >= a["quantity_before"], a
        assert abs(sum(a["diff_krw"] for a in b["assets"]) - amount) <= len(b["assets"]), b["assets"]
        assert abs(sum(a["weight_after"] for a in b["assets"]) - 1) < 1e-6, b["assets"]
        return b

    def test_omitted_keeps_shape(self):
        b = self.body(self.template_rows())
        assert set(b) == TOP_KEYS and b["steps"] == [], b

    def test_small_money_is_still_split(self):
        # 5%p 허용 폭을 보지 않는다. 채권 몫 2.4만 원 = 2주
        b = self.add(self.template_rows(), 80_000)
        assert self.rows(b)["114260"]["diff_krw"] == 20_000, b["assets"]
        assert sum(self.index_krw(b).values()) > 0, b["assets"]

    def test_skewed_stock_still_gets_its_share(self):
        # 주식이 이미 80%여도 새 돈은 정한 비율대로 나눈다. 부족분으로 나누면 주식 몫이 0이 되어 담을 칸이 없다
        self.kr("A")
        b = self.add([stock("A", 800), bond(100_000), krw(100_000)], 1_000_000)
        assert self.rows(b)["A"]["diff_krw"] == 0 and abs(b["fill"]["stock"] - 550_000) < 30_000, b["fill"]

    def test_all_stock_split_for_auto_fill(self):
        # 화면의 자동 담기: 남은 주식 예산만 보내고 모두 주식에 넣는다
        self.four_candidates()
        b = self.add([bond(900_000), krw(100_000)], 1_000_000, fill_mode="auto",
                     base_allocation={"stock": 100, "bond": 0, "cash": 0})
        assert b["fill"]["bond"] == 0 and b["fill"]["stock"] > 950_000, b["fill"]

    def test_concentrated_holding_is_not_cut(self):
        self.kr("A", sigma=0.6)
        self.kr("B")
        self.kr("C")
        rows = [stock("A", 450), stock("B", 50), stock("C", 50), bond(300_000), krw(150_000)]
        assert "concentration" in self.body(rows, fill_mode="core")["steps"]
        self.add(rows, 100_000)

    def test_existing_cash_is_not_spent(self):
        b = self.add([bond(300_000), krw(700_000)], 100_000)
        assert self.rows(b)["KRW"]["quantity_after"] >= 700_000, b["assets"]

    def test_fractional_shares_kept(self):
        make_instrument("us", "AAPL", sigma=0.3, seed=1)
        b = self.add([stock("AAPL", 1.23456784, market="us"), krw(100_000)], 100_000)
        assert self.rows(b)["AAPL"]["quantity_after"] == 1.23456784, b["assets"]

    def test_no_krw_row_gets_new_row(self):
        self.kr("A")
        b = self.add([stock("A", 600), bond(400_000)], 1_000_000)
        cash = self.rows(b)["KRW"]
        assert cash["quantity_before"] == 0 and cash["quantity_after"] > 0, cash

    def test_less_than_one_share_stays_cash(self):
        b = self.add(self.template_rows(), 500)
        assert self.rows(b)["KRW"]["diff_krw"] == 500, b["assets"]

    def test_usd_cash_untouched_with_new_money(self):
        self.kr("A")
        b = self.add([stock("A", 500), {"cash_currency": "USD", "quantity": 300}], 1_000_000)
        assert self.rows(b)["USD"]["quantity_after"] == 300, b["assets"]

    def test_cards_share_new_money(self):
        self.four_candidates()
        b = self.add(self.template_rows(), 1_000_000, fill_mode="hybrid")
        assert b["cards"] and sum(c["amount_krw"] for c in b["cards"]) <= 0.3 * 550_000 + 1_000, b["cards"]

    def test_invalid_values(self):
        rows = self.template_rows()
        for bad in ({"new_money_krw": 0}, {"new_money_krw": -1}, {"new_money_krw": "abc"},
                    {"new_money_krw": 10**15 + 1}, {"new_money_krw": 1000, "preserve_holdings": True}):
            r = self.post(rows, **bad)
            assert r.status_code == 400 and "new_money_krw" in r.json()["fields"], (bad, r.json())
