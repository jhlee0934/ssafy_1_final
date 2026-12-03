# service 프로필의 Elasticsearch. 한글 종목명 검색에 nori 형태소 분석기가 필요하다(명세서 2.1·2.7).
# 버전은 airflow 이미지에 제약 파일로 들어가는 파이썬 클라이언트(8.17.1)보다 낮지 않게 둔다.
FROM docker.elastic.co/elasticsearch/elasticsearch:8.17.4
RUN bin/elasticsearch-plugin install --batch analysis-nori
