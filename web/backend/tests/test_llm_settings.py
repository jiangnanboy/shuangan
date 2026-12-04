"""Tenant LLM/model settings (P7) tests: catalog, read/upsert, secret masking,
validation, RBAC, per-org isolation, test connection, and agent wiring."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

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


@pytest.fixture(autouse=True)
def _clean_gateway():
    from app.services import gateway as gw

    gw.reset_gateway()
    yield
    gw.reset_gateway()


# --- catalog & RBAC ------------------------------------------------------------


def test_llm_catalog_lists_supported_providers(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    resp = client.get(
        f"/api/v1/organizations/{org_id}/llm/catalog",
        headers=_auth(owner["access_token"]),
    )
    assert resp.status_code == 200, resp.text
    items = {c["provider"]: c for c in resp.json()}
    # one local entry + one unified online entry (three fields: base_url/api_key/model)
    assert set(items) == {"ollama", "openai_compat"}
    assert "deepseek" not in items  # hidden legacy alias, not a UI option anymore
    assert items["ollama"]["needs_api_key"] is False
    assert items["ollama"]["needs_base_url"] is True
    assert items["openai_compat"]["needs_api_key"] is True
    assert items["openai_compat"]["needs_base_url"] is True


def test_llm_known_endpoints_lists_domestic_providers(client: TestClient) -> None:
    """官方端点快捷填充来自框架国产注册表（9 家，含中文标签）。"""
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    resp = client.get(
        f"/api/v1/organizations/{org_id}/llm/known-endpoints",
        headers=_auth(owner["access_token"]),
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()
    # 9 家国产提供商，均带 label/url/model 三个字段
    assert len(items) >= 9
    for item in items:
        assert set(item) == {"label", "url", "model"}
        assert item["label"] and item["url"].startswith("https://") and item["model"]
    labels = {i["label"] for i in items}
    assert any("通义千问" in l for l in labels)
    assert any("DeepSeek" in l for l in labels)
    assert any("智谱" in l for l in labels)


def test_llm_known_endpoints_requires_membership(client: TestClient) -> None:
    """未认证无法访问 known-endpoints。"""
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    resp = client.get(f"/api/v1/organizations/{org_id}/llm/known-endpoints")
    assert resp.status_code == 401


def test_llm_rbac(client: TestClient) -> None:
    owner = _register(client)
    owner_h = _auth(owner["access_token"])
    org_id = _first_org_id(_me(client, owner["access_token"]))
    base = f"/api/v1/organizations/{org_id}/llm"

    member = _invite_and_accept(client, owner_h, org_id, role="member")
    viewer = _invite_and_accept(client, owner_h, org_id, role="viewer")

    # read (catalog/status) allowed for every member
    assert client.get(base, headers=_auth(viewer["access_token"])).status_code == 200
    # save / test are admin-only
    body = {"provider": "ollama", "model": "llama3:8b", "enabled": True}
    assert client.put(base, json=body, headers=_auth(member["access_token"])).status_code == 403
    assert client.put(base, json=body, headers=_auth(viewer["access_token"])).status_code == 403
    assert client.post(f"{base}/test", json=body, headers=_auth(member["access_token"])).status_code == 403


# --- read / upsert / masking ------------------------------------------------------


def test_get_empty_config_reports_not_configured(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    resp = client.get(
        f"/api/v1/organizations/{org_id}/llm", headers=_auth(owner["access_token"])
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["configured"] is None
    assert body["active_source"] == "none"
    assert body["global_default"] == ""


def test_put_validates_before_enabling(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    unknown = client.put(base, json={"provider": "alien", "enabled": True}, headers=h)
    assert unknown.status_code == 422

    no_model = client.put(base, json={"provider": "ollama", "model": "  ", "enabled": True}, headers=h)
    assert no_model.status_code == 422

    keyless = client.put(
        base,
        json={"provider": "deepseek", "model": "deepseek-chat", "api_key": "", "enabled": True},
        headers=h,
    )
    assert keyless.status_code == 422
    assert "API Key" in keyless.json()["detail"]

    url_less = client.put(
        base,
        json={"provider": "openai_compat", "model": "gpt-4o-mini", "api_key": "sk-x", "enabled": True},
        headers=h,
    )
    assert url_less.status_code == 422

    # a provider-qualified model name is rejected too (no double prefixing)
    prefixed = client.put(
        base,
        json={
            "provider": "deepseek",
            "model": "deepseek:deepseek-chat",
            "api_key": "sk-x",
            "enabled": True,
        },
        headers=h,
    )
    assert prefixed.status_code == 422


def test_put_and_get_masks_api_key(client: TestClient) -> None:
    from app.services.crypto import PREFIX

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    saved = client.put(
        base,
        json={
            "provider": "deepseek",
            "model": "deepseek-chat",
            "api_key": "sk-tenant-secret-42",
            "enabled": True,
        },
        headers=h,
    )
    assert saved.status_code == 200, saved.text
    out = saved.json()
    assert out["api_key"] == "••••••••"
    assert out["provider"] == "deepseek"
    assert out["enabled"] is True

    # raw storage is ciphertext, never the plaintext
    from app.db import _make_session_factory
    from app.models import OrgLLMConfig

    session = _make_session_factory()()
    try:
        stored = session.get(OrgLLMConfig, org_id)
        assert stored is not None
        assert stored.api_key.startswith(PREFIX)
        assert "sk-tenant-secret-42" not in stored.api_key
    finally:
        session.close()

    # GET returns the same masked view + the org-active model label
    status = client.get(base, headers=h)
    assert status.status_code == 200
    body = status.json()
    assert body["configured"]["api_key"] == "••••••••"
    assert body["active_source"] == "org"
    assert body["active_provider"] == "deepseek"
    assert body["active_model"] == "deepseek/deepseek-chat"


def test_put_keeps_key_when_mask_sent_back(client: TestClient) -> None:
    from app.services.crypto import MASK, decrypt_text

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    client.put(
        base,
        json={"provider": "deepseek", "model": "deepseek-chat", "api_key": "sk-v1", "enabled": True},
        headers=h,
    )
    updated = client.put(
        base,
        json={"provider": "deepseek", "model": "deepseek-reasoner", "api_key": MASK},
        headers=h,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["model"] == "deepseek-reasoner"

    from app.db import _make_session_factory
    from app.models import OrgLLMConfig

    session = _make_session_factory()()
    try:
        stored = session.get(OrgLLMConfig, org_id)
        assert decrypt_text(stored.api_key) == "sk-v1"
    finally:
        session.close()


def test_clear_api_key_with_empty_string(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    client.put(
        base,
        json={"provider": "deepseek", "model": "deepseek-chat", "api_key": "sk-abc", "enabled": False},
        headers=h,
    )
    cleared = client.put(
        base,
        json={"provider": "deepseek", "model": "deepseek-chat", "api_key": ""},
        headers=h,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["api_key"] == ""


def test_config_is_per_organization(client: TestClient) -> None:
    org_a = _register(client, org="Org A")
    org_b = _register(client, org="Org B")
    id_a = _first_org_id(_me(client, org_a["access_token"]))
    id_b = _first_org_id(_me(client, org_b["access_token"]))

    saved = client.put(
        f"/api/v1/organizations/{id_a}/llm",
        json={"provider": "ollama", "model": "llama3:8b", "enabled": True},
        headers=_auth(org_a["access_token"]),
    )
    assert saved.status_code == 200

    # org B sees nothing of org A's configuration
    b_status = client.get(
        f"/api/v1/organizations/{id_b}/llm", headers=_auth(org_b["access_token"])
    )
    assert b_status.status_code == 200
    assert b_status.json()["configured"] is None


# --- test connection --------------------------------------------------------------


def test_test_connection_routes_through_saved_config(client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    from app.services import llm_config as llm_service

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    client.put(
        base,
        json={"provider": "deepseek", "model": "deepseek-chat", "api_key": "sk-stored", "enabled": False},
        headers=h,
    )
    fake = AsyncMock(return_value={"ok": True, "message": "连通。"})
    monkeypatch.setattr(llm_service, "test_llm", fake)

    resp = client.post(f"{base}/test", json={"provider": "deepseek", "model": "deepseek-chat"}, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True

    # the masked placeholder must NOT reach the provider — the stored key is used
    _, kwargs = fake.call_args
    assert kwargs["api_key"] == "sk-stored"


def test_test_connection_draft_overrides_saved(client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    from app.services import llm_config as llm_service

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    fake = AsyncMock(return_value={"ok": True, "message": "连通。"})
    monkeypatch.setattr(llm_service, "test_llm", fake)
    resp = client.post(
        f"{base}/test",
        json={
            "provider": "openai_compat",
            "model": "qwen-max",
            "api_key": "sk-draft",
            "base_url": "https://relay.example.com/v1",
        },
        headers=h,
    )
    assert resp.status_code == 200, resp.text
    _, kwargs = fake.call_args
    assert kwargs["api_key"] == "sk-draft"
    assert kwargs["base_url"] == "https://relay.example.com/v1"


def test_test_connection_validation_without_network(client: TestClient) -> None:
    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    # invalid draft → ok=false with a friendly message, no provider call made
    bad = client.post(
        base + "/test",
        json={"provider": "openai_compat", "model": "x", "base_url": "", "api_key": "sk-x"},
        headers=h,
    )
    assert bad.status_code == 200
    assert bad.json()["ok"] is False
    assert "Base URL" in bad.json()["message"]


# --- agent wiring (service level) -------------------------------------------------


def test_agent_uses_org_llm_config(client: TestClient) -> None:
    from app.db import _make_session_factory
    from app.models import OrgLLMConfig, Organization
    from app.services import llm_config as llm_service
    from app.services.agents import build_agent_for_org
    from app.services.crypto import encrypt_text

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))

    session = _make_session_factory()()
    try:
        session.add(
            OrgLLMConfig(
                organization_id=org_id,
                provider="deepseek",
                model="deepseek-chat",
                api_key=encrypt_text("sk-org-key"),
                base_url="",
                enabled=True,
            )
        )
        session.commit()
        org = session.get(Organization, org_id)
        spec = llm_service.effective_org_llm(session, org_id)
        assert spec is not None
        assert spec["model"] == "deepseek:deepseek-chat"
        assert spec["api_key"] == "sk-org-key"

        agent = build_agent_for_org(org, connector_specs=[], llm_config=spec)
        assert agent is not None
        # legacy deepseek now auto-resolves through the framework's domestic
        # registry to the official OpenAI-compatible endpoint.
        assert agent._llm.model == "openai/deepseek-chat"
        assert agent._llm.api_base == "https://api.deepseek.com/v1"
        assert agent._llm.api_key == "sk-org-key"

        # global default / llm_model fallback path still yields a plain string
        agent_plain = build_agent_for_org(org, llm_model="ollama:llama3:8b", connector_specs=[])
        assert agent_plain is not None
        assert agent_plain._llm.model == "ollama/llama3:8b"
        assert agent_plain._llm.api_key is None
    finally:
        session.close()


def test_disabled_org_config_falls_back_to_global(client: TestClient) -> None:
    from app.db import _make_session_factory
    from app.models import OrgLLMConfig, Organization
    from app.services import llm_config as llm_service
    from app.services.crypto import encrypt_text

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))

    session = _make_session_factory()()
    try:
        session.add(
            OrgLLMConfig(
                organization_id=org_id,
                provider="deepseek",
                model="deepseek-chat",
                api_key=encrypt_text("sk-org-key"),
                base_url="",
                enabled=False,  # disabled → org spec must NOT apply
            )
        )
        session.commit()
        assert llm_service.effective_org_llm(session, org_id) is None
        assert llm_service.org_litellm_label(session, org_id) is None
        _ = session.get(Organization, org_id)  # keep session/flush consistent
    finally:
        session.close()


def test_unified_online_entry_three_fields(client: TestClient) -> None:
    """The online entry is exactly base_url + api_key + model name.

    DeepSeek's official endpoint is OpenAI-compatible, so configuring it via
    the unified entry produces an ``openai/<model>`` call against
    ``https://api.deepseek.com``.
    """
    from app.db import _make_session_factory
    from app.services import llm_config as llm_service

    owner = _register(client)
    org_id = _first_org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    base = f"/api/v1/organizations/{org_id}/llm"

    saved = client.put(
        base,
        json={
            "provider": "openai_compat",
            "model": "deepseek-chat",
            "api_key": "sk-3f",
            "base_url": "https://api.deepseek.com",
            "enabled": True,
        },
        headers=h,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["api_key"] == "••••••••"

    session = _make_session_factory()()
    try:
        spec = llm_service.effective_org_llm(session, org_id)
        assert spec is not None
        assert spec["model"] == "openai:deepseek-chat"
        assert spec["api_base"] == "https://api.deepseek.com"
        assert spec["api_key"] == "sk-3f"
    finally:
        session.close()
