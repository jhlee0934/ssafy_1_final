from django.core.cache import cache
from django.test import TestCase, override_settings

from risk.tests.fixtures import make_fx, make_instrument

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
TOP_KEYS = {"as_of", "method", "steps", "unresolved", "remaining", "before", "after", "assets"}
ROW_KEYS = {"market", "symbol", "name", "currency", "weight_before", "weight_after", "quantity_before",
            "quantity_after", "diff_krw"}
CASH_KEYS = {"cash_currency", "currency", "weight_before", "weight_after", "quantity_before", "quantity_after",
             "diff_krw"}


def stock(market, symbol, quantity=10_000):
    # 픽스처 종가가 100원 안팎이라 1만 주면 원화 현금 100만 원과 비슷한 금액이 된다
    return {"market": market, "symbol": symbol, "quantity": quantity}


KRW = {"cash_currency": "KRW", "quantity": 1_000_000}


@override_settings(CACHES=LOCMEM)
class ProposalApiTests(TestCase):
    def setUp(self):
        cache.clear()

    def post(self, body):
        return self.client.post("/api/portfolio/proposal", body, content_type="application/json")

    def test_response_shape(self):
        make_instrument("kr", "005930", sigma=0.6, seed=1)
        r = self.post({"holdings": [stock("kr", "005930"), KRW], "risk_profile": "stable"})
        body = r.json()
        assert r.status_code == 200, body
        assert set(body) == TOP_KEYS
        assert set(body["before"]) == {"sigma_p", "monthly_loss_krw", "max_risk_share"}
        assert set(body["assets"][0]) == ROW_KEYS and set(body["assets"][1]) == CASH_KEYS
        assert body["steps"][0] == "rebalance" and body["after"]["sigma_p"] <= 0.08 + 1e-9
        assert isinstance(body["assets"][0]["quantity_after"], int)
        # 요청 수량은 float로 들어오지만 정수면 제안 수량과 같은 모양(int)으로 낸다
        assert isinstance(body["assets"][0]["quantity_before"], int)
        assert body["assets"][0]["quantity_after"] < 10_000 < body["assets"][1]["quantity_after"] // 100

    def test_quantity_before_keeps_request_precision(self):
        make_fx()
        make_instrument("us", "AAPL", sigma=0.6, seed=1)
        body = self.post({"holdings": [stock("us", "AAPL", 0.1234567), KRW], "risk_profile": "stable"}).json()
        assert body["assets"][0]["quantity_before"] == 0.1234567

    def test_within_limits_returns_unchanged(self):
        make_instrument("kr", "005930", sigma=0.05, seed=1)
        body = self.post({"holdings": [stock("kr", "005930"), KRW], "risk_profile": "aggressive"}).json()
        assert body["steps"] == [] and body["after"] == body["before"]
        assert [a["quantity_after"] for a in body["assets"]] == [a["quantity_before"] for a in body["assets"]]
        assert all(a["diff_krw"] == 0 for a in body["assets"])

    def test_new_cash_row_appended(self):
        make_instrument("kr", "005930", sigma=0.6, seed=1)
        body = self.post({"holdings": [stock("kr", "005930")], "risk_profile": "stable"}).json()
        cash = body["assets"][-1]
        assert len(body["assets"]) == 2 and cash["cash_currency"] == "KRW" and cash["quantity_before"] == 0
        assert cash["weight_before"] == 0.0 and cash["quantity_after"] > 0
        assert body["method"].endswith("sector_fallback")

    def test_diff_krw_sums_to_zero(self):
        make_instrument("kr", "005930", sigma=0.6, seed=1)
        make_instrument("kr", "000660", sigma=0.4, seed=2, sector="통신")
        body = self.post({"holdings": [stock("kr", "005930"), stock("kr", "000660"), KRW],
                          "risk_profile": "stable"}).json()
        # 원 단위 반올림만큼만 어긋난다
        assert abs(sum(a["diff_krw"] for a in body["assets"])) <= len(body["assets"])

    def test_concentration_runs_in_api(self):
        # 보유 3행이라 자산 한도는 보지 않고(요청 행 수 기준) 묶음 한도만 본다
        make_instrument("kr", "005930", sigma=0.3, seed=1)
        make_instrument("kr", "000660", sigma=0.05, seed=2, sector="통신")
        body = self.post({"holdings": [stock("kr", "005930"), stock("kr", "000660"),
                                       {"cash_currency": "KRW", "quantity": 20_000_000}],
                          "risk_profile": "aggressive"}).json()
        assert body["steps"] == ["concentration"], body
        assert body["after"]["max_risk_share"] < body["before"]["max_risk_share"]
        assert not any(r["type"] == "asset_over_limit" for r in body["remaining"])
        assert body["unresolved"] == bool(body["remaining"])

    def test_new_cash_row_counts_toward_five(self):
        # 명세서 3.6: 새 원화 현금 행이 생겨 응답이 5행이면, 그 행으로 evaluate를 부를 때처럼 자산 한도도 본다
        make_instrument("kr", "HOT", sigma=0.9, sector="가", seed=1)
        for k, sector in enumerate(("나", "다", "라")):
            make_instrument("kr", f"S{k}", sigma=0.2, sector=sector, seed=k + 2)
        rows = [stock("kr", "HOT"), *(stock("kr", f"S{k}") for k in range(3))]
        body = self.post({"holdings": rows, "risk_profile": "stable"}).json()
        assert len(body["assets"]) == 5
        after = [{**({"cash_currency": a["cash_currency"]} if "cash_currency" in a
                     else {"market": a["market"], "symbol": a["symbol"]}), "quantity": a["quantity_after"]}
                 for a in body["assets"] if a["quantity_after"] > 0]
        ev = self.client.post("/api/portfolio/evaluate", {"holdings": after, "risk_profile": "stable"},
                              content_type="application/json").json()
        missing = [w for w in ev["warnings"] if w["type"] == "asset_over_limit" and w not in body["remaining"]]
        assert ev["warnings"] and missing == []

    def test_single_risky_group_has_no_recipient(self):
        # 원화 현금 행이 없으면 붙인 계산용 현금 칸은 asset-cash 묶음이고 받는 쪽이 아니라, 2단계가 돌 곳이 없다
        make_instrument("kr", "005930", sigma=0.05, seed=1)
        body = self.post({"holdings": [stock("kr", "005930")], "risk_profile": "aggressive"}).json()
        assert body["steps"] == [] and body["unresolved"] is True
        assert [r["type"] for r in body["remaining"]] == ["cluster_over_limit"]
        assert len(body["assets"]) == 1

    def test_errors_match_evaluate(self):
        assert self.post({"holdings": [{"quantity": 1}]}).status_code == 400
        make_instrument("kr", "005930", forecast=False)
        assert self.post({"holdings": [stock("kr", "005930")]}).status_code == 503
