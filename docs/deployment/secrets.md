# Secrets Management

How to handle API keys, CMMS credentials, and MCP tokens across deployment methods.

## Decision Matrix

| Environment | Method | Complexity |
|-------------|--------|------------|
| Local dev / evaluation | `.env` file | Low |
| Single-host production (systemd) | `/etc/shuangan/shuangan.env` (chmod 600) | Low |
| Docker / Docker Compose | `.env` file (not committed) | Low |
| Enterprise (compliance requirements) | Vault / Azure Key Vault + wrapper script | Medium |
| GitOps pipeline | SOPS-encrypted `.env` + decrypt at deploy | Medium |

## Secrets Inventory

| Secret | Used by | Rotation |
|--------|---------|----------|
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | LLM provider | Restart required |
| `shuangan_MCP_TOKENS_JSON` | MCP client auth | Restart; coordinate with clients |
| `shuangan_CMMS_USERNAME` / `shuangan_CMMS_PASSWORD` | CMMS connector | Restart required |
| OPC-UA certificates | IoT connector | Restart; re-create subscriptions |
| `shuangan_TELEGRAM_BOT_TOKEN` | Telegram connector | Restart required |
| SMTP/IMAP credentials | Email connector | Restart required |

## Baseline: Environment Files

### systemd

```bash
sudo cp deploy/systemd/shuangan.env.example /etc/shuangan/shuangan.env
sudo chmod 600 /etc/shuangan/shuangan.env
sudo chown root:root /etc/shuangan/shuangan.env
```

systemd reads the `EnvironmentFile` before dropping privileges to the `shuangan` user.
The file is not readable by the running process — only by root at service start.

### Docker

```bash
cp deploy/docker/.env.example deploy/docker/.env
# Edit .env with your secrets
# NEVER commit .env to version control
```

Docker Compose loads `.env` automatically. Add `.env` to `.gitignore`.

## Advanced: External Secret Stores

### HashiCorp Vault

Create a wrapper script that fetches secrets and execs the server:

```bash
#!/bin/bash
export OPENAI_API_KEY=$(vault kv get -field=key secret/shuangan/openai)
export shuangan_CMMS_PASSWORD=$(vault kv get -field=password secret/shuangan/cmms)
export shuangan_MCP_TOKENS_JSON=$(vault kv get -field=tokens secret/shuangan/mcp)
exec /opt/shuangan-venv/bin/python -m shuangan.mcp \
    --transport streamable-http \
    --config /etc/shuangan/config.yaml
```

Update the systemd unit's `ExecStart` to call this script.

### Azure Key Vault

Same pattern — use `az keyvault secret show` instead of `vault kv get`.

### SOPS for GitOps

Encrypt your env file with [SOPS](https://github.com/getsops/sops):

```bash
# Encrypt
sops --encrypt shuangan.env > shuangan.env.enc
git add shuangan.env.enc  # safe to commit

# Decrypt at deploy time
sops --decrypt shuangan.env.enc > /etc/shuangan/shuangan.env
chmod 600 /etc/shuangan/shuangan.env
```

## Custom Token Verifiers

For MCP auth specifically, you can implement a custom `TokenVerifier` that
queries an external identity provider at runtime — no restart needed for
token rotation. See [MCP Auth](../mcp/auth.md) for details.

## What NOT to Do

- Do not commit `.env` files to version control
- Do not log secrets — shuangan's `ActionTracer` redacts fields matching
  `token`, `password`, `secret`, `api_key` patterns automatically
- Do not pass secrets via CLI arguments (visible in `ps` output)
- Do not use the legacy `shuangan_MCP_TOKENS` format — it lacks client identity tracking
