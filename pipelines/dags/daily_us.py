"""미국 일일 배치: 휴장일 확인 → 수집(증분) → HDFS raw → silver → 피처 → 예측 → 위험 점수 → 서비스 DB → 검색 색인
(명세서 2.4, 설계 5.5·5.7)."""
import pendulum
from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator
from airflow.operators.python import ShortCircuitOperator

from common import DAILY_POOL, DEFAULT_ARGS, RAW_DT, collect, is_trading_day, spark_submit, stream

# 화~토 08:00 KST: 뉴욕 장 마감(16:00 ET) 뒤. data_interval_end가 뉴욕 시간으로 전날 저녁이라 그날을 미국 거래일로 본다.
with DAG(
    dag_id="daily_us",
    schedule="0 8 * * 2-6",
    start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Seoul"),
    catchup=False,
    # 밀린 회차가 겹치면 같은 데이터를 동시에 덮어쓰고 메모리가 몰려 Docker VM이 멈춘다(명세서 2.4)
    max_active_runs=1,
    default_args={**DEFAULT_ARGS, "pool": DAILY_POOL},
    tags=["batch"],
) as dag:
    trading_day = ShortCircuitOperator(
        task_id="trading_day",
        python_callable=lambda data_interval_end, **_: is_trading_day("us", data_interval_end),
    )
    kis_update = BashOperator(task_id="kis_update", bash_command=collect("kis_prices.py", "update", "us", "us_etf"))
    us_fred = BashOperator(task_id="us_fred", bash_command=collect("us_fred.py"))
    us_sec = BashOperator(task_id="us_sec", bash_command=collect("us_sec.py", "daily"))
    raw_upload = BashOperator(
        task_id="raw_upload",
        bash_command=spark_submit(
            "raw_upload.py", "--market", "us", "--dt", RAW_DT,
            "--changed-since", "{{ data_interval_start.isoformat() }}", local=True,
        ),
    )
    # silver의 instrument와 캘린더 적재가 HDFS ref의 가장 최근 dt를 읽는다. 분류표를 고치면 다음 회차에 반영되게 매번 올린다
    raw_upload_ref = BashOperator(
        task_id="raw_upload_ref", bash_command=spark_submit("raw_upload.py", "--ref", "--dt", RAW_DT, local=True)
    )
    silver = BashOperator(task_id="silver", bash_command=spark_submit("silver.py", "--market", "us"))
    # train은 돌지 않는다: 계수는 bootstrap이나 monthly_train에서만 바뀐다(설계 7절)
    jobs = [
        BashOperator(task_id=job, bash_command=spark_submit(f"{job}.py", "--market", "us"))
        for job in ("features", "predict", "risk_score")
    ]
    load = BashOperator(task_id="load_service_db", bash_command=spark_submit("load_service_db.py", "--market", "us"))
    # 가격 수준 카드는 부가 기능이라 곁가지로 둔다: 실패해도 위험 점수 적재·색인을 막지 않는다.
    # 적재는 batch_instrument의 새 종목이 먼저 들어간 뒤(load_service_db 다음)여야 조인에서 빠지지 않는다
    fundamentals = BashOperator(task_id="fundamentals", bash_command=spark_submit("fundamentals.py", "--market", "us"))
    load_fundamentals = BashOperator(
        task_id="load_fundamentals", bash_command=spark_submit("load_service_db.py", "--market", "us", "--table", "fundamentals")
    )
    # 추천 점수도 부가 기능이라 같은 모양의 곁가지로 둔다(설계 docs/superpowers/specs/2026-12-04-recommendation-score-design.md 7절)
    recommend_score = BashOperator(task_id="recommend_score", bash_command=spark_submit("recommend_score.py", "--market", "us"))
    load_recommend_score = BashOperator(
        task_id="load_recommend_score",
        bash_command=spark_submit("load_service_db.py", "--market", "us", "--table", "recommend_score"),
    )
    # 별칭 하나에 두 시장이 들어가므로 --market 없이 두 시장을 함께 색인한다(index_es.py).
    # 하루 한 번 여기서만 돈다: 두 DAG가 같은 별칭을 동시에 색인하면 한쪽 정리 단계가 다른 쪽 새 색인을 지울 수 있고,
    # 거래대금 순위·상장 종목은 하루 사이에 크게 바뀌지 않는다(국내 순위는 다음 날 아침 반영)
    index_es = BashOperator(task_id="index_es", bash_command=spark_submit("index_es.py"))

    chain(trading_day, kis_update, us_fred, us_sec, raw_upload, raw_upload_ref, silver, *jobs, load, index_es)
    jobs[-1] >> fundamentals
    [load, fundamentals] >> load_fundamentals
    # 시장 심리 지수(명세서 3.10)도 부가 기능이라 곁가지다. batch_instrument와 조인하지 않아 load_service_db를 기다리지 않는다.
    # silver 바로 뒤에 두면 본 체인(features·predict·risk_score)과 Spark 자원을 다퉈 위험 점수 적재가 늦어지므로 다른 곁가지처럼 risk_score 뒤에 둔다
    market_sentiment = BashOperator(task_id="market_sentiment", bash_command=spark_submit("market_sentiment.py", "--market", "us"))
    load_market_sentiment = BashOperator(
        task_id="load_market_sentiment",
        bash_command=spark_submit("load_service_db.py", "--market", "us", "--table", "market_sentiment"),
    )

    # 공시 색인(명세서 2.7, 4.4 피드)은 서비스 DB 공시가 실린 뒤 바뀐 것만 넣는다. 곁가지라 실패해도 종목 색인을 막지 않는다.
    # 국내 공시도 함께 넣는다: daily_kr이 전날 저녁 싣고, 별칭을 두 DAG가 동시에 바꾸지 않게 여기서만 돈다
    index_disclosure = BashOperator(
        task_id="index_disclosure", bash_command=spark_submit("index_es.py", "disclosure", local=True)
    )
    load >> index_disclosure

    jobs[-1] >> recommend_score
    [load, recommend_score] >> load_recommend_score
    jobs[-1] >> market_sentiment >> load_market_sentiment
    # 종목별 예측 변동성을 실시간 경로로 보낸다(명세서 2.4·2.6). 곁가지다: realtime 프로필(kafka)이 꺼진 날
    # 접속 실패가 본 체인과 index_es를 막지 않게 한다
    publish_ref = BashOperator(task_id="publish_ref", bash_command=spark_submit("publish_ref.py", "--market", "us"))
    load >> publish_ref
    # 미국 새 공시를 알림 경로로 보낸다(명세서 2.6). batch_disclosure에 새로 들어온 행을 읽으므로 load_service_db 뒤다.
    # publish_ref와 같은 이유로 곁가지다
    sec_publish = BashOperator(task_id="sec_publish", bash_command=stream("sec_publish.py"))
    load >> sec_publish
