"""Agent-gateway endpoints: chat sessions, message history, send, SSE stream.

All routes are organisation-scoped: the ``organization_id`` path segment
resolves the caller's membership and every session access re-checks that the
session belongs to that organisation (404 otherwise, hiding other tenants'
sessions).

Role gates:
* viewer  — may list/read sessions, read history and stream live events;
* member+ — may create sessions and send messages;
* admin+  — may delete sessions (destructive).
"""

from __future__ import annotations

import asyncio
import json
from typing import Annotated, Any, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import MembershipDep, UserDep, get_current_user_sse
from app.models import ChatSession, Membership, Organization, Role, User, role_rank
from app.schemas import (
    ChatMessageOut,
    ChatSendRequest,
    ChatSendResponse,
    ChatSessionCreate,
    ChatSessionDetailOut,
    ChatSessionOut,
    chat_message_out,
)
from app.services.gateway import (
    get_gateway,
    messages_after,
    recent_messages,
    session_event_stream,
)

router = APIRouter(prefix="/organizations/{organization_id}/chat", tags=["chat"])
DbDep = Annotated[Session, Depends(get_db)]

SSE_HEARTBEAT_SECONDS = 15.0


# --- helpers ----------------------------------------------------------------


def _at_least(membership: Membership, minimum: Role) -> None:
    if role_rank(membership.role) < role_rank(minimum):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"requires at least role '{minimum.value}'"
        )


def _load_session(
    db: Session, membership: Membership, session_id: str
) -> ChatSession:
    session = db.get(ChatSession, session_id)
    if session is None or session.organization_id != membership.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "chat session not found")
    return session


def _member_of(db: Session, user: User, organization_id: str) -> Membership:
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.organization_id == organization_id,
        )
    )
    if membership is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not a member of this organization")
    return membership


# --- sessions ----------------------------------------------------------------


@router.get("/sessions", response_model=list[ChatSessionOut])
def list_sessions(
    membership: MembershipDep, db: DbDep
) -> list[ChatSession]:
    """Sessions of the caller's organization, most recently active first."""
    rows = db.scalars(
        select(ChatSession)
        .where(ChatSession.organization_id == membership.organization_id)
        .order_by(ChatSession.updated_at.desc(), ChatSession.created_at.desc())
    ).all()
    return list(rows)


@router.post(
    "/sessions", response_model=ChatSessionOut, status_code=status.HTTP_201_CREATED
)
def create_session(
    payload: ChatSessionCreate,
    membership: MembershipDep,
    user: UserDep,
    db: DbDep,
) -> ChatSession:
    _at_least(membership, Role.MEMBER)
    session = ChatSession(
        organization_id=membership.organization_id,
        title=(payload.title.strip() or "新会话")[:200],
        created_by=user.id,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("/sessions/{session_id}", response_model=ChatSessionDetailOut)
def get_session(
    session_id: str,
    membership: MembershipDep,
    db: DbDep,
) -> ChatSessionDetailOut:
    session = _load_session(db, membership, session_id)
    return ChatSessionDetailOut(
        **ChatSessionOut.model_validate(session).model_dump(),
        messages=[chat_message_out(m) for m in session.messages],
    )


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    membership: MembershipDep,
    db: DbDep,
) -> dict[str, Any]:
    _at_least(membership, Role.ADMIN)
    session = _load_session(db, membership, session_id)
    db.delete(session)
    db.commit()
    return {"ok": True}


# --- messages ----------------------------------------------------------------


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageOut])
def get_messages(
    session_id: str,
    membership: MembershipDep,
    db: DbDep,
    after: Annotated[int | None, Query(description="only messages with id > after")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[ChatMessageOut]:
    """Message history, oldest-first. Omit ``after`` for the latest ``limit``."""
    _load_session(db, membership, session_id)
    rows = messages_after(db, session_id, after, limit=limit)
    return [chat_message_out(m) for m in rows]


@router.post("/sessions/{session_id}/messages", response_model=ChatSendResponse)
async def send_message(
    payload: ChatSendRequest,
    session_id: str,
    membership: MembershipDep,
    user: UserDep,
    db: DbDep,
) -> ChatSendResponse:
    """Send a message and run one agent turn (blocks until the reply is ready)."""
    _at_least(membership, Role.MEMBER)
    if not payload.text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "message is empty")
    session = _load_session(db, membership, session_id)
    organization = db.get(Organization, membership.organization_id)

    gateway = get_gateway()
    rows = await gateway.handle_user_message(
        db=db, session=session, organization=organization, user=user, text=payload.text
    )
    db.commit()
    return ChatSendResponse(messages=[chat_message_out(m) for m in rows])


# --- SSE event stream ---------------------------------------------------------


@router.get("/sessions/{session_id}/events")
async def stream_events(
    session_id: str,
    organization_id: str,
    user: Annotated[User, Depends(get_current_user_sse)],
    db: DbDep,
) -> StreamingResponse:
    """Server-sent stream: replay recent history, then live events.

    Live events carry the message payloads already serialised by the gateway.
    Browser ``EventSource`` cannot set headers, so the access token is passed
    as ``?access_token=`` (HTTPS is required in production).
    """
    membership = _member_of(db, user, organization_id)
    session = _load_session(db, membership, session_id)
    gateway = get_gateway()

    async def gen() -> AsyncIterator[str]:
        # 1) history replay so a (re)connecting client is never left empty
        for row in recent_messages(db, session.id, limit=50):
            yield _sse(
                {
                    "type": "message",
                    "session_id": session.id,
                    "data": {"message": chat_message_out(row).model_dump(mode="json")},
                }
            )
        # 2) live fan-out with idle heartbeats
        async with session_event_stream(gateway, session.id) as queue:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=SSE_HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                if event.get("type") == "heartbeat":
                    continue
                yield _sse({"type": event["type"], "session_id": session.id, "data": event["data"]})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # disable nginx buffering
        },
    )


def _sse(obj: dict[str, Any]) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"
