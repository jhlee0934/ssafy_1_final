"""저장된 시뮬레이션마다 시험 계정 하나를 만들어 결과를 포트폴리오 화면·성과 API로 볼 수 있게 한다(로컬 확인용)."""
import os
from datetime import date, datetime, time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from market.models import Instrument
from portfolio.models import Holding, Portfolio, PortfolioSnapshot
from risk.performance_data import KST
from simulation.models import Simulation

DOMAIN = "sim.test"
# 장 마감 뒤 시각으로 둬야 load_snapshots가 KST 날짜로 바꿀 때 점검일 그대로 남는다
SNAPSHOT_TIME = time(16, 0)


def email(s: Simulation) -> str:
    cycle = {"hold": "hold", "index": f"{s.check_months}mo-idx"}.get(s.variant, f"{s.check_months}mo")
    return f"sim-{s.risk_profile}-{s.seed_krw // 1_000_000}m-{cycle}@{DOMAIN}"


def nickname(s: Simulation) -> str:
    label = get_user_model().RiskProfile(s.risk_profile).label.removesuffix("형")
    cycle = {"hold": "조정 안 함", "index": f"{s.check_months}개월 지수"}.get(s.variant, f"{s.check_months}개월")
    return f"시뮬 {label} {s.seed_krw // 10_000:,}만 {cycle}"


def items(holdings: list[dict]) -> list[dict]:
    # PUT /portfolio가 저장하는 보유 행 모양(자산군은 종목에서 다시 읽는다)
    return [{"cash_currency": h["cash_currency"], "quantity": h["quantity"]} if "cash_currency" in h
            else {"market": h["market"], "symbol": h["symbol"], "quantity": h["quantity"]} for h in holdings]


class Command(BaseCommand):
    help = "시뮬레이션 결과를 시험 계정(@sim.test)의 보유와 스냅숏으로 넣는다. 다시 돌리면 계정을 새로 만든다"

    def add_arguments(self, parser):
        parser.add_argument("--password", default=os.environ.get("SIM_TEST_PASSWORD"),
                            help="모든 시험 계정의 비밀번호(기본: 환경 변수 SIM_TEST_PASSWORD)")

    def handle(self, *args, password, **options):
        # 모든 계정이 같은 비밀번호라, 배포 DB(DJANGO_DEBUG=0)에서 실수로 돌리면 누구나 들어갈 계정이 생긴다
        if not settings.DEBUG:
            raise CommandError("로컬 개발 환경(DJANGO_DEBUG=1)에서만 돌립니다")
        if not password:
            raise CommandError("--password 또는 SIM_TEST_PASSWORD가 필요합니다")
        User = get_user_model()
        runs = list(Simulation.objects.order_by("risk_profile", "seed_krw", "check_months"))
        inst = {(i.market, i.symbol): i for i in Instrument.objects.all()}
        with transaction.atomic():
            User.objects.filter(email__endswith=f"@{DOMAIN}").delete()
            for s in runs:
                # 시계열(series.build_series)과 같은 기준: 첫 점검과 반영된 점검만 보유가 바뀐다
                steps = [c for n, c in enumerate(s.checks) if n == 0 or c["applied"]]
                last = date.fromisoformat(steps[-1]["date"])
                user = User.objects.create_user(
                    email(s), password, nickname=nickname(s), risk_profile=s.risk_profile,
                    check_months=s.check_months if s.variant != "hold" else 6, check_base_date=last)
                p = Portfolio.objects.create(user=user)
                rows = items(steps[-1]["holdings"])
                missing = [r for r in rows if "symbol" in r and (r["market"], r["symbol"]) not in inst]
                if missing:
                    raise CommandError(f"{email(s)}: 종목 표에 없는 보유 {missing}")
                Holding.objects.bulk_create(
                    Holding(portfolio=p, cash_currency=r["cash_currency"], quantity=r["quantity"])
                    if "cash_currency" in r else
                    Holding(portfolio=p, instrument=inst[(r["market"], r["symbol"])], quantity=r["quantity"])
                    for r in rows)
                for c in steps:
                    snap = PortfolioSnapshot.objects.create(portfolio=p, items=items(c["holdings"]), from_proposal=True)
                    # taken_at은 auto_now_add라 만들 때는 지금 시각이 들어간다. 점검일로 다시 쓴다
                    at = datetime.combine(date.fromisoformat(c["date"]), SNAPSHOT_TIME, tzinfo=KST)
                    PortfolioSnapshot.objects.filter(pk=snap.pk).update(taken_at=at)
                self.stdout.write(f"{user.email} {user.nickname} snapshots={len(steps)}")
        self.stdout.write(f"accounts={len(runs)}")
