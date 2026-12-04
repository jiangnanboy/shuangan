"""Tests for GenericSqlConnector — mocked pyodbc, no real database."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import date
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from structlog.testing import capture_logs

from shuangan.connectors.base import ConnectorStatus
from shuangan.connectors.sql.generic import (
    GenericSqlConnector,
    _coerce_value,
    _dict_to_asset,
    _dict_to_work_order,
    _is_transient,
    _row_to_dict,
)
from shuangan.connectors.sql.schema import (
    FieldMapping,
    SqlConnectorConfig,
    TableMapping,
)
from shuangan.domain.asset import AssetType, Criticality
from shuangan.domain.work_order import WorkOrder, WorkOrderType
from shuangan.exceptions import (
    ConnectorConfigError,
    ConnectorError,
    ConnectorSchemaError,
    ConnectorTimeoutError,
    ConnectorTransientError,
)

# ------------------------------------------------------------------
# Helper: build a config with mocked connection
# ------------------------------------------------------------------


def _basic_config(
    *,
    capabilities: str = "read_only",
    with_insert: bool = False,
    **settings: Any,
) -> SqlConnectorConfig:
    fields = {
        "id": FieldMapping(column="ASSET_ID"),
        "name": FieldMapping(column="ASSET_NAME"),
        "type": FieldMapping(
            column="ASSET_CAT",
            enum_map={"POM": "rotating_equipment", "VAL": "instrument"},
        ),
        "criticality": FieldMapping(
            column="CRIT",
            enum_map={"A": "A", "B": "B", "C": "C"},
        ),
    }
    wo_fields: dict[str, FieldMapping] = {
        "id": FieldMapping(column="WO_ID"),
        "asset_id": FieldMapping(column="ASSET_ID"),
        "description": FieldMapping(column="WO_DESC"),
    }
    tables: dict[str, TableMapping] = {
        "assets": TableMapping(
            query="SELECT * FROM ASSETS",
            entity="Asset",
            fields=fields,
        ),
        "work_orders": TableMapping(
            query="SELECT * FROM WORK_ORDERS",
            entity="WorkOrder",
            fields=wo_fields,
            insert_table="WORK_ORDERS" if with_insert else None,
            insert_columns={"id": "WO_ID", "asset_id": "ASSET_ID", "description": "WO_DESC"}
            if with_insert
            else None,
        ),
    }
    return SqlConnectorConfig(
        dsn="Driver={ODBC Driver 18};Server=localhost;",
        capabilities=capabilities,
        tables=tables,
        **settings,
    )


_ASSET_COLS = [("ASSET_ID",), ("ASSET_NAME",), ("ASSET_CAT",), ("CRIT",)]
_WO_COLS = [("WO_ID",), ("ASSET_ID",), ("WO_DESC",)]
_ALL_COLS = _ASSET_COLS + _WO_COLS


def _make_smart_cursor(
    *,
    read_rows: list[tuple[Any, ...]] | None = None,
) -> MagicMock:
    """Return a cursor mock that sets description based on the executed query."""
    cursor = MagicMock()
    cursor.fetchone.return_value = (1,)
    cursor.fetchall.return_value = read_rows or []

    def _execute(query: str, params: Any = None) -> None:
        q = query.upper()
        if "ASSETS" in q:
            cursor.description = _ASSET_COLS
        elif "WORK_ORDERS" in q:
            cursor.description = _WO_COLS
        else:
            cursor.description = _ALL_COLS

        if read_rows and "WHERE 1=0" not in q:
            cursor.fetchall.return_value = read_rows
        else:
            cursor.fetchall.return_value = []

    cursor.execute = MagicMock(side_effect=_execute)
    cursor.description = _ALL_COLS
    return cursor


def _make_conn(cursor: MagicMock) -> MagicMock:
    conn = MagicMock()
    conn.cursor.return_value = cursor
    return conn


class _FakeOdbcError(Exception):
    """Stand-in for a pyodbc error: the SQLSTATE comes first, then the message."""


class _FakeJavaSqlError(Exception):
    """Stand-in for a java.sql.SQLException reached through JPype.

    ``str()`` gives its ``toString()``: the class name, then the message.
    """

    def __init__(self, text: str, sqlstate: str | None) -> None:
        super().__init__(text)
        self._sqlstate = sqlstate

    def getSQLState(self) -> str | None:  # noqa: N802 - the Java method
        return self._sqlstate


class _FakeJdbcError(Exception):
    """Stand-in for jaydebeapi.DatabaseError, which wraps the Java exception."""

    def __init__(self, text: str, sqlstate: str | None) -> None:
        super().__init__(_FakeJavaSqlError(text, sqlstate))


# What pyodbc raises when the driver stops a statement at its query timeout.
_SQLSERVER_TIMEOUT = (
    "HYT00",
    "[HYT00] [Microsoft][ODBC Driver 18 for SQL Server]Query timeout expired (0) (SQLExecDirectW)",
)


def _make_stuck_conn(
    started: threading.Event, release: threading.Event, *, stuck_on: str
) -> MagicMock:
    """A connection whose ``stuck_on`` statement blocks until ``release`` is set.

    It stands for a statement waiting on a lock in a driver that does not stop
    it at the query timeout.
    """
    cursor = _make_smart_cursor(read_rows=[("WO-1", "P-001", "Seal")])
    answer = cursor.execute.side_effect

    def _execute(query: str, params: Any = None) -> None:
        if query.upper().startswith(stuck_on) and "WHERE 1=0" not in query.upper():
            started.set()
            release.wait(timeout=10)
        answer(query, params)

    cursor.execute = MagicMock(side_effect=_execute)
    return _make_conn(cursor)


# ------------------------------------------------------------------
# Pure function tests
# ------------------------------------------------------------------


class TestCoerceValue:
    def test_none_returns_default(self) -> None:
        m = FieldMapping(column="X", default="fallback")
        assert _coerce_value(None, m) == "fallback"

    def test_named_coercer(self) -> None:
        m = FieldMapping(column="X", coerce="db2_date")
        result = _coerce_value("1240416", m)
        assert result == date(2024, 4, 16)

    def test_enum_map(self) -> None:
        m = FieldMapping(column="X", enum_map={"POM": "rotating_equipment"})
        assert _coerce_value("POM", m) == "rotating_equipment"

    def test_coerce_then_enum(self) -> None:
        m = FieldMapping(column="X", coerce="strip", enum_map={"POM": "rotating_equipment"})
        assert _coerce_value("  POM  ", m) == "rotating_equipment"

    def test_unknown_coercer_raises(self) -> None:
        m = FieldMapping(column="X", coerce="nonexistent")
        with pytest.raises(ConnectorConfigError, match="Unknown coercer"):
            _coerce_value("val", m)


class TestRowToDict:
    def test_basic(self) -> None:
        mapping = TableMapping(
            query="SELECT 1",
            entity="Asset",
            fields={
                "id": FieldMapping(column="COD"),
                "name": FieldMapping(column="NOM"),
            },
        )
        row = ("P-001", "Pompa 1")
        columns = ["COD", "NOM"]
        result = _row_to_dict(row, columns, mapping)
        assert result == {"id": "P-001", "name": "Pompa 1"}


class TestDictToAsset:
    def test_basic(self) -> None:
        d = {"id": "P-001", "name": "Pompa", "type": "rotating_equipment", "criticality": "A"}
        asset = _dict_to_asset(d)
        assert asset.id == "P-001"
        assert asset.type == AssetType.ROTATING_EQUIPMENT
        assert asset.criticality == Criticality.A

    def test_defaults(self) -> None:
        d = {"id": "X", "name": "Y"}
        asset = _dict_to_asset(d)
        assert asset.type == AssetType.ROTATING_EQUIPMENT
        assert asset.criticality == Criticality.C


class TestDictToWorkOrder:
    def test_basic(self) -> None:
        d = {"id": "WO-001", "asset_id": "P-001", "description": "Fix pump"}
        wo = _dict_to_work_order(d)
        assert wo.id == "WO-001"
        assert wo.asset_id == "P-001"


class TestIsTransient:
    def test_deadlock_1205(self) -> None:
        assert _is_transient(Exception("Error 1205: deadlock victim"))

    def test_db2_timeout(self) -> None:
        assert _is_transient(Exception("SQLCODE=-911"))

    def test_non_transient(self) -> None:
        assert not _is_transient(Exception("Syntax error in SQL"))


class TestIsTimeout:
    """A statement stopped by its timeout, in the forms the drivers report it."""

    @pytest.mark.parametrize(
        "exc",
        [
            # pyodbc: (SQLSTATE, message)
            _FakeOdbcError(*_SQLSERVER_TIMEOUT),
            _FakeOdbcError(
                "HYT01",
                "[HYT01] [Microsoft][ODBC Driver 18 for SQL Server]Connection timeout expired "
                "(0) (SQLEndTran)",
            ),
            _FakeOdbcError(  # Db2 LUW CLI
                "HY008",
                "[HY008] [IBM][CLI Driver][DB2/NT64] SQL0952N  Processing was cancelled due to "
                "an interrupt.  SQLSTATE=57014\r\n (-952) (SQLExecDirectW)",
            ),
            _FakeOdbcError(  # IBM i Access: refused on the optimizer's estimate
                "HY000",
                "[HY000] [IBM][System i Access ODBC Driver][DB2 for i5/OS]SQL0666 - SQL query "
                "exceeds specified time limit or storage limit. (-666) (SQLExecDirectW)",
            ),
            _FakeOdbcError(  # PostgreSQL statement_timeout
                "57014",
                "[57014] ERROR: canceling statement due to statement timeout;\n"
                "Error while executing the query (1) (SQLExecDirectW)",
            ),
            # jaydebeapi: the Java exception, with its SQLSTATE
            _FakeJdbcError(  # mssql-jdbc 7.0+
                "java.sql.SQLTimeoutException: The query has timed out.", "HY008"
            ),
            _FakeJdbcError(  # pgjdbc: no timeout in the text, only the SQLSTATE
                "org.postgresql.util.PSQLException: ERROR: canceling statement due to user "
                "request",
                "57014",
            ),
            _FakeJdbcError(  # Db2 JCC
                "com.ibm.db2.jcc.am.SqlTimeoutException: DB2 SQL Error: SQLCODE=-952, "
                "SQLSTATE=57014, SQLERRMC=null, DRIVER=4.33.31",
                "57014",
            ),
            _FakeJdbcError(  # jt400, query timeout mechanism=cancel
                "java.sql.SQLTimeoutException: [SQL0952] Processing of the SQL statement ended.",
                "57014",
            ),
            _FakeJdbcError(  # jt400, default mechanism: refused on the estimate
                "java.sql.SQLException: [SQL0666] SQL query exceeds specified time limit or "
                "storage limit.",
                "57005",
            ),
            _FakeJdbcError(  # MySQL Connector/J 8+: no SQLSTATE
                "com.mysql.cj.jdbc.exceptions.MySQLTimeoutException: Statement cancelled due "
                "to timeout or client request",
                None,
            ),
        ],
    )
    def test_timeouts(self, exc: Exception) -> None:
        from shuangan.connectors.sql.generic import _is_timeout

        assert _is_timeout(exc)

    @pytest.mark.parametrize(
        "exc",
        [
            Exception("Error 1205: deadlock victim"),
            _FakeOdbcError(
                "40001",
                "[40001] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]Transaction "
                "(Process ID 52) was deadlocked on lock resources with another process and has "
                "been chosen as the deadlock victim. Rerun the transaction. (1205) "
                "(SQLExecDirectW)",
            ),
            _FakeOdbcError("42S02", "[42S02] Invalid object name 'WO'. (208) (SQLExecDirectW)"),
            _FakeOdbcError(  # a timeout SQLSTATE quoted in the data is not one
                "22001",
                "[22001] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]String or binary "
                "data would be truncated in table 'MAINT.dbo.WORK_ORDERS', column 'WO_DESC'. "
                "Truncated value: 'Pump 57014 seal'. (2628) (SQLExecDirectW)",
            ),
            _FakeJdbcError(
                "org.postgresql.util.PSQLException: ERROR: duplicate key value violates unique "
                'constraint "work_orders_pkey"',
                "23505",
            ),
        ],
    )
    def test_other_errors(self, exc: Exception) -> None:
        from shuangan.connectors.sql.generic import _is_timeout

        assert not _is_timeout(exc)


# ------------------------------------------------------------------
# Connector tests (mocked connection)
# ------------------------------------------------------------------


class TestConnect:
    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_connect_validates_schemas(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor()
        mock_connect.return_value = _make_conn(cursor)
        config = _basic_config()
        conn = GenericSqlConnector(config=config)
        await conn.connect()
        assert cursor.execute.called

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_missing_column_raises(self, mock_connect: MagicMock) -> None:
        cursor = MagicMock()
        cursor.description = [("WRONG_COL",)]
        cursor.execute = MagicMock()
        cursor.fetchone.return_value = (1,)
        mock_connect.return_value = _make_conn(cursor)
        config = _basic_config()
        conn = GenericSqlConnector(config=config)
        with pytest.raises(ConnectorSchemaError, match="ASSET_ID"):
            await conn.connect()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_failed_schema_check_closes_the_connection(
        self, mock_connect: MagicMock
    ) -> None:
        cursor = MagicMock()
        cursor.description = [("WRONG_COL",)]
        conn_obj = _make_conn(cursor)
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(config=_basic_config())
        old_thread = connector._db_thread

        with pytest.raises(ConnectorSchemaError):
            await connector.connect()

        assert connector._db_thread is not old_thread
        await asyncio.to_thread(old_thread.shutdown, True)  # the close queued behind the check
        conn_obj.close.assert_called_once()
        assert (await connector.health_check()).message == "Not connected"

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_mapping_query_that_fails_both_ways_is_a_schema_error(
        self, mock_connect: MagicMock
    ) -> None:
        cursor = MagicMock()
        cursor.execute = MagicMock(side_effect=RuntimeError("Invalid object name 'ASSETS'"))
        mock_connect.return_value = _make_conn(cursor)
        connector = GenericSqlConnector(config=_basic_config(query_timeout=5))

        with pytest.raises(ConnectorSchemaError, match="Query for table mapping"):
            await connector.connect()

        assert cursor.execute.call_count == 2  # the probe, then the plain query

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "probe_fails_first", [False, True], ids=["probe-times-out", "fallback-times-out"]
    )
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_schema_check_timeout_is_a_timeout_error(
        self, mock_connect: MagicMock, probe_fails_first: bool
    ) -> None:
        """Not a ConnectorSchemaError: a lock wait, not a wrong mapping."""

        def _execute(query: str, params: Any = None) -> None:
            if probe_fails_first and "WHERE 1=0" in query.upper():
                raise RuntimeError("subquery alias not supported")  # falls back
            raise _FakeOdbcError(*_SQLSERVER_TIMEOUT)

        cursor = MagicMock()
        cursor.execute = MagicMock(side_effect=_execute)
        conn_obj = _make_conn(cursor)
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(config=_basic_config(query_timeout=5))
        old_thread = connector._db_thread

        with capture_logs() as logs, pytest.raises(ConnectorTimeoutError, match="schema check"):
            await connector.connect()

        assert cursor.execute.call_count == (2 if probe_fails_first else 1)
        [event] = [e for e in logs if e["event"] == "sql_statement_timeout"]
        assert event["operation"] == "validate_schemas"
        await asyncio.to_thread(old_thread.shutdown, True)
        conn_obj.close.assert_called_once()


class TestReadAssets:
    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_read_assets(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor(
            read_rows=[
                ("P-001", "Pompa 1", "POM", "A"),
                ("V-001", "Valvola 1", "VAL", "B"),
            ]
        )
        mock_connect.return_value = _make_conn(cursor)
        config = _basic_config()
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        assets = await connector.read_assets()
        assert len(assets) == 2
        assert assets[0].id == "P-001"
        assert assets[0].type == AssetType.ROTATING_EQUIPMENT
        assert assets[1].type == AssetType.INSTRUMENT


class TestYamlSettingsAndCallContract:
    """Built from flat YAML settings; honours the agent/MCP call shapes."""

    def test_flat_settings_build_the_connector(self) -> None:
        from shuangan.connectors.capabilities import Capability

        settings = _basic_config(capabilities="read_write").model_dump()
        connector = GenericSqlConnector(**settings)
        assert Capability.CREATE_WORK_ORDER in connector.capabilities

    def test_config_and_flat_settings_together_are_refused(self) -> None:
        config = _basic_config()
        with pytest.raises(ConnectorConfigError, match="either"):
            GenericSqlConnector(config=config, dsn=config.dsn)

    def test_invalid_settings_never_echo_the_dsn(self) -> None:
        secret_dsn = "Driver={ODBC Driver 18};Server=db;UID=svc;PWD=hunter2-secret;"
        with pytest.raises(ConnectorConfigError, match="tables") as excinfo:
            GenericSqlConnector(dsn=secret_dsn, capabilities="read_write")
        assert "hunter2" not in str(excinfo.value)

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_get_asset(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor(
            read_rows=[("P-001", "Pompa 1", "POM", "A"), ("V-001", "Valvola 1", "VAL", "B")]
        )
        mock_connect.return_value = _make_conn(cursor)
        connector = GenericSqlConnector(config=_basic_config())
        await connector.connect()
        asset = await connector.get_asset("V-001")
        assert asset is not None
        assert asset.name == "Valvola 1"
        assert await connector.get_asset("NOPE") is None

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_read_work_orders_filters(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor(
            read_rows=[
                ("WO-1", "P-001", "Seal"),
                ("WO-2", "V-001", "Valve"),
                ("WO-3", "P-001", "X"),
            ]
        )
        mock_connect.return_value = _make_conn(cursor)
        connector = GenericSqlConnector(config=_basic_config())
        await connector.connect()
        on_pump = await connector.read_work_orders(asset_id="P-001")
        assert [wo.id for wo in on_pump] == ["WO-1", "WO-3"]
        assert len(await connector.read_work_orders(status="created")) == 3
        assert await connector.read_work_orders(status="closed") == []
        # None means "no status filter", as the empty string does — not "None".
        assert len(await connector.read_work_orders(status=None)) == 3  # type: ignore[arg-type]

    def test_read_write_declares_create_but_not_the_unimplemented_update(self) -> None:
        from shuangan.connectors.capabilities import Capability

        connector = GenericSqlConnector(config=_basic_config(capabilities="read_write"))
        assert Capability.CREATE_WORK_ORDER in connector.capabilities
        assert Capability.UPDATE_WORK_ORDER not in connector.capabilities

    def test_config_given_as_a_dict_is_validated(self) -> None:
        connector = GenericSqlConnector(config=_basic_config().model_dump())
        assert connector.capabilities

    def test_unknown_setting_is_refused(self) -> None:
        settings = _basic_config().model_dump()
        settings["capabilites"] = "read_write"  # typo
        with pytest.raises(ConnectorConfigError, match="capabilites"):
            GenericSqlConnector(**settings)

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_create_is_idempotent_on_existing_id(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor(read_rows=[("WO-001", "P-001", "Existing")])
        conn_obj = _make_conn(cursor)
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True)
        )
        await connector.connect()
        cursor.execute.reset_mock()

        result = await connector.create_work_order(
            WorkOrder(
                id="WO-001", type=WorkOrderType.CORRECTIVE, asset_id="P-001", description="Dup"
            )
        )

        assert result.description == "Existing"  # the stored record, not the retry
        executed = [str(call.args[0]).upper() for call in cursor.execute.call_args_list]
        assert not any(q.startswith("INSERT") for q in executed)
        conn_obj.commit.assert_not_called()

    @pytest.mark.asyncio
    async def test_keyword_update_raises_connector_error_not_type_error(self) -> None:
        from shuangan.domain.work_order import WorkOrderStatus
        from shuangan.exceptions import ConnectorError

        connector = GenericSqlConnector(config=_basic_config(capabilities="read_write"))
        with pytest.raises(ConnectorError, match="not yet implemented"):
            await connector.update_work_order("WO-1", status=WorkOrderStatus.CLOSED)


class TestReadWriteCapabilities:
    def test_read_only_capabilities(self) -> None:
        config = _basic_config(capabilities="read_only")
        connector = GenericSqlConnector(config=config)
        from shuangan.connectors.capabilities import Capability

        assert Capability.READ_ASSETS in connector.capabilities
        assert Capability.CREATE_WORK_ORDER not in connector.capabilities

    def test_read_write_capabilities(self) -> None:
        config = _basic_config(capabilities="read_write")
        connector = GenericSqlConnector(config=config)
        from shuangan.connectors.capabilities import Capability

        assert Capability.CREATE_WORK_ORDER in connector.capabilities


class TestCreateWorkOrder:
    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_insert(self, mock_connect: MagicMock) -> None:
        validate_cursor = _make_smart_cursor()
        insert_cursor = MagicMock()
        insert_cursor.fetchone.return_value = (1,)
        mock_conn_obj = MagicMock()
        call_count = 0

        def cursor_factory() -> MagicMock:
            nonlocal call_count
            call_count += 1
            if call_count <= 1:
                return validate_cursor
            return insert_cursor

        mock_conn_obj.cursor = cursor_factory
        mock_connect.return_value = mock_conn_obj
        config = _basic_config(capabilities="read_write", with_insert=True)
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        wo = WorkOrder(
            id="WO-001",
            type=WorkOrderType.CORRECTIVE,
            asset_id="P-001",
            description="Fix pump seal",
        )
        result = await connector.create_work_order(wo)
        assert result.id == "WO-001"
        # The idempotency check reads first; exactly one INSERT follows.
        inserts = [
            call
            for call in insert_cursor.execute.call_args_list
            if str(call.args[0]).upper().startswith("INSERT")
        ]
        assert len(inserts) == 1
        mock_conn_obj.commit.assert_called()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_concurrent_same_id_creates_insert_once(self, mock_connect: MagicMock) -> None:
        """The ID probe and the INSERT are serialized, so a race cannot duplicate."""
        import asyncio

        stored: list[tuple[Any, ...]] = []
        cursor = MagicMock()
        cursor.fetchone.return_value = (1,)

        def _execute(query: str, params: Any = None) -> None:
            if query.upper().startswith("INSERT"):
                stored.append(tuple(params))
                return
            cursor.description = _WO_COLS if "WORK_ORDERS" in query.upper() else _ALL_COLS
            cursor.fetchall.return_value = [] if "WHERE 1=0" in query.upper() else list(stored)

        cursor.execute = MagicMock(side_effect=_execute)
        mock_connect.return_value = _make_conn(cursor)
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True)
        )
        await connector.connect()
        wo = WorkOrder(id="WO-9", type=WorkOrderType.CORRECTIVE, asset_id="P-001", description="x")

        await asyncio.gather(connector.create_work_order(wo), connector.create_work_order(wo))

        assert len(stored) == 1

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_unparseable_existing_row_does_not_block_create(
        self, mock_connect: MagicMock
    ) -> None:
        """The idempotency probe matches IDs on raw rows; it does not validate them."""
        config = _basic_config(capabilities="read_write", with_insert=True)
        wo_mapping = config.tables["work_orders"]
        wo_mapping.fields["status"] = FieldMapping(column="WO_STATUS")
        columns = [*_WO_COLS, ("WO_STATUS",)]
        cursor = MagicMock()
        cursor.fetchone.return_value = (1,)

        def _execute(query: str, params: Any = None) -> None:
            cursor.description = columns if "WORK_ORDERS" in query.upper() else _ALL_COLS
            # A legacy row whose status no WorkOrderStatus value matches.
            legacy = [("WO-OLD", "P-001", "legacy", "APERTO")]
            cursor.fetchall.return_value = [] if "WHERE 1=0" in query.upper() else legacy

        cursor.execute = MagicMock(side_effect=_execute)
        conn_obj = _make_conn(cursor)
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(config=config)
        await connector.connect()

        result = await connector.create_work_order(
            WorkOrder(id="WO-NEW", type=WorkOrderType.CORRECTIVE, asset_id="P-001")
        )

        assert result.id == "WO-NEW"
        executed = [str(call.args[0]).upper() for call in cursor.execute.call_args_list]
        assert any(q.startswith("INSERT") for q in executed)
        conn_obj.commit.assert_called()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_non_transient_write_error_is_a_connector_error(
        self, mock_connect: MagicMock
    ) -> None:
        from shuangan.exceptions import ConnectorError

        cursor = MagicMock()
        cursor.fetchone.return_value = (1,)

        def _execute(query: str, params: Any = None) -> None:
            if query.upper().startswith("INSERT"):
                raise ValueError("value too long for column WO_DESC")
            cursor.description = _WO_COLS if "WORK_ORDERS" in query.upper() else _ALL_COLS
            cursor.fetchall.return_value = []

        cursor.execute = MagicMock(side_effect=_execute)
        mock_connect.return_value = _make_conn(cursor)
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True)
        )
        await connector.connect()

        with pytest.raises(ConnectorError, match="SQL write failed"):
            await connector.create_work_order(
                WorkOrder(id="WO-1", type=WorkOrderType.CORRECTIVE, asset_id="P-001")
            )

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_read_only_rejects_write(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor()
        mock_connect.return_value = _make_conn(cursor)
        config = _basic_config(capabilities="read_only")
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        wo = WorkOrder(id="WO-001", type=WorkOrderType.CORRECTIVE, asset_id="P-001")
        with pytest.raises(ConnectorConfigError, match="Write operations not enabled"):
            await connector.create_work_order(wo)


class TestRetry:
    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_transient_error_retries(self, mock_connect: MagicMock) -> None:
        validate_cursor = _make_smart_cursor()
        mock_conn_obj = MagicMock()
        call_count = 0

        def cursor_factory() -> MagicMock:
            nonlocal call_count
            call_count += 1
            if call_count <= 1:
                return validate_cursor
            c = MagicMock()
            if call_count == 2:
                c.execute.side_effect = Exception("Error 1205: deadlock victim")
            else:
                c.description = _ASSET_COLS
                c.fetchall.return_value = [("P-001", "Pompa", "POM", "A")]
            return c

        mock_conn_obj.cursor = cursor_factory
        mock_connect.return_value = mock_conn_obj
        config = _basic_config()
        config.retry.base_backoff = 0.01
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        assets = await connector.read_assets()
        assert len(assets) == 1

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_transient_exhausted_raises(self, mock_connect: MagicMock) -> None:
        validate_cursor = _make_smart_cursor()
        mock_conn_obj = MagicMock()
        call_count = 0

        def cursor_factory() -> MagicMock:
            nonlocal call_count
            call_count += 1
            if call_count <= 1:
                return validate_cursor
            c = MagicMock()
            c.execute.side_effect = Exception("Error 1205: deadlock victim")
            return c

        mock_conn_obj.cursor = cursor_factory
        mock_connect.return_value = mock_conn_obj
        config = _basic_config()
        config.retry.max_retries = 1
        config.retry.base_backoff = 0.01
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        with pytest.raises(ConnectorTransientError) as raised:
            await connector.read_assets()
        # The driver's text stays on the chained cause, out of the message.
        assert str(raised.value) == "Transient SQL error after 1 retries (Exception)"
        assert "1205" in str(raised.value.__cause__)


class _OverlapDetectingConnection:
    """DB-API connection double that records use from two threads at once.

    The connection is in use from ``cursor()`` until that cursor is closed.
    ``execute`` lingers, so calls that are not serialized really do overlap;
    a query containing ``hold`` waits for ``release`` instead, so a test can
    act while that query is mid-flight on its worker thread.
    """

    def __init__(self, *, hold: str = "") -> None:
        self.hold = hold
        self.held = threading.Event()
        self.release = threading.Event()
        self.max_users = 0
        self.work_orders: list[tuple[Any, ...]] = []
        self._users = 0
        self._guard = threading.Lock()

    def cursor(self) -> _OverlapDetectingCursor:
        with self._guard:
            self._users += 1
            self.max_users = max(self.max_users, self._users)
        return _OverlapDetectingCursor(self)

    def cursor_closed(self) -> None:
        with self._guard:
            self._users -= 1

    def commit(self) -> None:
        pass


class _OverlapDetectingCursor:
    def __init__(self, conn: _OverlapDetectingConnection) -> None:
        self._conn = conn
        self.description: list[tuple[str]] = []
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, query: str, params: Any = None) -> None:
        q = query.upper()
        if self._conn.hold and self._conn.hold in q:
            self._conn.held.set()
            self._conn.release.wait(timeout=5)
        else:
            time.sleep(0.02)
        if q.startswith("INSERT"):
            self._conn.work_orders.append(tuple(params))
            return
        if "WORK_ORDERS" in q:
            self.description = _WO_COLS
            self._rows = list(self._conn.work_orders)
        else:
            self.description = _ASSET_COLS
            self._rows = [("P-001", "Pompa 1", "POM", "A")]
        if "WHERE 1=0" in q:
            self._rows = []

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def close(self) -> None:
        self._conn.cursor_closed()


class TestSharedConnection:
    """One DB-API connection serves every caller, but never two threads at once.

    pyodbc and jaydebeapi declare ``threadsafety = 1``: threads may share the
    module, not a connection.
    """

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_concurrent_reads_take_turns(self, mock_connect: MagicMock) -> None:
        conn = _OverlapDetectingConnection()
        mock_connect.return_value = conn
        connector = GenericSqlConnector(config=_basic_config())
        await connector.connect()

        results = await asyncio.gather(*(connector.read_assets() for _ in range(4)))

        assert conn.max_users == 1
        assert [len(assets) for assets in results] == [1, 1, 1, 1]

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_read_waits_for_an_insert_in_flight(self, mock_connect: MagicMock) -> None:
        conn = _OverlapDetectingConnection(hold="INSERT")
        mock_connect.return_value = conn
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True)
        )
        await connector.connect()
        wo = WorkOrder(id="WO-7", type=WorkOrderType.CORRECTIVE, asset_id="P-001")

        create = asyncio.create_task(connector.create_work_order(wo))
        assert await asyncio.to_thread(conn.held.wait, 5)  # the INSERT is running
        read = asyncio.create_task(connector.read_assets())
        await asyncio.sleep(0.05)
        conn.release.set()
        await create

        assert len(await read) == 1
        assert conn.max_users == 1
        assert len(conn.work_orders) == 1

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_health_check_waits_for_a_read_in_flight(
        self, mock_connect: MagicMock
    ) -> None:
        conn = _OverlapDetectingConnection()
        mock_connect.return_value = conn
        connector = GenericSqlConnector(config=_basic_config())
        await connector.connect()
        conn.hold = "FROM ASSETS"  # set after connect, which validates that query too

        read = asyncio.create_task(connector.read_assets())
        assert await asyncio.to_thread(conn.held.wait, 5)
        probe = asyncio.create_task(connector.health_check())
        await asyncio.sleep(0.05)
        assert not probe.done()
        conn.release.set()

        assert (await probe).status.value == "healthy"
        assert len(await read) == 1
        assert conn.max_users == 1

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_cancelled_create_holds_the_connection_until_its_insert_ends(
        self, mock_connect: MagicMock
    ) -> None:
        """Cancelling the caller cannot stop the INSERT's thread, so the retry
        waits for it and then finds the row instead of inserting it twice."""
        conn = _OverlapDetectingConnection(hold="INSERT")
        mock_connect.return_value = conn
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True)
        )
        await connector.connect()
        wo = WorkOrder(id="WO-7", type=WorkOrderType.CORRECTIVE, asset_id="P-001")

        first = asyncio.create_task(connector.create_work_order(wo))
        assert await asyncio.to_thread(conn.held.wait, 5)
        first.cancel()  # an MCP request cancellation, a workflow step timeout
        with pytest.raises(asyncio.CancelledError):
            await first
        retry = asyncio.create_task(connector.create_work_order(wo))
        await asyncio.sleep(0.05)
        conn.release.set()
        await retry

        assert conn.max_users == 1
        assert len(conn.work_orders) == 1

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_read_waits_for_schema_validation(self, mock_connect: MagicMock) -> None:
        conn = _OverlapDetectingConnection(hold="WHERE 1=0")
        mock_connect.return_value = conn
        connector = GenericSqlConnector(config=_basic_config())

        connecting = asyncio.create_task(connector.connect())
        assert await asyncio.to_thread(conn.held.wait, 5)  # validating the mappings
        read = asyncio.create_task(connector.read_assets())
        await asyncio.sleep(0.05)
        conn.release.set()
        await connecting

        assert len(await read) == 1
        assert conn.max_users == 1


class TestHealthCheck:
    @pytest.mark.asyncio
    async def test_not_connected(self) -> None:
        config = _basic_config()
        connector = GenericSqlConnector(config=config)
        health = await connector.health_check()
        assert health.status.value == "unhealthy"

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_healthy(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor()
        mock_connect.return_value = _make_conn(cursor)
        config = _basic_config()
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        health = await connector.health_check()
        assert health.status.value == "healthy"


class TestDisconnect:
    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_disconnect(self, mock_connect: MagicMock) -> None:
        cursor = _make_smart_cursor()
        conn_mock = _make_conn(cursor)
        mock_connect.return_value = conn_mock
        config = _basic_config()
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        await connector.disconnect()
        conn_mock.close.assert_called_once()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_concurrent_disconnects_close_the_connection_once(
        self, mock_connect: MagicMock
    ) -> None:
        conn_mock = _make_conn(_make_smart_cursor())
        mock_connect.return_value = conn_mock
        connector = GenericSqlConnector(config=_basic_config())
        await connector.connect()

        await asyncio.gather(connector.disconnect(), connector.disconnect())

        conn_mock.close.assert_called_once()

    def test_worker_functions_refuse_a_dropped_connection(self) -> None:
        """disconnect() may drop the connection before a queued call runs."""
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True)
        )
        mapping = connector._find_mapping("WorkOrder")
        assert mapping is not None

        with pytest.raises(ConnectorError, match="Not connected"):
            connector._execute_insert(mapping, {"id": "WO-1"})
        with pytest.raises(ConnectorError, match="Not connected"):
            connector._execute_scalar("SELECT 1")


class TestQueryTimeout:
    """connect() hands query_timeout to the driver, which applies it per statement."""

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_odbc_connection_gets_it(self, mock_connect: MagicMock) -> None:
        mock_connect.return_value = _make_conn(_make_smart_cursor())
        await GenericSqlConnector(config=_basic_config(query_timeout=30)).connect()
        assert mock_connect.call_args.kwargs["query_timeout"] == 30

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_unset_leaves_the_driver_setting(self, mock_connect: MagicMock) -> None:
        mock_connect.return_value = _make_conn(_make_smart_cursor())
        await GenericSqlConnector(config=_basic_config()).connect()
        assert mock_connect.call_args.kwargs["query_timeout"] is None

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_jdbc")
    async def test_jdbc_connection_gets_it(self, mock_connect: MagicMock) -> None:
        mock_connect.return_value = _make_conn(_make_smart_cursor())
        config = _basic_config(
            driver_type="jdbc",
            jdbc_driver_class="com.ibm.as400.access.AS400JDBCDriver",
            query_timeout=45,
        )
        await GenericSqlConnector(config=config).connect()
        assert mock_connect.call_args.kwargs["query_timeout"] == 45


class TestStatementTimeout:
    """A statement stopped by its timeout raises ConnectorTimeoutError, unretried."""

    @staticmethod
    async def _timing_out_reader(mock_connect: MagicMock) -> tuple[GenericSqlConnector, MagicMock]:
        cursor = _make_smart_cursor()
        answer = cursor.execute.side_effect

        def _execute(query: str, params: Any = None) -> None:
            if "WHERE 1=0" not in query.upper():
                raise _FakeOdbcError(*_SQLSERVER_TIMEOUT)
            answer(query, params)

        cursor.execute = MagicMock(side_effect=_execute)
        mock_connect.return_value = _make_conn(cursor)
        config = _basic_config(query_timeout=5)
        config.retry.base_backoff = 0.01
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        cursor.execute.reset_mock()
        return connector, cursor

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic._is_transient", return_value=True)
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_timed_out_read_is_not_retried(
        self, mock_connect: MagicMock, _transient: MagicMock
    ) -> None:
        """Not even when the error also reads as transient."""
        connector, cursor = await self._timing_out_reader(mock_connect)

        with pytest.raises(ConnectorTimeoutError) as raised:
            await connector.read_assets()

        assert str(raised.value) == "SQL read timed out (_FakeOdbcError)"
        assert "Query timeout expired" in str(raised.value.__cause__)
        # A retry would likely wait on the same lock, holding the connection again.
        assert cursor.execute.call_count == 1

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_timeout_is_logged(self, mock_connect: MagicMock) -> None:
        """Callers such as the MCP tools return the error without logging it."""
        connector, _cursor = await self._timing_out_reader(mock_connect)

        with capture_logs() as logs, pytest.raises(ConnectorTimeoutError):
            await connector.read_assets()

        [event] = [e for e in logs if e["event"] == "sql_statement_timeout"]
        assert event["log_level"] == "warning"
        assert event["operation"] == "read"
        assert event["query_timeout"] == 5

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic._is_transient", return_value=True)
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_timed_out_insert_is_rolled_back_and_not_retried(
        self, mock_connect: MagicMock, _transient: MagicMock
    ) -> None:
        cursor = MagicMock()
        cursor.fetchone.return_value = (1,)

        def _execute(query: str, params: Any = None) -> None:
            if query.upper().startswith("INSERT"):
                raise _FakeOdbcError(*_SQLSERVER_TIMEOUT)
            cursor.description = _WO_COLS if "WORK_ORDERS" in query.upper() else _ALL_COLS
            cursor.fetchall.return_value = []

        cursor.execute = MagicMock(side_effect=_execute)
        conn_obj = _make_conn(cursor)
        mock_connect.return_value = conn_obj
        config = _basic_config(capabilities="read_write", with_insert=True)
        config.retry.base_backoff = 0.01
        connector = GenericSqlConnector(config=config)
        await connector.connect()

        with pytest.raises(ConnectorTimeoutError, match="SQL write timed out"):
            await connector.create_work_order(
                WorkOrder(id="WO-1", type=WorkOrderType.CORRECTIVE, asset_id="P-001")
            )

        executed = [str(call.args[0]).upper() for call in cursor.execute.call_args_list]
        assert len([q for q in executed if q.startswith("INSERT")]) == 1
        conn_obj.rollback.assert_called_once()
        conn_obj.commit.assert_not_called()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_create_retried_after_a_commit_timeout_inserts_once(
        self, mock_connect: MagicMock
    ) -> None:
        """The timeout can come after the row reached the database (here, in commit).

        The connector does not re-send the INSERT itself; the caller's retry goes
        through create_work_order's ID check and finds the row.
        """
        stored: list[tuple[Any, ...]] = []
        cursor = MagicMock()
        cursor.fetchone.return_value = (1,)

        def _execute(query: str, params: Any = None) -> None:
            if query.upper().startswith("INSERT"):
                stored.append(tuple(params))
                return
            cursor.description = _WO_COLS if "WORK_ORDERS" in query.upper() else _ALL_COLS
            cursor.fetchall.return_value = [] if "WHERE 1=0" in query.upper() else list(stored)

        cursor.execute = MagicMock(side_effect=_execute)
        conn_obj = _make_conn(cursor)
        conn_obj.commit.side_effect = _FakeOdbcError(
            "HYT01",
            "[HYT01] [Microsoft][ODBC Driver 18 for SQL Server]Connection timeout expired "
            "(0) (SQLEndTran)",
        )
        mock_connect.return_value = conn_obj
        config = _basic_config(capabilities="read_write", with_insert=True)
        config.retry.base_backoff = 0.01
        connector = GenericSqlConnector(config=config)
        await connector.connect()
        wo = WorkOrder(id="WO-7", type=WorkOrderType.CORRECTIVE, asset_id="P-001")

        with pytest.raises(ConnectorTimeoutError):
            await connector.create_work_order(wo)
        result = await connector.create_work_order(wo)

        assert result.id == "WO-7"
        assert len(stored) == 1


async def _drain_db_thread(connector: GenericSqlConnector) -> None:
    """Wait until the connector's database thread has run everything queued so far."""
    await asyncio.get_running_loop().run_in_executor(connector._db_thread, lambda: None)


