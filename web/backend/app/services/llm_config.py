"""Tenant-scoped LLM provider settings (P7): catalog, validation, agent wiring.

Each organization picks how its chat Agent talks to a model:

* ``ollama`` — a locally deployed Ollama server (no API key, optional base URL,
  defaults to ``http://localhost:11434``);
* ``openai_compat`` — the single unified entry for *online* third-party models:
  **Base URL + API key + model name**. DeepSeek, Qwen/DashScope, OpenAI and
  most relays all speak the OpenAI-compatible protocol, so one form covers all
  of them (the UI offers one-click quick-fill for the well-known endpoints).

``deepseek`` is still accepted internally as a hidden legacy alias for rows
saved before this unification — it routes through LiteLLM's ``deepseek``
provider against the official endpoint, so existing tenant configs keep working
and can be migrated to the unified entry at any time.

Everything here is a *declaration* — the framework instance is only built when
the org's Agent boots. ``test_llm`` performs a tiny real chat completion through
the same ``LLMProvider`` seam the Agent uses, so a green test means the chat
will actually talk to the configured backend.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import OrgLLMConfig
from app.services.crypto import decrypt_text
from shuangan.agent.tool_errors import public_error_text

# fallback endpoint for a local Ollama server when the user leaves base_url blank
OLLAMA_DEFAULT_BASE_URL = "http://localhost:11434"

# hidden legacy alias kept so pre-unification "deepseek" rows still validate
_LEGACY_ALIASES = {"deepseek"}

# LLM provider prefix used to build the LiteLLM model string ("deepseek/…").
_LITELLM_PREFIX: dict[str, str] = {
    "ollama": "ollama",
    "deepseek": "deepseek",
    "openai_compat": "openai",
}

# cloud providers that must carry an explicit per-tenant API key
_KEYED_PROVIDERS = {"deepseek", "openai_compat"}

# fields the catalog exposes so the UI only shows what each provider needs
_PROVIDER_META: tuple[dict[str, Any], ...] = (
    {
        "provider": "ollama",
        "label": "Ollama（本地部署）",
        "description": "本机 / 内网自建的 Ollama 服务，无需 API Key。",
        "needs_api_key": False,
        "needs_base_url": True,
        "model_hint": "llama3:8b",
        "api_key_placeholder": "",
        "base_url_placeholder": "http://localhost:11434",
    },
    {
        "provider": "openai_compat",
        "label": "OpenAI 兼容接口",
        "description": "任意 OpenAI 兼容端点（DeepSeek / 通义千问 / 第三方中转等），需填 Base URL 与 API Key。",
        "needs_api_key": True,
        "needs_base_url": True,
        "model_hint": "gpt-4o-mini",
        "api_key_placeholder": "sk-…",
        "base_url_placeholder": "https://api.deepseek.com",
    },
)

CATALOG_BY_PROVIDER = {e["provider"]: e for e in _PROVIDER_META}


def catalog() -> list[dict[str, Any]]:
    """Provider catalog rows for ``GET /llm/catalog`` (the UI options)."""
    return [
        {k: meta[k] for k in ("provider", "label", "description", "needs_api_key", "needs_base_url")}
        | {"model_hint": meta["model_hint"]}
        for meta in _PROVIDER_META
    ]


def known_endpoints() -> list[dict[str, str]]:
    """官方端点快捷填充选项，来自框架国产注册表（``shuangan.llm.domestic``）。

    模型页的「Base URL」一键填充用：每家国产提供商给出官方 OpenAI 兼容端点
    与缺省模型名，管理员选中即填，无需手工查找。与前端不再各自硬编码。
    """
    from shuangan.llm.domestic import DOMESTIC_LLM_PROVIDERS

    return [
        {"label": entry.display_name, "url": entry.api_base, "model": entry.default_model}
        for entry in DOMESTIC_LLM_PROVIDERS.values()
    ]


def is_known_provider(provider: str) -> bool:
    return provider in CATALOG_BY_PROVIDER or provider in _LEGACY_ALIASES


def _bad(message: str) -> ValueError:
    return ValueError(message)


def normalize_llm_input(
    *,
    provider: str,
    model: str,
    base_url: str = "",
    api_key: str = "",
) -> dict[str, Any]:
    """Validate one provider declaration and normalise it for LiteLLM.

    Returns ``{"model": "<prefix>/<model>", "api_key": str|None, "api_base": str|None}``.
    Raises ``ValueError`` with a human-readable cause otherwise.
    """
    provider = (provider or "").strip().lower()
    if not is_known_provider(provider):
        raise _bad(f"未知的模型提供商：{provider!r}")

    model = (model or "").strip()
    if not model:
        raise _bad("请填写模型名称（如 llama3:8b / deepseek-chat）。")
    # Ollama tags legitimately contain a colon ("llama3:8b"); only reject the
    # slash form ("openai/gpt-4o") or a user typing a full provider-qualified
    # model ("deepseek:deepseek-chat") — the prefix is added by this module.
    if "/" in model:
        raise _bad("模型名称请不要带提供商前缀或斜杠（示例：deepseek-chat）。")
    head = model.split(":", 1)[0].lower()
    if head in _LITELLM_PREFIX or head in {"openai", "anthropic", "qwen", "zhipu", "hunyuan"}:
        raise _bad("模型名称请不要带提供商前缀（示例：deepseek-chat）。")

    base_url = (base_url or "").strip()
    if base_url and not (base_url.startswith("http://") or base_url.startswith("https://")):
        raise _bad("Base URL 必须以 http:// 或 https:// 开头。")

    api_key = (api_key or "").strip()

    prefix = _LITELLM_PREFIX[provider]
    litellm_model = f"{prefix}:{model}"
    api_base: str | None = base_url or None
    if provider == "ollama" and not api_base:
        api_base = OLLAMA_DEFAULT_BASE_URL
    if provider == "openai_compat" and not api_base:
        raise _bad("该提供商必须填写 Base URL（OpenAI 兼容端点地址）。")
    if provider in _KEYED_PROVIDERS and not api_key:
        raise _bad("该提供商必须填写 API Key。")

    return {
        "model": litellm_model,
        "api_key": api_key or None,
        "api_base": api_base,
    }


# ---------------------------------------------------------------------------
# DB access
# ---------------------------------------------------------------------------


def get_config(db: Session, organization_id: str) -> OrgLLMConfig | None:
    """The org's LLM config row, if one exists."""
    return db.get(OrgLLMConfig, organization_id)


