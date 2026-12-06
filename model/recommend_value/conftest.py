import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
# 서비스 점수·백테스트와 같은 함수를 쓰려고 pipelines/spark와 model/recommend_backtest를 가져온다
sys.path.insert(0, str(HERE.parents[1] / "pipelines" / "spark"))
sys.path.insert(0, str(HERE.parent / "recommend_backtest"))
os.environ.setdefault("HDFS_URL", "file:///tmp")


@pytest.fixture(scope="session")
def spark():
    from pyspark.sql import SparkSession

    s = (
        SparkSession.builder.master("local[1]")
        .appName("tests")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    yield s
    s.stop()
