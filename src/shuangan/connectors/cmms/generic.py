"""GenericCmmsConnector — configurable REST adapter for any CMMS.

Works with any REST-based CMMS by mapping JSON responses to ShuangAn
domain entities via a user-supplied schema mapping. Supports pluggable
authentication and pagination strategies, plus a local JSON data source
for demos and quickstarts.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import errno
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, TypeVar, TypeVarTuple
from urllib.parse import parse_qsl

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from concurrent.futures import Future

    from shuangan.connectors.cmms.generic_schema import GenericCmmsYamlConfig

import jmespath
import structlog
from pydantic import Field, ValidationError

from shuangan.connectors._settings import validate_setting, validate_settings
from shuangan.connectors.base import ConnectorHealth, ConnectorStatus, sandbox_aware
from shuangan.connectors.capabilities import Capability
from shuangan.connectors.cmms._http_errors import rest_errors, write_outcome_unknown
from shuangan.connectors.cmms.auth import (
    ApiKeyHeaderAuth,
    BasicAuth,
    BearerAuth,
    NoAuth,
)
from shuangan.connectors.cmms.filters import spare_part_filters
from shuangan.connectors.cmms.generic_coercers import (
    COERCER_REGISTRY as _YAML_COERCERS,
)
from shuangan.connectors.cmms.generic_coercers import resolve_path
from shuangan.connectors.cmms.pagination import (
    CursorPagination,
    MalformedPageError,
    NoPagination,
    OffsetLimitPagination,
    PageNumberPagination,
    PaginationStrategy,
)
from shuangan.connectors.cmms.paths import path_segment
from shuangan.domain.asset import Asset, AssetType, Criticality
from shuangan.domain.failure_mode import FailureMode
from shuangan.domain.maintenance_plan import Interval, MaintenancePlan
from shuangan.domain.spare_part import SparePart
from shuangan.domain.work_order import (
    FailureImpact,
    Priority,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from shuangan.exceptions import (
    ConnectorAuthError,
    ConnectorConfigError,
    ConnectorError,
    ConnectorLockedError,
    ConnectorSchemaError,
)

logger = structlog.get_logger(__name__)

_T = TypeVar("_T")
_Ts = TypeVarTuple("_Ts")

# How long disconnect() waits for a local-mode write still running on the file thread.
_DISCONNECT_WAIT_SEC = 5.0

# How long a local-mode write waits for another writer's lock on
# work_orders.json before it gives up without writing anything, and how often
# it tries the lock meanwhile.
_LOCK_WAIT_SEC = 5.0
_LOCK_POLL_SEC = 0.02

# Plain unions (not Annotated) for use as runtime type annotations.
# The Annotated discriminated unions live in auth.py / pagination.py for
# pydantic serialization purposes.
_AuthUnion = BearerAuth | BasicAuth | ApiKeyHeaderAuth | NoAuth
_PaginationUnion = NoPagination | OffsetLimitPagination | PageNumberPagination | CursorPagination

# The auth union keyed by ``type``, for ``auth`` given as the plain dict a
# shuangan.yaml settings block carries. It is a deliberate subset of
# auth.AuthStrategy (OAuth2 is not supported here); pagination dicts are
# validated against pagination.PaginationStrategy as is.
_AuthSetting = Annotated[_AuthUnion, Field(discriminator="type")]


def _require_httpx() -> Any:
    """Import httpx lazily, raising a clear error if the extra is missing."""
    try:
        import httpx
    except ImportError as exc:
        raise ConnectorError(
            "httpx is required for REST mode. Install with: pip install shuangan-ai[cmms-rest]"
        ) from exc
    return httpx


# ----------------------------------------------------------------------
# Local mode: the cross-writer lock of work_orders.json
# ----------------------------------------------------------------------
# An OS advisory lock on a sibling file, taken through a handle of its own for
# each write. Writers holding different handles exclude each other, whether
# they are connectors of one process or of different processes, and the
# operating system releases the lock when its handle is closed or its process
# ends, however it ends, so a lock is never left stale. Programs that do not
# take the lock (a text editor, an older ShuangAn) are not excluded.

if sys.platform == "win32":  # pragma: no cover - CI runs on Linux; the tests run here on Windows
    import msvcrt

    def _try_lock(fd: int) -> bool:
        """Lock the first byte of ``fd``'s file, without waiting.

        Returns False when another handle holds it: ``msvcrt.locking`` locks
        belong to a handle, so another handle of this process is refused too.
        """
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EDEADLOCK):
                return False
            raise
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        """Take an exclusive ``flock`` on ``fd``, without waiting.

        Returns False when another open file holds it. ``flock`` locks, unlike
        ``lockf`` ones, belong to the open file, not to the process, so another
        connector of this process is refused too.
        """
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def _write_lock(path: Path) -> Iterator[None]:
    """Hold the cross-writer lock of ``path`` while the block runs.

    The lock is taken on ``<name>.lock`` beside ``path``. That file is created
    on the first write and never removed: removing it would let two writers
    lock two different files. A lock held by another writer is waited for, up
    to ``_LOCK_WAIT_SEC``. Runs on the file thread.

    The lock file is opened read-only, which both lock calls accept, so a lock
    file another OS user created can still be locked. The errors below are
    raised before the block runs, so nothing was written and the caller can
    repeat the write.

    Raises:
        ConnectorLockedError: If another writer still holds the lock after
            ``_LOCK_WAIT_SEC``, or the lock file cannot be created for lack
            of permission.
        ConnectorError: If the lock file cannot be opened or locked otherwise.
    """
    try:
        fd = os.open(path.with_name(path.name + ".lock"), os.O_RDONLY | os.O_CREAT, 0o666)
    except OSError as exc:
        raise _lock_error(exc, path) from exc
    try:
        deadline = time.monotonic() + _LOCK_WAIT_SEC
        try:
            while not _try_lock(fd):
                if time.monotonic() >= deadline:
                    raise ConnectorLockedError(
                        f"Another connector or process is writing {path.name}: waited "
                        f"{_LOCK_WAIT_SEC:g} s for it; nothing was written"
                    )
                time.sleep(_LOCK_POLL_SEC)
        except OSError as exc:
            raise _lock_error(exc, path) from exc
        try:
            yield
        finally:
            # Closing the handle releases the lock as well, so a failed unlock
            # must not turn a write that has already replaced the file into an
            # error.
            with contextlib.suppress(OSError):
                _unlock(fd)
    finally:
        with contextlib.suppress(OSError):
            os.close(fd)


def _lock_error(exc: OSError, path: Path) -> ConnectorError:
    """The error for a lock that could not be opened or taken, before any write."""
    if isinstance(exc, PermissionError):
        return _file_write_error(exc, path)
    return ConnectorError(
        f"Could not lock {path.name} for writing ({type(exc).__name__}); nothing was written"
    )


def _file_write_error(exc: OSError, path: Path) -> ConnectorError:
    """Map a write-side OS error onto the connector error contract.

    As Excel's ``_file_write_error``, except that an error other than a
    permission one is named by its type only, as the error message contract
    asks of a new site (the OS text stays on the chained exception).
    """
    if isinstance(exc, PermissionError):
        return ConnectorLockedError(
            f"Cannot write {path.name}: it is open in another program, "
            "or this process lacks write permission"
        )
    return ConnectorError(f"Could not write {path.name} ({type(exc).__name__})")


def _log_failure_after_cancel(log_fields: dict[str, str], future: Future[Any]) -> None:
    """Log the failure of a file-thread call whose caller was cancelled.

    Attached as a done-callback only once the caller is gone, so it runs on
    the file thread as the call ends (or at once, if it has already ended)
    and never repeats a failure that a caller received. A call dropped
    before it ran did nothing, and is not logged.
    """
    if future.cancelled():
        return
    exc = future.exception()
    if exc is not None:
        logger.error(
            "failed_after_cancel",
            connector="GenericCmmsConnector",
            **log_fields,
            error_type=type(exc).__name__,
            error=str(exc),
        )


class GenericCmmsConnector:
    """Configurable connector that wraps any REST-based CMMS.

    Can also be pointed at local JSON files for offline / demo usage.

    Args:
        url: Base URL of the CMMS REST API (optional for local mode).
        api_key: Bearer token for authentication. Legacy shortcut —
            equivalent to ``auth=BearerAuth(token=api_key)``. Ignored when
            ``auth`` is provided.
        data_dir: Path to a directory of JSON files used as a local data source.
        schema_mapping: Dictionary that maps CMMS field names to ShuangAn
            field names. Supports two forms:

            * **Flat rename**: ``{"assets": {"asset_id": "id"}}`` renames
              top-level keys in each raw item.
            * **JMESPath extraction**: ``{"assets": {"_fields":
              {"id": "equipment.id", "name": "meta.display_name"}}}``
              extracts nested fields via JMESPath expressions.
        auth: Authentication strategy for REST mode — a model instance or
            the equivalent dict selected by ``type`` (``bearer``, ``basic``,
            ``api_key``, ``none``), as a ``shuangan.yaml`` settings block
            carries it. Defaults to deriving a :class:`BearerAuth` from
            ``api_key`` when the latter is set. Use :class:`NoAuth`
            explicitly for endpoints that require no credentials.
        pagination: Pagination strategy for list-style REST endpoints — a
            model instance or the equivalent dict selected by ``type``
            (``none``, ``offset_limit``, ``page_number``, ``cursor``).
            Defaults to :class:`NoPagination` (single-shot GET) which
            preserves the behaviour of earlier versions.
        endpoints: Optional REST endpoints, keyed by operation, each a dict
            with a ``path`` relative to ``url`` (a query string in it is
            kept). A configured key declares the matching capability in REST
            mode: ``get_work_order`` and ``update_work_order`` (``{id}`` in
            the path; update also takes ``method`` and ``field_map``),
            ``read_maintenance_plans``, ``read_spare_parts``, and
            ``read_maintenance_history`` (``{asset_id}`` in the path or its
            query string, else an ``asset_id`` query param). Unused in local
            mode, which serves every capability from the JSON files.
        yaml_mapping: Declarative field mapping between the CMMS REST
            payloads and ShuangAn entities — a
            :class:`~shuangan.connectors.cmms.generic_schema.GenericCmmsYamlConfig`
            or the same structure as a plain dict (``mapping:`` with
            ``asset`` / ``work_order`` entries), as a ``shuangan.yaml``
            ``settings`` block carries it.

    Example:
        ```python
        # Local mode with sample data
        cmms = GenericCmmsConnector(data_dir="sample_data/cmms")
        await cmms.connect()
        assets = await cmms.read_assets()

        # REST mode, legacy single-key auth
        cmms = GenericCmmsConnector(
            url="https://cmms.example.com/api",
            api_key="...",
        )

        # REST mode, modern CMMS with Basic auth, offset/limit pagination
        # and nested response format
        from shuangan.connectors.cmms import (
            BasicAuth,
            OffsetLimitPagination,
        )

        cmms = GenericCmmsConnector(
            url="https://cmms.example.com/api",
            auth=BasicAuth(username="svc", password="..."),
            pagination=OffsetLimitPagination(
                limit_param="size",
                offset_param="start",
                page_size=50,
                items_path="data",
            ),
            schema_mapping={
                "assets": {
                    "_fields": {
                        "id": "equipment.id",
                        "name": "equipment.display_name",
                        "criticality": "meta.criticality_class",
                    },
                },
            },
        )
        ```
    """

    _BASE_CAPABILITIES: ClassVar[frozenset[Capability]] = frozenset(
        {
            Capability.READ_ASSETS,
            Capability.READ_WORK_ORDERS,
            Capability.CREATE_WORK_ORDER,
        }
    )

    # Maps optional capabilities to the endpoint config key that enables them.
    _OPTIONAL_CAPABILITIES: ClassVar[dict[Capability, str]] = {
        Capability.GET_WORK_ORDER: "get_work_order",
        Capability.UPDATE_WORK_ORDER: "update_work_order",
        Capability.CLOSE_WORK_ORDER: "update_work_order",
        Capability.CANCEL_WORK_ORDER: "update_work_order",
        Capability.READ_MAINTENANCE_PLANS: "read_maintenance_plans",
        Capability.READ_SPARE_PARTS: "read_spare_parts",
        Capability.READ_MAINTENANCE_HISTORY: "read_maintenance_history",
    }

    @property
    def capabilities(self) -> frozenset[Capability]:
        """Return capabilities based on configuration.

        Base capabilities are always available. Optional capabilities
        are added when running in local mode (all supported) or when
        the corresponding endpoint is configured in REST mode.
        ``READ_FAILURE_MODES`` is stricter: it is declared only when an
        actual catalog source exists (the local ``failure_modes.json``
        file or a configured REST endpoint), so the capability is a true
        signal of "has a catalog" — not merely "running in local mode".
        """
        caps = set(self._BASE_CAPABILITIES)
        for cap, endpoint_key in self._OPTIONAL_CAPABILITIES.items():
            if self._data_dir or endpoint_key in self._endpoints:
                caps.add(cap)
        if self._has_fm_source:
            caps.add(Capability.READ_FAILURE_MODES)
        return frozenset(caps)

    @staticmethod
    def _detect_failure_mode_source(data_dir: Path | None) -> bool:
        """True when a local failure-mode catalog source is present.

        Local mode only: ``read_failure_modes()`` serves the catalog
        loaded from ``failure_modes.json``. REST mode never declares the
        capability — there is no REST fetch implemented yet, and
        declaring a source the read path cannot serve would produce a
        capability that harvests an empty catalog forever.
        """
        return data_dir is not None and (data_dir / "failure_modes.json").exists()

    def __init__(
        self,
        *,
        url: str = "",
        api_key: str = "",
        data_dir: str | Path = "",
        schema_mapping: dict[str, dict[str, Any]] | None = None,
        auth: _AuthUnion | dict[str, Any] | None = None,
        pagination: _PaginationUnion | dict[str, Any] | None = None,
        endpoints: dict[str, dict[str, Any]] | None = None,
        yaml_mapping: GenericCmmsYamlConfig | dict[str, Any] | None = None,
    ) -> None:
        # From shuangan.yaml, auth / pagination arrive as plain dicts keyed by
        # ``type`` (e.g. {"type": "basic", ...}); validate them into the models.
        auth_strategy: _AuthUnion | None = (
            validate_setting(_AuthSetting, auth, "auth") if isinstance(auth, dict) else auth
        )
        pagination_strategy: _PaginationUnion | None = (
            validate_setting(PaginationStrategy, pagination, "pagination")
            if isinstance(pagination, dict)
            else pagination
        )
        self.url = url
        self._api_key = api_key
        self._data_dir = Path(data_dir) if data_dir else None
        self._schema_mapping = schema_mapping or {}
        self._connected = False
        self._endpoints = endpoints or {}
        if isinstance(yaml_mapping, dict):
            # Inline mapping from a shuangan.yaml settings block.
            from shuangan.connectors.cmms.generic_schema import GenericCmmsYamlConfig

            yaml_mapping = validate_settings(GenericCmmsYamlConfig, yaml_mapping)
        self._yaml_mapping: GenericCmmsYamlConfig | None = yaml_mapping
        # Snapshot the failure-mode source presence once (refreshed at
        # connect) — a per-access filesystem stat in the capabilities
        # property would let the declared capability flip mid-session
        # while the loaded catalog stays a connect-time snapshot.
        self._has_fm_source = self._detect_failure_mode_source(self._data_dir)

        # Auth: explicit > api_key shortcut > None (raised at connect in REST mode)
        if auth_strategy is not None:
            self._auth: _AuthUnion | None = auth_strategy
        elif api_key:
            self._auth = BearerAuth(token=api_key)
        else:
            self._auth = None

        # Pagination: default NoPagination preserves legacy single-shot behaviour
        self._pagination: _PaginationUnion = pagination_strategy or NoPagination()

        # In-memory store for local mode
        self._assets: dict[str, Asset] = {}
        self._work_orders: list[WorkOrder] = []
        self._spare_parts: list[SparePart] = []
        self._maintenance_plans: list[MaintenancePlan] = []
        self._failure_modes: list[FailureMode] = []
        # Every local-mode file access runs on this one thread, one at a time:
        # the loads of connect() and every write (see _run_on_file_thread). A
        # write whose caller was cancelled still finishes, and the next access
        # waits for it. Loads and writes replace the lists instead of changing
        # them in place, so reads on the event loop always see a whole list.
        # Writers on other threads or processes are excluded by _write_lock.
        self._file_thread = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="shuangan-generic-cmms"
        )

    # ------------------------------------------------------------------
    # Connector lifecycle
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        """Establish connection or load local data files.

        In local mode the files are read on the connector's file thread, after
        any write still running, and the records read replace those loaded
        before, so connecting again reloads the files.

        Raises:
            ConnectorError: If neither ``url`` nor ``data_dir`` is provided,
                or the REST health check fails.
            ConnectorAuthError: In REST mode, if no authentication strategy
                was supplied or the CMMS rejects it (HTTP 401/403).
            ConnectorTimeoutError: If the REST health check times out.
            ConnectorConfigError: If ``url`` is malformed.

        In local mode a file that cannot be read or parsed raises the
        underlying error (an ``OSError``, a ``ValueError`` such as a JSON or
        validation error), and the records loaded before are kept.
        """
        if self._data_dir and self._data_dir.exists():
            await self._run_on_file_thread(self._load_local_data, operation="connect")
        elif self.url:
            await self._verify_rest_connection()
        else:
            msg = "Either 'url' or 'data_dir' must be provided"
            raise ConnectorError(msg)
        self._connected = True
        logger.info(
            "connected",
            connector="GenericCmmsConnector",
            mode="local" if self._data_dir else "rest",
        )

    async def disconnect(self) -> None:
        """Wait for a local-mode write still running, then close the connection.

        A local-mode write keeps running when its caller is cancelled.
        ``disconnect()`` waits up to 5 seconds for it, so that once it returns
        the connector is not writing ``work_orders.json``; past that, it logs
        ``write_still_running`` and goes on.
        """
        try:
            if self._data_dir:
                await asyncio.wait_for(
                    self._run_on_file_thread(lambda: None), timeout=_DISCONNECT_WAIT_SEC
                )
        except TimeoutError:
            logger.warning(
                "write_still_running",
                connector="GenericCmmsConnector",
                operation="disconnect",
                timeout_sec=_DISCONNECT_WAIT_SEC,
            )
        finally:
            self._connected = False
        logger.info("disconnected", connector="GenericCmmsConnector")

    async def health_check(self) -> ConnectorHealth:
        """Check whether the connector is operational."""
        if not self._connected:
            return ConnectorHealth(
                status=ConnectorStatus.UNHEALTHY,
                message="Not connected",
            )
        return ConnectorHealth(
            status=ConnectorStatus.HEALTHY,
            message="Connected",
            details={"mode": "local" if self._data_dir else "rest"},
        )

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    async def read_failure_modes(self) -> list[FailureMode]:
        """Return all known failure modes.

        In local mode the result reflects what ``failure_modes.json``
        contained at :meth:`connect` time. The runtime's harvest treats
        the not-connected error as "this provider contributes nothing"
        rather than aborting.

        Returns:
            The failure-mode catalog loaded at connect time.

        Raises:
            ConnectorError: If called before :meth:`connect`.
        """
        self._ensure_connected()
        return list(self._failure_modes)

    async def read_assets(self) -> list[Asset]:
        """Return all known assets."""
        self._ensure_connected()
        if self._data_dir:
            return list(self._assets.values())
        return await self._rest_read_assets()

    async def get_asset(self, asset_id: str) -> Asset | None:
        """Look up a single asset by ID."""
        self._ensure_connected()
        if self._data_dir:
            return self._assets.get(asset_id)
        assets = await self._rest_read_assets(asset_id=asset_id)
        return assets[0] if assets else None

    async def read_work_orders(
        self,
        *,
        asset_id: str = "",
        status: str = "",
    ) -> list[WorkOrder]:
        """Read work orders, optionally filtered by asset or status."""
        self._ensure_connected()
        if self._data_dir:
            results = self._work_orders
            if asset_id:
                results = [wo for wo in results if wo.asset_id == asset_id]
            if status:
                results = [wo for wo in results if wo.status.value == status]
            return results
        return await self._rest_read_work_orders(asset_id=asset_id, status=status)

    @sandbox_aware
    async def create_work_order(self, work_order: WorkOrder) -> WorkOrder:
        """Create a new work order.

        In local mode the operation is idempotent on the work-order ID:
        re-creating a WO whose ID already exists returns the existing
        record rather than appending a duplicate. New work orders are
        persisted back to ``work_orders.json`` so changes survive process
        restarts (skipped when an inbound ``schema_mapping`` or
        ``yaml_mapping`` is configured; see :meth:`_persist_work_orders`).
        Local writes run one at a time: cancelling the caller does not stop a
        write that has started — it still finishes, and the next write waits
        for it, so a retry after a cancellation finds the stored work order.
        The file is re-read first, so records another process wrote to it are
        kept and count for the idempotency check. Other connectors and
        processes writing the same file take turns with this one through a
        lock on ``work_orders.json.lock``, held from the re-read to the write;
        a write waiting for that lock has started, so it too finishes after
        its caller is cancelled. A local write that raises leaves
        ``work_orders.json`` as it was, and the connector's work orders are
        those the file holds.

        Raises:
            ConnectorLockedError: In local mode, if another writer kept the
                lock for longer than 5 seconds, or ``work_orders.json`` (or
                its lock file) cannot be read or written because it is open
                in another program or for lack of permission.
            ConnectorError: In local mode, if ``work_orders.json`` cannot be
                read or parsed before the write, or cannot be locked or
                written otherwise.
        """
        self._ensure_connected()
        if self._data_dir:
            return await self._run_on_file_thread(
                self._create_local_work_order,
                work_order,
                operation="create_work_order",
                work_order_id=work_order.id,
                asset_id=work_order.asset_id,
            )
        return await self._rest_create_work_order(work_order)

    async def read_spare_parts(
        self,
        *,
        asset_id: str = "",
        sku: str = "",
    ) -> list[SparePart]:
        """Read spare parts, optionally filtered by compatible asset or SKU.

        In local mode filters the parts loaded from ``spare_parts.json``.
        In REST mode reads the configured ``read_spare_parts`` endpoint (see
        :meth:`_rest_read_spare_parts`).

        Raises:
            ConnectorError: If a filter is neither ``""`` nor an ID (see
                :func:`~shuangan.connectors.cmms.filters.spare_part_filters`),
                or, in REST mode, if the ``read_spare_parts`` endpoint is not
                configured or the call fails.
        """
        self._ensure_connected()
        asset_id, sku = spare_part_filters(asset_id, sku)
        if not self._data_dir:
            return await self._rest_read_spare_parts(asset_id=asset_id, sku=sku)
        results = self._spare_parts
        if asset_id:
            results = [sp for sp in results if asset_id in sp.compatible_assets]
        if sku:
            results = [sp for sp in results if sp.sku == sku]
        return results

    async def read_maintenance_history(
        self,
        asset_id: str,
    ) -> list[WorkOrder]:
        """Return an asset's maintenance history (its completed work orders).

        In local mode returns the asset's completed and closed work orders.
        In REST mode reads the configured ``read_maintenance_history``
        endpoint (see :meth:`_rest_read_maintenance_history`).

        Raises:
            ConnectorError: If ``asset_id`` is missing or blank, as on the
                vendor connectors: an empty history would read as "never
                repaired". In REST mode, also if the asset ID is ``.`` or
                ``..``, the ``read_maintenance_history`` endpoint is not
                configured, the call fails, or the CMMS answers with records
                of other assets.
        """
        self._ensure_connected()
        if asset_id is None or not str(asset_id).strip():
            raise ConnectorError("read_maintenance_history requires an asset_id")
        # Asset IDs are stored as text; a numeric ID would match nothing.
        wanted = str(asset_id)
        if not self._data_dir:
            return await self._rest_read_maintenance_history(wanted)
        return [
            wo
            for wo in self._work_orders
            if wo.asset_id == wanted and wo.status.value in ("completed", "closed")
        ]

    # ------------------------------------------------------------------
    # Work-order lifecycle & maintenance plans
    # ------------------------------------------------------------------

    async def get_work_order(self, work_order_id: str) -> WorkOrder | None:
        """Look up a single work order by ID."""
        self._ensure_connected()
        if self._data_dir:
            for wo in self._work_orders:
                if wo.id == work_order_id:
                    return wo
            return None
        return await self._rest_get_work_order(work_order_id)

    @sandbox_aware
    async def update_work_order(
        self,
        work_order_id: str,
        *,
        status: WorkOrderStatus | None = None,
        assigned_to: str | None = None,
        description: str | None = None,
    ) -> WorkOrder:
        """Update an existing work order.

        In local mode ``work_orders.json`` is re-read, then a copy of the
        stored work order is updated, written back, and only then replaces
        the stored one, so a failed write leaves it as it was. As with :meth:`create_work_order`,
        a write that has started finishes even if the caller is cancelled,
        the next write waits for it, and other writers of the file take turns
        with it through the lock on ``work_orders.json.lock``. In REST mode
        the configured endpoint is called and the work order is re-fetched to
        return fresh state.

        Raises:
            ConnectorLockedError: In local mode, as for
                :meth:`create_work_order`.
            ConnectorError: If the work order is not found, the status
                change is not a valid transition, or the endpoint is not
                configured in REST mode. In local mode, also as for
                :meth:`create_work_order`.
        """
        self._ensure_connected()
        if self._data_dir:
            return await self._run_on_file_thread(
                self._local_update_work_order,
                work_order_id,
                status,
                assigned_to,
                description,
                operation="update_work_order",
                work_order_id=work_order_id,
            )
        return await self._rest_update_work_order(
            work_order_id,
            status=status,
            assigned_to=assigned_to,
            description=description,
        )

    async def close_work_order(self, work_order_id: str) -> WorkOrder:
        """Transition a work order to CLOSED status."""
        return await self.update_work_order(work_order_id, status=WorkOrderStatus.CLOSED)  # type: ignore[no-any-return]

    async def cancel_work_order(self, work_order_id: str) -> WorkOrder:
        """Transition a work order to CANCELLED status."""
        return await self.update_work_order(work_order_id, status=WorkOrderStatus.CANCELLED)  # type: ignore[no-any-return]

    async def read_maintenance_plans(self) -> list[MaintenancePlan]:
        """Read preventive-maintenance plans.

        In local mode returns plans loaded from ``maintenance_plans.json``.
        In REST mode fetches from the configured endpoint with pagination.
        """
        self._ensure_connected()
        if self._data_dir:
            return list(self._maintenance_plans)
        return await self._rest_read_maintenance_plans()

    # ------------------------------------------------------------------
    # Internal: local work-order writes
    # ------------------------------------------------------------------

    async def _run_on_file_thread(
        self, func: Callable[[*_Ts], _T], /, *args: *_Ts, **log_fields: str
    ) -> _T:
        """Run ``func(*args)`` on the connector's file thread, after earlier calls.

        One thread runs every call, so no two calls overlap, whatever happens
        to their callers. A cancelled caller (an MCP request cancellation, a
        workflow step timeout) cannot stop a call that is already running, and
        the calls behind it wait for it; a call still queued when the
        cancellation reaches the thread pool, on the event loop's next
        iteration, is dropped. Nobody reads the outcome of a call that
        outlives its caller, so if that call fails, the failure is logged as
        ``failed_after_cancel``, with ``log_fields``.
        """
        future = self._submit_to_file_thread(func, *args)
        try:
            return await asyncio.wrap_future(future)
        except asyncio.CancelledError:
            future.add_done_callback(lambda done: _log_failure_after_cancel(log_fields, done))
            raise

    def _submit_to_file_thread(self, func: Callable[[*_Ts], _T], /, *args: *_Ts) -> Future[_T]:
        """Queue ``func(*args)`` on the file thread, in a copy of the caller's context."""
        context = contextvars.copy_context()  # as asyncio.to_thread does
        return self._file_thread.submit(lambda: context.run(func, *args))

    def _writes_back(self) -> bool:
        """Whether local writes go back to ``work_orders.json``.

        Only a native-format file is written back; a mapped one (``schema_mapping``
        / ``yaml_mapping``) is never written, and writes stay in memory (see
        :meth:`_persist_work_orders`).
        """
        return not self._schema_mapping and self._yaml_mapping is None

    def _work_orders_lock(self) -> contextlib.AbstractContextManager[None]:
        """The cross-writer lock of ``work_orders.json`` (see :func:`_write_lock`).

        Held from the re-read to the replace of the file by each write that
        writes it back; a write kept in memory needs none.
        """
        if self._data_dir is not None and self._writes_back():
            return _write_lock(self._data_dir / "work_orders.json")
        return contextlib.nullcontext()

    def _create_local_work_order(self, work_order: WorkOrder) -> WorkOrder:
        """Store a work order unless one with its ID is already stored.

        Returns the stored record when there is one, else ``work_order``.
        Runs on the file thread: the ID check, the file write, the in-memory
        update and the log line are one step that no other write can split
        and that cancelling the caller does not cut short. The new list
        replaces the stored one only once it is persisted: a WO kept in memory
        but not on disk would be lost on restart, and the ID check would
        return it as "existing" for a record never durably stored. The
        cross-writer lock is held from the re-read to the replace, so no other
        writer of the file can change it in between.
        """
        with self._work_orders_lock():
            self._reload_work_orders()
            stored = self._work_orders
            existing = next((wo for wo in stored if wo.id == work_order.id), None)
            if existing is not None:
                logger.info(
                    "work_order_create_idempotent_hit",
                    connector="GenericCmmsConnector",
                    operation="create_work_order",
                    work_order_id=work_order.id,
                    asset_id=work_order.asset_id,
                )
                return existing
            work_orders = [*stored, work_order]
            self._persist_work_orders(work_orders)
            self._work_orders = work_orders
        logger.info(
            "work_order_created",
            connector="GenericCmmsConnector",
            operation="create_work_order",
            work_order_id=work_order.id,
            asset_id=work_order.asset_id,
        )
        return work_order

    def _local_update_work_order(
        self,
        work_order_id: str,
        status: WorkOrderStatus | None,
        assigned_to: str | None,
        description: str | None,
    ) -> WorkOrder:
        """Update a copy of a stored work order, persist it, then store it.

        Runs on the file thread: the change, the file write, the in-memory
        update and the log line are one step that no other write can split
        and that cancelling the caller does not cut short. The copy replaces
        the stored work order only once it is persisted, so a failed write
        leaves the stored one as it was, and reads on the event loop never
        see a half-applied change. The cross-writer lock is held from the
        re-read to the replace, as for a create.
        """
        with self._work_orders_lock():
            self._reload_work_orders()
            stored = self._work_orders
            idx = next((i for i, wo in enumerate(stored) if wo.id == work_order_id), None)
            if idx is None:
                raise ConnectorError(f"Work order {work_order_id} not found")
            wo = stored[idx].model_copy(deep=True)
            if status is not None:
                try:
                    wo.transition_to(status)
                except ValueError as exc:
                    raise ConnectorError(str(exc)) from exc
            if assigned_to is not None:
                wo.assigned_to = assigned_to
            if description is not None:
                wo.description = description
            work_orders = list(stored)
            work_orders[idx] = wo
            self._persist_work_orders(work_orders)
            self._work_orders = work_orders
        logger.info(
            "work_order_updated",
            connector="GenericCmmsConnector",
            operation="update_work_order",
            work_order_id=work_order_id,
            asset_id=wo.asset_id,
        )
        return wo

    def _persist_work_orders(self, work_orders: list[WorkOrder]) -> None:
        """Write ``work_orders`` to ``work_orders.json``, on the file thread.

        Local mode is the demo / offline data source: without write-back,
        ``create_work_order`` and ``update_work_order`` only mutate the
        in-memory list and changes vanish when the process exits — the
        "LIVE mode doesn't change the files" surprise.

        Persistence is skipped when an inbound ``schema_mapping`` /
        ``yaml_mapping`` is configured: the on-disk file is then in the
        external CMMS shape, and writing the domain shape (``model_dump``)
        back would not round-trip through :meth:`_apply_mapping` on the
        next load. Native-format local files (the quickstart case) write
        back faithfully.
        """
        if self._data_dir is None:
            return
        if not self._writes_back():
            # INFO (not DEBUG): a create/update in mapped-local mode logs
            # work_order_created at INFO, so the skip must be equally visible —
            # otherwise the write silently never reaches disk.
            logger.info(
                "local_persist_skipped_mapping",
                connector="GenericCmmsConnector",
                operation="_persist_work_orders",
                file="work_orders.json",
            )
            return
        path = self._data_dir / "work_orders.json"
        payload = [wo.model_dump(mode="json") for wo in work_orders]
        # Write to a temp sibling then atomically replace, so a crash mid-write
        # cannot truncate work_orders.json and break the next connect(). Clean up
        # the temp file if the write or replace fails (e.g. a Windows replace on
        # an open handle) so it doesn't linger and confuse the next write. The
        # fixed temp name is safe because writers hold the cross-writer lock.
        # Either step failing leaves work_orders.json as it was.
        tmp = path.with_name(path.name + ".tmp")
        try:
            tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
            tmp.replace(path)
        except Exception as exc:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            if isinstance(exc, OSError):
                raise _file_write_error(exc, path) from exc
            raise

    def _reload_work_orders(self) -> None:
        """Re-read ``work_orders.json`` into memory before a local write.

        Another process (a second connector, a hand edit) may have changed
        the file since :meth:`connect`. The write then applies to the file's
        current records, so :meth:`_persist_work_orders` does not overwrite
        them with a stale copy. Runs on the file thread.

        Only when the connector writes the file back (native format); a
        missing file keeps the in-memory list.

        Raises:
            ConnectorLockedError: If the file is open in another program that
                does not let it be read, or cannot be read for lack of
                permission (as for the write itself).
            ConnectorError: If the file cannot be read or parsed otherwise.
                The write is refused rather than replacing a file it could
                not read.
        """
        if self._data_dir is None or not self._writes_back():
            return
        path = self._data_dir / "work_orders.json"
        try:
            text = path.read_text(encoding="utf-8")
            raw = json.loads(text)
            if not isinstance(raw, list):
                raise TypeError("expected a JSON array of work orders")
            work_orders = self._parse_local_work_orders(raw)
        except FileNotFoundError:
            return
        except PermissionError as exc:
            raise _file_write_error(exc, path) from exc
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise ConnectorError(
                f"Cannot read work_orders.json before writing it ({type(exc).__name__}); "
                "refusing to overwrite it"
            ) from exc
        self._work_orders = work_orders

    def _parse_local_work_orders(self, raw: list[Any]) -> list[WorkOrder]:
        """Parse the records of a local ``work_orders.json``."""
        # Native (unmapped) files are the ones _persist_work_orders writes via
        # model_dump(mode="json"); model_validate is its lossless inverse, so
        # timestamps, spare_parts, requested_skills and metadata survive a
        # write→restart→reload cycle. Fall back to the tolerant parser for
        # hand-written files that omit or mistype fields.
        native = self._writes_back()
        work_orders: list[WorkOrder] = []
        for item in raw:
            if native:
                try:
                    work_orders.append(WorkOrder.model_validate(item))
                    continue
                except ValidationError as exc:
                    # Native-format file failed strict validation — a sign of
                    # corruption or a hand-edit. Log (don't swallow silently)
                    # then degrade to the tolerant parser below.
                    logger.debug(
                        "work_order_native_parse_fallback",
                        connector="GenericCmmsConnector",
                        operation="_load_local_data",
                        work_order_id=item.get("id", "?") if isinstance(item, dict) else "?",
                        error=str(exc),
                    )
            mapped = self._apply_mapping("work_orders", item)
            work_orders.append(_parse_work_order(mapped))
        return work_orders

    # ------------------------------------------------------------------
    # Internal: local data loading
    # ------------------------------------------------------------------

    def _load_local_data(self) -> None:
        """Load the local JSON files, on the file thread (see :meth:`connect`).

        Every collection is built anew and replaces the one loaded before, so
        a second ``connect()`` reloads the files instead of adding their
        records again. A file that fails to load leaves all of them as they
        were.
        """
        assert self._data_dir is not None
        data_dir = self._data_dir

        assets: dict[str, Asset] = {}
        assets_file = data_dir / "assets.json"
        if assets_file.exists():
            for item in json.loads(assets_file.read_text(encoding="utf-8")):
                asset = _parse_asset(self._apply_mapping("assets", item))
                assets[asset.id] = asset
            logger.debug("loaded_assets", connector="GenericCmmsConnector", count=len(assets))

        work_orders: list[WorkOrder] = []
        work_orders_file = data_dir / "work_orders.json"
        if work_orders_file.exists():
            text = work_orders_file.read_text(encoding="utf-8")
            work_orders = self._parse_local_work_orders(json.loads(text))
            logger.debug(
                "loaded_work_orders", connector="GenericCmmsConnector", count=len(work_orders)
            )

        spare_parts: list[SparePart] = []
        spare_parts_file = data_dir / "spare_parts.json"
        if spare_parts_file.exists():
            for item in json.loads(spare_parts_file.read_text(encoding="utf-8")):
                spare_parts.append(_parse_spare_part(self._apply_mapping("spare_parts", item)))
            logger.debug(
                "loaded_spare_parts", connector="GenericCmmsConnector", count=len(spare_parts)
            )

        maintenance_plans: list[MaintenancePlan] = []
        maintenance_plans_file = data_dir / "maintenance_plans.json"
        if maintenance_plans_file.exists():
            for item in json.loads(maintenance_plans_file.read_text(encoding="utf-8")):
                mapped = self._apply_mapping("maintenance_plans", item)
                maintenance_plans.append(_parse_maintenance_plan(mapped))
            logger.debug(
                "loaded_maintenance_plans",
                connector="GenericCmmsConnector",
                count=len(maintenance_plans),
            )

        failure_modes: list[FailureMode] = []
        failure_modes_file = data_dir / "failure_modes.json"
        # Re-snapshot at load so the declared capability and the loaded
        # catalog stay consistent for the lifetime of the connection.
        has_fm_source = failure_modes_file.exists()
        if has_fm_source:
            for item in json.loads(failure_modes_file.read_text(encoding="utf-8")):
                failure_modes.append(FailureMode(**item))
            logger.debug(
                "loaded_failure_modes", connector="GenericCmmsConnector", count=len(failure_modes)
            )

        self._assets = assets
        self._work_orders = work_orders
        self._spare_parts = spare_parts
        self._maintenance_plans = maintenance_plans
        self._failure_modes = failure_modes
        self._has_fm_source = has_fm_source

    def _apply_mapping(self, entity: str, data: dict[str, Any]) -> dict[str, Any]:
        """Apply schema mapping to a single raw item dict.

        Supports three mapping forms:

        1. **YAML mapper (v0.3+)**: ``yaml_mapping`` is set — uses the
           declarative YAML schema with typed coercers and JSONPath-lite.
        2. **Flat rename (legacy)**: ``{"asset_id": "id"}`` renames top-level
           keys. Any field not mentioned in the mapping is preserved with
           its original key.
        3. **JMESPath extraction**: ``{"_fields": {"id": "equipment.id"}}``
           produces a new dict with only the listed fields, each extracted
           via a JMESPath expression. Missing paths are silently dropped.
        """
        if self._yaml_mapping is not None:
            return self._apply_yaml_mapping(entity, data)

        mapping = self._schema_mapping.get(entity, {})
        if not mapping:
            return data
        if "_fields" in mapping:
            fields_map = mapping["_fields"]
            if not isinstance(fields_map, dict):
                return data
            result: dict[str, Any] = {}
            for target_key, path in fields_map.items():
                value = jmespath.search(str(path), data)
                if value is not None:
                    result[str(target_key)] = value
            return result
        # Legacy flat rename mode
        return {mapping.get(k, k): v for k, v in data.items()}

    _ENTITY_KEY_MAP: ClassVar[dict[str, str]] = {
        "assets": "asset",
        "work_orders": "work_order",
        "spare_parts": "spare_part",
        "maintenance_plans": "maintenance_plan",
    }

    def _apply_yaml_mapping(self, entity: str, data: dict[str, Any]) -> dict[str, Any]:
        """Apply the YAML mapper to a single raw dict."""
        assert self._yaml_mapping is not None
        key = self._ENTITY_KEY_MAP.get(entity, entity)
        entity_mapping = self._yaml_mapping.mapping.get(key)
        if entity_mapping is None:
            return data
        return _yaml_map_row(entity_mapping, data)

    def _yaml_reverse_map(self, entity: str, domain_data: dict[str, Any]) -> dict[str, Any]:
        """Reverse-map domain fields to external API fields for writes."""
        assert self._yaml_mapping is not None
        key = self._ENTITY_KEY_MAP.get(entity, entity)
        entity_mapping = self._yaml_mapping.mapping.get(key)
        if entity_mapping is None or entity_mapping.reverse_fields is None:
            return domain_data
        return _yaml_reverse_row(entity_mapping, domain_data)

    # ------------------------------------------------------------------
    # Internal: REST API
    # ------------------------------------------------------------------

    def _rest_headers(self) -> dict[str, str]:
        """Return the Authorization headers used for every REST call."""
        if self._auth is None:
            return {}
        return self._auth.apply({})

    def _rest_url(self, *parts: str) -> str:
        """Join the base URL and path parts, stripping trailing slashes."""
        return "/".join([self.url.rstrip("/"), *parts])

    @staticmethod
    def _split_endpoint_path(path: str, operation: str) -> tuple[str, dict[str, str]]:
        """Split a configured endpoint path into its path and query params.

        httpx replaces a URL's query string whenever ``params`` are passed,
        and every pagination strategy passes them, so a query configured on
        the path (``work_orders?status=closed``) is lifted into params that
        the call's own filters then extend.

        Raises:
            ConnectorConfigError: If the query gives a parameter more than
                once: the params are a dict, so all but one value would be
                dropped without a word.
        """
        base, _, query = path.partition("?")
        pairs = parse_qsl(query, keep_blank_values=True)
        params = dict(pairs)
        if len(params) < len(pairs):
            raise ConnectorConfigError(
                f"The '{operation}' endpoint path gives a query parameter more than once, "
                "which cannot be sent; give each parameter once."
            )
        return base, params

    async def _verify_rest_connection(self) -> None:
        """Verify that the REST API is reachable via a health check."""
        if self._auth is None:
            raise ConnectorAuthError("API key or auth strategy is required for REST mode")
        httpx = _require_httpx()
        with rest_errors("CMMS", "health check"):
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    self._rest_url("health"),
                    headers=self._rest_headers(),
                )
                resp.raise_for_status()
        # raise_for_status() lets any 2xx through; the contract asks for 200.
        if resp.status_code != 200:
            raise ConnectorError(f"CMMS health check failed: HTTP {resp.status_code}")
        logger.info(
            "rest_connection_verified",
            connector="GenericCmmsConnector",
            url=self.url,
        )

    async def _rest_read_assets(self, *, asset_id: str | None = None) -> list[Asset]:
        """Fetch assets from the REST API.

        When ``asset_id`` is provided, GETs ``/assets/{id}`` and expects a
        single-object response (pagination bypassed); a 404 means no such
        asset and yields ``[]``, as ``_rest_get_work_order`` maps 404 to
        ``None``. An empty ``asset_id`` is refused there, not read as "all
        assets". Otherwise GETs ``/assets`` and iterates via the configured
        pagination strategy.
        """
        httpx = _require_httpx()
        headers = self._rest_headers()
        if asset_id is not None:
            url = self._rest_url("assets", path_segment(asset_id))
            with rest_errors("CMMS", "get asset"):
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.get(url, headers=headers)
                    if resp.status_code == 404:
                        return []
                    resp.raise_for_status()
                    body = resp.json()
            return [_parse_asset(self._apply_mapping("assets", body))]

        raw_items = await self._rest_read_pages("read assets", self._rest_url("assets"), {})
        return [_parse_asset(self._apply_mapping("assets", raw)) for raw in raw_items]

    async def _rest_read_pages(
        self, operation: str, url: str, params: dict[str, str]
    ) -> list[dict[str, Any]]:
        """GET every page of a list endpoint, mapping a failure to a connector error.

        Returns the raw records, unmapped: they are mapped and parsed after the
        call, so an error there (a plugin coercer's included) is not reported
        as a failed call (see :func:`rest_errors`).

        Raises:
            ConnectorSchemaError: If a page answered with a success status
                holds no list of records where the pagination expects one, or
                a record that is not an object: such a page must not read as
                an empty one (see :class:`MalformedPageError`).
        """
        httpx = _require_httpx()
        headers = self._rest_headers()
        raw_items: list[dict[str, Any]] = []
        try:
            with rest_errors("CMMS", operation):
                async with httpx.AsyncClient(timeout=30.0) as client:
                    async for raw in self._pagination.iterate(client, url, headers, params=params):
                        raw_items.append(raw)
        except MalformedPageError as exc:
            raise ConnectorSchemaError(f"CMMS {operation} failed: {exc}") from exc
        return raw_items

    async def _rest_read_work_orders(
        self,
        *,
        asset_id: str = "",
        status: str = "",
    ) -> list[WorkOrder]:
        """Fetch work orders from the REST API.

        Query params ``asset_id`` and ``status`` are forwarded to the server
        when set. Iteration uses the configured pagination strategy.
        """
        params: dict[str, str] = {}
        if asset_id:
            params["asset_id"] = asset_id
        if status:
            params["status"] = status

        raw_items = await self._rest_read_pages(
            "read work orders", self._rest_url("work_orders"), params
        )
        return [_parse_work_order(self._apply_mapping("work_orders", raw)) for raw in raw_items]

    async def _rest_create_work_order(self, work_order: WorkOrder) -> WorkOrder:
        """Submit a new work order to the REST API.

        A failure says whether the CMMS may have created the work order (see
        :func:`~shuangan.connectors.cmms._http_errors.rest_errors`), including
        one to map the response of a create the CMMS answered with a success
        status (see :meth:`_map_write_response`).
        """
        httpx = _require_httpx()
        headers = {**self._rest_headers(), "Content-Type": "application/json"}
        payload = work_order.model_dump(mode="json")
        if self._yaml_mapping is not None:
            payload = self._yaml_reverse_map("work_order", payload)
        with rest_errors("CMMS", "create work order", write=True):
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    self._rest_url("work_orders"),
                    headers=headers,
                    json=payload,
                )
                resp.raise_for_status()
                body = resp.json()
        return self._map_write_response("create work order", work_order.id, body)

    def _map_write_response(self, operation: str, work_order_id: str, body: Any) -> WorkOrder:
        """Map the decoded response of a write the CMMS answered with a success status.

        A failure here (a status or type the domain does not know, a record
        the mapping cannot read) is not the CMMS's: the write may well have
        been applied, so it is reported as a write whose outcome is unknown,
        never as a failed write a caller might send again. The mapping error
        stays chained as ``__cause__`` and its type is logged.
        """
        try:
            return _parse_work_order(self._apply_mapping("work_orders", body))
        except Exception as exc:
            logger.warning(
                "work_order_write_response_not_mapped",
                connector="GenericCmmsConnector",
                operation=operation.replace(" ", "_"),
                work_order_id=work_order_id,
                error_type=type(exc).__name__,
            )
            raise write_outcome_unknown(
                "CMMS",
                operation,
                "was answered with a success status, but the response could not be mapped "
                "to a work order",
            ) from exc

    async def _rest_get_work_order(self, work_order_id: str) -> WorkOrder | None:
        """Fetch a single work order from the REST API."""
        config = self._require_endpoint("get_work_order")
        httpx = _require_httpx()
        path = config["path"].replace("{id}", path_segment(work_order_id))
        headers = self._rest_headers()
        with rest_errors("CMMS", "get work order"):
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(self._rest_url(path), headers=headers)
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                body = resp.json()
        return _parse_work_order(self._apply_mapping("work_orders", body))

    async def _rest_update_work_order(
        self,
        work_order_id: str,
        *,
        status: WorkOrderStatus | None = None,
        assigned_to: str | None = None,
        description: str | None = None,
    ) -> WorkOrder:
        """Update a work order via the REST API and re-fetch.

        A failure says whether the CMMS may have applied the update (see
        :func:`~shuangan.connectors.cmms._http_errors.rest_errors`). Once the
        CMMS has answered with a success status, a failure to read the work
        order back (or to decode or map the response that replaces that read)
        is reported as an update whose outcome is unknown, never as a failed
        update a caller might repeat.
        """
        config = self._require_endpoint("update_work_order")
        httpx = _require_httpx()
        path = config["path"].replace("{id}", path_segment(work_order_id))
        method = config.get("method", "PATCH")
        field_map: dict[str, str] = config.get("field_map", {})

        payload: dict[str, Any] = {}
        if status is not None:
            payload["status"] = status.value
        if assigned_to is not None:
            payload["assigned_to"] = assigned_to
        if description is not None:
            payload["description"] = description

        # Apply field mapping to payload keys
        if field_map:
            payload = {field_map.get(k, k): v for k, v in payload.items()}

        headers = {**self._rest_headers(), "Content-Type": "application/json"}
        with rest_errors("CMMS", "update work order", write=True):
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.request(
                    method, self._rest_url(path), headers=headers, json=payload
                )
                resp.raise_for_status()

        logger.info(
            "work_order_updated",
            connector="GenericCmmsConnector",
            operation="update_work_order",
            work_order_id=work_order_id,
        )
        # Re-fetch if get_work_order is configured; otherwise parse the
        # PATCH response directly so update works without a separate GET
        # endpoint.
        if "get_work_order" in self._endpoints:
            try:
                updated = await self.get_work_order(work_order_id)
                if updated is None:
                    raise ConnectorError("the work order was not found")
            except Exception as exc:
                # Any failure here (HTTP or transport, a body the mapping
                # cannot parse, a 404) follows a success status for the update.
                logger.warning(
                    "work_order_update_not_read_back",
                    connector="GenericCmmsConnector",
                    operation="update_work_order",
                    work_order_id=work_order_id,
                    error_type=type(exc).__name__,
                )
                raise write_outcome_unknown(
                    "CMMS",
                    "update work order",
                    "was answered with a success status, but reading the work order back failed",
                ) from exc
            return updated
        if resp.content:
            with rest_errors("CMMS", "update work order", write=True):
                body = resp.json()
            return self._map_write_response("update work order", work_order_id, body)
        # No response body and no get endpoint — return a minimal WO
        return WorkOrder(
            id=work_order_id,
            type=WorkOrderType.CORRECTIVE,
            asset_id="",
            status=status or WorkOrderStatus.CREATED,
        )

    async def _rest_read_maintenance_plans(self) -> list[MaintenancePlan]:
        """Fetch maintenance plans from the REST API."""
        config = self._require_endpoint("read_maintenance_plans")
        path, params = self._split_endpoint_path(config["path"], "read_maintenance_plans")
        raw_items = await self._rest_read_pages(
            "read maintenance plans", self._rest_url(path), params
        )
        return [
            _parse_maintenance_plan(self._apply_mapping("maintenance_plans", raw))
            for raw in raw_items
        ]

    async def _rest_read_spare_parts(self, *, asset_id: str, sku: str) -> list[SparePart]:
        """Fetch spare parts from the configured ``read_spare_parts`` endpoint.

        ``asset_id`` and ``sku`` are sent as query params for the CMMS to
        filter on, then checked again on the records it returns: a CMMS that
        ignores unknown params returns its whole catalog, which must not reach
        the caller as one asset's parts. A part whose SKU differs is dropped.
        A part listing no compatible assets is kept, since the CMMS may filter
        on a relation it does not return. That keeps an uncertainty: the
        absence of contradictory metadata is not proof of compatibility, so a
        CMMS that ignores ``asset_id`` and lists no compatibility answers with
        its whole catalog as the asset's parts. A part whose ``compatible_assets``
        list excludes the asset shows that the CMMS did not filter by asset:
        it is dropped, and the read is refused if no part lists the asset or
        some list no compatible assets, since those cannot be attributed.
        Iteration uses the configured pagination strategy.

        Raises:
            ConnectorError: If the endpoint is not configured, the call fails,
                or the CMMS answers with parts listed for other assets and
                none listed for the asset, or with parts listed for other
                assets and parts that list none.
        """
        config = self._require_endpoint("read_spare_parts")
        path, params = self._split_endpoint_path(config["path"], "read_spare_parts")
        if asset_id:
            params["asset_id"] = asset_id
        if sku:
            params["sku"] = sku
        raw_items = await self._rest_read_pages("read spare parts", self._rest_url(path), params)
        served = [_parse_spare_part(self._apply_mapping("spare_parts", raw)) for raw in raw_items]
        parts = [sp for sp in served if not sku or sp.sku == sku]
        unlisted = [sp for sp in parts if not sp.compatible_assets]
        listed = [sp for sp in parts if asset_id in sp.compatible_assets] if asset_id else parts
        other_assets = len(parts) - len(unlisted) - len(listed) if asset_id else 0
        if len(parts) < len(served) or other_assets:
            logger.warning(
                "spare_parts_contradicting_filters_dropped",
                connector="GenericCmmsConnector",
                operation="read_spare_parts",
                asset_id=asset_id,
                dropped=len(served) - len(parts) + other_assets,
                unattributed=len(unlisted) if other_assets else 0,
            )
        if not other_assets:
            return parts
        if unlisted or not listed:
            raise ConnectorError(
                "CMMS read spare parts: the CMMS answered with parts listed for other assets, "
                "so the asset's parts could not be verified. Check that the 'read_spare_parts' "
                "endpoint filters by asset."
            )
        return listed

    async def _rest_read_maintenance_history(self, asset_id: str) -> list[WorkOrder]:
        """Fetch an asset's history from the configured ``read_maintenance_history`` endpoint.

        The asset ID goes through
        :func:`~shuangan.connectors.cmms.paths.path_segment`, so it can neither
        address another resource nor, empty, read as "no filter".
        ``{asset_id}`` may sit in the path or its query string; without it the
        ID is sent as the ``asset_id`` query param. Records are read through
        the work-order mapping and returned as served, without status
        filtering, so point the endpoint at the CMMS's history view.
        Iteration uses the configured pagination strategy.

        A record whose asset ID differs from the requested one is dropped. A
        record without an asset ID is kept: an endpoint scoped to the asset
        commonly omits it. When the CMMS answers with records of other
        assets, it did not filter by asset, so records without an asset ID
        cannot be attributed and an answer with no record of the asset cannot
        stand for an empty history: both are refused. So is an answer in
        which no record names its asset when the asset ID was sent in the
        query string, which a CMMS may ignore, rather than in the path.

        Raises:
            ConnectorError: If the endpoint is not configured, the asset ID is
                ``.`` or ``..``, the call fails, or the answer cannot be
                attributed to the asset (see above).
            ConnectorConfigError: If the endpoint path gives a query
                parameter more than once.
        """
        config = self._require_endpoint("read_maintenance_history")
        segment = path_segment(asset_id)
        template: str = config["path"]
        # A CMMS must route a request by its path, but may ignore a query param.
        path_scoped = "{asset_id}" in template.partition("?")[0]
        if "{asset_id}" in template:
            # Splitting after the substitution decodes the ID again inside the
            # query string, where httpx re-encodes it as a param value.
            path, params = self._split_endpoint_path(
                template.replace("{asset_id}", segment), "read_maintenance_history"
            )
        else:
            path, params = self._split_endpoint_path(template, "read_maintenance_history")
            params["asset_id"] = asset_id
        raw_items = await self._rest_read_pages(
            "read maintenance history", self._rest_url(path), params
        )
        records = [self._apply_mapping("work_orders", raw) for raw in raw_items]
        kept: list[dict[str, Any]] = []
        unattributed = other_assets = 0
        for record in records:
            record_asset = record.get("asset_id")
            if record_asset is None or not str(record_asset).strip():
                unattributed += 1
                kept.append(record)
            elif str(record_asset) == asset_id:
                kept.append(record)
            else:
                other_assets += 1
        if other_assets:
            logger.warning(
                "maintenance_history_other_assets_dropped",
                connector="GenericCmmsConnector",
                operation="read_maintenance_history",
                asset_id=asset_id,
                dropped=other_assets,
                unattributed=unattributed,
            )
            if unattributed or not kept:
                raise ConnectorError(
                    "CMMS read maintenance history: the CMMS answered with records of other "
                    "assets, so the asset's history could not be verified. Check that the "
                    "'read_maintenance_history' endpoint filters by asset."
                )
        elif kept and unattributed == len(kept) and not path_scoped:
            logger.warning(
                "maintenance_history_unattributed",
                connector="GenericCmmsConnector",
                operation="read_maintenance_history",
                asset_id=asset_id,
                unattributed=unattributed,
            )
            raise ConnectorError(
                "CMMS read maintenance history: no record names its asset, and the asset ID "
                "was sent as a query parameter, which the CMMS may have ignored, so the "
                "asset's history could not be verified. Map the records' asset ID, or put "
                "{asset_id} in the endpoint path."
            )
        return [_parse_work_order(record) for record in kept]

    # ------------------------------------------------------------------
    # Endpoint configuration helpers
    # ------------------------------------------------------------------

    def _require_endpoint(self, operation: str) -> dict[str, Any]:
        """Return the endpoint config for an operation or raise.

        Raises:
            ConnectorError: With an actionable message when the endpoint
                is not configured.
        """
        config = self._endpoints.get(operation)
        if config is None:
            logger.warning(
                "endpoint_not_configured",
                connector="GenericCmmsConnector",
                operation=operation,
            )
            raise ConnectorError(
                f"{operation} is not configured for this CMMS. "
                f"Add '{operation}' under the 'endpoints' parameter."
            )
        return config

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _ensure_connected(self) -> None:
        if not self._connected:
            raise ConnectorError("Not connected — call connect() first")


