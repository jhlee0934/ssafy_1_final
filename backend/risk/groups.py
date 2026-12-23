"""자산 묶음(명세서 3.5, 4.3). evaluate·proposal·curation이 같은 함수를 써야 세 응답의 cluster_id가 서로 맞는다."""
from dataclasses import dataclass
from functools import reduce
from operator import or_

from django.db.models import Q

from market.models import Cluster, ClusterCandidate, ClusterMeta
from market.tree import cluster_as_of
from risk.data import latest_as_of
from risk.profiles import BROAD_INDEX, INDEX_GROUP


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
    # 명세서 3.5 ETF 배정: 시장 전체 지수 ETF는 군집에 붙지 않아 늘 여기로 온다. 한도 판정이 이 묶음을 뺀다(3.6)
    if (asset.get("market"), asset.get("symbol")) in BROAD_INDEX:
        return INDEX_GROUP, None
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
    style_id: str | None = None
    style_name: str | None = None
    cap_krw: float | None = None
    held: bool = False

    # 설계 2026-12-15 4.1: 스타일 묶음이 가지다. 스타일이 없는 기준일(옛 군집 자료)은 상위 군집, 그것도 없으면 하위 군집
    @property
    def branch(self) -> str:
        return self.style_id or self.parent_id or self.cluster_id

    @property
    def branch_name(self) -> str | None:
        return self.style_name or self.parent_name or self.cluster_name


def curation_candidates(held_groups: set[str], held_assets: set[tuple[str, str]]) -> list[Candidate]:
    """명세서 3.5 큐레이션 1번의 후보. 묶음 읽기와 같은 기준일을 써야 보유 묶음을 같은 cluster_id로 가려낸다.
    보유 종목은 held로 표시해 남긴다: 대표 종목을 정할 때 넣고 봐야 한다(설계 2026-12-15 4.1). 줄 세우기는 risk.candidates."""
    latest = cluster_as_of()
    # 예측이 없는 시장의 후보를 넣으면 load_assets가 요청 전체를 503으로 막는다. 그 시장 후보만 뺀다
    markets = latest.keys() & latest_as_of().keys()
    if not markets:
        return []
    at_latest = reduce(or_, (Q(instrument__market=m, as_of=latest[m]) for m in markets))
    fields = ("instrument__market", "instrument__symbol", "instrument_id", "cluster_id")
    rows = list(ClusterCandidate.objects.filter(at_latest).values_list(*fields))
    # 후보 표는 핵심 소속·거래대금·거래정지로 걸러 담는다(cluster_candidates.py). 카드로 산 대표가 다음 군집에서
    # 약한 소속이 되면 거기서 빠져 칸이 다시 열렸다(MR 95 리뷰). 보유 종목은 군집 행에서 읽어 대표 판정에 남긴다
    missing = held_assets - {(m, sym) for m, sym, *_ in rows}
    if missing:
        rows += [r for r in Cluster.objects.filter(at_latest, instrument__symbol__in={s for _, s in missing})
                 .values_list(*fields) if r[:2] in missing]
    # 후보 표에는 이름·method·상위 군집이 없어 같은 기준일 군집 행에서 찾는다
    meta = {(m, c): (name, pid, pname, method) for m, c, name, pid, pname, method in Cluster.objects.filter(at_latest)
            .values_list("instrument__market", "cluster_id", "cluster_name", "parent_id", "parent_name", "method")
            .distinct()}
    caps = dict(Cluster.objects.filter(at_latest, instrument_id__in=[i for *_, i, _ in rows])
                .values_list("instrument_id", "cap_krw"))
    nodes = ClusterMeta.objects.filter(as_of__in={latest[m] for m in markets}, kind__in=("parent", "style")) \
        .values_list("node_id", "kind", "parent_id", "name")
    style_of = {nid: pid for nid, kind, pid, _ in nodes if kind == "parent"}
    style_names = {nid: name for nid, kind, _, name in nodes if kind == "style"}
    out = []
    for m, sym, inst_id, c in rows:
        held = (m, sym) in held_assets
        # 보유 위험 기여가 큰 하위 군집(명세서 3.5 큐레이션 5번)의 후보는 빼되, 보유 종목은 대표 판정에 남긴다(계획 '정한 것' 3번)
        if (c in held_groups and not held) or (m, c) not in meta:
            continue
        name, pid, pname, method = meta[(m, c)]
        style = style_of.get(pid)
        out.append(Candidate(m, sym, inst_id, c, name, pid, pname, method, style, style_names.get(style),
                             caps.get(inst_id), held))
    return out
