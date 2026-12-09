# realtime 프로필의 Flink(명세서 2.1·2.6). 알림 잡(pipelines/flink, JMC-61)이 PyFlink DataStream이라
# 공식 이미지에 Python·PyFlink와 Kafka 커넥터를 더한다. PyFlink는 Flink와 같은 버전이어야 한다.
FROM flink:1.20.1-scala_2.12-java17

ARG KAFKA_CONNECTOR=3.3.0-1.20

USER root
# curl은 healthcheck가 REST를 부를 때 쓴다
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip curl \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s /usr/bin/python3 /usr/bin/python
RUN pip3 install --no-cache-dir apache-flink==1.20.1
RUN curl -fsSL -o /opt/flink/lib/flink-sql-connector-kafka-${KAFKA_CONNECTOR}.jar \
    https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/${KAFKA_CONNECTOR}/flink-sql-connector-kafka-${KAFKA_CONNECTOR}.jar
# 이미지의 entrypoint가 flink 사용자로 바꿔 실행하므로 USER는 되돌리지 않아도 된다
