"""연결 확인용 잡: Airflow 컨테이너 → Spark 클러스터 → HDFS 쓰기·읽기, PostgreSQL JDBC 쓰기.

    spark-submit --master $SPARK_MASTER_URL --jars $JDBC_JAR /opt/project/pipelines/spark/smoke.py

국내 일봉 적재(JMC-26)가 들어오면 지운다.
"""
import os

from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("smoke").getOrCreate()

df = spark.createDataFrame([(1, "a"), (2, "b"), (3, "c")], ["id", "v"])

path = f"{os.environ['HDFS_URL']}/tmp/smoke"
df.write.mode("overwrite").parquet(path)
print(f"rows={spark.read.parquet(path).count()}")

df.write.jdbc(
    f"jdbc:postgresql://{os.environ['POSTGRES_HOST']}:{os.environ['POSTGRES_PORT']}/{os.environ['POSTGRES_DB']}",
    "stg_smoke",
    mode="overwrite",
    properties={
        "user": os.environ["POSTGRES_USER"],
        "password": os.environ["POSTGRES_PASSWORD"],
        "driver": "org.postgresql.Driver",
    },
)

spark.stop()
