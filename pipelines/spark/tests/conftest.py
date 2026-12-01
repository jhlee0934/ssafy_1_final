import os
import sys
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# common은 import할 때 HDFS_URL을 읽는다. 컨테이너 밖이나 값이 없는 셸에서도 test_common이 import되게 한다
os.environ.setdefault("HDFS_URL", "file:///tmp")


@pytest.fixture(scope="session")
def spark():
    s = (
        SparkSession.builder.master("local[1]")
        .appName("tests")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    yield s
    s.stop()


def write_raw(tmp_path, market, source, dt, name, text):
    d = tmp_path / market / source / f"dt={dt}"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text, encoding="utf-8")


def raw_root(tmp_path) -> str:
    return tmp_path.as_uri()


def write_ref(tmp_path, dt, name, text):
    # 분류표·매핑표는 시장 폴더 밖 {RAW}/ref/dt=…/ 에 올라간다
    d = tmp_path / "ref" / f"dt={dt}"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(text, encoding="utf-8")
