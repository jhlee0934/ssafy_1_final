"""군집 트리(설계 합동 군집 5.5·5.6). batch_cluster_meta의 노드를 상위 → 하위 → 종목으로 엮는다."""
from datetime import date, timedelta
from functools import reduce
from operator import or_
from statistics import median

from django.core.cache import cache
from django.db.models import Max, Q

from market.asof import pinned_day
from market.models import Cluster, ClusterMeta, Instrument, PriceDaily, RiskScore, VolForecast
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


def _medians(pairs, values: dict) -> dict[str, tuple[float | None, int]]:
    """(cluster_id, instrument_id) 목록과 종목 → 값에서 하위 군집 → (중앙값, 값 있는 종목 수)."""
    by_cluster: dict[str, list[float]] = {}
    for cid, iid in pairs:
        if iid in values:
            by_cluster.setdefault(cid, []).append(values[iid])
    return {cid: (median(v), len(v)) for cid, v in by_cluster.items()}


def _changes(ids, days: dict) -> dict[int, float]:
    """종목 → 직전 거래일 대비 등락률. 시장마다 점수 기준일과 그 앞 거래일 종가를 비교하고, 두 날 중 하나라도 체결이 없으면 뺀다."""
    out = {}
    for m, d in days.items():
        # 시장 전체 일봉을 훑으면 2초가 걸린다. 소속 종목의 2주 창만 보면 (instrument, date) 인덱스로 끝난다(연휴도 2주 안)
        prev = PriceDaily.objects.filter(instrument__market=m, instrument_id__in=ids, date__lt=d,
                                         date__gte=d - timedelta(days=14)).aggregate(x=Max("date"))["x"]
        if prev is None:
            continue
        closes: dict[int, dict] = {}
        # 거래정지 종목도 KIS가 거래량 0인 기준가 행을 매일 줘서 0%로 섞인다. 체결 없는 날은 뺀다(거래량이 빈 옛 행은 둔다)
        rows = (PriceDaily.objects.filter(instrument__market=m, instrument_id__in=ids, date__in=(prev, d), close__gt=0)
                .exclude(volume=0).values_list("instrument_id", "date", "close"))
        for iid, day, close in rows:
            closes.setdefault(iid, {})[day] = close
        out.update({iid: c[d] / c[prev] - 1 for iid, c in closes.items() if len(c) == 2})
    return out


def _stats(as_of: date) -> dict[str, dict]:
    """하위 군집 → 소속 종목 위험 점수·예측 변동성·어제 등락의 중앙값과 그 수(명세서 4.3). 화면은 변동성 단계로 원을 칠한다."""
    try:
        days = score_as_of()
    except Unavailable:
        return {}
    # ETF는 뺀다: 트리의 size가 핵심·약한 소속만 세는 것과 맞춘다(명세서 4.3)
    pairs = list(Cluster.objects.filter(as_of=as_of, role__in=("hub", "core", "weak")).values_list("cluster_id", "instrument_id"))
    ids = [iid for _, iid in pairs]
    # 트리 캐시가 10분이라 일간 점수 갱신도 10분 안에 반영된다. 예측·종가도 점수와 같은 시장별 기준일을 읽는다
    at_day = reduce(or_, (Q(instrument__market=m, as_of=d) for m, d in days.items()))
    totals = dict(RiskScore.objects.filter(at_day, total__isnull=False, instrument_id__in=ids).values_list("instrument_id", "total"))
    sigmas = dict(VolForecast.objects.filter(at_day, instrument_id__in=ids).values_list("instrument_id", "sigma_ann"))
    cols = {"score": _medians(pairs, totals), "sigma": _medians(pairs, sigmas), "change_1d": _medians(pairs, _changes(ids, days))}
    out: dict[str, dict] = {}
    for name, by in cols.items():
        for cid, (value, n) in by.items():
            out.setdefault(cid, {})[name] = value
            out[cid][f"{name}_n"] = n
    return out


