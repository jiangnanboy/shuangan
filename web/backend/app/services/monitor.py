"""Monitoring service (P5): system health, tenant usage, audit index, cost view.

Cost accounting is deliberately *approximate and transparent*: the console
persists full chat text but not token metering, so tokens are estimated from
characters (0.6 char/token mixed CJK/Latin heuristic) and priced only for a
small table of known provider strings. Unknown/local models (e.g. Ollama)
report zero cost. The UI labels every figure as an estimate.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ChatMessage, ChatSession, ConnectorConfig, Membership, Organization, User
from app.services import llm_config as llm_config_service

_STARTED_AT = time.time()

# provider fragment -> USD per 1K tokens (output-ish blended estimate)
_MODEL_RATES: tuple[tuple[str, float], ...] = (
    ("gpt-4o-mini", 0.0006),
    ("gpt-4o", 0.0050),
    ("qwen-plus", 0.0008),
    ("qwen-max", 0.0040),
    ("qwen-turbo", 0.0004),
    ("deepseek-chat", 0.00027),
    ("glm-4", 0.0010),
    ("glm-4v", 0.0010),
    ("ernie", 0.0012),
    ("hunyuan", 0.0010),
    ("llama3", 0.0),  # local Ollama is free
    ("qwen2.5", 0.0),  # local Ollama
)

_CHARS_PER_TOKEN = 0.6  # mixed CJK/Latin heuristic (more chars per token)


def _model_rate(model: str) -> float:
    lower = model.lower()
    for fragment, rate in _MODEL_RATES:
        if fragment in lower:
            return rate
    return 0.0  # unknown/local → reported as free, not silently wrong


def uptime_seconds() -> float:
    return round(time.time() - _STARTED_AT, 1)


def system_status(db: Session) -> dict[str, Any]:
    """Platform health snapshot (needs /admin privileges at the route)."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        framework_version = version("shuangan-ai")
    except PackageNotFoundError:
        framework_version = "not-installed"

    orgs = db.scalar(select(func.count()).select_from(Organization)) or 0
    users = db.scalar(select(func.count()).select_from(User)) or 0
    messages = db.scalar(select(func.count()).select_from(ChatMessage)) or 0

    from app.services import gateway as gateway_service

    gw = gateway_service.get_gateway()
    return {
        "status": "ok",
        "app": get_settings().app_name,
        "env": get_settings().env,
        "shuangan_version": framework_version,
        "db": "ok",
        "uptime_seconds": uptime_seconds(),
        "counts": {"organizations": orgs, "users": users, "chat_messages": messages},
        "gateway": {
            "cached_agents": len(gw._agents),  # noqa: SLF001 — same-package diagnostics
            "started_agents": len(gw._started),  # noqa: SLF001
            "live_streams": sum(len(s) for s in gw._subscribers.values()),  # noqa: SLF001
        },
    }


def tenant_usage(db: Session) -> list[dict[str, Any]]:
    """Per-org usage rows for the platform tenant list."""
    rows: list[dict[str, Any]] = []
    for org in db.scalars(select(Organization).order_by(Organization.created_at)).all():
        members = db.scalar(
            select(func.count()).select_from(Membership).where(Membership.organization_id == org.id)
        ) or 0
        sessions = db.scalar(
            select(func.count()).select_from(ChatSession).where(ChatSession.organization_id == org.id)
        ) or 0
        messages = (
            db.scalar(
                select(func.count())
                .select_from(ChatMessage)
                .join(ChatSession, ChatSession.id == ChatMessage.session_id)
                .where(ChatSession.organization_id == org.id)
            )
            or 0
        )
        connectors = db.scalar(
            select(func.count()).select_from(ConnectorConfig).where(
                ConnectorConfig.organization_id == org.id
            )
        ) or 0
        rows.append(
            {
                "organization_id": org.id,
                "name": org.name,
                "slug": org.slug,
                "created_at": org.created_at,
                "members": members,
                "sessions": sessions,
                "messages": messages,
                "connectors": connectors,
            }
        )
    return rows


def _org_messages_since(db: Session, org_id: str, since: datetime) -> list[ChatMessage]:
    return list(
        db.scalars(
            select(ChatMessage)
            .join(ChatSession, ChatSession.id == ChatMessage.session_id)
            .where(ChatSession.organization_id == org_id, ChatMessage.created_at >= since)
            .order_by(ChatMessage.id)
        ).all()
    )