# ---------------------------------------------------------------------------
# Parsing helpers — convert raw dicts to domain entities
# ---------------------------------------------------------------------------


def _parse_asset(data: dict[str, Any]) -> Asset:
    """Parse a dict into an Asset, tolerating missing fields."""
    # ``data.get(key) is not None`` so an explicit ``null`` is treated like a
    # missing field rather than passed to an enum constructor — mirrors
    # _parse_work_order and keeps assets safe if they are ever persisted.
    return Asset(
        id=str(data.get("id", "")),
        name=str(data.get("name", "")),
        type=AssetType(data["type"])
        if data.get("type") is not None
        else AssetType.ROTATING_EQUIPMENT,
        location=str(data.get("location", "")),
        manufacturer=str(data.get("manufacturer", "")),
        model=str(data.get("model", "")),
        serial_number=str(data.get("serial_number", "")),
        criticality=(
            Criticality(data["criticality"])
            if data.get("criticality") is not None
            else Criticality.C
        ),
        parent=data.get("parent"),
        children=data.get("children", []),
        failure_modes=data.get("failure_modes", []),
        metadata=data.get("metadata", {}),
        equipment_class_code=data.get("equipment_class_code"),
    )


def _parse_work_order(data: dict[str, Any]) -> WorkOrder:
    """Parse a dict into a WorkOrder."""
    # ``data.get(key) is not None`` (not ``key in data``) so an explicit
    # ``null`` — which ``model_dump`` writes for every optional field during
    # local-mode persistence — is treated like a missing field instead of being
    # passed to an enum constructor (``FailureImpact(None)`` would raise).
    # ``is not None`` (not bare truthiness) so a valid falsy value would still
    # be honoured; enum string values are never falsy, but this states intent.
    return WorkOrder(
        id=str(data.get("id", "")),
        type=WorkOrderType(data["type"])
        if data.get("type") is not None
        else WorkOrderType.CORRECTIVE,
        priority=Priority(data["priority"])
        if data.get("priority") is not None
        else Priority.MEDIUM,
        # status / assigned_to are read so lifecycle changes round-trip through
        # local-mode persistence (write-back of work_orders.json). Absent in
        # legacy files, defaulting to CREATED — the pre-existing behaviour.
        status=(
            WorkOrderStatus(data["status"])
            if data.get("status") is not None
            else WorkOrderStatus.CREATED
        ),
        # A null asset ID reads as missing, not as the asset 'None'.
        asset_id=str(data["asset_id"]) if data.get("asset_id") is not None else "",
        description=str(data.get("description", "")),
        failure_mode=data.get("failure_mode"),
        assigned_to=data.get("assigned_to"),
        failure_impact=(
            FailureImpact(data["failure_impact"])
            if data.get("failure_impact") is not None
            else None
        ),
        failure_cause=data.get("failure_cause"),
    )


