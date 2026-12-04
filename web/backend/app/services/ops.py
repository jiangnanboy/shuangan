"""Ops dashboard read facade (P4).

Reads the org's asset-capable connector (single CMMS) and maps framework
domain objects into stable JSON rows for the dashboard endpoints.

Design notes:

* LLM-independent — the dashboard talks to the connector directly, not the
  Agent, so it works even before a model is configured.
* Robust field access — rows may arrive as pydantic domain objects *or* plain
  dicts (test doubles / future connectors); :func:`_field` handles both.
* In-memory TTL cache per org+resource keeps repeated overview polls cheap;
  :func:`invalidate` clears it whenever connector config changes.
* "Alerts/预警" are computed from what a CMMS can actually tell us: open
  high-risk/predictive work orders and spare parts below their reorder point
  (the framework has no connector-level alarm-reading capability).
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import structlog
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Organization
from app.services.connectors import build_connector, load_agent_specs
from shuangan.agent.tool_errors import public_error_text
from shuangan.connectors.capabilities import Capability

logger = structlog.get_logger(__name__)


class OpsUnavailable(Exception):
    """Raised when the org has no usable asset connector."""


# --- field helpers ---------------------------------------------------------


def _field(row: Any, key: str, default: Any = "") -> Any:
    if isinstance(row, dict):
        return row.get(key, default)
    return getattr(row, key, default)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _rows(rows: list[Any], keys: list[str], keep: set[str] | None = None) -> list[dict[str, Any]]:
    keep = keep or set()
    out: list[dict[str, Any]] = []
    for r in rows:
        row: dict[str, Any] = {}
        for k in keys:
            raw = _field(r, k)
            row[k] = raw if k in keep else _text(raw)
        out.append(row)
    return out


# --- low-level reads --------------------------------------------------------


async def _cmms_for(db: Session, organization: Organization) -> Any:
    """Build + connect the org's asset connector (LLM not required)."""
    specs = load_agent_specs(db, organization.id)
    if not specs:
        raise OpsUnavailable(
            "尚未配置资产连接器（CMMS）。请先在「连接器」页添加并启用一个资产连接器。"
        )
    spec = specs[0]
    try:
        connector = build_connector(spec["connector_type"], spec.get("settings") or {})
    except ValueError as exc:
        raise OpsUnavailable(f"资产连接器配置有误：{exc}") from exc
    cfg = get_settings()
    try:
        await asyncio.wait_for(connector.connect(), timeout=cfg.connector_test_timeout_seconds)
    except asyncio.TimeoutError as exc:
        raise OpsUnavailable("资产连接器连接超时。") from exc
    except Exception as exc:
        # public_error_text keeps a library exception's URL/token out of the
        # API response: a shuangan error keeps its scrubbed message, anything
        # else is shown by its type only.
        raise OpsUnavailable(
            f"资产连接器连接失败：{public_error_text(exc)}"
        ) from exc
    return connector


async def _read_all(connector: Any, method: str) -> list[Any]:
    fn = getattr(connector, method, None)
    if not callable(fn):
        return []
    try:
        return await fn() or []
    except Exception as exc:  # connector may raise when not connected etc.
        logger.warning("ops_read_failed", method=method, error=str(exc)[:200])
        raise OpsUnavailable(f"读取{method}失败：{public_error_text(exc)}") from exc


# --- mappers ----------------------------------------------------------------


ASSET_KEYS = [
    "id", "name", "type", "location", "manufacturer", "model",
    "criticality", "status", "install_date", "equipment_class_code",
]
WORK_ORDER_KEYS = [
    "id", "type", "priority", "status", "asset_id",
    "description", "due_date", "created_at",
]


def _spare_rows(raw: list[Any]) -> list[dict[str, Any]]:
    """Map spare parts (pydantic objects or plain dicts) to the API row shape.

    The framework's :class:`~shuangan.domain.spare_part.SparePart` names the
    stock level ``stock_quantity`` and uses ``sku`` as its identifier, while
    the console API contract exposes ``id`` and ``quantity_on_hand``. Both a
    framework object and a plain dict (test doubles / older connectors) are
    accepted: ``id`` falls back to ``sku``, and ``quantity_on_hand`` falls
    back to the legacy ``quantity_on_hand`` key on a dict.
    """
    out: list[dict[str, Any]] = []
    for p in raw:
        sku = _text(_field(p, "sku"))
        stock = _field(p, "stock_quantity")
        if stock in (None, ""):
            stock = _field(p, "quantity_on_hand", 0)
        out.append(
            {
                "id": _field(p, "id", sku) or sku,
                "name": _text(_field(p, "name")),
                "sku": sku,
                "quantity_on_hand": _text(stock),
                "reorder_point": _text(_field(p, "reorder_point")),
                "compatible_assets": _field(p, "compatible_assets") or [],
            }
        )
    return out

