# On-Premise Deployment

This guide covers running shuangan on your own infrastructure — either as a systemd service
directly on a Linux host, or via Docker Compose.

## Choosing a Deployment Method

| Method | Best for | Requires |
|--------|----------|----------|
| **systemd** | Single-host production, air-gapped sites, minimal footprint | Linux host, Python 3.11+ |
| **Docker Compose** | Quick evaluation, multi-service stack (shuangan + ChromaDB + mock CMMS) | Docker Engine |

## Systemd (Bare Metal)

### 1. Create the shuangan user

```bash
sudo useradd --system --shell /usr/sbin/nologin --home-dir /var/lib/shuangan shuangan
sudo mkdir -p /var/lib/shuangan /var/log/shuangan /etc/shuangan
sudo chown shuangan:shuangan /var/lib/shuangan /var/log/shuangan
```

### 2. Install shuangan

```bash
sudo python3.11 -m venv /opt/shuangan-venv
sudo /opt/shuangan-venv/bin/pip install "shuangan-ai[cmms-rest,litellm,docs-rag,mcp]"
```

### 3. Configure

Copy the environment file and your YAML config:

```bash
sudo cp deploy/systemd/shuangan.env.example /etc/shuangan/shuangan.env
sudo chmod 600 /etc/shuangan/shuangan.env
# Edit with your secrets: LLM key, CMMS credentials, MCP tokens
sudo vi /etc/shuangan/shuangan.env

# Place your shuangan config.yaml
sudo cp your-config.yaml /etc/shuangan/config.yaml
```

!!! warning "Secrets"
    `/etc/shuangan/shuangan.env` contains API keys and CMMS credentials.
    Keep it `chmod 600` and owned by `root`. systemd reads it before dropping
    privileges to the `shuangan` user.

### 4. Install and start the service

```bash
sudo cp deploy/systemd/shuangan.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now shuangan
```

### 5. Verify

```bash
sudo systemctl status shuangan
curl -s http://localhost:8000/health | python3 -m json.tool
```

## Docker Compose

See `deploy/docker/README.md` for the full Docker walkthrough. Quick start:

```bash
cd deploy/docker
cp .env.example .env
# Edit .env with your secrets
docker compose up -d
curl http://localhost:8000/health
```

## Log Locations

| Source | systemd path | Docker |
|--------|-------------|--------|
| Application log | `/var/log/shuangan/shuangan.log` | `docker compose logs shuangan` |
| Error log | `/var/log/shuangan/shuangan.err` | (merged into stdout) |
| Action traces (JSONL) | `/var/lib/shuangan/traces/` | `shuangan-traces` volume |
| journald | `journalctl -u shuangan` | N/A |

### Reading trace files

Trace files are JSONL — one JSON object per line, one file per conversation:

```bash
# List recent traces
ls -lt /var/lib/shuangan/traces/ | head

# Pretty-print a trace
python3 -m json.tool /var/lib/shuangan/traces/2026-04-20_abc123.jsonl

# Search for a specific tool call
grep '"tool_name": "create_work_order"' /var/lib/shuangan/traces/*.jsonl
```

## Upgrade Procedure

### systemd

```bash
sudo systemctl stop shuangan
sudo /opt/shuangan-venv/bin/pip install --upgrade "shuangan-ai[cmms-rest,litellm,docs-rag,mcp]"
sudo systemctl start shuangan
sudo journalctl -u shuangan -n 50 --no-pager  # verify clean startup
```

### Docker

```bash
cd deploy/docker
docker compose pull
docker compose up -d
docker compose logs -f shuangan  # verify clean startup
```

## Network Requirements

shuangan needs outbound access to:

| Destination | Port | Purpose |
|-------------|------|---------|
| LLM provider API (e.g. `api.openai.com`) | 443 | LLM inference |
| CMMS host | Varies | Read assets, create work orders |
| ChromaDB (if remote) | 8000 | RAG vector store |
| OPC-UA server (if configured) | 4840 | Sensor data |
| MQTT broker (if configured) | 1883/8883 | IoT telemetry |

shuangan listens on:

| Port | Transport | Auth |
|------|-----------|------|
| 8000 (configurable) | streamable-http | Static bearer token |
| N/A | stdio | Implicit (local process) |
