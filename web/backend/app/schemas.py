"""Pydantic schemas for the IAM + Agent-gateway (chat) API."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import ChatMessage, Role

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalise_email(value: str) -> str:
    email = value.strip().lower()
    if not _EMAIL_RE.match(email):
        raise ValueError("invalid email address")
    return email


# --- auth ---------------------------------------------------------------


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=160)
    # Joining an org that enabled open registration → omit organization_name and
    # set organization_id instead. Without organization_id a new org is created
    # (organization_name defaults to the full name).
    organization_id: str | None = Field(default=None, max_length=36)
    organization_name: str = Field(default="", max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _normalise_email(v)


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _normalise_email(v)


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str
    is_active: bool
    created_at: datetime


class MembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organization_id: str
    organization_name: str
    organization_slug: str
    role: Role


class MeResponse(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]


# --- organizations --------------------------------------------------------


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    open_registration: bool = False
    created_at: datetime


class OrganizationUpdate(BaseModel):
    """Org settings an admin may change (self-registration toggle etc.)."""

    open_registration: bool | None = None


class RegistrationTargetOut(BaseModel):
    """Public list of organizations that accept self-registration."""

    organization_id: str
    name: str
    slug: str


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _normalise_email(v)


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class MemberOut(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: Role
    joined_at: datetime


class RoleUpdate(BaseModel):
    role: Role


class InviteCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: Role = Role.MEMBER

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _normalise_email(v)


class InviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    role: Role
    expires_at: datetime
    accepted_at: datetime | None
    # returned for the demo/e-mail-less flow; production sends it by e-mail only
    accept_token: str = ""


class AcceptInviteRequest(BaseModel):
    token: str
    full_name: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=8, max_length=128)


class JoinInviteRequest(BaseModel):
    token: str


class ErrorResponse(BaseModel):
    detail: str


# --- agent gateway / chat (P2) ------------------------------------------


class ChatSessionCreate(BaseModel):
    title: str = Field(default="", max_length=200)


class ChatSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    title: str
    created_by: str | None
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime | None
    last_message_preview: str


class ChatMessageOut(BaseModel):
    """Serialised chat line.

    ``citations``/``requires_confirmation``/``is_fallback``/``completeness``
    are flattened from the row's ``meta`` JSON so API consumers (REST and SSE
    alike) never touch raw storage.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: str
    role: str
    kind: str
    content: str
    user_id: str | None
    sender_name: str
    created_at: datetime
    citations: list[dict[str, Any]] = Field(default_factory=list)
    requires_confirmation: bool = False
    is_fallback: bool = False
    completeness: str = "complete"


def chat_message_out(row: ChatMessage) -> ChatMessageOut:
    """Map a :class:`ChatMessage` ORM row to its API shape."""
    meta = row.meta or {}
    return ChatMessageOut(
        id=row.id,
        session_id=row.session_id,
        role=row.role,
        kind=row.kind,
        content=row.content,
        user_id=row.user_id,
        sender_name=row.sender_name,
        created_at=row.created_at,
        citations=list(meta.get("citations") or []),
        requires_confirmation=bool(meta.get("requires_confirmation", False)),
        is_fallback=bool(meta.get("is_fallback", False)),
        completeness=str(meta.get("completeness") or "complete"),
    )


class ChatSessionDetailOut(ChatSessionOut):
    messages: list[ChatMessageOut] = Field(default_factory=list)


class ChatSendRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)


class ChatSendResponse(BaseModel):
    messages: list[ChatMessageOut]  # [user message, *agent replies]


class ChatEvent(BaseModel):
    """One server-sent event over the session stream."""

    type: str  # message | turn_started | turn_done
    session_id: str
    data: dict[str, Any] = Field(default_factory=dict)


# --- connectors (P3) -----------------------------------------------------------


class ConnectorCatalogItemOut(BaseModel):
    connector_type: str
    label: str
    description: str
    kind: str
    asset_capable: bool


class ConnectorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    connector_type: str = Field(min_length=1, max_length=60)
    settings: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True
    is_primary: bool = False