class TestBusyConnection:
    """health_check and disconnect wait only so long for a call using the connection."""

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_health_check_reports_a_busy_connection(self, mock_connect: MagicMock) -> None:
        started, release = threading.Event(), threading.Event()
        mock_connect.return_value = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        connector = GenericSqlConnector(config=_basic_config(query_timeout=1))
        await connector.connect()
        stuck = asyncio.create_task(connector.read_work_orders())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            health = await asyncio.wait_for(connector.health_check(), timeout=5)
        finally:
            release.set()
            await stuck

        assert health.status == ConnectorStatus.UNHEALTHY
        assert "busy" in health.message

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_without_query_timeout_the_wait_is_still_bounded(
        self, mock_connect: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("shuangan.connectors.sql.generic._FALLBACK_CONNECTION_WAIT", 0.5)
        started, release = threading.Event(), threading.Event()
        mock_connect.return_value = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        connector = GenericSqlConnector(config=_basic_config())
        await connector.connect()
        stuck = asyncio.create_task(connector.read_work_orders())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            health = await asyncio.wait_for(connector.health_check(), timeout=5)
        finally:
            release.set()
            await stuck

        assert "busy" in health.message

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_disconnect_leaves_a_busy_connection_to_the_call_using_it(
        self, mock_connect: MagicMock
    ) -> None:
        """Closing it under the running statement is unsafe; it is closed after it."""
        started, release = threading.Event(), threading.Event()
        conn_obj = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(config=_basic_config(query_timeout=1))
        await connector.connect()
        old_thread = connector._db_thread
        stuck = asyncio.create_task(connector.read_work_orders())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            with capture_logs() as logs:
                await asyncio.wait_for(connector.disconnect(), timeout=5)
            conn_obj.close.assert_not_called()
            assert (await connector.health_check()).message == "Not connected"
        finally:
            release.set()
            await stuck

        assert connector._db_thread is not old_thread  # retired with the statement
        await asyncio.to_thread(old_thread.shutdown, True)  # the close queued behind the read
        conn_obj.close.assert_called_once()
        [event] = [e for e in logs if e["event"] == "sql_disconnect_busy"]
        assert event["log_level"] == "warning"
        assert event["operation"] == "disconnect"

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_disconnect_drops_a_connection_that_fails_to_close(
        self, mock_connect: MagicMock
    ) -> None:
        conn_obj = _make_conn(_make_smart_cursor(read_rows=[]))
        conn_obj.close.side_effect = RuntimeError("socket already gone")
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(config=_basic_config(query_timeout=1))
        await connector.connect()

        with capture_logs() as logs:
            await connector.disconnect()

        conn_obj.close.assert_called_once()
        assert (await connector.health_check()).message == "Not connected"
        [event] = [e for e in logs if e["event"] == "sql_close_failed"]
        assert event["log_level"] == "debug"
        assert event["error_type"] == "RuntimeError"

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_insert_running_at_disconnect_still_commits(
        self, mock_connect: MagicMock
    ) -> None:
        started, release = threading.Event(), threading.Event()
        conn_obj = _make_stuck_conn(started, release, stuck_on="INSERT")
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True, query_timeout=1)
        )
        await connector.connect()
        old_thread = connector._db_thread
        create = asyncio.create_task(
            connector.create_work_order(
                WorkOrder(id="WO-5", type=WorkOrderType.CORRECTIVE, asset_id="P-001")
            )
        )
        try:
            assert await asyncio.to_thread(started.wait, 5)
            await asyncio.wait_for(connector.disconnect(), timeout=5)
        finally:
            release.set()
            created = await create

        assert created.id == "WO-5"
        conn_obj.commit.assert_called_once()
        await asyncio.to_thread(old_thread.shutdown, True)  # the close queued behind the insert
        conn_obj.close.assert_called_once()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_reconnect_after_a_busy_disconnect_does_not_wait_for_the_statement(
        self, mock_connect: MagicMock
    ) -> None:
        started, release = threading.Event(), threading.Event()
        stuck_conn = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        fresh_conn = _make_conn(_make_smart_cursor())
        mock_connect.side_effect = [stuck_conn, fresh_conn]
        connector = GenericSqlConnector(config=_basic_config(query_timeout=1))
        await connector.connect()
        stuck = asyncio.create_task(connector.read_work_orders())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            await asyncio.wait_for(connector.disconnect(), timeout=5)
            await asyncio.wait_for(connector.connect(), timeout=5)
            health = await asyncio.wait_for(connector.health_check(), timeout=5)
        finally:
            release.set()
            await stuck

        assert health.message == "Database reachable"
        fresh_conn.close.assert_not_called()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_call_queued_behind_the_statement_at_disconnect_is_not_run(
        self, mock_connect: MagicMock
    ) -> None:
        started, release = threading.Event(), threading.Event()
        mock_connect.return_value = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        connector = GenericSqlConnector(config=_basic_config(query_timeout=1))
        await connector.connect()
        stuck = asyncio.create_task(connector.read_work_orders())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            queued = asyncio.create_task(connector.read_assets())
            await asyncio.sleep(0.05)  # submitted behind the stuck read
            await asyncio.wait_for(connector.disconnect(), timeout=5)
        finally:
            release.set()
            await stuck

        with pytest.raises(ConnectorError, match="Not connected"):
            await queued

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_cancelled_disconnect_still_drops_and_closes_the_connection(
        self, mock_connect: MagicMock
    ) -> None:
        started, release = threading.Event(), threading.Event()
        conn_obj = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(config=_basic_config(query_timeout=30))
        await connector.connect()
        old_thread = connector._db_thread
        stuck = asyncio.create_task(connector.read_work_orders())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            disconnecting = asyncio.create_task(connector.disconnect())
            await asyncio.sleep(0.05)
            disconnecting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await disconnecting
            assert (await connector.health_check()).message == "Not connected"
        finally:
            release.set()
            await stuck

        await asyncio.to_thread(old_thread.shutdown, True)
        conn_obj.close.assert_called_once()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_call_that_fails_after_its_caller_was_cancelled_is_logged(
        self, mock_connect: MagicMock
    ) -> None:
        started, release = threading.Event(), threading.Event()
        conn_obj = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        mock_connect.return_value = conn_obj
        connector = GenericSqlConnector(config=_basic_config(query_timeout=30))
        await connector.connect()
        failing = conn_obj.cursor.return_value.execute.side_effect

        def _fail_after_release(query: str, params: Any = None) -> None:
            failing(query, params)  # blocks on the stuck statement until released
            raise RuntimeError("connection reset")

        conn_obj.cursor.return_value.execute.side_effect = _fail_after_release
        reading = asyncio.create_task(connector.read_work_orders())
        assert await asyncio.to_thread(started.wait, 5)
        reading.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reading

        with capture_logs() as logs:
            release.set()
            await _drain_db_thread(connector)

        [event] = [e for e in logs if e["event"] == "failed_after_cancel"]
        assert event["log_level"] == "error"
        assert event["operation"] == "read_sync"
        assert event["error_type"] == "RuntimeError"

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_retry_after_reconnect_waits_for_a_cancelled_insert(
        self, mock_connect: MagicMock
    ) -> None:
        """Retiring the worker must not let a retried create insert a second row."""
        table: list[tuple[Any, ...]] = []
        stuck = _SharedTableConn(table, stuck_insert=True)
        fresh = _SharedTableConn(table)
        mock_connect.side_effect = [stuck, fresh]
        connector = GenericSqlConnector(
            config=_basic_config(capabilities="read_write", with_insert=True, query_timeout=1)
        )
        await connector.connect()
        work_order = WorkOrder(id="WO-5", type=WorkOrderType.CORRECTIVE, asset_id="P-001")
        first = asyncio.create_task(connector.create_work_order(work_order))
        assert await asyncio.to_thread(stuck.started.wait, 5)
        first.cancel()  # e.g. the MCP request was cancelled
        with pytest.raises(asyncio.CancelledError):
            await first
        await asyncio.wait_for(connector.disconnect(), timeout=5)  # busy: retires the worker
        await asyncio.wait_for(connector.connect(), timeout=5)

        retry = asyncio.create_task(connector.create_work_order(work_order))
        await asyncio.sleep(0.1)
        assert not retry.done()  # waiting for the cancelled INSERT
        stuck.release.set()
        created = await asyncio.wait_for(retry, timeout=5)

        assert created.id == "WO-5"
        assert [row[0] for row in table] == ["WO-5"]

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_queued_call_does_not_use_the_next_connection(
        self, mock_connect: MagicMock
    ) -> None:
        """A call queued on a retired worker must not run on the new connection."""
        started, release = threading.Event(), threading.Event()
        stuck_conn = _make_stuck_conn(started, release, stuck_on="SELECT * FROM")
        fresh = _make_conn(_make_smart_cursor())
        mock_connect.side_effect = [stuck_conn, fresh]
        connector = GenericSqlConnector(config=_basic_config(query_timeout=1))
        await connector.connect()
        old_thread = connector._db_thread
        stuck = asyncio.create_task(connector.read_work_orders())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            queued = asyncio.create_task(connector.read_assets())
            await asyncio.sleep(0.05)  # submitted behind the stuck read
            await asyncio.wait_for(connector.disconnect(), timeout=5)
            await asyncio.wait_for(connector.connect(), timeout=5)
            cursors_at_connect = fresh.cursor.call_count
        finally:
            release.set()
            await stuck

        with pytest.raises(ConnectorError, match="dropped by disconnect"):
            await queued
        await asyncio.to_thread(old_thread.shutdown, True)
        assert fresh.cursor.call_count == cursors_at_connect

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_disconnect_during_connect_closes_the_new_connection(
        self, mock_connect: MagicMock
    ) -> None:
        opening, go = threading.Event(), threading.Event()
        conn_obj = _make_conn(_make_smart_cursor())

        def _open(*_args: object, **_kwargs: object) -> MagicMock:
            opening.set()
            go.wait(5)
            return conn_obj

        mock_connect.side_effect = _open
        connector = GenericSqlConnector(config=_basic_config())
        connecting = asyncio.create_task(connector.connect())
        assert await asyncio.to_thread(opening.wait, 5)
        disconnecting = asyncio.create_task(connector.disconnect())
        await asyncio.sleep(0.05)
        go.set()
        await connecting
        await disconnecting

        assert connector._conn is None
        conn_obj.close.assert_called_once()

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_connect_after_a_cancelled_connect_does_not_wait_for_its_check(
        self, mock_connect: MagicMock
    ) -> None:
        started, release = threading.Event(), threading.Event()
        cursor = _make_smart_cursor()
        answer = cursor.execute.side_effect

        def _execute(query: str, params: Any = None) -> None:
            if "WHERE 1=0" in query.upper():
                started.set()
                release.wait(10)
            answer(query, params)

        cursor.execute = MagicMock(side_effect=_execute)
        stuck_conn = _make_conn(cursor)
        fresh = _make_conn(_make_smart_cursor())
        mock_connect.side_effect = [stuck_conn, fresh]
        connector = GenericSqlConnector(config=_basic_config())
        old_thread = connector._db_thread
        try:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(connector.connect(), timeout=0.5)
            assert started.is_set()
            await asyncio.wait_for(connector.connect(), timeout=5)
            health = await asyncio.wait_for(connector.health_check(), timeout=5)
        finally:
            release.set()

        assert health.message == "Database reachable"
        await asyncio.to_thread(old_thread.shutdown, True)
        stuck_conn.close.assert_called_once()
        fresh.close.assert_not_called()


