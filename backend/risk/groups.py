"""자산 묶음(명세서 3.5, 4.3). evaluate·proposal·curation이 같은 함수를 써야 세 응답의 cluster_id가 서로 맞는다."""
from dataclasses import dataclass
from functools import reduce
from operator import or_

from django.core.cache import cache
from django.db.models import Max, Q

from market.models import Cluster


@dataclass(frozen=True)
class Groups:
    ids: list[str]
    names: dict[str, str | None]
    methods: list[str]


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
        cache.set("risk:cluster_as_of", as_of, 600)
    return as_of


def _cluster_key(market: str, cluster_id) -> str:
    # 명세서 4.2: ID는 "{market}-{번호}". S4-1 마이그레이션 전 정수 ID는 시장마다 번호가 겹치므로 접두어를 붙인다
    key = str(cluster_id)
    return key if key.startswith(f"{market}-") else f"{market}-{key}"


def group_assets(assets: list[dict]) -> Groups:
    stocks = [a for a in assets if "cash_currency" not in a]
    latest = _cluster_as_of()
    markets = {a["market"] for a in stocks} & latest.keys()
    found = {}
    if markets:
        at_latest = reduce(or_, (Q(instrument__market=m, as_of=latest[m]) for m in markets))
        rows = (Cluster.objects.filter(at_latest, instrument_id__in=[a["instrument_id"] for a in stocks])
                .values_list("instrument_id", "instrument__market", "cluster_id", "cluster_name", "method"))
        found = {i: (_cluster_key(m, c), name, method) for i, m, c, name, method in rows}

    ids, names, cluster_methods, fallback = [], {}, set(), False
    for a in assets:
        hit = found.get(a.get("instrument_id"))
        if hit:
            gid, name, method = hit
            cluster_methods.add(method)
        else:
            (gid, name), fallback = fallback_group(a), True
        ids.append(gid)
        names[gid] = name
    return Groups(ids, names, [*sorted(cluster_methods), *(["sector_fallback"] if fallback else [])])
