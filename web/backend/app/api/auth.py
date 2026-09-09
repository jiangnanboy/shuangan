"""Authentication & account endpoints (register / login / refresh / me / invite
accept / password reset).

Registration supports two modes:
* no ``organization_id`` — creates a brand-new organization (registrant is owner);
* ``organization_id`` pointing at an org with ``open_registration`` enabled —
  the new account joins that org directly as a plain ``member`` (no invite link),
  which is the "normal admin console" experience.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated
from urllib.parse import quote

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_db
from app.deps import UserDep, get_current_user
from app.models import Invite, Membership, Organization, Role, User, utcnow
from app.schemas import (
    AcceptInviteRequest,
    JoinInviteRequest,
    LoginRequest,
    MeResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    RefreshRequest,
    RegisterRequest,
    RegistrationTargetOut,
    TokenResponse,
    UserOut,
)
from app.security import (
    create_invite_token,
    create_password_reset_token,
    decode_invite_token,
    decode_password_reset_token,
    decode_token,
    hash_password,
    sha256_hex,
    token_of_user,
    verify_password,
)
from app import security
from app.services.mail import MailUnavailable, reset_email_text, send_mail

router = APIRouter(prefix="/auth", tags=["auth"])
DbDep = Annotated[Session, Depends(get_db)]


def _get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.lower()))


def _ensure_unique_slug(db: Session, base_slug: str) -> str:
    import re

    candidate = re.sub(r"[^a-z0-9]+", "-", base_slug.lower()).strip("-")[:60] or "org"
    original = candidate
    n = 1
    while db.scalar(select(Organization).where(Organization.slug == candidate)) is not None:
        candidate = f"{original}-{n}"
        n += 1
    return candidate


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: DbDep) -> TokenResponse:
    settings = get_settings()
    if not settings.allow_signup:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "open registration is disabled")

    if _get_user_by_email(db, payload.email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "email already registered")

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
    )
    db.add(user)
    db.flush()  # assign id before membership

    if payload.organization_id:
        # Self-register into an org whose admin enabled open registration.
        organization = db.get(Organization, payload.organization_id)
        if organization is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
        if not organization.open_registration:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "该组织未开放自助注册，请由管理员邀请后加入"
            )
        db.add(
            Membership(
                organization_id=organization.id,
                user_id=user.id,
                role=Role.MEMBER,  # new self-registered accounts are plain members
            )
        )
    else:
        # No target org → create a brand-new one (registrant becomes owner).
        name = (payload.organization_name or payload.full_name).strip() or "我的组织"
        organization = Organization(
            name=name,
            slug=_ensure_unique_slug(db, name),
        )
        db.add(organization)
        db.flush()
        db.add(Membership(organization_id=organization.id, user_id=user.id, role=Role.OWNER))

    db.commit()
    db.refresh(user)
    return TokenResponse(**token_of_user(user))


@router.get("/registration-targets", response_model=list[RegistrationTargetOut])
def registration_targets(db: DbDep) -> list[RegistrationTargetOut]:
    """Organizations that accept direct self-registration (public list)."""
    orgs = db.scalars(
        select(Organization)
        .where(Organization.open_registration.is_(True))
        .order_by(Organization.created_at)
    ).all()
    return [
        RegistrationTargetOut(organization_id=o.id, name=o.name, slug=o.slug) for o in orgs
    ]


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: DbDep) -> TokenResponse:
    user = _get_user_by_email(db, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "account disabled")
    return TokenResponse(**token_of_user(user))


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: DbDep) -> TokenResponse:
    try:
        claims = decode_token(payload.refresh_token, security.TokenType.REFRESH)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired refresh token") from exc
    user = db.get(User, claims["sub"])
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user not found or disabled")
    return TokenResponse(**token_of_user(user))


@router.get("/me", response_model=MeResponse)
def me(user: UserDep, db: DbDep) -> MeResponse:
    memberships = db.scalars(
        select(Membership).where(Membership.user_id == user.id)
    ).all()
    org_ids = [m.organization_id for m in memberships]
    orgs = db.scalars(
        select(Organization).where(Organization.id.in_(org_ids))
    ).all()
    org_by_id = {o.id: o for o in orgs}
    return MeResponse(
        user=UserOut.model_validate(user),
        memberships=[
            {
                "organization_id": m.organization_id,
                "organization_name": org_by_id[m.organization_id].name,
                "organization_slug": org_by_id[m.organization_id].slug,
                "role": m.role,
            }
            for m in memberships
        ],
    )


def _load_active_invite(db: Session, token: str) -> tuple[Invite, dict]:
    try:
        claims = decode_invite_token(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid invite token") from exc
    invite = db.scalar(
        select(Invite).where(
            Invite.organization_id == claims["sub"],
            Invite.email == claims["email"],
            Invite.token_hash == sha256_hex(token),
        )
    )
    if invite is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invite not found")
    if invite.accepted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "invite already accepted")
    if utcnow() > invite.expires_at:
        raise HTTPException(status.HTTP_410_GONE, "invite expired")
    return invite, claims


@router.post("/invites/accept", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def accept_invite(payload: AcceptInviteRequest, db: DbDep) -> TokenResponse:
    """Create an account and join the invited organization."""
    invite, claims = _load_active_invite(db, payload.token)

    existing = _get_user_by_email(db, claims["email"])
    if existing is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "an account with this email already exists — log in and use /invites/join",
        )
    user = User(
        email=claims["email"],
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=invite.organization_id, user_id=user.id, role=invite.role))
    invite.accepted_at = utcnow()
    db.commit()
    db.refresh(user)
    return TokenResponse(**token_of_user(user))


@router.post("/invites/join", response_model=TokenResponse)
def join_invite(payload: JoinInviteRequest, user: UserDep, db: DbDep) -> TokenResponse:
    """Join the invited organization with the currently logged-in account."""
    invite, claims = _load_active_invite(db, payload.token)
    if user.email != claims["email"]:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "invite was issued to a different email address",
        )
    existing = db.scalar(
        select(Membership).where(
            Membership.organization_id == invite.organization_id,
            Membership.user_id == user.id,
        )
    )
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "already a member")
    db.add(Membership(organization_id=invite.organization_id, user_id=user.id, role=invite.role))
    invite.accepted_at = utcnow()
    db.commit()
    return TokenResponse(**token_of_user(user))


# --- password reset ---------------------------------------------------------


@router.post("/password-reset/request")
def request_password_reset(payload: PasswordResetRequest, db: DbDep) -> dict:
    """Request a reset link for an email.

    Answers identically whether the account exists or not (no account
    enumeration). When SMTP is configured a reset link is emailed; otherwise
    the org admin generates the link from the members page and hands it over.
    """
    settings = get_settings()
    user = _get_user_by_email(db, payload.email)
    if (
        user is not None
        and user.is_active
        and settings.smtp_configured
    ):
        token = create_password_reset_token(user.email)
        url = (
            f"{settings.public_base_url.rstrip('/')}/?reset={quote(token, safe='')}"
        )
        try:
            send_mail(
                settings,
                to=user.email,
                subject="重置你的 ShuangAn Console 密码",
                text=reset_email_text(url, settings.password_reset_token_hours),
            )
        except MailUnavailable:
            pass  # fall back to the admin-generated link path
    return {
        "ok": True,
        "message": (
            "如果该邮箱已注册，重置邮件已发送。若部署未配置 SMTP，"
            "请联系组织管理员在「成员」页生成重置链接。"
        ),
    }


@router.post("/password-reset/confirm")
def confirm_password_reset(payload: PasswordResetConfirm, db: DbDep) -> dict:
    """Set a new password using a valid reset token."""
    try:
        email = decode_password_reset_token(payload.token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "重置链接无效或已过期，请重新申请。"
        ) from exc
    user = _get_user_by_email(db, email)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "account not found or disabled")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"ok": True, "message": "密码已重置，请使用新密码登录。"}
