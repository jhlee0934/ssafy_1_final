"""시뮬레이션 점검 기록을 포트폴리오 하나의 보유와 스냅숏으로 넣는다. 시험 계정을 만드는 명령들이 함께 쓴다."""
from datetime import date, datetime, time

from django.core.management.base import CommandError

from market.models import Instrument
from portfolio.models import Holding, Portfolio, PortfolioSnapshot
from risk.performance_data import KST

# 장 마감 뒤 시각으로 둬야 load_snapshots가 KST 날짜로 바꿀 때 점검일 그대로 남는다
SNAPSHOT_TIME = time(16, 0)


def items(holdings: list[dict]) -> list[dict]:
    # PUT /portfolio가 저장하는 보유 행 모양(자산군은 종목에서 다시 읽는다)
    return [{"cash_currency": h["cash_currency"], "quantity": h["quantity"]} if "cash_currency" in h
            else {"market": h["market"], "symbol": h["symbol"], "quantity": h["quantity"]} for h in holdings]


def steps(checks: list[dict]) -> list[dict]:
    # 시계열(series.build_series)과 같은 기준: 첫 점검과 반영된 점검만 보유가 바뀐다
    return [c for n, c in enumerate(checks) if n == 0 or c["applied"]]


def instruments() -> dict[tuple[str, str], Instrument]:
    return {(i.market, i.symbol): i for i in Instrument.objects.all()}


def fill_portfolio(p: Portfolio, checks: list[dict], inst: dict[tuple[str, str], Instrument]) -> int:
    """빈 포트폴리오에 마지막 보유와 점검일별 스냅숏을 넣고 스냅숏 수를 돌려준다."""
    changed = steps(checks)
    rows = items(changed[-1]["holdings"])
    missing = [r for r in rows if "symbol" in r and (r["market"], r["symbol"]) not in inst]
    if missing:
        raise CommandError(f"{p.user.email}: 종목 표에 없는 보유 {missing}")
    Holding.objects.bulk_create(
        Holding(portfolio=p, cash_currency=r["cash_currency"], quantity=r["quantity"]) if "cash_currency" in r else
        Holding(portfolio=p, instrument=inst[(r["market"], r["symbol"])], quantity=r["quantity"]) for r in rows)
    for c in changed:
        snap = PortfolioSnapshot.objects.create(portfolio=p, items=items(c["holdings"]), from_proposal=True)
        # taken_at은 auto_now_add라 만들 때는 지금 시각이 들어간다. 점검일로 다시 쓴다
        at = datetime.combine(date.fromisoformat(c["date"]), SNAPSHOT_TIME, tzinfo=KST)
        PortfolioSnapshot.objects.filter(pk=snap.pk).update(taken_at=at)
    return len(changed)
