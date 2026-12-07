"""월간 군집: 편상관 군집 → 군집별 후보 → 서비스 DB (명세서 2.4, 3.5). 두 시장을 한 번에 돈다."""
import pendulum
from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator

from common import CLUSTER_CONF, CLUSTER_RETRIES, DEFAULT_ARGS, spark_submit

# 매월 첫 일요일 10:00 KST. "0 10 1-7 * 0"은 cron에서 일과 요일이 OR라 1~7일 매일과 모든 일요일에 돈다.
# 토요일은 daily_us(08:00 시작, 2026-12-02에 3시간 21분)가 silver/price_daily를 덮어쓰는 중이라 일간 DAG가 없는 일요일에 둔다
# 휴장일 확인은 두지 않는다: 그날 거래와 무관하게 daily DAG가 만든 silver 최신을 읽는다
with DAG(
    dag_id="monthly_cluster",
    schedule="0 10 * * 0#1",
    # 회차는 구간이 끝날 때 돈다. 시작일이 11월 첫 일요일 10:00보다 늦으면 12월 회차(11/1~12/6 구간)를 건너뛰고 1월로 밀린다
    start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Seoul"),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["batch"],
) as dag:
    cluster = BashOperator(
        task_id="cluster", bash_command=spark_submit("cluster.py", conf=CLUSTER_CONF), retries=CLUSTER_RETRIES
    )
    candidates = BashOperator(task_id="cluster_candidates", bash_command=spark_submit("cluster_candidates.py"))
    load = BashOperator(
        task_id="load_cluster", bash_command=spark_submit("load_service_db.py", "--table", "cluster")
    )
    chain(cluster, candidates, load)
