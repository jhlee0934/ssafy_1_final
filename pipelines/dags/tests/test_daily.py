import re
import sys
from pathlib import Path

import pendulum
import pytest
from airflow.models import DagBag
from airflow.timetables.base import DataInterval, TimeRestriction

DAGS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DAGS))

from common import DAILY_POOL, RAW_DT  # noqa: E402

KST = "Asia/Seoul"

ORDER = {
    "daily_kr": ["trading_day", "kis_update", "kr_ecos", "kr_dart", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db"],
    "daily_us": ["trading_day", "kis_update", "us_fred", "us_sec", "raw_upload", "raw_upload_ref", "silver",
                 "features", "predict", "risk_score", "load_service_db", "index_es"],
}
# 곁가지: 실패해도 위험 점수 적재(본 체인)를 막지 않는다
FUND_SIDE = {"fundamentals": {"risk_score"}, "load_fundamentals": {"load_service_db", "fundamentals"},
             "recommend_score": {"risk_score"}, "load_recommend_score": {"load_service_db", "recommend_score"},
             # 시장 심리 지수는 batch_instrument와 조인하지 않아 load_service_db를 기다리지 않는다.
             # silver 바로 뒤에 두면 본 체인(features·predict·risk_score)과 Spark 자원을 다툰다
             "market_sentiment": {"risk_score"}, "load_market_sentiment": {"market_sentiment"},
             # realtime 프로필이 꺼진 날 Kafka 접속 실패가 본 체인과 index_es를 막지 않는다
             "publish_ref": {"load_service_db"}}
# 미국 공시는 batch_disclosure에 적재된 새 행을 보낸다(국내는 dart_poll이 장중에 보낸다).
# 공시 색인은 하루 한 번 daily_us에서만, 서비스 DB 공시가 실린 뒤(load_service_db) 다시 만든다
SIDE = {"daily_kr": {"kr_fsc": {"kr_dart"}, **FUND_SIDE},
        "daily_us": {**FUND_SIDE, "sec_publish": {"load_service_db"}, "index_disclosure": {"load_service_db"}}}
SIDE_LOADS = {"load_fundamentals", "load_recommend_score", "load_market_sentiment"}


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(DAGS), include_examples=False)


@pytest.mark.parametrize("dag_id,cron", [("daily_kr", "30 18 * * 1-5"), ("daily_us", "0 8 * * 2-6")])
def test_schedule_in_kst(bag, dag_id, cron):
    dag = bag.dags[dag_id]
    assert dag.timetable.summary == cron and str(dag.timezone) == "Asia/Seoul" and dag.catchup is False
    assert dag.max_active_runs == 1


def test_daily_kr_has_no_flow_collection(bag):
    # 국내 수급은 추천 점수에 넣지 않기로 했다(12/06). 실험 재현은 kis_flow.py를 손으로 돌린다
    assert "kis_flow" not in bag.dags["daily_kr"].task_ids


@pytest.mark.parametrize("dag_id", ORDER)
def test_chain_and_retries(bag, dag_id):
    dag = bag.dags[dag_id]
    ids = ORDER[dag_id]
    assert len(dag.tasks) == len(ids) + len(SIDE[dag_id])
    for up, down in zip(ids, ids[1:]):
        assert dag.get_task(down).upstream_task_ids == {up}
    for task, ups in SIDE[dag_id].items():
        assert dag.get_task(task).upstream_task_ids == ups and not dag.get_task(task).downstream_task_ids - SIDE_LOADS
    for table in ("fundamentals", "recommend_score", "market_sentiment"):
        assert dag.get_task(f"load_{table}").bash_command.endswith(f"load_service_db.py --market {dag_id[-2:]} --table {table}")
    for job in ("recommend_score", "market_sentiment", "publish_ref"):
        assert dag.get_task(job).bash_command.endswith(f"{job}.py --market {dag_id[-2:]}")
    assert all(t.retries == 2 and t.pool == DAILY_POOL for t in dag.tasks)


def test_us_new_disclosures_go_to_kafka(bag):
    assert bag.dags["daily_us"].get_task("sec_publish").bash_command == (
        "cd /opt/project/pipelines/stream && python sec_publish.py")
    assert "sec_publish" not in bag.dags["daily_kr"].task_ids


def test_disclosure_index_runs_locally(bag):
    # 서비스 DB를 psycopg2로 읽어 드라이버에서 바로 색인한다. Spark 워커는 쓰지 않는다
    assert bag.dags["daily_us"].get_task("index_disclosure").bash_command == (
        "spark-submit /opt/project/pipelines/spark/index_es.py disclosure")