def _prices(ids) -> dict[int, int]:
    """대표 종목 → 원화 환산가. 처음 구성의 장바구니가 종목마다 시세를 다시 묻지 않게 한다(명세서 4.3)."""
    # risk.groups가 이 모듈을 불러 맨 위에서 부르면 순환이 된다
    from risk.data import quote_krw
    return {iid: krw for iid, (_, krw) in quote_krw(list(Instrument.objects.filter(id__in=ids)))[2].items()}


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
    prices = _prices([i["id"] for i in insts.values()])
    rows = {i["id"]: {**rows.get(i["id"], {"role": None, "fit": None, "cap": None}), "price_krw": prices.get(i["id"])}
            for i in insts.values()}
    missing = {"role": None, "fit": None, "cap": None, "price_krw": None}

    def stock(key):
        i = insts.get(key)
        return {"market": key[0], "symbol": key[1], "name": i["name"] if i else None}

    def hub(n):
        return stock(_keys(n.hub)[0]) if n.hub else None

    stats = _stats(as_of)
    empty = {"score": None, "score_n": 0, "sigma": None, "sigma_n": 0, "change_1d": None, "change_1d_n": 0}
    children = {}
    for n in nodes:
        if n.kind in ("industry", "theme"):
            members = [{**stock(k), **(rows.get(insts[k]["id"], missing) if k in insts else missing)}
                       for k in _keys(n.top)]
            children.setdefault(n.parent_id, []).append({
                "id": n.node_id, "name": n.name, "hub": hub(n), "size": _size(n), "cohesion": n.cohesion,
                "kind": n.kind, "markets": {"kr": n.size_kr, "us": n.size_us}, "members": members,
                **empty, **stats.get(n.node_id, {}), "links": _links(n.links), "near": _near(n.near)})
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


def instrument_cluster(inst: Instrument) -> tuple[dict | None, str | None]:
    """(종목이 든 하위 묶음, 묶음이 없는 까닭). 묶음은 지도와 같은 트리 노드 이름에 점을 놓을 값(role·fit·cap)을 붙인다.
    지도 트리의 members는 묶음마다 대표 종목뿐이라, 그 밖 소속 종목은 화면이 이 값으로 점 자리를 계산한다(명세서 4.3).
    까닭은 포트폴리오 위험의 대체 묶음(명세서 3.5의 6번)과 같은 규칙으로 가른다: 업종이 있는 주식은 sector, 그 밖은 outside."""
    as_of = cluster_as_of().get(inst.market)
    row = (Cluster.objects.filter(instrument=inst, as_of=as_of, method=METHOD)
           .values("cluster_id", "role", "fit", "cap_krw").first() if as_of else None)
    node = (ClusterMeta.objects.filter(as_of=as_of, node_id=row["cluster_id"], kind__in=("industry", "theme"))
            .values("node_id", "name", "parent_id", "top").first() if row else None)
    if node:
        return {"id": node["node_id"], "name": node["name"], "parent_id": node["parent_id"], "role": row["role"],
                "fit": row["fit"], "cap": row["cap_krw"],
                # ETF(role etf)는 트리 size·members에서 빠지므로 늘 false다
                "in_map": (inst.market, inst.symbol) in _keys(node["top"])}, None
    if as_of is None:
        return None, "no_clusters"
    return None, ("sector" if not inst.is_etf and inst.sector else "outside")


def cluster_tree() -> dict | None:
    """두 시장 공통 기준일의 트리. 공통일이 없거나 그날 트리 노드가 없으면 None."""
    dates = cluster_as_of()
    if not dates:
        return None
    as_of = dates["kr"]
    # 군집은 월 1회 바뀐다. 키에 as_of를 넣어 새 배치가 적재되면 10분을 기다리지 않고 새 트리를 준다
    # 응답 모양이 바뀌면 v를 올린다. 배포 직후 10분 동안 옛 모양이 나가지 않는다
    key = f"market:cluster_tree:v2:{as_of}"
    tree = cache.get(key)
    if tree is None:
        if not ClusterMeta.objects.filter(as_of=as_of).exists():
            return None
        tree = _build(as_of)
        cache.set(key, tree, 600)
    return tree
