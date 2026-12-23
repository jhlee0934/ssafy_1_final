"""국내 일일 배치: 휴장일 확인 → 수집(증분) → HDFS raw → silver → 피처 → 예측 → 위험 점수 → 서비스 DB
(명세서 2.4, 설계 5.5·5.7)."""
import pendulum
from airflow import DAG
from airflow.models.baseoperator import chain
from airflow.operators.bash import BashOperator
from airflow.operators.python import ShortCircuitOperator

from common import DAILY_POOL, DEFAULT_ARGS, RAW_DT, collect, is_trading_day, spark_submit

# 18:30 KST: 장 마감(15:30) 뒤 KIS 일봉이 확정된 다음. 이 회차의 data_interval_end가 그날 18:30이라 그날을 거래일로 본다.
with DAG(
    dag_id="daily_kr",
    schedule="30 18 * * 1-5",
    start_date=pendulum.datetime(2026, 11, 1, tz="Asia/Seoul"),
    catchup=False,
    # 밀린 회차가 겹치면 같은 데이터를 동시에 덮어쓰고 메모리가 몰려 Docker VM이 멈춘다(명세서 2.4)
    max_active_runs=1,
    default_args={**DEFAULT_ARGS, "pool": DAILY_POOL},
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
    # 상장주식수·시가총액(명세서 2.2). 월 파일이라 7일 전이 속한 달부터 다시 받는다: 그날 값은 다음 영업일 오후에 올라와
    # 하루 늦어서, 지난달 마지막 거래일은 다음 달 초 회차에야 들어온다. 이미 다 찬 달은 kr_fsc.py가 건너뛴다.
    # data.go.kr 장애가 일봉 반영을 막지 않게 곁가지로 둔다. 받은 파일은 다음 회차 raw_upload(--changed-since)가 올린다
    kr_fsc = BashOperator(
        task_id="kr_fsc",
        bash_command=collect("kr_fsc.py", "{{ data_interval_end.in_timezone('Asia/Seoul').subtract(days=7).strftime('%Y%m') }}"),
    )
    raw_upload = BashOperator(
        task_id="raw_upload",
        # 직전 정기 회차 뒤에 바뀐 파일을 올리되 14일을 되돌아본다: 곁가지 kr_fsc는 raw_upload 뒤에 월 파일을 바꾸므로,
        # 그다음 회차들이 연휴로 건너뛰면 data_interval_start가 그 뒤로 밀려 지난달 완성본이 영영 안 올라간다
        bash_command=spark_submit(
            "raw_upload.py", "--market", "kr", "--dt", RAW_DT,
            "--changed-since", "{{ data_interval_start.subtract(days=14).isoformat() }}", local=True,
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
    # 가격 수준 카드는 부가 기능이라 곁가지로 둔다: 실패해도 위험 점수 적재를 막지 않는다.
    # 적재는 batch_instrument의 새 종목이 먼저 들어간 뒤(load_service_db 다음)여야 조인에서 빠지지 않는다
    fundamentals = BashOperator(task_id="fundamentals", bash_command=spark_submit("fundamentals.py", "--market", "kr"))
    load_fundamentals = BashOperator(
        task_id="load_fundamentals", bash_command=spark_submit("load_service_db.py", "--market", "kr", "--table", "fundamentals")
    )
    # 추천 점수도 부가 기능이라 같은 모양의 곁가지로 둔다(설계 docs/superpowers/specs/2026-12-04-recommendation-score-design.md 7절)
    recommend_score = BashOperator(task_id="recommend_score", bash_command=spark_submit("recommend_score.py", "--market", "kr"))
    load_recommend_score = BashOperator(
        task_id="load_recommend_score",
        bash_command=spark_submit("load_service_db.py", "--market", "kr", "--table", "recommend_score"),
    )
    # 검색 색인(index_es)은 하루 한 번 daily_us에서 두 시장을 함께 만든다(명세서 2.5)

    chain(trading_day, kis_update, kr_ecos, kr_dart, raw_upload, raw_upload_ref, silver, *jobs, load)
    jobs[-1] >> fundamentals
    [load, fundamentals] >> load_fundamentals
    # 시장 심리 지수(명세서 3.10)도 부가 기능이라 곁가지다. batch_instrument와 조인하지 않아 load_service_db를 기다리지 않는다.
    # silver 바로 뒤에 두면 본 체인(features·predict·risk_score)과 Spark 자원을 다퉈 위험 점수 적재가 늦어지므로 다른 곁가지처럼 risk_score 뒤에 둔다
    market_sentiment = BashOperator(task_id="market_sentiment", bash_command=spark_submit("market_sentiment.py", "--market", "kr"))
    load_market_sentiment = BashOperator(
        task_id="load_market_sentiment",
        bash_command=spark_submit("load_service_db.py", "--market", "kr", "--table", "market_sentiment"),
    )

    jobs[-1] >> recommend_score
    [load, recommend_score] >> load_recommend_score
    jobs[-1] >> market_sentiment >> load_market_sentiment
    kr_dart >> kr_fsc
    # 종목별 예측 변동성을 실시간 경로로 보낸다(명세서 2.4·2.6). 곁가지다: realtime 프로필(kafka)이 꺼진 날
    # 접속 실패가 본 체인을 막지 않게 한다
    publish_ref = BashOperator(task_id="publish_ref", bash_command=spark_submit("publish_ref.py", "--market", "kr"))
    load >> publish_ref
