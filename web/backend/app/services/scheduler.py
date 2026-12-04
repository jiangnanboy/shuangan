"""Background workflow scheduler — auto-runs non-manual triggers.

The console's visual workflow builder stores workflows whose trigger is
``schedule`` / ``condition`` / ``alarm``. This module runs them automatically
on a single in-process asyncio loop (matching the gateway's single-worker
deployment note).

Trigger filter conventions (the canvas edits them as a form):

* schedule   ``{"interval_seconds": 3600}``
* condition  ``{"check_interval_seconds": 300, "condition_kind": "any_critical_asset"}``
             (kinds: ``any_critical_asset``, ``any_open_work_order``)
* alarm      ``{"check_interval_seconds": 60, "asset_ids": [...],
               "parameter": "vibration_velocity_mm_s", "threshold": 6.0,
               "operator": ">"}``

Each firing builds one trigger event per asset (for alarm) or a single event
(for schedule/condition) and runs the workflow through the exact same path the
manual「运行」button uses, persisting a ``WorkflowRun`` row.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import select

from app.core.config import get_settings
from app.db import _make_session_factory
from app.models import WorkflowDefinition, WorkflowRun, utcnow
from app.services import llm_config as llm_config_service
from app.services import workflows as workflow_service
from app.services.agents import _to_framework_llm

logger = structlog.get_logger(__name__)

DEFAULT_TICK_SECONDS = 30.0

_CONDITION_KINDS = ("any_critical_asset", "any_open_work_order")


class WorkflowScheduler:
    """Runs enabled non-manual workflows on a fixed polling interval."""

    def __init__(self, *, tick_seconds: float = DEFAULT_TICK_SECONDS) -> None:
        self._tick = tick_seconds
        self._task: asyncio.Task | None = None
        self._last_schedule: dict[str, float] = {}
        self._last_condition: dict[str, float] = {}
        self._last_alarm: dict[str, float] = {}

    # -- lifecycle ---------------------------------------------------

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())
            logger.info("workflow_scheduler_started", tick_seconds=self._tick)

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
        logger.info("workflow_scheduler_stopped")

    # -- loop ---------------------------------------------------------

    async def _loop(self) -> None:
        while True:
            try:
                await self._tick_once()
            except asyncio.CancelledError:
                raise
            except Exception:  # never let the loop die
                logger.exception("workflow_scheduler_tick_failed")
            await asyncio.sleep(self._tick)

    async def _tick_once(self) -> None:
        db = _make_session_factory()()
        try:
            rows = db.scalars(
                select(WorkflowDefinition).where(
                    WorkflowDefinition.enabled.is_(True),
                    WorkflowDefinition.trigger_type != "manual",
                )
            ).all()
            for row in rows:
                try:
                    await self._dispatch(db, row)
                except Exception as exc:
                    logger.warning(
                        "workflow_auto_trigger_failed",
                        workflow_id=row.id,
                        trigger_type=row.trigger_type,
                        error_type=type(exc).__name__,
                        error=str(exc)[:200],
                    )
        finally:
            db.close()

    async def _dispatch(self, db: Any, row: WorkflowDefinition) -> None:
        now = time.time()
        if row.trigger_type == "schedule":
            await self._maybe_schedule(db, row, now)
        elif row.trigger_type == "condition":
            await self._maybe_condition(db, row, now)
        elif row.trigger_type == "alarm":
            await self._maybe_alarm(db, row, now)

    # -- schedule ------------------------------------------------------

    async def _maybe_schedule(self, db: Any, row: WorkflowDefinition, now: float) -> None:
        interval = _as_positive_seconds(row.trigger_filter, "interval_seconds")
        if interval is None:
            return
        last = self._last_schedule.get(row.id, 0.0)
        if now - last < interval:
            return
        self._last_schedule[row.id] = now
        await self._run_and_record(db, row, [{"triggered_at": _now_iso()}])

    # -- condition ------------------------------------------------------

    async def _maybe_condition(self, db: Any, row: WorkflowDefinition, now: float) -> None:
        interval = _as_positive_seconds(row.trigger_filter, "check_interval_seconds")
        kind = (row.trigger_filter or {}).get("condition_kind", "")
        if interval is None or kind not in _CONDITION_KINDS:
            return
        last = self._last_condition.get(row.id, 0.0)
        if now - last < interval:
            return
        self._last_condition[row.id] = now

        specs = workflow_service.load_workflow_connector_specs(db, row.organization_id)
        connectors = await _build_connectors(specs)
        if await _evaluate_condition(kind, connectors):
            await self._run_and_record(
                db, row, [{"triggered_at": _now_iso(), "condition_kind": kind}]
            )

    # -- alarm ----------------------------------------------------------

    async def _maybe_alarm(self, db: Any, row: WorkflowDefinition, now: float) -> None:
        interval = _as_positive_seconds(row.trigger_filter, "check_interval_seconds")
        if interval is None:
            return
        last = self._last_alarm.get(row.id, 0.0)
        if now - last < interval:
            return
        self._last_alarm[row.id] = now

        specs = workflow_service.load_workflow_connector_specs(db, row.organization_id)
        connectors = await _build_connectors(specs)
        events = await _collect_alarm_events(row.trigger_filter or {}, connectors)
        if events:
            await self._run_and_record(db, row, events)

    # -- execution -------------------------------------------------------

    async def _run_and_record(
        self,
        db: Any,
        row: WorkflowDefinition,
        events: list[dict[str, Any]],
    ) -> None:
        workflow = workflow_service.workflow_from_dict(
            {
                "name": row.name,
                "description": row.description,
                "trigger": {"type": row.trigger_type, "filter": row.trigger_filter or {}},
                "steps": row.steps or [],
            }
        )
        connector_specs = workflow_service.load_workflow_connector_specs(db, row.organization_id)
        llm = _resolve_llm(db, row.organization_id)

        for event in events:
            run_row = WorkflowRun(
                workflow_id=row.id, trigger_event=event, status="running", created_by=None
            )
            db.add(run_row)
            db.commit()
            db.refresh(run_row)
            try:
                result = await workflow_service.run_workflow(
                    workflow=workflow,
                    connector_specs=connector_specs,
                    llm=llm,
                    trigger_event=event,
                )
                run_row.status = "success" if result["success"] else "failed"
                run_row.result = result
            except Exception as exc:
                run_row.status = "failed"
                run_row.error = str(exc)[:2000]
            db.commit()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_positive_seconds(filters: dict[str, Any] | None, key: str) -> float | None:
    value = (filters or {}).get(key)
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return seconds if seconds > 0 else None


async def _build_connectors(specs: list[dict[str, Any]]) -> list[Any]:
    from app.services.connectors import build_connector

    connectors: list[Any] = []
    for spec in specs:
        try:
            connectors.append(build_connector(spec["connector_type"], spec.get("settings") or {}))
        except Exception:
            continue
    return connectors


async def _evaluate_condition(kind: str, connectors: list[Any]) -> bool:
    """Evaluate a predefined condition kind against already-built connectors."""
    for conn in connectors:
        try:
            if kind == "any_critical_asset":
                assets = await _maybe_call(conn, "read_assets")
                if assets and any(getattr(a, "criticality", None) and str(a.criticality) == "A" for a in assets):
                    return True
            elif kind == "any_open_work_order":
                wos = await _maybe_call(conn, "read_work_orders")
                if wos and any(
                    str(getattr(wo, "status", "")).lower() not in ("completed", "closed")
                    for wo in wos
                ):
                    return True
        except Exception:
            continue
    return False


async def _collect_alarm_events(
    filters: dict[str, Any], connectors: list[Any]
) -> list[dict[str, Any]]:
    """Poll sensor connectors and return one event per asset breaching the threshold."""
    asset_ids = [str(a) for a in (filters.get("asset_ids") or [])]
    parameter = (filters.get("parameter") or "").strip()
    operator = (filters.get("operator") or ">").strip()
    threshold = filters.get("threshold")
    if not asset_ids or not parameter or threshold is None:
        return []
    try:
        threshold = float(threshold)
    except (TypeError, ValueError):
        return []

    events: list[dict[str, Any]] = []
    for conn in connectors:
        reading_fn = getattr(conn, "get_latest_reading", None)
        if reading_fn is None:
            continue
        for asset_id in asset_ids:
            try:
                reading = await reading_fn(asset_id)
            except Exception:
                continue
            value = (reading or {}).get(parameter)
            if value is None:
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            if _compare(value, operator, threshold):
                events.append(
                    {"asset_id": asset_id, "parameter": parameter, "value": value}
                )
    return events


async def _maybe_call(conn: Any, method: str) -> Any:
    fn = getattr(conn, method, None)
    if fn is None:
        return None
    if asyncio.iscoroutinefunction(fn):
        return await fn()
    return fn()


def _compare(value: float, operator: str, threshold: float) -> bool:
    if operator in (">", "gt"):
        return value > threshold
    if operator in (">=", "gte"):
        return value >= threshold
    if operator in ("<", "lt"):
        return value < threshold
    if operator in ("<=", "lte"):
        return value <= threshold
    if operator in ("==", "eq"):
        return value == threshold
    return False


def _resolve_llm(db: Any, org_id: str) -> Any:
    settings = get_settings()
    spec = llm_config_service.effective_org_llm(db, org_id)
    if spec is not None:
        return _to_framework_llm(spec["model"], spec["api_key"], spec["api_base"])
    default = (settings.default_llm or "").strip()
    return _to_framework_llm(default) if default else None


# ---------------------------------------------------------------------------
# Process-wide instance
# ---------------------------------------------------------------------------

_scheduler: WorkflowScheduler | None = None


def get_scheduler(tick_seconds: float = DEFAULT_TICK_SECONDS) -> WorkflowScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = WorkflowScheduler(tick_seconds=tick_seconds)
    return _scheduler


def reset_scheduler() -> None:
    global _scheduler
    _scheduler = None
