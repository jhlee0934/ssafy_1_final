"""Spark 잡 공통: 세션, 레이크 경로, 서비스 DB 접속 정보."""
import os

from pyspark.sql import SparkSession

HDFS_URL = os.environ["HDFS_URL"]
RAW = f"{HDFS_URL}/lake/raw"
SILVER = f"{HDFS_URL}/lake/silver"


def get_spark(app: str) -> SparkSession:
    # master는 여기서 정하지 않는다. spark-submit의 --master(클러스터)나 호출하는 쪽(local)이 정한다.
    return SparkSession.builder.appName(app).getOrCreate()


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