class ConnectorUpdate(BaseModel):
    """Partial update. For settings, top-level keys are merged; a secret key
    whose value equals the mask keeps the currently stored secret."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    settings: dict[str, Any] | None = None
    enabled: bool | None = None
    is_primary: bool | None = None


class ConnectorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    name: str
    connector_type: str
    enabled: bool
    is_primary: bool
    # decrypted view with secret values masked — never returned in cleartext
    settings: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ConnectorTestResult(BaseModel):
    ok: bool
    message: str


# --- tenant LLM settings (P7) ------------------------------------------------


class LLMProviderCatalogItemOut(BaseModel):
    provider: str
    label: str
    description: str
    needs_api_key: bool
    needs_base_url: bool
    model_hint: str


class LLMKnownEndpointOut(BaseModel):
    """官方端点快捷填充选项（模型页 Base URL 一键填充）。"""

    label: str
    url: str
    model: str


class LLMConfigUpdate(BaseModel):
    """Upsert payload for an org's model settings.

    Semantics mirror connector PATCH: a field left ``None`` keeps the stored
    value, ``api_key`` sent as the mask (••••••••) also keeps the stored key,
    an explicit empty string clears the corresponding field/key.
    """

    provider: str | None = Field(default=None, min_length=1, max_length=24)
    model: str | None = Field(default=None, max_length=120)
    api_key: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=300)
    enabled: bool | None = None


class LLMConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organization_id: str
    provider: str
    model: str
    base_url: str
    # masked placeholder when a key is stored — never the cleartext
    api_key: str = Field(default="")
    enabled: bool
    created_at: datetime
    updated_at: datetime


class LLMStatusOut(BaseModel):
    """GET /llm view: the saved config (masked) + what the org currently uses."""

    configured: LLMConfigOut | None = None
    # what the chat agent actually talks to
    active_provider: str  # catalog key, or "" when only the global default is set
    active_model: str  # LiteLLM-ish label ("deepseek/deepseek-chat" or the raw env string)
    active_source: str  # "org" | "global" | "none"
    global_default: str = ""


class LLMTestResult(BaseModel):
    ok: bool
    message: str


# --- visual workflows (P9) ---------------------------------------------------


class WorkflowStepIn(BaseModel):
    """One step of a visual workflow (mirrors framework ``Step``, minus guard)."""

    name: str = Field(min_length=1, max_length=120)
    action: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=500)
    prompt: str = Field(default="", max_length=20000)
    template: str = Field(default="", max_length=20000)
    depends_on: list[str] = Field(default_factory=list)
    on_error: str = Field(default="stop")  # retry | skip | stop | notify
    retries: int = Field(default=0, ge=0, le=10)
    timeout_seconds: float | None = Field(default=None, gt=0)
    inputs: dict[str, Any] = Field(default_factory=dict)
    is_write: bool | None = None
    required_inputs: list[str] = Field(default_factory=list)


class WorkflowTriggerIn(BaseModel):
    type: str = Field(default="manual")  # alarm | schedule | manual | condition
    filter: dict[str, Any] = Field(default_factory=dict)


class WorkflowDefinitionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=500)
    trigger: WorkflowTriggerIn = Field(default_factory=WorkflowTriggerIn)
    steps: list[WorkflowStepIn] = Field(default_factory=list, max_length=50)
    enabled: bool = True


class WorkflowDefinitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    organization_id: str
    name: str
    description: str
    trigger_type: str
    trigger_filter: dict[str, Any] = Field(default_factory=dict)
    steps: list[WorkflowStepIn]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class WorkflowNodeOut(BaseModel):
    kind: str  # connector | service | llm | notify
    category: str
    action: str
    label: str
    description: str
    is_write: bool


class WorkflowTriggerNodeOut(BaseModel):
    value: str
    label: str
    description: str


class WorkflowNodeCatalogOut(BaseModel):
    triggers: list[WorkflowTriggerNodeOut]
    nodes: list[WorkflowNodeOut]


class WorkflowRunRequest(BaseModel):
    trigger_event: dict[str, Any] = Field(default_factory=dict)


class WorkflowRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    trigger_event: dict[str, Any] = Field(default_factory=dict)
    status: str
    result: dict[str, Any] = Field(default_factory=dict)
    error: str = Field(default="")
    created_at: datetime
