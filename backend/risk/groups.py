"""자산 묶음(명세서 3.5, 4.3). evaluate·proposal·curation이 같은 함수를 써야 세 응답의 cluster_id가 서로 맞는다."""
from dataclasses import dataclass
from functools import reduce
from operator import or_

from django.core.cache import cache
from django.db.models import Max, Q

from market.models import Cluster, ClusterCandidate
from market.tree import joint_dates
from risk.data import latest_as_of


@dataclass(frozen=True)
class Groups:
    ids: list[str]
    names: dict[str, str | None]
    methods: list[str]
    roles: list[str | None]  # 자산 순서. hub·core·weak, 대체 묶음은 None
    hubs: dict[str, dict | None]  # 묶음 ID → {"market", "symbol", "name"}
    parents: dict[str, tuple[str | None, str | None]]  # 묶음 ID → (상위 군집 ID, 이름)


def fallback_group(asset: dict) -> tuple[str, str | None]:
    # 명세서 3.5의 6번: 군집에 없는 주식은 업종, ETF·현금은 asset_class로 묶는다. 이름 없는 묶음은 copy.js가 붙인다
    if "cash_currency" not in asset and not asset["is_etf"] and asset["sector"]:
        return f"{asset['market']}-sector-{asset['sector']}", asset["sector"]
    return f"asset-{asset['asset_class'] or 'other'}", None


def _cluster_as_of() -> dict:
    # 군집 표 전체를 훑는 집계라 risk.data.latest_as_of처럼 짧게 캐시한다. 군집은 월 1회라 10분 늦어도 된다
    as_of = cache.get("risk:cluster_as_of")
    if as_of is None:
        rows = Cluster.objects.values("instrument__market").annotate(as_of=Max("as_of"))
        as_of = {r["instrument__market"]: r["as_of"] for r in rows}
        # 합동 군집(cluster@2)은 두 시장이 g- 번호를 함께 쓰는데 적재는 시장마다 따로라, 한쪽만 성공하면 최신 as_of가
        # 어긋나 다른 실행의 같은 번호가 한 묶음이 된다. 그때는 두 시장에 다 있는 가장 최근 cluster@2 as_of로 맞춘다
        joint = joint_dates()
        on_joint = {m for m in joint if as_of.get(m) in joint[m]}
        if len({as_of[m] for m in on_joint}) > 1:
            common = set.intersection(*(joint[m] for m in on_joint))
            if common:
                as_of.update({m: max(common) for m in on_joint})
        cache.set("risk:cluster_as_of", as_of, 600)
    return as_of


def _cluster_key(market: str, cluster_id) -> str:
    # 명세서 4.2: ID는 "{market}-{번호}". S4-1 마이그레이션 전 정수 ID는 시장마다 번호가 겹치므로 접두어를 붙인다.
    # 합동 군집(cluster@2)의 "g-3"은 두 시장이 함께 쓰는 ID라 그대로 둔다
    key = str(cluster_id)
    return key if key.startswith((f"{market}-", "g-")) else f"{market}-{key}"


def group_assets(assets: list[dict]) -> Groups:
    stocks = [a for a in assets if "cash_currency" not in a]
    latest = _cluster_as_of()
    markets = {a["market"] for a in stocks} & latest.keys()
    found, hubs_by_key = {}, {}
    if markets:
        at_latest = reduce(or_, (Q(instrument__market=m, as_of=latest[m]) for m in markets))
        rows = (Cluster.objects.filter(at_latest, instrument_id__in=[a["instrument_id"] for a in stocks])
                .values_list("instrument_id", "instrument__market", "cluster_id", "cluster_name", "method", "role",
                             "parent_id", "parent_name"))
        found = {i: (_cluster_key(m, c), name, method, role, (pid, pname))
                 for i, m, c, name, method, role, pid, pname in rows}
        # 중심 종목은 보유하지 않았을 수도 있고, 합동 군집이면 다른 시장 종목일 수도 있어 따로 찾는다
        everywhere = reduce(or_, (Q(instrument__market=m, as_of=d) for m, d in latest.items()))
        hub_rows = (Cluster.objects.filter(everywhere, role="hub", cluster_id__in={c for _, _, c, *_ in rows})
                    .values_list("instrument__market", "cluster_id", "instrument__symbol", "instrument__name"))
        hubs_by_key = {_cluster_key(m, c): {"market": m, "symbol": sym, "name": name} for m, c, sym, name in hub_rows}

    ids, names, roles, hubs, parents, cluster_methods, fallback = [], {}, [], {}, {}, set(), False
    for a in assets:
        hit = found.get(a.get("instrument_id"))
        if hit:
            gid, name, method, role, parent = hit
            cluster_methods.add(method)
        else:
            (gid, name), role, parent, fallback = fallback_group(a), None, (None, None), True
        ids.append(gid)
        names[gid] = name
        roles.append(role)
        hubs[gid] = hubs_by_key.get(gid)
        parents[gid] = parent
    return Groups(ids, names, [*sorted(cluster_methods), *(["sector_fallback"] if fallback else [])], roles, hubs,
                  parents)


@dataclass(frozen=True)
class Candidate:
    market: str
    symbol: str
    instrument_id: int
    cluster_id: str
    cluster_name: str | None
    parent_id: str | None
    parent_name: str | None
    method: str

    @property
    def branch(self) -> str:
        # 설계 6.3 고르기 7번: 상위 군집이 가지다. 상위가 없는 군집(cluster@1)은 하위 군집이 곧 가지다
        return self.parent_id or self.cluster_id


def curation_candidates(held_groups: set[str], held_assets: set[tuple[str, str]]) -> list[Candidate]:
    """명세서 3.5 큐레이션 1번의 후보. 묶음 읽기와 같은 기준일을 써야 보유 묶음을 같은 cluster_id로 가려낸다.
    줄 세우기는 추천 점수를 읽는 risk.candidates가 한다."""
    latest = _cluster_as_of()
    # 예측이 없는 시장의 후보를 넣으면 load_assets가 요청 전체를 503으로 막는다. 그 시장 후보만 뺀다
    markets = latest.keys() & latest_as_of().keys()
    if not markets:
        return []
    at_latest = reduce(or_, (Q(instrument__market=m, as_of=latest[m]) for m in markets))
    rows = (ClusterCandidate.objects.filter(at_latest)
            .values_list("instrument__market", "instrument__symbol", "instrument_id", "cluster_id"))
    # 후보 표에는 이름·method·상위 군집이 없어 같은 기준일 군집 행에서 찾는다
    meta = {(m, c): (name, pid, pname, method) for m, c, name, pid, pname, method in Cluster.objects.filter(at_latest)
            .values_list("instrument__market", "cluster_id", "cluster_name", "parent_id", "parent_name", "method")
            .distinct()}
    out = []
    for m, sym, inst_id, c in rows:
        key = _cluster_key(m, c)
        if key in held_groups or (m, sym) in held_assets or (m, c) not in meta:
            continue
        name, pid, pname, method = meta[(m, c)]
        out.append(Candidate(m, sym, inst_id, key, name, pid, pname, method))
    return out
