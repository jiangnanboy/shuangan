"""Connector configuration endpoints (P3): catalog, CRUD, test connection.

Rule of thumb for roles:
* member+ may browse the catalog and read connector configs (secrets masked);
* admin+ may create / update / delete / test connectors (config is
  infrastructure, mirroring how orgs only let admins invite members).

Secrets are never returned: the API decrypts for internal use and masks
before serialising; re-sending the mask on PATCH keeps the stored value.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import MembershipDep, UserDep
from app.models import ConnectorConfig, Role, User, role_rank, utcnow
from app.schemas import (
    ConnectorCatalogItemOut,
    ConnectorCreate,
    ConnectorOut,
    ConnectorTestResult,
    ConnectorUpdate,
)
from app.services import gateway as gateway_service
from app.services import ops as ops_service
from app.services.connectors import (
    CONNECTOR_TYPES,
    is_asset_capable,
    is_known_type,
    test_connector,
)
from app.services.crypto import MASK, decrypt_settings, encrypt_settings, mask_settings

router = APIRouter(prefix="/organizations/{organization_id}/connectors", tags=["connectors"])
DbDep = Annotated[Session, Depends(get_db)]


def _require_admin(membership) -> None:  # noqa: ANN001
    if role_rank(membership.role) < role_rank(Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "requires at least role 'admin'")


def _get_config(db: Session, organization_id: str, connector_id: str) -> ConnectorConfig:
    row = db.scalar(
        select(ConnectorConfig).where(
            ConnectorConfig.id == connector_id,
            ConnectorConfig.organization_id == organization_id,
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "connector not found")
    return row


def _out(row: ConnectorConfig) -> ConnectorOut:
    return ConnectorOut(
        id=row.id,
        organization_id=row.organization_id,
        name=row.name,
        connector_type=row.connector_type,
        enabled=row.enabled,
        is_primary=row.is_primary,
        settings=mask_settings(row.settings or {}),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _ensure_unique_name(db: Session, organization_id: str, name: str, exclude_id: str | None = None) -> None:
    stmt = select(ConnectorConfig).where(
        ConnectorConfig.organization_id == organization_id,
        ConnectorConfig.name == name,
    )
    if exclude_id is not None:
        stmt = stmt.where(ConnectorConfig.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "connector name already exists in this org")


def _ensure_single_asset_connector(
    db: Session, organization_id: str, connector_type: str, exclude_id: str | None = None
) -> None:
    """An org may configure at most one asset-capable (CMMS) connector."""
    if not is_asset_capable(connector_type):
        return
    stmt = select(ConnectorConfig).where(
        ConnectorConfig.organization_id == organization_id,
        ConnectorConfig.enabled.is_(True),
    )
    if exclude_id is not None:
        stmt = stmt.where(ConnectorConfig.id != exclude_id)
    for row in db.scalars(stmt).all():
        if is_asset_capable(row.connector_type):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "该组织已配置资产连接器（同一 Agent 仅支持一个 CMMS），请先停用或删除它",
            )


def _invalidate(organization_id: str) -> None:
    gateway_service.get_gateway().invalidate_agent(organization_id)
    ops_service.invalidate(organization_id)


@router.get("/catalog", response_model=list[ConnectorCatalogItemOut])
def list_catalog() -> list[ConnectorCatalogItemOut]:
    """All connector types the framework can instantiate (public list)."""
    return [
        ConnectorCatalogItemOut(
            connector_type=e.connector_type,
            label=e.label,
            description=e.description,
            kind=e.kind,
            asset_capable=e.asset_capable,
        )
        for e in CONNECTOR_TYPES
    ]


@router.get("", response_model=list[ConnectorOut])
def list_connectors(membership: MembershipDep, db: DbDep) -> list[ConnectorOut]:
    rows = db.scalars(
        select(ConnectorConfig)
        .where(ConnectorConfig.organization_id == membership.organization_id)
        .order_by(ConnectorConfig.created_at)
    ).all()
    return [_out(r) for r in rows]


@router.post("", response_model=ConnectorOut, status_code=status.HTTP_201_CREATED)
def create_connector(
    payload: ConnectorCreate,
    membership: MembershipDep,
    user: UserDep,
    db: DbDep,
) -> ConnectorOut:
    _require_admin(membership)
    if not is_known_type(payload.connector_type):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"unknown connector type {payload.connector_type!r}",
        )
    org_id = membership.organization_id
    name = payload.name.strip()
    _ensure_unique_name(db, org_id, name)
    _ensure_single_asset_connector(db, org_id, payload.connector_type)

    # asset-capable connectors are always "the" primary CMMS; for the rest the
    # flag is meaningless and pinned to False.
    asset = is_asset_capable(payload.connector_type)
    row = ConnectorConfig(
        organization_id=org_id,
        name=name,
        connector_type=payload.connector_type,
        settings=encrypt_settings(payload.settings or {}),
        enabled=payload.enabled,
        is_primary=asset or payload.is_primary,
        created_by=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    _invalidate(org_id)
    return _out(row)


@router.get("/{connector_id}", response_model=ConnectorOut)
def get_connector(connector_id: str, membership: MembershipDep, db: DbDep) -> ConnectorOut:
    return _out(_get_config(db, membership.organization_id, connector_id))


@router.patch("/{connector_id}", response_model=ConnectorOut)
def update_connector(
    connector_id: str,
    payload: ConnectorUpdate,
    membership: MembershipDep,
    db: DbDep,
) -> ConnectorOut:
    _require_admin(membership)
    row = _get_config(db, membership.organization_id, connector_id)

    if payload.name is not None:
        new_name = payload.name.strip()
        _ensure_unique_name(db, row.organization_id, new_name, exclude_id=row.id)
        row.name = new_name

    if payload.settings is not None:
        # Merge over the decrypted current view; a secret key sent back as the
        # mask means "keep the stored value".
        merged = {**decrypt_settings(row.settings or {}), **payload.settings}
        for key, value in payload.settings.items():
            if value == MASK:
                merged[key] = decrypt_settings(row.settings or {}).get(key, "")
        row.settings = encrypt_settings(merged)

    if payload.enabled is not None:
        if payload.enabled and is_asset_capable(row.connector_type):
            _ensure_single_asset_connector(
                db, row.organization_id, row.connector_type, exclude_id=row.id
            )
        row.enabled = payload.enabled

    if payload.is_primary is not None:
        row.is_primary = is_asset_capable(row.connector_type) or payload.is_primary

    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    _invalidate(row.organization_id)
    return _out(row)


@router.delete("/{connector_id}")
def delete_connector(connector_id: str, membership: MembershipDep, db: DbDep) -> dict[str, Any]:
    _require_admin(membership)
    row = _get_config(db, membership.organization_id, connector_id)
    org_id = row.organization_id
    db.delete(row)
    db.commit()
    _invalidate(org_id)
    return {"ok": True}


@router.post("/{connector_id}/test", response_model=ConnectorTestResult)
async def test_connector_endpoint(
    connector_id: str,
    membership: MembershipDep,
    db: DbDep,
) -> ConnectorTestResult:
    """Probe the saved config without persisting anything."""
    _require_admin(membership)
    row = _get_config(db, membership.organization_id, connector_id)
    result = await test_connector(
        row.connector_type, decrypt_settings(row.settings or {})
    )
    return ConnectorTestResult(ok=result["ok"], message=result["message"])
