"""Regression tests: every framework usage path the README documents.

These guard against README↔code drift — if a documented import, constructor or
call changes, these tests fail and the README must be updated together.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import pytest
import yaml

SAMPLE = Path(__file__).parent.parent.parent / "examples" / "sample_data"


def test_domain_model_entities() -> None:
    from shuangan.domain import (
        Alarm,
        Asset,
        AssetType,
        Criticality,
        FailureMode,
        Interval,
        MaintenancePlan,
        Plant,
        Priority,
        Severity,
        SparePart,
        WorkOrder,
        WorkOrderType,
    )

    Asset(id="P-201", name="泵", type=AssetType.ROTATING_EQUIPMENT, criticality=Criticality.A)
    WorkOrder(id="WO-1", type=WorkOrderType.CORRECTIVE, priority=Priority.HIGH, asset_id="P-201")
    Alarm(id="ALM-1", asset_id="P-201", severity=Severity.WARNING, parameter="x", value=1.0, threshold=2.0)
    FailureMode(code="FM-1", name="轴承磨损")
    MaintenancePlan(id="MP-1", asset_id="P-201", name="季度润滑", interval=Interval(days=90))
    SparePart(sku="SKF-6310", name="轴承")
    Plant(name="测试厂")


@pytest.mark.asyncio
async def test_generic_cmms_local() -> None:
    from shuangan.connectors.cmms import GenericCmmsConnector

    conn = GenericCmmsConnector(data_dir=SAMPLE / "cmms")
    await conn.connect()
    try:
        assert await conn.read_assets()
        assert await conn.read_work_orders()
        assert await conn.read_spare_parts()
    finally:
        await conn.disconnect()


@pytest.mark.asyncio
async def test_agent_programmatic() -> None:
    from shuangan import Agent, Plant
    from shuangan.connectors.cmms import GenericCmmsConnector

    cmms = GenericCmmsConnector(data_dir=SAMPLE / "cmms")
    agent = Agent(name="T", plant=Plant(name="P"), connectors=[cmms], sandbox=True)
    await agent.start()
    try:
        assert agent.plant.name == "P"
    finally:
        await agent.stop()


def test_agent_from_config() -> None:
    from shuangan import Agent

    cfg = {
        "name": "测试助手",
        "plant": {"name": "测试厂"},
        "sandbox": True,
        "connectors": {},
        "channels": [],
    }
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
        path = f.name
    agent = Agent.from_config(path)
    assert agent.name == "测试助手"


@pytest.mark.asyncio
async def test_workflow_via_agent() -> None:
    from shuangan import Agent, Plant
    from shuangan.workflows import Step, Workflow

    wf = Workflow(
        name="扫描",
        steps=[Step("scan", action="maintenance_scheduler.scan_due_plans", inputs={"horizon_days": "14"})],
    )
    agent = Agent(name="T", plant=Plant(name="P"), workflows=[wf], sandbox=True)
    await agent.start()
    try:
        result = await agent.trigger_workflow("扫描", {})
        assert result.success, [s.error for s in result.step_results]
    finally:
        await agent.stop()


def test_autonomous_components() -> None:
    from shuangan.autonomous import DecisionEngine, TrendPredictor

    pred = TrendPredictor().predict_trend(
        asset_id="P-201",
        parameter="v",
        threshold=11.0,
        readings=[
            {"timestamp": "2026-04-10T02:30:00Z", "value": 4.1},
            {"timestamp": "2026-04-10T02:45:00Z", "value": 5.3},
            {"timestamp": "2026-04-10T03:00:00Z", "value": 6.8},
        ],
    )
    assert pred.trend_direction in ("increasing", "decreasing", "stable")
    assert DecisionEngine().evaluate_prediction(pred).action in (
        "alarm", "work_order", "notify", "escalate", "none",
    )


def test_domestic_llm_resolution() -> None:
    from shuangan.llm.provider import LLMProvider

    p = LLMProvider(model="qwen:qwen-plus")
    assert p.model == "openai/qwen-plus"
    assert p.api_base == "https://dashscope.aliyuncs.com/compatible-mode/v1"


@pytest.mark.asyncio
async def test_simulated_sensor() -> None:
    from shuangan.connectors.iot import SimulatedSensorConnector

    conn = SimulatedSensorConnector(data_dir=SAMPLE / "sensor_logs")
    await conn.connect()
    try:
        reading = await conn.get_latest_reading("P-201")
        assert reading and "sensors" in reading
    finally:
        await conn.disconnect()


def test_readme_imports() -> None:
    """Every import path the README shows must resolve."""
    from shuangan.connectors.calendar import CalendarConnector  # noqa: F401
    from shuangan.connectors.cmms import GenericCmmsConnector  # noqa: F401
    from shuangan.connectors.comms.dingtalk import DingTalkConnector  # noqa: F401
    from shuangan.connectors.comms.feishu import FeishuConnector  # noqa: F401
    from shuangan.connectors.comms.wechat import WeChatConnector  # noqa: F401
    from shuangan.connectors.docs import DocumentStoreConnector, ExcelCsvConnector  # noqa: F401
    from shuangan.connectors.iot import MqttConnector, OpcUaConnector, SimulatedSensorConnector  # noqa: F401
    from shuangan.connectors.sql import GenericSqlConnector  # noqa: F401
