"""틱 녹화 보관: kis_ws가 그날 남긴 국내 틱 파일을 HDFS tick으로 올린다(명세서 2.3·2.4)."""
import pendulum
from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator
from airflow.operators.python import ShortCircuitOperator

from common import DEFAULT_ARGS, RAW_DT, is_trading_day, spark_submit

# 17:00 KST: kis_ws는 장 마감 10분 뒤에 녹화를 닫는다. 수능일처럼 16:30에 마감하는 날(16:40)도 닫힌 뒤에 올린다.
# 미국 틱은 아직 녹화하지 않아 국내만 올린다
with DAG(
    dag_id="tick_archive",
    schedule="0 17 * * 1-5",
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["batch"],
) as dag:
    trading_day = ShortCircuitOperator(
        task_id="trading_day",
        # 손으로 돌리면 data_interval_end가 직전 회차(전날일 수 있다)라, 올리는 파일 날짜(RAW_DT)와 같은 날로 판정한다
        python_callable=lambda data_interval_end, logical_date, **_: is_trading_day("kr", max(data_interval_end, logical_date)),
    )
    # 녹화 파일 이름은 그날 날짜다. 정기 회차는 회차가 끝나는 날, 손으로 돌리면 실행한 날의 파일을 올린다
    upload = BashOperator(
        task_id="tick_upload",
        bash_command=spark_submit(
            "raw_upload.py", "--market", "kr", "--tick",
            "--dt", RAW_DT, local=True,
        ),
    )
    chain(trading_day, upload)
