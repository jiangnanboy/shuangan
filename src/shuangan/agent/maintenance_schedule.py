"""The ``get_maintenance_schedule`` agent tool.

Lists preventive-maintenance plans from the first connector that declares
:attr:`~shuangan.connectors.capabilities.Capability.READ_MAINTENANCE_PLANS` —
the same first-provider rule the other CMMS read tools follow — with each
plan's recurrence, tasks, effort and required skills.

Due dates are deliberately **not** computed. shuangan's connectors do not
read when a plan was last executed (some CMMSs record it; no mapper maps it
yet); without that, a calendar projection
(:meth:`~shuangan.domain.services.maintenance_scheduler.MaintenanceScheduler.scan_due_plans`)
can only assume the last run was exactly one interval ago — which reports
every active plan as due today. The tool says so instead of inventing dates.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from shuangan.agent.tool_errors import read_tool_error
from shuangan.connectors.capabilities import Capability

if TYPE_CHECKING:
    from shuangan.connectors.base import ConnectorRegistry
    from shuangan.domain.maintenance_plan import MaintenancePlan

DUE_DATES_NOTE = (
    "Due dates are not computed: shuangan reads each plan's recurrence but "
    "not when the plan was last executed."
)


def _plan_summary(plan: MaintenancePlan) -> dict[str, Any]:
    """Serialize one plan for the LLM (recurrence, work content, effort)."""
    return {
        "plan_id": plan.id,
        "plan_name": plan.name,
        "asset_id": plan.asset_id,
        "active": plan.active,
        "interval_days": plan.interval.total_days or None,
        "interval_operating_hours": plan.interval.hours or None,
        "tasks": list(plan.tasks),
        "estimated_duration_hours": plan.estimated_duration_hours,
        "required_skills": list(plan.required_skills),
    }


async def get_maintenance_schedule(
    registry: ConnectorRegistry,
    *,
    asset_id: str = "",
) -> dict[str, Any]:
    """Return the preventive-maintenance plans for an asset or the whole plant.

    Args:
        registry: The agent's connector registry.
        asset_id: Keep only the plans for this asset (all plans when empty).

    Returns:
        ``{"plans": [...], "due_dates": <note>}`` plus a ``note`` when no plan
        matches, or ``{"error": ...}`` when no connector provides plans or the
        read fails.
    """
    providers = registry.find_by_capability(Capability.READ_MAINTENANCE_PLANS)
    if not providers:
        return {"error": "No connector provides maintenance plans"}
    connector_name, connector = providers[0]
    try:
        plans: list[MaintenancePlan] = await connector.read_maintenance_plans()  # type: ignore[attr-defined]
    except Exception as exc:
        # A REST backend fails with httpx errors, not only ConnectorError; any
        # provider failure becomes an error the model can relay, not an
        # exception that aborts the whole turn.
        return read_tool_error(
            exc,
            "maintenance_plans_read_failed",
            connector=connector_name,
            asset_id=asset_id,
            operation="get_maintenance_schedule",
        )

    if asset_id:
        plans = [plan for plan in plans if plan.asset_id == asset_id]
    result: dict[str, Any] = {
        "plans": [_plan_summary(plan) for plan in plans],
        "due_dates": DUE_DATES_NOTE,
    }
    if not plans:
        result["note"] = (
            f"No maintenance plans found for asset {asset_id!r}."
            if asset_id
            else "The CMMS returned no maintenance plans."
        )
    return result
