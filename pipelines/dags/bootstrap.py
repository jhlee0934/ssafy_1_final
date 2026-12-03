"""초기 적재: 호스트 data/raw 전체 → HDFS raw → silver → 피처 → 학습 → 예측 → 위험 점수 → 서비스 DB → 검색 색인
(명세서 2.4, 설계 5.5·5.7). 수동으로 한 번 돌린다."""
from datetime import datetime

from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator

from common import DEFAULT_ARGS, MARKETS, spark_submit

# BashOperator에 env를 주지 않는다: 주면 컨테이너 환경변수(.env의 POSTGRES_*, HDFS_URL 등)가 사라진다
with DAG(
    dag_id="bootstrap",
    schedule=None,
    start_date=datetime(2026, 11, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["batch"],
) as dag:
    # ds는 UTC라 KST 오전 9시 전에 돌리면 dt가 전날로 찍힌다. daily DAG와 같은 KST 날짜로 맞춘다
    dt = "{{ logical_date.in_timezone('Asia/Seoul') | ds }}"
    uploads = [
        BashOperator(
            task_id=f"raw_upload_{m}",
            bash_command=spark_submit("raw_upload.py", "--market", m, "--dt", dt, local=True),
        )
        for m in MARKETS
    ] + [
        # silver의 instrument가 분류표·매핑표를 HDFS ref에서 읽는다
        BashOperator(
            task_id="raw_upload_ref",
            bash_command=spark_submit("raw_upload.py", "--ref", "--dt", dt, local=True),
        )
    ]
    silver = BashOperator(task_id="silver", bash_command=spark_submit("silver.py"))
    # 학습은 여기서 한 번만 돈다. 매월 재학습은 6단계 monthly_train이 맡는다(설계 7절)
    jobs = [
        BashOperator(task_id=job, bash_command=spark_submit(f"{job}.py"))
        for job in ("features", "train", "predict", "risk_score")
    ]
    load = BashOperator(task_id="load_service_db", bash_command=spark_submit("load_service_db.py", "--full"))
    # 별칭 하나에 두 시장이 들어가므로 --market 없이 두 시장을 함께 색인한다(index_es.py)
    index_es = BashOperator(task_id="index_es", bash_command=spark_submit("index_es.py"))
    uploads >> silver
    chain(silver, *jobs, load, index_es)
