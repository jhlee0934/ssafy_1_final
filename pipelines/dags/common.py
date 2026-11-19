"""DAG 공통 기본값과 명령 조립. DAG는 수집 스크립트와 spark-submit을 부르기만 한다(명세서 2.4)."""
import csv
from datetime import timedelta

# 명세서 2.4: 모든 태스크는 재시도 2회
DEFAULT_ARGS = {"retries": 2, "retry_delay": timedelta(minutes=5)}
MARKETS = ("kr", "us")
MARKET_TZ = {"kr": "Asia/Seoul", "us": "America/New_York"}
COLLECT = "/opt/project/pipelines/collect"
# raw 적재 dt는 실행 회차가 끝나는 날의 KST 날짜다. bootstrap(logical_date의 KST 날짜)보다 앞서지 않아 '최근 dt가 이긴다'가 지켜진다.
RAW_DT = "{{ data_interval_end.in_timezone('Asia/Seoul') | ds }}"


def is_trading_day(market: str, when, calendar_dir: str = COLLECT) -> bool:
    # 08:00 KST에 도는 daily_us는 뉴욕 시간으로 전날 저녁이라, 그 시장 시간대의 날짜로 본다
    day = when.in_timezone(MARKET_TZ[market]).date().isoformat()
    with open(f"{calendar_dir}/calendar_{market}.csv", encoding="utf-8") as f:
        days = {r["date"] for r in csv.DictReader(f)}
    # 캘린더가 끝난 뒤를 휴장일로 보면 오류 없이 매일 모든 태스크를 건너뛴다. 실패해야 make_calendar.py를 다시 돌릴 때인 줄 안다.
    if day > max(days):
        raise ValueError(f"calendar_{market}.csv가 {max(days)}에서 끝난다. make_calendar.py로 기간을 늘린다")
    return day in days


def spark_submit(job: str, *args: str, local: bool = False) -> str:
    # raw_upload.py는 호스트 data/를 읽어야 해서 이 컨테이너의 local 세션으로 돈다(워커는 data/를 보지 못한다)
    master = "" if local else "--master $SPARK_MASTER_URL --jars $JDBC_JAR "
    return f"spark-submit {master}/opt/project/pipelines/spark/{job} {' '.join(args)}".rstrip()


def collect(script: str, *args: str) -> str:
    # 수집 스크립트는 같은 폴더의 common.py와 CSV를 상대 경로로 가져온다
    return f"cd {COLLECT} && python {script} {' '.join(args)}".rstrip()
