from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import ClusterMeta
from market.tree import cluster_tree
from pathlib import Path
import csv

from django.conf import settings
from django.test import SimpleTestCase

from risk.groups import curation_candidates, fallback_group, group_assets
from risk.profiles import BROAD_INDEX
from risk.tests.fixtures import AS_OF, make_candidate, make_cluster, make_instrument, make_style

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CASH = {"cash_currency": "KRW", "asset_class": "cash", "is_etf": False, "sector": None}


def asset(i):
    return {"market": i.market, "symbol": i.symbol, "instrument_id": i.id, "name": i.name, "is_etf": i.is_etf, "sector": i.sector,
            "asset_class": i.asset_class}


def etf(market, symbol):
    return {"market": market, "symbol": symbol, "is_etf": True, "asset_class": "equity", "sector": None}


class BroadIndexTests(SimpleTestCase):
    def test_broad_index_etf_gets_index_group(self):
        assert fallback_group(etf("kr", "069500")) == ("asset-index", None)
        assert fallback_group(etf("us", "SPY")) == ("asset-index", None)
        # 레버리지·인버스는 시장 전체를 담아도 한도를 그대로 본다(계획 정한 것 2)
        assert fallback_group(etf("kr", "122630")) == ("asset-equity", None)
        assert fallback_group(etf("us", "TQQQ")) == ("asset-equity", None)

    def test_broad_index_matches_category_csv(self):
        path = Path(settings.BASE_DIR).parent / "pipelines" / "collect" / "etf_category.csv"
        if not path.exists():
            self.skipTest("분류표가 없는 환경(운영 컨테이너)")
        with path.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        expected = {(r["market"], r["symbol"]) for r in rows if r["broad"] == "true" and r["leveraged"] == "false"}
        assert BROAD_INDEX == expected


@override_settings(CACHES=LOCMEM)
class GroupAssetsTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_cluster_member_and_fallbacks(self):
        a = make_instrument("kr", "005930", seed=1)
        b = make_instrument("kr", "000660", seed=2)
        etf = make_instrument("kr", "114260", is_etf=True, asset_class="bond", sector=None, seed=3)
        make_cluster(a, "g-7", "반도체 · 삼성전자")
        g = group_assets([asset(a), asset(b), asset(etf), CASH])
        assert g.ids == ["g-7", "kr-sector-반도체", "asset-bond", "asset-cash"]
        assert g.names["g-7"] == "반도체 · 삼성전자" and g.names["kr-sector-반도체"] == "반도체"
        assert g.names["asset-bond"] is None
        assert g.methods == ["cluster@2", "sector_fallback"]

    def test_empty_table_is_all_fallback(self):
        a = make_instrument("kr", "005930")
        g = group_assets([asset(a)])
        assert g.ids == ["kr-sector-반도체"] and g.methods == ["sector_fallback"]

    def test_all_clustered_has_no_fallback_tag(self):
        a = make_instrument("kr", "005930")
        make_cluster(a, "g-7")
        assert group_assets([asset(a)]).methods == ["cluster@2"]

    def test_uses_latest_as_of_only(self):
        a = make_instrument("kr", "005930", seed=1)
        b = make_instrument("kr", "000660", seed=2)
        make_cluster(a, "g-3", as_of=AS_OF - timedelta(days=30))
        make_cluster(b, "g-3", as_of=AS_OF - timedelta(days=30))
        make_cluster(a, "g-7", as_of=AS_OF)
        assert group_assets([asset(a), asset(b)]).ids == ["g-7", "kr-sector-반도체"]

    def test_market_without_clusters_falls_back(self):
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "AAPL", sector="IT", seed=2)
        make_cluster(a, "g-7")
        assert group_assets([asset(a), asset(u)]).ids == ["g-7", "us-sector-IT"]

    def test_null_cluster_name_passes_through(self):
        a = make_instrument("kr", "005930")
        make_cluster(a, "g-7", None)
        assert group_assets([asset(a)]).names == {"g-7": None}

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
        make_cluster(a, "g-3", "새 은행", as_of=AS_OF, method="cluster@2", anchor=False)
        g = group_assets([asset(u), asset(a)])
        assert g.ids == ["g-3", "g-3"] and g.names == {"g-3": "옛 반도체"}

    def test_hub_found_outside_holdings(self):
        # 중심 종목을 갖고 있지 않아도 군집의 중심 종목을 보여 준다
        a = make_instrument("kr", "000660", seed=1)
        h = make_instrument("kr", "005930", seed=2)
        make_cluster(a, "g-3", method="cluster@2", role="core", parent_id="gp-1")
        make_cluster(h, "g-3", method="cluster@2", role="hub", parent_id="gp-1")
        assert group_assets([asset(a)]).hubs["g-3"]["symbol"] == "005930"

    def test_no_common_cluster_date_uses_fallback(self):
        # 명세서 3.5의 6번: 두 시장 군집 기준일이 하나도 겹치지 않으면 군집을 쓰지 않는다
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "MU", sector="IT", seed=2)
        make_cluster(a, "g-3", as_of=AS_OF, anchor=False)
        make_cluster(u, "g-3", as_of=AS_OF - timedelta(days=28), anchor=False)
        g = group_assets([asset(a), asset(u)])
        assert g.ids == ["kr-sector-반도체", "us-sector-IT"] and g.methods == ["sector_fallback"]

    def test_stock_without_sector_gets_own_group(self):
        # 업종 없는 주식끼리 한 묶음으로 합치면 상관없는 종목이 집중 위험으로 잡힌다
        x = make_instrument("us", "XX", sector=None, seed=1)
        y = make_instrument("us", "YY", sector=None, seed=2)
        g = group_assets([asset(x), asset(y)])
        assert g.ids == ["us-solo-XX", "us-solo-YY"]
        assert g.names == {"us-solo-XX": "종목XX", "us-solo-YY": "종목YY"}

    def test_tree_and_groups_share_as_of(self):
        # 트리와 evaluate가 같은 캐시된 기준일을 읽어야 같은 g- 번호가 같은 군집을 가리킨다
        a = make_instrument("kr", "005930", seed=1)
        u = make_instrument("us", "MU", seed=2)
        new = AS_OF + timedelta(days=28)

        def load(d, name):
            make_cluster(a, "g-3", name, as_of=d)
            make_cluster(u, "g-3", name, as_of=d)
            ClusterMeta.objects.create(as_of=d, node_id="gp-1", kind="parent", name=name, size_kr=1, size_us=1)

        def seen():
            return cluster_tree()["as_of"], group_assets([asset(a)]).names["g-3"]

        load(AS_OF, "옛")
        assert seen() == (AS_OF.isoformat(), "옛")
        load(new, "새")
        assert seen() == (AS_OF.isoformat(), "옛")
        cache.clear()
        assert seen() == (new.isoformat(), "새")



