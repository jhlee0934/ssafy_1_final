import time
from datetime import timedelta

import numpy as np
from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import FxDaily, PriceDaily, VolForecast
from accounts.models import User
from market.models import MarketSentiment
from market.recommend import current_scores
from risk.allocation import target_sigma
from risk.data import index_sigmas
from risk.profiles import PROFILES, TEMPLATES
from risk.tests.fixtures import AS_OF, make_cluster, make_fx, make_index_etfs, make_instrument, make_recommend

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
TOP_KEYS = {"as_of", "method", "total_krw", "sigma_p", "monthly_loss_krw", "monthly_avg_loss_krw", "price_range_krw", "effective_n",
            "diversification", "profile", "warnings", "assets", "clusters", "allocation"}
STOCK_KEYS = {"market", "symbol", "name", "currency", "asset_class", "risk_bucket", "price", "quantity", "value_krw",
              "weight", "sigma", "risk_share", "color_ratio", "cluster_id", "score", "fallback", "role",
              "trend_down", "risky"}
CASH_KEYS = {"cash_currency", "currency", "asset_class", "risk_bucket", "quantity", "value_krw", "weight", "sigma",
             "risk_share", "color_ratio", "cluster_id", "fallback", "role"}


def stock(market, symbol, quantity=10):
    return {"market": market, "symbol": symbol, "quantity": quantity}


KRW = {"cash_currency": "KRW", "quantity": 1_000_000}


