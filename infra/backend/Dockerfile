# service 프로필의 Django(ASGI, daphne). 빌드 컨텍스트는 저장소 루트다(backend/requirements.txt를 읽는다).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# 개발 compose는 코드를 /opt/project/backend로 붙여 이 복사본을 덮는다. 운영(prod 덧씌우기)은 마운트 없이 이 복사본으로 돈다.
# settings.py가 그 위(/opt/project)의 .env를 읽는다
COPY backend /opt/project/backend
WORKDIR /opt/project/backend
EXPOSE 8000
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application"]
