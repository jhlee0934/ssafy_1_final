"""Spark 잡 공통: 세션, 레이크 경로, 서비스 DB 접속 정보."""
import os

from pyspark.sql import SparkSession

HDFS_URL = os.environ["HDFS_URL"]
RAW = f"{HDFS_URL}/lake/raw"
TICK = f"{HDFS_URL}/lake/tick"
SILVER = f"{HDFS_URL}/lake/silver"
GOLD = f"{HDFS_URL}/lake/gold"
MODEL = f"{HDFS_URL}/lake/model"


def get_spark(app: str) -> SparkSession:
    # master는 여기서 정하지 않는다. spark-submit의 --master(클러스터)나 호출하는 쪽(local)이 정한다.
    return SparkSession.builder.appName(app).getOrCreate()


def latest_partition(spark: SparkSession, path: str, key: str = "as_of", require: str | None = None,
                     before: str | None = None) -> str | None:
    """path 바로 아래 key=… 폴더 중 가장 큰 값. require(예: "market=kr")를 주면 그 하위 폴더가 있는 것만 본다.
    before를 주면 그보다 작은 값만 본다(직전 군집 찾기).

    쓰기를 마친 폴더(_SUCCESS가 있는 곳)만 센다.
    """
    jpath = spark._jvm.org.apache.hadoop.fs.Path(path)
    fs = jpath.getFileSystem(spark._jsc.hadoopConfiguration())
    if not fs.exists(jpath):
        return None
    prefix = f"{key}="
    values = [
        s.getPath().getName()[len(prefix):]
        for s in fs.listStatus(jpath)
        if s.isDirectory() and s.getPath().getName().startswith(prefix)
        # Spark가 쓰다 죽으면 폴더만 남는다. 반쯤 쓴 파티션을 최신으로 고르지 않게 _SUCCESS를 본다
        and fs.exists(spark._jvm.org.apache.hadoop.fs.Path(s.getPath(), f"{require}/_SUCCESS" if require else "_SUCCESS"))
    ]
    # 값이 YYYY-MM-DD라 문자열 비교가 날짜 비교다
    return max((v for v in values if before is None or v < before), default=None)


def gold_as_of(spark: SparkSession, table: str, market: str, as_of: str | None) -> str | None:
    """gold 표에서 읽을 as_of. 맞는 경로가 없으면 None이고, 로더는 실패하지 않고 건너뛴다(설계 5.6)."""
    if as_of is None:
        # 두 시장의 최신 거래일은 흔히 하루씩 달라서 그 시장 폴더가 있는 as_of만 본다
        return latest_partition(spark, f"{GOLD}/{table}", require=f"market={market}")
    # --as-of를 줬는데 그날 gold가 없으면 다른 날짜로 바꿔 넣지 않는다
    path = spark._jvm.org.apache.hadoop.fs.Path(f"{GOLD}/{table}/as_of={as_of}/market={market}/_SUCCESS")
    return as_of if path.getFileSystem(spark._jsc.hadoopConfiguration()).exists(path) else None


def read_text(spark: SparkSession, path: str) -> str | None:
    """작은 텍스트 파일(모델 JSON)을 드라이버에서 읽는다. 없으면 None."""
    jpath = spark._jvm.org.apache.hadoop.fs.Path(path)
    fs = jpath.getFileSystem(spark._jsc.hadoopConfiguration())
    if not fs.exists(jpath):
        return None
    stream = fs.open(jpath)
    try:
        return spark._jvm.org.apache.commons.io.IOUtils.toString(stream, "UTF-8")
    finally:
        stream.close()


def write_text(spark: SparkSession, path: str, text: str) -> None:
    # df.write는 파일이 아니라 폴더를 만든다. 모델 JSON은 경로 하나로 읽히도록 Hadoop FileSystem으로 직접 쓴다
    jpath = spark._jvm.org.apache.hadoop.fs.Path(path)
    stream = jpath.getFileSystem(spark._jsc.hadoopConfiguration()).create(jpath, True)
    try:
        stream.write(bytearray(text.encode("utf-8")))
    finally:
        stream.close()


def delete_path(spark: SparkSession, path: str) -> None:
    """HDFS 파일을 지운다. 없으면 아무것도 하지 않는다."""
    jpath = spark._jvm.org.apache.hadoop.fs.Path(path)
    jpath.getFileSystem(spark._jsc.hadoopConfiguration()).delete(jpath, False)


def jdbc_url() -> str:
    return f"jdbc:postgresql://{os.environ['POSTGRES_HOST']}:{os.environ['POSTGRES_PORT']}/{os.environ['POSTGRES_DB']}"


def jdbc_props() -> dict:
    return {
        "user": os.environ["POSTGRES_USER"],
        "password": os.environ["POSTGRES_PASSWORD"],
        "driver": "org.postgresql.Driver",
    }


def pg_connect():
    import psycopg2

    return psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )
