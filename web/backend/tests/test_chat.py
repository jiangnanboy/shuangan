"""Agent-gateway (P2) end-to-end tests: sessions, send, history, RBAC, SSE.

The framework's own propose→confirm behaviour is covered in its own suite;
here we verify the *console contract* around it: message persistence, the
``requires_confirmation`` flag on stored replies, user-scoped confirmation
routing through ``handle_message``, tenancy isolation, and the SSE stream.
"""

from __future__ import annotations

import asyncio
import time
import uuid

import pytest
from fastapi.testclient import TestClient


def _email() -> str:
    return f"u{uuid.uuid4().hex[:10]}@example.com"


def _register(client: TestClient, *, org: str = "Acme Co") -> dict:
    payload = {
        "email": _email(),
        "password": "password-123",
        "full_name": "Test User",
        "organization_name": org,
    }
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    data["_email"] = payload["email"]
    return data


def _me(client: TestClient, token: str) -> dict:
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _first_org_id(me: dict) -> str:
    return me["memberships"][0]["organization_id"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _invite_and_accept(client: TestClient, owner_h: dict, org_id: str, *, role: str = "member") -> dict:
    email = _email()
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invites",
        json={"email": email, "role": role},
        headers=owner_h,
    )
    assert inv.status_code == 201, inv.text
    acc = client.post(
        "/api/v1/auth/invites/accept",
        json={"token": inv.json()["accept_token"], "full_name": "Joined", "password": "password-123"},
    )
    assert acc.status_code == 201, acc.text
    data = acc.json()
    data["_email"] = email
    return data


def _create_session(client: TestClient, org_id: str, headers: dict, title: str = "") -> dict:
    resp = client.post(
        f"/api/v1/organizations/{org_id}/chat/sessions",
        json={"title": title},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture(autouse=True)
def _clean_gateway():
    """Each test starts from a fresh in-process gateway (agents, locks, queues)."""
    from app.services import gateway as gw

    gw.reset_gateway()
    yield
    gw.reset_gateway()


# --- basic session lifecycle & RBAC ------------------------------------------


def test_chat_requires_auth_and_membership(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))

    assert client.get(f"/api/v1/organizations/{org_id}/chat/sessions").status_code == 401

    # a member of a *different* org cannot even list these sessions
    other = _register(client, org="Other Inc")
    other_org = _first_org_id(_me(client, other["access_token"]))
    denied = client.get(
        f"/api/v1/organizations/{org_id}/chat/sessions", headers=_auth(other["access_token"])
    )
    assert denied.status_code == 403
    assert other_org != org_id


def test_create_list_get_delete_session(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))

    s1 = _create_session(client, org_id, owner_h, title="排查 P-201")
    s2 = _create_session(client, org_id, owner_h)  # default title
    assert s1["title"] == "排查 P-201"
    assert s2["title"] == "新会话"
    assert s1["organization_id"] == org_id

    listed = client.get(f"/api/v1/organizations/{org_id}/chat/sessions", headers=owner_h)
    assert listed.status_code == 200
    ids = {s["id"] for s in listed.json()}
    assert ids == {s1["id"], s2["id"]}

    detail = client.get(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s1['id']}", headers=owner_h
    )
    assert detail.status_code == 200
    assert detail.json()["messages"] == []

    # only admin+ may delete
    member = _invite_and_accept(client, owner_h, org_id)
    denied = client.delete(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s1['id']}",
        headers=_auth(member["access_token"]),
    )
    assert denied.status_code == 403
    ok = client.delete(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s1['id']}", headers=owner_h
    )
    assert ok.status_code == 200
    gone = client.get(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s1['id']}", headers=owner_h
    )
    assert gone.status_code == 404


