"""GET /api/clusters/tree: 상위 군집 → 하위 군집 → 종목, 군집에 못 든 종목은 업종 가지(설계 합동 군집 5.5·5.6)."""
from datetime import date

from django.core.cache import cache
from django.test import TestCase, override_settings

from market.models import Cluster, ClusterMeta, FxDaily, Instrument, PriceDaily, RiskScore, VolForecast

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
AS_OF = date(2026, 12, 4)


def inst(market, symbol, name):
    return Instrument.objects.create(market=market, symbol=symbol, name=name, currency="KRW" if market == "kr" else "USD")


def node(node_id, kind, *, parent=None, name="이름", hub=None, size=(1, 0), top="", cohesion=None, links=None, near=None):
    ClusterMeta.objects.create(as_of=AS_OF, node_id=node_id, kind=kind, parent_id=parent, name=name, hub=hub,
                               cohesion=cohesion, size_kr=size[0], size_us=size[1], top=top, links=links, near=near)


@override_settings(CACHES=LOCMEM)
class ClusterTreeTests(TestCase):
    URL = "/api/clusters/tree"

    def setUp(self):
        cache.clear()
        s = inst("kr", "005930", "삼성전자")
        m = inst("us", "MU", "Micron")
        inst("kr", "035420", "NAVER")
        Cluster.objects.create(instrument=s, as_of=AS_OF, cluster_id="g-3", method="cluster@2", role="hub", parent_id="gp-1",
                               fit=0.42, cap_krw=4.2e14)
        Cluster.objects.create(instrument=m, as_of=AS_OF, cluster_id="g-3", method="cluster@2", role="core", parent_id="gp-1")
        h = inst("kr", "000660", "SK하이닉스")
        e = inst("us", "SOXX", "iShares Semiconductor ETF")
        Cluster.objects.create(instrument=h, as_of=AS_OF, cluster_id="g-3", method="cluster@2", role="weak", parent_id="gp-1")
        Cluster.objects.create(instrument=e, as_of=AS_OF, cluster_id="g-3", method="cluster@2", role="etf", parent_id="gp-1")
        # 점수는 시장마다 최신 as_of가 다르다(국내 12-04, 미국 12-03). MU의 옛 점수는 읽지 않는다
        for i, day, total in [(s, AS_OF, 30), (h, AS_OF, 70), (m, date(2026, 12, 3), 50), (e, date(2026, 12, 3), 10),
                              (m, date(2026, 12, 1), 90)]:
            RiskScore.objects.create(instrument=i, as_of=day, total=total, method="pct4+dil@2")
        node("gp-1", "parent", name="반도체 · 삼성전자", hub="kr:005930", size=(13, 30), top="kr:005930,kr:035420")
        node("g-3", "industry", parent="gp-1", name="반도체 · 삼성전자", hub="kr:005930", size=(12, 28),
             top="us:MU,kr:005930", cohesion=0.31, links="0-1:0.512", near="g-5:0.210")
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

    def test_tree_groups_parents_under_styles(self):
        ClusterMeta.objects.filter(node_id="gp-1").update(parent_id="gs-1")
        node("gp-2", "parent", parent="gs-1", name="저변동 국내 금융", size=(50, 0))
        node("gs-1", "style", name="고변동 성장·기술", hub="kr:005930", size=(63, 30), top="kr:005930")
        t = self.tree()
        assert t["styles"] == [{"id": "gs-1", "name": "고변동 성장·기술", "size": 93, "parents": ["gp-2", "gp-1"]}]
        assert {p["id"]: p["style"] for p in t["parents"]} == {"gp-1": "gs-1", "gp-2": "gs-1"}

    def test_tree_without_styles(self):
        t = self.tree()
        assert t["styles"] == [] and t["parents"][0]["style"] is None

    def test_tree_members_follow_top_order(self):
        c = self.tree()["parents"][0]["children"][0]
        # 대표성(fit)·원화 시가총액(cap)은 그대로 싣고, 이 열 전에 적재한 행은 null이다
        assert c["members"] == [{"market": "us", "symbol": "MU", "name": "Micron", "role": "core", "fit": None, "cap": None, "price_krw": None},
                                {"market": "kr", "symbol": "005930", "name": "삼성전자", "role": "hub", "fit": 0.42,
                                 "cap": 4.2e14, "price_krw": None}]

    def test_tree_child_links_and_near(self):
        # 명세서 4.3: links의 a·b는 members 번호, near는 비슷한 다른 하위 군집. 없으면 빈 목록
        g3, g5 = self.tree()["parents"][0]["children"]
        assert g3["links"] == [{"a": 0, "b": 1, "corr": 0.512}]
        assert g3["near"] == [{"id": "g-5", "corr": 0.21}]
        assert (g5["links"], g5["near"]) == ([], [])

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

    def test_tree_child_score_is_median_of_members(self):
        c = self.tree()["parents"][0]["children"][0]
        # 중심·핵심·약한 소속만(ETF 제외), 시장별 최신 as_of만: 30, 50, 70
        assert (c["id"], c["score"], c["score_n"]) == ("g-3", 50, 3)

    def test_tree_score_null_without_scores(self):
        c = self.tree()["parents"][0]["children"][1]
        assert (c["id"], c["score"], c["score_n"]) == ("g-5", None, 0)
        assert (c["sigma"], c["sigma_n"], c["change_1d"], c["change_1d_n"]) == (None, 0, None, 0)

    def test_tree_members_have_price_krw(self):
        # 기준일(국내 12-04, 미국 12-03) 이하 마지막 종가를 원화로. 시세가 없는 종목은 null이다
        s, m = (Instrument.objects.get(symbol=x) for x in ("005930", "MU"))
        for i, day in [(s, AS_OF), (m, date(2026, 12, 3))]:
            VolForecast.objects.create(instrument=i, as_of=day, sigma_ann=0.3, method="har@1")
        PriceDaily.objects.bulk_create([PriceDaily(instrument=s, date=AS_OF, close=70_000),
                                        PriceDaily(instrument=m, date=date(2026, 12, 3), close=100)])
        FxDaily.objects.create(date=date(2026, 12, 3), usdkrw=1_400)
        g3, g5 = self.tree()["parents"][0]["children"]
        assert {x["symbol"]: x["price_krw"] for x in g3["members"]} == {"005930": 70_000, "MU": 140_000}
        assert g5["members"][0]["price_krw"] is None

    def test_tree_child_sigma_and_change_are_medians(self):
        s, h, m, e = (Instrument.objects.get(symbol=x) for x in ("005930", "000660", "MU", "SOXX"))
        # 예측은 점수와 같은 시장별 기준일(국내 12-04, 미국 12-03)만 읽고 ETF는 뺀다
        for i, day, sigma in [(s, AS_OF, 0.3), (h, AS_OF, 0.5), (m, date(2026, 12, 3), 0.4), (e, date(2026, 12, 3), 0.9),
                              (m, date(2026, 12, 1), 2.0)]:
            VolForecast.objects.create(instrument=i, as_of=day, sigma_ann=sigma, method="har@1")
        # 등락은 기준일과 그 시장의 앞 거래일 종가: 삼성 +10%, 하이닉스 -20%, MU +5%. 하이닉스 앞날은 국내 앞 거래일(12-03)이다
        prices = [(s, date(2026, 12, 3), 100), (s, AS_OF, 110), (h, date(2026, 12, 2), 999), (h, date(2026, 12, 3), 50),
                  (h, AS_OF, 40), (m, date(2026, 12, 2), 20), (m, date(2026, 12, 3), 21), (e, date(2026, 12, 2), 1),
                  (e, date(2026, 12, 3), 3)]
        PriceDaily.objects.bulk_create(PriceDaily(instrument=i, date=d, close=c) for i, d, c in prices)
        # 거래정지(거래량 0 기준가 행)인 날은 등락에서 빠진다
        k = Instrument.objects.get(symbol="035420")
        Cluster.objects.create(instrument=k, as_of=AS_OF, cluster_id="g-3", method="cluster@2", role="core", parent_id="gp-1")
        PriceDaily.objects.bulk_create([PriceDaily(instrument=k, date=date(2026, 12, 3), close=10, volume=0),
                                        PriceDaily(instrument=k, date=AS_OF, close=10, volume=0)])
        c = self.tree()["parents"][0]["children"][0]
        assert (c["sigma"], c["sigma_n"], c["change_1d_n"]) == (0.4, 3, 3)
        assert round(c["change_1d"], 6) == 0.05
