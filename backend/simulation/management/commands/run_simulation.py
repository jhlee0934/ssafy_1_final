"""주기별 시뮬레이션 실행(JMC-76, 계획 Task 5).

    POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py run_simulation --inputs ../data/sim/inputs

점검일 폴더(model/rebalance_sim/inputs.py)를 날짜 순으로 읽어, 그날 입력을 배치 표에 넣고 그날 점검할 포트폴리오마다
서비스 조정안을 부른 뒤 입력을 롤백한다. 결과는 끝에 한 트랜잭션으로 바꿔 넣어, 중간에 실패하면 이전 결과가 남는다.

배치 적재(daily_kr·daily_us) 시간에는 돌리지 않는다. 최근 점검일이 실제 배치 날짜와 겹치면 그날 행을 지운 채
롤백할 때까지 트랜잭션을 잡고 있어, 같은 행을 쓰려는 Airflow 적재가 행 잠금으로 기다린다.
"""
from datetime import date
from pathlib import Path

from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Max
from django.test import override_settings

from market.models import PriceDaily
from risk.profiles import PROFILES
from simulation import engine
from simulation.inputs import load_day, read_manifest
from simulation.models import METHOD, Simulation
from simulation.series import build_series

# 롤백한 입력에서 나온 값이 서비스의 Redis 캐시에 남지 않게 실행 동안 프로세스 안 캐시를 쓴다
LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


class Command(BaseCommand):
    help = "2020년부터 서비스 조정안을 따랐다면: 성향 × 시드 × 점검 주기 시뮬레이션"

    def add_arguments(self, parser):
        parser.add_argument("--inputs", required=True)
        parser.add_argument("--profiles", default=",".join(PROFILES))
        parser.add_argument("--seeds", default="3000000,10000000,50000000")
        # index는 관리와 같은 틀에서 카드 대신 지수 ETF로 주식 몫을 채운다(engine.states)
        parser.add_argument("--variants", default="managed,hold,index")

    def handle(self, *args, inputs, profiles, seeds, variants, **opts):
        days = sorted(p.parent for p in Path(inputs).glob("*/manifest.json"))
        if not days:
            raise ValueError(f"{inputs}에 manifest.json이 있는 점검일 폴더가 없다")
        runs = engine.states(profiles.split(","), [int(s) for s in seeds.split(",")], tuple(variants.split(",")))
        with override_settings(CACHES=LOCMEM):
            for k, folder in enumerate(days):
                day = read_manifest(folder)["day"]
                with transaction.atomic():
                    load_day(folder)
                    for s in runs:
                        if engine.due(s, k):
                            engine.run_check(s, day)
                    transaction.set_rollback(True)
                # 캐시 값 일부는 그날 넣었다 롤백한 행에서 나왔다
                cache.clear()
                self.stdout.write(f"day={day} checks={sum(engine.due(s, k) for s in runs)}")

        end = PriceDaily.objects.aggregate(d=Max("date"))["d"]
        rows = []
        for s in runs:
            series, summary = build_series(s.checks, end)
            rows.append(Simulation(risk_profile=s.profile, seed_krw=s.seed_krw, check_months=s.check_months,
                                   variant=s.variant, start=date.fromisoformat(s.checks[0]["date"]), end=end,
                                   method=METHOD, checks=s.checks, series=series, summary=summary))
            self.stdout.write(f"{s.profile} seed={s.seed_krw} months={s.check_months} {s.variant} "
                              f"final={summary['final_krw']} return={summary['return']:.3f} "
                              f"mdd={summary['max_drawdown']:.3f} applied={summary['applied']} errors={summary['errors']}")
        with transaction.atomic():
            for r in rows:
                Simulation.objects.filter(risk_profile=r.risk_profile, seed_krw=r.seed_krw,
                                          check_months=r.check_months, variant=r.variant).delete()
            Simulation.objects.bulk_create(rows)