def test_viewer_can_read_but_not_write(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    s = _create_session(client, org_id, owner_h)

    viewer = _invite_and_accept(client, owner_h, org_id, role="viewer")
    vh = _auth(viewer["access_token"])
    base = f"/api/v1/organizations/{org_id}/chat"

    assert client.get(f"{base}/sessions", headers=vh).status_code == 200
    assert client.get(f"{base}/sessions/{s['id']}", headers=vh).status_code == 200
    assert client.get(f"{base}/sessions/{s['id']}/messages", headers=vh).status_code == 200

    denied = client.post(f"{base}/sessions", json={"title": "x"}, headers=vh)
    assert denied.status_code == 403
    send = client.post(
        f"{base}/sessions/{s['id']}/messages", json={"text": "hello"}, headers=vh
    )
    assert send.status_code == 403


# --- sending & persistence ----------------------------------------------------


def test_send_without_llm_returns_notice_and_persists(client: TestClient) -> None:
    """No LLM configured → the gateway answers honestly instead of faking it."""
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    s = _create_session(client, org_id, owner_h)

    resp = client.post(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        json={"text": "P-201 最近有异常吗？"},
        headers=owner_h,
    )
    assert resp.status_code == 200, resp.text
    msgs = resp.json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["content"] == "P-201 最近有异常吗？"
    assert msgs[0]["sender_name"] == "Test User"
    assert msgs[1]["kind"] == "notice"
    assert "尚未接入可用的 LLM" in msgs[1]["content"]

    # history endpoint serves the same rows, oldest-first
    history = client.get(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        headers=owner_h,
    )
    assert history.status_code == 200
    assert [m["content"] for m in history.json()] == [
        "P-201 最近有异常吗？",
        msgs[1]["content"],
    ]

    # session list preview is refreshed to the *latest* line (the notice)
    listed = client.get(f"/api/v1/organizations/{org_id}/chat/sessions", headers=owner_h)
    row = next(x for x in listed.json() if x["id"] == s["id"])
    assert "LLM" in row["last_message_preview"]


class _StubLLM:
    """Minimal framework-compatible LLM stub (canned text, no tool calls)."""

    def __init__(self, response: str) -> None:
        self.response = response

    async def complete(self, messages: list[dict], **kwargs: object) -> str:
        return self.response

    async def complete_with_tools(
        self, messages: list[dict], tools: list[dict], **kwargs: object
    ) -> dict:
        return {"content": self.response, "tool_calls": None}


class _ProposingAgent:
    """Console-side double of the framework's two-turn propose→confirm contract.

    Mirrors what the real runtime does: propose stores under
    ``(chat_id, user_id)`` and returns the prompt; an exact affirmation
    message resumes and executes for that same user only.
    """

    def __init__(self) -> None:
        self._pending_actions: dict = {}

    async def handle_message_full(self, text, *, chat_id, confirmer=None, user_id=""):
        key = (chat_id, user_id)
        pending = self._pending_actions.get(key)
        if pending is not None:
            if text.strip().lower() in {"是", "确认", "yes", "approve"}:
                self._pending_actions.pop(key, None)
                return _Response("已执行：创建工单 WO-2026-0001")
            self._pending_actions.pop(key, None)  # decline/unrelated cancels
        if "工单" in text:
            self._pending_actions[key] = (time.monotonic(),)
            return _Response("需要你确认后我才能创建工单，确认吗？")
        return _Response("P-201 是冷却水泵，当前无未关闭工单。")


class _Response:
    def __init__(self, text: str) -> None:
        self.text = text
        self.citations = []
        self.is_fallback = False
        self.completeness = "complete"


def _patch_agent_factory(client: TestClient, agent: object) -> None:
    """Point the gateway's agent factory at a single (shared) test agent."""
    from app.services import gateway as gw

    gw.AGENT_FACTORY = lambda organization, **kwargs: agent  # noqa: ARG005


def test_send_uses_real_agent(client: TestClient) -> None:
    from shuangan import Agent

    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    s = _create_session(client, org_id, owner_h)

    agent = Agent(llm=_StubLLM("P-201 是冷却水泵，振动值在正常范围内。"))
    _patch_agent_factory(client, agent)

    resp = client.post(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        json={"text": "P-201 最近有异常吗？"},
        headers=owner_h,
    )
    assert resp.status_code == 200, resp.text
    msgs = resp.json()["messages"]
    assert len(msgs) == 2
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["kind"] == "text"
    assert msgs[1]["content"] == "P-201 是冷却水泵，振动值在正常范围内。"
    assert msgs[1]["completeness"] == "complete"
    assert msgs[1]["requires_confirmation"] is False


@pytest.mark.asyncio
async def test_live_event_fanout_and_stream_cleanup() -> None:
    """SSE fan-out unit contract (TestClient cannot consume open streams)."""
    from app.services import gateway as gw

    gw_inst = gw.ChatGateway()
    async with gw.session_event_stream(gw_inst, "session-1") as queue:
        gw_inst.publish("session-1", {"type": "message", "data": {"n": 1}})
        event = await asyncio.wait_for(queue.get(), timeout=1)
        assert event == {"type": "message", "data": {"n": 1}}
    # exiting the context unsubscribed the queue
    assert gw_inst._subscribers.get("session-1") in (None, set())


def test_unauthorized_sse_token_rejected(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    s = _create_session(client, org_id, _auth(owner["access_token"]))
    resp = client.get(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/events?access_token=bogus"
    )
    assert resp.status_code == 401


def test_propose_confirm_two_turn_and_user_scoping(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    s = _create_session(client, org_id, owner_h)

    agent = _ProposingAgent()
    _patch_agent_factory(client, agent)

    # turn 1 → the write is proposed, stored reply is flagged for confirmation
    r1 = client.post(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        json={"text": "给 P-201 建一个预防性工单"},
        headers=owner_h,
    )
    assert r1.status_code == 200, r1.text
    proposed = r1.json()["messages"][1]
    assert proposed["kind"] == "text"
    assert "确认" in proposed["content"]
    assert proposed["requires_confirmation"] is True
    assert agent._pending_actions  # runtime is holding the write

    # a *different* org member saying yes does NOT execute (user scoping)
    member = _invite_and_accept(client, owner_h, org_id)
    r2 = client.post(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        json={"text": "是"},
        headers=_auth(member["access_token"]),
    )
    assert r2.status_code == 200
    assert "已执行" not in r2.json()["messages"][1]["content"]

    # the proposing owner confirms with a bare affirmative → executes
    r3 = client.post(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        json={"text": "确认"},
        headers=owner_h,
    )
    assert r3.status_code == 200, r3.text
    executed = r3.json()["messages"][1]
    assert executed["content"] == "已执行：创建工单 WO-2026-0001"
    assert executed["requires_confirmation"] is False
    assert not agent._pending_actions


def test_history_after_cursor(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    s = _create_session(client, org_id, owner_h)
    _patch_agent_factory(client, _ProposingAgent())

    send = lambda text: client.post(  # noqa: E731
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        json={"text": text},
        headers=owner_h,
    )
    send("第一个问题")
    send("P-201 建工单")
    latest = client.get(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages",
        headers=owner_h,
    ).json()
    assert len(latest) == 4  # 2 user turns + 2 agent replies
    last_id = latest[-1]["id"]
    inc = client.get(
        f"/api/v1/organizations/{org_id}/chat/sessions/{s['id']}/messages?after={last_id}",
        headers=owner_h,
    )
    assert inc.status_code == 200
    assert inc.json() == []
