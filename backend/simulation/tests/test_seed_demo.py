import json
import os
import tempfile
from datetime import date
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from market.models import Instrument
from portfolio.models import Portfolio
from risk.performance_data import load_snapshots
from simulation.management.commands.seed_demo_account import EMAIL, HOLD, MANAGED
from simulation.tests.test_seed_users import CASH, check, holding


@override_settings(DEBUG=True)
class SeedDemoTests(TestCase):
    def setUp(self):
        Instrument.objects.create(market="kr", symbol="005930", currency="KRW")
        first = check("2020-01-02", True, [holding("005930", 10), CASH])
        runs = [{"risk_profile": "neutral", "seed_krw": 30_000_000, "check_months": 2, "variant": "managed",
                 "checks": [first, check("2020-03-02", True, [holding("005930", 4), CASH])]},
                {"risk_profile": "neutral", "seed_krw": 30_000_000, "check_months": 0, "variant": "hold",
                 "checks": [first]}]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "demo.json"
        self.path.write_text(json.dumps(runs), encoding="utf-8")

    def seed(self, *args):
        call_command("seed_demo_account", "--input", str(self.path), *args, stdout=StringIO())

    def test_two_portfolios_and_rerun(self):
        self.seed("--password", "pw-for-test-only")
        # 두 번째는 비밀번호 없이: 계정과 비밀번호는 그대로, 포트폴리오만 새로 만든다
        with mock.patch.dict("os.environ", SIM_TEST_PASSWORD="other"):
            self.seed()
        u = get_user_model().objects.get(email=EMAIL)
        assert u.check_password("pw-for-test-only")
        assert (u.risk_profile, u.check_months, u.check_base_date) == ("neutral", 2, date(2020, 3, 2))
        managed, hold = u.portfolios.all()
        assert (managed.name, hold.name) == (MANAGED, HOLD)
        assert load_snapshots(managed).dates == [date(2020, 1, 2), date(2020, 3, 2)]
        assert load_snapshots(hold).dates == [date(2020, 1, 2)]
        assert managed.holdings.get(instrument__symbol="005930").quantity == 4

    def test_password_from_env_file(self):
        with mock.patch.dict("os.environ"), mock.patch.dict("config.settings._FILE_ENV", SIM_TEST_PASSWORD="from-file"):
            os.environ.pop("SIM_TEST_PASSWORD", None)
            self.seed()
            call_command("seed_simulation_users", stdout=StringIO())
        assert get_user_model().objects.get(email=EMAIL).check_password("from-file")

    def test_from_cuts_history_and_keeps_holdings(self):
        self.seed("--password", "pw-for-test-only", "--from", "2020-02-03")
        managed, hold = get_user_model().objects.get(email=EMAIL).portfolios.all()
        snaps = load_snapshots(managed)
        assert snaps.dates == [date(2020, 2, 3), date(2020, 3, 2)]
        # 시작일에는 그 전 점검의 보유를 들고 있다
        assert [h["kr:005930"] for h in snaps.holdings] == [10, 4]
        assert load_snapshots(hold).dates == [date(2020, 2, 3)]
        # 점검일과 시작일이 같으면 그 점검이 첫 스냅숏이다
        self.seed("--from", "2020-03-02")
        managed = get_user_model().objects.get(email=EMAIL).portfolios.first()
        snaps = load_snapshots(managed)
        assert (snaps.dates, snaps.holdings[0]["kr:005930"]) == ([date(2020, 3, 2)], 4)

    def test_other_portfolios_need_replace(self):
        self.seed("--password", "pw-for-test-only")
        Portfolio.objects.create(user=get_user_model().objects.get(email=EMAIL), name="직접 만든 것")
        with self.assertRaisesMessage(CommandError, "--replace"):
            self.seed()
        assert Portfolio.objects.count() == 3
        self.seed("--replace")
        assert set(Portfolio.objects.values_list("name", flat=True)) == {MANAGED, HOLD}

    def test_refuses_without_password_debug_or_run(self):
        # 개발자 .env에 값이 있어도 없는 경우를 본다
        with mock.patch("simulation.management.commands.seed_demo_account.env", return_value=""), \
                self.assertRaises(CommandError):
            self.seed()
        with self.assertRaises(CommandError):
            self.seed("--password", "pw", "--profile", "stable")
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            self.seed("--password", "pw")
        assert not get_user_model().objects.filter(email=EMAIL).exists()

    def test_simulation_users_command_keeps_demo_account(self):
        self.seed("--password", "pw-for-test-only")
        call_command("seed_simulation_users", "--password", "pw", stdout=StringIO())
        assert get_user_model().objects.filter(email=EMAIL).exists()
