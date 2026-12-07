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
    assert dag.get_task("index_es").upstream_task_ids == {"load_service_db"}
    # 곁가지: fundamentals가 실패해도 위험 점수 적재·색인은 돈다
    assert dag.get_task("fundamentals").upstream_task_ids == {"risk_score"}
    assert dag.get_task("load_fundamentals").upstream_task_ids == {"load_service_db", "fundamentals"}
    assert dag.get_task("recommend_score").upstream_task_ids == {"risk_score"}
    assert dag.get_task("load_recommend_score").upstream_task_ids == {"load_service_db", "recommend_score"}
    assert dag.get_task("load_recommend_score").bash_command.endswith("load_service_db.py --table recommend_score")
    # 곁가지: 명세서 2.5 완료 기준이 bootstrap 뒤 batch_cluster를 요구한다. 실패해도 색인은 돈다
    assert dag.get_task("cluster").upstream_task_ids == {"risk_score"}
    assert "--conf spark.driver.memory=4g" in dag.get_task("cluster").bash_command
    assert dag.get_task("cluster").retries == 0
    assert dag.get_task("cluster_candidates").upstream_task_ids == {"cluster"}
    assert dag.get_task("load_cluster").upstream_task_ids == {"load_service_db", "cluster_candidates"}
    assert dag.get_task("load_cluster").bash_command.endswith("load_service_db.py --table cluster")
    assert len(dag.tasks) == 17


def test_bootstrap_model_jobs_run_both_markets(bag):
    dag = bag.dags["bootstrap"]
    for job in ("features", "train", "predict", "risk_score", "fundamentals", "recommend_score"):
        assert dag.get_task(job).bash_command == (
            f"spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/{job}.py"
        )


def test_bootstrap_retries(bag):
    # 군집만 재시도하지 않는다(명세서 2.4): 실패는 다시 돌려도 같다
    assert all(t.retries == (0 if t.task_id == "cluster" else 2) for t in bag.dags["bootstrap"].tasks)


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


@pytest.mark.parametrize("dag_id", ["bootstrap", "daily_us"])
def test_index_es_covers_both_markets(bag, dag_id):
    # 별칭 하나에 두 시장이 들어가므로 --market을 주면 다른 시장 종목이 검색에서 사라진다
    assert bag.dags[dag_id].get_task("index_es").bash_command == (
        "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/index_es.py"
    )


def test_daily_kr_does_not_index(bag):
    # 색인은 하루 한 번 daily_us에서만 돈다. 두 DAG가 동시에 색인하면 정리 단계가 서로의 새 색인을 지울 수 있다
    assert "index_es" not in bag.dags["daily_kr"].task_ids