def _day_buckets(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = {}
    for m in messages:
        day = str(m.created_at)[:10]
        bucket = buckets.setdefault(day, {"day": day, "messages": 0, "chars": 0})
        bucket["messages"] += 1
        bucket["chars"] += len(m.content or "")
    return [buckets[d] for d in sorted(buckets)]


def org_usage(db: Session, org_id: str, *, days: int | None = None) -> dict[str, Any]:
    settings = get_settings()
    days = days or settings.monitor_default_days
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

    member_rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == org_id)
    ).all()
    roles: dict[str, int] = {}
    for membership, _user in member_rows:
        roles[membership.role.value] = roles.get(membership.role.value, 0) + 1

    sessions = list(
        db.scalars(
            select(ChatSession)
            .where(ChatSession.organization_id == org_id)
            .order_by(ChatSession.updated_at.desc())
        ).all()
    )
    messages = _org_messages_since(db, org_id, since)

    by_user: dict[str, dict[str, Any]] = {}
    for m in messages:
        key = m.user_id or "agent"
        entry = by_user.setdefault(
            key, {"user_id": m.user_id, "sender": m.sender_name or "双安助手", "messages": 0, "last_at": ""}
        )
        entry["messages"] += 1
        if str(m.created_at) > entry["last_at"]:
            entry["last_at"] = str(m.created_at)[:19]

    connectors = db.scalar(
        select(func.count()).select_from(ConnectorConfig).where(
            ConnectorConfig.organization_id == org_id, ConnectorConfig.enabled.is_(True)
        )
    ) or 0

    last_message_at = None
    if messages:
        last_message_at = messages[-1].created_at
    return {
        "organization_id": org_id,
        "members": len(member_rows),
        "roles": roles,
        "sessions": len(sessions),
        "connectors_enabled": connectors,
        "messages_in_window": len(messages),
        "last_activity_at": last_message_at,
        "by_user": sorted(by_user.values(), key=lambda x: x["messages"], reverse=True),
        "trend": _day_buckets(messages),
        "days": days,
    }


def audit_sessions(
    db: Session, org_id: str, *, limit: int = 100
) -> list[dict[str, Any]]:
    """Audit replay index: every session with provenance + volume summary."""
    rows = db.execute(
        select(ChatSession, User)
        .outerjoin(User, User.id == ChatSession.created_by)
        .where(ChatSession.organization_id == org_id)
        .order_by(ChatSession.updated_at.desc())
        .limit(limit)
    ).all()
    out: list[dict[str, Any]] = []
    for session, creator in rows:
        counts = dict(
            db.execute(
                select(ChatMessage.role, func.count())
                .where(ChatMessage.session_id == session.id)
                .group_by(ChatMessage.role)
            ).all()
        )
        out.append(
            {
                "session_id": session.id,
                "title": session.title,
                "created_by": creator.email if creator else "",
                "created_at": session.created_at,
                "last_message_at": session.last_message_at,
                "user_messages": int(counts.get("user", 0)),
                "assistant_messages": int(counts.get("assistant", 0)),
                "total_messages": sum(int(v) for v in counts.values()),
            }
        )
    return out


def cost_report(db: Session, org_id: str, *, days: int | None = None) -> dict[str, Any]:
    settings = get_settings()
    days = days or settings.monitor_default_days
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    messages = _org_messages_since(db, org_id, since)

    # Prefer the org's own model settings (tenant-scoped); fall back to the
    # global default. Label uses the LiteLLM form ("deepseek/deepseek-chat")
    # so the price table below can match fragments like "deepseek-chat".
    model = (
        llm_config_service.org_litellm_label(db, org_id)
        or settings.default_llm
        or "(未配置)"
    )
    rate = _model_rate(model)
    buckets = _day_buckets(messages)
    total_chars = sum(b["chars"] for b in buckets)
    total_tokens = int(total_chars / _CHARS_PER_TOKEN)
    return {
        "model": model,
        "rate_usd_per_1k_tokens": rate,
        "estimated_tokens": total_tokens,
        "estimated_cost_usd": round(total_tokens / 1000 * rate, 4),
        "days": days,
        "approximate": True,
        "series": buckets,
    }
