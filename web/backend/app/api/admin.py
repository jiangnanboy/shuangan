"""Platform-level monitoring endpoints (P5) — gated to platform operators.

Operators are the emails configured in ``SHUANG_CONSOLE_PLATFORM_ADMIN_EMAILS``
(see :func:`app.deps.get_platform_admin`); org-scoped views live in
:mod:`app.api.monitor`.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import PlatformAdminDep
from app.services import monitor as monitor_service

router = APIRouter(prefix="/admin", tags=["monitor"])
DbDep = Annotated[Session, Depends(get_db)]


@router.get("/system")
def system_status(_platform_admin: PlatformAdminDep, db: DbDep) -> dict[str, Any]:
    """System health: db, versions, global counts, gateway state."""
    return monitor_service.system_status(db)


@router.get("/tenants")
def tenants(_platform_admin: PlatformAdminDep, db: DbDep) -> list[dict[str, Any]]:
    """Every tenant with usage counters."""
    return monitor_service.tenant_usage(db)
