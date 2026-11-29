"""Canonical schemas, source aliases and header resolution."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ..utils import normalize_header

EQUIPMENT_ALIASES: dict[str, tuple[str, ...]] = {
    "asset_id": ("asset tag", "asset id", "tag", "tag no", "tag number", "equipment tag", "equip tag", "asset code"),
    "asset_name": ("asset description", "description", "asset name", "equipment description", "equip desc"),
    "asset_type": ("equipment class", "class", "asset type", "equipment type", "equip class", "asset class"),
    "site": ("site", "site name", "location", "plant"),
    "site_code": ("site code", "site cd", "plant code"),
    "area": ("system", "area", "process area", "area name"),
    "manufacturer": ("manufacturer", "manufacturer name", "make", "oem", "vendor"),
    "model": ("model", "model no", "model number"),
    "install_date": ("install date", "installed", "installation date", "commission date", "install dt"),
    "criticality": ("criticality", "crit code", "criticality rating", "crit"),
    "status": ("operational status", "status", "asset status", "status code", "op status"),
    "parent_asset_id": ("parent asset", "parent tag", "parent"),
    "last_updated": ("last updated", "last sync", "update date", "last update"),
}

WORK_ORDER_ALIASES: dict[str, tuple[str, ...]] = {
    "wo_id": ("wo number", "wo no", "wo id", "work order", "work order number", "wo num", "work order id"),
    "asset_id": ("equip tag", "asset tag", "tag", "equipment", "asset", "equip"),
    "wo_type": ("wo type", "work order type", "type", "order type"),
    "priority": ("priority", "priority code", "priority cd", "prio"),
    "status": ("wo status", "status", "work order status", "stat"),
    "description": ("description", "work description", "short text", "desc"),
    "failure_code": ("failure code", "fail code", "failure cd", "reason code"),
    "created_date": ("create dt", "created", "created date", "create date", "date created", "reported"),
    "scheduled_date": ("sched dt", "scheduled", "scheduled date", "schedule date"),
    "started_date": ("start dt", "started", "start date", "actual start"),
    "completed_date": ("close dt", "completed", "completed date", "close date", "finish date", "completion date"),
    "labor_hours": ("labor hrs", "labor hours", "labour hours", "hours", "actual hours", "labor", "lab hrs"),
    "downtime_hours": ("downtime hrs", "downtime hours", "down time", "downtime"),
    "cost": ("total cost", "cost", "cost usd", "actual cost"),
    "technician": ("tech name", "technician", "tech", "assigned to", "mechanic", "resource"),
    "source_ref": ("source ref", "source reference", "pm id", "reference"),
}

PM_PLAN_ALIASES: dict[str, tuple[str, ...]] = {
    "pm_id": ("pm id", "pm number", "schedule id", "pm no"),
    "asset_id": ("equip tag", "asset tag", "tag", "equipment"),
    "task_id": ("task id", "task", "task code", "pm task"),
    "frequency": ("freq", "frequency", "interval", "cycle"),
    "due_date": ("due dt", "due date", "scheduled date"),
    "completed_date": ("close dt", "completed", "completion date", "closed"),
    "status": ("plan status", "status"),
    "crew": ("crew", "team", "assigned crew"),
    "scope_revision": ("scope rev", "revision", "doc revision"),
    "procedure_ref": ("procedure ref", "procedure", "sop"),
}

TASK_LIBRARY_ALIASES: dict[str, tuple[str, ...]] = {
    "task_id": ("task id", "task code"),
    "asset_type": ("asset type", "asset class", "equipment class", "equipment type"),
    "task_name": ("task description", "task name", "description", "activity"),
    "frequency": ("frequency", "freq", "interval"),
    "estimated_hours": ("est hours", "estimated hours", "duration", "std hours"),
    "procedure_ref": ("procedure ref", "procedure", "sop"),
    "source_document": ("source document", "document", "doc"),
    "revision": ("revision", "rev"),
}


@dataclass(frozen=True)
class TableSpec:
    """Declarative description of one source table and its canonical form."""

    dataset: str
    source_system: str
    aliases: dict[str, tuple[str, ...]]
    dates: tuple[str, ...] = ()
    numbers: tuple[tuple[str, str], ...] = ()
    enums: tuple[tuple[str, str], ...] = ()
    tags: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    key: str = ""

    @property
    def fields(self) -> tuple[str, ...]:
        return tuple(self.aliases)

    def number_kind(self, field_name: str) -> str | None:
        return dict(self.numbers).get(field_name)

    def enum_vocabulary(self, field_name: str) -> str | None:
        return dict(self.enums).get(field_name)


TABLE_SPECS: dict[str, TableSpec] = {
    "asset_register": TableSpec(
        dataset="asset_register",
        source_system="REGISTER",
        aliases=EQUIPMENT_ALIASES,
        dates=("install_date", "last_updated"),
        enums=(("asset_type", "asset_type"), ("criticality", "criticality"), ("status", "asset_status")),
        tags=("asset_id",),
        required=("asset_id", "asset_name", "asset_type", "site", "criticality", "status"),
        key="asset_id",
    ),
    "cmms_equipment": TableSpec(
        dataset="cmms_equipment",
        source_system="CMMS",
        aliases=EQUIPMENT_ALIASES,
        dates=("install_date", "last_updated"),
        enums=(("asset_type", "asset_type"), ("criticality", "criticality"), ("status", "asset_status")),
        tags=("asset_id",),
        required=("asset_id", "asset_type", "site_code", "criticality", "status"),
        key="asset_id",
    ),
    "cmms_work_orders": TableSpec(
        dataset="cmms_work_orders",
        source_system="CMMS",
        aliases=WORK_ORDER_ALIASES,
        dates=("created_date", "scheduled_date", "started_date", "completed_date"),
        numbers=(("labor_hours", "hours"), ("downtime_hours", "hours"), ("cost", "cost")),
        enums=(("wo_type", "wo_type"), ("priority", "priority"), ("status", "wo_status")),
        tags=("asset_id",),
        required=("wo_id", "asset_id", "wo_type", "priority", "status", "created_date", "labor_hours", "technician"),
        key="wo_id",
    ),
    "legacy_work_orders": TableSpec(
        dataset="legacy_work_orders",
        source_system="LEGACY",
        aliases=WORK_ORDER_ALIASES,
        dates=("created_date", "scheduled_date", "started_date", "completed_date"),
        numbers=(("labor_hours", "hours"), ("downtime_hours", "hours"), ("cost", "cost")),
        enums=(("wo_type", "wo_type"), ("priority", "priority"), ("status", "wo_status")),
        tags=("asset_id",),
        required=("wo_id", "asset_id", "wo_type", "priority", "status", "created_date", "technician"),
        key="wo_id",
    ),
    "pm_plan": TableSpec(
        dataset="pm_plan",
        source_system="CMMS",
        aliases=PM_PLAN_ALIASES,
        dates=("due_date", "completed_date"),
        enums=(("frequency", "frequency"), ("status", "plan_status")),
        tags=("asset_id",),
        required=("pm_id", "asset_id", "task_id", "frequency", "due_date", "status"),
        key="pm_id",
    ),
    "scope_task_library": TableSpec(
        dataset="scope_task_library",
        source_system="SCOPE_DOC",
        aliases=TASK_LIBRARY_ALIASES,
        numbers=(("estimated_hours", "hours"),),
        enums=(("frequency", "frequency"), ("asset_type", "asset_type")),
        required=("task_id", "asset_type", "task_name", "frequency"),
        key="task_id",
    ),
}


@dataclass
class HeaderResolution:
    """Result of mapping a source header row onto the canonical schema."""

    mapping: dict[str, str] = field(default_factory=dict)
    scores: dict[str, float] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)

    @property
    def exact_count(self) -> int:
        return sum(1 for score in self.scores.values() if score >= 1.0)

    @property
    def fuzzy_count(self) -> int:
        return sum(1 for score in self.scores.values() if score < 1.0)


def resolve_headers(columns: Iterable[str], aliases: dict[str, tuple[str, ...]], cutoff: float = 0.88) -> HeaderResolution:
    """Resolve source headers to canonical field names (exact, then fuzzy)."""
    normalized: dict[str, str] = {}
    for column in columns:
        normalized.setdefault(normalize_header(column), str(column))

    resolution = HeaderResolution()
    used: set[str] = set()

    for canonical, candidates in aliases.items():
        for alias in candidates:
            key = normalize_header(alias)
            if key in normalized and key not in used:
                resolution.mapping[canonical] = normalized[key]
                resolution.scores[canonical] = 1.0
                used.add(key)
                break

    leftover = [(key, original) for key, original in normalized.items() if key not in used]
    for canonical, candidates in aliases.items():
        if canonical in resolution.mapping:
            continue
        best: tuple[str, str, float] | None = None
        for key, original in leftover:
            score = max(SequenceMatcher(None, key, normalize_header(alias)).ratio() for alias in candidates)
            if best is None or score > best[2]:
                best = (key, original, score)
        if best and best[2] >= cutoff:
            resolution.mapping[canonical] = best[1]
            resolution.scores[canonical] = round(best[2], 3)
            used.add(best[0])
            leftover = [(key, original) for key, original in leftover if key != best[0]]

    resolution.missing = [canonical for canonical in aliases if canonical not in resolution.mapping]
    resolution.extra = [original for _key, original in leftover]
    return resolution
