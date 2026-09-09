"""Ops dashboard (P4) tests: overview, lists, detail, alerts, RBAC, unconfigured.

Data comes from a stub connector injected at ``app.services.ops._cmms_for`` —
the same seam the real GenericCmmsConnector uses — so endpoints are exercised
end to end without fixtures or network.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient


def _email() -> str:
    return f"u{uuid.uuid4().hex[:10]}@example.com"


def _register(client: TestClient, *, org: str = "Plant Co") -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": _email(),
            "password": "password-123",
            "full_name": "Ops User",
            "organization_name": org,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _me(client: TestClient, token: str) -> dict:
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()


def _org_id(me: dict) -> str:
    return me["memberships"][0]["organization_id"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class _FakeCMMS:
    """Connector double serving the sample plant."""

    ASSETS = [
        {"id": "P-201", "name": "冷却水泵", "type": "rotating", "location": "车间A",
         "manufacturer": "Grundfos", "model": "CR32", "criticality": "A",
         "status": "running", "install_date": "2021-05-01"},
        {"id": "P-202", "name": "给水泵", "type": "rotating", "location": "车间A",
         "manufacturer": "KSB", "model": "Etanorm", "criticality": "B",
         "status": "stopped", "install_date": "2019-11-12"},
        {"id": "T-101", "name": "换热器", "type": "static", "location": "车间B",
         "manufacturer": "", "model": "", "criticality": "A",
         "status": "running", "install_date": ""},
    ]

    WORK_ORDERS = [
        {"id": "WO-1001", "type": "predictive", "priority": "high", "status": "in_progress",
         "asset_id": "P-201", "description": "轴承磨损预警，需检查更换", "created_at": "2026-09-02T09:00:00"},
        {"id": "WO-1002", "type": "corrective", "priority": "medium", "status": "open",
         "asset_id": "P-202", "description": "密封泄漏", "created_at": "2026-09-05T10:30:00"},
        {"id": "WO-1003", "type": "corrective", "priority": "low", "status": "completed",
         "asset_id": "P-201", "description": "例行点检", "created_at": "2026-08-20T08:00:00"},
    ]

    SPARES = [
        {"id": "SP-6312", "name": "深沟球轴承 6312-2RS1", "sku": "SKF-6312",
         "quantity_on_hand": 1, "reorder_point": 2, "compatible_assets": ["P-201"]},
        {"id": "SP-OIL", "name": "主轴润滑油 46#", "sku": "OIL-46",
         "quantity_on_hand": 10, "reorder_point": 4, "compatible_assets": ["P-201", "P-202"]},
    ]

    async def read_assets(self) -> list[dict]:
        return list(self.ASSETS)

    async def read_work_orders(self) -> list[dict]:
        return list(self.WORK_ORDERS)

    async def read_spare_parts(self) -> list[dict]:
        return list(self.SPARES)

    async def disconnect(self) -> None:
        return None


@pytest.fixture
def cmms(monkeypatch: pytest.MonkeyPatch) -> None:
    """Inject the sample-data connector for the dashboard data tests."""
    from app.services import ops as ops_module

    async def fake_cmms(db, organization) -> _FakeCMMS:  # noqa: ANN001, ARG001
        return _FakeCMMS()

    monkeypatch.setattr(ops_module, "_cmms_for", fake_cmms)


def _setup(client: TestClient) -> tuple[str, dict]:
    owner = _register(client)
    org = _org_id(_me(client, owner["access_token"]))
    return org, _auth(owner["access_token"])


def test_overview_counts_and_recent(client: TestClient, cmms: None) -> None:
    org, h = _setup(client)
    resp = client.get(f"/api/v1/organizations/{org}/ops/overview", headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["assets"] == 3
    assert body["open_work_orders"] == 2  # in_progress + open
    assert body["high_risk_work_orders"] == 1  # WO-1001 high + predictive
    assert body["critical_assets"] == 2  # A-criticality P-201 & T-101
    assert body["stock_alerts"] == 1  # SP-6312 below reorder
    assert body["spare_parts"] == 2
    assert len(body["recent_work_orders"]) == 2


def test_assets_list_search_and_type(client: TestClient, cmms: None) -> None:
    org, h = _setup(client)
    all_resp = client.get(f"/api/v1/organizations/{org}/ops/assets", headers=h)
    assert all_resp.status_code == 200
    assert all_resp.json()["total"] == 3

    by_type = client.get(f"/api/v1/organizations/{org}/ops/assets?asset_type=rotating", headers=h)
    assert by_type.json()["total"] == 2

    searched = client.get(f"/api/v1/organizations/{org}/ops/assets?search=换热", headers=h)
    assert searched.json()["total"] == 1
    assert searched.json()["assets"][0]["id"] == "T-101"


def test_asset_detail_and_related(client: TestClient, cmms: None) -> None:
    org, h = _setup(client)
    ok = client.get(f"/api/v1/organizations/{org}/ops/assets/P-201", headers=h)
    assert ok.status_code == 200
    body = ok.json()
    assert body["asset"]["id"] == "P-201"
    assert body["work_order_count"] == 2
    assert {w["id"] for w in body["open_work_orders"]} == {"WO-1001"}
    assert body["compatible_spares"][0]["id"] == "SP-6312"

    missing = client.get(f"/api/v1/organizations/{org}/ops/assets/NOPE", headers=h)
    assert missing.status_code == 404


def test_work_orders_filters(client: TestClient, cmms: None) -> None:
    org, h = _setup(client)
    opened = client.get(f"/api/v1/organizations/{org}/ops/work-orders?status=open", headers=h)
    assert opened.status_code == 200
    assert {w["id"] for w in opened.json()["work_orders"]} == {"WO-1001", "WO-1002"}

    closed = client.get(f"/api/v1/organizations/{org}/ops/work-orders?status=closed", headers=h)
    assert {w["id"] for w in closed.json()["work_orders"]} == {"WO-1003"}

    by_asset = client.get(f"/api/v1/organizations/{org}/ops/work-orders?asset_id=P-202", headers=h)
    assert by_asset.json()["total"] == 1

    high = client.get(f"/api/v1/organizations/{org}/ops/work-orders?priority=high", headers=h)
    assert {w["id"] for w in high.json()["work_orders"]} == {"WO-1001"}


def test_spare_parts_below_reorder(client: TestClient, cmms: None) -> None:
    org, h = _setup(client)
    resp = client.get(f"/api/v1/organizations/{org}/ops/spare-parts?below_reorder=true", headers=h)
    assert resp.status_code == 200
    ids = [p["id"] for p in resp.json()["spare_parts"]]
    assert ids == ["SP-6312"]


def test_alerts_feed(client: TestClient, cmms: None) -> None:
    org, h = _setup(client)
    resp = client.get(f"/api/v1/organizations/{org}/ops/alerts", headers=h)
    assert resp.status_code == 200
    alerts = resp.json()["alerts"]
    kinds = {a["kind"] for a in alerts}
    assert "work_order" in kinds and "stock" in kinds
    wo = next(a for a in alerts if a["kind"] == "work_order")
    assert wo["asset_id"] == "P-201"
    assert wo["level"] == "high"
    stock = next(a for a in alerts if a["kind"] == "stock")
    assert "轴承" in stock["title"]


def test_viewer_can_read_dashboard(client: TestClient, cmms: None) -> None:
    org, h = _setup(client)
    email = _email()
    inv = client.post(
        f"/api/v1/organizations/{org}/invites",
        json={"email": email, "role": "viewer"},
        headers=h,
    )
    assert inv.status_code == 201
    acc = client.post(
        "/api/v1/auth/invites/accept",
        json={"token": inv.json()["accept_token"], "full_name": "Viewer", "password": "password-123"},
    )
    assert acc.status_code == 201
    vh = _auth(acc.json()["access_token"])
    assert client.get(f"/api/v1/organizations/{org}/ops/overview", headers=vh).status_code == 200


def test_dashboard_503_when_no_connector(client: TestClient) -> None:
    """Without a configured asset connector the dashboard answers 503."""
    owner = _register(client)
    org = _org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    resp = client.get(f"/api/v1/organizations/{org}/ops/overview", headers=h)
    assert resp.status_code == 503
    assert "连接器" in resp.json()["detail"]


def test_real_connector_path_with_empty_local_dir(client: TestClient, tmp_path) -> None:  # noqa: ANN001
    """Unpatched path: a real GenericCmmsConnector over an empty data dir."""
    owner = _register(client)
    org = _org_id(_me(client, owner["access_token"]))
    h = _auth(owner["access_token"])
    data_dir = tmp_path / "cmms"
    data_dir.mkdir()

    from app.db import _make_session_factory
    from app.models import ConnectorConfig
    from app.services.crypto import encrypt_settings

    session = _make_session_factory()()
    try:
        session.add(
            ConnectorConfig(
                organization_id=org,
                name="空数据源",
                connector_type="generic_cmms",
                settings=encrypt_settings({"data_dir": str(data_dir).replace("\\", "/")}),
                enabled=True,
                is_primary=True,
            )
        )
        session.commit()
    finally:
        session.close()

    resp = client.get(f"/api/v1/organizations/{org}/ops/overview", headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["assets"] == 0