@override_settings(CACHES=LOCMEM)
class EvaluateTests(TestCase):
    def setUp(self):
        cache.clear()
        # 설계 4.3: 목표 변동성은 시장 지수 σ × 성향 배수다. 국내 지수 σ를 0.5로 두면 국내만 가진 중립형 목표가 0.5다
        make_index_etfs(("kr",), sigma=0.5)

    def post(self, body):
        return self.client.post("/api/portfolio/evaluate", body, content_type="application/json")

    def us_ready(self):
        # 미국 몫이 생기면(현금만 가져 반반인 경우 포함) SPY와 환율이 있어야 목표를 낸다
        make_fx()
        make_index_etfs(("us",))

    def sentiment(self, market, score_5d, day=AS_OF):
        MarketSentiment.objects.create(market=market, date=day, score=score_5d, score_5d=score_5d, method="sent@1")

    def test_allocation_block_and_target_from_index(self):
        make_instrument("kr", "005930")
        body = self.post({"holdings": [stock("kr", "005930"), KRW]}).json()
        alloc = body["allocation"]
        assert alloc["base"] == TEMPLATES["neutral"] and alloc["applied"] == TEMPLATES["neutral"]
        assert alloc["sentiment"] == {"score": 50.0, "zone": "neutral", "markets": {"kr": None, "us": None}}
        assert alloc["market_share"] == {"kr": 1.0, "us": 0.0}
        assert set(alloc["current"]) == {"stock", "bond", "cash"}
        # 국내 지수 σ 0.5 × 배수가 상한(중립 25%·안정 15%)에 걸린다
        self.assertAlmostEqual(body["profile"]["target_sigma"], 0.25)
        stable = self.post({"holdings": [stock("kr", "005930"), KRW], "risk_profile": "stable"}).json()
        self.assertAlmostEqual(stable["profile"]["target_sigma"], 0.15)

    def test_target_mixes_markets_by_share(self):
        make_fx()
        # 국내 지수(setUp)와 다른 시드라야 두 지수 수익률이 같지 않다
        make_index_etfs(("us",), sigma=0.2, seed=70)
        make_instrument("kr", "A", seed=1)
        make_instrument("us", "B", seed=2)
        body = self.post({"holdings": [stock("kr", "A", 10), stock("us", "B", 1)]}).json()
        shares = body["allocation"]["market_share"]
        sig, rho = index_sigmas(shares)
        expected = target_sigma(sig, shares, PROFILES["neutral"], rho)
        self.assertAlmostEqual(body["profile"]["target_sigma"], expected)
        assert 0 < shares["us"] < 1
        # 무작위 지수 수익률은 상관이 1보다 낮아, 목표가 두 시장 항의 단순 합보다 작다
        assert rho < 0.9 and expected < target_sigma(sig, shares, PROFILES["neutral"], 1.0)

    def test_greed_index_lowers_applied_stock(self):
        make_instrument("kr", "005930")
        make_recommend(make_instrument("kr", "R", seed=3), as_of=AS_OF)
        self.sentiment("kr", 78.0)
        alloc = self.post({"holdings": [stock("kr", "005930"), KRW]}).json()["allocation"]
        self.assertAlmostEqual(alloc["applied"]["stock"], 0.55 - 0.056)
        assert alloc["sentiment"]["zone"] == "extreme_greed" and alloc["sentiment"]["markets"]["kr"] == 78.0

    def test_fear_index_keeps_kr_stock(self):
        make_instrument("kr", "005930")
        make_recommend(make_instrument("kr", "R", seed=3), as_of=AS_OF)
        self.sentiment("kr", 20.0)
        alloc = self.post({"holdings": [stock("kr", "005930"), KRW]}).json()["allocation"]
        assert alloc["applied"] == TEMPLATES["neutral"] and alloc["sentiment"]["zone"] == "extreme_fear"

    def test_stale_index_is_ignored(self):
        make_instrument("kr", "005930")
        make_recommend(make_instrument("kr", "R", seed=3), as_of=AS_OF)
        self.sentiment("kr", 78.0, AS_OF - timedelta(days=11))
        alloc = self.post({"holdings": [stock("kr", "005930"), KRW]}).json()["allocation"]
        assert alloc["sentiment"]["score"] == 50.0 and alloc["applied"] == TEMPLATES["neutral"]

    def test_allocation_off_warning(self):
        make_instrument("kr", "005930")
        warnings = self.post({"holdings": [stock("kr", "005930")]}).json()["warnings"]
        off = [w for w in warnings if w["type"] == "allocation_off"]
        assert [w["group"] for w in off] == ["stock", "bond", "cash"]
        assert off[0] == {"type": "allocation_off", "group": "stock", "current": 1.0, "applied": 0.55}

    def test_kr_only_does_not_need_fx(self):
        make_instrument("kr", "005930")
        assert not FxDaily.objects.exists()
        assert self.post({"holdings": [stock("kr", "005930")]}).status_code == 200

    def test_missing_index_etf_is_503(self):
        make_fx()
        make_instrument("us", "B", seed=2)
        assert self.post({"holdings": [stock("us", "B", 1)]}).status_code == 503

    def test_saved_ratio_used_for_logged_in_user(self):
        user = User.objects.create_user(email="a@example.com", password="pw-123456789", stock_pct=60, bond_pct=25,
                                        cash_pct=15)
        self.client.force_login(user)
        make_instrument("kr", "005930")
        alloc = self.post({"holdings": [stock("kr", "005930"), KRW]}).json()["allocation"]
        assert alloc["base"] == {"stock": .60, "bond": .25, "cash": .15}

    def test_preview_other_profile_uses_template(self):
        user = User.objects.create_user(email="a@example.com", password="pw-123456789", stock_pct=60, bond_pct=25,
                                        cash_pct=15)
        self.client.force_login(user)
        make_instrument("kr", "005930")
        body = self.post({"holdings": [stock("kr", "005930"), KRW], "risk_profile": "aggressive"}).json()
        assert body["allocation"]["base"] == TEMPLATES["aggressive"]

    def test_allocation_preview_with_unsaved_ratio(self):
        make_fx()
        make_index_etfs(("us",), sigma=0.2)
        r = self.client.get("/api/portfolio/allocation-preview?stock=80&bond=10&cash=10")
        body = r.json()
        assert r.status_code == 200, body
        assert body["applied"] == {"stock": .80, "bond": .10, "cash": .10}
        assert body["market_share"] == {"kr": .5, "us": .5}
        sig, rho = index_sigmas(body["market_share"])
        self.assertAlmostEqual(body["target_sigma"], target_sigma(sig, body["market_share"], PROFILES["neutral"], rho))

    def test_allocation_preview_rejects_bad_sum(self):
        assert self.client.get("/api/portfolio/allocation-preview?stock=80&bond=10&cash=20").status_code == 400

    def test_response_shape_and_profile_defaults_to_neutral(self):
        make_instrument("kr", "005930")
        r = self.post({"holdings": [stock("kr", "005930"), KRW]})
        body = r.json()
        assert r.status_code == 200, body
        assert set(body) == TOP_KEYS
        assert set(body["assets"][0]) == STOCK_KEYS and set(body["assets"][1]) == CASH_KEYS
        assert body["profile"] == {"target_sigma": 0.25, "asset_limit": 0.30, "cluster_limit": 0.50}
        assert body["method"] == "har@1+lw@1+sector_fallback"
        assert np.isclose(sum(a["risk_share"] for a in body["assets"]), 1.0)
        assert isinstance(body["total_krw"], int) and isinstance(body["monthly_loss_krw"], int)
        assert isinstance(body["monthly_avg_loss_krw"], int)

    def test_trend_down_on_held_stock(self):
        down, up = make_instrument("kr", "A", seed=1), make_instrument("kr", "B", seed=2)
        make_recommend(down, as_of=AS_OF, situations="ma_breakdown", ema=True)
        make_recommend(up, as_of=AS_OF, situations="ma_breakout")
        assets = self.post({"holdings": [stock("kr", "A"), stock("kr", "B"), KRW]}).json()["assets"]
        assert assets[0]["trend_down"] == {"ema": True} and assets[1]["trend_down"] is None
        assert "trend_down" not in assets[2]

    def test_risky_reasons_on_held_stock(self):
        # 조정안의 위험 종목과 같은 기준이다. 점수를 모르면 위험으로 보지 않는다
        make_instrument("kr", "A", s_drawdown=84.0, s_liquidity=84.0, s_financial=84.0)
        make_instrument("kr", "B", seed=2, suspended=True)
        make_instrument("kr", "C", seed=3)
        assets = self.post({"holdings": [stock("kr", "A"), stock("kr", "B"), stock("kr", "C"), KRW]}).json()["assets"]
        assert [a.get("risky", "-") for a in assets] == [["rec_risk_over_cap"], ["suspended"], None, "-"]

    def test_risk_profile_param_overrides(self):
        make_instrument("kr", "005930")
        r = self.post({"holdings": [stock("kr", "005930")], "risk_profile": "stable"})
        self.assertAlmostEqual(r.json()["profile"]["target_sigma"], 0.15)

    def test_unknown_risk_profile_is_400(self):
        r = self.post({"holdings": [KRW], "risk_profile": "yolo"})
        assert r.status_code == 400 and set(r.json()["fields"]) == {"risk_profile"}

    def test_krw_cash_only(self):
        # 경계 사례 3. 현금만 가지면 시장 몫이 반반이라 미국 지수도 읽는다
        self.us_ready()
        r = self.post({"holdings": [KRW]})
        body = r.json()
        assert r.status_code == 200 and body["sigma_p"] == 0 and body["assets"][0]["color_ratio"] == 0
        assert body["price_range_krw"] == [1_000_000, 1_000_000]
        assert [w["type"] for w in body["warnings"]] == ["allocation_off"] * 3

    def test_empty_holdings_is_400(self):
        r = self.post({"holdings": []})
        assert r.status_code == 400 and r.json()["fields"] == {"holdings": ["보유 자산을 한 줄 이상 넣어 주세요."]}

    def test_over_100_rows_is_400_as_list_error(self):
        rows = [{"cash_currency": "KRW", "quantity": n + 1} for n in range(101)]
        r = self.post({"holdings": rows})
        assert r.status_code == 400 and r.json()["fields"] == {"holdings": ["보유 자산은 100줄까지 넣을 수 있습니다."]}

    def test_over_100_rows_rejected_before_row_errors(self):
        rows = [{"cash_currency": "KRW", "quantity": n + 1} for n in range(150)]
        rows[3]["quantity"] = -1
        r = self.post({"holdings": rows})
        assert r.status_code == 400 and r.json()["fields"] == {"holdings": ["보유 자산은 100줄까지 넣을 수 있습니다."]}

    def test_holdings_not_a_list_is_list_error(self):
        for bad in ["x", {}]:
            r = self.post({"holdings": bad})
            assert r.status_code == 400 and r.json()["fields"] == {"holdings": ["보유 자산 목록이 아닙니다."]}, bad

    def test_us_value_uses_fx_on_or_before_us_as_of(self):
        make_instrument("us", "AAPL")
        make_fx(rate=1400.0)
        make_index_etfs(("us",))
        usd = {"holdings": [{"cash_currency": "USD", "quantity": 10}]}
        sigma = self.post(usd).json()["assets"][0]["sigma"]
        # 미국 기준일 뒤에 쌓인 환율은 환산에도 변동성에도 쓰지 않는다(MR !45 리뷰)
        FxDaily.objects.create(date=AS_OF + timedelta(days=3), usdkrw=2000.0)
        cache.clear()
        r = self.post(usd)
        assert r.status_code == 200 and r.json()["assets"][0]["value_krw"] == 14000
        assert r.json()["assets"][0]["sigma"] == sigma

    def test_evaluate_is_throttled_per_ip(self):
        from unittest import mock

        from risk.views import EvaluateThrottle
        self.us_ready()
        with mock.patch.object(EvaluateThrottle, "THROTTLE_RATES", {"evaluate": "2/min"}):
            codes = [self.post({"holdings": [KRW]}).status_code for _ in range(3)]
        assert codes == [200, 200, 429]

    def test_value_underflow_to_zero_is_400(self):
        # 종가 0.3에 수량 5e-324를 곱하면 0으로 떨어져 비중이 NaN이 된다
        inst = make_instrument("us", "PENNY")
        PriceDaily.objects.filter(instrument=inst).update(close=0.3)
        make_fx()
        r = self.post({"holdings": [{"market": "us", "symbol": "PENNY", "quantity": 5e-324}]})
        assert r.status_code == 400 and r.json()["fields"] == {"holdings": ["평가액 합계가 0입니다. 수량을 확인해 주세요."]}

    def test_negative_quantity_is_400(self):
        r = self.post({"holdings": [KRW, {"cash_currency": "USD", "quantity": -1}]})
        assert r.status_code == 400
        assert r.json()["fields"]["holdings"][0] == {} and "quantity" in r.json()["fields"]["holdings"][1]

    def test_zero_quantity_is_400(self):
        r = self.post({"holdings": [{"cash_currency": "KRW", "quantity": 0}]})
        assert r.status_code == 400 and "quantity" in r.json()["fields"]["holdings"][0]

    def test_duplicate_holding_is_400(self):
        make_instrument("kr", "005930")
        r = self.post({"holdings": [stock("kr", "005930"), KRW, stock("kr", "005930", 5)]})
        assert r.status_code == 400
        assert r.json()["fields"] == {"holdings": [{}, {}, {"symbol": ["같은 자산이 두 번 들어 있습니다."]}]}

    def test_non_finite_or_huge_quantity_is_400(self):
        for q in ["NaN", "inf", 1e16]:
            r = self.post({"holdings": [{"cash_currency": "KRW", "quantity": q}]})
            assert r.status_code == 400 and "quantity" in r.json()["fields"]["holdings"][0], q

    def test_row_needs_symbol_or_cash_currency(self):
        assert self.post({"holdings": [{"quantity": 1}]}).status_code == 400
        assert self.post({"holdings": [{**KRW, "market": "kr", "symbol": "005930"}]}).status_code == 400

    def test_unknown_symbol_is_400_with_row(self):
        r = self.post({"holdings": [KRW, stock("kr", "000000")]})
        assert r.status_code == 400 and r.json()["fields"] == {"holdings": [{}, {"symbol": ["없는 종목입니다."]}]}

    def test_index_only_portfolio_has_no_limit_warnings(self):
        # 지수 σ 0.5 > 중립형 목표 25%: 변동성 경고는 나오고, 지수 묶음의 위험 기여 100%는 묶음 경고가 아니다
        body = self.post({"holdings": [stock("kr", "069500")]}).json()
        types = {w["type"] for w in body["warnings"]}
        assert "sigma_over_target" in types
        assert not types & {"asset_over_limit", "cluster_over_limit"}
        assert [c["cluster_id"] for c in body["clusters"]] == ["asset-index"]

    def test_leveraged_index_keeps_limits(self):
        make_instrument("kr", "122630", sigma=0.9, is_etf=True, sector=None, seed=9)
        for n in range(4):
            make_instrument("kr", f"00000{n}", sigma=0.1, sector=f"업종{n}", seed=10 + n)
        body = self.post({"holdings": [stock("kr", "122630"), *[stock("kr", f"00000{n}") for n in range(4)]]}).json()
        assert {"type": "asset_over_limit", "market": "kr", "symbol": "122630"} in body["warnings"]

    def test_sector_fallback_groups(self):
        make_instrument("kr", "005930", seed=1)
        make_instrument("kr", "000660", seed=2)
        make_instrument("kr", "114260", is_etf=True, asset_class="bond", sector=None, seed=3)
        r = self.post({"holdings": [stock("kr", "005930"), stock("kr", "000660"), stock("kr", "114260")]})
        clusters = {c["cluster_id"]: c for c in r.json()["clusters"]}
        assert set(clusters) == {"kr-sector-반도체", "asset-bond"}
        assert clusters["kr-sector-반도체"]["name"] == "반도체" and clusters["asset-bond"]["name"] is None
        assert np.isclose(sum(c["weight"] for c in clusters.values()), 1.0)

    def test_evaluate_groups_by_cluster(self):
        a = make_instrument("kr", "005930", seed=1)
        b = make_instrument("kr", "000660", seed=2)
        make_cluster(a, "g-7", "반도체 · 삼성전자")
        make_cluster(b, "g-7", "반도체 · 삼성전자")
        body = self.post({"holdings": [stock("kr", "005930"), stock("kr", "000660"), KRW]}).json()
        assert [x["cluster_id"] for x in body["assets"]] == ["g-7", "g-7", "asset-cash"]
        clusters = {c["cluster_id"]: c for c in body["clusters"]}
        assert set(clusters) == {"g-7", "asset-cash"} and clusters["g-7"]["name"] == "반도체 · 삼성전자"
        assert np.isclose(clusters["g-7"]["weight"], body["assets"][0]["weight"] + body["assets"][1]["weight"])
        assert np.isclose(clusters["g-7"]["risk_share"], body["assets"][0]["risk_share"] + body["assets"][1]["risk_share"])
        assert body["method"] == "har@1+lw@1+cluster@2+sector_fallback"
        assert "instrument_id" not in body["assets"][0]

    def test_cluster_over_limit_uses_cluster_id(self):
        a = make_instrument("kr", "005930")
        make_cluster(a, "g-7")
        body = self.post({"holdings": [stock("kr", "005930")]}).json()
        assert {"type": "cluster_over_limit", "cluster_id": "g-7"} in body["warnings"]
        assert body["method"] == "har@1+lw@1+cluster@2"

    def test_evaluate_cluster_hub_and_parent(self):
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "MU", seed=2)
        self.us_ready()
        make_cluster(a, "g-3", "반도체 · 삼성전자", method="cluster@2", role="hub", parent_id="gp-1", parent_name="반도체 묶음")
        make_cluster(u, "g-3", "반도체 · 삼성전자", method="cluster@2", role="core", parent_id="gp-1", parent_name="반도체 묶음")
        body = self.post({"holdings": [stock("kr", "005930"), stock("us", "MU")]}).json()
        assert [x["role"] for x in body["assets"]] == ["hub", "core"]
        assert body["clusters"] == [{"cluster_id": "g-3", "name": "반도체 · 삼성전자", "weight": body["clusters"][0]["weight"],
                                     "risk_share": body["clusters"][0]["risk_share"],
                                     "hub": {"market": "kr", "symbol": "005930", "name": "종목005930"},
                                     "parent_id": "gp-1", "parent_name": "반도체 묶음"}]
        assert body["method"] == "har@1+lw@1+cluster@2"

    def test_evaluate_fallback_has_no_role(self):
        make_instrument("kr", "005930")
        body = self.post({"holdings": [stock("kr", "005930"), KRW]}).json()
        assert [x["role"] for x in body["assets"]] == [None, None]
        assert all((c["hub"], c["parent_id"], c["parent_name"]) == (None, None, None) for c in body["clusters"])

    def test_unavailable_is_503(self):
        make_instrument("kr", "005930", forecast=False)
        # 지수 ETF의 예측까지 없어야 배치 결과가 하나도 없는 상태다
        VolForecast.objects.all().delete()
        r = self.post({"holdings": [stock("kr", "005930")]})
        assert r.status_code == 503 and r.json() == {"detail": "배치 결과가 아직 없습니다."}

    def test_thirty_assets_under_300ms(self):
        self.us_ready()
        holdings = []
        for n in range(30):
            market = "kr" if n < 20 else "us"
            symbol = f"{n:06d}" if market == "kr" else f"T{n}"
            make_instrument(market, symbol, sector=f"업종{n % 6}", sigma=0.2 + n / 100, seed=n)
            holdings.append(stock(market, symbol))
        body = {"holdings": holdings}
        assert self.post(body).status_code == 200
        t = time.perf_counter()
        r = self.post(body)
        ms = (time.perf_counter() - t) * 1000
        print(f"\n30 assets warm: {ms:.0f}ms")
        assert r.status_code == 200 and ms < 300, ms
        assert len(r.json()["assets"]) == 30
