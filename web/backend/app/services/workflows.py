"""Workflow definitions for the console: serialization, node catalog, execution.

This module is the bridge between the console's persisted workflow definitions
(JSON in ``WorkflowDefinition``) and the framework's data-driven
``Workflow`` / ``WorkflowEngine``.

* :func:`workflow_to_dict` / :func:`workflow_from_dict` — JSON-safe round-trip.
  ``GuardCondition.check`` is a Python callable and is therefore **not**
  supported in the visual builder (cannot be serialised safely); it is left
  out until a guarded-expression syntax exists.
* :func:`node_catalog` — the draggable palette for the frontend, derived from
  ``shuangan.introspect.describe()`` so newly added connector capabilities
  appear automatically.
* :func:`execute_workflow` — reconstructs the workflow, wires the org's
  connectors + LLM + domain services, and runs ``WorkflowEngine.execute``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from shuangan.connectors.base import ConnectorRegistry
from shuangan.domain.services.failure_analyzer import FailureAnalyzer
from shuangan.domain.services.maintenance_scheduler import MaintenanceScheduler
from shuangan.domain.services.work_order_factory import WorkOrderFactory
from shuangan.introspect import describe
from shuangan.workflows.engine import WorkflowEngine
from shuangan.workflows.models import (
    ErrorPolicy,
    Step,
    Trigger,
    TriggerType,
    Workflow,
)

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def workflow_to_dict(workflow: Workflow) -> dict[str, Any]:
    """Serialize a :class:`Workflow` into a JSON-safe dict."""
    if isinstance(workflow.trigger, Trigger):
        trigger: dict[str, Any] = {
            "type": workflow.trigger.type.value,
            "filter": workflow.trigger.filter or {},
        }
    else:
        trigger = {"type": str(workflow.trigger or TriggerType.MANUAL.value), "filter": {}}

    return {
        "name": workflow.name,
        "description": workflow.description,
        "trigger": trigger,
        "steps": [
            {
                "name": s.name,
                "action": s.action,
                "description": s.description,
                "prompt": s.prompt,
                "template": s.template,
                "depends_on": list(s.depends_on),
                "on_error": s.on_error.value,
                "retries": s.retries,
                "timeout_seconds": s.timeout_seconds,
                "inputs": dict(s.inputs or {}),
                "is_write": s.is_write,
                "required_inputs": list(s.required_inputs or ()),
            }
            for s in workflow.steps
        ],
    }


def workflow_from_dict(data: dict[str, Any]) -> Workflow:
    """Reconstruct a :class:`Workflow` from a serialized dict.

    Raises:
        ValueError: On an unknown trigger type, error policy, or an empty step
            name / action (the visual builder must refuse these early).
    """
    trigger_raw = data.get("trigger") or {}
    trigger_type = trigger_raw.get("type") or TriggerType.MANUAL.value
    trigger = Trigger(
        type=TriggerType(trigger_type),
        filter=dict(trigger_raw.get("filter") or {}),
    )

    steps: list[Step] = []
    for raw in data.get("steps") or []:
        name = (raw.get("name") or "").strip()
        action = (raw.get("action") or "").strip()
        if not name or not action:
            raise ValueError("每个步骤都需要名称和动作（action）")
        steps.append(
            Step(
                name=name,
                action=action,
                description=raw.get("description", ""),
                prompt=raw.get("prompt", ""),
                template=raw.get("template", ""),
                depends_on=list(raw.get("depends_on") or []),
                on_error=ErrorPolicy(raw.get("on_error") or ErrorPolicy.STOP.value),
                retries=int(raw.get("retries") or 0),
                timeout_seconds=raw.get("timeout_seconds"),
                inputs=dict(raw.get("inputs") or {}),
                is_write=raw.get("is_write"),
                required_inputs=tuple(raw.get("required_inputs") or ()),
            )
        )

    return Workflow(
        name=data.get("name", "").strip() or "未命名工作流",
        description=data.get("description", ""),
        trigger=trigger,
        steps=steps,
    )


def workflow_result_to_dict(result: Any) -> dict[str, Any]:
    """Serialize a ``WorkflowResult`` for the run-history API."""
    return {
        "workflow_name": result.workflow_name,
        "success": bool(result.success),
        "duration_ms": result.duration_ms,
        "steps": [
            {
                "name": s.step_name,
                "success": bool(s.success),
                "skipped": bool(s.skipped),
                "error": s.error,
                "duration_ms": s.duration_ms,
                "output": _summarize_output(s.output),
            }
            for s in result.step_results
        ],
    }


def _summarize_output(output: Any) -> Any:
    """Truncate a step output so run history never stores unbounded payloads."""
    if output is None:
        return None
    if isinstance(output, str):
        return output[:2000]
    if isinstance(output, (dict, list)):
        try:
            import json

            text = json.dumps(output, ensure_ascii=False, default=str)
            if len(text) <= 2000:
                return output
            return {"__truncated__": True, "preview": text[:2000]}
        except Exception:  # pragma: no cover - defensive
            return str(output)[:2000]
    return str(output)[:2000]


# ---------------------------------------------------------------------------
# Node catalog (draggable palette)
# ---------------------------------------------------------------------------

_TRIGGER_LABELS: dict[str, str] = {
    "alarm": "告警触发",
    "schedule": "定时触发",
    "manual": "手动触发",
    "condition": "条件触发",
}

_CAPABILITY_LABELS: dict[str, str] = {
    "read_assets": "读取设备台账",
    "read_work_orders": "读取工单",
    "get_work_order": "查询单个工单",
    "create_work_order": "创建工单",
    "update_work_order": "更新工单",
    "close_work_order": "关闭工单",
    "cancel_work_order": "取消工单",
    "read_spare_parts": "读取备件库存",
    "read_maintenance_plans": "读取维护计划",
    "read_maintenance_history": "读取维保历史",
    "read_failure_modes": "读取故障模式",
    "subscribe_to_nodes": "订阅 OPC UA 节点",
    "read_node_value": "读取 OPC UA 节点值",
    "read_node_values": "批量读取 OPC UA 节点值",
    "browse_nodes": "浏览 OPC UA 节点",
    "subscribe_to_topics": "订阅 MQTT 主题",
    "publish_message": "发布 MQTT 消息",
    "get_related_readings": "读取关联传感器读数",
    "get_latest_reading": "读取最新传感器读数",
    "search_documents": "搜索文档（RAG）",
    "retrieve_section": "检索文档章节",
    "send_message": "发送通知",
    "receive_message": "接收消息",
    "read_calendar_events": "读取日历事件",
    "create_calendar_event": "创建日历事件",
    "delete_calendar_event": "删除日历事件",
}

# category prefix used in a step action ("<category>.<capability>")
_CAPABILITY_CATEGORY: dict[str, str] = {
    "read_assets": "cmms",
    "read_work_orders": "cmms",
    "get_work_order": "cmms",
    "create_work_order": "cmms",
    "update_work_order": "cmms",
    "close_work_order": "cmms",
    "cancel_work_order": "cmms",
    "read_spare_parts": "cmms",
    "read_maintenance_plans": "cmms",
    "read_maintenance_history": "cmms",
    "read_failure_modes": "cmms",
    "subscribe_to_nodes": "iot",
    "read_node_value": "iot",
    "read_node_values": "iot",
    "browse_nodes": "iot",
    "subscribe_to_topics": "iot",
    "publish_message": "iot",
    "get_related_readings": "iot",
    "get_latest_reading": "iot",
    "search_documents": "docs",
    "retrieve_section": "docs",
    "send_message": "channels",
    "receive_message": "channels",
    "read_calendar_events": "calendar",
    "create_calendar_event": "calendar",
    "delete_calendar_event": "calendar",
}

# Capability values that mutate state (used to preset Step.is_write).
_WRITE_CAPABILITIES: frozenset[str] = frozenset(
    {
        "create_work_order",
        "update_work_order",
        "close_work_order",
        "cancel_work_order",
        "publish_message",
        "create_calendar_event",
        "delete_calendar_event",
    }
)

_DOMAIN_SERVICES: tuple[dict[str, Any], ...] = (
    {"action": "failure_analyzer.diagnose", "label": "故障诊断", "description": "规则诊断：告警/症状 → 候选故障模式"},
    {"action": "work_order_factory.create", "label": "生成工单", "description": "根据诊断结果生成维护工单"},
    {"action": "maintenance_scheduler.scan_due_plans", "label": "扫描到期计划", "description": "找出未来 N 天内到期的维护计划"},
    {"action": "maintenance_scheduler.find_window", "label": "查找维护窗口", "description": "为设备建议一个可用的维护时间窗口"},
    {"action": "maintenance_scheduler.plans_without_calendar_due_date", "label": "列出无日历计划", "description": "列出运行小时制/无法计算日历到期日的计划"},
)

_LLM_NODE: dict[str, Any] = {
    "action": "agent.reason",
    "label": "LLM 推理",
    "description": "调用大模型对上游步骤结果进行推理（需填写 prompt 模板）",
}

_NOTIFY_NODE: dict[str, Any] = {
    "action": "channels.send_message",
    "label": "发送通知",
    "description": "通过通信连接器发送通知（需填写 template 模板与 channel）",
}


def node_catalog() -> dict[str, Any]:
    """Build the draggable node palette (triggers + step nodes)."""
    triggers = [
        {"value": value, "label": label, "description": _trigger_description(value)}
        for value, label in _TRIGGER_LABELS.items()
    ]

    nodes: list[dict[str, Any]] = [
        {"kind": "llm", "category": "llm", "is_write": False, **_LLM_NODE},
        {"kind": "notify", "category": "notify", "is_write": True, **_NOTIFY_NODE},
    ]
    nodes.extend(
        {
            "kind": "service",
            "category": "service",
            "is_write": "create" in item["action"] or "send" in item["action"],
            **item,
        }
        for item in _DOMAIN_SERVICES
    )

    # Connector capabilities, discovered live from the framework's spine.
    spine = describe()
    for cap in spine.capabilities:
        value = cap.value
        if value == "send_message":
            continue  # already exposed as the dedicated notify node
        category = _CAPABILITY_CATEGORY.get(value, "connector")
        nodes.append(
            {
                "kind": "connector",
                "category": category,
                "action": f"{category}.{value}",
                "label": _CAPABILITY_LABELS.get(value, value),
                "description": f"由连接器提供：{', '.join(cap.provided_by) or '无'}",
                "is_write": value in _WRITE_CAPABILITIES,
            }
        )

    return {"triggers": triggers, "nodes": nodes}


def _trigger_description(value: str) -> str:
    return {
        "alarm": "当设备告警产生时触发",
        "schedule": "按时间计划触发",
        "manual": "由用户在控制台手动点击运行",
        "condition": "当满足条件时触发",
    }.get(value, "")


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def load_workflow_connector_specs(db: Any, organization_id: str) -> list[dict[str, Any]]:
    """All enabled connectors of an org (decrypted), for workflow wiring.

    Unlike ``load_agent_specs`` (asset-capable only), a workflow can use any
    connector category: IoT publish, document search, calendar, messaging…
    """
    from sqlalchemy import select

    from app.models import ConnectorConfig
    from app.services.crypto import decrypt_settings

    rows = db.scalars(
        select(ConnectorConfig)
        .where(
            ConnectorConfig.organization_id == organization_id,
            ConnectorConfig.enabled.is_(True),
        )
        .order_by(ConnectorConfig.created_at)
    ).all()
    return [
        {
            "name": row.name,
            "connector_type": row.connector_type,
            "settings": decrypt_settings(row.settings or {}),
            "is_primary": bool(row.is_primary),
        }
        for row in rows
    ]


def build_workflow_engine(
    *,
    connector_specs: list[dict[str, Any]],
    llm: Any,
) -> WorkflowEngine:
    """Wire an org's connectors + LLM + domain services into a WorkflowEngine."""
    registry = ConnectorRegistry()
    for i, spec in enumerate(connector_specs):
        from app.services.connectors import build_connector

        try:
            connector = build_connector(spec["connector_type"], spec.get("settings") or {})
        except Exception as exc:  # bad settings / missing optional dependency
            logger.warning(
                "workflow_connector_skipped",
                connector_type=spec.get("connector_type"),
                error=str(exc)[:200],
            )
            continue
        registry.register(spec.get("name") or f"connector-{i}", connector)

    services = {
        "failure_analyzer": FailureAnalyzer(),
        "work_order_factory": WorkOrderFactory(),
        "maintenance_scheduler": MaintenanceScheduler(),
    }

    return WorkflowEngine(registry=registry, services=services, llm=llm, sandbox=False)


async def run_workflow(
    *,
    workflow: Workflow,
    connector_specs: list[dict[str, Any]],
    llm: Any,
    trigger_event: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute *workflow* and return a serialized ``WorkflowResult``."""
    engine = build_workflow_engine(connector_specs=connector_specs, llm=llm)
    result = await engine.execute(workflow, trigger_event or {})
    return workflow_result_to_dict(result)


def execute_workflow_sync(
    *,
    workflow: Workflow,
    connector_specs: list[dict[str, Any]],
    llm: Any,
    trigger_event: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper (the API runs in an async endpoint, so unused, but
    kept for tests that want a plain call)."""
    return asyncio.run(
        run_workflow(
            workflow=workflow,
            connector_specs=connector_specs,
            llm=llm,
            trigger_event=trigger_event,
        )
    )
