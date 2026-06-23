"""Tests for the shuangan package public API exports."""

from __future__ import annotations

import shuangan


class TestPublicAPI:
    """Verify that the public API exports are correct and accessible."""

    def test_version_is_set(self) -> None:
        assert isinstance(shuangan.__version__, str)
        assert shuangan.__version__ != ""

    def test_all_domain_entities_exported(self) -> None:
        expected_names = [
            "Alarm",
            "Asset",
            "AssetType",
            "Criticality",
            "FailureMode",
            "Interval",
            "MaintenancePlan",
            "Plant",
            "Priority",
            "Severity",
            "SparePart",
            "WorkOrder",
            "WorkOrderStatus",
            "WorkOrderType",
        ]
        for name in expected_names:
            assert hasattr(shuangan, name), f"{name} not exported from shuangan"

    def test_all_list_matches_exports(self) -> None:
        for name in shuangan.__all__:
            assert hasattr(shuangan, name), f"{name} in __all__ but not importable"

    def test_domain_entities_are_correct_types(self) -> None:
        from shuangan.domain.alarm import Alarm, Severity
        from shuangan.domain.asset import Asset, AssetType, Criticality
        from shuangan.domain.failure_mode import FailureMode
        from shuangan.domain.maintenance_plan import Interval, MaintenancePlan
        from shuangan.domain.plant import Plant
        from shuangan.domain.spare_part import SparePart
        from shuangan.domain.work_order import Priority, WorkOrder, WorkOrderStatus, WorkOrderType

        assert shuangan.Alarm is Alarm
        assert shuangan.Asset is Asset
        assert shuangan.AssetType is AssetType
        assert shuangan.Criticality is Criticality
        assert shuangan.FailureMode is FailureMode
        assert shuangan.Interval is Interval
        assert shuangan.MaintenancePlan is MaintenancePlan
        assert shuangan.Plant is Plant
        assert shuangan.Priority is Priority
        assert shuangan.Severity is Severity
        assert shuangan.SparePart is SparePart
        assert shuangan.WorkOrder is WorkOrder
        assert shuangan.WorkOrderStatus is WorkOrderStatus
        assert shuangan.WorkOrderType is WorkOrderType
