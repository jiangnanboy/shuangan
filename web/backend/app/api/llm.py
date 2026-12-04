"""Tenant LLM/model settings endpoints (P7): catalog, read/upsert, test call.

Roles mirror the connectors page:
* member+ may read the org's model config (API key masked) and the catalog;
* admin+ may save the config and run a test connection (model config is
  infrastructure — the org's whole chat Agent talks through it).

A successful save invalidates the org's cached Agent so the next message is
served by a freshly-built one that uses the new provider/model/key.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_db
from app.deps import MembershipDep, UserDep
from app.models import OrgLLMConfig, Role, User, role_rank, utcnow
from app.schemas import (
    LLMConfigOut,
    LLMConfigUpdate,
    LLMKnownEndpointOut,
    LLMProviderCatalogItemOut,
    LLMStatusOut,
    LLMTestResult,
)
from app.services import gateway as gateway_service
from app.services import llm_config as llm_service
from app.services.crypto import MASK, decrypt_text, encrypt_text

router = APIRouter(prefix="/organizations/{organization_id}/llm", tags=["llm"])
DbDep = Annotated[Session, Depends(get_db)]


def _require_admin(membership) -> None:  # noqa: ANN001
    if role_rank(membership.role) < role_rank(Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "requires at least role 'admin'")


def _to_out(row: OrgLLMConfig) -> LLMConfigOut:
    has_secret = bool(llm_service.has_key(row))
    return LLMConfigOut(
        organization_id=row.organization_id,
        provider=row.provider,
        model=row.model or "",
        base_url=row.base_url or "",
        api_key=MASK if has_secret else "",
        enabled=bool(row.enabled),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _effective_values(
    row: OrgLLMConfig | None, payload: LLMConfigUpdate
) -> dict[str, Any]:
    """Merge a partial update over the stored config (mask ⇒ keep key)."""
    provider = (row.provider if row else "ollama") if payload.provider is None else payload.provider
    model = (row.model or "" if row else "") if payload.model is None else payload.model
    base_url = (row.base_url or "" if row else "") if payload.base_url is None else payload.base_url
    enabled = bool(row.enabled if row else False) if payload.enabled is None else payload.enabled

    stored_key = decrypt_text(row.api_key or "") if row else ""
    if payload.api_key is None:
        api_key = stored_key
    elif payload.api_key == MASK:
        api_key = stored_key
    else:
        api_key = payload.api_key

    return {
        "provider": (provider or "").strip().lower(),
        "model": (model or "").strip(),
        "base_url": (base_url or "").strip(),
        "api_key": (api_key or "").strip(),
        "enabled": bool(enabled),
    }


def _upsert_config(
    db: Session,
    membership,
    user: User,
    payload: LLMConfigUpdate,
) -> OrgLLMConfig:
    _require_admin(membership)
    org_id = membership.organization_id
    row = llm_service.get_config(db, org_id)
    effective = _effective_values(row, payload)

    if not llm_service.is_known_provider(effective["provider"]):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"未知的模型提供商：{effective['provider']!r}",
        )
    # An enabled config must be fully valid — validate before persisting.
    if effective["enabled"]:
        try:
            llm_service.normalize_llm_input(
                provider=effective["provider"],
                model=effective["model"],
                base_url=effective["base_url"],
                api_key=effective["api_key"],
            )
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    if row is None:
        row = OrgLLMConfig(organization_id=org_id, created_by=user.id)
        db.add(row)
    row.provider = effective["provider"]
    row.model = effective["model"]
    row.base_url = effective["base_url"]
    # Encrypt at rest only when a real key was provided (empty stays empty).
    row.api_key = encrypt_text(effective["api_key"]) if effective["api_key"] else ""
    row.enabled = effective["enabled"]
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    # The org's cached Agent is rebuilt lazily from this config on next message.
    gateway_service.get_gateway().invalidate_agent(org_id)
    return row


@router.get("/catalog", response_model=list[LLMProviderCatalogItemOut])
def provider_catalog(membership: MembershipDep) -> list[LLMProviderCatalogItemOut]:
    """Model providers the console supports (public catalog)."""
    return [LLMProviderCatalogItemOut(**item) for item in llm_service.catalog()]


@router.get("/known-endpoints", response_model=list[LLMKnownEndpointOut])
def known_endpoints(membership: MembershipDep) -> list[LLMKnownEndpointOut]:
    """官方端点快捷填充选项（国产提供商，源自框架注册表）。"""
    return [LLMKnownEndpointOut(**item) for item in llm_service.known_endpoints()]


@router.get("", response_model=LLMStatusOut)
def get_llm_status(membership: MembershipDep, db: DbDep) -> LLMStatusOut:
    org_id = membership.organization_id
    row = llm_service.get_config(db, org_id)
    settings = get_settings()
    global_default = (settings.default_llm or "").strip()

    active_provider = ""
    active_model = ""
    active_source = "none"
    spec = llm_service.effective_org_llm(db, org_id) if row else None
    if spec is not None:
        active_provider = row.provider if row else ""
        active_model = spec["model"].replace(":", "/", 1)
        active_source = "org"
    elif global_default:
        active_model = global_default
        active_source = "global"

    return LLMStatusOut(
        configured=_to_out(row) if row else None,
        active_provider=active_provider,
        active_model=active_model,
        active_source=active_source,
        global_default=global_default,
    )


@router.put("", response_model=LLMConfigOut)
def save_llm_config(
    payload: LLMConfigUpdate,
    membership: MembershipDep,
    user: UserDep,
    db: DbDep,
) -> LLMConfigOut:
    """Upsert the org's model settings (admin+)."""
    return _to_out(_upsert_config(db, membership, user, payload))


@router.post("/test", response_model=LLMTestResult)
async def test_llm_config(
    payload: LLMConfigUpdate,
    membership: MembershipDep,
    db: DbDep,
) -> LLMTestResult:
    """Probe a provider declaration — saved config merged with this payload.

    The UI can test an *unsaved draft* by sending the full form here; sending
    the masked placeholder keeps whatever key is already stored.
    """
    _require_admin(membership)
    row = llm_service.get_config(db, membership.organization_id)
    effective = _effective_values(row, payload)
    result = await llm_service.test_llm(
        provider=effective["provider"],
        model=effective["model"],
        base_url=effective["base_url"],
        api_key=effective["api_key"],
    )
    return LLMTestResult(ok=bool(result["ok"]), message=str(result["message"]))
