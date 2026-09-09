# ShuangAn Console backend image.
# Build context = shuang-main repo root (contains the framework + web/):
#   docker build -f web/deploy/backend.Dockerfile .
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /opt/app
COPY . /src

# Install the framework (shuang-ai) + console backend + postgres driver.
RUN pip install /src /src/web/backend "psycopg[binary]>=3.1"

WORKDIR /src/web/backend
EXPOSE 8000

# Single worker on purpose: the Agent gateway keeps per-process state
# (per-org agents, live SSE subscriber queues).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
