import sys
from pathlib import Path

import pendulum
import pytest
from airflow.models import DagBag

DAGS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DAGS))


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(DAGS), include_examples=False)


def test_schedule_and_order(bag):
    dag = bag.dags["hourly_news"]
    assert dag.timetable.summary == "5 * * * *" and str(dag.timezone) == "Asia/Seoul" and dag.catchup is False
    assert dag.get_task("news_naver").downstream_task_ids == {"index_news"}
    # 원천 파일이 이 컨테이너의 data/에 있어 드라이버에서 바로 색인한다
    assert dag.get_task("index_news").bash_command == "spark-submit /opt/project/pipelines/spark/index_es.py news"
    # 수집은 재시도하면 호출 예산을 다시 쓰므로 0, 색인은 기본값 2
    assert dag.get_task("news_naver").retries == 0 and dag.get_task("index_news").retries == 2


@pytest.mark.parametrize("hour,mode", [(1, "all"), (2, "hot"), (0, "hot")])
def test_mode_by_hour(bag, hour, mode):
    dag = bag.dags["hourly_news"]
    end = pendulum.datetime(2026, 12, 8, hour, 5, tz="Asia/Seoul").in_timezone("UTC")
    cmd = dag.get_template_env().from_string(dag.get_task("news_naver").bash_command).render(data_interval_end=end)
    assert cmd.endswith(f"news_naver.py {mode}")
