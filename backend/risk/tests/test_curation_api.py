"""POST /api/portfolio/curation (명세서 3.5 큐레이션, 4.3, 설계 6.3)."""
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import FxDaily, PriceDaily
from risk import views
from risk.tests.fixtures import AS_OF, make_candidate, make_cluster, make_fx, make_index_etfs, make_instrument, make_recommend

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
TOP_KEYS = {"as_of", "method", "sigma_before", "over_target", "items", "empty_reason"}
ITEM_KEYS = {"market", "symbol", "name", "currency", "cluster_id", "cluster_name", "parent_id", "parent_name",
             "branch", "score", "grade", "recommend", "price", "quantity", "amount_krw", "cash_used_krw",
             "new_money_krw", "weight", "sigma_after"}
KRW = {"cash_currency": "KRW", "quantity": 1_000_000}


def set_close(inst, value):
    # 픽스처 종가는 난수 경로라 수량 계산을 확인하는 테스트는 마지막 종가를 정해 둔다
    last = PriceDaily.objects.filter(instrument=inst).order_by("-date").first()
    last.close = value
    last.save()


@override_settings(CACHES=LOCMEM)
class CurationApiTests(TestCase):
    def setUp(self):
        cache.clear()
        # 보유: H1(σ 0.10) 100원 × 10,000주 + 원화 100만 원. σ_before 5%로 중립형 목표선(13.3%) 안이다
        self.held = make_instrument("kr", "H1", sigma=0.10, seed=1)
        make_cluster(self.held, "g-1", "반도체 · H1", method="cluster@2", parent_id="gp-1", parent_name="가지 gp-1")
        set_close(self.held, 100)
        self.seed = 10
        # 국내 지수 σ 0.14 × 중립형 배수 1.0 = 목표 14%(예전 고정값과 같다)
        make_index_etfs(("kr",), sigma=0.14)

    def candidate(self, symbol, cluster_id, *, parent="gp-2", rec=60.0, sigma=0.2, market="kr",
                  risk=(20.0, 20.0, 20.0), price=None):
        self.seed += 1
        inst = make_instrument(market, symbol, sigma=sigma, seed=self.seed, s_drawdown=risk[0], s_liquidity=risk[1],
                               s_financial=risk[2])
        make_cluster(inst, cluster_id, f"묶음 {cluster_id}", method="cluster@2", parent_id=parent,
                     parent_name=f"가지 {parent}")
        make_candidate(inst, cluster_id, 1)
        make_recommend(inst, as_of=AS_OF, total=rec, situations="ma_breakout")
        if price:
            set_close(inst, price)
        return inst

    def post(self, holdings, url="/api/portfolio/curation", **extra):
        return self.client.post(url, {"holdings": holdings, **extra}, content_type="application/json")

    def held_rows(self):
        return [{"market": "kr", "symbol": "H1", "quantity": 10_000}, KRW]

    def items(self, holdings=None, **extra):
        r = self.post(holdings or self.held_rows(), **extra)
        assert r.status_code == 200, r.json()
        return r.json()["items"]

    def test_response_shape(self):
        self.candidate("C1", "g-2", price=1000)
        r = self.post(self.held_rows())
        body = r.json()
        assert r.status_code == 200, body
        assert set(body) == TOP_KEYS and len(body["items"]) == 1 and body["over_target"] is False
        it = body["items"][0]
        assert set(it) == ITEM_KEYS
        assert (it["cluster_id"], it["parent_id"], it["branch"]) == ("g-2", "gp-2", "new")
        assert it["recommend"]["total"] == 60.0 and it["recommend"]["situations"] == ["ma_breakout"]
        assert isinstance(it["quantity"], int) and it["amount_krw"] == it["quantity"] * 1000
        assert it["cash_used_krw"] + it["new_money_krw"] == it["amount_krw"]
        assert {"cluster@2", "rec3@1"} <= set(body["method"].split("+"))
        evaluated = self.post(self.held_rows(), url="/api/portfolio/evaluate").json()
        assert body["sigma_before"] == evaluated["sigma_p"]

    def test_sorted_by_recommend_score(self):
        self.candidate("C1", "g-2", parent="gp-2", rec=50.0)
        self.candidate("C2", "g-3", parent="gp-3", rec=80.0)
        self.candidate("C3", "g-4", parent="gp-4", rec=65.0)
        assert [x["symbol"] for x in self.items()] == ["C2", "C3", "C1"]

    def test_new_branch_before_held_branch(self):
        # g-2는 보유한 가지(gp-1)의 다른 하위 군집이라 점수가 높아도 뒤로 간다
        self.candidate("SAME", "g-2", parent="gp-1", rec=90.0)
        self.candidate("OTHER", "g-3", parent="gp-2", rec=60.0)
        assert [(x["symbol"], x["branch"]) for x in self.items()] == [("OTHER", "new"), ("SAME", "held")]

    def test_one_card_per_new_branch(self):
        self.candidate("A", "g-2", parent="gp-2", rec=90.0)
        self.candidate("B", "g-3", parent="gp-2", rec=80.0)
        self.candidate("C", "g-4", parent="gp-3", rec=70.0)
        assert [x["symbol"] for x in self.items()] == ["A", "C"]

    def test_held_cluster_excluded(self):
        self.candidate("C1", "g-1", parent="gp-1")
        self.candidate("C2", "g-2")
        assert [x["symbol"] for x in self.items()] == ["C2"]

    def test_rec_risk_cap_by_profile(self):
        self.candidate("C1", "g-2", risk=(80.0, 40.0, 70.0))
        assert self.items(risk_profile="stable") == []
        assert [x["symbol"] for x in self.items(risk_profile="neutral")] == ["C1"]

    def test_quantity_respects_card_cap_and_cash_first(self):
        self.candidate("C1", "g-2", sigma=0.05, price=1000)
        it = self.items()[0]
        # 합계 200만 원 × 15% = 30만 원 < 현금 100만 원이라 새 돈이 없다
        assert it["weight"] <= 0.15 + 1e-9 and it["quantity"] == 300 and it["new_money_krw"] == 0

    def test_cash_only_portfolio_gets_cards(self):
        # 현금만 있으면 시장 몫이 반반이라 미국 지수(SPY)와 환율도 읽는다
        make_fx()
        make_index_etfs(("us",), sigma=0.14)
        self.candidate("C1", "g-2", price=1000)
        r = self.post([KRW])
        body = r.json()
        assert r.status_code == 200, body
        assert body["sigma_before"] == 0 and [x["symbol"] for x in body["items"]] == ["C1"]
        assert body["items"][0]["new_money_krw"] == 0

    def test_expensive_candidate_falls_back_within_branch(self):
        self.candidate("BIG", "g-2", parent="gp-2", rec=90.0, price=100_000_000)
        self.candidate("SMALL", "g-3", parent="gp-2", rec=80.0)
        assert [x["symbol"] for x in self.items()] == ["SMALL"]

    def test_over_target_only_lowering(self):
        hot = make_instrument("kr", "HOT", sigma=0.9, seed=5)
        make_cluster(hot, "g-9", "묶음 g-9", method="cluster@2", parent_id="gp-9", parent_name="가지 gp-9")
        self.candidate("LOW", "g-2", sigma=0.1)
        r = self.post([{"market": "kr", "symbol": "HOT", "quantity": 1000}])
        body = r.json()
        assert r.status_code == 200, body
        assert body["over_target"] is True and body["items"]
        assert all(x["sigma_after"] <= body["sigma_before"] - 0.001 for x in body["items"])

    def test_over_target_with_cash_gives_none_found(self):
        # 설계 4.5: cash_first 사유는 없어졌다. 남은 현금은 조정안의 비율 맞추기가 다룬다
        hot = make_instrument("kr", "HOT", sigma=0.9, seed=5)
        make_cluster(hot, "g-9", "묶음 g-9", parent_id="gp-9", parent_name="가지 gp-9")
        body = self.post([{"market": "kr", "symbol": "HOT", "quantity": 10_000}, KRW]).json()
        assert body["over_target"] is True and body["items"] == [] and body["empty_reason"] == "none_found"

    def test_no_cards_reason(self):
        body = self.post(self.held_rows()).json()
        assert body["items"] == [] and body["empty_reason"] == "none_found"

    def test_reason_null_with_cards(self):
        self.candidate("C1", "g-2")
        assert self.post(self.held_rows()).json()["empty_reason"] is None

    def test_candidate_without_price_is_skipped(self):
        gone = self.candidate("C1", "g-2", rec=90.0)
        self.candidate("C2", "g-3", parent="gp-3")
        PriceDaily.objects.filter(instrument=gone).delete()
        assert [x["symbol"] for x in self.items()] == ["C2"]

    def test_missing_fx_drops_only_us_candidates(self):
        # 국내만 보유했으면 환율이 없어도 평가는 된다. 미국 후보 때문에 요청 전체가 503이 되면 안 된다
        self.candidate("UC", "g-2", parent="gp-2", rec=90.0, market="us")
        self.candidate("C3", "g-3", parent="gp-3", rec=60.0)
        FxDaily.objects.all().delete()
        assert [x["symbol"] for x in self.items()] == ["C3"]

    def test_tries_are_capped(self):
        # 카드가 하나도 안 되는 포트폴리오에서 후보 전부의 수익률을 읽으면 실제 데이터로 31초가 걸렸다(최종 리뷰)
        for k in range(12):
            self.candidate(f"X{k:02d}", f"g-{k + 2}", parent=f"gp-{k + 2}", price=100_000_000)
        with patch.object(views, "MAX_TRIES", 10),                 patch.object(views, "_load_candidates", wraps=views._load_candidates) as load:
            assert self.items() == []
        assert sum(len(c.args[0]) for c in load.call_args_list) == 10

    def test_chunks_skip_candidates_of_the_other_pass(self):
        # 1회차에 건너뛸 보유 가지 후보까지 묶음에 넣으면 시도 100번이 수백 위치에 흩어져 묶음 읽기가 70번을 넘었다(4단계 최종 리뷰)
        for k in range(8):
            self.candidate(f"N{k}", f"g-{k + 2}", parent=f"gp-{k + 2}", rec=90.0 - 2 * k, price=100_000_000)
            self.candidate(f"B{k}", f"g-{k + 20}", parent="gp-1", rec=89.0 - 2 * k)
        with patch.object(views, "MAX_TRIES", 4), patch.object(views, "CHUNK", 2), \
                patch.object(views, "_load_candidates", wraps=views._load_candidates) as load:
            assert self.items() == []
        assert [[r["symbol"] for r in c.args[0]] for c in load.call_args_list] == [["N0", "N1"], ["N2", "N3"]]

    def test_dropped_row_keeps_positions_of_the_same_side(self):
        # 같은 쪽 묶음은 위치가 떨어져 있다(0, 2). 시세 없는 앞 후보가 빠져도 뒤 후보의 시세가 제 위치에 붙어야 한다
        gone = self.candidate("N0", "g-2", parent="gp-2", rec=90.0)
        self.candidate("B0", "g-20", parent="gp-1", rec=89.0)
        self.candidate("N1", "g-3", parent="gp-3", rec=88.0, price=1000)
        PriceDaily.objects.filter(instrument=gone).delete()
        items = self.items()
        # N1은 1회차, B0는 보유 가지라 2회차 카드다
        assert [(x["symbol"], x["price"]) for x in items][0] == ("N1", 1000) and "N0" not in {x["symbol"] for x in items}

    def test_empty_cluster_table(self):
        make_instrument("kr", "C1", seed=5)
        r = self.post(self.held_rows())
        assert r.status_code == 200 and r.json()["items"] == []

    def test_same_request_same_items(self):
        for k in range(2, 5):
            self.candidate(f"C{k}", f"g-{k}", parent=f"gp-{k}", rec=60.0)
        assert self.items() == self.items()

    def test_errors_like_evaluate(self):
        r = self.post([])
        assert r.status_code == 400 and "holdings" in r.json()["fields"]
        r = self.post([{"market": "kr", "symbol": "NONE", "quantity": 1}])
        assert r.status_code == 400 and "symbol" in r.json()["fields"]["holdings"][0]
        make_instrument("us", "NOFC", forecast=False, seed=7)
        r = self.post([{"market": "us", "symbol": "NOFC", "quantity": 1}])
        assert r.status_code == 503


@override_settings(CACHES=LOCMEM)
class CurationThrottleTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_curation_has_own_lower_limit(self):
        # 후보마다 수익률을 읽고 탐색해 evaluate보다 무겁다. evaluate(분당 300회)와 같은 한도로 열어 두면 IP 하나가 서버를 붙잡는다
        post = lambda url: self.client.post(url, {"holdings": []}, content_type="application/json").status_code
        codes = [post("/api/portfolio/curation") for _ in range(11)]
        assert 429 not in codes[:10] and codes[10] == 429
        assert post("/api/portfolio/evaluate") != 429
