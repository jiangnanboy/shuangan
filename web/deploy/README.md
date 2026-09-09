# ShuangAn Console  Deployment Guide / 部署指南

## English  quick start
1. Install Docker Engine + Compose v2.
2. cd web/deploy
3. cp .env.example .env
4. python scripts/gen-secrets.py >> .env   (strong POSTGRES/JWT/Fernet keys)
5. Edit .env: SHUANG_CONSOLE_PLATFORM_ADMIN_EMAILS, SHUANG_CONSOLE_DEFAULT_LLM, SHUANG_CONSOLE_CORS_ORIGINS.
6. docker compose up -d --build
7. Open http://<host>/ (frontend)  health at /healthz, API docs at /api/v1/docs? (FastAPI /docs via the API path).

TLS: mount cert.pem/key.pem into ./certs, uncomment the 443 mapping in docker-compose.yml and the HTTPS server block in nginx.conf, or terminate TLS at your own reverse proxy / load balancer.

Notes
- Backend runs a SINGLE uvicorn worker by design (in-process Agent gateway: per-org agents + live SSE). Scale hosts instead of workers, or move to an external broker in a future milestone.
- Tables are auto-created at startup (create_all); a formal Alembic migration story is a follow-up.
- SSE events are proxied with buffering disabled (see nginx.conf).

## 中文  快速开始
1. 安装 Docker Engine 与 Compose v2。
2. cd web/deploy
3. cp .env.example .env
4. python scripts/gen-secrets.py >> .env   （生成 POSTGRES/JWT/Fernet 强密钥）
5. 修改 .env：SHUANG_CONSOLE_PLATFORM_ADMIN_EMAILS、SHUANG_CONSOLE_DEFAULT_LLM、SHUANG_CONSOLE_CORS_ORIGINS。
6. docker compose up -d --build
7. 打开 http://<host>/ ；健康检查 /healthz；接口文档 /docs。

HTTPS：将证书放入 ./certs（cert.pem/key.pem），取消 docker-compose.yml 中 443 端口映射注释，并按 nginx.conf 中注释启用 HTTPS server 块；也可在自建反向代理/负载均衡处终结 TLS。

注意事项
- 后端固定单 worker 运行（进程内 Agent 网关：每组织 Agent 与实时 SSE）。扩容按主机副本，勿加 worker；多机事件总线留待后续里程碑。
- 启动时自动建表（create_all）；正式迁移（Alembic）为后续工作。
- SSE 经 nginx 转发时已关闭缓冲（见 nginx.conf）。

## Environment variables / 环境变量
| Variable | Required | Meaning |
|---|---|---|
| SHUANG_CONSOLE_ENV | prod | runtime env (prod enables validation) |
| SHUANG_CONSOLE_DB_URL | prod | PostgreSQL URL |
| SHUANG_CONSOLE_JWT_SECRET | prod | JWT signing secret |
| SHUANG_CONSOLE_ENCRYPTION_KEY | prod | Fernet key for connector secrets |
| SHUANG_CONSOLE_PLATFORM_ADMIN_EMAILS | no | platform operator emails (comma) |
| SHUANG_CONSOLE_DEFAULT_LLM | no | model for org agents (e.g. qwen:qwen-plus) |
| SHUANG_CONSOLE_CORS_ORIGINS | no | browser origin(s) of the console |
| SHUANG_CONSOLE_ALLOW_SIGNUP | no | open registration toggle |
| POSTGRES_* | prod | postgres container credentials (compose) |
