"""자산 묶음(명세서 3.5, 4.3). evaluate·proposal·curation이 같은 함수를 써야 세 응답의 cluster_id가 서로 맞는다."""
from dataclasses import dataclass
from functools import reduce
from operator import or_

from django.db.models import Q

from market.models import Cluster, ClusterCandidate
from market.tree import cluster_as_of
from risk.data import latest_as_of


@dataclass(frozen=True)
class Groups:
    ids: list[str]
    names: dict[str, str | None]
    methods: list[str]
    roles: list[str | None]  # 자산 순서. hub·core·weak·etf, 대체 묶음은 None
    hubs: dict[str, dict | None]  # 묶음 ID → {"market", "symbol", "name"}
    parents: dict[str, tuple[str | None, str | None]]  # 묶음 ID → (상위 군집 ID, 이름)


def fallback_group(asset: dict) -> tuple[str, str | None]:
    # 명세서 3.5의 6번: 군집에 없는 주식은 업종, ETF·현금은 asset_class로 묶는다. 이름 없는 묶음은 copy.js가 붙인다
    if "cash_currency" not in asset and not asset["is_etf"]:
        if asset["sector"]:
            return f"{asset['market']}-sector-{asset['sector']}", asset["sector"]
        # 업종 없는 주식끼리 한 묶음이면 상관없는 종목이 집중 위험으로 잡힌다. 종목 하나가 한 묶음이다
        return f"{asset['market']}-solo-{asset['symbol']}", asset["name"]
    return f"asset-{asset['asset_class'] or 'other'}", None


def group_assets(assets: list[dict]) -> Groups:
    stocks = [a for a in assets if "cash_currency" not in a]
    latest = cluster_as_of()
    markets = {a["market"] for a in stocks} & latest.keys()
    found, hubs_by_key = {}, {}
    if markets:
        at_latest = reduce(or_, (Q(instrument__market=m, as_of=latest[m]) for m in markets))
        rows = (Cluster.objects.filter(at_latest, instrument_id__in=[a["instrument_id"] for a in stocks])
                .values_list("instrument_id", "cluster_id", "cluster_name", "method", "role", "parent_id", "parent_name"))
        found = {i: (c, name, method, role, (pid, pname)) for i, c, name, method, role, pid, pname in rows}
        # 중심 종목은 보유하지 않았을 수도 있고, 합동 군집이면 다른 시장 종목일 수도 있어 따로 찾는다
        everywhere = reduce(or_, (Q(instrument__market=m, as_of=d) for m, d in latest.items()))
        hub_rows = (Cluster.objects.filter(everywhere, role="hub", cluster_id__in={c for _, c, *_ in rows})
                    .values_list("instrument__market", "cluster_id", "instrument__symbol", "instrument__name"))
        hubs_by_key = {c: {"market": m, "symbol": sym, "name": name} for m, c, sym, name in hub_rows}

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
        # 설계 6.3 고르기 7번: 상위 군집이 가지다. 상위가 없으면 하위 군집이 곧 가지다(views의 보유 가지와 같은 규칙)
        return self.parent_id or self.cluster_id


def curation_candidates(held_groups: set[str], held_assets: set[tuple[str, str]]) -> list[Candidate]:
    """명세서 3.5 큐레이션 1번의 후보. 묶음 읽기와 같은 기준일을 써야 보유 묶음을 같은 cluster_id로 가려낸다.
    줄 세우기는 추천 점수를 읽는 risk.candidates가 한다."""
    latest = cluster_as_of()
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
        if c in held_groups or (m, sym) in held_assets or (m, c) not in meta:
            continue
        name, pid, pname, method = meta[(m, c)]
        out.append(Candidate(m, sym, inst_id, c, name, pid, pname, method))
    return out
