# Systemd Deployment

Run shuangan as a systemd service on a Linux host.

## Prerequisites

- Python 3.11+ installed (system package or pyenv)
- A dedicated `shuangan` user/group
- Network access to your CMMS and LLM provider

## Install

```bash
# Create user and directories
sudo useradd --system --shell /usr/sbin/nologin --home-dir /var/lib/shuangan shuangan
sudo mkdir -p /var/lib/shuangan /var/log/shuangan /etc/shuangan
sudo chown shuangan:shuangan /var/lib/shuangan /var/log/shuangan

# Create virtualenv and install
sudo python3.11 -m venv /opt/shuangan-venv
sudo /opt/shuangan-venv/bin/pip install "shuangan-ai[cmms-rest,litellm,docs-rag,mcp]"

# Copy configuration
sudo cp shuangan.env.example /etc/shuangan/shuangan.env
sudo chmod 600 /etc/shuangan/shuangan.env
# Edit /etc/shuangan/shuangan.env with your secrets

# Copy your shuangan config.yaml to /etc/shuangan/config.yaml

# Install and start the service
sudo cp shuangan.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now shuangan
```

## Logs

```bash
# Structured log output
sudo journalctl -u shuangan -f

# Or read log files directly
tail -f /var/log/shuangan/shuangan.log
tail -f /var/log/shuangan/shuangan.err

# 追踪导出（可选）：JSONL 追踪需在 Agent 代码中显式接入 JSONLExporter
# （见 observability/export/jsonl.py），服务本身不会自动写 traces 目录。
```

## Upgrade

```bash
sudo systemctl stop shuangan
sudo /opt/shuangan-venv/bin/pip install --upgrade "shuangan-ai[cmms-rest,litellm,docs-rag,mcp]"
sudo systemctl start shuangan
sudo journalctl -u shuangan -n 50 --no-pager  # verify clean startup
```

## Troubleshooting

```bash
# Check service status
sudo systemctl status shuangan

# Verify unit file syntax
systemd-analyze verify /etc/systemd/system/shuangan.service

# Test the command manually as the shuangan user
sudo -u shuangan /opt/shuangan-venv/bin/python -m shuangan.mcp \
    --transport streamable-http \
    --config /etc/shuangan/config.yaml
```
