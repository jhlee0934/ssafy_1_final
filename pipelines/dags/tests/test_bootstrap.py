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
    assert dag.get_task("features").upstream_task_ids == {"silver"}
    assert dag.get_task("train").upstream_task_ids == {"features"}
    assert dag.get_task("predict").upstream_task_ids == {"train"}
    assert dag.get_task("risk_score").upstream_task_ids == {"predict"}
    assert dag.get_task("load_service_db").upstream_task_ids == {"risk_score"}
    assert len(dag.tasks) == 9


def test_bootstrap_model_jobs_run_both_markets(bag):
    dag = bag.dags["bootstrap"]
    for job in ("features", "train", "predict", "risk_score"):
        assert dag.get_task(job).bash_command == (
            f"spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/{job}.py"
        )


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
