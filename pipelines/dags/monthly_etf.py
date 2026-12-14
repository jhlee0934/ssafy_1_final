"""월간 ETF 구성종목 스냅샷: 매월 마지막 거래일 장 마감 뒤 두 시장 ETF 구성종목·비중을 받는다(명세서 2.2)."""
import pendulum
from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator
from airflow.operators.python import ShortCircuitOperator

from common import DEFAULT_ARGS, collect, is_month_end_trading_day

# 지수 정기변경(KOSPI200 6·12월 둘째 목요일 다음 날, S&P 분기 셋째 금요일 마감 뒤)이 반영된 뒤 받으려고 월말에 둔다.
# 월말 날짜는 cron으로 정할 수 없어 평일에 깨어나 국내 캘린더로 거른다. 19:00 KST는 18:30에 시작하는
# daily_kr의 kis_update(약 10분)와 KIS 한도를 나눠 쓰지 않으려고 뒤로 미룬 시각이다.
# 손으로 누른 회차는 월말이 아니어도 돈다(그날 스냅샷을 바로 받고 싶을 때).
# 미국 N-PORT는 공시가 2~3개월 늦어 받는 날짜와 상관없이 그때까지 공개된 최신 기준일을 받는다
with DAG(
    dag_id="monthly_etf",
    schedule="0 19 * * 1-5",
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["batch"],
) as dag:
    month_end = ShortCircuitOperator(
        task_id="month_end",
        python_callable=lambda data_interval_end, dag_run, **_: (
            dag_run.run_type == "manual" or is_month_end_trading_day("kr", data_interval_end)),
    )
    kr = BashOperator(task_id="etf_holdings_kr", bash_command=collect("etf_holdings.py", "kr"))
    us = BashOperator(task_id="etf_holdings_us", bash_command=collect("etf_holdings.py", "us"))
    # 두 시장은 출처가 달라(KIS, SEC) 한쪽 실패가 다른 쪽을 막지 않게 나란히 둔다
    chain(month_end, [kr, us])
