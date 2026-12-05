from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings

from risk.groups import _cluster_key, curation_candidates, group_assets
from risk.tests.fixtures import AS_OF, make_candidate, make_cluster, make_instrument

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CASH = {"cash_currency": "KRW", "asset_class": "cash", "is_etf": False, "sector": None}


def asset(i):
    return {"market": i.market, "instrument_id": i.id, "is_etf": i.is_etf, "sector": i.sector,
            "asset_class": i.asset_class}


@override_settings(CACHES=LOCMEM)
class GroupAssetsTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_cluster_member_and_fallbacks(self):
        a = make_instrument("kr", "005930", seed=1)
        b = make_instrument("kr", "000660", seed=2)
        etf = make_instrument("kr", "114260", is_etf=True, asset_class="bond", sector=None, seed=3)
        make_cluster(a, 7, "반도체 · 삼성전자")
        g = group_assets([asset(a), asset(b), asset(etf), CASH])
        assert g.ids == ["kr-7", "kr-sector-반도체", "asset-bond", "asset-cash"]
        assert g.names["kr-7"] == "반도체 · 삼성전자" and g.names["kr-sector-반도체"] == "반도체"
        assert g.names["asset-bond"] is None
        assert g.methods == ["cluster@1", "sector_fallback"]

    def test_empty_table_is_all_fallback(self):
        a = make_instrument("kr", "005930")
        g = group_assets([asset(a)])
        assert g.ids == ["kr-sector-반도체"] and g.methods == ["sector_fallback"]

    def test_all_clustered_has_no_fallback_tag(self):
        a = make_instrument("kr", "005930")
        make_cluster(a, 7)
        assert group_assets([asset(a)]).methods == ["cluster@1"]

    def test_uses_latest_as_of_only(self):
        a = make_instrument("kr", "005930", seed=1)
        b = make_instrument("kr", "000660", seed=2)
        make_cluster(a, 3, as_of=AS_OF - timedelta(days=30))
        make_cluster(b, 3, as_of=AS_OF - timedelta(days=30))
        make_cluster(a, 7, as_of=AS_OF)
        assert group_assets([asset(a), asset(b)]).ids == ["kr-7", "kr-sector-반도체"]

    def test_market_without_clusters_falls_back(self):
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "AAPL", sector="IT", seed=2)
        make_cluster(a, 7)
        assert group_assets([asset(a), asset(u)]).ids == ["kr-7", "us-sector-IT"]

    def test_null_cluster_name_passes_through(self):
        a = make_instrument("kr", "005930")
        make_cluster(a, 7, None)
        assert group_assets([asset(a)]).names == {"kr-7": None}

    def test_same_number_in_two_markets_stays_apart(self):
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "AAPL", seed=2)
        make_cluster(a, 7, "국내 7")
        make_cluster(u, 7, "미국 7")
        g = group_assets([asset(a), asset(u)])
        assert g.ids == ["kr-7", "us-7"] and g.names == {"kr-7": "국내 7", "us-7": "미국 7"}

    def test_joint_cluster_groups_two_markets(self):
        # 설계(합동 군집) 5.5: 국내·미국이 같은 g- 군집이면 시장 접두어 없이 한 묶음이 된다
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "MU", seed=2)
        make_cluster(a, "g-3", "반도체 · 삼성전자", method="cluster@2", role="hub", parent_id="gp-1", parent_name="상위")
        make_cluster(u, "g-3", "반도체 · 삼성전자", method="cluster@2", role="weak", parent_id="gp-1", parent_name="상위")
        g = group_assets([asset(a), asset(u), CASH])
        assert g.ids == ["g-3", "g-3", "asset-cash"] and g.roles == ["hub", "weak", None]
        assert g.hubs == {"g-3": {"market": "kr", "symbol": "005930", "name": "종목005930"}, "asset-cash": None}
        assert g.parents == {"g-3": ("gp-1", "상위"), "asset-cash": (None, None)}

    def test_joint_cluster_uses_as_of_common_to_both_markets(self):
        # 한 시장 적재만 성공하면 두 시장 최신 as_of가 어긋나, 번호가 같은 다른 실행의 g- 군집이 한 묶음이 된다
        old = AS_OF - timedelta(days=30)
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "MU", seed=2)
        make_cluster(a, "g-3", "옛 반도체", as_of=old, method="cluster@2")
        make_cluster(u, "g-3", "옛 반도체", as_of=old, method="cluster@2")
        make_cluster(a, "g-3", "새 은행", as_of=AS_OF, method="cluster@2")
        g = group_assets([asset(u), asset(a)])
        assert g.ids == ["g-3", "g-3"] and g.names == {"g-3": "옛 반도체"}

    def test_hub_found_outside_holdings(self):
        # 중심 종목을 갖고 있지 않아도 군집의 중심 종목을 보여 준다
        a = make_instrument("kr", "000660", seed=1)
        h = make_instrument("kr", "005930", seed=2)
        make_cluster(a, "g-3", method="cluster@2", role="core", parent_id="gp-1")
        make_cluster(h, "g-3", method="cluster@2", role="hub", parent_id="gp-1")
        assert group_assets([asset(a)]).hubs["g-3"]["symbol"] == "005930"


    def test_cluster_key_keeps_joint_id(self):
        assert _cluster_key("us", "g-3") == "g-3" and _cluster_key("kr", "7") == "kr-7"