def _parse_spare_part(data: dict[str, Any]) -> SparePart:
    """Parse a dict into a SparePart, tolerating missing and null fields."""
    # ``or`` defaults so an explicit ``null``, common in REST payloads, is
    # treated like a missing field: ``int(None)`` would raise, and ``str(None)``
    # would mint the SKU 'None' where a null SKU must instead fail SparePart's
    # empty-SKU validation.
    return SparePart(
        sku=str(data.get("sku") or ""),
        name=str(data.get("name") or ""),
        manufacturer=str(data.get("manufacturer") or ""),
        # Asset IDs are matched as text; a CMMS may list numeric ones.
        compatible_assets=_text_items(data.get("compatible_assets")),
        stock_quantity=int(data.get("stock_quantity") or 0),
        reorder_point=int(data.get("reorder_point") or 0),
        lead_time_days=int(data.get("lead_time_days") or 0),
        unit_cost=float(data.get("unit_cost") or 0.0),
        warehouse_location=str(data.get("warehouse_location") or ""),
    )


def _text_items(value: Any) -> Any:
    """Return a list's whole-number and text items as text; anything else as is.

    ``None`` reads as an empty list. A value that is not a list, or a list
    with an item of another type, is returned unchanged for the domain model
    to validate (and refuse).
    """
    if value is None:
        return []
    if isinstance(value, list) and all(
        isinstance(item, str) or (isinstance(item, int) and not isinstance(item, bool))
        for item in value
    ):
        return [str(item) for item in value]
    return value


