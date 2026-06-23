"""Tests for shuanganRuntime facade."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from shuangan.config.schema import ConnectorConfig, shuanganConfig
from shuangan.connectors.capabilities import Capability
from shuangan.exceptions import ConnectorError
from shuangan.runtime import shuanganRuntime


def _mock_connector(*, caps: frozenset[Capability] | None = None) -> MagicMock:
    conn = MagicMock()
    conn.capabilities = caps or frozenset({Capability.READ_ASSETS})
    conn.connect = AsyncMock()
    conn.disconnect = AsyncMock()
    conn.read_assets = AsyncMock(return_value=[])
    return conn


class TestshuanganRuntime:
    def test_init(self) -> None:
        conn = _mock_connector()
        runtime = shuanganRuntime(connectors={"cmms": conn})
        assert "cmms" in runtime.connectors
        assert runtime.sandbox_mode is False

    def test_get_primary_cmms(self) -> None:
        conn = _mock_connector()
        runtime = shuanganRuntime(connectors={"cmms": conn})
        assert runtime.get_primary_cmms() is conn

    def test_get_primary_cmms_no_connector_raises(self) -> None:
        runtime = shuanganRuntime()
        with pytest.raises(ConnectorError, match="No CMMS"):
            runtime.get_primary_cmms()

    def test_find_by_capability(self) -> None:
        conn = _mock_connector(
            caps=frozenset({Capability.READ_ASSETS, Capability.SEARCH_DOCUMENTS})
        )
        runtime = shuanganRuntime(connectors={"multi": conn})
        matches = runtime.find_by_capability(Capability.SEARCH_DOCUMENTS)
        assert len(matches) == 1

    @pytest.mark.asyncio
    async def test_connect_all(self) -> None:
        conn = _mock_connector()
        runtime = shuanganRuntime(connectors={"cmms": conn})
        await runtime.connect_all()
        conn.connect.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_disconnect_all(self) -> None:
        conn = _mock_connector()
        runtime = shuanganRuntime(connectors={"cmms": conn})
        await runtime.disconnect_all()
        conn.disconnect.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_connect_all_tolerates_failure(self) -> None:
        conn = _mock_connector()
        conn.connect = AsyncMock(side_effect=Exception("fail"))
        runtime = shuanganRuntime(connectors={"bad": conn})
        await runtime.connect_all()  # should not raise


class TestFromConfig:
    def test_from_config_generic_cmms(self) -> None:
        config = shuanganConfig(
            connectors={
                "cmms": ConnectorConfig(
                    type="generic_cmms",
                    settings={"data_dir": "sample_data/cmms"},
                ),
            },
        )
        runtime = shuanganRuntime.from_config(config)
        assert "cmms" in runtime.connectors

    def test_from_config_unknown_type_skipped(self) -> None:
        config = shuanganConfig(
            connectors={
                "unknown": ConnectorConfig(type="nonexistent_type"),
            },
        )
        runtime = shuanganRuntime.from_config(config)
        assert len(runtime.connectors) == 0

    def test_from_config_disabled_skipped(self) -> None:
        config = shuanganConfig(
            connectors={
                "cmms": ConnectorConfig(
                    type="generic_cmms",
                    enabled=False,
                    settings={"data_dir": "sample_data/cmms"},
                ),
            },
        )
        runtime = shuanganRuntime.from_config(config)
        assert len(runtime.connectors) == 0

    def test_from_config_sandbox(self) -> None:
        config = shuanganConfig(sandbox=True)
        runtime = shuanganRuntime.from_config(config)
        assert runtime.sandbox_mode is True
