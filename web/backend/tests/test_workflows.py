"""Visual workflow (P9) tests: node catalog, CRUD, run, run history, RBAC."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


def _email() -> str:
    return f"u{uuid.uuid4().hex[:10]}@example.com"


def _register(client: TestClient, *, org: str = "Workflow Co") -> dict:
    payload = {
        "email": _email(),
        "password": "password-123",
        "full_name": "Workflow User",
        "organization_name": org,
    }
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _me(client: TestClient, token: str) -> dict:
    resp = client.get("/api/v1/auth/me", headers=_auth(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _first_org_id(me: dict) -> str:
    return me["memberships"][0]["organization_id"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _invite_and_accept(client: TestClient, owner_h: dict, org_id: str, *, role: str) -> dict:
    inv = client.post(
        f"/api/v1/organizations/{org_id}/invites",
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


def _workflow_payload() -> dict:
    return {
        "name": "到期计划扫描",
        "description": "扫描未来 14 天到期的维护计划",
        "trigger": {"type": "manual", "filter": {}},
        "steps": [
            {
                "name": "scan",
                "action": "maintenance_scheduler.scan_due_plans",
                "inputs": {"horizon_days": "14"},
                "on_error": "stop",
            }
        ],
        "enabled": True,
    }


def test_node_catalog_returns_triggers_and_nodes(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    resp = client.get(
        f"/api/v1/organizations/{org_id}/workflows/nodes", headers=_auth(owner["access_token"])
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    triggers = {t["value"] for t in body["triggers"]}
    assert {"manual", "alarm", "schedule", "condition"} <= triggers

    actions = {n["action"] for n in body["nodes"]}
    # fixed special nodes + at least one connector capability + a domain service
    assert "agent.reason" in actions
    assert "channels.send_message" in actions
    assert "failure_analyzer.diagnose" in actions
    assert "cmms.read_assets" in actions
    # every node carries the fields the palette needs
    for node in body["nodes"]:
        assert {"kind", "category", "action", "label", "description", "is_write"} <= set(node)


def test_create_list_get_update_delete(client: TestClient) -> None:
    owner = _register(client)
    token = owner["access_token"]
    org_id = _first_org_id(_me(client, token))
    base = f"/api/v1/organizations/{org_id}/workflows"

    # create
    created = client.post(base, json=_workflow_payload(), headers=_auth(token))
    assert created.status_code == 201, created.text
    wf = created.json()
    assert wf["name"] == "到期计划扫描"
    assert wf["trigger_type"] == "manual"
    assert wf["steps"][0]["action"] == "maintenance_scheduler.scan_due_plans"

    # list
    listed = client.get(base, headers=_auth(token))
    assert listed.status_code == 200
    assert any(w["id"] == wf["id"] for w in listed.json())

    # get
    got = client.get(f"{base}/{wf['id']}", headers=_auth(token))
    assert got.status_code == 200
    assert got.json()["id"] == wf["id"]

    # update
    patch = _workflow_payload()
    patch["name"] = "改后的工作流"
    patch["steps"][0]["inputs"]["horizon_days"] = "30"
    updated = client.put(f"{base}/{wf['id']}", json=patch, headers=_auth(token))
    assert updated.status_code == 200
    assert updated.json()["name"] == "改后的工作流"
    assert updated.json()["steps"][0]["inputs"]["horizon_days"] == "30"

    # delete
    deleted = client.delete(f"{base}/{wf['id']}", headers=_auth(token))
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True}
    assert client.get(f"{base}/{wf['id']}", headers=_auth(token)).status_code == 404


def test_run_workflow_and_history(client: TestClient) -> None:
    owner = _register(client)
    token = owner["access_token"]
    org_id = _first_org_id(_me(client, token))
    base = f"/api/v1/organizations/{org_id}/workflows"

    wf = client.post(base, json=_workflow_payload(), headers=_auth(token)).json()

    run = client.post(
        f"{base}/{wf['id']}/run", json={"trigger_event": {}}, headers=_auth(token)
    )
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["status"] in {"success", "failed"}
    assert body["result"]["workflow_name"] == "到期计划扫描"
    # the domain-service step runs without connectors / LLM → success
    assert body["status"] == "success", body

    history = client.get(f"{base}/{wf['id']}/runs", headers=_auth(token))
    assert history.status_code == 200
    runs = history.json()
    assert runs and runs[0]["id"] == body["id"]


def test_invalid_on_error_rejected(client: TestClient) -> None:
    owner = _register(client)
    token = owner["access_token"]
    org_id = _first_org_id(_me(client, token))
    base = f"/api/v1/organizations/{org_id}/workflows"

    payload = _workflow_payload()
    payload["steps"][0]["on_error"] = "explode"
    resp = client.post(base, json=payload, headers=_auth(token))
    assert resp.status_code == 422


def test_member_cannot_create(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    base = f"/api/v1/organizations/{org_id}/workflows"

    member = _invite_and_accept(client, owner_h, org_id, role="member")
    resp = client.post(base, json=_workflow_payload(), headers=_auth(member["access_token"]))
    assert resp.status_code == 403

    # but members can browse and read
    assert client.get(f"{base}/nodes", headers=_auth(member["access_token"])).status_code == 200
    assert client.get(base, headers=_auth(member["access_token"])).status_code == 200
