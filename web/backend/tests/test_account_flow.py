""""Normal console" account UX tests: open self-registration into an org,
org-level toggle, and password reset (admin-generated link + confirm/login)."""

from __future__ import annotations

import re
import uuid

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
    resp = client.get("/api/v1/auth/me", headers=_auth(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _first_org_id(me: dict) -> str:
    return me["memberships"][0]["organization_id"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --- open self-registration -------------------------------------------------


def test_open_registration_defaults_off_and_is_admin_gated(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    org_url = f"/api/v1/organizations/{org_id}"

    # other tests may have opened orgs in the shared session DB — scope by this org
    assert org_id not in {t["organization_id"] for t in client.get("/api/v1/auth/registration-targets").json()}

    detail = client.get(org_url, headers=owner_h).json()
    assert detail["open_registration"] is False

    toggled = client.patch(org_url, json={"open_registration": True}, headers=owner_h)
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["open_registration"] is True
    assert org_id in {t["organization_id"] for t in client.get("/api/v1/auth/registration-targets").json()}

    # cleanup so later tests never see this org as open
    client.patch(org_url, json={"open_registration": False}, headers=owner_h)


def test_self_registration_joins_open_org_as_member(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    client.patch(f"/api/v1/organizations/{org_id}", json={"open_registration": True}, headers=owner_h)

    # A brand-new account registers straight into the org (plain member).
    join = client.post(
        "/api/v1/auth/register",
        json={"email": _email(), "password": "password-456", "full_name": "Newbie", "organization_id": org_id},
    )
    assert join.status_code == 201, join.text
    me = _me(client, join.json()["access_token"])
    assert [m for m in me["memberships"] if m["organization_id"] == org_id][0]["role"] == "member"

    members = client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_h).json()
    assert len(members) == 2
    joined = [m for m in members if m["email"] == me["user"]["email"]][0]
    assert joined["role"] == "member"


def test_self_registration_rejected_when_org_not_open(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    blocked = client.post(
        "/api/v1/auth/register",
        json={"email": _email(), "password": "password-456", "full_name": "Sneaky", "organization_id": org_id},
    )
    assert blocked.status_code == 403
    assert "开放" in blocked.json()["detail"]


# --- password reset ---------------------------------------------------------


def test_admin_generates_reset_link_and_user_changes_password(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    client.patch(f"/api/v1/organizations/{org_id}", json={"open_registration": True}, headers=owner_h)

    join = client.post(
        "/api/v1/auth/register",
        json={"email": _email(), "password": "old-pass-123", "full_name": "Member A", "organization_id": org_id},
    ).json()
    member_id = _me(client, join["access_token"])["user"]["id"]

    reset = client.post(
        f"/api/v1/organizations/{org_id}/members/{member_id}/password-reset",
        headers=owner_h,
    )
    assert reset.status_code == 200, reset.text
    body = reset.json()
    assert body["ok"] is True
    assert "?reset=" in body["reset_url"]
    token = re.search(r"reset=([^&]+)", body["reset_url"]).group(1)

    confirm = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "brand-new-pass-9"},
    )
    assert confirm.status_code == 200, confirm.text

    members = client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_h).json()
    member_email = [m for m in members if m["user_id"] == member_id][0]["email"]

    new_ok = client.post("/api/v1/auth/login", json={"email": member_email, "password": "brand-new-pass-9"})
    assert new_ok.status_code == 200, new_ok.text
    old_fail = client.post("/api/v1/auth/login", json={"email": member_email, "password": "old-pass-123"})
    assert old_fail.status_code == 401


def test_reset_guards_and_bad_token(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))

    # admin may not reset the owner (or themselves)
    owner_id = _me(client, owner["access_token"])["user"]["id"]
    self_reset = client.post(
        f"/api/v1/organizations/{org_id}/members/{owner_id}/password-reset",
        headers=owner_h,
    )
    assert self_reset.status_code == 400

    bad = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": "not-a-token", "new_password": "whatever-123"},
    )
    assert bad.status_code == 400


def test_forgot_password_request_is_generic_without_smtp(client: TestClient) -> None:
    owner = _register(client)
    # existing & unknown emails get the same generic answer (no enumeration)
    known = client.post("/api/v1/auth/password-reset/request", json={"email": owner["_email"]})
    unknown = client.post("/api/v1/auth/password-reset/request", json={"email": "ghost@example.com"})
    assert known.status_code == 200
    assert unknown.status_code == 200
    assert known.json()["message"] == unknown.json()["message"]
