"""Visual workflow endpoints (P9): node catalog, CRUD, run, run history.

Roles mirror the connectors page:
* member+ may browse the catalog, list/read workflows, run a workflow and
  read run history;
* admin+ may create/update/delete workflows.

A run is *synchronous* in this first iteration (manual trigger only): the
endpoint awaits ``WorkflowEngine.execute`` and returns the result. Async
execution + alarm/schedule triggers are a later milestone.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import get_db
from app.deps import MembershipDep, UserDep
from app.models import Membership, Role, User, WorkflowDefinition, WorkflowRun, utcnow
from app.schemas import (
    WorkflowDefinitionIn,
    WorkflowDefinitionOut,
    WorkflowNodeCatalogOut,
    WorkflowNodeOut,
    WorkflowRunOut,
    WorkflowRunRequest,
    WorkflowStepIn,
    WorkflowTriggerNodeOut,
)
from app.services import workflows as workflow_service
from app.services import llm_config as llm_config_service
from app.services.agents import _to_framework_llm

router = APIRouter(prefix="/organizations/{organization_id}/workflows", tags=["workflows"])
DbDep = Annotated[Session, Depends(get_db)]


def _require_admin(membership: Membership) -> None:
    from app.models import role_rank

    if role_rank(membership.role) < role_rank(Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "requires at least role 'admin'")


def _to_out(row: WorkflowDefinition) -> WorkflowDefinitionOut:
    return WorkflowDefinitionOut(
        id=row.id,
        organization_id=row.organization_id,
        name=row.name,
        description=row.description,
        trigger_type=row.trigger_type,
        trigger_filter=row.trigger_filter or {},
        steps=[WorkflowStepIn(**s) for s in (row.steps or [])],
        enabled=bool(row.enabled),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _get_definition(db: Session, org_id: str, workflow_id: str) -> WorkflowDefinition:
    row = db.get(WorkflowDefinition, workflow_id)
    if row is None or row.organization_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "workflow not found")
    return row


def _resolve_llm(db: Session, org_id: str) -> Any:
    """The org's effective LLM (per-org config, else the global default)."""
    settings = get_settings()
    spec = llm_config_service.effective_org_llm(db, org_id)
    if spec is not None:
        return _to_framework_llm(spec["model"], spec["api_key"], spec["api_base"])
    default = (settings.default_llm or "").strip()
    if not default:
        return None
    return _to_framework_llm(default)


@router.get("/nodes", response_model=WorkflowNodeCatalogOut)
def workflow_nodes(membership: MembershipDep) -> WorkflowNodeCatalogOut:
    """The draggable palette: trigger types + step nodes derived from the framework."""
    catalog = workflow_service.node_catalog()
    return WorkflowNodeCatalogOut(
        triggers=[WorkflowTriggerNodeOut(**t) for t in catalog["triggers"]],
        nodes=[WorkflowNodeOut(**n) for n in catalog["nodes"]],
    )


@router.get("", response_model=list[WorkflowDefinitionOut])
def list_workflows(membership: MembershipDep, db: DbDep) -> list[WorkflowDefinitionOut]:
    rows = db.scalars(
        select(WorkflowDefinition)
        .where(WorkflowDefinition.organization_id == membership.organization_id)
        .order_by(WorkflowDefinition.updated_at.desc())
    ).all()
    return [_to_out(r) for r in rows]


