"""Connector configuration (P3) tests: catalog, CRUD, secret handling, RBAC,
single-CMMS enforcement, test-connection, and agent-assembly mapping."""

from __future__ import annotations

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


@pytest.fixture(autouse=True)
def _clean_gateway():
    from app.services import gateway as gw

    gw.reset_gateway()
    yield
    gw.reset_gateway()


def _create_generic(
    client: TestClient,
    org_id: str,
    headers: dict,
    *,
    settings: dict | None = None,
    name: str = "CMMS 主系统",
) -> dict:
    if settings is None:
        settings = {"url": "https://cmms.example.local", "api_key": "top-secret"}
    resp = client.post(
        f"/api/v1/organizations/{org_id}/connectors",
        json={
            "name": name,
            "connector_type": "generic_cmms",
            "settings": settings,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# --- catalog & RBAC --------------------------------------------------------------


def test_catalog_lists_known_types(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    resp = client.get(
        f"/api/v1/organizations/{org_id}/connectors/catalog",
        headers=_auth(owner["access_token"]),
    )
    assert resp.status_code == 200
    types = {c["connector_type"]: c for c in resp.json()}
    assert "generic_cmms" in types
    assert types["generic_cmms"]["asset_capable"] is True
    assert types["mqtt"]["asset_capable"] is False


def test_connector_rbac(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    base = f"/api/v1/organizations/{org_id}/connectors"

    member = _invite_and_accept(client, owner_h, org_id, role="member")
    viewer = _invite_and_accept(client, owner_h, org_id, role="viewer")

    # read allowed for any member
    assert client.get(base, headers=_auth(viewer["access_token"])).status_code == 200
    # create/delete/test are admin-only
    valid_body = {"name": "x", "connector_type": "generic_cmms", "settings": {}}
    assert client.post(base, json=valid_body, headers=_auth(viewer["access_token"])).status_code == 403
    assert client.post(base, json=valid_body, headers=_auth(member["access_token"])).status_code == 403
    row = _create_generic(client, org_id, owner_h)
    assert client.delete(f"{base}/{row['id']}", headers=_auth(member["access_token"])).status_code == 403
    assert (
        client.post(f"{base}/{row['id']}/test", headers=_auth(member["access_token"])).status_code
        == 403
    )


def test_unknown_connector_type_rejected(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    resp = client.post(
        f"/api/v1/organizations/{org_id}/connectors",
        json={"name": "x", "connector_type": "not_a_type", "settings": {}},
        headers=_auth(owner["access_token"]),
    )
    assert resp.status_code == 422


# --- secrets ----------------------------------------------------------------------


def test_secrets_encrypted_at_rest_and_masked(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    headers = _auth(owner["access_token"])
    row = _create_generic(
        client, org_id, headers,
        settings={"url": "https://cmms.example.local", "api_key": "sup3r-secret"},
    )
    assert row["settings"]["url"] == "https://cmms.example.local"
    assert row["settings"]["api_key"] != "sup3r-secret"
    assert "••" in row["settings"]["api_key"]

    # raw storage holds the ciphertext, never the plaintext
    from app.db import _make_session_factory
    from app.models import ConnectorConfig
    from app.services.crypto import PREFIX

    session = _make_session_factory()()
    try:
        stored = session.get(ConnectorConfig, row["id"])
        assert stored is not None
        assert stored.settings["api_key"].startswith(PREFIX)
        assert "sup3r-secret" not in stored.settings["api_key"]
    finally:
        session.close()

    detail = client.get(f"/api/v1/organizations/{org_id}/connectors/{row['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["settings"]["api_key"] == row["settings"]["api_key"]


def test_update_keeps_secret_when_masked(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    headers = _auth(owner["access_token"])
    row = _create_generic(client, org_id, headers)

    # send the masked value back → the stored secret must survive
    patch = client.patch(
        f"/api/v1/organizations/{org_id}/connectors/{row['id']}",
        json={
            "name": "CMMS 重命名",
            "settings": {
                "url": "https://new.example.local",
                "api_key": row["settings"]["api_key"],  # mask sent by a UI round-trip
            },
        },
        headers=headers,
    )
    assert patch.status_code == 200, patch.text
    updated = patch.json()
    assert updated["name"] == "CMMS 重命名"
    assert updated["settings"]["url"] == "https://new.example.local"

    from app.db import _make_session_factory
    from app.models import ConnectorConfig

    session = _make_session_factory()()
    try:
        stored = session.get(ConnectorConfig, row["id"])
        assert stored is not None
        assert stored.settings["api_key"].startswith("enc:v1:")
    finally:
        session.close()

    # duplicate name rejected (another connector already uses it)
    other = client.post(
        f"/api/v1/organizations/{org_id}/connectors",
        json={"name": "钉钉机器人", "connector_type": "dingtalk", "settings": {"webhook": "https://oapi/hook"}},
        headers=headers,
    )
    assert other.status_code == 201
    dupe = client.patch(
        f"/api/v1/organizations/{org_id}/connectors/{row['id']}",
        json={"name": "钉钉机器人"},
        headers=headers,
    )
    assert dupe.status_code == 409


# --- single-CMMS enforcement --------------------------------------------------------


def test_only_one_asset_connector_per_org(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    base = f"/api/v1/organizations/{org_id}/connectors"
    _create_generic(client, org_id, owner_h)

    second = client.post(
        base,
        json={"name": "另一套 CMMS", "connector_type": "sap_pm", "settings": {"url": "http://sap"}},
        headers=owner_h,
    )
    assert second.status_code == 409

    # disabling the existing one frees the slot
    rows = client.get(base, headers=owner_h).json()
    disable = client.patch(
        f"{base}/{rows[0]['id']}", json={"enabled": False}, headers=owner_h
    )
    assert disable.status_code == 200
    third = client.post(
        base,
        json={"name": "SAP 上线", "connector_type": "sap_pm", "settings": {"url": "http://sap"}},
        headers=owner_h,
    )
    assert third.status_code == 201, third.text

    # non-asset connectors are unlimited
    assert (
        client.post(
            base,
            json={"name": "MQTT 总线", "connector_type": "mqtt", "settings": {"host": "mqtt.local"}},
            headers=owner_h,
        ).status_code
        == 201
    )


# --- test connection ----------------------------------------------------------------


def test_test_connection_success_with_local_data_dir(client: TestClient, tmp_path) -> None:  # noqa: ANN001
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    headers = _auth(owner["access_token"])
    data_dir = tmp_path / "cmms"
    data_dir.mkdir()

    row = _create_generic(
        client, org_id, headers, settings={"data_dir": str(data_dir).replace("\\", "/")}
    )
    resp = client.post(
        f"/api/v1/organizations/{org_id}/connectors/{row['id']}/test", headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True, resp.json()


def test_test_connection_failure_reports_cause(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    headers = _auth(owner["access_token"])
    row = _create_generic(client, org_id, headers, settings={})
    resp = client.post(
        f"/api/v1/organizations/{org_id}/connectors/{row['id']}/test", headers=headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert "data_dir" in body["message"] or "url" in body["message"]


# --- agent assembly mapping (service level) -------------------------------------------


def test_agent_spec_loader_and_assembler(client: TestClient, tmp_path) -> None:  # noqa: ANN001
    from app.db import _make_session_factory
    from app.models import ConnectorConfig
    from app.services.agents import build_agent_for_org
    from app.services.connectors import load_agent_specs
    from app.services.crypto import encrypt_settings

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    data_dir = tmp_path / "cmms"
    data_dir.mkdir()

    session = _make_session_factory()()
    try:
        session.add(
            ConnectorConfig(
                organization_id=org_id,
                name="数据源",
                connector_type="generic_cmms",
                settings=encrypt_settings({"data_dir": str(data_dir).replace("\\", "/")}),
                enabled=True,
                is_primary=True,
            )
        )
        session.add(
            ConnectorConfig(
                organization_id=org_id,
                name="钉钉机器人",
                connector_type="dingtalk",
                settings=encrypt_settings({"webhook": "https://oapi.example/hook"}),
                enabled=True,
                is_primary=False,
            )
        )
        session.commit()

        specs = load_agent_specs(session, org_id)
        assert len(specs) == 1  # only the asset-capable connector
        assert specs[0]["connector_type"] == "generic_cmms"
        assert specs[0]["settings"]["data_dir"].endswith("cmms")

        from app.models import Organization

        org = session.get(Organization, org_id)
        agent = build_agent_for_org(org, llm_model="ollama:llama3:8b", connector_specs=specs)
        assert agent is not None
        assert len(agent._registry.all()) == 1  # only CMMS; comms excluded
    finally:
        session.close()
