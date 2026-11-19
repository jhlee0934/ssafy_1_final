"""DAG 공통 기본값과 명령 조립. DAG는 수집 스크립트와 spark-submit을 부르기만 한다(명세서 2.4)."""
from datetime import timedelta

# 명세서 2.4: 모든 태스크는 재시도 2회
DEFAULT_ARGS = {"retries": 2, "retry_delay": timedelta(minutes=5)}
MARKETS = ("kr", "us")


def spark_submit(job: str, *args: str, local: bool = False) -> str:
    # raw_upload.py는 호스트 data/를 읽어야 해서 이 컨테이너의 local 세션으로 돈다(워커는 data/를 보지 못한다)
    master = "" if local else "--master $SPARK_MASTER_URL --jars $JDBC_JAR "
    return f"spark-submit {master}/opt/project/pipelines/spark/{job} {' '.join(args)}".rstrip()


def collect(script: str, *args: str) -> str:
    # 수집 스크립트는 같은 폴더의 common.py와 CSV를 상대 경로로 가져온다
    return f"cd /opt/project/pipelines/collect && python {script} {' '.join(args)}".rstrip()
