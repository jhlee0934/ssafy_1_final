"""분기 재무: 국내·미국 재무와 현재가 스냅샷 → HDFS raw → silver → 가격 수준 지표 → 서비스 DB (명세서 2.4)."""
import pendulum
from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator
from airflow.operators.python import ShortCircuitOperator

from common import DEFAULT_ARGS, MARKETS, RAW_DT, collect, is_filing_week, spark_submit

# 매주 일요일 18:00 KST에 깨어나 분기 공시 마감 다음 주(FILING_WEEKS)에만 돈다. 7일 창마다 일요일이 하나라 분기에 한 번이다.
# 일요일인 까닭: kis_quotes는 장중이면 멈추고(현재가가 종가가 아니다), 평일 저녁은 daily_kr(18:30)이 silver를 덮어쓴다.
# 같은 첫 일요일의 monthly_cluster(10:00)·monthly_train(13:00)이 끝난 뒤가 되도록 18:00에 둔다.
# 손으로 누른 회차는 날짜와 상관없이 돈다(monthly_etf와 같은 규칙)
with DAG(
    dag_id="quarterly_fin",
    schedule="0 18 * * 0",
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["batch"],
) as dag:
    filing_week = ShortCircuitOperator(
        task_id="filing_week",
        python_callable=lambda data_interval_end, dag_run, **_: (
            dag_run.run_type == "manual" or is_filing_week(data_interval_end)),
    )
    # 수집은 출처가 달라(DART, SEC) 나란히 돌지만, silver 이후는 두 시장이 다 올라와야 돈다(us_sec가 재시도까지 실패하면
    # 국내 fundamentals도 이번 회차에 갱신되지 않는다. 손으로 다시 돌리면 된다).
    # us_sec에는 재무만 받는 모드가 없다: download가 재무(companyfacts)와 공시 이력 zip을 함께 받는다
    kr_dart = BashOperator(task_id="kr_dart", bash_command=collect("kr_dart.py", "financials"))
    us_sec = BashOperator(task_id="us_sec", bash_command=collect("us_sec.py", "all"))
    quotes = [BashOperator(task_id=f"kis_quotes_{m}", bash_command=collect("kis_quotes.py", m)) for m in MARKETS]
    # 명세서 표에는 없지만 silver가 HDFS raw를 읽으므로 이번 회차에 받은 파일을 올린다.
    # 이 회차가 깨어난 시각 뒤에 바뀐 파일만: 일간 DAG가 매일 다시 쓰는 일봉 수천 개를 또 올리지 않는다.
    # dag_run.start_date를 쓰지 않는다: 실패한 태스크를 Clear하면 그 시각이 새로 바뀌어 이미 받은 파일을 0개로 건너뛴다
    uploads = [
        BashOperator(
            task_id=f"raw_upload_{m}",
            bash_command=spark_submit("raw_upload.py", "--market", m, "--dt", RAW_DT,
                                      "--changed-since", "{{ ([data_interval_end, logical_date] | max).isoformat() }}", local=True),
        )
        for m in MARKETS
    ]
    silver = BashOperator(task_id="silver", bash_command=spark_submit("silver.py"))
    fundamentals = BashOperator(task_id="fundamentals", bash_command=spark_submit("fundamentals.py"))
    load = BashOperator(
        task_id="load_fundamentals", bash_command=spark_submit("load_service_db.py", "--table", "fundamentals")
    )
    filing_week >> [kr_dart, us_sec]
    kr_dart >> quotes[0]
    us_sec >> quotes[1]
    chain(quotes, uploads)
    chain(uploads, silver, fundamentals, load)