@pytest.mark.parametrize("dag_id,market", [("daily_kr", "kr"), ("daily_us", "us")])
def test_model_jobs_take_own_market(bag, dag_id, market):
    # --market이 빠져도 오류 없이 두 시장을 다 돌아, 그날 수집하지 않은 시장의 gold까지 덮어쓴다
    dag = bag.dags[dag_id]
    for job in ("features", "predict", "risk_score"):
        assert dag.get_task(job).bash_command == (
            "spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR "
            f"/opt/project/pipelines/spark/{job}.py --market {market}"
        )
    assert "train" not in dag.task_ids


def test_raw_upload_dt_and_changed_since(bag):
    cmd = bag.dags["daily_us"].get_task("raw_upload").bash_command
    assert f"--market us --dt {RAW_DT}" in cmd
    assert "--changed-since {{ data_interval_start.isoformat() }}" in cmd
    # 증분: --full 없이 돈다
    assert "--full" not in bag.dags["daily_kr"].get_task("load_service_db").bash_command


def _dt(dag, task_id, **ctx) -> str:
    cmd = dag.get_template_env().from_string(dag.get_task(task_id).bash_command).render(**ctx)
    return re.search(r"--dt (\S+)", cmd).group(1)


def _kst(*args):
    return pendulum.datetime(2026, 11, *args, tz=KST)


@pytest.mark.parametrize("dag_id,run_at", [("daily_kr", _kst(20, 15, 0)), ("daily_us", _kst(20, 7, 0))])
def test_manual_run_after_bootstrap_keeps_dt(bag, dag_id, run_at):
    # 금 06:00 KST(UTC로는 전날) bootstrap 뒤, 그날 정기 시각 전에 손으로 돌린다
    boot_at = _kst(20, 6, 0).in_timezone("UTC")
    boot_dt = _dt(bag.dags["bootstrap"], "raw_upload_kr", logical_date=boot_at)
    dag = bag.dags[dag_id]
    # Airflow 2.10 수동 실행: logical_date는 실행 시각, data_interval은 직전에 끝난 회차
    run_at = run_at.in_timezone("UTC")
    iv = dag.timetable.infer_manual_data_interval(run_after=run_at)
    assert iv.end.in_timezone(KST).date().isoformat() == "2026-11-19"  # 고치기 전에는 이 날짜가 dt였다
    ctx = {"logical_date": run_at, "data_interval_start": iv.start, "data_interval_end": iv.end}
    assert boot_dt == "2026-11-20"
    assert _dt(dag, "raw_upload", **ctx) == _dt(dag, "raw_upload_ref", **ctx) == boot_dt


# 직전 정기 회차(수→목)가 있을 때 다음 회차(목→금)의 dt
@pytest.mark.parametrize("dag_id,last", [
    ("daily_kr", DataInterval(_kst(18, 18, 30), _kst(19, 18, 30))),
    ("daily_us", DataInterval(_kst(18, 8, 0), _kst(19, 8, 0))),
])
def test_scheduled_run_dt_is_interval_end_day(bag, dag_id, last):
    dag = bag.dags[dag_id]
    info = dag.timetable.next_dagrun_info(
        last_automated_data_interval=last,
        # catchup=False면 _skip_to_latest가 now()를 기준으로 삼아 결과가 오늘 날짜에 따라 바뀐다
        restriction=TimeRestriction(earliest=dag.start_date, latest=None, catchup=True),
    )
    assert info.data_interval.end.in_timezone(KST).date().isoformat() == "2026-11-20"
    ctx = {"logical_date": info.logical_date, "data_interval_start": info.data_interval.start,
           "data_interval_end": info.data_interval.end}
    assert _dt(dag, "raw_upload", **ctx) == _dt(dag, "raw_upload_ref", **ctx) == "2026-11-20"


@pytest.mark.parametrize("end,month", [(_kst(2, 18, 30).add(months=1), "202611"), (_kst(20, 18, 30), "202611"),
                                       (_kst(20, 18, 30).add(months=1), "202612")])
def test_kr_fsc_rechecks_last_month_early_in_month(bag, end, month):
    # fsc는 하루 늦게 올라와 지난달 마지막 거래일이 다음 달 초 회차에야 들어온다. 이미 찬 달은 kr_fsc가 건너뛴다
    dag = bag.dags["daily_kr"]
    cmd = dag.get_template_env().from_string(dag.get_task("kr_fsc").bash_command).render(data_interval_end=end)
    assert cmd.endswith(f"kr_fsc.py {month}")


def test_kr_raw_upload_looks_back_over_holidays(bag):
    # kr_fsc는 곁가지라 raw_upload 뒤에 파일을 바꾼다. 그다음 회차들이 연휴로 건너뛰어도 그 파일이 올라가게 넉넉히 되돌아본다
    dag = bag.dags["daily_kr"]
    cmd = dag.get_template_env().from_string(dag.get_task("raw_upload").bash_command).render(
        data_interval_start=_kst(20, 18, 30), data_interval_end=_kst(23, 18, 30), logical_date=_kst(20, 18, 30))
    assert "--changed-since 2026-11-06T18:30:00+09:00" in cmd
