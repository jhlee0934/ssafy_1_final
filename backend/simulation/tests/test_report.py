from datetime import date
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from simulation.models import Simulation


def check(zone, stock, applied=True):
    return {"date": "2020-01-02", "applied": applied, "error": None, "sentiment": {"zone": zone},
            "allocation": {"applied": {"stock": stock}}}


def make_run(months, variant="managed", ret=0.1, checks=()):
    return Simulation.objects.create(
        risk_profile="neutral", seed_krw=10_000_000, check_months=months, variant=variant, start=date(2020, 1, 2),
        end=date(2026, 12, 8), method="sim@1", checks=list(checks), series=[],
        summary={"return": ret, "volatility": 0.2, "max_drawdown": -0.3, "applied": len(checks)})


class ReportTests(TestCase):
    def test_tables(self):
        make_run(2, ret=0.5, checks=[check("greed", 0.5), check("greed", 0.6), check("fear", 0.6, applied=False)])
        make_run(6, ret=0.4)
        make_run(12, ret=0.3)
        make_run(0, "hold", ret=0.2)
        make_run(2, "index", ret=0.9)
        out = StringIO()
        call_command("simulation_report", stdout=out)
        text = out.getvalue()
        assert "| neutral | 10,000,000 | 2개월 | 50.0% | 20.0% | -30.0% | 3 |" in text, text
        assert "| neutral | 10,000,000 | 조정 안 함 | 20.0% |" in text
        assert "| neutral | 10,000,000 | 2개월 지수 | 90.0% |" in text
        # 관리 → 지수 → 조정 안 함 순
        assert text.index("12개월 |") < text.index("2개월 지수") < text.index("조정 안 함")
        # 표 2는 2개월 주기 점검만 센다: 탐욕 2번(둘 다 반영, 주식 평균 55%), 공포 1번(반영 0)
        assert "| neutral | greed | 2 | 2 | 55.0% |" in text and "| neutral | fear | 1 | 0 | 60.0% |" in text