@override_settings(CACHES=LOCMEM)
class CurationCandidateTests(TestCase):
    def setUp(self):
        cache.clear()

    def joint(self, symbol, cluster_id, name, *, market="kr", rank=1, forecast=True, as_of=AS_OF, seed=0, parent=None,
              cap=1e12):
        inst = make_instrument(market, symbol, forecast=forecast, seed=seed)
        make_cluster(inst, cluster_id, name, method="cluster@2", as_of=as_of, parent_id=parent,
                     parent_name=f"가지 {parent}" if parent else None, cap_krw=cap)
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
        # 상위 군집이 없으면 하위 군집이 곧 가지다(조정안의 보유 가지와 같은 규칙)
        assert found["D"].parent_id is None and found["D"].branch == "g-3"

    def test_uses_cluster_as_of(self):
        self.joint("C", "g-2", "통신 · C")
        old = make_instrument("kr", "D", seed=4)
        make_cluster(old, "g-3", "옛 군집", method="cluster@2", as_of=AS_OF - timedelta(days=28))
        make_candidate(old, "g-3", 1, as_of=AS_OF - timedelta(days=28))
        assert [c.symbol for c in curation_candidates(set(), set())] == ["C"]

    def test_held_assets_stay_marked(self):
        # 대표를 정할 때 보유 종목도 넣고 본다(설계 2026-12-15 4.1)
        self.joint("C", "g-2", "통신 · C")
        self.joint("D", "g-2", "통신 · C", rank=2)
        assert [(c.symbol, c.held) for c in curation_candidates(set(), {("kr", "C")})] == [("C", True), ("D", False)]

    def test_candidates_carry_style_cap_and_held(self):
        self.joint("A", "g-1", "반도체 · A", parent="gp-1", cap=5e11)
        make_style("gp-1", "gs-2", "경기 방어")
        a = curation_candidates(set(), {("kr", "A")})[0]
        assert (a.style_id, a.branch, a.branch_name, a.cap_krw, a.held) == ("gs-2", "gs-2", "경기 방어", 5e11, True)

    def test_candidates_without_style_fall_back_to_parent(self):
        self.joint("A", "g-1", "반도체 · A", parent="gp-1")
        a = curation_candidates(set(), set())[0]
        assert a.style_id is None and a.branch == "gp-1" and a.branch_name == "가지 gp-1"

    def test_held_asset_stays_when_its_cluster_is_excluded(self):
        self.joint("A", "g-1", "반도체 · A")
        self.joint("B", "g-1", "반도체 · A", rank=2)
        assert [c.symbol for c in curation_candidates({"g-1"}, {("kr", "A")})] == ["A"]

    def test_held_asset_outside_candidate_table_is_added(self):
        # 카드로 산 대표가 다음 군집에서 약한 소속이 되면 후보 표에서 빠진다. 그래도 대표 판정에는 남아야 한다
        a = make_instrument("kr", "A", seed=1)
        make_cluster(a, "g-1", "반도체 · B", role="weak", parent_id="gp-1", cap_krw=9e12)
        self.joint("B", "g-1", "반도체 · B", parent="gp-1", seed=2)
        make_style("gp-1", "gs-2", "경기 방어")
        found = {c.symbol: c for c in curation_candidates(set(), {("kr", "A")})}
        assert (found["A"].held, found["A"].branch, found["A"].cap_krw, found["A"].instrument_id) == \
            (True, "gs-2", 9e12, a.id)
        assert not found["B"].held
        # 가지지 않은 약한 소속은 여전히 후보가 아니다
        assert [c.symbol for c in curation_candidates(set(), set())] == ["B"]

    def test_skips_markets_without_forecast(self):
        self.joint("C", "g-2", "통신 · C")
        self.joint("AAPL", "g-2", "통신 · C", market="us", rank=2, forecast=False)
        assert [c.symbol for c in curation_candidates(set(), set())] == ["C"]

    def test_empty_table(self):
        make_instrument("kr", "C")
        assert curation_candidates(set(), set()) == []
