"""IAM end-to-end API tests: registration, login, refresh, tenancy, RBAC, invites."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def _email() -> str:
    return f"u{uuid.uuid4().hex[:10]}@example.com"


def _register(client: TestClient, *, org: str = "Acme Co", role: str | None = None) -> dict:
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
    data["_password"] = payload["password"]
    return data


def _me(client: TestClient, token: str) -> dict:
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _first_org_id(me: dict) -> str:
    assert me["memberships"], "expected at least one membership"
    return me["memberships"][0]["organization_id"]


# --- auth ------------------------------------------------------------------


def test_register_creates_owner_membership(client: TestClient) -> None:
    reg = _register(client)
    me = _me(client, reg["access_token"])
    assert me["user"]["email"] == reg["_email"]
    assert len(me["memberships"]) == 1
    m = me["memberships"][0]
    assert m["role"] == "owner"
    assert m["organization_name"] == "Acme Co"


def test_login_ok_and_wrong_password(client: TestClient) -> None:
    reg = _register(client)
    ok = client.post(
        "/api/v1/auth/login",
        json={"email": reg["_email"], "password": reg["_password"]},
    )
    assert ok.status_code == 200
    bad = client.post(
        "/api/v1/auth/login",
        json={"email": reg["_email"], "password": "wrong-password"},
    )
    assert bad.status_code == 401


def test_refresh_returns_fresh_access_token(client: TestClient) -> None:
    reg = _register(client)
    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": reg["refresh_token"]})
    assert resp.status_code == 200
    assert resp.json()["access_token"]


def test_endpoints_require_auth(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/organizations").status_code == 401
    resp = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert resp.status_code == 401


def test_duplicate_email_conflict(client: TestClient) -> None:
    payload = {
        "email": _email(),
        "password": "password-123",
        "full_name": "Dupe",
        "organization_name": "Org A",
    }
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    assert client.post("/api/v1/auth/register", json=payload).status_code == 409


# --- tenancy / members -----------------------------------------------------


def test_create_second_org_and_list(client: TestClient) -> None:
    reg = _register(client)
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    created = client.post(
        "/api/v1/organizations", json={"name": "Second Org"}, headers=headers
    )
    assert created.status_code == 201
    orgs = client.get("/api/v1/organizations", headers=headers)
    assert orgs.status_code == 200
    assert len(orgs.json()) == 2


def test_non_member_cannot_access_org(client: TestClient) -> None:
    a = _register(client, org="OrgA")
    b = _register(client, org="OrgB")
    me_b = _me(client, b["access_token"])
    org_a = _first_org_id(_me(client, a["access_token"]))
    resp = client.get(
        f"/api/v1/organizations/{org_a}/members",
        headers={"Authorization": f"Bearer {b['access_token']}"},
    )
    assert resp.status_code == 403
    assert _first_org_id(me_b) != org_a


def test_member_role_change_and_guardrails(client: TestClient) -> None:
    owner = _register(client)
    owner_h = {"Authorization": f"Bearer {owner['access_token']}"}
    org_id = _first_org_id(_me(client, owner["access_token"]))

    # invite + accept a member
    member_email = _email()
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invites",
        json={"email": member_email, "role": "member"},
        headers=owner_h,
    )
    assert inv.status_code == 201, inv.text
    token = inv.json()["accept_token"]
    accept = client.post(
        "/api/v1/auth/invites/accept",
        json={"token": token, "full_name": "Member", "password": "password-123"},
    )
    assert accept.status_code == 201, accept.text
    member = accept.json()
    member_h = {"Authorization": f"Bearer {member['access_token']}"}

    # member list visible to member, invite forbidden for member
    assert client.get(f"/api/v1/organizations/{org_id}/members", headers=member_h).status_code == 200
    denied = client.post(
        f"/api/v1/organizations/{org_id}/invites",
        json={"email": _email(), "role": "member"},
        headers=member_h,
    )
    assert denied.status_code == 403

    # member cannot promote itself; owner can demote the owner? no
    self_promote = client.patch(
        f"/api/v1/organizations/{org_id}/members/{_me(client, member['access_token'])['user']['id']}",
        json={"role": "admin"},
        headers=member_h,
    )
    assert self_promote.status_code in (400, 403)

    # owner promotes member -> admin
    member_id = _me(client, member["access_token"])["user"]["id"]
    promote = client.patch(
        f"/api/v1/organizations/{org_id}/members/{member_id}",
        json={"role": "admin"},
        headers=owner_h,
    )
    assert promote.status_code == 200, promote.text
    assert promote.json()["role"] == "admin"


def test_invite_join_existing_user(client: TestClient) -> None:
    alice = _register(client, org="Alice Inc")
    alice_h = {"Authorization": f"Bearer {alice['access_token']}"}
    org_id = _first_org_id(_me(client, alice["access_token"]))

    bob = _register(client, org="Bob Inc")
    bob_h = {"Authorization": f"Bearer {bob['access_token']}"}

    inv = client.post(
        f"/api/v1/organizations/{org_id}/invites",
        json={"email": bob["_email"], "role": "member"},
        headers=alice_h,
    )
    assert inv.status_code == 201

    join = client.post(
        "/api/v1/auth/invites/join",
        json={"token": inv.json()["accept_token"]},
        headers=bob_h,
    )
    assert join.status_code == 200, join.text
    me = _me(client, join.json()["access_token"])
    assert len(me["memberships"]) == 2

    # accepting (creating) with an existing email must be rejected
    conflict = client.post(
        "/api/v1/auth/invites/accept",
        json={"token": inv.json()["accept_token"], "full_name": "Bob", "password": "password-123"},
    )
    assert conflict.status_code == 409


def test_owner_cannot_leave_last_org_and_remove_last_owner(client: TestClient) -> None:
    owner = _register(client)
    owner_h = {"Authorization": f"Bearer {owner['access_token']}"}
    org_id = _first_org_id(_me(client, owner["access_token"]))
    me = _me(client, owner["access_token"])
    user_id = me["user"]["id"]

    leave = client.delete(f"/api/v1/organizations/{org_id}/members/me", headers=owner_h)
    assert leave.status_code == 400  # must keep an owner

    remove = client.delete(
        f"/api/v1/organizations/{org_id}/members/{user_id}", headers=owner_h
    )
    assert remove.status_code == 400  # cannot remove the last owner via /remove either
