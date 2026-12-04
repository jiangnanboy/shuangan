"""Tests for the GenericCmmsConnector."""

from __future__ import annotations

import asyncio
import errno
import json
import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import ANY, MagicMock

import pytest

from shuangan.connectors.base import set_sandbox_mode
from shuangan.connectors.cmms import generic
from shuangan.connectors.cmms.generic import GenericCmmsConnector
from shuangan.domain.work_order import Priority, WorkOrder, WorkOrderStatus, WorkOrderType
from shuangan.exceptions import (
    ConnectorAuthError,
    ConnectorError,
    ConnectorLockedError,
    SandboxViolationError,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


@pytest.fixture
def sample_data_dir(tmp_path: Path) -> Path:
    """Create a temporary directory with sample CMMS data."""
    cmms_dir = tmp_path / "cmms"
    cmms_dir.mkdir()

    assets = [
        {
            "id": "P-201",
            "name": "Cooling Water Pump",
            "type": "rotating_equipment",
            "location": "Building A",
            "criticality": "A",
        },
        {
            "id": "COMP-301",
            "name": "Air Compressor",
            "type": "rotating_equipment",
            "location": "Building B",
            "criticality": "A",
        },
    ]
    (cmms_dir / "assets.json").write_text(json.dumps(assets))

    work_orders = [
        {
            "id": "WO-001",
            "type": "corrective",
            "priority": "high",
            "asset_id": "P-201",
            "description": "Bearing replacement",
            "failure_mode": "BEAR-WEAR-01",
        },
        {
            "id": "WO-002",
            "type": "preventive",
            "priority": "medium",
            "asset_id": "COMP-301",
            "description": "Filter replacement",
        },
    ]
    (cmms_dir / "work_orders.json").write_text(json.dumps(work_orders))

    spare_parts = [
        {
            "sku": "SKF-6310",
            "name": "Bearing 6310",
            "manufacturer": "SKF",
            "compatible_assets": ["P-201"],
            "stock_quantity": 4,
            "reorder_point": 2,
            "lead_time_days": 5,
            "unit_cost": 45.0,
            "warehouse_location": "W1",
        },
        {
            "sku": "FILTER-GA55",
            "name": "Air Filter GA55",
            "manufacturer": "Atlas Copco",
            "compatible_assets": ["COMP-301"],
            "stock_quantity": 2,
            "reorder_point": 1,
            "lead_time_days": 10,
            "unit_cost": 120.0,
            "warehouse_location": "W2",
        },
    ]
    (cmms_dir / "spare_parts.json").write_text(json.dumps(spare_parts))

    maintenance_plans = [
        {
            "id": "MP-001",
            "asset_id": "P-201",
            "name": "Quarterly Bearing Inspection",
            "interval": {"months": 3},
            "tasks": ["Check vibration levels", "Inspect seal condition"],
            "active": True,
        },
        {
            "id": "MP-002",
            "asset_id": "COMP-301",
            "name": "Monthly Filter Check",
            "interval": {"months": 1},
            "tasks": ["Replace air filter"],
            "active": True,
        },
    ]
    (cmms_dir / "maintenance_plans.json").write_text(json.dumps(maintenance_plans))

    return cmms_dir


class TestGenericCmmsConnectorLocal:
    """Test GenericCmmsConnector in local data mode."""

    @pytest.mark.asyncio
    async def test_connect_with_data_dir(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        health = await conn.health_check()
        assert health.status.value == "healthy"
        await conn.disconnect()

    @pytest.mark.asyncio
    async def test_connect_again_reloads_the_files_instead_of_adding_their_records(
        self, sample_data_dir: Path
    ) -> None:
        modes = [{"code": "BEAR-WEAR-01", "name": "Bearing Wear", "category": "mechanical"}]
        (sample_data_dir / "failure_modes.json").write_text(json.dumps(modes), encoding="utf-8")
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        await conn.disconnect()
        await conn.connect()

        assert [a.id for a in await conn.read_assets()] == ["P-201", "COMP-301"]
        assert [w.id for w in await conn.read_work_orders()] == ["WO-001", "WO-002"]
        assert [p.sku for p in await conn.read_spare_parts()] == ["SKF-6310", "FILTER-GA55"]
        assert [p.id for p in await conn.read_maintenance_plans()] == ["MP-001", "MP-002"]
        assert [m.code for m in await conn.read_failure_modes()] == ["BEAR-WEAR-01"]

    @pytest.mark.asyncio
    async def test_a_reconnect_that_cannot_read_a_file_keeps_the_records_loaded_before(
        self, sample_data_dir: Path
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        (sample_data_dir / "assets.json").write_text("[]", encoding="utf-8")
        (sample_data_dir / "spare_parts.json").write_text("[{not json", encoding="utf-8")

        with pytest.raises(ValueError, match="Expecting property name"):
            await conn.connect()

        assert [a.id for a in await conn.read_assets()] == ["P-201", "COMP-301"]
        assert [p.sku for p in await conn.read_spare_parts()] == ["SKF-6310", "FILTER-GA55"]

    @pytest.mark.asyncio
    async def test_read_assets(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        assets = await conn.read_assets()
        assert len(assets) == 2
        assert assets[0].id == "P-201"
        assert assets[0].name == "Cooling Water Pump"

    @pytest.mark.asyncio
    async def test_get_asset(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        asset = await conn.get_asset("P-201")
        assert asset is not None
        assert asset.id == "P-201"

    @pytest.mark.asyncio
    async def test_get_missing_asset(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        asset = await conn.get_asset("NONEXISTENT")
        assert asset is None

    @pytest.mark.asyncio
    async def test_read_work_orders(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wos = await conn.read_work_orders()
        assert len(wos) == 2

    @pytest.mark.asyncio
    async def test_read_work_orders_by_asset(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wos = await conn.read_work_orders(asset_id="P-201")
        assert len(wos) == 1
        assert wos[0].asset_id == "P-201"

    @pytest.mark.asyncio
    async def test_read_work_orders_by_status(self, sample_data_dir: Path) -> None:
        """Filter work orders by status."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        # Default status is "created", filter for it
        wos = await conn.read_work_orders(status="created")
        assert len(wos) == 2  # all WOs default to created status
        # Filter for a status that doesn't exist
        wos = await conn.read_work_orders(status="completed")
        assert len(wos) == 0

    @pytest.mark.asyncio
    async def test_create_work_order(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wo = WorkOrder(
            id="WO-NEW",
            type=WorkOrderType.CORRECTIVE,
            priority=Priority.HIGH,
            asset_id="P-201",
            description="New test WO",
        )
        result = await conn.create_work_order(wo)
        assert result.id == "WO-NEW"
        # Verify it's persisted in memory
        all_wos = await conn.read_work_orders()
        assert len(all_wos) == 3

    @pytest.mark.asyncio
    async def test_create_work_order_idempotent(self, sample_data_dir: Path) -> None:
        """Re-creating a WO with an existing ID does not duplicate it.

        Defends the local store's "unique ID" invariant so a retried or
        re-requested create (common with weak local models) collapses to a
        single record instead of appending duplicates.
        """
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wo = WorkOrder(
            id="WO-DUP",
            type=WorkOrderType.CORRECTIVE,
            priority=Priority.HIGH,
            asset_id="P-201",
            description="Replace bearing",
        )
        await conn.create_work_order(wo)
        await conn.create_work_order(wo)
        all_wos = await conn.read_work_orders()
        assert sum(1 for w in all_wos if w.id == "WO-DUP") == 1
        assert len(all_wos) == 3

    @pytest.mark.asyncio
    async def test_create_work_order_persists_to_disk(self, sample_data_dir: Path) -> None:
        """Created WOs are written back to work_orders.json in local mode."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wo = WorkOrder(
            id="WO-PERSIST",
            type=WorkOrderType.CORRECTIVE,
            priority=Priority.HIGH,
            asset_id="P-201",
            description="bearing",
        )
        await conn.create_work_order(wo)
        disk = json.loads((sample_data_dir / "work_orders.json").read_text())
        assert any(w["id"] == "WO-PERSIST" for w in disk)
        # A fresh connector pointed at the same dir reloads the new WO.
        conn2 = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn2.connect()
        reloaded = await conn2.read_work_orders()
        assert any(w.id == "WO-PERSIST" for w in reloaded)

    @pytest.mark.asyncio
    async def test_update_work_order_persists_status(self, sample_data_dir: Path) -> None:
        """Status updates round-trip through the local JSON file."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        await conn.update_work_order("WO-001", status=WorkOrderStatus.ASSIGNED)
        conn2 = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn2.connect()
        reloaded = await conn2.get_work_order("WO-001")
        assert reloaded is not None
        assert reloaded.status == WorkOrderStatus.ASSIGNED

    @pytest.mark.asyncio
    async def test_create_keeps_work_order_added_by_another_process(
        self, sample_data_dir: Path
    ) -> None:
        """A write re-reads work_orders.json, so a record another process
        added while the connector ran is not overwritten."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        other = GenericCmmsConnector(data_dir=sample_data_dir)
        await other.connect()
        await other.create_work_order(
            WorkOrder(
                id="WO-EXT", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="x"
            )
        )

        await conn.create_work_order(
            WorkOrder(
                id="WO-NEW", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="y"
            )
        )

        disk = json.loads((sample_data_dir / "work_orders.json").read_text())
        assert [w["id"] for w in disk] == ["WO-001", "WO-002", "WO-EXT", "WO-NEW"]
        assert {w.id for w in await conn.read_work_orders()} >= {"WO-EXT", "WO-NEW"}

    @pytest.mark.asyncio
    async def test_update_keeps_edit_made_by_another_process(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wof = sample_data_dir / "work_orders.json"
        disk = json.loads(wof.read_text())
        disk[1]["description"] = "Filter replacement (edited by hand)"
        wof.write_text(json.dumps(disk))

        await conn.update_work_order("WO-001", status=WorkOrderStatus.ASSIGNED)

        after = {w["id"]: w for w in json.loads(wof.read_text())}
        assert after["WO-002"]["description"] == "Filter replacement (edited by hand)"
        assert after["WO-001"]["status"] == "assigned"

    @pytest.mark.asyncio
    async def test_update_finds_work_order_created_by_another_process(
        self, sample_data_dir: Path
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        other = GenericCmmsConnector(data_dir=sample_data_dir)
        await other.connect()
        await other.create_work_order(
            WorkOrder(
                id="WO-EXT", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="x"
            )
        )

        updated = await conn.update_work_order("WO-EXT", assigned_to="Mario")

        assert updated.assigned_to == "Mario"
        disk = {w["id"]: w for w in json.loads((sample_data_dir / "work_orders.json").read_text())}
        assert disk["WO-EXT"]["assigned_to"] == "Mario"

    @pytest.mark.asyncio
    async def test_create_is_idempotent_against_work_order_created_elsewhere(
        self, sample_data_dir: Path
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        other = GenericCmmsConnector(data_dir=sample_data_dir)
        await other.connect()
        first = await other.create_work_order(
            WorkOrder(
                id="WO-DUP", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="first"
            )
        )
        await other.update_work_order("WO-DUP", assigned_to="Mario")

        result = await conn.create_work_order(
            WorkOrder(
                id="WO-DUP", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="retry"
            )
        )

        assert result.description == "first"
        assert result.assigned_to == "Mario"
        assert result.created_at == first.created_at
        disk = json.loads((sample_data_dir / "work_orders.json").read_text())
        dup = [w for w in disk if w["id"] == "WO-DUP"]
        assert len(dup) == 1
        assert (dup[0]["description"], dup[0]["assigned_to"]) == ("first", "Mario")

    @pytest.mark.asyncio
    async def test_write_respects_work_order_removed_by_another_process(
        self, sample_data_dir: Path
    ) -> None:
        """The file is the source of truth: a record removed from it is not
        written back from the connector's memory."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wof = sample_data_dir / "work_orders.json"
        wof.write_text(json.dumps([w for w in json.loads(wof.read_text()) if w["id"] != "WO-002"]))

        await conn.update_work_order("WO-001", assigned_to="Mario")

        assert [w["id"] for w in json.loads(wof.read_text())] == ["WO-001"]
        assert await conn.get_work_order("WO-002") is None

    @pytest.mark.asyncio
    async def test_write_refuses_to_overwrite_unreadable_file(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wof = sample_data_dir / "work_orders.json"
        wof.write_text("[{not json", encoding="utf-8")

        with pytest.raises(ConnectorError, match=r"work_orders\.json"):
            await conn.create_work_order(
                WorkOrder(
                    id="WO-NEW", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="x"
                )
            )

        assert wof.read_text(encoding="utf-8") == "[{not json"
        assert await conn.get_work_order("WO-NEW") is None

    @pytest.mark.asyncio
    async def test_write_refuses_to_overwrite_file_that_is_not_a_list(
        self, sample_data_dir: Path
    ) -> None:
        """An object would read as no work orders, and the write would replace
        the file with only the new one."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wof = sample_data_dir / "work_orders.json"
        wof.write_text("{}", encoding="utf-8")

        with pytest.raises(ConnectorError, match=r"work_orders\.json"):
            await conn.update_work_order("WO-001", assigned_to="Mario")

        assert wof.read_text(encoding="utf-8") == "{}"

    @pytest.mark.asyncio
    async def test_write_recreates_file_removed_by_another_process(
        self, sample_data_dir: Path
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wof = sample_data_dir / "work_orders.json"
        wof.unlink()

        await conn.create_work_order(
            WorkOrder(
                id="WO-NEW", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="x"
            )
        )

        assert [w["id"] for w in json.loads(wof.read_text())] == ["WO-001", "WO-002", "WO-NEW"]

    @pytest.mark.asyncio
    async def test_write_reads_hand_written_record_added_by_another_process(
        self, sample_data_dir: Path
    ) -> None:
        """A record without the fields the native format writes is read with
        the tolerant parser, as at connect."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wof = sample_data_dir / "work_orders.json"
        disk = json.loads(wof.read_text())
        disk.append({"id": "WO-HAND", "asset_id": "P-201", "description": "written by hand"})
        wof.write_text(json.dumps(disk))

        updated = await conn.update_work_order("WO-HAND", assigned_to="Mario")

        assert (updated.type, updated.assigned_to) == (WorkOrderType.CORRECTIVE, "Mario")
        after = {w["id"]: w for w in json.loads(wof.read_text())}
        assert after["WO-HAND"]["assigned_to"] == "Mario"

    @pytest.mark.asyncio
    async def test_local_persist_skipped_with_mapping(self, tmp_path: Path) -> None:
        """A configured inbound mapping disables write-back to avoid corrupting
        the on-disk (external-format) file."""
        cmms_dir = tmp_path / "mapped"
        cmms_dir.mkdir()
        (cmms_dir / "work_orders.json").write_text(
            json.dumps([{"wo_id": "WO-001", "asset_id": "P-201"}])
        )
        conn = GenericCmmsConnector(
            data_dir=cmms_dir,
            schema_mapping={"work_orders": {"wo_id": "id"}},
        )
        await conn.connect()
        wo = WorkOrder(
            id="WO-NEW",
            type=WorkOrderType.CORRECTIVE,
            priority=Priority.HIGH,
            asset_id="P-201",
            description="x",
        )
        await conn.create_work_order(wo)
        # File still in external format — not overwritten with domain shape.
        disk = json.loads((cmms_dir / "work_orders.json").read_text())
        assert disk == [{"wo_id": "WO-001", "asset_id": "P-201"}]

    def test_yaml_mapping_accepts_an_inline_dict(self) -> None:
        """A shuangan.yaml settings block carries the mapping as a plain dict."""
        from shuangan.connectors.cmms.generic_schema import GenericCmmsYamlConfig

        mapping = {
            "mapping": {
                "asset": {
                    "endpoint": {"method": "GET", "path": "/api/v1/machines"},
                    "fields": {"id": {"source": "machine_code"}, "name": {"source": "label"}},
                }
            }
        }
        conn = GenericCmmsConnector(url="https://cmms.example.com", yaml_mapping=mapping)
        assert isinstance(conn._yaml_mapping, GenericCmmsYamlConfig)
        mapped = conn._apply_yaml_mapping("assets", {"machine_code": "P-9", "label": "Pump 9"})
        assert mapped["id"] == "P-9"
        assert mapped["name"] == "Pump 9"

    def test_invalid_inline_yaml_mapping_is_a_config_error(self) -> None:
        from shuangan.exceptions import ConnectorConfigError

        with pytest.raises(ConnectorConfigError, match="GenericCmmsYamlConfig"):
            GenericCmmsConnector(url="https://cmms.example.com", yaml_mapping={"mapping": {}})

    @pytest.mark.asyncio
    async def test_persist_skipped_with_yaml_mapping(self, sample_data_dir: Path) -> None:
        """The yaml_mapping branch of the persist skip-guard also suppresses
        write-back (parity with the schema_mapping path)."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        conn._yaml_mapping = object()  # simulate a configured YAML mapping
        wof = sample_data_dir / "work_orders.json"
        before = wof.read_text(encoding="utf-8")
        await conn.create_work_order(
            WorkOrder(id="WO-Y", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="x")
        )
        assert wof.read_text(encoding="utf-8") == before

    @pytest.mark.asyncio
    async def test_create_persists_full_fidelity_roundtrip(self, sample_data_dir: Path) -> None:
        """All WorkOrder fields — not just the scalar core — survive a
        write→fresh-connector→reload cycle, and timestamps are not reset."""
        from shuangan.domain.work_order import SparePartRequirement

        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wo = WorkOrder(
            id="WO-RT",
            type=WorkOrderType.CORRECTIVE,
            priority=Priority.HIGH,
            asset_id="P-201",
            description="bearing",
            assigned_to="Mario",
            estimated_duration_hours=2.5,
            requested_skills=["mechanical"],
            spare_parts=[SparePartRequirement(sku="SKF-6310", qty=2)],
            metadata={"shift": "night"},
        )
        created = await conn.create_work_order(wo)

        conn2 = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn2.connect()
        r = await conn2.get_work_order("WO-RT")
        assert r is not None
        assert r.assigned_to == "Mario"
        assert r.estimated_duration_hours == 2.5
        assert r.requested_skills == ["mechanical"]
        assert len(r.spare_parts) == 1
        assert r.spare_parts[0].sku == "SKF-6310"
        assert r.metadata == {"shift": "night"}
        assert r.created_at == created.created_at  # preserved, not reset to now()

    @pytest.mark.asyncio
    async def test_persist_atomic_on_failure(
        self, sample_data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """If serialization/write fails mid-persist, the original
        work_orders.json is left intact (temp-write + atomic replace)."""
        import shuangan.connectors.cmms.generic as gmod

        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wof = sample_data_dir / "work_orders.json"
        before = wof.read_text(encoding="utf-8")

        def _boom(*_a: object, **_k: object) -> str:
            raise RuntimeError("disk full")

        monkeypatch.setattr(gmod.json, "dumps", _boom)
        with pytest.raises(RuntimeError):
            await conn.create_work_order(
                WorkOrder(
                    id="WO-CRASH", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="x"
                )
            )
        assert wof.read_text(encoding="utf-8") == before  # not truncated
        # In-memory list is rolled back too — no memory/disk divergence and the
        # idempotency guard will not return a WO that was never durably stored.
        assert all(w.id != "WO-CRASH" for w in await conn.read_work_orders())

    @pytest.mark.asyncio
    async def test_update_rolls_back_in_memory_on_persist_failure(
        self, sample_data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failed persist during update restores the in-memory work order to
        its pre-update state (no divergence from the on-disk version)."""
        import shuangan.connectors.cmms.generic as gmod

        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        original = await conn.get_work_order("WO-001")
        assert original is not None
        original_status = original.status

        def _boom(*_a: object, **_k: object) -> str:
            raise RuntimeError("disk full")

        monkeypatch.setattr(gmod.json, "dumps", _boom)
        with pytest.raises(RuntimeError):
            await conn.update_work_order("WO-001", status=WorkOrderStatus.ASSIGNED)

        # In-memory object reverted to its pre-update status.
        reverted = await conn.get_work_order("WO-001")
        assert reverted is not None
        assert reverted.status == original_status

    @pytest.mark.asyncio
    async def test_read_spare_parts(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        parts = await conn.read_spare_parts(asset_id="P-201")
        assert len(parts) == 1
        assert parts[0].sku == "SKF-6310"

    @pytest.mark.asyncio
    async def test_read_spare_parts_by_sku(self, sample_data_dir: Path) -> None:
        """Filter spare parts by SKU."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        parts = await conn.read_spare_parts(sku="FILTER-GA55")
        assert len(parts) == 1
        assert parts[0].name == "Air Filter GA55"

    @pytest.mark.asyncio
    async def test_read_spare_parts_no_match(self, sample_data_dir: Path) -> None:
        """Filter spare parts for nonexistent asset."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        parts = await conn.read_spare_parts(asset_id="NONEXISTENT")
        assert len(parts) == 0

    @pytest.mark.asyncio
    async def test_read_spare_parts_all(self, sample_data_dir: Path) -> None:
        """Read all spare parts without filters."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        parts = await conn.read_spare_parts()
        assert len(parts) == 2

    @pytest.mark.parametrize("name", ["asset_id", "sku"])
    @pytest.mark.parametrize(
        "value",
        [None, "  ", "\t", True, False, 1.5, 0.0, ["P-201"], {"id": "P-201"}, ("P-201",)],
        ids=[
            "unresolved",
            "blank",
            "tab",
            "true",
            "false",
            "float",
            "zero-float",
            "list",
            "dict",
            "tuple",
        ],
    )
    @pytest.mark.asyncio
    async def test_read_spare_parts_refuses_a_filter_that_is_not_an_id(
        self, sample_data_dir: Path, name: str, value: object
    ) -> None:
        """Not "no filter": that would list the whole inventory as the asset's parts."""
        from shuangan.exceptions import ConnectorUnsupportedFilterError

        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        with pytest.raises(ConnectorError) as exc_info:
            await conn.read_spare_parts(**{name: value})
        # A value no CMMS can match, not a filter this connector cannot apply.
        assert not isinstance(exc_info.value, ConnectorUnsupportedFilterError)
        assert str(exc_info.value) == (
            f"read_spare_parts: the {name} filter is not an ID; give a non-blank {name}, "
            f"or leave it out for no {name} filter"
        )

    @pytest.mark.asyncio
    async def test_read_spare_parts_matches_zero_as_an_id(self, tmp_path: Path) -> None:
        """A falsy ID is a filter, not "no filter"."""
        (tmp_path / "spare_parts.json").write_text(
            json.dumps(
                [
                    {"sku": "0", "name": "Shim", "compatible_assets": ["0"]},
                    {"sku": "SKF-6310", "name": "Bearing", "compatible_assets": ["P-201"]},
                ]
            )
        )
        conn = GenericCmmsConnector(data_dir=tmp_path)
        await conn.connect()
        assert [p.sku for p in await conn.read_spare_parts(asset_id=0)] == ["0"]  # type: ignore[arg-type]
        assert [p.sku for p in await conn.read_spare_parts(sku=0)] == ["0"]  # type: ignore[arg-type]

    @pytest.mark.asyncio
    async def test_read_spare_parts_matches_ids_exactly_and_both_filters_hold(
        self, sample_data_dir: Path
    ) -> None:
        """No normalization: case and surrounding spaces count, as they did before the check."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        assert await conn.read_spare_parts(asset_id=" P-201 ") == []
        assert await conn.read_spare_parts(sku="skf-6310") == []
        both = await conn.read_spare_parts(asset_id="P-201", sku="SKF-6310")
        assert [p.sku for p in both] == ["SKF-6310"]
        assert await conn.read_spare_parts(asset_id="P-201", sku="FILTER-GA55") == []

    @pytest.mark.asyncio
    async def test_read_spare_parts_matches_a_numeric_asset_id_as_text(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "spare_parts.json").write_text(
            json.dumps([{"sku": "SKF-6310", "name": "Bearing", "compatible_assets": ["96916"]}])
        )
        conn = GenericCmmsConnector(data_dir=tmp_path)
        await conn.connect()
        parts = await conn.read_spare_parts(asset_id=96916)  # type: ignore[arg-type]
        assert [p.sku for p in parts] == ["SKF-6310"]

    @pytest.mark.asyncio
    async def test_read_spare_parts_matches_a_numeric_sku_as_text(self, tmp_path: Path) -> None:
        (tmp_path / "spare_parts.json").write_text(
            json.dumps([{"sku": "6310", "name": "Bearing", "compatible_assets": ["P-201"]}])
        )
        conn = GenericCmmsConnector(data_dir=tmp_path)
        await conn.connect()
        parts = await conn.read_spare_parts(sku=6310)  # type: ignore[arg-type]
        assert [p.sku for p in parts] == ["6310"]

    @pytest.mark.asyncio
    async def test_read_maintenance_history(self, sample_data_dir: Path) -> None:
        """Maintenance history returns completed/closed WOs."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        # Default WOs are in "created" status, so history should be empty
        history = await conn.read_maintenance_history("P-201")
        assert len(history) == 0

    @pytest.mark.parametrize("asset_id", ["", "  ", None], ids=["empty", "blank", "unresolved"])
    @pytest.mark.asyncio
    async def test_read_maintenance_history_refuses_a_missing_asset_id(
        self, sample_data_dir: Path, asset_id: str | None
    ) -> None:
        """No asset ID is an error, as on the vendor connectors, not "no history"."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        with pytest.raises(
            ConnectorError, match=r"^read_maintenance_history requires an asset_id$"
        ):
            await conn.read_maintenance_history(asset_id)  # type: ignore[arg-type]

    @pytest.mark.asyncio
    async def test_read_maintenance_history_with_completed(self, sample_data_dir: Path) -> None:
        """Add a completed WO and verify it shows in maintenance history."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        from shuangan.domain.work_order import WorkOrderStatus

        wo = WorkOrder(
            id="WO-DONE",
            type=WorkOrderType.CORRECTIVE,
            priority=Priority.HIGH,
            asset_id="P-201",
            description="Completed bearing replacement",
        )
        # Transition through valid states to reach completed
        wo.transition_to(WorkOrderStatus.ASSIGNED)
        wo.transition_to(WorkOrderStatus.IN_PROGRESS)
        wo.transition_to(WorkOrderStatus.COMPLETED)
        await conn.create_work_order(wo)
        history = await conn.read_maintenance_history("P-201")
        assert len(history) == 1
        assert history[0].id == "WO-DONE"

    @pytest.mark.asyncio
    async def test_numeric_asset_id_matches_its_text(self, sample_data_dir: Path) -> None:
        """Asset IDs are stored as text; a number from model JSON matches them."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        from shuangan.domain.work_order import WorkOrderStatus

        wo = WorkOrder(
            id="WO-NUM",
            type=WorkOrderType.CORRECTIVE,
            priority=Priority.HIGH,
            asset_id="0",
            description="Completed repair",
        )
        wo.transition_to(WorkOrderStatus.ASSIGNED)
        wo.transition_to(WorkOrderStatus.IN_PROGRESS)
        wo.transition_to(WorkOrderStatus.COMPLETED)
        await conn.create_work_order(wo)
        history = await conn.read_maintenance_history(0)  # type: ignore[arg-type]
        assert [w.id for w in history] == ["WO-NUM"]

    @pytest.mark.asyncio
    async def test_not_connected_raises(self) -> None:
        conn = GenericCmmsConnector(data_dir="/tmp/nonexistent")
        with pytest.raises(ConnectorError, match="Not connected"):
            await conn.read_assets()

    @pytest.mark.asyncio
    async def test_connect_no_source_raises(self) -> None:
        conn = GenericCmmsConnector()
        with pytest.raises(ConnectorError, match="Either"):
            await conn.connect()

    @pytest.mark.asyncio
    async def test_schema_mapping(self, tmp_path: Path) -> None:
        """Test that schema mapping renames fields correctly."""
        cmms_dir = tmp_path / "mapped"
        cmms_dir.mkdir()
        assets = [{"equipment_id": "X-1", "equipment_name": "Mapped Asset"}]
        (cmms_dir / "assets.json").write_text(json.dumps(assets))

        mapping = {
            "assets": {
                "equipment_id": "id",
                "equipment_name": "name",
            },
        }
        conn = GenericCmmsConnector(data_dir=cmms_dir, schema_mapping=mapping)
        await conn.connect()
        result = await conn.read_assets()
        assert len(result) == 1
        assert result[0].id == "X-1"
        assert result[0].name == "Mapped Asset"

    @pytest.mark.asyncio
    async def test_get_work_order(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wo = await conn.get_work_order("WO-001")
        assert wo is not None
        assert wo.id == "WO-001"
        assert wo.description == "Bearing replacement"

    @pytest.mark.asyncio
    async def test_get_work_order_not_found(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wo = await conn.get_work_order("NONEXISTENT")
        assert wo is None

    @pytest.mark.asyncio
    async def test_update_work_order_status(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        updated = await conn.update_work_order("WO-001", status=WorkOrderStatus.ASSIGNED)
        assert updated.status == WorkOrderStatus.ASSIGNED

    @pytest.mark.asyncio
    async def test_update_work_order_description(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        updated = await conn.update_work_order("WO-001", description="Updated description")
        assert updated.description == "Updated description"

    @pytest.mark.asyncio
    async def test_update_work_order_assigned_to(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        updated = await conn.update_work_order("WO-001", assigned_to="Mario Rossi")
        assert updated.assigned_to == "Mario Rossi"

    @pytest.mark.asyncio
    async def test_update_work_order_not_found(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        with pytest.raises(ConnectorError, match="not found"):
            await conn.update_work_order("NONEXISTENT", description="Nope")

    @pytest.mark.asyncio
    async def test_close_work_order(self, sample_data_dir: Path) -> None:
        """Close requires the WO to be in COMPLETED state first."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        # Transition WO-001 through valid states to COMPLETED
        await conn.update_work_order("WO-001", status=WorkOrderStatus.ASSIGNED)
        await conn.update_work_order("WO-001", status=WorkOrderStatus.IN_PROGRESS)
        await conn.update_work_order("WO-001", status=WorkOrderStatus.COMPLETED)
        closed = await conn.close_work_order("WO-001")
        assert closed.status == WorkOrderStatus.CLOSED

    @pytest.mark.asyncio
    async def test_cancel_work_order(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        cancelled = await conn.cancel_work_order("WO-001")
        assert cancelled.status == WorkOrderStatus.CANCELLED

    @pytest.mark.asyncio
    async def test_close_work_order_invalid_transition(self, sample_data_dir: Path) -> None:
        """Cannot close a WO directly from CREATED status."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        with pytest.raises(ConnectorError, match="Cannot transition"):
            await conn.close_work_order("WO-001")

    @pytest.mark.asyncio
    async def test_read_maintenance_plans(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        plans = await conn.read_maintenance_plans()
        assert len(plans) == 2
        assert plans[0].id == "MP-001"
        assert plans[0].name == "Quarterly Bearing Inspection"
        assert plans[0].interval.months == 3

    @pytest.mark.asyncio
    async def test_read_maintenance_plans_no_file(self, tmp_path: Path) -> None:
        """Without maintenance_plans.json, returns empty list."""
        cmms_dir = tmp_path / "empty_cmms"
        cmms_dir.mkdir()
        conn = GenericCmmsConnector(data_dir=cmms_dir)
        await conn.connect()
        plans = await conn.read_maintenance_plans()
        assert plans == []


class _OverlapDetectingWorkOrderFile:
    """Wraps the writes of ``work_orders.json`` and records two at once.

    Local mode writes the file through a temp sibling: ``write_text`` on
    ``work_orders.json.tmp``, then ``replace`` onto ``work_orders.json``. Each
    call uses the temp file from start to end. The first call of the method
    named by ``hold`` waits for ``release`` instead, with ``held`` set while it
    waits, so a test can act while that write is mid-flight on its worker
    thread; set ``fail`` before releasing it to make that call raise instead of
    running. Calls on any other path run untouched.
    """

    _TEMP_FILE = "work_orders.json.tmp"

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.hold = ""
        self.held = threading.Event()
        self.release = threading.Event()
        self.fail: Exception | None = None
        self.max_users = 0
        self._users = 0
        self._state = threading.Condition()
        for name in ("write_text", "replace"):
            monkeypatch.setattr(Path, name, self._wrap(name, getattr(Path, name)))

    def wait_idle(self, timeout: float) -> bool:
        """Wait until no write of the file is running, on any thread."""
        with self._state:
            return self._state.wait_for(lambda: self._users == 0, timeout)

    def _wrap(self, name: str, func: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(path: Path, *args: Any, **kwargs: Any) -> Any:
            if path.name != self._TEMP_FILE:
                return func(path, *args, **kwargs)
            with self._state:
                self._users += 1
                self.max_users = max(self.max_users, self._users)
                hold = name == self.hold and not self.held.is_set()
                if hold:
                    self.held.set()
            try:
                if hold:
                    self.release.wait(timeout=5)
                    if self.fail is not None:
                        raise self.fail
                return func(path, *args, **kwargs)
            finally:
                with self._state:
                    self._users -= 1
                    self._state.notify_all()

        return wrapper


@pytest.fixture()
def work_order_file(monkeypatch: pytest.MonkeyPatch) -> Iterator[_OverlapDetectingWorkOrderFile]:
    """The double, released at teardown: a call that a failing test left held
    would otherwise resume later, inside the next test's wrappers."""
    double = _OverlapDetectingWorkOrderFile(monkeypatch)
    yield double
    double.release.set()
    assert double.wait_idle(5)


def _on_disk(data_dir: Path) -> list[tuple[str, str]]:
    """The ``(id, description)`` of each work order in ``work_orders.json``."""
    stored = json.loads((data_dir / "work_orders.json").read_text(encoding="utf-8"))
    return [(wo["id"], wo["description"]) for wo in stored]


class TestLocalWritesTakeTurns:
    """Local-mode writes use ``work_orders.json`` one at a time, whatever
    happens to their callers: cancelling a caller cannot stop its write's
    worker thread."""

    @pytest.mark.asyncio
    async def test_a_cancelled_create_holds_the_file_until_its_write_ends(
        self, sample_data_dir: Path, work_order_file: _OverlapDetectingWorkOrderFile
    ) -> None:
        """The same-ID retry waits for the abandoned write, then finds the work
        order stored, instead of answering from a record that never reached
        the file."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        wo = WorkOrder(
            id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="new"
        )

        first = asyncio.create_task(conn.create_work_order(wo))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)  # the write is running
        first.cancel()  # an MCP request cancellation, a workflow step timeout
        with pytest.raises(asyncio.CancelledError):
            await first
        retry = asyncio.create_task(conn.create_work_order(wo))
        await asyncio.sleep(0.05)
        work_order_file.release.set()
        assert (await retry).description == "new"
        assert await asyncio.to_thread(work_order_file.wait_idle, 5)

        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)] == ["WO-001", "WO-002", "WO-003"]
        assert work_order_file.max_users == 1
        assert not (sample_data_dir / "work_orders.json.tmp").exists()
        assert [w.id for w in await conn.read_work_orders()] == ["WO-001", "WO-002", "WO-003"]

    @pytest.mark.asyncio
    async def test_a_cancelled_update_holds_the_file_until_its_write_ends(
        self, sample_data_dir: Path, work_order_file: _OverlapDetectingWorkOrderFile
    ) -> None:
        """The next write waits for the abandoned one instead of writing the
        same temp file alongside it."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        new = WorkOrder(
            id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="new"
        )

        update = asyncio.create_task(conn.update_work_order("WO-001", description="changed"))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        update.cancel()
        with pytest.raises(asyncio.CancelledError):
            await update
        create = asyncio.create_task(conn.create_work_order(new))
        await asyncio.sleep(0.05)
        work_order_file.release.set()
        await create
        assert await asyncio.to_thread(work_order_file.wait_idle, 5)

        expected = [("WO-001", "changed"), ("WO-002", "Filter replacement"), ("WO-003", "new")]
        assert _on_disk(sample_data_dir) == expected
        assert work_order_file.max_users == 1
        assert not (sample_data_dir / "work_orders.json.tmp").exists()
        assert [(w.id, w.description) for w in await conn.read_work_orders()] == expected

    @pytest.mark.asyncio
    async def test_a_cancelled_update_whose_write_fails_leaves_the_store_as_it_was(
        self, sample_data_dir: Path, work_order_file: _OverlapDetectingWorkOrderFile
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"

        update = asyncio.create_task(conn.update_work_order("WO-001", description="changed"))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        update.cancel()
        with pytest.raises(asyncio.CancelledError):
            await update
        work_order_file.fail = PermissionError("work_orders.json open in another program")
        work_order_file.release.set()
        assert await asyncio.to_thread(work_order_file.wait_idle, 5)

        expected = [("WO-001", "Bearing replacement"), ("WO-002", "Filter replacement")]
        assert _on_disk(sample_data_dir) == expected
        assert [(w.id, w.description) for w in await conn.read_work_orders()] == expected

    @pytest.mark.asyncio
    async def test_a_write_that_ends_after_its_caller_was_cancelled_is_read_back(
        self,
        sample_data_dir: Path,
        work_order_file: _OverlapDetectingWorkOrderFile,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The in-memory work orders and the log are updated by the write
        itself, not by its caller, so reads match the file without waiting for
        another write, and the write is logged."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        log = MagicMock()
        monkeypatch.setattr(generic, "logger", log)
        wo = WorkOrder(id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201")

        first = asyncio.create_task(conn.create_work_order(wo))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        work_order_file.release.set()
        await conn._run_on_file_thread(lambda: None)  # the write has finished

        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)] == ["WO-001", "WO-002", "WO-003"]
        assert [w.id for w in await conn.read_work_orders()] == ["WO-001", "WO-002", "WO-003"]
        assert [c.args[0] for c in log.info.call_args_list] == ["work_order_created"]

    @pytest.mark.asyncio
    async def test_concurrent_writes_take_turns(
        self, sample_data_dir: Path, work_order_file: _OverlapDetectingWorkOrderFile
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()

        await asyncio.gather(
            *(
                conn.create_work_order(
                    WorkOrder(id=f"WO-00{n}", type=WorkOrderType.CORRECTIVE, asset_id="P-201")
                )
                for n in (3, 4, 5)
            ),
            conn.update_work_order("WO-001", description="changed"),
        )

        on_disk = _on_disk(sample_data_dir)
        assert [wo_id for wo_id, _ in on_disk] == [
            "WO-001",
            "WO-002",
            "WO-003",
            "WO-004",
            "WO-005",
        ]
        assert on_disk[0] == ("WO-001", "changed")
        assert work_order_file.max_users == 1

    @pytest.mark.asyncio
    async def test_a_write_cancelled_before_its_turn_never_runs(
        self, sample_data_dir: Path, work_order_file: _OverlapDetectingWorkOrderFile
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        wo_3, wo_4 = (
            WorkOrder(id=wo_id, type=WorkOrderType.CORRECTIVE, asset_id="P-201")
            for wo_id in ("WO-003", "WO-004")
        )

        first = asyncio.create_task(conn.create_work_order(wo_3))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        waiting = asyncio.create_task(conn.create_work_order(wo_4))
        await asyncio.sleep(0.05)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        work_order_file.release.set()
        await first
        assert await asyncio.to_thread(work_order_file.wait_idle, 5)

        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)] == ["WO-001", "WO-002", "WO-003"]
        assert [w.id for w in await conn.read_work_orders()] == ["WO-001", "WO-002", "WO-003"]

    @pytest.mark.asyncio
    async def test_disconnect_waits_for_a_write_in_flight(
        self, sample_data_dir: Path, work_order_file: _OverlapDetectingWorkOrderFile
    ) -> None:
        """Once disconnect() returns, the connector is not writing to the file,
        and the write it waited for still returns its result."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"

        update = asyncio.create_task(conn.update_work_order("WO-001", description="changed"))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        disconnecting = asyncio.create_task(conn.disconnect())
        await asyncio.sleep(0.05)
        assert not disconnecting.done()
        work_order_file.release.set()
        await disconnecting

        assert work_order_file.wait_idle(0)
        assert (await update).description == "changed"
        assert _on_disk(sample_data_dir)[0] == ("WO-001", "changed")

    @pytest.mark.asyncio
    async def test_disconnect_stops_waiting_for_a_stuck_write(
        self,
        sample_data_dir: Path,
        work_order_file: _OverlapDetectingWorkOrderFile,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        monkeypatch.setattr(generic, "_DISCONNECT_WAIT_SEC", 0.05)
        log = MagicMock()
        monkeypatch.setattr(generic, "logger", log)

        update = asyncio.create_task(conn.update_work_order("WO-001", description="changed"))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        await conn.disconnect()  # returns while the write is still held

        assert [c.args[0] for c in log.warning.call_args_list] == ["write_still_running"]
        with pytest.raises(ConnectorError, match="Not connected"):
            await conn.read_work_orders()
        work_order_file.release.set()
        assert (await update).description == "changed"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("call", "logged"),
        [
            pytest.param(
                lambda conn: conn.update_work_order("WO-001", description="changed"),
                {"operation": "update_work_order", "work_order_id": "WO-001"},
                id="update",
            ),
            pytest.param(
                lambda conn: conn.create_work_order(
                    WorkOrder(id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201")
                ),
                {"operation": "create_work_order", "work_order_id": "WO-003", "asset_id": "P-201"},
                id="create",
            ),
        ],
    )
    async def test_a_write_that_fails_after_its_caller_was_cancelled_is_logged(
        self,
        sample_data_dir: Path,
        work_order_file: _OverlapDetectingWorkOrderFile,
        monkeypatch: pytest.MonkeyPatch,
        call: Callable[[GenericCmmsConnector], Any],
        logged: dict[str, str],
    ) -> None:
        """Nobody reads that write's outcome any more, so its failure is logged
        where it happens, with what identifies the write."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        log = MagicMock()
        monkeypatch.setattr(generic, "logger", log)

        task = asyncio.create_task(call(conn))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        work_order_file.fail = PermissionError("work_orders.json open in another program")
        work_order_file.release.set()
        await conn._run_on_file_thread(lambda: None)  # the write has failed

        log.error.assert_called_once_with(
            "failed_after_cancel",
            connector="GenericCmmsConnector",
            **logged,
            error_type="ConnectorLockedError",
            error=ANY,
        )

    @pytest.mark.asyncio
    async def test_a_connect_that_fails_after_its_caller_was_cancelled_is_logged(
        self, sample_data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        reading, release = threading.Event(), threading.Event()
        real_read_text = Path.read_text

        def read_text(path: Path, *args: Any, **kwargs: Any) -> str:
            if path.name == "assets.json" and not reading.is_set():
                reading.set()
                release.wait(5)
                raise PermissionError("assets.json open in another program")
            return real_read_text(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", read_text)
        log = MagicMock()
        monkeypatch.setattr(generic, "logger", log)

        task = asyncio.create_task(conn.connect())
        assert await asyncio.to_thread(reading.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        release.set()
        await conn._run_on_file_thread(lambda: None)  # the load has failed

        log.error.assert_called_once_with(
            "failed_after_cancel",
            connector="GenericCmmsConnector",
            operation="connect",
            error_type="PermissionError",
            error=ANY,
        )

    @pytest.mark.asyncio
    async def test_a_failure_its_caller_receives_is_not_logged_again(
        self,
        sample_data_dir: Path,
        work_order_file: _OverlapDetectingWorkOrderFile,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        work_order_file.fail = PermissionError("work_orders.json open in another program")
        work_order_file.release.set()
        log = MagicMock()
        monkeypatch.setattr(generic, "logger", log)

        with pytest.raises(ConnectorLockedError):
            await conn.update_work_order("WO-001", description="changed")

        log.error.assert_not_called()

    @pytest.mark.asyncio
    async def test_connect_reads_the_files_after_a_write_in_flight(
        self, sample_data_dir: Path, work_order_file: _OverlapDetectingWorkOrderFile
    ) -> None:
        """connect() reads on the file thread too, after the write still
        running, instead of beside it, and reads that write's result."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        work_order_file.hold = "write_text"
        wo = WorkOrder(id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201")

        first = asyncio.create_task(conn.create_work_order(wo))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        reconnecting = asyncio.create_task(conn.connect())
        await asyncio.sleep(0.05)
        assert not reconnecting.done()
        work_order_file.release.set()
        await reconnecting

        assert [w.id for w in await conn.read_work_orders()] == ["WO-001", "WO-002", "WO-003"]


_HOLD_LOCK_IN_ANOTHER_PROCESS = """\
import sys
from pathlib import Path

from shuangan.connectors.cmms import generic

with generic._write_lock(Path(sys.argv[1])):
    print("locked", flush=True)
    sys.stdin.readline()
"""


@contextmanager
def _lock_held_by_another_process(work_orders: Path) -> Iterator[subprocess.Popen[str]]:
    """A Python process that holds the write lock of ``work_orders`` until its
    stdin is closed or it is killed."""
    src = Path(generic.__file__).resolve().parents[3]
    process = subprocess.Popen(
        [sys.executable, "-c", _HOLD_LOCK_IN_ANOTHER_PROCESS, str(work_orders)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, "PYTHONPATH": str(src)},
    )
    # A child that never prints (stuck importing, say) is killed, so the read
    # below ends with "" and the test fails instead of hanging.
    watchdog = threading.Timer(30, process.kill)
    watchdog.start()
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "locked"
        watchdog.cancel()
        yield process
    finally:
        watchdog.cancel()
        if process.poll() is None:
            process.kill()
        process.wait(10)
        for pipe in (process.stdin, process.stdout):
            if pipe is not None:
                pipe.close()


class TestWritersOnOneDataDirTakeTurns:
    """Connectors on one ``data_dir``, in one process or in several, write
    ``work_orders.json`` one at a time, holding a lock on
    ``work_orders.json.lock`` from the re-read to the replace: no acknowledged
    write is lost, and a writer that cannot get the lock in time fails before
    writing anything."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("first_write", "first_on_disk"),
        [
            pytest.param(
                lambda conn: conn.create_work_order(
                    WorkOrder(
                        id="WO-A", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="a"
                    )
                ),
                ("WO-A", "a"),
                id="create",
            ),
            pytest.param(
                lambda conn: conn.update_work_order("WO-001", description="changed"),
                ("WO-001", "changed"),
                id="update",
            ),
        ],
    )
    async def test_a_write_waits_for_another_connectors_write_and_keeps_it(
        self,
        sample_data_dir: Path,
        work_order_file: _OverlapDetectingWorkOrderFile,
        first_write: Callable[[GenericCmmsConnector], Any],
        first_on_disk: tuple[str, str],
    ) -> None:
        """Both writes are acknowledged and both reach the file. Without the
        lock, the second write re-read the file before the first replaced it
        and wrote the shared temp file beside it, so one acknowledged work
        order was lost."""
        first_conn = GenericCmmsConnector(data_dir=sample_data_dir)
        second_conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await first_conn.connect()
        await second_conn.connect()
        work_order_file.hold = "replace"  # the first write is about to replace the file
        wo_b = WorkOrder(
            id="WO-B", type=WorkOrderType.CORRECTIVE, asset_id="P-201", description="b"
        )

        first = asyncio.create_task(first_write(first_conn))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        second = asyncio.create_task(second_conn.create_work_order(wo_b))
        await asyncio.sleep(0.2)
        assert not second.done()  # waiting for the lock, not writing
        work_order_file.release.set()
        await first
        assert (await second).id == "WO-B"

        on_disk = _on_disk(sample_data_dir)
        assert first_on_disk in on_disk
        assert ("WO-B", "b") in on_disk
        assert work_order_file.max_users == 1
        assert not (sample_data_dir / "work_orders.json.tmp").exists()
        assert first_on_disk in [
            (w.id, w.description) for w in await second_conn.read_work_orders()
        ]

    @pytest.mark.asyncio
    async def test_a_write_that_cannot_get_the_lock_in_time_fails_and_writes_nothing(
        self,
        sample_data_dir: Path,
        work_order_file: _OverlapDetectingWorkOrderFile,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(generic, "_LOCK_WAIT_SEC", 0.1)
        first_conn = GenericCmmsConnector(data_dir=sample_data_dir)
        second_conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await first_conn.connect()
        await second_conn.connect()
        work_order_file.hold = "replace"
        wo_a, wo_b = (
            WorkOrder(id=wo_id, type=WorkOrderType.CORRECTIVE, asset_id="P-201")
            for wo_id in ("WO-A", "WO-B")
        )

        first = asyncio.create_task(first_conn.create_work_order(wo_a))
        assert await asyncio.to_thread(work_order_file.held.wait, 5)
        with pytest.raises(ConnectorLockedError, match=r"work_orders\.json.*nothing was written"):
            await second_conn.create_work_order(wo_b)
        work_order_file.release.set()
        await first

        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)] == ["WO-001", "WO-002", "WO-A"]
        assert await second_conn.get_work_order("WO-B") is None
        await second_conn.create_work_order(wo_b)  # the caller's own retry, once the lock is free
        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)][-2:] == ["WO-A", "WO-B"]

    @pytest.mark.asyncio
    async def test_a_write_waits_for_a_writer_in_another_process(
        self, sample_data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        wo = WorkOrder(id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201")

        with _lock_held_by_another_process(sample_data_dir / "work_orders.json") as holder:
            monkeypatch.setattr(generic, "_LOCK_WAIT_SEC", 0.2)
            with pytest.raises(ConnectorLockedError):
                await conn.create_work_order(wo)
            monkeypatch.setattr(generic, "_LOCK_WAIT_SEC", 10.0)
            writing = asyncio.create_task(conn.create_work_order(wo))
            await asyncio.sleep(0.2)
            assert not writing.done()
            assert holder.stdin is not None
            holder.stdin.close()  # the other process releases the lock and ends
            await writing

        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)] == ["WO-001", "WO-002", "WO-003"]

    @pytest.mark.asyncio
    async def test_the_lock_of_a_process_that_died_is_released(
        self, sample_data_dir: Path
    ) -> None:
        """No stale-lock policy is needed: the operating system releases the
        lock of a process that ends, however it ends."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()

        with _lock_held_by_another_process(sample_data_dir / "work_orders.json") as holder:
            holder.kill()
            holder.wait(10)
            await conn.create_work_order(
                WorkOrder(id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201")
            )

        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)] == ["WO-001", "WO-002", "WO-003"]

    @pytest.mark.asyncio
    async def test_a_write_whose_lock_release_fails_is_still_reported_as_written(
        self, sample_data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The file is already replaced by then, and closing the lock file
        releases the lock anyway, so the next write gets it."""

        def fail_to_unlock(_fd: int) -> None:
            raise OSError(errno.EIO, "Input/output error")

        monkeypatch.setattr(generic, "_unlock", fail_to_unlock)
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()

        for wo_id in ("WO-003", "WO-004"):
            await conn.create_work_order(
                WorkOrder(id=wo_id, type=WorkOrderType.CORRECTIVE, asset_id="P-201")
            )

        assert [wo_id for wo_id, _ in _on_disk(sample_data_dir)][-2:] == ["WO-003", "WO-004"]

    @pytest.mark.asyncio
    async def test_a_write_kept_in_memory_takes_no_lock(self, tmp_path: Path) -> None:
        """Mapped local files are never written back, so writes to them neither
        wait for the lock nor create its file."""
        cmms_dir = tmp_path / "mapped"
        cmms_dir.mkdir()
        (cmms_dir / "work_orders.json").write_text(
            json.dumps([{"wo_id": "WO-001", "asset_id": "P-201"}])
        )
        conn = GenericCmmsConnector(
            data_dir=cmms_dir, schema_mapping={"work_orders": {"wo_id": "id"}}
        )
        await conn.connect()

        await conn.create_work_order(
            WorkOrder(id="WO-NEW", type=WorkOrderType.CORRECTIVE, asset_id="P-201")
        )
        await conn.update_work_order("WO-NEW", description="changed")

        assert [p.name for p in cmms_dir.iterdir()] == ["work_orders.json"]

    @pytest.mark.asyncio
    async def test_a_sandboxed_write_leaves_the_data_dir_untouched(
        self, sample_data_dir: Path
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        before = {p.name: p.read_bytes() for p in sample_data_dir.iterdir()}

        set_sandbox_mode(True)
        try:
            with pytest.raises(SandboxViolationError):
                await conn.create_work_order(
                    WorkOrder(id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201")
                )
            with pytest.raises(SandboxViolationError):
                await conn.update_work_order("WO-001", description="changed")
        finally:
            set_sandbox_mode(False)

        assert {p.name: p.read_bytes() for p in sample_data_dir.iterdir()} == before


class TestLocalWriteErrors:
    """A local write that the operating system refuses raises
    ``ConnectorError``, naming the file but not its path, and changes nothing
    on disk or in memory."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("hold", "error", "raised", "message"),
        [
            pytest.param(
                "write_text",
                PermissionError(
                    errno.EACCES, "Access is denied", "/srv/plant-7/work_orders.json.tmp"
                ),
                ConnectorLockedError,
                "Cannot write work_orders.json: it is open in another program, "
                "or this process lacks write permission",
                id="temp-file-refused",
            ),
            pytest.param(
                "replace",
                PermissionError(
                    errno.EACCES, "Access is denied", "/srv/plant-7/work_orders.json.tmp"
                ),
                ConnectorLockedError,
                "Cannot write work_orders.json: it is open in another program, "
                "or this process lacks write permission",
                id="replace-refused",
            ),
            pytest.param(
                "write_text",
                OSError(
                    errno.ENOSPC, "No space left on device", "/srv/plant-7/work_orders.json.tmp"
                ),
                ConnectorError,
                "Could not write work_orders.json (OSError)",
                id="disk-full",
            ),
        ],
    )
    async def test_a_write_the_os_refuses_raises_connector_error_and_changes_nothing(
        self,
        sample_data_dir: Path,
        work_order_file: _OverlapDetectingWorkOrderFile,
        hold: str,
        error: OSError,
        raised: type[ConnectorError],
        message: str,
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        before = (sample_data_dir / "work_orders.json").read_bytes()
        work_order_file.hold = hold
        work_order_file.fail = error
        work_order_file.release.set()

        with pytest.raises(ConnectorError) as info:
            await conn.update_work_order("WO-001", description="changed")

        assert type(info.value) is raised
        assert str(info.value) == message
        assert "plant-7" not in str(info.value)
        assert (sample_data_dir / "work_orders.json").read_bytes() == before
        assert not (sample_data_dir / "work_orders.json.tmp").exists()
        stored = await conn.get_work_order("WO-001")
        assert stored is not None
        assert stored.description == "Bearing replacement"

    @pytest.mark.asyncio
    async def test_a_write_that_cannot_read_the_file_for_lack_of_permission_is_locked_out(
        self, sample_data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A permission error maps to ConnectorLockedError at the re-read as at
        the write (on Windows: the file open in a program that denies reading)."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        before = (sample_data_dir / "work_orders.json").read_bytes()
        real_read_text = Path.read_text

        def refuse(path: Path, *args: Any, **kwargs: Any) -> str:
            if path.name == "work_orders.json":
                raise PermissionError(errno.EACCES, "Access is denied", "/srv/plant-7/x")
            return real_read_text(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", refuse)
        with pytest.raises(ConnectorLockedError) as info:
            await conn.update_work_order("WO-001", description="changed")

        assert str(info.value) == (
            "Cannot write work_orders.json: it is open in another program, "
            "or this process lacks write permission"
        )
        monkeypatch.undo()
        assert (sample_data_dir / "work_orders.json").read_bytes() == before

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "raised", "message"),
        [
            pytest.param(
                PermissionError(errno.EACCES, "Access is denied", "/srv/plant-7/x.lock"),
                ConnectorLockedError,
                "Cannot write work_orders.json: it is open in another program, "
                "or this process lacks write permission",
                id="no-permission",
            ),
            pytest.param(
                OSError(errno.EMFILE, "Too many open files", "/srv/plant-7/x.lock"),
                ConnectorError,
                "Could not lock work_orders.json for writing (OSError); nothing was written",
                id="other",
            ),
        ],
    )
    async def test_a_write_that_cannot_open_the_lock_file_writes_nothing(
        self,
        sample_data_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        error: OSError,
        raised: type[ConnectorError],
        message: str,
    ) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        before = (sample_data_dir / "work_orders.json").read_bytes()
        real_open = os.open

        def refuse_lock_file(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
            if Path(path).name == "work_orders.json.lock":
                raise error
            return real_open(path, flags, *args, **kwargs)

        monkeypatch.setattr(os, "open", refuse_lock_file)
        with pytest.raises(ConnectorError) as info:
            await conn.create_work_order(
                WorkOrder(id="WO-003", type=WorkOrderType.CORRECTIVE, asset_id="P-201")
            )

        assert type(info.value) is raised
        assert str(info.value) == message
        assert (sample_data_dir / "work_orders.json").read_bytes() == before
        assert await conn.get_work_order("WO-003") is None

    @pytest.mark.asyncio
    async def test_a_lock_the_os_refuses_is_not_waited_out(
        self, sample_data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An error other than another writer holding the lock (a file system
        without locks) fails at once."""

        def refuse(_fd: int) -> bool:
            raise OSError(errno.ENOLCK, "No locks available")

        monkeypatch.setattr(generic, "_try_lock", refuse)
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        before = (sample_data_dir / "work_orders.json").read_bytes()

        with pytest.raises(ConnectorError) as info:
            await conn.update_work_order("WO-001", description="changed")

        assert str(info.value) == (
            "Could not lock work_orders.json for writing (OSError); nothing was written"
        )
        assert (sample_data_dir / "work_orders.json").read_bytes() == before

    @pytest.mark.skipif(sys.platform != "win32", reason="the Windows lock primitive")
    def test_a_windows_lock_error_other_than_contention_is_raised(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def locking(_fd: int, _mode: int, _nbytes: int) -> None:
            raise OSError(errno.EBADF, "Bad file descriptor")

        monkeypatch.setattr(generic.msvcrt, "locking", locking)  # type: ignore[attr-defined]
        fd = os.open(tmp_path / "work_orders.json.lock", os.O_RDWR | os.O_CREAT)
        try:
            with pytest.raises(OSError, match="Bad file descriptor"):
                generic._try_lock(fd)
        finally:
            os.close(fd)


class TestDynamicCapabilities:
    """Test that capabilities are computed dynamically based on config."""

    def test_local_mode_includes_all_capabilities(self, sample_data_dir: Path) -> None:
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        caps = conn.capabilities
        assert "read_assets" in caps
        assert "update_work_order" in caps
        assert "close_work_order" in caps
        assert "cancel_work_order" in caps
        assert "get_work_order" in caps
        assert "read_maintenance_plans" in caps
        assert "read_spare_parts" in caps
        assert "read_maintenance_history" in caps

    def test_rest_mode_base_only(self) -> None:
        conn = GenericCmmsConnector(url="http://example.com/api", api_key="k")
        caps = conn.capabilities
        assert "read_assets" in caps
        assert "create_work_order" in caps
        assert "update_work_order" not in caps
        assert "get_work_order" not in caps
        assert "read_maintenance_plans" not in caps
        # No REST source for these reads without their endpoints: declaring
        # them would offer tools that answer every call with an empty list.
        assert "read_spare_parts" not in caps
        assert "read_maintenance_history" not in caps

    @pytest.mark.parametrize(
        ("endpoint", "absent"),
        [
            ("read_spare_parts", "read_maintenance_history"),
            ("read_maintenance_history", "read_spare_parts"),
        ],
    )
    def test_rest_mode_read_endpoint_declares_only_its_capability(
        self, endpoint: str, absent: str
    ) -> None:
        conn = GenericCmmsConnector(
            url="http://example.com/api",
            api_key="k",
            endpoints={endpoint: {"path": "anything"}},
        )
        caps = conn.capabilities
        assert endpoint in caps
        assert absent not in caps

    def test_rest_mode_with_endpoints(self) -> None:
        conn = GenericCmmsConnector(
            url="http://example.com/api",
            api_key="k",
            endpoints={
                "update_work_order": {"path": "work-orders/{id}", "method": "PATCH"},
                "read_maintenance_plans": {"path": "maintenance-plans"},
            },
        )
        caps = conn.capabilities
        assert "update_work_order" in caps
        assert "close_work_order" in caps  # derived from update_work_order
        assert "cancel_work_order" in caps
        assert "read_maintenance_plans" in caps
        assert "get_work_order" not in caps  # not configured

    def test_rest_mode_partial_config(self) -> None:
        conn = GenericCmmsConnector(
            url="http://example.com/api",
            api_key="k",
            endpoints={
                "get_work_order": {"path": "work-orders/{id}"},
            },
        )
        caps = conn.capabilities
        assert "get_work_order" in caps
        assert "update_work_order" not in caps
        assert "read_maintenance_plans" not in caps

    def test_capabilities_still_accessible_on_instance(self) -> None:
        """Backward compat: capabilities is accessible as a property."""
        conn = GenericCmmsConnector()
        assert "read_assets" in conn.capabilities
        assert "create_work_order" in conn.capabilities

    def test_failure_modes_capability_declared_with_local_file(
        self, sample_data_dir: Path
    ) -> None:
        """READ_FAILURE_MODES appears only when failure_modes.json exists."""
        modes = [
            {
                "code": "BEAR-WEAR-01",
                "name": "Bearing Wear",
                "category": "mechanical",
                "typical_indicators": ["vibration_velocity_mm_s"],
            }
        ]
        (sample_data_dir / "failure_modes.json").write_text(json.dumps(modes), encoding="utf-8")
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        assert "read_failure_modes" in conn.capabilities

    def test_failure_modes_capability_absent_without_local_file(
        self, sample_data_dir: Path
    ) -> None:
        """Local mode alone does not declare the capability — the source must exist."""
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        assert "read_failure_modes" not in conn.capabilities

    def test_failure_modes_capability_never_declared_in_rest_mode(self) -> None:
        """REST mode never declares the capability — no REST fetch exists.

        Declaring a source the read path cannot serve would make the
        capability harvest an empty catalog forever (declared-but-empty
        false signal). Even a configured endpoint key does not declare it
        until a REST read is implemented.
        """
        bare = GenericCmmsConnector(url="http://example.com/api", api_key="k")
        assert "read_failure_modes" not in bare.capabilities
        configured = GenericCmmsConnector(
            url="http://example.com/api",
            api_key="k",
            endpoints={"read_failure_modes": {"path": "failure-modes"}},
        )
        assert "read_failure_modes" not in configured.capabilities

    @pytest.mark.asyncio
    async def test_failure_modes_harvested_after_connect(self, sample_data_dir: Path) -> None:
        """The declared capability is backed by the public read method."""
        modes = [
            {
                "code": "BEAR-WEAR-01",
                "name": "Bearing Wear",
                "category": "mechanical",
                "typical_indicators": ["vibration_velocity_mm_s"],
            },
            {
                "code": "SEAL-LEAK-01",
                "name": "Mechanical Seal Leakage",
                "category": "mechanical",
                "typical_indicators": ["seal_pressure_bar"],
            },
        ]
        (sample_data_dir / "failure_modes.json").write_text(json.dumps(modes), encoding="utf-8")
        conn = GenericCmmsConnector(data_dir=sample_data_dir)
        await conn.connect()
        harvested = await conn.read_failure_modes()
        assert [fm.code for fm in harvested] == ["BEAR-WEAR-01", "SEAL-LEAK-01"]


class TestGenericCmmsConnectorRest:
    """Pre-connect validation for REST mode.

    The full REST path (real HTTP via httpx) is covered in
    ``tests/integration/test_generic_cmms_rest.py`` using ``pytest-httpx``.
    This class keeps only the tests that don't need a mock server.
    """

    @pytest.mark.asyncio
    async def test_rest_connect_no_api_key(self) -> None:
        """REST mode requires an API key — rejected before any HTTP call."""
        conn = GenericCmmsConnector(url="http://example.com/api")
        with pytest.raises(ConnectorAuthError, match="API key"):
            await conn.connect()

    @pytest.mark.asyncio
    async def test_health_check_not_connected(self) -> None:
        """health_check() returns UNHEALTHY before connect() is called."""
        conn = GenericCmmsConnector(url="http://example.com/api", api_key="key")
        health = await conn.health_check()
        assert health.status.value == "unhealthy"


class TestAuthStrategies:
    """Unit tests for the pluggable authentication strategies.

    These exercise header production directly (no HTTP). Full wiring
    through the connector lives in the integration suite.
    """

    def test_bearer_auth_produces_authorization_header(self) -> None:
        from shuangan.connectors.cmms import BearerAuth

        headers = BearerAuth(token="secret").apply({})
        assert headers == {"Authorization": "Bearer secret"}

    def test_bearer_auth_preserves_existing_headers(self) -> None:
        from shuangan.connectors.cmms import BearerAuth

        headers = BearerAuth(token="s").apply({"Accept": "application/json"})
        assert headers["Accept"] == "application/json"
        assert headers["Authorization"] == "Bearer s"

    def test_basic_auth_encodes_credentials(self) -> None:
        import base64

        from shuangan.connectors.cmms import BasicAuth

        headers = BasicAuth(username="alice", password="p4ss").apply({})
        expected = base64.b64encode(b"alice:p4ss").decode("ascii")
        assert headers == {"Authorization": f"Basic {expected}"}

    def test_api_key_header_auth_default_header(self) -> None:
        from shuangan.connectors.cmms import ApiKeyHeaderAuth

        headers = ApiKeyHeaderAuth(value="k-123").apply({})
        assert headers == {"X-API-Key": "k-123"}

    def test_api_key_header_auth_custom_header(self) -> None:
        from shuangan.connectors.cmms import ApiKeyHeaderAuth

        headers = ApiKeyHeaderAuth(header_name="api-token", value="t").apply({})
        assert headers == {"api-token": "t"}

    def test_no_auth_leaves_headers_unchanged(self) -> None:
        from shuangan.connectors.cmms import NoAuth

        headers = NoAuth().apply({"Accept": "application/json"})
        assert headers == {"Accept": "application/json"}

    def test_no_auth_returns_a_copy(self) -> None:
        """apply() should not mutate the caller's dict."""
        from shuangan.connectors.cmms import NoAuth

        original: dict[str, str] = {"Accept": "*/*"}
        result = NoAuth().apply(original)
        result["Accept"] = "mutated"
        assert original["Accept"] == "*/*"

    @pytest.mark.asyncio
    async def test_api_key_legacy_param_creates_bearer_auth(self) -> None:
        """Passing ``api_key`` remains equivalent to BearerAuth for back-compat."""
        conn = GenericCmmsConnector(url="http://example.com/api", api_key="legacy")
        assert conn._rest_headers() == {"Authorization": "Bearer legacy"}

    @pytest.mark.asyncio
    async def test_explicit_auth_wins_over_api_key(self) -> None:
        """When both ``auth`` and ``api_key`` are supplied, ``auth`` wins."""
        from shuangan.connectors.cmms import BasicAuth

        conn = GenericCmmsConnector(
            url="http://example.com/api",
            api_key="ignored",
            auth=BasicAuth(username="u", password="p"),
        )
        headers = conn._rest_headers()
        assert headers["Authorization"].startswith("Basic ")
        assert "Bearer" not in headers["Authorization"]

    @pytest.mark.asyncio
    async def test_no_auth_strategy_is_allowed_in_rest_mode(self) -> None:
        """Explicit NoAuth lets the connector skip the api_key requirement."""
        from shuangan.connectors.cmms import NoAuth

        conn = GenericCmmsConnector(url="http://example.com/api", auth=NoAuth())
        # Should not raise ConnectorAuthError — NoAuth is a valid strategy.
        assert conn._auth is not None
        assert conn._rest_headers() == {}

    @pytest.mark.asyncio
    async def test_rest_without_auth_still_raises_auth_error(self) -> None:
        """Legacy behaviour preserved: no api_key and no auth → raises."""
        conn = GenericCmmsConnector(url="http://example.com/api")
        with pytest.raises(ConnectorAuthError, match="API key"):
            await conn.connect()

    @pytest.mark.parametrize(
        ("auth", "expected"),
        [
            ({"type": "bearer", "token": "t-1"}, {"Authorization": "Bearer t-1"}),
            (
                {"type": "api_key", "header_name": "api-token", "value": "k-1"},
                {"api-token": "k-1"},
            ),
            ({"type": "none"}, {}),
        ],
    )
    def test_auth_accepts_the_yaml_dict_form(
        self, auth: dict[str, str], expected: dict[str, str]
    ) -> None:
        """A shuangan.yaml settings block carries auth as a dict keyed by type."""
        conn = GenericCmmsConnector(url="http://example.com/api", auth=auth)
        assert conn._rest_headers() == expected

    def test_basic_auth_yaml_dict_wins_over_api_key(self) -> None:
        conn = GenericCmmsConnector(
            url="http://example.com/api",
            api_key="ignored",
            auth={"type": "basic", "username": "svc", "password": "p"},
        )
        assert conn._rest_headers()["Authorization"].startswith("Basic ")

    def test_invalid_auth_dict_is_a_config_error_without_the_secret(self) -> None:
        from shuangan.exceptions import ConnectorConfigError

        with pytest.raises(ConnectorConfigError, match="'auth'") as excinfo:
            GenericCmmsConnector(
                url="http://example.com/api",
                auth={"type": "bearer", "tokn": "super-secret-value"},
            )
        assert "super-secret-value" not in str(excinfo.value)

    def test_unknown_auth_type_is_a_config_error(self) -> None:
        from shuangan.exceptions import ConnectorConfigError

        with pytest.raises(ConnectorConfigError, match="'auth'"):
            GenericCmmsConnector(url="http://example.com/api", auth={"type": "kerberos"})

    def test_pagination_accepts_the_yaml_dict_form(self) -> None:
        from shuangan.connectors.cmms import OffsetLimitPagination

        conn = GenericCmmsConnector(
            url="http://example.com/api",
            api_key="k",
            pagination={"type": "offset_limit", "page_size": 50, "items_path": "data"},
        )
        assert isinstance(conn._pagination, OffsetLimitPagination)
        assert conn._pagination.page_size == 50

    def test_invalid_pagination_dict_is_a_config_error(self) -> None:
        from shuangan.exceptions import ConnectorConfigError

        with pytest.raises(ConnectorConfigError, match="'pagination'"):
            GenericCmmsConnector(
                url="http://example.com/api",
                api_key="k",
                pagination={"type": "offset_limit", "page_size": 0},
            )

    def test_yaml_settings_build_a_connector_through_the_factory(self) -> None:
        """The config-file path (create_connector) gets working auth and pagination."""
        from shuangan.connectors.cmms import PageNumberPagination
        from shuangan.connectors.factory import create_connector

        conn = create_connector(
            "generic_cmms",
            {
                "url": "http://example.com/api",
                "auth": {"type": "api_key", "value": "k-2"},
                "pagination": {"type": "page_number"},
            },
        )
        assert conn._rest_headers() == {"X-API-Key": "k-2"}
        assert isinstance(conn._pagination, PageNumberPagination)


class TestPaginationStrategies:
    """Unit tests for pagination strategies (exercised via fake clients).

    These tests avoid depending on httpx entirely by supplying a small
    mock client object that implements ``async get()``. Real HTTP wiring
    through ``GenericCmmsConnector`` is covered in the integration suite.
    """

    @pytest.mark.asyncio
    async def test_no_pagination_yields_list_response(self) -> None:
        from shuangan.connectors.cmms import NoPagination

        client = _FakeClient(
            responses=[
                _FakeResponse(200, [{"id": "A"}, {"id": "B"}, {"id": "C"}]),
            ]
        )
        strategy = NoPagination()
        items = [item async for item in strategy.iterate(client, "http://x/items", {})]
        assert [item["id"] for item in items] == ["A", "B", "C"]
        # Single request, no pagination query params
        assert client.calls == [("http://x/items", {})]

    @pytest.mark.asyncio
    async def test_no_pagination_with_items_path_extracts_nested_list(self) -> None:
        from shuangan.connectors.cmms import NoPagination

        client = _FakeClient(
            responses=[
                _FakeResponse(
                    200,
                    {"meta": {"count": 2}, "data": [{"id": "A"}, {"id": "B"}]},
                ),
            ]
        )
        strategy = NoPagination(items_path="data")
        items = [item async for item in strategy.iterate(client, "http://x", {})]
        assert [item["id"] for item in items] == ["A", "B"]

    @pytest.mark.asyncio
    async def test_offset_limit_pagination_walks_pages(self) -> None:
        from shuangan.connectors.cmms import OffsetLimitPagination

        # Two full pages of 2 items each, then a short page of 1 → stop
        client = _FakeClient(
            responses=[
                _FakeResponse(200, [{"id": "A"}, {"id": "B"}]),
                _FakeResponse(200, [{"id": "C"}, {"id": "D"}]),
                _FakeResponse(200, [{"id": "E"}]),
            ]
        )
        strategy = OffsetLimitPagination(page_size=2)
        items = [item async for item in strategy.iterate(client, "http://x", {})]
        assert [item["id"] for item in items] == ["A", "B", "C", "D", "E"]
        # Inspect offset progression
        offsets = [call[1]["offset"] for call in client.calls]
        assert offsets == ["0", "2", "4"]

    @pytest.mark.asyncio
    async def test_offset_limit_pagination_stops_on_empty_page(self) -> None:
        from shuangan.connectors.cmms import OffsetLimitPagination

        client = _FakeClient(
            responses=[
                _FakeResponse(200, [{"id": "A"}, {"id": "B"}]),
                _FakeResponse(200, []),
            ]
        )
        strategy = OffsetLimitPagination(page_size=2)
        items = [item async for item in strategy.iterate(client, "http://x", {})]
        assert [item["id"] for item in items] == ["A", "B"]

    @pytest.mark.asyncio
    async def test_offset_limit_pagination_respects_base_params(self) -> None:
        """Base query params (e.g. filters) are preserved across pages."""
        from shuangan.connectors.cmms import OffsetLimitPagination

        client = _FakeClient(
            responses=[
                _FakeResponse(200, [{"id": "A"}]),  # short page → stop
            ]
        )
        strategy = OffsetLimitPagination(page_size=2)
        items = [
            item
            async for item in strategy.iterate(client, "http://x", {}, params={"status": "open"})
        ]
        assert len(items) == 1
        # The filter param should be on every call
        assert client.calls[0][1]["status"] == "open"

    @pytest.mark.asyncio
    async def test_offset_limit_pagination_custom_param_names(self) -> None:
        from shuangan.connectors.cmms import OffsetLimitPagination

        client = _FakeClient(
            responses=[_FakeResponse(200, [{"id": "A"}])],
        )
        strategy = OffsetLimitPagination(limit_param="size", offset_param="start", page_size=10)
        _ = [item async for item in strategy.iterate(client, "http://x", {})]
        assert "size" in client.calls[0][1]
        assert "start" in client.calls[0][1]

    @pytest.mark.asyncio
    async def test_page_number_pagination_walks_pages(self) -> None:
        from shuangan.connectors.cmms import PageNumberPagination

        client = _FakeClient(
            responses=[
                _FakeResponse(200, [{"id": "A"}, {"id": "B"}]),
                _FakeResponse(200, [{"id": "C"}]),  # short → stop
            ]
        )
        strategy = PageNumberPagination(page_size=2)
        items = [item async for item in strategy.iterate(client, "http://x", {})]
        assert [item["id"] for item in items] == ["A", "B", "C"]
        pages = [call[1]["page"] for call in client.calls]
        assert pages == ["1", "2"]

    @pytest.mark.asyncio
    async def test_page_number_pagination_respects_start_page_zero(self) -> None:
        from shuangan.connectors.cmms import PageNumberPagination

        client = _FakeClient(
            responses=[_FakeResponse(200, [{"id": "A"}])],  # short → stop
        )
        strategy = PageNumberPagination(page_size=5, start_page=0)
        _ = [item async for item in strategy.iterate(client, "http://x", {})]
        assert client.calls[0][1]["page"] == "0"

    @pytest.mark.asyncio
    async def test_cursor_pagination_follows_token_chain(self) -> None:
        from shuangan.connectors.cmms import CursorPagination

        client = _FakeClient(
            responses=[
                _FakeResponse(
                    200,
                    {"items": [{"id": "A"}, {"id": "B"}], "next_cursor": "cur-1"},
                ),
                _FakeResponse(
                    200,
                    {"items": [{"id": "C"}], "next_cursor": None},
                ),
            ]
        )
        strategy = CursorPagination()
        items = [item async for item in strategy.iterate(client, "http://x", {})]
        assert [item["id"] for item in items] == ["A", "B", "C"]
        # First call has no cursor; second call carries "cur-1"
        assert "cursor" not in client.calls[0][1]
        assert client.calls[1][1]["cursor"] == "cur-1"

    @pytest.mark.asyncio
    async def test_cursor_pagination_stops_on_missing_cursor(self) -> None:
        from shuangan.connectors.cmms import CursorPagination

        client = _FakeClient(
            responses=[
                _FakeResponse(200, {"items": [{"id": "A"}]}),  # no cursor → stop
            ]
        )
        strategy = CursorPagination()
        items = [item async for item in strategy.iterate(client, "http://x", {})]
        assert [item["id"] for item in items] == ["A"]
        assert len(client.calls) == 1


_LIST_STRATEGIES = ["NoPagination", "OffsetLimitPagination", "PageNumberPagination"]
_ALL_STRATEGIES = [*_LIST_STRATEGIES, "CursorPagination"]


def _strategy(name: str, **kwargs: object) -> object:
    import shuangan.connectors.cmms as cmms

    return getattr(cmms, name)(**kwargs)


class TestMalformedPages:
    """A page answered with 2xx that holds no list of records is an error.

    Only a JSON list (at ``items_path`` when one is set) reads as the page's
    records, and only an empty list as an empty page: an error envelope, a
    wrapped list without its ``items_path`` or a record that is not an
    object must not pass for an empty or shorter collection.
    """

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", _LIST_STRATEGIES)
    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({"error": "session expired"}, id="error-envelope"),
            pytest.param({"data": [{"id": "A"}]}, id="wrapped-list"),
            pytest.param("OK", id="string"),
            pytest.param(None, id="null"),
        ],
    )
    async def test_body_that_is_not_a_list_is_malformed(self, name: str, body: object) -> None:
        from shuangan.connectors.cmms.pagination import MalformedPageError

        client = _FakeClient(responses=[_FakeResponse(200, body)])
        with pytest.raises(MalformedPageError) as exc_info:
            _ = [item async for item in _strategy(name).iterate(client, "http://x", {})]  # type: ignore[attr-defined]
        assert str(exc_info.value) == (
            "response is not a JSON list of records (set the pagination 'items_path' "
            "if the list is wrapped in an object)"
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", _ALL_STRATEGIES)
    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({"error": "session expired"}, id="missing"),
            pytest.param({"data": None}, id="null"),
            pytest.param({"data": {"id": "A"}}, id="object"),
            pytest.param([{"id": "A"}], id="bare-list"),
        ],
    )
    async def test_items_path_without_a_list_is_malformed(self, name: str, body: object) -> None:
        from shuangan.connectors.cmms.pagination import MalformedPageError

        client = _FakeClient(responses=[_FakeResponse(200, body)])
        strategy = _strategy(name, items_path="data")
        with pytest.raises(MalformedPageError) as exc_info:
            _ = [item async for item in strategy.iterate(client, "http://x", {})]  # type: ignore[attr-defined]
        assert str(exc_info.value) == (
            "response has no list of records at the pagination 'items_path'"
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("name", _LIST_STRATEGIES)
    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(["P-201", "P-202"], id="ids-only"),
            pytest.param([{"id": "A"}, None], id="null-item"),
            pytest.param([{"id": "A"}, [{"id": "B"}]], id="nested-list"),
        ],
    )
    async def test_record_that_is_not_an_object_is_malformed(
        self, name: str, body: object
    ) -> None:
        """Dropping it would return a shorter (or empty) collection without a word."""
        from shuangan.connectors.cmms.pagination import MalformedPageError

        client = _FakeClient(responses=[_FakeResponse(200, body)])
        with pytest.raises(
            MalformedPageError, match=r"^response lists a record that is not a JSON object$"
        ):
            _ = [item async for item in _strategy(name).iterate(client, "http://x", {})]  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("name", "kwargs", "body"),
        [
            pytest.param("NoPagination", {}, [], id="none"),
            pytest.param("NoPagination", {"items_path": "data"}, {"data": []}, id="none-path"),
            pytest.param("OffsetLimitPagination", {}, [], id="offset"),
            pytest.param(
                "PageNumberPagination", {"items_path": "d.rows"}, {"d": {"rows": []}}, id="page"
            ),
            pytest.param("CursorPagination", {}, {"items": [], "next_cursor": None}, id="cursor"),
        ],
    )
    async def test_an_empty_list_is_an_empty_page(
        self, name: str, kwargs: dict[str, object], body: object
    ) -> None:
        client = _FakeClient(responses=[_FakeResponse(200, body)])
        strategy = _strategy(name, **kwargs)
        assert [item async for item in strategy.iterate(client, "http://x", {})] == []  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_a_malformed_later_page_is_an_error_not_the_end(self) -> None:
        from shuangan.connectors.cmms import OffsetLimitPagination
        from shuangan.connectors.cmms.pagination import MalformedPageError

        client = _FakeClient(
            responses=[
                _FakeResponse(200, [{"id": "A"}, {"id": "B"}]),
                _FakeResponse(200, {"error": "rate limited"}),
            ]
        )
        seen: list[object] = []
        with pytest.raises(MalformedPageError):
            async for item in OffsetLimitPagination(page_size=2).iterate(client, "http://x", {}):
                seen.append(item["id"])
        assert seen == ["A", "B"]

    def test_malformed_page_is_a_connector_schema_error(self) -> None:
        from shuangan.connectors.cmms.pagination import MalformedPageError
        from shuangan.exceptions import ConnectorSchemaError

        assert issubclass(MalformedPageError, ConnectorSchemaError)


class TestNestedSchemaMapping:
    """Nested (_fields) schema-mapping mode with JMESPath extraction."""

    @pytest.mark.asyncio
    async def test_nested_mapping_extracts_fields_via_jmespath(self, tmp_path: Path) -> None:
        """A JSON file with nested items can be flattened via _fields."""
        cmms_dir = tmp_path / "nested"
        cmms_dir.mkdir()
        assets = [
            {
                "equipment": {"id": "X-1", "display_name": "Pump"},
                "meta": {"criticality_class": "A"},
            },
        ]
        (cmms_dir / "assets.json").write_text(json.dumps(assets))

        mapping = {
            "assets": {
                "_fields": {
                    "id": "equipment.id",
                    "name": "equipment.display_name",
                    "criticality": "meta.criticality_class",
                },
            },
        }
        conn = GenericCmmsConnector(data_dir=cmms_dir, schema_mapping=mapping)
        await conn.connect()
        result = await conn.read_assets()
        assert len(result) == 1
        assert result[0].id == "X-1"
        assert result[0].name == "Pump"
        assert result[0].criticality.value == "A"

    @pytest.mark.asyncio
    async def test_nested_mapping_silently_drops_missing_paths(self, tmp_path: Path) -> None:
        """Fields whose JMESPath yields None should simply be dropped."""
        cmms_dir = tmp_path / "partial"
        cmms_dir.mkdir()
        assets = [{"equipment": {"id": "X-1"}}]  # no name nested
        (cmms_dir / "assets.json").write_text(json.dumps(assets))

        mapping = {
            "assets": {
                "_fields": {
                    "id": "equipment.id",
                    "name": "equipment.display_name",  # missing
                },
            },
        }
        conn = GenericCmmsConnector(data_dir=cmms_dir, schema_mapping=mapping)
        await conn.connect()
        result = await conn.read_assets()
        assert len(result) == 1
        assert result[0].id == "X-1"
        # Missing name falls back to the Asset default empty string
        assert result[0].name == ""

    @pytest.mark.asyncio
    async def test_flat_mapping_still_works_unchanged(self, tmp_path: Path) -> None:
        """Legacy flat mapping is untouched by the new _fields support."""
        cmms_dir = tmp_path / "flat"
        cmms_dir.mkdir()
        assets = [{"equipment_id": "Y-1", "equipment_name": "Valve"}]
        (cmms_dir / "assets.json").write_text(json.dumps(assets))

        mapping = {"assets": {"equipment_id": "id", "equipment_name": "name"}}
        conn = GenericCmmsConnector(data_dir=cmms_dir, schema_mapping=mapping)
        await conn.connect()
        result = await conn.read_assets()
        assert result[0].id == "Y-1"
        assert result[0].name == "Valve"


# ---------------------------------------------------------------------------
# Helpers — minimal fakes for exercising pagination strategies without httpx
# ---------------------------------------------------------------------------


class _FakeResponse:
    """Tiny stand-in for httpx.Response used by pagination tests."""

    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self._payload = payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> object:
        return self._payload


class _FakeClient:
    """Tiny stand-in for httpx.AsyncClient.

    Records every ``get()`` call as a ``(url, params)`` tuple and returns
    the next response from the configured queue. Enough to exercise
    pagination strategy logic without touching the network or httpx itself.
    """

    def __init__(self, responses: list[_FakeResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, dict[str, str]]] = []

    async def get(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> _FakeResponse:
        self.calls.append((url, dict(params or {})))
        if not self._responses:
            raise AssertionError(f"Unexpected extra GET to {url}")
        return self._responses.pop(0)
