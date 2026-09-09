"""Org-scoped monitoring endpoints (P5) — usage, audit replay, cost view.

Requires at least the ``admin`` role on the organization (owners are admins).
Org members may see realtime data through the chat/ops APIs; these pages
aggregate and are for people who operate the tenant.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import MembershipDep
from app.models import Role, role_rank
from app.services import monitor as monitor_service

router = APIRouter(prefix="/organizations/{organization_id}/monitor", tags=["monitor"])
DbDep = Annotated[Session, Depends(get_db)]


def _require_admin(membership) -> None:  # noqa: ANN001
    if role_rank(membership.role) < role_rank(Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "requires at least role 'admin'")


@router.get("/usage")
def org_usage(membership: MembershipDep, db: DbDep) -> dict[str, Any]:
    _require_admin(membership)
    return monitor_service.org_usage(db, membership.organization_id)


@router.get("/sessions")
def audit_sessions(
    membership: MembershipDep,
    db: DbDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    _require_admin(membership)
    return monitor_service.audit_sessions(db, membership.organization_id, limit=limit)


@router.get("/cost")
def cost_report(
    membership: MembershipDep,
    db: DbDep,
    days: int | None = Query(default=None, ge=1, le=365),
) -> dict[str, Any]:
    _require_admin(membership)
    return monitor_service.cost_report(db, membership.organization_id, days=days)