class _SharedTableCursor:
    def __init__(self, conn: _SharedTableConn) -> None:
        self._conn = conn
        self.description: Any = _ALL_COLS
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, query: str, params: Any = None) -> None:
        if query.upper().startswith("INSERT"):
            if self._conn.stuck_insert:
                self._conn.started.set()
                self._conn.release.wait(10)
            self._conn.pending.append(tuple(params))
            return
        self.description = _ASSET_COLS if "ASSETS" in query.upper() else _WO_COLS
        self._rows = [] if "WHERE 1=0" in query.upper() else list(self._conn.table)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def fetchone(self) -> tuple[int]:
        return (1,)

    def close(self) -> None:
        pass


class _SharedTableConn:
    """A connection whose committed INSERTs every connection on ``table`` then reads."""

    def __init__(self, table: list[tuple[Any, ...]], *, stuck_insert: bool = False) -> None:
        self.table = table
        self.stuck_insert = stuck_insert
        self.started, self.release = threading.Event(), threading.Event()
        self.pending: list[tuple[Any, ...]] = []

    def cursor(self) -> _SharedTableCursor:
        return _SharedTableCursor(self)

    def commit(self) -> None:
        self.table.extend(self.pending)
        self.pending.clear()

    def rollback(self) -> None:
        self.pending.clear()

    def close(self) -> None:
        pass