def _parse_maintenance_plan(data: dict[str, Any]) -> MaintenancePlan:
    """Parse a dict into a MaintenancePlan, tolerating missing fields."""
    interval_data = data.get("interval", {})
    if isinstance(interval_data, dict):
        interval = Interval(
            days=int(interval_data.get("days", 0)),
            weeks=int(interval_data.get("weeks", 0)),
            months=int(interval_data.get("months", 0)),
            hours=int(interval_data.get("hours", 0)),
        )
    else:
        interval = Interval(days=int(interval_data) if interval_data else 0)
    return MaintenancePlan(
        id=str(data.get("id", "")),
        asset_id=str(data.get("asset_id", "")),
        name=str(data.get("name", "")),
        interval=interval,
        tasks=data.get("tasks", []),
        active=data.get("active", True),
    )


# ---------------------------------------------------------------------------
# YAML mapper engine — declarative dict → entity mapping
# ---------------------------------------------------------------------------


def _yaml_map_row(
    entity_mapping: Any,
    raw: dict[str, Any],
) -> dict[str, Any]:
    """Map a raw API dict to a domain-field dict using a YAML EntityMapping."""
    from shuangan.connectors.cmms.generic_schema import FieldSpec

    result: dict[str, Any] = {}
    for field_name, spec in entity_mapping.fields.items():
        if isinstance(spec, dict):
            # Nested metadata group
            nested: dict[str, Any] = {}
            for sub_key, sub_spec in spec.items():
                if isinstance(sub_spec, FieldSpec):
                    val = _yaml_coerce_field(sub_spec, raw)
                    if val is not None:
                        nested[sub_key] = val
            result[field_name] = nested
        elif isinstance(spec, FieldSpec):
            val = _yaml_coerce_field(spec, raw)
            if val is None and spec.required:
                return {}  # skip this row
            result[field_name] = val
    return result