def _decrypt_key(row: OrgLLMConfig) -> str:
    return decrypt_text(row.api_key or "") if row.api_key else ""


def has_key(row: OrgLLMConfig | None) -> bool:
    return bool(row and row.api_key)


def effective_org_llm(
    db: Session, organization_id: str
) -> dict[str, Any] | None:
    """The enabled per-org LLM declaration as a normalised spec.

    Returns ``None`` when the org has no enabled/valid config — callers then
    fall back to the global ``SHUANG_CONSOLE_DEFAULT_LLM`` env default.
    """
    row = get_config(db, organization_id)
    if row is None or not row.enabled:
        return None
    try:
        return normalize_llm_input(
            provider=row.provider,
            model=row.model,
            base_url=row.base_url or "",
            api_key=_decrypt_key(row),
        )
    except ValueError:
        # A broken saved declaration must not take the whole org down — the
        # "test connection" button is where the misconfiguration is surfaced.
        return None


def org_litellm_label(db: Session, organization_id: str) -> str | None:
    """Display model label for an org (``deepseek/deepseek-chat``), if set."""
    spec = effective_org_llm(db, organization_id)
    if spec is None:
        return None
    return spec["model"].replace(":", "/", 1)


# ---------------------------------------------------------------------------
# Test connection (real chat completion via the same seam the Agent uses)
# ---------------------------------------------------------------------------


async def test_llm(
    *,
    provider: str,
    model: str,
    base_url: str = "",
    api_key: str = "",
) -> dict[str, Any]:
    """Probe a provider declaration with a tiny real completion.

    Never raises: failures come back as ``{"ok": False, "message": …}`` so the
    API stays friendly. When ``litellm`` is not installed the message explains
    exactly that, mirroring the framework's lazy-import behaviour.
    """
    try:
        spec = normalize_llm_input(provider=provider, model=model, base_url=base_url, api_key=api_key)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}

    from shuangan.llm.provider import LLMProvider

    cfg = get_settings()
    provider_inst = LLMProvider(
        model=spec["model"],
        api_key=spec["api_key"],
        api_base=spec["api_base"],
        temperature=0.0,
        max_tokens=16,
        request_timeout=min(20.0, cfg.connector_test_timeout_seconds),
    )
    started = time.monotonic()
    try:
        await asyncio.wait_for(
            provider_inst.complete(
                messages=[{"role": "user", "content": "ping"}],
                conversation_id="console-llm-test",
            ),
            timeout=cfg.connector_test_timeout_seconds,
        )
    except asyncio.TimeoutError:
        return {"ok": False, "message": "连接超时（超过设定的测试时限）。"}
    except ImportError as exc:
        return {"ok": False, "message": f"{exc}（请先为部署安装 litellm）"}
    except Exception as exc:  # network / auth / provider errors
        # public_error_text keeps a litellm exception's URL/key out of the API
        # response: an LLMError keeps its scrubbed message, anything else is
        # shown by its type only (the detail stays in the server log).
        return {"ok": False, "message": f"调用失败：{public_error_text(exc)}"}
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return {
        "ok": True,
        "message": f"连通（{spec['model'].replace(':', '/', 1)}，{elapsed_ms}ms）。",
    }
