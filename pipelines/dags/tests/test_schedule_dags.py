"""monthly_train·quarterly_fin·tick_archive (명세서 2.4)."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pendulum
import pytest
from airflow.models import DagBag
from airflow.timetables.base import TimeRestriction

DAGS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DAGS))

from common import is_filing_week  # noqa: E402

SPARK = "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark"
KST = "Asia/Seoul"


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(DAGS), include_examples=False)


def runs(dag, n):
    # catchup=True로 물어 오늘 날짜와 무관하게 시작일부터의 회차를 본다
    restriction = TimeRestriction(dag.start_date, None, True)
    out, last = [], None
    for _ in range(n):
        info = dag.timetable.next_dagrun_info(last_automated_data_interval=last, restriction=restriction)
        out.append(info.run_after)
        last = info.data_interval
    return out


def test_monthly_train_runs_first_sunday_after_cluster(bag):
    dag = bag.dags["monthly_train"]
    assert [t.task_id for t in dag.tasks] == ["train"]
    assert dag.get_task("train").bash_command == f"{SPARK}/train.py"
    assert dag.get_task("train").retries == 2
    # 첫 일요일 10:00 monthly_cluster 뒤. 토요일(daily_us)을 피한다. 회차는 구간 끝에 돌아 12/6~1/3 구간이 1/3에 돈다
    assert runs(dag, 2) == [pendulum.datetime(2027, 1, 3, 13, tz=KST), pendulum.datetime(2027, 2, 7, 13, tz=KST)]
    assert all(r.in_timezone(KST).day_of_week == pendulum.SUNDAY for r in runs(dag, 6))


@pytest.mark.parametrize("day,expected", [
    ("2027-04-01", True), ("2027-04-07", True), ("2027-04-08", False), ("2027-03-31", False),
    ("2027-05-15", False), ("2027-05-16", True), ("2027-05-22", True), ("2027-05-23", False),
    ("2027-08-15", True), ("2027-08-21", True), ("2027-11-15", True), ("2027-11-21", True), ("2027-11-22", False),
    ("2027-06-20", False),
])
def test_filing_week(day, expected):
    y, m, d = map(int, day.split("-"))
    assert is_filing_week(pendulum.datetime(y, m, d, 18, tz=KST)) is expected


def test_filing_week_uses_kst_date():
    # 일요일 18:00 KST 회차는 UTC로 같은 날 09:00이지만, 자정 직후 KST는 UTC로 전날이다
    assert is_filing_week(pendulum.datetime(2027, 3, 31, 16, tz="UTC"))  # KST 4/1 01:00


def test_quarterly_fin_runs_once_per_filing_week(bag):
    dag = bag.dags["quarterly_fin"]
    sundays = [r for r in runs(dag, 60) if is_filing_week(r)]
    # 7일 창마다 일요일이 하나라 분기에 한 번 돈다
    assert [r.in_timezone(KST).date().isoformat() for r in sundays[:4]] == [
        "2027-04-04", "2027-05-16", "2027-08-15", "2027-11-21"]
    assert all(r.in_timezone(KST).hour == 18 for r in sundays)


def test_quarterly_fin_manual_run_skips_week_check(bag):
    check = bag.dags["quarterly_fin"].get_task("filing_week").python_callable
    assert check(data_interval_end=pendulum.datetime(2099, 6, 20, tz=KST), dag_run=SimpleNamespace(run_type="manual"))
    assert not check(data_interval_end=pendulum.datetime(2027, 6, 20, tz=KST),
                     dag_run=SimpleNamespace(run_type="scheduled"))


def test_quarterly_fin_order(bag):
    dag = bag.dags["quarterly_fin"]
    up = {t.task_id: t.upstream_task_ids for t in dag.tasks}
    assert up["kr_dart"] == {"filing_week"} and up["us_sec"] == {"filing_week"}
    assert up["kis_quotes_kr"] == {"kr_dart"} and up["kis_quotes_us"] == {"us_sec"}
    assert up["raw_upload_kr"] == {"kis_quotes_kr"} and up["raw_upload_us"] == {"kis_quotes_us"}
    assert up["silver"] == {"raw_upload_kr", "raw_upload_us"}
    assert up["fundamentals"] == {"silver"} and up["load_fundamentals"] == {"fundamentals"}


def test_quarterly_fin_commands(bag):
    dag = bag.dags["quarterly_fin"]
    cmd = {t.task_id: t.bash_command for t in dag.tasks if hasattr(t, "bash_command")}
    assert cmd["kr_dart"].endswith("python kr_dart.py financials")
    assert cmd["us_sec"].endswith("python us_sec.py all")
    assert cmd["kis_quotes_us"].endswith("python kis_quotes.py us")
    assert "raw_upload.py --market kr" in cmd["raw_upload_kr"]
    # Clear로 다시 돌려도 바뀌지 않는 회차 고정 시각(dag_run.start_date는 Clear 때 새로 바뀐다)
    assert "--changed-since {{ ([data_interval_end, logical_date] | max).isoformat() }}" in cmd["raw_upload_kr"]
    assert cmd["load_fundamentals"] == f"{SPARK}/load_service_db.py --table fundamentals"


def test_tick_archive(bag):
    dag = bag.dags["tick_archive"]
    assert dag.schedule_interval == "0 17 * * 1-5"
    assert dag.get_task("tick_upload").upstream_task_ids == {"trading_day"}
    cmd = dag.get_task("tick_upload").bash_command
    assert cmd.startswith("spark-submit /opt/project/pipelines/spark/raw_upload.py --market kr --tick --dt ")