def _yaml_coerce_field(spec: Any, raw: dict[str, Any]) -> Any:
    """Resolve and coerce a single field from a raw dict."""
    value = resolve_path(raw, spec.source)
    if value is None:
        return spec.default

    if spec.coerce:
        coercer = _YAML_COERCERS.get(spec.coerce)
        if coercer is not None:
            kwargs: dict[str, Any] = {}
            if spec.enum_map:
                kwargs["enum_map"] = spec.enum_map
            if spec.default is not None:
                kwargs["default"] = spec.default
            if spec.pattern:
                kwargs["pattern"] = spec.pattern
            value = coercer(value, **kwargs)
        elif spec.coerce == "enum_map" and spec.enum_map:
            from shuangan.connectors.cmms.generic_coercers import coerce_enum_map

            value = coerce_enum_map(value, enum_map=spec.enum_map, default=spec.default)

    return value


def _yaml_reverse_row(entity_mapping: Any, domain_data: dict[str, Any]) -> dict[str, Any]:
    """Reverse-map domain fields to external API fields for a write payload."""
    from shuangan.connectors.cmms.generic_schema import ReverseFieldSpec

    result: dict[str, Any] = {}
    assert entity_mapping.reverse_fields is not None
    for domain_field, spec in entity_mapping.reverse_fields.items():
        value = domain_data.get(domain_field)
        if isinstance(spec, str):
            result[spec] = value
        elif isinstance(spec, ReverseFieldSpec):
            if spec.reverse_enum_map and value is not None:
                str_val = str(value)
                value = spec.reverse_enum_map.get(str_val, value)
            result[spec.target] = value
    return result
