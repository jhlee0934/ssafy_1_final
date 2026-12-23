"""DAG 공통 기본값과 명령 조립. DAG는 수집 스크립트와 spark-submit을 부르기만 한다(명세서 2.4)."""
import csv
from datetime import timedelta

import pipeline_log

# 명세서 2.4: 모든 태스크는 재시도 2회. 명세서 2.7: 실행마다 pipeline-log에 남긴다
DEFAULT_ARGS = {"retries": 2, "retry_delay": timedelta(minutes=5),
                "on_success_callback": pipeline_log.on_success, "on_failure_callback": pipeline_log.on_failure,
                "on_retry_callback": pipeline_log.on_retry}
# daily_kr과 daily_us가 밀려 함께 켜져도 태스크가 하나씩만 돌게 하는 슬롯 1개짜리 pool(명세서 2.4).
# airflow-init(infra/docker-compose.yml)이 만든다. pool이 없으면 태스크가 오류 없이 시작되지 않는다
DAILY_POOL = "daily_batch"
MARKETS = ("kr", "us")
MARKET_TZ = {"kr": "Asia/Seoul", "us": "America/New_York"}
COLLECT = "/opt/project/pipelines/collect"
STREAM = "/opt/project/pipelines/stream"
# raw 적재 dt(KST 날짜). 정기 실행은 logical_date가 회차 시작이라 회차가 끝나는 날(data_interval_end)이 된다.
# 손으로 돌리면 data_interval이 직전에 끝난 회차라 end가 전날일 수 있어, 실행 시각인 logical_date를 쓴다(bootstrap과 같은 규칙).
# 그래야 같은 날 bootstrap보다 dt가 앞서지 않아 '최근 dt가 이긴다'(설계 5.3)가 지켜진다. 이때 --changed-since(data_interval_start)는
# 한 회차 더 앞이라 더 많이 올릴 뿐 빠뜨리지 않는다. 실행 회차마다 값이 고정이라 재시도해도 같은 dt를 덮어쓴다.
RAW_DT = "{{ ([data_interval_end, logical_date] | max).in_timezone('Asia/Seoul') | ds }}"


def _calendar(market: str, when, calendar_dir: str) -> tuple[str, set[str]]:
    # 08:00 KST에 도는 daily_us는 뉴욕 시간으로 전날 저녁이라, 그 시장 시간대의 날짜로 본다
    day = when.in_timezone(MARKET_TZ[market]).date().isoformat()
    with open(f"{calendar_dir}/calendar_{market}.csv", encoding="utf-8") as f:
        return day, {r["date"] for r in csv.DictReader(f)}


def _calendar_ended(market: str, days: set[str]) -> ValueError:
    return ValueError(f"calendar_{market}.csv가 {max(days)}에서 끝난다. make_calendar.py로 기간을 늘린다")


def is_trading_day(market: str, when, calendar_dir: str = COLLECT) -> bool:
    day, days = _calendar(market, when, calendar_dir)
    # 캘린더가 끝난 뒤를 휴장일로 보면 오류 없이 매일 모든 태스크를 건너뛴다. 실패해야 make_calendar.py를 다시 돌릴 때인 줄 안다.
    if day > max(days):
        raise _calendar_ended(market, days)
    return day in days


def is_month_end_trading_day(market: str, when, calendar_dir: str = COLLECT) -> bool:
    """그달 마지막 거래일이면 True. 캘린더가 끝난 뒤는 is_trading_day처럼 실패한다."""
    day, days = _calendar(market, when, calendar_dir)
    # 캘린더 마지막 날이면 다음 거래일을 알 수 없다. 월말로 잘못 보지 않고 실패해 캘린더를 늘리게 한다
    if day >= max(days):
        raise _calendar_ended(market, days)
    return day in days and min(d for d in days if d > day)[:7] != day[:7]


# 명세서 2.4 quarterly_fin: 국내 정기보고서 제출 마감(사업보고서 3/31, 분기·반기 5/15·8/14·11/14) 다음 주.
# 미국 10-K·10-Q도 12월 결산이고 연장(NT)을 신청하지 않으면 늦어도 3/31, 5/15, 8/14, 11/14 마감이라 이 주 전에 나온다.
# 결산월이 다르거나 연장한 회사는 다음 분기 회차에 들어간다. (월, 시작일, 끝일)
FILING_WEEKS = ((4, 1, 7), (5, 16, 22), (8, 15, 21), (11, 15, 21))


def is_filing_week(when) -> bool:
    d = when.in_timezone("Asia/Seoul")
    return any(d.month == m and lo <= d.day <= hi for m, lo, hi in FILING_WEEKS)


def spark_submit(job: str, *args: str, local: bool = False, conf: dict[str, str] | None = None) -> str:
    # raw_upload.py는 호스트 data/를 읽어야 해서 이 컨테이너의 local 세션으로 돈다(워커는 data/를 보지 못한다)
    master = "" if local else "--master $SPARK_MASTER_URL --jars $JDBC_JAR "
    confs = "".join(f"--conf {k}={v} " for k, v in (conf or {}).items())
    return f"spark-submit {master}{confs}/opt/project/pipelines/spark/{job} {' '.join(args)}".rstrip()


# cluster.py는 두 시장 수익률 행렬을 driver의 numpy로 계산한다(cluster.py 머리말의 실행 예와 같은 값)
CLUSTER_CONF = {"spark.driver.memory": "4g"}
# 군집 실패는 더 늦은 분할이 있을 때의 안전장치나 의미 검사 통과 0개처럼 다시 돌려도 같은 결과라 재시도하지 않는다
CLUSTER_RETRIES = 0


def collect(script: str, *args: str) -> str:
    # 수집 스크립트는 같은 폴더의 common.py와 CSV를 상대 경로로 가져온다
    return f"cd {COLLECT} && python {script} {' '.join(args)}".rstrip()


def stream(script: str, *args: str) -> str:
    # 프로듀서는 같은 폴더의 streamlib.py를 상대 경로로 가져온다
    return f"cd {STREAM} && python {script} {' '.join(args)}".rstrip()
