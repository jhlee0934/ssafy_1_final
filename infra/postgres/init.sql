-- Airflow 메타데이터용 데이터베이스. 서비스 DB(POSTGRES_DB)는 postgres 이미지가 만든다.
-- 이 파일은 pgdata 볼륨이 비어 있는 첫 기동 때만 실행된다. 고친 뒤에는 볼륨을 지워야 반영된다.
CREATE DATABASE airflow;
