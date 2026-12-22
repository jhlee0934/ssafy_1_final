"""월간 재학습: HAR 계수를 두 시장 다시 적합하고 채택 기준을 넘은 시장만 current.json을 바꾼다(명세서 2.4, 3.1).
검증 지표 기록(gold/model_eval, last_eval.json)과 채택 판정은 train.py 안에서 한다."""
import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

from common import DEFAULT_ARGS, spark_submit

# 매월 첫 일요일 13:00 KST. 토요일은 daily_us(08:00 시작, 3시간 넘게)가 silver를 덮어쓰는 중이라 일간 DAG가 없는 일요일에 두고,
# 같은 날 10:00 monthly_cluster가 끝날 시간을 둔다. 새 계수는 다음 일간 predict부터 쓰인다
with DAG(
    dag_id="monthly_train",
    schedule="0 13 * * 0#1",
    # 회차는 구간이 끝날 때 돈다. 시작일이 첫 일요일 13:00보다 늦으면 그달 회차를 건너뛴다
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["batch"],
) as dag:
    BashOperator(task_id="train", bash_command=spark_submit("train.py"))
