"""군집 트리(설계 합동 군집 5.5·5.6). batch_cluster_meta의 노드를 상위 → 하위 → 종목으로 엮는다."""
from datetime import date
from functools import reduce
from operator import or_
from statistics import median

from django.core.cache import cache
from django.db.models import Q

from market.asof import pinned_day
from market.models import Cluster, ClusterMeta, Instrument, RiskScore
from market.queries import Unavailable, score_as_of

METHOD = "cluster@2"


def _keys(text: str | None) -> list[tuple[str, str]]:
    return [tuple(k.split(":", 1)) for k in text.split(",")] if text else []


def _size(n) -> int:
    return n.size_kr + n.size_us


def _by_size(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda x: (-x["size"], x["id"]))


def _links(text: str | None) -> list[dict]:
    """"0-3:0.512,…" → [{"a": 0, "b": 3, "corr": 0.512}]. a·b는 members(top) 번호다(명세서 4.3)."""
    out = []
    for part in text.split(",") if text else []:
        pair, corr = part.split(":")
        a, b = pair.split("-")
        out.append({"a": int(a), "b": int(b), "corr": float(corr)})
    return out


def _near(text: str | None) -> list[dict]:
    return [{"id": i, "corr": float(c)} for i, c in (p.rsplit(":", 1) for p in text.split(","))] if text else []


def _scores(as_of: date) -> dict[str, tuple[float | None, int]]:
    """하위 군집 → (소속 종목 위험 점수 중앙값, 점수 있는 종목 수). 화면이 묶음 원을 등급 색으로 칠한다."""
    try:
        days = score_as_of()
    except Unavailable:
        return {}
    # ETF는 뺀다: 트리의 size가 핵심·약한 소속만 세는 것과 맞춘다(명세서 4.3)
    members = Cluster.objects.filter(as_of=as_of, role__in=("hub", "core", "weak"))
    # 트리 캐시가 10분이라 일간 점수 갱신도 10분 안에 반영된다
    at_day = reduce(or_, (Q(instrument__market=m, as_of=d) for m, d in days.items()))
    totals = dict(RiskScore.objects.filter(at_day, total__isnull=False,
                                           instrument_id__in=members.values("instrument_id"))
                  .values_list("instrument_id", "total"))
    by_cluster: dict[str, list[float]] = {}
    for cid, iid in members.values_list("cluster_id", "instrument_id"):
        if iid in totals:
            by_cluster.setdefault(cid, []).append(totals[iid])
    return {cid: (median(v), len(v)) for cid, v in by_cluster.items()}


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
    # 역할·대표성은 종목 행에만 있다. 트리 노드와 같은 배치라 같은 as_of를 읽는다
    rows = {iid: {"role": role, "fit": fit, "cap": cap} for iid, role, fit, cap in
            Cluster.objects.filter(as_of=as_of, instrument_id__in=[i["id"] for i in insts.values()])
            .values_list("instrument_id", "role", "fit", "cap_krw")}
    missing = {"role": None, "fit": None, "cap": None}

    def stock(key):
        i = insts.get(key)
        return {"market": key[0], "symbol": key[1], "name": i["name"] if i else None}

    def hub(n):
        return stock(_keys(n.hub)[0]) if n.hub else None

    scores = _scores(as_of)
    children = {}
    for n in nodes:
        if n.kind in ("industry", "theme"):
            score, score_n = scores.get(n.node_id, (None, 0))
            members = [{**stock(k), **(rows.get(insts[k]["id"], missing) if k in insts else missing)}
                       for k in _keys(n.top)]
            children.setdefault(n.parent_id, []).append({
                "id": n.node_id, "name": n.name, "hub": hub(n), "size": _size(n), "cohesion": n.cohesion,
                "kind": n.kind, "markets": {"kr": n.size_kr, "us": n.size_us}, "members": members,
                "score": score, "score_n": score_n, "links": _links(n.links), "near": _near(n.near)})
    parents = _by_size([{"id": n.node_id, "name": n.name, "hub": hub(n), "size": _size(n), "style": n.parent_id,
                         "children": _by_size(children.get(n.node_id, []))}
                        for n in nodes if n.kind == "parent"])
    # 명세서 3.5의 5번 최상위(스타일) 묶음. 지도의 첫 화면용이고, style 행이 없는 옛 as_of는 빈 목록이다
    styles = []
    for n in nodes:
        if n.kind == "style":
            kids = [p for p in parents if p["style"] == n.node_id]
            styles.append({"id": n.node_id, "name": n.name, "size": sum(p["size"] for p in kids),
                           "parents": [p["id"] for p in kids]})
    fallback = [{"id": n.node_id, "market": n.node_id.split("-", 1)[0], "sector": n.name, "size": _size(n),
                 "top": [stock(k) for k in _keys(n.top)]}
                for n in nodes if n.kind == "sector"]
    return {"as_of": as_of.isoformat(), "method": METHOD, "styles": _by_size(styles), "parents": parents, "fallback": _by_size(fallback)}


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
