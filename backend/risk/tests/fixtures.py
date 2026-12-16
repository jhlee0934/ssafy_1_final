"""risk 테스트용 배치 표 데이터. Spark가 넣는 행을 ORM으로 흉내 낸다."""
from datetime import date

import numpy as np
import pandas as pd

from market.fixtures import make_recommend  # noqa: F401  risk 테스트도 같은 픽스처를 쓴다
from market.models import Cluster, ClusterCandidate, ClusterMeta, FxDaily, Instrument, PriceDaily, RiskScore, VolForecast

AS_OF = date(2026, 11, 17)


def make_instrument(market, symbol, *, weeks=160, sigma=0.3, forecast=True, sector="반도체", is_etf=False,
                    asset_class="equity", as_of=AS_OF, seed=0, score=50.0, **score_cols):
    inst = Instrument.objects.create(
        market=market, symbol=symbol, currency="KRW" if market == "kr" else "USD", name=f"종목{symbol}",
        sector=sector, is_etf=is_etf, asset_class=asset_class, risk_bucket="risky",
    )
    days = pd.bdate_range(end=as_of, periods=weeks * 5)
    closes = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.02, len(days))))
    PriceDaily.objects.bulk_create(PriceDaily(instrument=inst, date=d.date(), close=float(c)) for d, c in zip(days, closes))
    if forecast:
        VolForecast.objects.create(instrument=inst, as_of=as_of, sigma_ann=sigma, method="har@1")
        RiskScore.objects.create(instrument=inst, as_of=as_of, total=score, method="pct@1", **score_cols)
    return inst


def make_fx(last=AS_OF, days=1100, rate=1400.0, seed=99):
    dates = pd.bdate_range(end=last, periods=days)
    walk = np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.005, len(dates))))
    # 마지막 환율이 정확히 rate가 되게 맞춘다(평가액 테스트가 이 값을 쓴다)
    rates = rate * walk / walk[-1]
    FxDaily.objects.bulk_create(FxDaily(date=d.date(), usdkrw=float(r)) for d, r in zip(dates, rates))


def make_cluster(inst, cluster_id, name="군집", *, as_of=AS_OF, method="cluster@2", role="core", parent_id=None,
                 parent_name=None, anchor=True, cap_krw=1e12):
    # 명세서 3.5의 6번: 묶음 읽기는 두 시장에 다 있는 군집 기준일만 쓴다(배치는 두 시장을 함께 적재한다).
    # 한 시장만 다루는 테스트도 그 날을 쓰게, 다른 시장에 표식 행이 없으면 하나 둔다
    other = "us" if inst.market == "kr" else "kr"
    if anchor and not Cluster.objects.filter(instrument__market=other, as_of=as_of).exists():
        mark, _ = Instrument.objects.get_or_create(market=other, symbol="ANCHOR",
                                                   defaults={"currency": "USD" if other == "us" else "KRW"})
        Cluster.objects.create(instrument=mark, as_of=as_of, cluster_id="g-0", method="cluster@2", role="weak")
    return Cluster.objects.create(instrument=inst, as_of=as_of, cluster_id=cluster_id, cluster_name=name, method=method,
                                  role=role, parent_id=parent_id, parent_name=parent_name, cap_krw=cap_krw)


def make_style(parent_id, style_id, name="스타일", *, as_of=AS_OF):
    """군집 트리의 상위 행(스타일을 가리킴)과 스타일 행. 고르기의 가지가 스타일 묶음이다(설계 2026-12-15 4.1)."""
    ClusterMeta.objects.create(as_of=as_of, node_id=parent_id, kind="parent", parent_id=style_id, name=f"상위 {parent_id}",
                               size_kr=1, size_us=0)
    ClusterMeta.objects.get_or_create(as_of=as_of, node_id=style_id,
                                      defaults={"kind": "style", "name": name, "size_kr": 1, "size_us": 0})


def make_candidate(inst, cluster_id, rank, *, as_of=AS_OF):
    return ClusterCandidate.objects.create(instrument=inst, as_of=as_of, cluster_id=cluster_id, rank=rank)


def make_index_etfs(markets=("kr", "us"), sigma=0.3, seed=50):
    """목표 변동성의 시장 지수 ETF(설계 2026-12-08 4.3). 미국 몫이 있는 평가는 환율도 필요하니 make_fx()를 함께 부른다."""
    from risk.profiles import INDEX_ETF
    for n, m in enumerate(markets):
        make_instrument(m, INDEX_ETF[m], sigma=sigma, is_etf=True, sector=None, seed=seed + n)