# Driver text naming the server and the account, as a real driver error can.
_DRIVER_TEXT = (
    "('42S02', \"[42S02] [Microsoft][ODBC Driver 18] server=db-internal.corp:1433;"
    "user=svc_shuangan: Invalid object name 'WORK_ORDERS'\")"
)
_DRIVER_NEEDLES = ("db-internal", "svc_shuangan", "1433", "42S02")
_READ_FAILED = "SQL read failed (_FakeOdbcError)"


async def _connector_whose_reads_fail(mock_connect: MagicMock) -> GenericSqlConnector:
    """A connected SQL connector whose every read raises ``_DRIVER_TEXT``."""
    validate_cursor = _make_smart_cursor()
    calls = 0

    def cursor_factory() -> MagicMock:
        nonlocal calls
        calls += 1
        if calls == 1:  # the schema check at connect()
            return validate_cursor
        cursor = MagicMock()
        cursor.execute.side_effect = _FakeOdbcError(_DRIVER_TEXT)
        return cursor

    conn = MagicMock()
    conn.cursor = cursor_factory
    mock_connect.return_value = conn
    connector = GenericSqlConnector(config=_basic_config())
    await connector.connect()
    return connector


def _driver_leaks(*texts: object) -> list[str]:
    blob = " ".join(str(t) for t in texts)
    return [needle for needle in _DRIVER_NEEDLES if needle in blob]


