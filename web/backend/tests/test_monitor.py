"""Monitoring (P5) tests: org usage, audit replay, cost view, platform admin."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

PLATFORM_EMAIL = "platform@admin.test"


def _email() -> str:
    return f"u{uuid.uuid4().hex[:10]}@example.com"


def _register(client: TestClient, *, org: str = "Plant Co", email: str | None = None) -> dict:
    payload = {
        "email": email or _email(),
        "password": "password-123",
        "full_name": "Ops User",
        "organization_name": org,
    }
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    data["_email"] = payload["email"]
    return data


def _me(client: TestClient, token: str) -> dict:
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()


def _org_id(me: dict) -> str:
    return me["memberships"][0]["organization_id"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _invite(client: TestClient, owner_h: dict, org: str, *, role: str) -> dict:
    inv = client.post(
        f"/api/v1/organizations/{org}/invites",
        json={"email": _email(), "role": role},
        headers=owner_h,
    )
    assert inv.status_code == 201, inv.text
    acc = client.post(
        "/api/v1/auth/invites/accept",
        json={"token": inv.json()["accept_token"], "full_name": "Joined", "password": "password-123"},
    )
    assert acc.status_code == 201, acc.text
    return acc.json()


@pytest.fixture(autouse=True)
def _clean_gateway():
    from app.services import gateway as gw

    gw.reset_gateway()
    yield
    gw.reset_gateway()


def _send_chat(client: TestClient, org: str, headers: dict, session_id: str, text: str) -> None:
    resp = client.post(
        f"/api/v1/organizations/{org}/chat/sessions/{session_id}/messages",
        json={"text": text},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text


def test_org_usage_aggregates_members_sessions_messages(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org = _org_id(_me(client, owner["access_token"]))
    _invite(client, owner_h, org, role="member")
    _invite(client, owner_h, org, role="viewer")

    s1 = client.post(f"/api/v1/organizations/{org}/chat/sessions", json={}, headers=owner_h).json()
    client.post(f"/api/v1/organizations/{org}/chat/sessions", json={}, headers=owner_h)
    _send_chat(client, org, owner_h, s1["id"], "P-201 振动高吗？")
    _send_chat(client, org, owner_h, s1["id"], "P-202 有工单吗？")

    usage = client.get(f"/api/v1/organizations/{org}/monitor/usage", headers=owner_h)
    assert usage.status_code == 200, usage.text
    body = usage.json()
    assert body["members"] == 3
    assert body["roles"] == {"owner": 1, "member": 1, "viewer": 1}
    assert body["sessions"] == 2
    assert body["messages_in_window"] == 4  # 2 user + 2 notice replies

    by_user = {u["user_id"]: u for u in body["by_user"]}
    owner_entry = next(u for u in body["by_user"] if u["sender"] == "Ops User")
    assert owner_entry["messages"] == 2
    assert body["trend"] and sum(b["messages"] for b in body["trend"]) == 4
    assert body["last_activity_at"]


def test_org_usage_rbac(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org = _org_id(_me(client, owner["access_token"]))
    member = _invite(client, owner_h, org, role="member")
    viewer = _invite(client, owner_h, org, role="viewer")

    url = f"/api/v1/organizations/{org}/monitor/usage"
    assert client.get(url, headers=owner_h).status_code == 200
    assert client.get(url, headers=_auth(member["access_token"])).status_code == 403
    assert client.get(url, headers=_auth(viewer["access_token"])).status_code == 403


def test_audit_sessions_index(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org = _org_id(_me(client, owner["access_token"]))
    s1 = client.post(
        f"/api/v1/organizations/{org}/chat/sessions", json={"title": "P-201 排查"}, headers=owner_h
    ).json()
    _send_chat(client, org, owner_h, s1["id"], "早上好")

    audit = client.get(f"/api/v1/organizations/{org}/monitor/sessions", headers=owner_h)
    assert audit.status_code == 200
    rows = audit.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["session_id"] == s1["id"]
    assert row["title"] == "P-201 排查"
    assert row["user_messages"] == 1
    assert row["assistant_messages"] == 1
    assert row["total_messages"] == 2
    assert row["created_by"] == owner["_email"]


def test_cost_report_approximate_and_zero_for_unconfigured(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org = _org_id(_me(client, owner["access_token"]))
    s1 = client.post(f"/api/v1/organizations/{org}/chat/sessions", json={}, headers=owner_h).json()
    _send_chat(client, org, owner_h, s1["id"], "这是一段较长的中文设备咨询内容用于成本估算。")

    resp = client.get(f"/api/v1/organizations/{org}/monitor/cost", headers=owner_h)
    assert resp.status_code == 200
    body = resp.json()
    assert body["approximate"] is True
    assert body["estimated_tokens"] > 0
    assert body["estimated_cost_usd"] == 0  # 未配置模型 → 免费计
    assert body["series"] and sum(b["messages"] for b in body["series"]) == 2


def test_platform_admin_endpoints(client: TestClient) -> None:
    regular = _register(client, org="普通租户")
    regular_h = _auth(regular["access_token"])
    assert client.get("/api/v1/admin/system", headers=regular_h).status_code == 403
    assert client.get("/api/v1/admin/tenants", headers=regular_h).status_code == 403

    # Reuse the fixed platform account if a previous (left-over) test DB has it
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": PLATFORM_EMAIL,
            "password": "password-123",
            "full_name": "Platform Ops",
            "organization_name": "运营租户",
        },
    )
    if resp.status_code == 409:  # already exists in this DB file → login
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": PLATFORM_EMAIL, "password": "password-123"},
        )
    assert resp.status_code in (201, 200), resp.text
    admin_h = _auth(resp.json()["access_token"])
    system = client.get("/api/v1/admin/system", headers=admin_h)
    assert system.status_code == 200, system.text
    body = system.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["shuangan_version"]

    tenants = client.get("/api/v1/admin/tenants", headers=admin_h)
    assert tenants.status_code == 200
    assert any("运营租户" in t["name"] or PLATFORM_EMAIL in t.get("name", "") for t in tenants.json())
