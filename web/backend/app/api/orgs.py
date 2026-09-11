"""Organization management endpoints (members, roles, invites)."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_db
from app.deps import MembershipDep, UserDep
from app.models import Invite, Membership, Organization, Role, User, role_rank, utcnow
from app.schemas import (
    InviteCreate,
    InviteOut,
    MemberOut,
    OrganizationCreate,
    OrganizationOut,
    OrganizationUpdate,
    RoleUpdate,
)
from app.security import create_invite_token, create_password_reset_token, sha256_hex
from app.services.mail import MailUnavailable, reset_email_text, send_mail

router = APIRouter(prefix="/organizations", tags=["organizations"])
DbDep = Annotated[Session, Depends(get_db)]


# --- helpers -------------------------------------------------------------


def _require_rank(actor: Membership, minimum: Role) -> None:
    if role_rank(actor.role) < role_rank(minimum):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"requires at least role '{minimum.value}'"
        )


def _member_payload(m: Membership, user: User) -> dict:
    return {
        "user_id": m.user_id,
        "email": user.email,
        "full_name": user.full_name,
        "role": m.role,
        "joined_at": m.created_at,
    }


# --- organization CRUD ------------------------------------------------------


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(payload: OrganizationCreate, user: UserDep, db: DbDep) -> Organization:
    from app.api.auth import _ensure_unique_slug

    org = Organization(name=payload.name.strip(), slug=_ensure_unique_slug(db, payload.name))
    db.add(org)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=Role.OWNER))
    db.commit()
    db.refresh(org)
    return org


@router.get("", response_model=list[OrganizationOut])
def list_my_organizations(user: UserDep, db: DbDep) -> list[Organization]:
    membership_ids = db.scalars(
        select(Membership.organization_id).where(Membership.user_id == user.id)
    ).all()
    if not membership_ids:
        return []
    return list(
        db.scalars(select(Organization).where(Organization.id.in_(membership_ids))).all()
    )


@router.get("/{organization_id}", response_model=OrganizationOut)
def get_organization(membership: MembershipDep, db: DbDep) -> Organization:
    org = db.get(Organization, membership.organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
    return org


@router.patch("/{organization_id}", response_model=OrganizationOut)
def update_organization(
    payload: OrganizationUpdate,
    membership: MembershipDep,
    db: DbDep,
) -> Organization:
    """Change org settings (e.g. allow self-registration). Admin+ only."""
    _require_rank(membership, Role.ADMIN)
    org = db.get(Organization, membership.organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
    if payload.open_registration is not None:
        org.open_registration = payload.open_registration
    db.commit()
    db.refresh(org)
    return org


def _reset_url_for(email: str) -> str:
    settings = get_settings()
    token = create_password_reset_token(email)
    return f"{settings.public_base_url.rstrip('/')}/?reset={quote(token, safe='')}"


# --- members ---------------------------------------------------------------


@router.get("/{organization_id}/members", response_model=list[MemberOut])
def list_members(membership: MembershipDep, db: DbDep) -> list[dict]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == membership.organization_id)
        .order_by(Membership.created_at)
    ).all()
    return [_member_payload(m, u) for m, u in rows]


def _get_target_membership(db: Session, organization_id: str, user_id: str) -> Membership:
    target = db.scalar(
        select(Membership).where(
            Membership.organization_id == organization_id, Membership.user_id == user_id
        )
    )
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    return target


@router.patch("/{organization_id}/members/{user_id}", response_model=MemberOut)
def change_role(
    user_id: str,
    payload: RoleUpdate,
    actor: MembershipDep,
    user: UserDep,
    db: DbDep,
) -> dict:
    if actor.user_id == user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "change your role is not allowed — ask an owner")
    _require_rank(actor, Role.ADMIN)

    target = _get_target_membership(db, actor.organization_id, user_id)
    actor_rank = role_rank(actor.role)
    target_rank = role_rank(target.role)

    if target.role == Role.OWNER and actor.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only owners may manage owners")
    if role_rank(payload.role) > actor_rank:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cannot grant a role above your own")
    if target_rank > actor_rank:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cannot modify a member above your own rank")
    if target.role == Role.OWNER and payload.role != Role.OWNER:
        remaining = db.scalar(
            select(Membership).where(
                Membership.organization_id == actor.organization_id,
                Membership.role == Role.OWNER,
                Membership.user_id != user_id,
            )
        )
        if remaining is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "organization must keep at least one owner")

    target.role = payload.role
    db.commit()
    target_user = db.get(User, user_id)
    return _member_payload(target, target_user)


@router.delete("/{organization_id}/members/me")
def leave_organization(actor: MembershipDep, db: DbDep) -> dict:
    if actor.role == Role.OWNER:
        other_owner = db.scalar(
            select(Membership).where(
                Membership.organization_id == actor.organization_id,
                Membership.role == Role.OWNER,
                Membership.user_id != actor.user_id,
            )
        )
        if other_owner is None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "transfer ownership before leaving, or delete the organization",
            )
    db.delete(actor)
    db.commit()
    return {"ok": True}


@router.delete("/{organization_id}/members/{user_id}")
def remove_member(user_id: str, actor: MembershipDep, user: UserDep, db: DbDep) -> dict:
    if actor.user_id == user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "use /leave to remove yourself")
    _require_rank(actor, Role.ADMIN)

    target = _get_target_membership(db, actor.organization_id, user_id)
    if target.role == Role.OWNER and actor.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only owners may remove owners")
    if role_rank(target.role) > role_rank(actor.role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cannot remove a member above your own rank")
    if target.role == Role.OWNER:
        remaining = db.scalar(
            select(Membership).where(
                Membership.organization_id == actor.organization_id,
                Membership.role == Role.OWNER,
                Membership.user_id != user_id,
            )
        )
        if remaining is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "organization must keep an owner")

    db.delete(target)
    db.commit()
    return {"ok": True}


@router.post("/{organization_id}/members/{user_id}/password-reset")
def generate_member_password_reset(
    user_id: str,
    actor: MembershipDep,
    db: DbDep,
) -> dict:
    """Admin fallback for "forgot password": generate a one-time reset link.

    Returns the link so the admin can copy/hand it over; when SMTP is
    configured the mail is also sent to the member automatically. Guards match
    role changes: admins may reset member/viewer, owners may reset everyone.
    """
    if actor.user_id == user_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "请使用登录页的「忘记密码」自助找回"
        )
    _require_rank(actor, Role.ADMIN)
    target = _get_target_membership(db, actor.organization_id, user_id)
    actor_rank = role_rank(actor.role)
    target_rank = role_rank(target.role)
    if target.role == Role.OWNER and actor.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only owners may reset owners")
    if target_rank > actor_rank:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cannot reset a member above your own rank")

    member_user = db.get(User, user_id)
    reset_url = _reset_url_for(member_user.email)

    settings = get_settings()
    sent = False
    if settings.smtp_configured:
        try:
            send_mail(
                settings,
                to=member_user.email,
                subject="重置你的 ShuangAn Console 密码",
                text=reset_email_text(reset_url, settings.password_reset_token_hours),
            )
            sent = True
        except MailUnavailable:
            sent = False
    return {
        "ok": True,
        "message": (
            "重置链接已生成。" + ("重置邮件已发送给该成员。" if sent else "请复制链接发给对方。")
        ),
        "reset_url": reset_url,
        "emailed": sent,
    }


# --- invites ----------------------------------------------------------------


@router.post(
    "/{organization_id}/invites", response_model=InviteOut, status_code=status.HTTP_201_CREATED
)
def create_invite(
    payload: InviteCreate,
    actor: MembershipDep,
    actor_user: UserDep,
    db: DbDep,
) -> InviteOut:
    _require_rank(actor, Role.ADMIN)
    if role_rank(payload.role) > role_rank(actor.role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cannot invite at a role above your own")

    invitee = db.scalar(select(User).where(User.email == payload.email))
    if invitee is not None:
        already = db.scalar(
            select(Membership).where(
                Membership.organization_id == actor.organization_id,
                Membership.user_id == invitee.id,
            )
        )
        if already is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "user is already a member")

    settings = get_settings()
    expires_at = utcnow() + timedelta(hours=settings.invite_token_hours)
    invite = Invite(
        organization_id=actor.organization_id,
        email=payload.email.lower(),
        role=payload.role,
        created_by=actor_user.id,
        expires_at=expires_at,
        token_hash="",
    )
    db.add(invite)
    db.flush()
    # Stateless signed token; the DB row pins org/role/expiry server-side.
    raw_token = create_invite_token(
        actor.organization_id, payload.email.lower(), payload.role.value, expires_at
    )
    invite.token_hash = sha256_hex(raw_token)
    db.commit()
    db.refresh(invite)

    return InviteOut(
        id=invite.id,
        email=invite.email,
        role=invite.role,
        expires_at=invite.expires_at,
        accepted_at=invite.accepted_at,
        accept_token=raw_token,
    )


@router.get("/{organization_id}/invites", response_model=list[InviteOut])
def list_invites(actor: MembershipDep, db: DbDep) -> list[InviteOut]:
    _require_rank(actor, Role.ADMIN)
    invites = db.scalars(
        select(Invite)
        .where(Invite.organization_id == actor.organization_id)
        # Invite has no created_at column; expiry is issued_at + a fixed window,
        # so ordering by it still lists the newest invites first.
        .order_by(Invite.expires_at.desc())
    ).all()
    return [InviteOut.model_validate(i) for i in invites]


@router.delete("/{organization_id}/invites/{invite_id}")
def revoke_invite(invite_id: str, actor: MembershipDep, db: DbDep) -> dict:
    _require_rank(actor, Role.ADMIN)
    invite = db.scalar(
        select(Invite).where(
            Invite.id == invite_id, Invite.organization_id == actor.organization_id
        )
    )
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "invite not found")
    db.delete(invite)
    db.commit()
    return {"ok": True}