_OPEN_STATUSES = {"created", "assigned", "in_progress", "open"}
_HIGH_PRIORITIES = {"high", "critical", "urgent", "p1", "p0"}


def _status(wo: dict[str, Any]) -> str:
    return _text(_field(wo, "status")).lower()


def _is_open(wo: dict[str, Any]) -> bool:
    status = _status(wo)
    return status in _OPEN_STATUSES or status not in {
        "completed", "closed", "cancelled", "canceled", "done",
    }


def map_work_orders(raw: list[Any]) -> list[dict[str, Any]]:
    return _rows(raw, WORK_ORDER_KEYS)


# --- cached resource access --------------------------------------------------


class _Cache:
    def __init__(self) -> None:
        self._items: dict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = {}
        self._lock = asyncio.Lock()

    def invalidate(self, organization_id: str) -> None:
        for key in [k for k in self._items if k[0] == organization_id]:
            self._items.pop(key, None)

    async def get(self, key: tuple[str, str], producer) -> list[dict[str, Any]]:  # noqa: ANN001
        ttl = get_settings().ops_cache_seconds
        now = time.monotonic()
        hit = self._items.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        async with self._lock:
            hit = self._items.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
            value = await producer()
            self._items[key] = (time.monotonic(), value)
            return value


_cache = _Cache()


def invalidate(organization_id: str) -> None:
    """Clear cached reads after connector config changes."""
    _cache.invalidate(organization_id)


# --- public queries ----------------------------------------------------------


async def overview(db: Session, organization: Organization) -> dict[str, Any]:
    assets = await _cached_assets(db, organization)
    wos = await _cached_work_orders(db, organization)
    spares = await _cached_spares(db, organization)

    open_wos = [w for w in wos if _is_open(w)]
    critical_assets = [
        a for a in assets if _text(_field(a, "criticality")).upper() in {"A", "CRITICAL"}
    ]
    high_risk = [w for w in open_wos if _text(_field(w, "priority")).lower() in _HIGH_PRIORITIES]

    return {
        "assets": len(assets),
        "open_work_orders": len(open_wos),
        "high_risk_work_orders": len(high_risk),
        "critical_assets": len(critical_assets),
        "spare_parts": len(spares),
        "stock_alerts": _stock_alerts(spares),
        "recent_work_orders": open_wos[:5],
        "recent_assets": assets[:8],
    }


async def list_assets(
    db: Session, organization: Organization, *, search: str = "", asset_type: str = "", limit: int = 200
) -> dict[str, Any]:
    assets = await _cached_assets(db, organization)
    if search:
        s = search.lower()
        assets = [a for a in assets if s in _text(_field(a, "id")).lower()
                  or s in _text(_field(a, "name")).lower()
                  or s in _text(_field(a, "location")).lower()]
    if asset_type:
        assets = [a for a in assets if _text(_field(a, "type")).lower() == asset_type.lower()]
    return {"total": len(assets), "assets": assets[:limit]}


async def asset_detail(db: Session, organization: Organization, asset_id: str) -> dict[str, Any]:
    assets = await _cached_assets(db, organization)
    asset = next((a for a in assets if _field(a, "id") == asset_id), None)
    if asset is None:
        return {}
    wos = await _cached_work_orders(db, organization)
    related = [w for w in wos if _field(w, "asset_id") == asset_id]
    spares = await _cached_spares(db, organization)
    compatible = [
        {"id": _field(p, "id"), "name": _field(p, "name")}
        for p in spares
        if asset_id in (_field(p, "compatible_assets") or [])
    ]
    return {
        "asset": asset,
        "open_work_orders": [w for w in related if _is_open(w)],
        "work_order_count": len(related),
        "compatible_spares": compatible,
    }


async def list_work_orders(
    db: Session,
    organization: Organization,
    *,
    asset_id: str = "",
    status: str = "",
    priority: str = "",
    limit: int = 200,
) -> dict[str, Any]:
    wos = await _cached_work_orders(db, organization)
    if asset_id:
        wos = [w for w in wos if _field(w, "asset_id") == asset_id]
    if status:
        target = status.lower()
        if target in {"open", "active", "未关闭"}:
            wos = [w for w in wos if _is_open(w)]
        elif target in {"closed", "done"}:
            wos = [w for w in wos if not _is_open(w)]
        else:
            wos = [w for w in wos if _status(w) == target]
    if priority:
        wos = [w for w in wos if _text(_field(w, "priority")).lower() == priority.lower()]
    wos.sort(key=lambda w: _text(_field(w, "created_at")), reverse=True)
    return {"total": len(wos), "work_orders": wos[:limit]}


