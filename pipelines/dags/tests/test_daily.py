import re
import sys
from pathlib import Path

import pendulum
import pytest
from airflow.models import DagBag
from airflow.timetables.base import DataInterval, TimeRestriction

DAGS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DAGS))

from common import RAW_DT  # noqa: E402

KST = "Asia/Seoul"

ORDER = {
    "daily_kr": ["trading_day", "kis_update", "kr_ecos", "kr_dart", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db", "index_es"],
    "daily_us": ["trading_day", "kis_update", "us_fred", "us_sec", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db", "index_es"],
}


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(DAGS), include_examples=False)


@pytest.mark.parametrize("dag_id,cron", [("daily_kr", "30 18 * * 1-5"), ("daily_us", "0 8 * * 2-6")])
def test_schedule_in_kst(bag, dag_id, cron):
    dag = bag.dags[dag_id]
    assert dag.timetable.summary == cron and str(dag.timezone) == "Asia/Seoul" and dag.catchup is False


@pytest.mark.parametrize("dag_id", ORDER)
def test_chain_and_retries(bag, dag_id):
    dag = bag.dags[dag_id]
    ids = ORDER[dag_id]
    assert len(dag.tasks) == len(ids)
    for up, down in zip(ids, ids[1:]):
        assert dag.get_task(down).upstream_task_ids == {up}
    assert all(t.retries == 2 for t in dag.tasks)


@pytest.mark.parametrize("dag_id,market", [("daily_kr", "kr"), ("daily_us", "us")])
def test_model_jobs_take_own_market(bag, dag_id, market):
    # --market이 빠져도 오류 없이 두 시장을 다 돌아, 그날 수집하지 않은 시장의 gold까지 덮어쓴다
    dag = bag.dags[dag_id]
    for job in ("features", "predict", "risk_score"):
        assert dag.get_task(job).bash_command == (
            "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR "
            f"/opt/project/pipelines/spark/{job}.py --market {market}"
        )
    assert "train" not in dag.task_ids


def test_raw_upload_dt_and_changed_since(bag):
    cmd = bag.dags["daily_us"].get_task("raw_upload").bash_command
    assert f"--market us --dt {RAW_DT}" in cmd
    assert "--changed-since {{ data_interval_start.isoformat() }}" in cmd
    # 증분: --full 없이 돈다
    assert "--full" not in bag.dags["daily_kr"].get_task("load_service_db").bash_command


def _dt(dag, task_id, **ctx) -> str:
    cmd = dag.get_template_env().from_string(dag.get_task(task_id).bash_command).render(**ctx)
    return re.search(r"--dt (\S+)", cmd).group(1)


def _kst(*args):
    return pendulum.datetime(2026, 11, *args, tz=KST)


@pytest.mark.parametrize("dag_id,run_at", [("daily_kr", _kst(20, 15, 0)), ("daily_us", _kst(20, 7, 0))])
def test_manual_run_after_bootstrap_keeps_dt(bag, dag_id, run_at):
    # 금 06:00 KST(UTC로는 전날) bootstrap 뒤, 그날 정기 시각 전에 손으로 돌린다
    boot_at = _kst(20, 6, 0).in_timezone("UTC")
    boot_dt = _dt(bag.dags["bootstrap"], "raw_upload_kr", logical_date=boot_at)
    dag = bag.dags[dag_id]
    # Airflow 2.10 수동 실행: logical_date는 실행 시각, data_interval은 직전에 끝난 회차
    run_at = run_at.in_timezone("UTC")
    iv = dag.timetable.infer_manual_data_interval(run_after=run_at)
    assert iv.end.in_timezone(KST).date().isoformat() == "2026-11-19"  # 고치기 전에는 이 날짜가 dt였다
    ctx = {"logical_date": run_at, "data_interval_start": iv.start, "data_interval_end": iv.end}
    assert boot_dt == "2026-11-20"
    assert _dt(dag, "raw_upload", **ctx) == _dt(dag, "raw_upload_ref", **ctx) == boot_dt


# 직전 정기 회차(수→목)가 있을 때 다음 회차(목→금)의 dt
@pytest.mark.parametrize("dag_id,last", [
    ("daily_kr", DataInterval(_kst(18, 18, 30), _kst(19, 18, 30))),
    ("daily_us", DataInterval(_kst(18, 8, 0), _kst(19, 8, 0))),
])
def test_scheduled_run_dt_is_interval_end_day(bag, dag_id, last):
    dag = bag.dags[dag_id]
    info = dag.timetable.next_dagrun_info(
        last_automated_data_interval=last,
        # catchup=False면 _skip_to_latest가 now()를 기준으로 삼아 결과가 오늘 날짜에 따라 바뀐다
        restriction=TimeRestriction(earliest=dag.start_date, latest=None, catchup=True),
    )
    assert info.data_interval.end.in_timezone(KST).date().isoformat() == "2026-11-20"
    ctx = {"logical_date": info.logical_date, "data_interval_start": info.data_interval.start,
           "data_interval_end": info.data_interval.end}
    assert _dt(dag, "raw_upload", **ctx) == _dt(dag, "raw_upload_ref", **ctx) == "2026-11-20"
