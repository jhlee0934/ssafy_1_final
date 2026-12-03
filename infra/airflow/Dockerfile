# Airflow와 Spark master·worker가 함께 쓰는 이미지.
# 드라이버(Airflow 컨테이너)와 워커의 PySpark·Python 버전이 다르면 잡이 시작할 때 실패하므로 이미지를 하나로 둔다.
# 빌드 컨텍스트는 저장소 루트다(requirements.txt를 읽는다).
FROM apache/airflow:2.10.5-python3.11

ARG JDBC_VERSION=42.7.4

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/jars \
    && curl -fsSL -o /opt/jars/postgresql-${JDBC_VERSION}.jar \
       https://repo1.maven.org/maven2/org/postgresql/postgresql/${JDBC_VERSION}/postgresql-${JDBC_VERSION}.jar
# JAVA_HOME 경로에 아키텍처 이름이 들어가 있어 고정 경로를 하나 만든다
RUN ln -s "$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")" /opt/java
ENV JAVA_HOME=/opt/java \
    JDBC_JAR=/opt/jars/postgresql-${JDBC_VERSION}.jar

USER airflow
# pyspark와 pytest는 Airflow 제약 파일에 있는 버전(3.5.4, 8.3.4)과 같아서 제약을 걸고 설치한다.
# elasticsearch(index_es.py의 드라이버가 쓴다)도 제약 파일의 8.17.1로 깔린다. 서버(infra/elasticsearch)는 8.17.4
RUN pip install --no-cache-dir pyspark==3.5.4 pytest elasticsearch \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt"
# 수집 의존성은 제약 없이 설치한다. 제약 파일은 pandas 2.1.4인데 requirements.txt는 2.2.3이고,
# 호스트 가상환경과 컨테이너의 수집 결과가 같으려면 requirements.txt 쪽을 따라야 한다.
# 그 결과 `pip check`가 쓰지 않는 provider 둘(google, snowflake)의 pandas<2.2 요구를 경고한다.
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
