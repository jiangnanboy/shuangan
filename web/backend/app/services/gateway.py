"""ChatGateway — the console's Agent gateway.

Owns one framework :class:`Agent` per organization and exposes a single
turn-entry point used by the REST/send and the SSE stream:

* turns against the same session are serialised (an in-process per-session
  ``asyncio.Lock``) so agent-local per-chat state — entity resolution, chunk
  registry, the pending-write store — is never interleaved;
* every line (user text and agent replies) is persisted to ``ChatMessage``
  rows, which is what both history reads and the SSE replay serve;
* live events are fanned out to subscribed ``GET /events`` streams.

Confirmation contract (two-turn degrade, owned by the framework):

1. a write the model asks for is **not executed**; the runtime stores it under
   ``(chat_id=session.id, user_id=user.id)`` and ends the turn asking the user;
2. the console detects the pending entry after the turn and marks the assistant
   message ``requires_confirmation`` so the UI can render approve/decline
   affordances;
3. the user's next message that is exactly an affirmation token ("是", "确认",
   "yes", …) resumes the pending write; anything else cancels it. Only the user
   who proposed can confirm — the runtime key includes ``user_id``.

Note on deployment: agent state lives in this process. Uvicorn should run a
single worker (or sticky sessions + an external broker) until P6 formalises a
multi-worker event backend.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ChatMessage, ChatSession, Organization, User, utcnow
from app.schemas import chat_message_out
from app.services.agents import build_agent_for_org
from app.services.connectors import load_agent_specs
from app.services import llm_config as llm_config_service

logger = structlog.get_logger(__name__)

# Overridable in tests / P3 config wiring: anything with the same signature.
AGENT_FACTORY = build_agent_for_org


class ChatGateway:
    """In-process gateway: per-org agents + per-session serialisation + SSE fan-out."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._agents: dict[str, Any] = {}
        self._started: set[str] = set()  # org ids whose agent boot finished (or failed)
        self._locks: dict[str, asyncio.Lock] = {}
        self._subscribers: dict[str, set[asyncio.Queue]] = {}

    # ------------------------------------------------------------------
    # Agent lifecycle
    # ------------------------------------------------------------------

    def get_agent(
        self,
        organization: Organization,
        specs: list[dict[str, Any]],
        db: Session,
    ) -> Any | None:
        """Return the org's cached agent (or ``None`` when no LLM is configured).

        ``specs`` are the org's decrypted connector declarations and ``db`` is
        used to read the org's model settings; the factory turns both into live
        framework instances. Saving either invalidates the cache so the next
        message rebuilds with the new wiring.
        """
        if organization.id not in self._agents:
            self._agents[organization.id] = AGENT_FACTORY(
                organization,
                connector_specs=specs,
                llm_config=llm_config_service.effective_org_llm(db, organization.id),
            )
        return self._agents[organization.id]

    async def ensure_agent_ready(self, organization: Organization, agent: Any) -> None:
        """Boot the agent once (connect connectors + load assets), tolerating failure.

        Runs ``agent.start()`` exactly once per org. A failed boot is recorded
        so a flaky upstream connector does not stall every subsequent turn —
        the error is logged and the org keeps answering without assets until
        the connector config is fixed (which invalidates the cached agent).
        """
        org_id = organization.id
        if org_id in self._started or not hasattr(agent, "start"):
            return
        self._started.add(org_id)
        try:
            await asyncio.wait_for(
                agent.start(), timeout=self._settings.agent_start_timeout_seconds
            )
        except asyncio.TimeoutError:
            logger.error("agent_start_timeout", organization_id=org_id)
        except Exception as exc:  # connector connect/load failures
            logger.warning(
                "agent_start_failed",
                organization_id=org_id,
                error=str(exc)[:300],
            )

    def invalidate_agent(self, organization_id: str) -> None:
        """Drop a cached agent (call after connector/model config changes)."""
        self._agents.pop(organization_id, None)
        self._started.discard(organization_id)
        logger.info("agent_invalidated", organization_id=organization_id)

    # ------------------------------------------------------------------
    # Turn execution (called by the send endpoint)
    # ------------------------------------------------------------------

    async def handle_user_message(
        self,
        *,
        db: Session,
        session: ChatSession,
        organization: Organization,
        user: User,
        text: str,
    ) -> list[ChatMessage]:
        """Persist the user message, run one agent turn, persist the reply(ies).

        Returns the newly created rows (the user line plus every agent reply).
        """
        user_row = self._append_message(
            db,
            session,
            user_id=user.id,
            sender_name=user.full_name or user.email,
            role="user",
            kind="text",
            content=text,
        )
        self.publish(session.id, {"type": "message", "data": {"message": self._payload(user_row)}})

        lock = self._session_lock(session.id)
        async with lock:
            self.publish(
                session.id,
                {"type": "turn_started", "data": {"message_id": user_row.id}},
            )
            specs = load_agent_specs(db, organization.id)
            agent = self.get_agent(organization, specs, db)
            if agent is None:
                replies = [self._notice(db, session)]
            else:
                await self.ensure_agent_ready(organization, agent)
                replies = await self._run_agent_turn(
                    db, session, agent, user_id=user.id, text=text
                )
        for reply in replies:
            self.publish(session.id, {"type": "turn_done", "data": {"message": self._payload(reply)}})
        return [user_row, *replies]

    async def _run_agent_turn(
        self,
        db: Session,
        session: ChatSession,
        agent: Any,
        *,
        user_id: str,
        text: str,
    ) -> list[ChatMessage]:
        try:
            response = await asyncio.wait_for(
                agent.handle_message_full(text, chat_id=session.id, user_id=user_id),
                timeout=self._settings.chat_turn_timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.error("chat_turn_timeout", session_id=session.id)
            return [
                self._assistant_row(
                    db,
                    session,
                    kind="error",
                    content="本次回复超时（超过设定的回合时限），请拆分问题后重试。",
                    meta={},
                )
            ]
        except Exception as exc:  # LLMError, connector failures, …
            logger.error("chat_turn_failed", session_id=session.id, error=str(exc)[:300])
            return [
                self._assistant_row(
                    db,
                    session,
                    kind="error",
                    content=self._settings.chat_llm_error_message,
                    meta={},
                )
            ]

        meta: dict[str, Any] = {
            "citations": [c.model_dump() for c in getattr(response, "citations", [])],
            "is_fallback": bool(getattr(response, "is_fallback", False)),
            "completeness": str(getattr(response, "completeness", "complete")),
            "requires_confirmation": self._has_pending(agent, session.id, user_id),
        }
        return [
            self._assistant_row(
                db,
                session,
                kind="text",
                content=getattr(response, "text", ""),
                meta=meta,
            )
        ]

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------

    def _append_message(
        self,
        db: Session,
        session: ChatSession,
        *,
        user_id: str | None,
        sender_name: str,
        role: str,
        kind: str,
        content: str,
        meta: dict[str, Any] | None = None,
    ) -> ChatMessage:
        row = ChatMessage(
            session_id=session.id,
            user_id=user_id,
            sender_name=sender_name,
            role=role,
            kind=kind,
            content=content,
            meta=meta or {},
        )
        db.add(row)
        db.flush()
        self._touch_session(db, session, content)
        return row

    def _assistant_row(
        self,
        db: Session,
        session: ChatSession,
        *,
        kind: str,
        content: str,
        meta: dict[str, Any],
    ) -> ChatMessage:
        return self._append_message(
            db,
            session,
            user_id=None,
            sender_name="",
            role="assistant",
            kind=kind,
            content=content,
            meta=meta,
        )

    def _notice(self, db: Session, session: ChatSession) -> ChatMessage:
        return self._assistant_row(
            db,
            session,
            kind="notice",
            content=self._settings.chat_llm_notice_message,
            meta={},
        )

    @staticmethod
    def _touch_session(db: Session, session: ChatSession, preview: str) -> None:
        session.last_message_at = utcnow()
        session.updated_at = utcnow()
        session.last_message_preview = (preview or "").replace("\n", " ")[:240]

    @staticmethod
    def _payload(row: ChatMessage) -> dict[str, Any]:
        """JSON-ready API dict for one message row (used by SSE fan-out)."""
        return chat_message_out(row).model_dump(mode="json")

    # ------------------------------------------------------------------
    # Pending-write detection (two-turn propose → confirm)
    # ------------------------------------------------------------------

    @staticmethod
    def _has_pending(agent: Any, session_id: str, user_id: str) -> bool:
        """True when the runtime is holding a confirmable write for this actor."""
        store = getattr(agent, "_pending_actions", None)
        if not isinstance(store, dict):
            return False
        return (session_id, user_id) in store

    # ------------------------------------------------------------------
    # Concurrency
    # ------------------------------------------------------------------

    def _session_lock(self, session_id: str) -> asyncio.Lock:
        return self._locks.setdefault(session_id, asyncio.Lock())

    # ------------------------------------------------------------------
    # SSE fan-out
    # ------------------------------------------------------------------

    def subscribe(self, session_id: str) -> asyncio.Queue:
        """Register a live-event queue for ``session_id``."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subscribers.setdefault(session_id, set()).add(queue)
        return queue

    def unsubscribe(self, session_id: str, queue: asyncio.Queue) -> None:
        subs = self._subscribers.get(session_id)
        if subs is None:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(session_id, None)

    def publish(self, session_id: str, event: dict[str, Any]) -> None:
        """Fan a chat event out to every subscribed stream (best-effort)."""
        for queue in tuple(self._subscribers.get(session_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                self._subscribers.get(session_id, set()).discard(queue)


# ---------------------------------------------------------------------------
# Query helpers + stream lifecycle
# ---------------------------------------------------------------------------


def recent_messages(db: Session, session_id: str, *, limit: int = 50) -> list[ChatMessage]:
    """Last ``limit`` messages of a session, oldest-first (SSE replay seed)."""
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


def messages_after(
    db: Session, session_id: str, after_id: int | None, *, limit: int = 200
) -> list[ChatMessage]:
    """Messages newer than ``after_id``, ascending (capped at ``limit``)."""
    stmt = select(ChatMessage).where(ChatMessage.session_id == session_id)
    if after_id is not None:
        stmt = stmt.where(ChatMessage.id > after_id).order_by(ChatMessage.id.asc()).limit(limit)
        return list(db.scalars(stmt).all())
    rows = db.scalars(stmt.order_by(ChatMessage.id.desc()).limit(limit)).all()
    return list(reversed(rows))


@asynccontextmanager
async def session_event_stream(
    gateway: ChatGateway, session_id: str
) -> AsyncIterator[asyncio.Queue]:
    """Yield a live-event queue for one SSE connection; clean up on close."""
    queue = gateway.subscribe(session_id)
    try:
        yield queue
    finally:
        gateway.unsubscribe(session_id, queue)


# --- process-wide gateway instance -----------------------------------------

_gateway: ChatGateway | None = None


def get_gateway() -> ChatGateway:
    """Return the shared in-process gateway (lazily created)."""
    global _gateway
    if _gateway is None:
        _gateway = ChatGateway()
    return _gateway


def reset_gateway() -> None:
    """Drop the shared gateway (used by tests between cases)."""
    global _gateway
    _gateway = None
