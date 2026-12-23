"""초기 적재: 호스트 data/raw 전체 → HDFS raw → silver → 피처 → 학습 → 예측 → 위험 점수 → 서비스 DB → 검색 색인, 곁가지로 군집
(명세서 2.4, 설계 5.5·5.7). 수동으로 한 번 돌린다."""
from datetime import datetime

from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator

from common import CLUSTER_CONF, CLUSTER_RETRIES, DEFAULT_ARGS, MARKETS, spark_submit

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
    # 처음 계수를 만든다. 매월 재학습은 monthly_train이 맡고, 둘 다 채택 기준을 넘어야 current.json을 쓴다(명세서 3.1)
    jobs = [
        BashOperator(task_id=job, bash_command=spark_submit(f"{job}.py"))
        for job in ("features", "train", "predict", "risk_score")
    ]
    # 가격 수준 카드는 부가 기능이라 곁가지로 둔다: 실패해도 위험 점수 적재·색인을 막지 않는다.
    # 적재는 batch_instrument의 새 종목이 먼저 들어간 뒤(load_service_db 다음)여야 조인에서 빠지지 않는다
    fundamentals = BashOperator(task_id="fundamentals", bash_command=spark_submit("fundamentals.py"))
    load_fundamentals = BashOperator(
        task_id="load_fundamentals", bash_command=spark_submit("load_service_db.py", "--table", "fundamentals")
    )
    # 추천 점수도 부가 기능이라 같은 모양의 곁가지로 둔다
    recommend_score = BashOperator(task_id="recommend_score", bash_command=spark_submit("recommend_score.py"))
    load_recommend_score = BashOperator(
        task_id="load_recommend_score", bash_command=spark_submit("load_service_db.py", "--table", "recommend_score")
    )
    load = BashOperator(task_id="load_service_db", bash_command=spark_submit("load_service_db.py", "--full"))
    # 명세서 2.5 완료 기준이 bootstrap 뒤 batch_cluster를 요구한다. 곁가지라 실패해도 색인은 돈다.
    # 군집 후보가 위험 점수를 읽고, 적재는 새 종목이 batch_instrument에 들어간 뒤여야 한다
    cluster = BashOperator(
        task_id="cluster", bash_command=spark_submit("cluster.py", conf=CLUSTER_CONF), retries=CLUSTER_RETRIES
    )
    cluster_candidates = BashOperator(task_id="cluster_candidates", bash_command=spark_submit("cluster_candidates.py"))
    load_cluster = BashOperator(
        task_id="load_cluster", bash_command=spark_submit("load_service_db.py", "--table", "cluster")
    )
    # 별칭 하나에 두 시장이 들어가므로 --market 없이 두 시장을 함께 색인한다(index_es.py)
    index_es = BashOperator(task_id="index_es", bash_command=spark_submit("index_es.py"))
    uploads >> silver
    chain(silver, *jobs, load, index_es)
    jobs[-1] >> fundamentals
    [load, fundamentals] >> load_fundamentals
    jobs[-1] >> recommend_score
    [load, recommend_score] >> load_recommend_score
    jobs[-1] >> cluster >> cluster_candidates
    [load, cluster_candidates] >> load_cluster