@override_settings(CACHES=LOCMEM)
class CurationCandidateTests(TestCase):
    def setUp(self):
        cache.clear()

    def joint(self, symbol, cluster_id, name, *, market="kr", rank=1, forecast=True, as_of=AS_OF, seed=0, parent=None):
        inst = make_instrument(market, symbol, forecast=forecast, seed=seed)
        make_cluster(inst, cluster_id, name, method="cluster@2", as_of=as_of, parent_id=parent,
                     parent_name=f"가지 {parent}" if parent else None)
        make_candidate(inst, cluster_id, rank, as_of=as_of)
        return inst

    def test_returns_unheld_cluster_candidates(self):
        self.joint("A", "g-1", "반도체 · A")
        self.joint("B", "g-1", "반도체 · A", rank=2)
        self.joint("C", "g-2", "통신 · C")
        found = curation_candidates({"g-1"}, set())
        assert [(c.market, c.symbol, c.cluster_id) for c in found] == [("kr", "C", "g-2")]
        assert found[0].cluster_name == "통신 · C" and found[0].method == "cluster@2"

    def test_carries_parent_and_branch(self):
        c = self.joint("C", "g-2", "통신 · C", parent="gp-4")
        self.joint("D", "g-3", "유틸 · D")
        found = {x.symbol: x for x in curation_candidates(set(), set())}
        assert (found["C"].parent_id, found["C"].parent_name, found["C"].branch) == ("gp-4", "가지 gp-4", "gp-4")
        assert found["C"].instrument_id == c.id
        # 상위 군집이 없으면(cluster@1) 하위 군집이 곧 가지다
        assert found["D"].parent_id is None and found["D"].branch == "g-3"

    def test_uses_cluster_as_of(self):
        self.joint("C", "g-2", "통신 · C")
        old = make_instrument("kr", "D", seed=4)
        make_cluster(old, "g-3", "옛 군집", method="cluster@2", as_of=AS_OF - timedelta(days=28))
        make_candidate(old, "g-3", 1, as_of=AS_OF - timedelta(days=28))
        assert [c.symbol for c in curation_candidates(set(), set())] == ["C"]

    def test_excludes_held_assets(self):
        self.joint("C", "g-2", "통신 · C")
        self.joint("D", "g-2", "통신 · C", rank=2)
        assert [c.symbol for c in curation_candidates(set(), {("kr", "C")})] == ["D"]

    def test_skips_markets_without_forecast(self):
        self.joint("C", "g-2", "통신 · C")
        self.joint("AAPL", "g-2", "통신 · C", market="us", rank=2, forecast=False)
        assert [c.symbol for c in curation_candidates(set(), set())] == ["C"]

    def test_empty_table(self):
        make_instrument("kr", "C")
        assert curation_candidates(set(), set()) == []