class TestDriverTextStaysOffTheBoundaries:
    """A failed read names the driver error's type; its text stays on the
    chained cause, so it reaches the log but not the model, an MCP client or
    a workflow result."""

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_the_error_names_the_type_and_chains_the_driver_error(
        self, mock_connect: MagicMock
    ) -> None:
        connector = await _connector_whose_reads_fail(mock_connect)

        with pytest.raises(ConnectorError) as raised:
            await connector.read_work_orders()

        assert str(raised.value) == _READ_FAILED
        assert isinstance(raised.value.__cause__, _FakeOdbcError)

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_the_model_and_the_log_see_the_type(self, mock_connect: MagicMock) -> None:
        from shuangan.agent.runtime import Agent

        agent = Agent(connectors=[await _connector_whose_reads_fail(mock_connect)])

        with capture_logs() as logs:
            result = await agent._execute_tool("read_work_orders", {"asset_id": "P-201"})

        assert result == {"error": _READ_FAILED}
        (event,) = [e for e in logs if e["event"] == "read_tool_failed"]
        assert event["cause_type"] == "_FakeOdbcError"
        assert _driver_leaks(event) == []

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_a_workflow_step_shows_the_type(self, mock_connect: MagicMock) -> None:
        from shuangan.connectors.base import ConnectorRegistry
        from shuangan.workflows.engine import WorkflowEngine
        from shuangan.workflows.models import ErrorPolicy, Step, Workflow

        registry = ConnectorRegistry()
        registry.register("sql", await _connector_whose_reads_fail(mock_connect))
        workflow = Workflow(
            name="Orders",
            steps=[Step("orders", action="cmms.read_work_orders", on_error=ErrorPolicy.STOP)],
        )

        result = await WorkflowEngine(registry=registry).execute(workflow)

        (step,) = result.step_results
        assert step.success is False
        assert step.error == f"ConnectorError: {_READ_FAILED}"
        assert _driver_leaks(result) == []

    @pytest.mark.asyncio
    @patch("shuangan.connectors.sql.generic.connect_odbc")
    async def test_mcp_tools_show_the_type(self, mock_connect: MagicMock) -> None:
        pytest.importorskip("mcp")
        from mcp.server.fastmcp.exceptions import ToolError

        from shuangan.mcp.errors import guard_tool
        from shuangan.mcp.tools import shuangan_list_assets, shuangan_list_work_orders

        connector = await _connector_whose_reads_fail(mock_connect)
        runtime = MagicMock(sandbox_mode=False)
        runtime.get_primary_cmms.return_value = connector
        ctx = MagicMock()
        ctx.request_context.lifespan_context = {"runtime": runtime}

        # Returned as an error entry ...
        assert await guard_tool(shuangan_list_assets)(ctx) == [{"error": _READ_FAILED}]
        # ... or raised, as an MCP error.
        with pytest.raises(ToolError) as raised:
            await guard_tool(shuangan_list_work_orders)(ctx)
        assert str(raised.value) == _READ_FAILED
