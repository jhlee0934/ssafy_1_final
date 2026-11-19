import sys
from pathlib import Path

import pytest
from airflow.models import DagBag

DAGS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DAGS))

from common import collect  # noqa: E402


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(DAGS), include_examples=False)


def test_no_import_errors(bag):
    assert bag.import_errors == {}


def test_bootstrap_order(bag):
    dag = bag.dags["bootstrap"]
    assert dag.schedule_interval is None and dag.catchup is False
    assert {t.task_id for t in dag.roots} == {"raw_upload_kr", "raw_upload_us", "raw_upload_ref"}
    assert dag.get_task("silver").upstream_task_ids == {"raw_upload_kr", "raw_upload_us", "raw_upload_ref"}
    assert dag.get_task("load_service_db").upstream_task_ids == {"silver"}
    assert len(dag.tasks) == 5


def test_bootstrap_retries(bag):
    assert all(t.retries == 2 for t in bag.dags["bootstrap"].tasks)


def test_bootstrap_commands(bag):
    dag = bag.dags["bootstrap"]
    assert dag.get_task("raw_upload_kr").bash_command == (
        "spark-submit /opt/project/pipelines/spark/raw_upload.py --market kr "
        "--dt {{ logical_date.in_timezone('Asia/Seoul') | ds }}"
    )
    assert dag.get_task("raw_upload_ref").bash_command == (
        "spark-submit /opt/project/pipelines/spark/raw_upload.py --ref "
        "--dt {{ logical_date.in_timezone('Asia/Seoul') | ds }}"
    )
    assert dag.get_task("silver").bash_command == (
        "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/silver.py"
    )
    assert dag.get_task("load_service_db").bash_command == (
        "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR "
        "/opt/project/pipelines/spark/load_service_db.py --full"
    )


def test_collect_command():
    assert collect("kr_ecos.py", "daily") == "cd /opt/project/pipelines/collect && python kr_ecos.py daily"
