"""매시 뉴스: 보유·관심 종목 기사 수집 → news 색인(명세서 2.4 hourly_news). 01시 회차만 전체 종목을 받는다."""
import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

from common import DEFAULT_ARGS, collect, spark_submit

# 명세서 2.2 호출 예산(하루 25,000회): 보유·관심 종목은 매시, 국내 나머지와 미국 상위 300은 하루 한 번(01시)
MODE = "{{ 'all' if data_interval_end.in_timezone('Asia/Seoul').hour == 1 else 'hot' }}"

# 뉴스는 주말·휴장일에도 나오므로 거래일 확인 없이 돈다
with DAG(
    dag_id="hourly_news",
    schedule="5 * * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    # 한 회차가 늦어져도 다음 회차와 겹쳐 같은 종목을 두 번 부르지 않게 한다
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["news"],
) as dag:
    # 재시도하지 않는다: 과반 실패는 키·한도·네트워크 문제라 바로 다시 불러도 대개 또 실패하고, 01시 전체 회차는
    # 재시도마다 약 2,900회를 처음부터 다시 써 하루 예산의 3분의 1을 넘길 수 있다. 보유·관심 종목은 다음 회차(1시간 뒤)가 받는다
    news = BashOperator(task_id="news_naver", bash_command=collect("news_naver.py", MODE), retries=0)
    index_news = BashOperator(task_id="index_news", bash_command=spark_submit("index_es.py", "news", local=True))
    news >> index_news
