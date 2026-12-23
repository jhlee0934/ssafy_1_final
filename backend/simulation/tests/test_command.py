import json
import tempfile
from datetime import date
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase

from market.models import Cluster, FxDaily, PriceDaily, VolForecast
from market.test_sentiment import make_sentiment
from risk.tests.fixtures import make_fx, make_instrument
from simulation.models import Simulation
from simulation.series import build_series
from simulation.tests.helpers import write_inputs

DAY0, DAY1 = date(2026, 9, 1), date(2026, 11, 2)
FRIDAY0, FRIDAY1 = date(2026, 8, 28), date(2026, 10, 30)
END = date(2026, 11, 17)
GROUPS = ("stock", "bond", "cash")
ETFS = [("kr", "069500"), ("us", "SPY"), ("kr", "114260"), ("us", "AGG")]
CANDS = [("kr", "C1"), ("kr", "C2"), ("kr", "C3"), ("us", "U1"), ("us", "U2")]


def set_close(inst, value):
    PriceDaily.objects.filter(instrument=inst).update(close=value)


class CommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_fx(last=END)
        for n, (m, s) in enumerate(ETFS):
            bond = s in ("114260", "AGG")
            inst = make_instrument(m, s, forecast=False, is_etf=True, sector=None, seed=50 + n,
                                   asset_class="bond" if bond else "equity")
            set_close(inst, (10_000 if m == "kr" else 100))
        for n, (m, s) in enumerate(CANDS):
            set_close(make_instrument(m, s, forecast=False, sector=s, seed=n + 1), 10_000 if m == "kr" else 50)
        for d in (DAY0, DAY1):
            for m in ("kr", "us"):
                make_sentiment(m, d, score=50.0, score_5d=50.0)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        clusters = {c: f"g-{n + 1}" for n, c in enumerate(CANDS)}
        for day, friday in ((DAY0, FRIDAY0), (DAY1, FRIDAY1)):
            write_inputs(self.folder, day, {"kr": day, "us": day}, friday, ETFS + CANDS, sigma=0.2, risk_total=20.0,
                         clusters=clusters, candidates=CANDS)

    def run_command(self):
        call_command("run_simulation", inputs=str(self.folder), profiles="neutral", seeds="10000000",
                     stdout=open(Path(self.tmp.name) / "out.txt", "w", encoding="utf-8"))

    def test_command_saves_runs_and_rolls_back_inputs(self):
        self.run_command()
        assert Simulation.objects.count() == 7
        run = Simulation.objects.get(check_months=2, variant="managed")
        assert [c["date"] for c in run.checks] == [DAY0.isoformat(), DAY1.isoformat()]
        assert all(c["error"] is None for c in run.checks), run.checks
        assert run.series[0]["value_krw"] == 10_000_000 and run.series[0]["date"] == DAY0.isoformat()
        assert abs(sum(run.series[-1][g] for g in GROUPS) - 1) < 1e-6
        assert run.series[-1]["stock"] > 0.4 and run.method == "sim@1" and run.start == DAY0 and run.end == END
        assert run.summary["checks"] == 2 and run.summary["errors"] == 0
        # 6·12개월 주기는 2개월 격자의 첫날만 점검한다
        assert len(Simulation.objects.get(check_months=6, variant="managed").checks) == 1
        # 지수 변형: 같은 날짜를 점검하고, 주식은 KODEX 200·SPY만 든다(카드 후보 C·U는 들지 않는다)
        idx = Simulation.objects.get(check_months=2, variant="index")
        assert [c["date"] for c in idx.checks] == [DAY0.isoformat(), DAY1.isoformat()]
        assert idx.summary["errors"] == 0, idx.checks
        held = {h.get("symbol") for h in idx.checks[-1]["holdings"]} - {None}
        assert {"069500", "SPY"} <= held and not held & {s for _, s in CANDS}, held
        assert idx.series[-1]["stock"] > 0.4
        assert len(Simulation.objects.get(variant="hold").checks) == 1
        assert not VolForecast.objects.filter(as_of__in=[DAY0, DAY1]).exists()
        assert not Cluster.objects.filter(as_of__in=[FRIDAY0, FRIDAY1]).exists()

    def test_output_writes_file_and_leaves_table(self):
        out = Path(self.tmp.name) / "new" / "runs.json"
        with open(Path(self.tmp.name) / "log.txt", "w", encoding="utf-8") as log:
            call_command("run_simulation", inputs=str(self.folder), profiles="neutral", seeds="10000000", months="2",
                         variants="managed,hold,index", fill_mode="auto", output=str(out), stdout=log)
        assert not Simulation.objects.exists()
        managed, hold, index = json.loads(out.read_text(encoding="utf-8"))
        assert (managed["variant"], managed["check_months"], hold["variant"]) == ("managed", 2, "hold")
        assert managed["method"] == "sim@1+auto" and managed["summary"]["errors"] == 0, managed["checks"]
        assert index["method"] == "sim@1"
        # auto는 지수 ETF를 코어로 담는다
        assert managed["checks"][0]["fill_mode"] in ("core", "hybrid")
        assert {"069500", "SPY"} <= {h.get("symbol") for h in managed["checks"][0]["holdings"]}

    def test_other_fill_mode_needs_output(self):
        with self.assertRaisesMessage(CommandError, "--output"):
            call_command("run_simulation", inputs=str(self.folder), fill_mode="auto")

    def test_rejects_months_off_grid(self):
        with self.assertRaises(CommandError):
            call_command("run_simulation", inputs=str(self.folder), months="3")

    def test_rerun_replaces_rows(self):
        self.run_command()
        self.run_command()
        assert Simulation.objects.count() == 7

    def test_failure_keeps_previous_rows(self):
        self.run_command()
        first = Simulation.objects.get(check_months=2, variant="managed").created_at
        with mock.patch("simulation.engine.propose_holdings", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.run_command()
        assert Simulation.objects.count() == 7
        assert Simulation.objects.get(check_months=2, variant="managed").created_at == first
        assert not VolForecast.objects.filter(as_of=DAY0).exists()


class SeriesTests(TestCase):
    def test_series_cash_only(self):
        FxDaily.objects.bulk_create(FxDaily(date=d, usdkrw=1400.0) for d in (DAY0, date(2026, 9, 2), date(2026, 9, 3)))
        check = {"date": DAY0.isoformat(), "applied": True, "error": None,
                 "holdings": [{"cash_currency": "KRW", "quantity": 1000}]}
        rows, summary = build_series([check], date(2026, 9, 3))
        assert len(rows) == 3
        assert all(r["cash"] == 1.0 and r["stock"] == 0 and r["value_krw"] == 1000 for r in rows), rows
        assert summary["return"] == 0 and summary["final_krw"] == 1000
        assert (summary["checks"], summary["applied"], summary["errors"]) == (1, 1, 0)

    def test_error_check_keeps_holdings(self):
        FxDaily.objects.bulk_create(FxDaily(date=d, usdkrw=1400.0) for d in (DAY0, date(2026, 9, 2)))
        first = {"date": DAY0.isoformat(), "applied": True, "error": None,
                 "holdings": [{"cash_currency": "KRW", "quantity": 1000}]}
        failed = {"date": "2026-09-02", "applied": False, "error": "Unavailable: ",
                  "holdings": [{"cash_currency": "KRW", "quantity": 1000}]}
        rows, summary = build_series([first, failed], date(2026, 9, 2))
        assert [r["value_krw"] for r in rows] == [1000, 1000] and summary["errors"] == 1
