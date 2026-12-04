"""Workflow scheduler tests: schedule auto-fire + condition/alarm evaluation."""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

from fastapi.testclient import TestClient


def _email() -> str:
    return f"u{uuid.uuid4().hex[:10]}@example.com"


def _register(client: TestClient) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": _email(),
            "password": "password-123",
            "full_name": "Scheduler User",
            "organization_name": "Scheduler Co",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _me(client: TestClient, token: str) -> dict:
    return client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()


def _org_id(client: TestClient, token: str) -> str:
    return _me(client, token)["memberships"][0]["organization_id"]


def _create_workflow(client: TestClient, token: str, org_id: str, trigger: dict) -> str:
    resp = client.post(
        f"/api/v1/organizations/{org_id}/workflows",
        json={
            "name": "自动工作流",
            "description": "",
            "trigger": trigger,
            "steps": [
                {"name": "scan", "action": "maintenance_scheduler.scan_due_plans", "on_error": "stop"}
            ],
            "enabled": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_schedule_trigger_fires_on_tick(client: TestClient) -> None:
    from app.services.scheduler import WorkflowScheduler

    owner = _register(client)
    token = owner["access_token"]
    org_id = _org_id(client, token)
    wf_id = _create_workflow(
        client, token, org_id, {"type": "schedule", "filter": {"interval_seconds": 0.1}}
    )

    scheduler = WorkflowScheduler()
    asyncio.run(scheduler._tick_once())

    runs = client.get(
        f"/api/v1/organizations/{org_id}/workflows/{wf_id}/runs",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert len(runs) == 1
    assert runs[0]["status"] == "success"


def test_schedule_trigger_does_not_refire_early(client: TestClient) -> None:
    from app.services.scheduler import WorkflowScheduler

    owner = _register(client)
    token = owner["access_token"]
    org_id = _org_id(client, token)
    wf_id = _create_workflow(
        client, token, org_id, {"type": "schedule", "filter": {"interval_seconds": 3600}}
    )

    scheduler = WorkflowScheduler()
    asyncio.run(scheduler._tick_once())
    asyncio.run(scheduler._tick_once())

    runs = client.get(
        f"/api/v1/organizations/{org_id}/workflows/{wf_id}/runs",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert len(runs) == 1  # second tick within the interval must not re-fire


def test_evaluate_condition_any_critical_asset() -> None:
    from app.services.scheduler import _evaluate_condition

    class Mock:
        async def read_assets(self):
            return [SimpleNamespace(criticality="A"), SimpleNamespace(criticality="C")]

    class NonCritical:
        async def read_assets(self):
            return [SimpleNamespace(criticality="B")]

    assert asyncio.run(_evaluate_condition("any_critical_asset", [Mock()])) is True
    assert asyncio.run(_evaluate_condition("any_critical_asset", [NonCritical()])) is False
    assert asyncio.run(_evaluate_condition("any_critical_asset", [])) is False


def test_evaluate_condition_any_open_work_order() -> None:
    from app.services.scheduler import _evaluate_condition

    class Open:
        async def read_work_orders(self):
            return [SimpleNamespace(status="created"), SimpleNamespace(status="completed")]

    class AllClosed:
        async def read_work_orders(self):
            return [SimpleNamespace(status="completed"), SimpleNamespace(status="closed")]

    assert asyncio.run(_evaluate_condition("any_open_work_order", [Open()])) is True
    assert asyncio.run(_evaluate_condition("any_open_work_order", [AllClosed()])) is False


def test_collect_alarm_events_breaching_threshold() -> None:
    from app.services.scheduler import _collect_alarm_events

    class Sensor:
        async def get_latest_reading(self, asset_id: str):
            return {"vibration_velocity_mm_s": 7.8 if asset_id == "P-201" else 3.0}

    events = asyncio.run(
        _collect_alarm_events(
            {
                "asset_ids": ["P-201", "P-202"],
                "parameter": "vibration_velocity_mm_s",
                "threshold": 6.0,
                "operator": ">",
            },
            [Sensor()],
        )
    )
    assert len(events) == 1
    assert events[0]["asset_id"] == "P-201"
    assert events[0]["value"] == 7.8


def test_collect_alarm_events_missing_config_returns_empty() -> None:
    from app.services.scheduler import _collect_alarm_events

    assert asyncio.run(_collect_alarm_events({}, [])) == []
    assert asyncio.run(_collect_alarm_events({"asset_ids": [], "parameter": "x", "threshold": 1}, [])) == []


def test_compare() -> None:
    from app.services.scheduler import _compare

    assert _compare(7.8, ">", 6.0) is True
    assert _compare(6.0, ">", 6.0) is False
    assert _compare(6.0, ">=", 6.0) is True
    assert _compare(3.0, "<", 6.0) is True
    assert _compare(6.0, "==", 6.0) is True
    assert _compare(6.0, "bogus", 6.0) is False
