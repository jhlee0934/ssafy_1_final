r"""발표·시연용 계정 하나에 관리한 포트폴리오와 조정 없이 보유한 포트폴리오를 넣는다.

    python manage.py run_simulation --inputs ../data/sim/inputs --profiles neutral --seeds 30000000 --months 2 \
        --variants managed,hold --fill-mode auto --output ../data/sim/demo/auto-neutral.json
    python manage.py seed_demo_account --input ../data/sim/demo/auto-neutral.json --from 2022-01-03

기본 조합(중립형, 3,000만 원, 2개월)은 후보를 실측해 하나를 고른 것이다. 근거는 model/rebalance_sim/RESULT.md에 있다.

공개 사이트(infra/docker-compose.prod.yml)는 이 PC의 같은 DB를 쓴다. 여기서 만든 계정은 공개 사이트에서도 로그인되므로
비밀번호를 추측하기 어려운 값으로 정한다.
"""
import json
from datetime import date
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.settings import env
from portfolio.models import Portfolio
from risk.profiles import PROFILES
from simulation.accounts import fill_portfolio, instruments, steps

EMAIL = "simul@sim.test"
NICKNAME = "파고 데모"
# 먼저 만든 포트폴리오가 화면의 기본이다(pick_portfolio)
MANAGED, HOLD = "파고 관리 시뮬레이션", "조정 없이 보유한 경우"


def cut(checks: list[dict], start: date | None) -> list[dict]:
    """start부터의 점검 기록. 시작일에는 그 전 마지막 보유를 첫 스냅숏으로 옮겨, 성과 API의 from= 조회와 같은 값이 나온다."""
    if start is None:
        return checks
    day = start.isoformat()
    changed = steps(checks)
    before = [c for c in changed if c["date"] <= day]
    return [{**before[-1], "date": day}] * bool(before) + [c for c in changed if c["date"] > day]


class Command(BaseCommand):
    help = f"발표용 데모 계정({EMAIL})을 run_simulation --output 결과로 채운다. 다시 돌리면 두 포트폴리오를 새로 만든다"

    def add_arguments(self, parser):
        parser.add_argument("--input", required=True, help="run_simulation --output이 쓴 JSON")
        parser.add_argument("--profile", choices=list(PROFILES), default="neutral")
        parser.add_argument("--seed", type=int, default=30_000_000)
        parser.add_argument("--months", type=int, default=2)
        parser.add_argument("--from", dest="start", type=date.fromisoformat,
                            help="이 날부터의 이력만 넣는다(YYYY-MM-DD). 빼면 시뮬레이션 첫날부터")
        parser.add_argument("--password", help="새 계정이면 .env의 SIM_TEST_PASSWORD로 대신할 수 있다. 공개 사이트에서도 쓰이니 강한 값으로 정한다. "
                                                "계정이 이미 있으면 이 인자를 줄 때만 비밀번호를 바꾼다")
        parser.add_argument("--replace", action="store_true",
                            help="계정에 있는 다른 포트폴리오도 모두 지우고 두 개만 남긴다")

    def handle(self, *args, input, profile, seed, months, start, password, replace, **options):
        # seed_simulation_users와 같은 검사. 공개 사이트와 DB가 같은 것은 막지 못한다(위 설명)
        if not settings.DEBUG:
            raise CommandError("로컬 개발 환경(DJANGO_DEBUG=1)에서만 돌립니다")
        runs = {(r["risk_profile"], r["seed_krw"], r["check_months"], r["variant"]): r["checks"]
                for r in json.loads(Path(input).read_text(encoding="utf-8"))}
        try:
            wanted = [(MANAGED, runs[(profile, seed, months, "managed")]), (HOLD, runs[(profile, seed, 0, "hold")])]
        except KeyError as e:
            raise CommandError(f"{input}에 없는 실행입니다: {e}") from e
        inst = instruments()
        User = get_user_model()
        with transaction.atomic():
            user = User.objects.select_for_update().filter(email=EMAIL).first()
            # 계정은 지우지 않고 다시 쓴다. 지우면 알림·관심 종목이 함께 사라지고 열어 둔 시연 화면이 로그아웃된다
            if user is None:
                password = password or env("SIM_TEST_PASSWORD")
                if not password:
                    raise CommandError("--password 또는 SIM_TEST_PASSWORD가 필요합니다")
                user = User.objects.create_user(EMAIL, password)
            elif password:
                user.set_password(password)
            others = list(user.portfolios.exclude(name__in=(MANAGED, HOLD)).values_list("name", flat=True))
            if others and not replace:
                raise CommandError(f"{EMAIL}에 다른 포트폴리오 {len(others)}개가 있습니다({', '.join(others[:5])} …). "
                                   "모두 지우고 새로 넣으려면 --replace를 붙이세요")
            user.portfolios.all().delete()
            user.nickname, user.risk_profile, user.check_months = NICKNAME, profile, months
            # 기준 비율을 고쳐 두었으면 화면의 조정안이 시뮬레이션(성향 템플릿)과 달라진다
            user.stock_pct = user.bond_pct = user.cash_pct = None
            user.check_base_date = date.fromisoformat(steps(wanted[0][1])[-1]["date"])
            user.save()
            for name, checks in wanted:
                n = fill_portfolio(Portfolio.objects.create(user=user, name=name), cut(checks, start), inst)
                self.stdout.write(f"{EMAIL} {name} snapshots={n}")
