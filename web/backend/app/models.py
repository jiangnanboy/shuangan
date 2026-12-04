"""Console domain models — multi-tenant IAM.

Relationships:
- ``User`` <-> ``Organization`` is many-to-many through ``Membership``
  (role = owner / admin / member / viewer).
- ``Invite`` scopes a prospective member to one organization and one role.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (SQLite/PostgreSQL portable)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Role(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class TokenType(str, enum.Enum):
    ACCESS = "access"
    REFRESH = "refresh"


# Store enum *values* ("owner") rather than names ("OWNER") for readable DB rows.
_ROLE_ENUM = Enum(Role, values_callable=lambda e: [m.value for m in e])


class User(Base):
    __tablename__ = "console_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    full_name: Mapped[str] = mapped_column(String(160), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    memberships: Mapped[list[Membership]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Organization(Base):
    __tablename__ = "console_organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    # When enabled, anyone can self-register directly into this organization as
    # a plain member (no invite link needed) — the "plain admin console" feel.
    open_registration: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    memberships: Mapped[list[Membership]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )


class Membership(Base):
    __tablename__ = "console_memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_organizations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[Role] = mapped_column(_ROLE_ENUM, default=Role.MEMBER)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    organization: Mapped[Organization] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")


class Invite(Base):
    __tablename__ = "console_invites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_organizations.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320), index=True)
    role: Mapped[Role] = mapped_column(_ROLE_ENUM, default=Role.MEMBER)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)  # sha256 of raw token
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime())
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)

    __table_args__ = (UniqueConstraint("organization_id", "email", name="uq_invite_org_email"),)

    # invite text payload (email + org) is signed inside the token itself for
    # stateless verification; the DB row pins org/role/expiry server-side.
    organization: Mapped[Organization] = relationship()


class ConnectorConfig(Base):
    """A tenant-scoped connector declaration feeding the org's Agent.

    ``settings`` mirrors the framework connector kwargs. Values whose key looks
    secret (token/secret/key/password) are encrypted at rest (Fernet, prefix
    ``enc:v1:``) by :mod:`app.services.crypto`; the API never returns them in
    cleartext. At most one *asset-capable* connector may exist per org — the
    Agent has a single CMMS for write dispatch.
    """

    __tablename__ = "console_connector_configs"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_connector_org_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_organizations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))  # display name, unique per org
    connector_type: Mapped[str] = mapped_column(String(60), index=True)  # catalog key
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # secrets encrypted in-place
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)

    organization: Mapped[Organization] = relationship()


class OrgLLMConfig(Base):
    """One LLM/provider configuration per organization (single row per org).

    Powers the tenant-scoped model settings page: each organization picks a
    provider (local Ollama, DeepSeek cloud, or any OpenAI-compatible relay),
    fills in the model name and — for cloud providers — an API key. The key is
    encrypted at rest (Fernet, prefix ``enc:v1:``) by :mod:`app.services.crypto`
    and never returned in cleartext.

    When no row is enabled, the console falls back to the global
    ``SHUANG_CONSOLE_DEFAULT_LLM`` env default so deployments that run a single
    shared model keep working unchanged.
    """

    __tablename__ = "console_org_llm_configs"

    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_organizations.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(24), default="ollama")  # catalog key
    model: Mapped[str] = mapped_column(String(120), default="")  # e.g. llama3:8b / deepseek-chat
    api_key: Mapped[str] = mapped_column(String(512), default="")  # encrypted ciphertext at rest
    base_url: Mapped[str] = mapped_column(String(300), default="")  # optional endpoint override
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)

    organization: Mapped[Organization] = relationship()


class ChatSession(Base):
    """An agent conversation shared by the members of one organization.

    ``ChatSession.id`` doubles as the framework ``chat_id`` for the org's
    agent — the pending-write confirmation store inside the agent is scoped
    by ``(chat_id, user_id)``, so only the user who proposed a write can
    confirm it (cross-tenant safety comes from one agent instance per org).
    """

    __tablename__ = "console_chat_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_organizations.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="新会话")
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)
    # Denormalised digest so the session list never scans the message table.
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    last_message_preview: Mapped[str] = mapped_column(String(240), default="")

    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="ChatMessage.id"
    )


class ChatMessage(Base):
    """One persisted line of a chat session (user turn or agent reply).

    ``id`` is a per-database monotonic integer — it is the pagination cursor
    and the SSE "you have seen up to here" marker. ``meta`` carries the
    structured Agent output: ``citations``, ``is_fallback``, ``completeness``
    and ``requires_confirmation`` (the two-turn write-proposal flag).
    """

    __tablename__ = "console_chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_chat_sessions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="SET NULL"), nullable=True
    )
    sender_name: Mapped[str] = mapped_column(String(200), default="")  # denormalised for display
    role: Mapped[str] = mapped_column(String(16))  # "user" | "assistant"
    kind: Mapped[str] = mapped_column(String(16), default="text")  # text | notice | error
    content: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


class WorkflowDefinition(Base):
    """A tenant-scoped visual workflow definition.

    ``trigger_type`` / ``trigger_filter`` / ``steps`` mirror the framework's
    ``Trigger`` and ``Step`` dataclasses as JSON, so the visual builder can
    round-trip a workflow through ``app.services.workflows`` without touching
    framework code. ``GuardCondition`` is intentionally unsupported here (its
    ``check`` field is a Python callable that cannot be serialised safely).
    """

    __tablename__ = "console_workflow_definitions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_organizations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(500), default="")
    trigger_type: Mapped[str] = mapped_column(String(24), default="manual")
    trigger_filter: Mapped[dict] = mapped_column(JSON, default=dict)
    steps: Mapped[list] = mapped_column(JSON, default=list)  # serialized Step list
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)

    organization: Mapped[Organization] = relationship()


class WorkflowRun(Base):
    """One execution of a workflow definition (manual trigger, phase 1)."""

    __tablename__ = "console_workflow_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workflow_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("console_workflow_definitions.id", ondelete="CASCADE"), index=True
    )
    trigger_event: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | success | failed
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("console_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    workflow: Mapped[WorkflowDefinition] = relationship()


# Helpers ----------------------------------------------------------------


def role_rank(role: Role) -> int:
    """Ordering used for role escalation checks (owner highest)."""
    return {Role.VIEWER: 0, Role.MEMBER: 1, Role.ADMIN: 2, Role.OWNER: 3}[role]
