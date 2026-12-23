from pathlib import Path

import pendulum
import pytest
from airflow.models import DagBag
from airflow.timetables.base import TimeRestriction

DAGS = Path(__file__).resolve().parents[1]
SPARK = "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark"


@pytest.fixture(scope="module")
def dag():
    return DagBag(dag_folder=str(DAGS), include_examples=False).dags["monthly_cluster"]


def test_monthly_cluster_order(dag):
    assert dag.catchup is False and len(dag.tasks) == 3
    assert {t.task_id for t in dag.roots} == {"cluster"}
    assert dag.get_task("cluster_candidates").upstream_task_ids == {"cluster"}
    assert dag.get_task("load_cluster").upstream_task_ids == {"cluster_candidates"}



def test_cluster_task_has_no_retries(dag):
    assert dag.get_task("cluster").retries == 0
    assert dag.get_task("cluster_candidates").retries == 2
    assert dag.get_task("load_cluster").retries == 2


def test_cluster_driver_memory(dag):
    assert "--conf spark.driver.memory=4g" in dag.get_task("cluster").bash_command


def test_monthly_cluster_commands_cover_both_markets(dag):
    assert dag.get_task("cluster").bash_command == (
        "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR --conf spark.driver.memory=4g "
        "/opt/project/pipelines/spark/cluster.py")
    assert dag.get_task("cluster_candidates").bash_command == f"{SPARK}/cluster_candidates.py"
    assert dag.get_task("load_cluster").bash_command == f"{SPARK}/load_service_db.py --table cluster"


def test_monthly_cluster_runs_first_sunday(dag):
    # 회차는 구간이 끝날 때 돈다: 11/1~12/6 구간이 12월 첫 일요일 10:00 KST에, 그다음은 1월 첫 일요일(1/3)에.
    # catchup=True로 물어 오늘 날짜와 무관하게 시작일부터의 회차를 본다
    restriction = TimeRestriction(dag.start_date, None, True)
    first = dag.timetable.next_dagrun_info(last_automated_data_interval=None, restriction=restriction)
    assert first.run_after == pendulum.datetime(2026, 12, 6, 10, tz="Asia/Seoul")
    second = dag.timetable.next_dagrun_info(last_automated_data_interval=first.data_interval, restriction=restriction)
    assert second.run_after == pendulum.datetime(2027, 1, 3, 10, tz="Asia/Seoul")
