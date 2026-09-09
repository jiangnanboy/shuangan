"""Ops dashboard endpoints (P4) — read-only, member+ (viewers included).

Every route resolves the org's asset connector on demand and returns mapped
JSON; framework errors surface as 503 (not configured / unreachable) instead
of leaking internal exceptions. Data is cached briefly server-side.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import MembershipDep
from app.models import Organization
from app.services import ops as ops_service
from app.services.ops import OpsUnavailable

router = APIRouter(prefix="/organizations/{organization_id}/ops", tags=["ops"])
DbDep = Annotated[Session, Depends(get_db)]


async def _guard(membership, db, fn) -> dict[str, Any]:  # noqa: ANN001
    org = db.get(Organization, membership.organization_id)
    try:
        return await fn(org)
    except OpsUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.get("/overview")
async def overview(membership: MembershipDep, db: DbDep) -> dict[str, Any]:
    return await _guard(membership, db, lambda org: ops_service.overview(db, org))


@router.get("/assets")
async def assets(
    membership: MembershipDep,
    db: DbDep,
    search: str = Query(default="", max_length=120),
    asset_type: str = Query(default="", max_length=60),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    return await _guard(
        membership,
        db,
        lambda org: ops_service.list_assets(
            db, org, search=search, asset_type=asset_type, limit=limit
        ),
    )


@router.get("/assets/{asset_id}")
async def asset_detail(asset_id: str, membership: MembershipDep, db: DbDep) -> dict[str, Any]:
    async def _detail(org: Organization) -> dict[str, Any]:
        detail = await ops_service.asset_detail(db, org, asset_id)
        if not detail:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "asset not found")
        return detail

    return await _guard(membership, db, _detail)


@router.get("/work-orders")
async def work_orders(
    membership: MembershipDep,
    db: DbDep,
    asset_id: str = Query(default="", max_length=64),
    status_filter: str = Query(default="", alias="status", max_length=24),
    priority: str = Query(default="", max_length=24),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    return await _guard(
        membership,
        db,
        lambda org: ops_service.list_work_orders(
            db, org, asset_id=asset_id, status=status_filter, priority=priority, limit=limit
        ),
    )


@router.get("/spare-parts")
async def spare_parts(
    membership: MembershipDep,
    db: DbDep,
    below_reorder: bool = False,
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    return await _guard(
        membership,
        db,
        lambda org: ops_service.list_spare_parts(
            db, org, below_reorder=below_reorder, limit=limit
        ),
    )


@router.get("/alerts")
async def alerts(
    membership: MembershipDep,
    db: DbDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    return await _guard(membership, db, lambda org: ops_service.alerts(db, org, limit=limit))
