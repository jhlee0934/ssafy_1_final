"""군집 트리(설계 합동 군집 5.5·5.6). batch_cluster_meta의 노드를 상위 → 하위 → 종목으로 엮는다."""
from functools import reduce
from operator import or_

from django.core.cache import cache
from django.db.models import Q

from market.asof import pinned_day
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


def cluster_as_of() -> dict:
    """시장 → 쓸 군집 as_of. 두 시장에 다 있는 가장 최근 cluster@2 날이고, 그런 날이 없으면 빈 dict다."""
    # 명세서 3.5의 6번: 두 시장이 g- 번호를 함께 쓰는데 적재는 시장마다 따로라, 한 시장만 성공한 날을 쓰면 다른 실행의
    # 같은 번호가 한 묶음이 된다. 트리·evaluate·큐레이션이 이 값 하나를 함께 캐시해 읽어야 기준일이 어긋나지 않는다
    day = pinned_day()
    # 시뮬레이션이 과거 날짜로 고정한 동안은 캐시를 읽지도 쓰지도 않는다(고정이 끝난 뒤 서비스가 과거 날짜를 읽는다)
    as_of = None if day is not None else cache.get("cluster:as_of")
    if as_of is None:
        dates = {}
        rows = Cluster.objects.filter(method=METHOD)
        if day is not None:
            rows = rows.filter(as_of__lte=day)
        for m, d in rows.values_list("instrument__market", "as_of").distinct():
            dates.setdefault(m, set()).add(d)
        common = dates.get("kr", set()) & dates.get("us", set())
        as_of = {"kr": max(common), "us": max(common)} if common else {}
        if day is None:
            # 군집 표 전체를 훑는 집계다. 군집은 월 1회라 10분 늦어도 된다
            cache.set("cluster:as_of", as_of, 600)
    return as_of


def cluster_tree() -> dict | None:
    """두 시장 공통 기준일의 트리. 공통일이 없거나 그날 트리 노드가 없으면 None."""
    dates = cluster_as_of()
    if not dates:
        return None
    as_of = dates["kr"]
    # 군집은 월 1회 바뀐다. 키에 as_of를 넣어 새 배치가 적재되면 10분을 기다리지 않고 새 트리를 준다
    key = f"market:cluster_tree:{as_of}"
    tree = cache.get(key)
    if tree is None:
        if not ClusterMeta.objects.filter(as_of=as_of).exists():
            return None
        tree = _build(as_of)
        cache.set(key, tree, 600)
    return tree
