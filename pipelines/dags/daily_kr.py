"""국내 일일 배치: 휴장일 확인 → 수집(증분) → HDFS raw → silver → 피처 → 예측 → 위험 점수 → 서비스 DB → 검색 색인
(명세서 2.4, 설계 5.5·5.7)."""
import pendulum
from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator
from airflow.operators.python import ShortCircuitOperator

from common import DEFAULT_ARGS, RAW_DT, collect, is_trading_day, spark_submit

# 18:30 KST: 장 마감(15:30) 뒤 KIS 일봉이 확정된 다음. 이 회차의 data_interval_end가 그날 18:30이라 그날을 거래일로 본다.
with DAG(
    dag_id="daily_kr",
    schedule="30 18 * * 1-5",
    start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Seoul"),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["batch"],
) as dag:
    trading_day = ShortCircuitOperator(
        task_id="trading_day",
        python_callable=lambda data_interval_end, **_: is_trading_day("kr", data_interval_end),
    )
    kis_update = BashOperator(task_id="kis_update", bash_command=collect("kis_prices.py", "update", "kr", "kr_etf"))
    kr_ecos = BashOperator(task_id="kr_ecos", bash_command=collect("kr_ecos.py"))
    # disclosures 끝에 events()가 같이 돌아 events_dilution.csv도 새로 만든다
    kr_dart = BashOperator(task_id="kr_dart", bash_command=collect("kr_dart.py", "disclosures"))
    raw_upload = BashOperator(
        task_id="raw_upload",
        # 직전 정기 회차 뒤에 바뀐 파일만 올린다
        bash_command=spark_submit(
            "raw_upload.py", "--market", "kr", "--dt", RAW_DT,
            "--changed-since", "{{ data_interval_start.isoformat() }}", local=True,
        ),
    )
    # silver의 instrument와 캘린더 적재가 HDFS ref의 가장 최근 dt를 읽는다. 분류표를 고치면 다음 회차에 반영되게 매번 올린다
    raw_upload_ref = BashOperator(
        task_id="raw_upload_ref", bash_command=spark_submit("raw_upload.py", "--ref", "--dt", RAW_DT, local=True)
    )
    silver = BashOperator(task_id="silver", bash_command=spark_submit("silver.py", "--market", "kr"))
    # train은 돌지 않는다: 계수는 bootstrap이나 monthly_train에서만 바뀐다(설계 7절)
    jobs = [
        BashOperator(task_id=job, bash_command=spark_submit(f"{job}.py", "--market", "kr"))
        for job in ("features", "predict", "risk_score")
    ]
    load = BashOperator(task_id="load_service_db", bash_command=spark_submit("load_service_db.py", "--market", "kr"))
    # 별칭 하나에 두 시장이 들어가므로 --market 없이 두 시장을 함께 색인한다(index_es.py)
    index_es = BashOperator(task_id="index_es", bash_command=spark_submit("index_es.py"))

    chain(trading_day, kis_update, kr_ecos, kr_dart, raw_upload, raw_upload_ref, silver, *jobs, load, index_es)
