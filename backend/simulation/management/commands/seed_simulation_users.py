"""저장된 시뮬레이션마다 시험 계정 하나를 만들어 결과를 포트폴리오 화면·성과 API로 볼 수 있게 한다(로컬 확인용).

공개 사이트(infra/docker-compose.prod.yml)는 이 PC의 같은 DB를 쓴다. 여기서 만든 계정은 공개 사이트에서도 로그인되므로
비밀번호를 추측하기 어려운 값으로 정한다.
"""
from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.settings import env
from portfolio.models import Portfolio
from simulation.accounts import fill_portfolio, instruments, steps
from simulation.models import Simulation

DOMAIN = "sim.test"


def email(s: Simulation) -> str:
    cycle = {"hold": "hold", "index": f"{s.check_months}mo-idx"}.get(s.variant, f"{s.check_months}mo")
    return f"sim-{s.risk_profile}-{s.seed_krw // 1_000_000}m-{cycle}@{DOMAIN}"


def nickname(s: Simulation) -> str:
    label = get_user_model().RiskProfile(s.risk_profile).label.removesuffix("형")
    cycle = {"hold": "조정 안 함", "index": f"{s.check_months}개월 지수"}.get(s.variant, f"{s.check_months}개월")
    return f"시뮬 {label} {s.seed_krw // 10_000:,}만 {cycle}"


class Command(BaseCommand):
    help = "시뮬레이션 결과를 시험 계정(sim-…@sim.test)의 보유와 스냅숏으로 넣는다. 다시 돌리면 계정을 새로 만든다"

    def add_arguments(self, parser):
        parser.add_argument("--password", default=env("SIM_TEST_PASSWORD"),
                            help="모든 시험 계정의 비밀번호(기본: .env의 SIM_TEST_PASSWORD). 공개 사이트에서도 쓰이니 강한 값으로 정한다")

    def handle(self, *args, password, **options):
        # 모든 계정이 같은 비밀번호라 운영 설정(DJANGO_DEBUG=0)에서는 멈춘다. 명령을 돌린 쪽의 설정만 보므로
        # 공개 사이트와 DB가 같은 것은 막지 못한다(위 설명)
        if not settings.DEBUG:
            raise CommandError("로컬 개발 환경(DJANGO_DEBUG=1)에서만 돌립니다")
        if not password:
            raise CommandError("--password 또는 SIM_TEST_PASSWORD가 필요합니다")
        User = get_user_model()
        runs = list(Simulation.objects.order_by("risk_profile", "seed_krw", "check_months"))
        inst = instruments()
        with transaction.atomic():
            # sim-로 시작하는 계정만 지운다. 발표용 데모 계정(seed_demo_account의 simul@)도 같은 도메인을 쓴다
            User.objects.filter(email__startswith="sim-", email__endswith=f"@{DOMAIN}").delete()
            for s in runs:
                last = date.fromisoformat(steps(s.checks)[-1]["date"])
                user = User.objects.create_user(
                    email(s), password, nickname=nickname(s), risk_profile=s.risk_profile,
                    check_months=s.check_months if s.variant != "hold" else 6, check_base_date=last)
                n = fill_portfolio(Portfolio.objects.create(user=user), s.checks, inst)
                self.stdout.write(f"{user.email} {user.nickname} snapshots={n}")
        self.stdout.write(f"accounts={len(runs)}")
