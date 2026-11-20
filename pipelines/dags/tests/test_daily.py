from pathlib import Path

import pytest
from airflow.models import DagBag

DAGS = Path(__file__).resolve().parents[1]
ORDER = {
    "daily_kr": ["trading_day", "kis_update", "kr_ecos", "kr_dart", "raw_upload", "raw_upload_ref", "silver",
                 "load_service_db"],
    "daily_us": ["trading_day", "kis_update", "us_fred", "us_sec", "raw_upload", "raw_upload_ref", "silver",
                 "load_service_db"],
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


def test_raw_upload_dt_and_changed_since(bag):
    cmd = bag.dags["daily_us"].get_task("raw_upload").bash_command
    assert "--market us --dt {{ data_interval_end.in_timezone('Asia/Seoul') | ds }}" in cmd
    assert "--changed-since {{ data_interval_start.isoformat() }}" in cmd
    # 증분: --full 없이 돈다
    assert "--full" not in bag.dags["daily_kr"].get_task("load_service_db").bash_command
