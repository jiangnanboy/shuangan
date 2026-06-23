# Domain Model Reference

shuangan's domain model is the backbone of the framework. Every connector
normalizes external data into these entities, and every agent reasons in
these terms. The model is **aligned with ISO 14224** — the international
standard for reliability and maintenance data collection — so teams already
using ISO-aligned CMMS tooling can interoperate without custom field mapping.

The entities are [pydantic v2](https://docs.pydantic.dev/) models with
validators. Fields carrying ISO 14224 codes (`iso_14224_code`,
`equipment_class_code`, `failure_impact`) are **optional** and live alongside
shuangan's own catalog identifiers — you can adopt the ISO alignment
incrementally, one field at a time.

## Core Entities

### Asset

::: shuangan.domain.asset.Asset

::: shuangan.domain.asset.AssetType

::: shuangan.domain.asset.Criticality

### WorkOrder

::: shuangan.domain.work_order.WorkOrder

::: shuangan.domain.work_order.WorkOrderType

::: shuangan.domain.work_order.WorkOrderStatus

::: shuangan.domain.work_order.Priority

::: shuangan.domain.work_order.FailureImpact

::: shuangan.domain.work_order.SparePartRequirement

### FailureMode

::: shuangan.domain.failure_mode.FailureMode

### SparePart

::: shuangan.domain.spare_part.SparePart

### Alarm

::: shuangan.domain.alarm.Alarm

::: shuangan.domain.alarm.Severity

### MaintenancePlan

::: shuangan.domain.maintenance_plan.MaintenancePlan

::: shuangan.domain.maintenance_plan.Interval

### Plant

::: shuangan.domain.plant.Plant

## Domain Services

### FailureAnalyzer

::: shuangan.domain.services.failure_analyzer.FailureAnalyzer

### WorkOrderFactory

::: shuangan.domain.services.work_order_factory.WorkOrderFactory

### MaintenanceScheduler

::: shuangan.domain.services.maintenance_scheduler.MaintenanceScheduler
