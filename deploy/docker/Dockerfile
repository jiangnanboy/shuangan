# Multi-stage Dockerfile for shuangan MCP server
# Target: <600 MB uncompressed

FROM python:3.11-slim-bookworm AS build

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        build-essential libffi-dev libssl-dev && \
    rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/shuangan-venv
ENV PATH="/opt/shuangan-venv/bin:$PATH"

COPY pyproject.toml README.md LICENSE ./
COPY src/ src/

RUN pip install --no-cache-dir ".[cmms-rest,litellm,docs-rag,mcp]"

# --- Runtime stage ---
FROM python:3.11-slim-bookworm AS runtime

RUN groupadd --system shuangan && \
    useradd --system --gid shuangan --create-home shuangan

COPY --from=build /opt/shuangan-venv /opt/shuangan-venv
ENV PATH="/opt/shuangan-venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /home/shuangan
USER shuangan

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

ENTRYPOINT ["python", "-m", "shuangan.mcp"]
CMD ["--transport", "streamable-http", "--config", "/home/shuangan/config.yaml"]
