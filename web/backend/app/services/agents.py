"""Assemble a framework :class:`~shuangan.agent.runtime.Agent` for one organization.

The gateway asks this factory to build the conversation agent for an org.
Inputs:

* a per-org LLM declaration — ``llm_config`` (normalised by
  :mod:`app.services.llm_config`, e.g. provider/model/API key/base URL). This
  is what the tenant model-settings page writes; when set it wins;
* a global default LLM (``SHUANG_CONSOLE_DEFAULT_LLM``) or the ``llm_model``
  test override used when no per-org config exists;
* the org's connector specs (decrypted settings) produced by
  :func:`app.services.connectors.load_agent_specs` — the enabled,
  asset-capable connectors such as the plant's CMMS.

A connector whose settings cannot instantiate (bad kwargs, missing optional
dependency) is skipped with a warning instead of taking the whole org down;
``test connection`` in the UI is where misconfiguration is surfaced loudly.
"""

from __future__ import annotations

import structlog
from typing import Any

from app.core.config import get_settings
from app.models import Organization
from app.services.connectors import build_connector

logger = structlog.get_logger(__name__)


def _to_framework_llm(
    model: str, api_key: str | None = None, api_base: str | None = None
) -> Any:
    """Return the value passed to ``Agent(llm=…)``.

    A plain string goes straight into the framework's ``LLMProvider`` and picks
    up its credentials from the standard env vars. A per-org declaration with
    an API key / base URL needs an explicit ``LLMProvider`` so tenants with
    different keys never leak into each other's calls.
    """
    if not api_key and not api_base:
        return model
    from shuangan.llm.provider import LLMProvider

    return LLMProvider(model=model, api_key=api_key, api_base=api_base)


def build_agent_for_org(
    organization: Organization,
    *,
    llm_model: str | None = None,
    connector_specs: list[dict[str, Any]] | None = None,
    llm_config: dict[str, Any] | None = None,
) -> Any | None:
    """Build the conversation agent for ``organization``.

    ``llm_config`` is a normalised per-org declaration (see
    :func:`app.services.llm_config.effective_org_llm`) and takes precedence.
    When nothing is configured the function returns ``None`` — the gateway then
    answers with an explicit notice instead of pretending to reason. The
    framework is imported lazily so the console boots even if it is not
    installed yet.
    """
    settings = get_settings()

    if llm_config is not None:
        model = llm_config.get("model") or ""
        api_key = llm_config.get("api_key")
        api_base = llm_config.get("api_base")
    else:
        model = (llm_model or settings.default_llm or "").strip()
        api_key = None
        api_base = None
    if not model:
        return None

    try:
        from shuangan import Agent, Plant
    except ImportError:  # framework not installed in this deployment
        logger.error("shuangan_framework_unavailable", organization_id=organization.id)
        return None

    connectors: list[Any] = []
    for spec in connector_specs or []:
        try:
            connectors.append(
                build_connector(spec["connector_type"], spec.get("settings") or {})
            )
        except ValueError as exc:
            logger.warning(
                "connector_skipped",
                organization_id=organization.id,
                connector_name=spec.get("name"),
                connector_type=spec.get("connector_type"),
                error=str(exc),
            )
    if connectors:
        logger.info(
            "connectors_assembled",
            organization_id=organization.id,
            count=len(connectors),
        )

    agent = Agent(
        name=f"{organization.name} · 双安助手",
        description="Organization-scoped maintenance assistant for the ShuangAn Console.",
        plant=Plant(name=organization.name),
        connectors=connectors,
        channels=[],  # the console IS the channel
        llm=_to_framework_llm(model, api_key, api_base),
        temperature=0.1,
        confirmations=True,  # writes are gated: propose → user confirms
        sandbox=False,  # writes execute AFTER explicit human confirmation
    )
    logger.info(
        "agent_built_for_org",
        organization_id=organization.id,
        llm=model,
        api_key_set=bool(api_key),
        api_base_set=bool(api_base),
        connector_count=len(connectors),
    )
    return agent
