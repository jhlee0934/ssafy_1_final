"""저장된 시뮬레이션을 model/rebalance_sim/RESULT.md에 붙일 마크다운 표 두 개로 낸다(계획 Task 7)."""
from collections import defaultdict

from django.core.management.base import BaseCommand

from market.sentiment import ZONES
from risk.profiles import PROFILES
from simulation.models import Simulation


def _pct(x) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


class Command(BaseCommand):
    help = "시뮬레이션 비교 표(주기별 성과, 심리 구간별 반영)"

    def handle(self, *args, **opts):
        order = list(PROFILES)
        variants = ["managed", "index", "hold"]
        runs = sorted(Simulation.objects.all(), key=lambda r: (order.index(r.risk_profile), r.seed_krw,
                                                                 variants.index(r.variant), r.check_months))
        out = ["| 성향 | 시드(원) | 주기 | 기간 수익률 | 실현 변동성 | 최대 낙폭 | 반영 수 |",
               "|---|---:|---|---:|---:|---:|---:|"]
        for r in runs:
            s = r.summary
            cycle = {"hold": "조정 안 함", "index": f"{r.check_months}개월 지수"}.get(r.variant, f"{r.check_months}개월")
            out.append(f"| {r.risk_profile} | {r.seed_krw:,} | {cycle} | {_pct(s.get('return'))} | "
                       f"{_pct(s.get('volatility'))} | {_pct(s.get('max_drawdown'))} | {s.get('applied')} |")

        # 적용 비율은 성향과 심리 지수로만 정해진다. 점검이 가장 잦은 2개월 주기만 센다
        zones = defaultdict(lambda: {"n": 0, "applied": 0, "stock": []})
        for r in runs:
            if r.variant != "managed" or r.check_months != 2:
                continue
            for c in r.checks:
                z = (c.get("sentiment") or {}).get("zone") or "none"
                cell = zones[(r.risk_profile, z)]
                cell["n"] += 1
                cell["applied"] += bool(c["applied"])
                stock = ((c.get("allocation") or {}).get("applied") or {}).get("stock")
                if stock is not None:
                    cell["stock"].append(stock)
        out += ["", "| 성향 | 심리 구간 | 점검 수 | 반영 수 | 주식 적용 비율 평균 |", "|---|---|---:|---:|---:|"]
        for (p, z), c in sorted(zones.items(), key=lambda kv: (order.index(kv[0][0]), (ZONES + ["none"]).index(kv[0][1]))):
            mean = sum(c["stock"]) / len(c["stock"]) if c["stock"] else None
            out.append(f"| {p} | {z} | {c['n']} | {c['applied']} | {_pct(mean)} |")
        self.stdout.write("\n".join(out))
