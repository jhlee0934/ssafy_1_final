"""성과 계산(risk/performance.py)에 넣을 보유 이력과 일별 원화 가격표를 DB에서 만든다(명세서 3.8)."""
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import reduce
from operator import or_
from zoneinfo import ZoneInfo

import pandas as pd
from django.db.models import Q

from market.models import FxDaily, Instrument, PriceDaily
from risk.performance import History, asset_key

BENCHMARKS = {"kodex200": ("kr", "069500"), "spy": ("us", "SPY")}
# 서버 시각은 UTC다. 한국 아침에 저장한 스냅숏이 UTC로는 전날이라, 날짜는 한국 시각으로 자른다
KST = ZoneInfo("Asia/Seoul")
# 시작일 앞 휴장일에도 직전 종가로 채울 수 있게 조금 앞부터 읽는다
SEED = timedelta(days=14)
# 거래정지 종목의 직전 종가를 찾는 한도. 전체 이력을 읽어 정렬하지 않게 막고, 1년 넘는 정지는 0으로 본다
HALT_LIMIT = timedelta(days=365)


@dataclass
class Snapshots:
    dates: list[date] = field(default_factory=list)
    holdings: list[dict[str, float]] = field(default_factory=list)
    items: list[list[dict]] = field(default_factory=list)
    from_proposal: list[bool] = field(default_factory=list)


def load_snapshots(portfolio) -> Snapshots:
    out = Snapshots()
    for s in portfolio.snapshots.order_by("taken_at", "id"):
        d = s.taken_at.astimezone(KST).date()
        holdings = {asset_key(r): r["quantity"] for r in s.items}
        if out.dates and out.dates[-1] == d:
            # 하루 종가 하나로는 그날 중간 상태를 평가할 수 없어 마지막 저장만 남긴다
            out.holdings[-1], out.items[-1] = holdings, s.items
            out.from_proposal[-1] = out.from_proposal[-1] or s.from_proposal
        else:
            out.dates.append(d)
            out.holdings.append(holdings)
            out.items.append(s.items)
            out.from_proposal.append(s.from_proposal)
    return out


def applied_day(d: date, calendar: pd.DatetimeIndex) -> pd.Timestamp:
    # 종가가 아직 없는 날(오늘) 저장한 보유도 보여 줘야 해서 달력 마지막 날로 당긴다
    pos = calendar.searchsorted(pd.Timestamp(d))
    return calendar[min(pos, len(calendar) - 1)]


def align_history(s: Snapshots, calendar: pd.DatetimeIndex) -> History:
    merged: dict[pd.Timestamp, dict[str, float]] = {}
    for d, h in zip(s.dates, s.holdings):
        merged[applied_day(d, calendar)] = h
    return sorted(merged.items())


def load_prices_krw(keys: list[str], start: date, end: date) -> pd.DataFrame:
    stock_keys = [k for k in keys if not k.startswith("cash:")]
    closes = pd.DataFrame()
    if stock_keys:
        pairs = [tuple(k.split(":", 1)) for k in stock_keys]
        q = reduce(or_, (Q(market=m, symbol=s) for m, s in pairs))
        inst = {i.id: f"{i.market}:{i.symbol}" for i in Instrument.objects.filter(q)}
        rows = (PriceDaily.objects.filter(instrument_id__in=inst, date__gte=start - SEED, date__lte=end)
                .values_list("instrument_id", "date", "close"))
        # 거래정지가 SEED보다 길면 시작일에 값이 없어 0이 되고, 재개일에 가짜 수익률이 생긴다. 직전 종가를 하나씩 더 읽는다
        seeds = (PriceDaily.objects.filter(instrument_id__in=inst, date__lt=start - SEED,
                                           date__gte=start - HALT_LIMIT)
                 .order_by("instrument_id", "-date").distinct("instrument_id")
                 .values_list("instrument_id", "date", "close"))
        frame = pd.DataFrame.from_records([*seeds, *rows], columns=["iid", "date", "close"])
        if len(frame):
            closes = frame.pivot(index="date", columns="iid", values="close").rename(columns=inst)
            closes.index = pd.to_datetime(closes.index)
    fx_rows = FxDaily.objects.filter(date__gte=start - SEED, date__lte=end).values_list("date", "usdkrw")
    fx = pd.Series(dict(fx_rows), dtype=float)
    fx.index = pd.to_datetime(fx.index)

    # 명세서 3.8: 두 시장의 거래일이 다르면 직전 종가를 쓴다. 달력은 보유 종목 일봉 날짜의 합집합
    days = closes.index if len(closes.columns) else fx.index
    calendar = days[(days >= pd.Timestamp(start)) & (days <= pd.Timestamp(end))].sort_values()
    full = closes.index.union(fx.index).sort_values()
    closes = closes.reindex(full).ffill()
    fx = fx.reindex(full).ffill()

    out = pd.DataFrame(index=full)
    for k in keys:
        if k == "cash:KRW":
            out[k] = 1.0
        elif k == "cash:USD":
            out[k] = fx
        elif k in closes:
            out[k] = closes[k] * fx if k.startswith("us:") else closes[k]
        else:
            out[k] = float("nan")
    # 시세가 한 번도 없는 종목만 결측으로 남아 0으로 본다. 끊긴 종목은 위에서 마지막 종가로 채워진다
    return out.reindex(calendar).fillna(0.0)