async def list_spare_parts(
    db: Session, organization: Organization, *, below_reorder: bool = False, limit: int = 200
) -> dict[str, Any]:
    spares = await _cached_spares(db, organization)
    if below_reorder:
        spares = [p for p in spares if _below_reorder(p)]
    return {"total": len(spares), "spare_parts": spares[:limit]}


async def alerts(db: Session, organization: Organization, *, limit: int = 100) -> dict[str, Any]:
    """Warning feed: open high-risk work orders + low-stock spare parts."""
    assets = {_text(_field(a, "id")): a for a in await _cached_assets(db, organization)}
    wos = await _cached_work_orders(db, organization)
    spares = await _cached_spares(db, organization)

    items: list[dict[str, Any]] = []
    for w in wos:
        if not _is_open(w):
            continue
        priority = _text(_field(w, "priority")).lower()
        wo_type = _text(_field(w, "type")).lower()
        if priority in _HIGH_PRIORITIES or wo_type in {"predictive", "prediction"}:
            asset_id = _text(_field(w, "asset_id"))
            a = assets.get(asset_id)
            items.append(
                {
                    "kind": "work_order",
                    "level": "high" if priority in _HIGH_PRIORITIES else "info",
                    "asset_id": asset_id,
                    "asset_name": _text(_field(a, "name")) if a else "",
                    "title": _text(_field(w, "description")) or f"工单 {_text(_field(w, 'id'))}",
                    "ref_id": _text(_field(w, "id")),
                    "status": _status(w),
                }
            )
    for p in spares:
        if _below_reorder(p):
            items.append(
                {
                    "kind": "stock",
                    "level": "warn",
                    "asset_id": "",
                    "asset_name": "",
                    "title": f"备件库存低于再订购点：{_text(_field(p, 'name'))}",
                    "ref_id": _text(_field(p, "id")),
                    "status": f"库存 {_text(_field(p, 'quantity_on_hand'))}/{_text(_field(p, 'reorder_point'))}",
                }
            )
    items.sort(key=lambda x: 0 if x["level"] == "high" else 1 if x["level"] == "warn" else 2)
    return {"total": len(items), "alerts": items[:limit]}


# --- internals ----------------------------------------------------------------

def _below_reorder(spare: dict[str, Any]) -> bool:
    try:
        qty = int(_field(spare, "quantity_on_hand"))
        reorder = int(_field(spare, "reorder_point"))
    except (TypeError, ValueError):
        return False
    return qty < reorder


def _stock_alerts(spares: list[dict[str, Any]]) -> int:
    return sum(1 for p in spares if _below_reorder(p))


async def _cached_assets(db: Session, organization: Organization) -> list[dict[str, Any]]:
    async def produce() -> list[dict[str, Any]]:
        connector = await _cmms_for(db, organization)
        raw = await _read_all(connector, "read_assets")
        rows = _rows(raw, ASSET_KEYS)
        rows.sort(key=lambda a: _text(_field(a, "id")))
        return rows

    return await _cache.get((organization.id, "assets"), produce)


async def _cached_work_orders(db: Session, organization: Organization) -> list[dict[str, Any]]:
    async def produce() -> list[dict[str, Any]]:
        connector = await _cmms_for(db, organization)
        raw = await _read_all(connector, "read_work_orders")
        return map_work_orders(raw)

    return await _cache.get((organization.id, "work_orders"), produce)


async def _cached_spares(db: Session, organization: Organization) -> list[dict[str, Any]]:
    async def produce() -> list[dict[str, Any]]:
        connector = await _cmms_for(db, organization)
        # Optional capability: a REST CMMS without the ``read_spare_parts``
        # endpoint must not take down the whole overview — show no section
        # instead of an error (local mode always declares it). A test double
        # or legacy connector without a ``capabilities`` attribute is read
        # as-is.
        caps = getattr(connector, "capabilities", None)
        if caps is not None and Capability.READ_SPARE_PARTS not in caps:
            return []
        raw = await _read_all(connector, "read_spare_parts")
        return _spare_rows(raw)

    return await _cache.get((organization.id, "spare_parts"), produce)
