"""GET /api/clusters/tree: 상위 군집 → 하위 군집 → 종목, 군집에 못 든 종목은 업종 가지(설계 합동 군집 5.5·5.6)."""
from datetime import date

from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import Cluster, ClusterMeta, Instrument

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
AS_OF = date(2026, 12, 4)


def inst(market, symbol, name):
    return Instrument.objects.create(market=market, symbol=symbol, name=name, currency="KRW" if market == "kr" else "USD")


def node(node_id, kind, *, parent=None, name="이름", hub=None, size=(1, 0), top="", cohesion=None):
    ClusterMeta.objects.create(as_of=AS_OF, node_id=node_id, kind=kind, parent_id=parent, name=name, hub=hub,
                               cohesion=cohesion, size_kr=size[0], size_us=size[1], top=top)


@override_settings(CACHES=LOCMEM)
class ClusterTreeTests(TestCase):
    URL = "/api/clusters/tree"

    def setUp(self):
        cache.clear()
        s = inst("kr", "005930", "삼성전자")
        m = inst("us", "MU", "Micron")
        inst("kr", "035420", "NAVER")
        Cluster.objects.create(instrument=s, as_of=AS_OF, cluster_id="g-3", method="cluster@2", role="hub", parent_id="gp-1")
        Cluster.objects.create(instrument=m, as_of=AS_OF, cluster_id="g-3", method="cluster@2", role="core", parent_id="gp-1")
        node("gp-1", "parent", name="반도체 · 삼성전자", hub="kr:005930", size=(13, 30), top="kr:005930,kr:035420")
        node("g-3", "industry", parent="gp-1", name="반도체 · 삼성전자", hub="kr:005930", size=(12, 28),
             top="us:MU,kr:005930", cohesion=0.31)
        node("g-5", "theme", parent="gp-1", name="인터넷 · NAVER", hub="kr:035420", size=(1, 2), top="kr:035420")
        node("kr-sector-금융", "sector", name="금융", size=(30, 0), top="kr:035420")

    def tree(self):
        r = self.client.get(self.URL)
        assert r.status_code == 200, r.content
        return r.json()

    def test_tree_nests_children_under_parents(self):
        t = self.tree()
        assert (t["as_of"], t["method"]) == ("2026-12-04", "cluster@2")
        [p] = t["parents"]
        assert (p["id"], p["size"], p["hub"]) == ("gp-1", 43, {"market": "kr", "symbol": "005930", "name": "삼성전자"})
        assert [c["id"] for c in p["children"]] == ["g-3", "g-5"]
        c = p["children"][0]
        assert (c["size"], c["kind"], c["cohesion"], c["markets"]) == (40, "industry", 0.31, {"kr": 12, "us": 28})
        assert t["fallback"] == [{"id": "kr-sector-금융", "market": "kr", "sector": "금융", "size": 30,
                                  "top": [{"market": "kr", "symbol": "035420", "name": "NAVER"}]}]

    def test_tree_members_follow_top_order(self):
        c = self.tree()["parents"][0]["children"][0]
        assert c["members"] == [{"market": "us", "symbol": "MU", "name": "Micron", "role": "core"},
                                {"market": "kr", "symbol": "005930", "name": "삼성전자", "role": "hub"}]

    def test_tree_uses_as_of_common_to_both_markets(self):
        # 국내 적재만 성공한 날: 새 as_of 트리 노드는 생겼지만 미국 군집 행은 옛 as_of뿐이다. evaluate와 같은 날을 읽어야 한다
        new = date(2027, 1, 1)
        ClusterMeta.objects.create(as_of=new, node_id="gp-1", kind="parent", name="새 은행", size_kr=1, size_us=0,
                                   top="kr:005930")
        Cluster.objects.create(instrument=Instrument.objects.get(symbol="005930"), as_of=new, cluster_id="g-1",
                               method="cluster@2", role="hub", parent_id="gp-1")
        assert self.tree()["as_of"] == "2026-12-04"

    def test_tree_503_without_meta(self):
        ClusterMeta.objects.all().delete()
        r = self.client.get(self.URL)
        assert r.status_code == 503 and r.json() == {"detail": "배치 결과가 아직 없습니다."}

    def test_tree_is_public(self):
        # 로그인하지 않은 클라이언트로 부른다(setUp에서 로그인하지 않는다)
        assert self.client.get(self.URL).status_code == 200
