import sys
from pathlib import Path

import pendulum
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import is_trading_day  # noqa: E402


def cal(tmp_path, market, dates):
    (tmp_path / f"calendar_{market}.csv").write_text(
        "market,date,open_utc,close_utc\n" + "".join(f"{market},{d},x,y\n" for d in dates))
    return str(tmp_path)


def test_kr_run_at_1830_checks_same_day(tmp_path):  # Review Focus 4
    d = cal(tmp_path, "kr", ["2026-11-18", "2026-11-20"])
    assert is_trading_day("kr", pendulum.datetime(2026, 11, 18, 18, 30, tz="Asia/Seoul"), d)
    assert not is_trading_day("kr", pendulum.datetime(2026, 11, 19, 18, 30, tz="Asia/Seoul"), d)


def test_us_run_at_0800_kst_checks_previous_us_day(tmp_path):
    d = cal(tmp_path, "us", ["2026-11-25", "2026-11-27"])  # 11-26 추수감사절
    assert is_trading_day("us", pendulum.datetime(2026, 11, 26, 8, 0, tz="Asia/Seoul"), d)       # 뉴욕 11-25
    assert not is_trading_day("us", pendulum.datetime(2026, 11, 27, 8, 0, tz="Asia/Seoul"), d)   # 뉴욕 11-26


def test_date_after_calendar_end_fails(tmp_path):
    d = cal(tmp_path, "kr", ["2027-06-30"])
    with pytest.raises(ValueError):
        is_trading_day("kr", pendulum.datetime(2027, 7, 1, 18, 30, tz="Asia/Seoul"), d)
