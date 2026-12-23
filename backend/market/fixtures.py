"""market 테스트용 배치 표 데이터. Spark가 넣는 행을 ORM으로 흉내 낸다."""
from datetime import date

import pandas as pd

from market.models import Instrument, PriceDaily, RecommendScore, RiskScore

AS_OF = date(2026, 12, 1)


def make_stock(market, symbol, *, sector="반도체", is_etf=False, active=True, total=50.0, grade=3, as_of=AS_OF,
               closes=None, value=1e9, name=None, score=True, **score_cols) -> Instrument:
    """closes를 주면 as_of에서 끝나는 영업일에 그 종가를 깔고, 아니면 as_of 하루치(종가 100)만 둔다."""
    inst = Instrument.objects.create(
        market=market, symbol=symbol, currency="KRW" if market == "kr" else "USD", name=name or f"종목{symbol}",
        sector=sector, is_etf=is_etf, asset_class="equity", risk_bucket="risky", active=active,
    )
    closes = closes if closes is not None else [100.0]
    days = pd.bdate_range(end=as_of, periods=len(closes))
    PriceDaily.objects.bulk_create(
        PriceDaily(instrument=inst, date=d.date(), close=float(c), volume=100, value=value)
        for d, c in zip(days, closes)
    )
    if score:
        RiskScore.objects.create(instrument=inst, as_of=as_of, total=total, grade=grade, method="pct4+dil@2",
                                 **score_cols)
    return inst


def make_recommend(inst, *, as_of=AS_OF, total=50.0, s_trend=50.0, s_momentum=50.0, s_earnings=50.0, s_value=None,
                   ema=False, situations=None, method="rec3@1") -> RecommendScore:
    return RecommendScore.objects.create(instrument=inst, as_of=as_of, total=total, s_trend=s_trend,
                                         s_momentum=s_momentum, s_earnings=s_earnings, s_value=s_value, ema=ema,
                                         situations=situations, method=method)
