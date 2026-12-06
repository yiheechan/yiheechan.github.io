# 1단계: Vue 빌드
FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm install --no-audit --no-fund
COPY . .
RUN npm run build

# 2단계: nginx 정적 서빙 + 프록시 (템플릿의 ${WEB_PORT}/${API_PORT} 는 기동 시 envsubst 치환)
FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
