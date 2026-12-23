# 운영용 프론트(infra/docker-compose.prod.yml). 빌드 컨텍스트는 저장소 루트다(frontend/와 이 폴더의 nginx.conf를 함께 읽는다)
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY infra/frontend/nginx.conf /etc/nginx/conf.d/default.conf
