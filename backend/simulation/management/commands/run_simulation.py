"""주기별 시뮬레이션 실행(JMC-76, 계획 Task 5).

    POSTGRES_HOST=127.0.0.1 ../.venv/Scripts/python manage.py run_simulation --inputs ../data/sim/inputs

점검일 폴더(model/rebalance_sim/inputs.py)를 날짜 순으로 읽어, 그날 입력을 배치 표에 넣고 그날 점검할 포트폴리오마다
서비스 조정안을 부른 뒤 입력을 롤백한다. 결과는 끝에 한 트랜잭션으로 바꿔 넣어, 중간에 실패하면 이전 결과가 남는다.

배치 적재(daily_kr·daily_us) 시간에는 돌리지 않는다. 최근 점검일이 실제 배치 날짜와 겹치면 그날 행을 지운 채
롤백할 때까지 트랜잭션을 잡고 있어, 같은 행을 쓰려는 Airflow 적재가 행 잠금으로 기다린다.

--output을 주면 simulation 표는 건드리지 않고 결과를 JSON 파일로만 남긴다(후보 비교, seed_demo_account의 입력).
"""
import json
from datetime import date
from pathlib import Path

from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max
from django.test import override_settings

from market.models import PriceDaily
from risk.profiles import CHECK_MONTHS, FILL_MODES, PROFILES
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
        parser.add_argument("--months", default=",".join(map(str, CHECK_MONTHS)))
        # auto가 서비스 API 기본이다. stock은 저장된 sim@1 결과를 다시 낼 때 쓴다
        parser.add_argument("--fill-mode", choices=FILL_MODES, default="stock")
        parser.add_argument("--output", help="결과를 DB 대신 이 JSON 파일에 쓴다")

    def handle(self, *args, inputs, profiles, seeds, variants, months, fill_mode, output, **opts):
        days = sorted(p.parent for p in Path(inputs).glob("*/manifest.json"))
        if not days:
            raise ValueError(f"{inputs}에 manifest.json이 있는 점검일 폴더가 없다")
        cycles = tuple(int(m) for m in months.split(","))
        if not set(cycles) <= set(CHECK_MONTHS):
            # 점검일 격자가 2개월이라 다른 값은 틀린 주기로 돌거나 0으로 나눈다
            raise CommandError(f"--months는 {', '.join(map(str, CHECK_MONTHS))} 중에서 고릅니다")
        if fill_mode != "stock" and not output:
            # simulation 표는 채우기 모드를 구분하지 않아, 저장된 sim@1 행을 지우고 그 자리에 들어간다
            raise CommandError("--fill-mode가 stock이 아니면 --output이 필요합니다(저장된 결과를 덮어쓰지 않게)")
        if output:
            # 몇 분을 돌린 뒤 폴더가 없어 결과를 잃지 않게 먼저 만든다
            Path(output).parent.mkdir(parents=True, exist_ok=True)
        runs = engine.states(profiles.split(","), [int(s) for s in seeds.split(",")], tuple(variants.split(",")),
                             fill_mode, cycles)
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
            # 채우기 모드가 다르면 다른 결과라 method로 구분한다(명세서 1 방법 기록). 지수 변형은 --fill-mode와 관계없이 stock이다
            method = METHOD if s.fill_mode == "stock" else f"{METHOD}+{s.fill_mode}"
            rows.append(Simulation(risk_profile=s.profile, seed_krw=s.seed_krw, check_months=s.check_months,
                                   variant=s.variant, start=date.fromisoformat(s.checks[0]["date"]), end=end,
                                   method=method, checks=s.checks, series=series, summary=summary))
            self.stdout.write(f"{s.profile} seed={s.seed_krw} months={s.check_months} {s.variant} "
                              f"final={summary['final_krw']} return={summary['return']:.3f} "
                              f"mdd={summary['max_drawdown']:.3f} applied={summary['applied']} errors={summary['errors']}")
        if output:
            fields = ("risk_profile", "seed_krw", "check_months", "variant", "method", "checks", "series", "summary")
            Path(output).write_text(json.dumps([{f: getattr(r, f) for f in fields} for r in rows],
                                               ensure_ascii=False), encoding="utf-8")
            return
        with transaction.atomic():
            for r in rows:
                Simulation.objects.filter(risk_profile=r.risk_profile, seed_krw=r.seed_krw,
                                          check_months=r.check_months, variant=r.variant).delete()
            Simulation.objects.bulk_create(rows)
