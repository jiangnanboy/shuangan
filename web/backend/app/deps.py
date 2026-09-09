"""Shared FastAPI dependencies: DB session, current user, org membership scoping.

Every org-scoped endpoint receives the *membership* of the authenticated user
in the target organization; role gates are applied with ``require_role(...)``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, Path, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_db
from app.models import Membership, Organization, Role, User, role_rank
from app.security import TokenType, decode_token

_bearer = HTTPBearer(auto_error=False)

DbDep = Annotated[Session, Depends(get_db)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbDep,
) -> User:
    """Resolve the authenticated user from the access token."""
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    return _authenticate_token(credentials.credentials, db)


def get_current_user_sse(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    request: Request,
    db: DbDep,
) -> User:
    """Like :func:`get_current_user` but also accepts ``?access_token=``.

    Browsers cannot attach an ``Authorization`` header to an
    ``EventSource``; the token is therefore passed as a query parameter.
    Production deployments must serve the console over HTTPS (P6) so the
    token is not exposed in cleartext.
    """
    token = credentials.credentials if credentials is not None else None
    if not token:
        token = request.query_params.get("access_token") or request.headers.get("x-access-token")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    return _authenticate_token(token, db)


def _authenticate_token(token: str, db: Session) -> User:
    try:
        payload = decode_token(token, TokenType.ACCESS)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token") from exc
    user = db.get(User, payload["sub"])
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user not found or disabled")
    return user


UserDep = Annotated[User, Depends(get_current_user)]


def get_platform_admin(user: UserDep) -> User:
    """Restrict an endpoint to the platform operators.

    The console is multi-tenant; /admin/* endpoints that see every org are
    gated by an explicit allow-list (SHUANG_CONSOLE_PLATFORM_ADMIN_EMAILS).
    """
    admins = {e.strip().lower() for e in get_settings().platform_admin_emails.split(",") if e.strip()}
    if user.email.lower() not in admins:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "platform admin privileges required"
        )
    return user


PlatformAdminDep = Annotated[User, Depends(get_platform_admin)]


def _get_membership(db: Session, user_id: str, organization_id: str) -> Membership:
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id, Membership.organization_id == organization_id
        )
    )
    if membership is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not a member of this organization")
    return membership


def get_membership(
    user: UserDep,
    db: DbDep,
    organization_id: Annotated[str, Path()],
) -> Membership:
    """Resolve the membership for ``organization_id`` in the path."""
    return _get_membership(db, user.id, organization_id)


MembershipDep = Annotated[Membership, Depends(get_membership)]


def require_role(min_role: Role) -> Callable[..., Membership]:
    """Return a dependency that gates a route by the caller's membership role."""

    def _check(membership: MembershipDep) -> Membership:
        if role_rank(membership.role) < role_rank(min_role):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"requires at least role '{min_role.value}'",
            )
        return membership

    return _check


def get_membership_objects(membership: MembershipDep, db: DbDep) -> dict[str, Any]:
    """Convenience: return membership plus its org (avoids repeated loads)."""
    org = db.get(Organization, membership.organization_id)
    if org is None:  # defensive: membership FK guarantees existence
        raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
    return {"membership": membership, "organization": org}
