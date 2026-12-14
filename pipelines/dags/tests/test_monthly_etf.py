import sys
from pathlib import Path

import pendulum
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import is_month_end_trading_day  # noqa: E402


def cal(tmp_path, dates):
    (tmp_path / "calendar_kr.csv").write_text(
        "market,date,open_utc,close_utc\n" + "".join(f"kr,{d},x,y\n" for d in dates))
    return str(tmp_path)


def at(day):
    y, m, d = map(int, day.split("-"))
    return pendulum.datetime(y, m, d, 18, 30, tz="Asia/Seoul")


def test_last_trading_day_of_month(tmp_path):
    # 12-31은 휴장이라 12-30이 그달 마지막 거래일
    d = cal(tmp_path, ["2026-12-29", "2026-12-30", "2027-01-04"])
    assert not is_month_end_trading_day("kr", at("2026-12-29"), d)
    assert is_month_end_trading_day("kr", at("2026-12-30"), d)
    assert not is_month_end_trading_day("kr", at("2026-12-31"), d)


def test_calendar_last_day_fails(tmp_path):
    d = cal(tmp_path, ["2027-06-29", "2027-06-30"])
    with pytest.raises(ValueError):
        is_month_end_trading_day("kr", at("2027-06-30"), d)


def test_manual_run_skips_month_end_check():
    from types import SimpleNamespace

    from airflow.models import DagBag

    dag = DagBag(dag_folder=str(Path(__file__).resolve().parents[1]), include_examples=False).dags["monthly_etf"]
    assert dag.schedule_interval == "0 19 * * 1-5"
    check = dag.get_task("month_end").python_callable
    # 손으로 누른 회차는 캘린더를 읽지 않고 통과한다(캘린더 밖 날짜여도 실패하지 않는다)
    assert check(data_interval_end=at("2099-01-15"), dag_run=SimpleNamespace(run_type="manual"))
