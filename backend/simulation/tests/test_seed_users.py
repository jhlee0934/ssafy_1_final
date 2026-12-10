from datetime import date
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from market.models import Instrument
from risk.performance_data import load_snapshots
from simulation.models import Simulation

CASH = {"cash_currency": "KRW", "quantity": 10_000_000}


def holding(symbol, q):
    return {"market": "kr", "symbol": symbol, "asset_class": "stock", "quantity": q}


def check(day, applied, holdings, error=None):
    return {"date": day, "applied": applied, "error": error, "holdings": holdings}


# 테스트 러너는 DEBUG를 끄므로, 로컬 개발 환경(DEBUG=1)을 흉내 낸다
@override_settings(DEBUG=True)
class SeedUsersTests(TestCase):
    def setUp(self):
        for s in ("005930", "000660"):
            Instrument.objects.create(market="kr", symbol=s, currency="KRW")
        Simulation.objects.create(
            risk_profile="neutral", seed_krw=10_000_000, check_months=2, variant="managed", start=date(2020, 1, 2),
            end=date(2026, 12, 8), method="sim@1", series=[], summary={},
            checks=[check("2020-01-02", True, [holding("005930", 10), {**CASH, "quantity": 5_000_000}]),
                    check("2020-03-02", False, [holding("005930", 10), {**CASH, "quantity": 5_000_000}]),
                    check("2020-05-04", True, [holding("000660", 3), {**CASH, "quantity": 4_000_000}]),
                    check("2020-07-02", False, [holding("000660", 3), {**CASH, "quantity": 4_000_000}],
                          error="Unavailable")])
        Simulation.objects.create(
            risk_profile="stable", seed_krw=3_000_000, check_months=0, variant="hold", start=date(2020, 1, 2),
            end=date(2026, 12, 8), method="sim@1", series=[], summary={},
            checks=[check("2020-01-02", True, [holding("005930", 1)])])
        Simulation.objects.create(
            risk_profile="neutral", seed_krw=10_000_000, check_months=2, variant="index", start=date(2020, 1, 2),
            end=date(2026, 12, 8), method="sim@1", series=[], summary={},
            checks=[check("2020-01-02", True, [holding("005930", 2)])])

    def seed(self):
        call_command("seed_simulation_users", "--password", "pw-for-test-only", stdout=StringIO())

    def test_one_account_per_run(self):
        self.seed()
        users = get_user_model().objects.filter(email__endswith="@sim.test").order_by("email")
        assert [u.email for u in users] == ["sim-neutral-10m-2mo-idx@sim.test", "sim-neutral-10m-2mo@sim.test",
                                            "sim-stable-3m-hold@sim.test"]
        assert "2개월 지수" in users[0].nickname and users[0].check_months == 2
        u = users[1]
        assert (u.risk_profile, u.check_months, u.check_base_date) == ("neutral", 2, date(2020, 5, 4))
        assert u.check_password("pw-for-test-only")
        # 조정 안 함은 고를 수 있는 주기가 없어 기본값(6)으로 두고, 별명으로 구분한다
        assert users[2].check_months == 6 and "조정 안 함" in users[2].nickname

    def test_holdings_are_last_applied_and_snapshots_follow_applied_checks(self):
        self.seed()
        p = get_user_model().objects.get(email="sim-neutral-10m-2mo@sim.test").portfolios.get()
        assert sorted((h.instrument.symbol if h.instrument else h.cash_currency, h.quantity)
                      for h in p.holdings.select_related("instrument")) == [("000660", 3), ("KRW", 4_000_000)]
        snaps = load_snapshots(p)
        # 성과 API가 읽는 형태: 반영된 점검일마다 한 스냅숏, 날짜는 점검일(한국 시간)
        assert snaps.dates == [date(2020, 1, 2), date(2020, 5, 4)]
        assert snaps.holdings[1] == {"kr:000660": 3, "cash:KRW": 4_000_000}
        assert all(snaps.from_proposal)
        assert "asset_class" not in snaps.items[0][0]

    @override_settings(DEBUG=False)
    def test_refuses_without_debug(self):
        with self.assertRaises(CommandError):
            call_command("seed_simulation_users", password="pw", stdout=StringIO())
        self.assertFalse(get_user_model().objects.filter(email__endswith="@sim.test").exists())

    def test_rerun_replaces_accounts(self):
        self.seed()
        self.seed()
        u = get_user_model().objects.get(email="sim-neutral-10m-2mo@sim.test")
        p = u.portfolios.get()
        assert p.snapshots.count() == 2 and p.holdings.count() == 2
