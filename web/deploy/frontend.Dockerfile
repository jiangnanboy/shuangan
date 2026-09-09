# ShuangAn Console frontend image (node build -> nginx).
# Build context = shuang-main repo root:
#   docker build -f web/deploy/frontend.Dockerfile .
FROM node:22-alpine AS build
WORKDIR /app
COPY web/frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY web/frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY web/deploy/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