@router.post("", response_model=WorkflowDefinitionOut, status_code=status.HTTP_201_CREATED)
def create_workflow(
    payload: WorkflowDefinitionIn,
    membership: MembershipDep,
    user: UserDep,
    db: DbDep,
) -> WorkflowDefinitionOut:
    _require_admin(membership)
    # Validate the step list round-trips through the framework model.
    try:
        workflow_service.workflow_from_dict(
            {
                "name": payload.name,
                "description": payload.description,
                "trigger": {"type": payload.trigger.type, "filter": payload.trigger.filter},
                "steps": [s.model_dump() for s in payload.steps],
            }
        )
    except (ValueError, KeyError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    row = WorkflowDefinition(
        organization_id=membership.organization_id,
        name=payload.name,
        description=payload.description,
        trigger_type=payload.trigger.type,
        trigger_filter=payload.trigger.filter,
        steps=[s.model_dump() for s in payload.steps],
        enabled=payload.enabled,
        created_by=user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.get("/{workflow_id}", response_model=WorkflowDefinitionOut)
def get_workflow(
    workflow_id: str, membership: MembershipDep, db: DbDep
) -> WorkflowDefinitionOut:
    return _to_out(_get_definition(db, membership.organization_id, workflow_id))


@router.put("/{workflow_id}", response_model=WorkflowDefinitionOut)
def update_workflow(
    workflow_id: str,
    payload: WorkflowDefinitionIn,
    membership: MembershipDep,
    db: DbDep,
) -> WorkflowDefinitionOut:
    _require_admin(membership)
    row = _get_definition(db, membership.organization_id, workflow_id)
    try:
        workflow_service.workflow_from_dict(
            {
                "name": payload.name,
                "description": payload.description,
                "trigger": {"type": payload.trigger.type, "filter": payload.trigger.filter},
                "steps": [s.model_dump() for s in payload.steps],
            }
        )
    except (ValueError, KeyError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    row.name = payload.name
    row.description = payload.description
    row.trigger_type = payload.trigger.type
    row.trigger_filter = payload.trigger.filter
    row.steps = [s.model_dump() for s in payload.steps]
    row.enabled = payload.enabled
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.delete("/{workflow_id}")
def delete_workflow(workflow_id: str, membership: MembershipDep, db: DbDep) -> dict[str, bool]:
    _require_admin(membership)
    row = _get_definition(db, membership.organization_id, workflow_id)
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.post("/{workflow_id}/run", response_model=WorkflowRunOut)
async def run_workflow(
    workflow_id: str,
    payload: WorkflowRunRequest,
    membership: MembershipDep,
    user: UserDep,
    db: DbDep,
) -> WorkflowRunOut:
    row = _get_definition(db, membership.organization_id, workflow_id)

    run_row = WorkflowRun(
        workflow_id=row.id,
        trigger_event=payload.trigger_event,
        status="running",
        created_by=user.id,
    )
    db.add(run_row)
    db.commit()
    db.refresh(run_row)

    try:
        workflow = workflow_service.workflow_from_dict(
            {
                "name": row.name,
                "description": row.description,
                "trigger": {"type": row.trigger_type, "filter": row.trigger_filter or {}},
                "steps": row.steps or [],
            }
        )
        connector_specs = workflow_service.load_workflow_connector_specs(
            db, membership.organization_id
        )
        llm = _resolve_llm(db, membership.organization_id)
        result = await workflow_service.run_workflow(
            workflow=workflow,
            connector_specs=connector_specs,
            llm=llm,
            trigger_event=payload.trigger_event,
        )
        run_row.status = "success" if result["success"] else "failed"
        run_row.result = result
    except Exception as exc:  # workflow wiring / execution failure
        run_row.status = "failed"
        run_row.error = str(exc)[:2000]
    db.commit()
    db.refresh(run_row)
    return _run_to_out(run_row)


@router.get("/{workflow_id}/runs", response_model=list[WorkflowRunOut])
def list_runs(
    workflow_id: str, membership: MembershipDep, db: DbDep
) -> list[WorkflowRunOut]:
    _get_definition(db, membership.organization_id, workflow_id)
    rows = db.scalars(
        select(WorkflowRun)
        .where(WorkflowRun.workflow_id == workflow_id)
        .order_by(WorkflowRun.created_at.desc())
        .limit(50)
    ).all()
    return [_run_to_out(r) for r in rows]


def _run_to_out(row: WorkflowRun) -> WorkflowRunOut:
    return WorkflowRunOut(
        id=row.id,
        workflow_id=row.workflow_id,
        trigger_event=row.trigger_event or {},
        status=row.status,
        result=row.result or {},
        error=row.error,
        created_at=row.created_at,
    )
