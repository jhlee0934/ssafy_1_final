"""군집 트리(설계 합동 군집 5.5·5.6). batch_cluster_meta의 노드를 상위 → 하위 → 종목으로 엮는다."""
from functools import reduce
from operator import or_

from django.core.cache import cache
from django.db.models import Max, Q

from market.models import Cluster, ClusterMeta, Instrument

METHOD = "cluster@2"


def _keys(text: str | None) -> list[tuple[str, str]]:
    return [tuple(k.split(":", 1)) for k in text.split(",")] if text else []


def _size(n) -> int:
    return n.size_kr + n.size_us


def _by_size(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda x: (-x["size"], x["id"]))


def _build(as_of) -> dict:
    nodes = list(ClusterMeta.objects.filter(as_of=as_of))
    keys = {k for n in nodes for k in [*_keys(n.top), *_keys(n.hub)]}
    by_market = {}
    for m, s in keys:
        by_market.setdefault(m, set()).add(s)
    insts = {}
    if by_market:
        q = reduce(or_, (Q(market=m, symbol__in=s) for m, s in by_market.items()))
        insts = {(i["market"], i["symbol"]): i for i in Instrument.objects.filter(q).values("id", "market", "symbol", "name")}
    # 역할은 종목 행에만 있다. 트리 노드와 같은 배치라 같은 as_of를 읽는다
    roles = dict(Cluster.objects.filter(as_of=as_of, instrument_id__in=[i["id"] for i in insts.values()])
                 .values_list("instrument_id", "role"))

    def stock(key):
        i = insts.get(key)
        return {"market": key[0], "symbol": key[1], "name": i["name"] if i else None}

    def hub(n):
        return stock(_keys(n.hub)[0]) if n.hub else None

    children = {}
    for n in nodes:
        if n.kind in ("industry", "theme"):
            members = [{**stock(k), "role": roles.get(insts[k]["id"]) if k in insts else None} for k in _keys(n.top)]
            children.setdefault(n.parent_id, []).append({
                "id": n.node_id, "name": n.name, "hub": hub(n), "size": _size(n), "cohesion": n.cohesion,
                "kind": n.kind, "markets": {"kr": n.size_kr, "us": n.size_us}, "members": members})
    parents = [{"id": n.node_id, "name": n.name, "hub": hub(n), "size": _size(n),
                "children": _by_size(children.get(n.node_id, []))}
               for n in nodes if n.kind == "parent"]
    fallback = [{"id": n.node_id, "market": n.node_id.split("-", 1)[0], "sector": n.name, "size": _size(n),
                 "top": [stock(k) for k in _keys(n.top)]}
                for n in nodes if n.kind == "sector"]
    return {"as_of": as_of.isoformat(), "method": METHOD, "parents": _by_size(parents), "fallback": _by_size(fallback)}


def joint_dates() -> dict[str, set]:
    """시장별 cluster@2 as_of 집합. risk.groups도 같은 함수로 기준일을 맞춘다."""
    dates = {}
    for m, d in Cluster.objects.filter(method=METHOD).values_list("instrument__market", "as_of").distinct():
        dates.setdefault(m, set()).add(d)
    return dates


def cluster_tree() -> dict | None:
    """두 시장에 다 있는 최신 as_of의 트리. 트리 노드가 하나도 없으면 None."""
    # 트리 노드는 시장별 적재마다 통째로 써져 한 시장만 성공해도 새 as_of가 생긴다. evaluate(risk.groups)처럼
    # 두 시장 군집 행이 다 있는 날만 골라야 두 응답의 g- 번호가 같은 군집을 가리킨다
    dates = joint_dates()
    common = set.intersection(*dates.values()) if dates else set()
    metas = ClusterMeta.objects.filter(as_of__in=common) if common else ClusterMeta.objects
    as_of = metas.aggregate(a=Max("as_of"))["a"]
    if as_of is None:
        return None
    # 군집은 월 1회 바뀐다. 키에 as_of를 넣어 새 배치가 적재되면 10분을 기다리지 않고 새 트리를 준다
    key = f"market:cluster_tree:{as_of}"
    tree = cache.get(key)
    if tree is None:
        tree = _build(as_of)
        cache.set(key, tree, 600)
    return tree
