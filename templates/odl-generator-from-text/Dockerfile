FROM python:3.11-slim-bookworm AS builder

WORKDIR /build
RUN python -m venv /opt/shuangan-venv
ENV PATH="/opt/shuangan-venv/bin:$PATH"

RUN pip install --no-cache-dir "shuangan-ai[cmms-rest,litellm,docs-rag,mcp]==0.3.0"

# ---

FROM python:3.11-slim-bookworm

RUN useradd --system --create-home shuangan
COPY --from=builder /opt/shuangan-venv /opt/shuangan-venv
ENV PATH="/opt/shuangan-venv/bin:$PATH"

WORKDIR /home/shuangan/app
COPY --chown=shuangan:shuangan . .

USER shuangan
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

ENTRYPOINT ["python", "agent.py"]
