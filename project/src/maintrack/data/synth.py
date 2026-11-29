"""Deterministic synthetic maintenance dataset with injected, labelled defects.

The generator models a realistic multi-source estate:

* ``asset_register.xlsx``  - engineering asset register (system of record for metadata)
* ``cmms.sqlite``          - CMMS equipment, work orders and PM plan tables
* ``legacy_wo_history.csv``- legacy work-order export from the pre-migration system
* ``scope_docs/*.docx``    - O&M scope documents holding the preventive task library

Every defect written into the raw files is recorded in ``ground_truth.json`` so the
detection pipeline can be scored objectively (precision / recall / F1).
"""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from ..config import PipelineConfig
from ..utils import get_logger

LOGGER = get_logger("synth")

SITES: tuple[tuple[str, str, str, str], ...] = (
    ("Northfield", "NF", "Midwest", "America/Chicago"),
    ("Riverside", "RV", "Gulf Coast", "America/Chicago"),
    ("Eastgate", "EG", "Northeast", "America/New_York"),
)

AREAS: tuple[str, ...] = (
    "Cooling Water",
    "Process Air",
    "Steam & Condensate",
    "Product Transfer",
    "HVAC",
    "Wastewater",
)

TECHNICIANS: tuple[tuple[str, str], ...] = (
    ("Marcus Bell", "Mechanical"),
    ("Dana Whitfield", "Electrical"),
    ("José Álvarez", "Mechanical"),
    ("Priya Raman", "I&C"),
    ("Tom Okafor", "Electrical"),
    ("Lena Fischer", "Mechanical"),
    ("Grant Nakamura", "I&C"),
    ("Sofia Marchetti", "Multi-skill"),
    ("Eli Brooks", "Electrical"),
    ("Hannah Kaur", "Mechanical"),
    ("Victor Osei", "Multi-skill"),
    ("Nadia Petrov", "I&C"),
)

TRADE_BY_CODE = {
    "F-ELEC": "Electrical",
    "F-SOFT": "I&C",
    "F-VIB": "Mechanical",
    "F-MECH": "Mechanical",
    "F-LEAK": "Mechanical",
    "F-OVERHEAT": "Mechanical",
    "F-BLOCK": "Mechanical",
    "F-CORR": "Mechanical",
    "N/A": "Multi-skill",
}

FREQUENCY_INTERVAL_DAYS = {
    "DAILY": 1,
    "WEEKLY": 7,
    "MONTHLY": 30,
    "QUARTERLY": 91,
    "SEMI_ANNUAL": 182,
    "ANNUAL": 365,
    "BIENNIAL": 730,
}


@dataclass(frozen=True)
class TaskSpec:
    suffix: str
    name: str
    frequency: str
    est_hours: float
    procedure_ref: str


@dataclass(frozen=True)
class AssetTypeSpec:
    name: str
    prefix: str
    count: int
    cmms_class: str
    manufacturers: tuple[str, ...]
    failure_rate: float
    failure_mix: dict[str, float]
    tasks: tuple[TaskSpec, ...]
    doc_revision: str = "3"
    has_scope_doc: bool = True


def _t(suffix: str, name: str, frequency: str, hours: float, ref: str) -> TaskSpec:
    return TaskSpec(suffix, name, frequency, hours, ref)


ASSET_TYPES: tuple[AssetTypeSpec, ...] = (
    AssetTypeSpec(
        "Pump", "P", 18, "PUMP",
        ("Sulzer", "Flowserve", "Grundfos", "KSB"),
        0.34,
        {"F-MECH": 0.30, "F-LEAK": 0.30, "F-VIB": 0.18, "F-OVERHEAT": 0.12, "F-ELEC": 0.10},
        (
            _t("001", "Inspect mechanical seal for leakage", "MONTHLY", 0.5, "SOP-MEC-011"),
            _t("002", "Lubricate bearings and verify oil level", "MONTHLY", 0.4, "SOP-MEC-012"),
            _t("003", "Route-based vibration analysis", "QUARTERLY", 1.0, "SOP-PDM-003"),
            _t("004", "Coupling alignment and runout check", "ANNUAL", 4.0, "SOP-MEC-014"),
            _t("005", "Rotating assembly overhaul", "BIENNIAL", 16.0, "SOP-MEC-015"),
        ),
    ),
    AssetTypeSpec(
        "Compressor", "C", 12, "COMP",
        ("Atlas Copco", "Ingersoll Rand", "Kaeser"),
        0.42,
        {"F-MECH": 0.30, "F-OVERHEAT": 0.25, "F-VIB": 0.15, "F-ELEC": 0.15, "F-SOFT": 0.15},
        (
            _t("001", "Check oil level and differential pressure", "WEEKLY", 0.4, "SOP-COM-001"),
            _t("002", "Replace air filter element", "QUARTERLY", 1.0, "SOP-COM-002"),
            _t("003", "Clean oil cooler and verify fan operation", "SEMI_ANNUAL", 2.0, "SOP-COM-003"),
            _t("004", "Thermographic inspection of motor terminals", "ANNUAL", 1.5, "SOP-PDM-007"),
        ),
    ),
    AssetTypeSpec(
        "Motor", "M", 24, "MOTOR",
        ("ABB", "Siemens", "WEG", "Nidec"),
        0.20,
        {"F-ELEC": 0.45, "F-OVERHEAT": 0.25, "F-VIB": 0.20, "F-MECH": 0.10},
        (
            _t("001", "Insulation resistance and winding check", "ANNUAL", 2.0, "SOP-ELE-021"),
            _t("002", "Lubricate bearings per frame size", "SEMI_ANNUAL", 0.6, "SOP-MEC-022"),
            _t("003", "Vibration route measurement", "QUARTERLY", 0.5, "SOP-PDM-003"),
            _t("004", "Verify terminal torque and cable gland", "ANNUAL", 1.0, "SOP-ELE-023"),
        ),
    ),
    AssetTypeSpec(
        "Valve", "V", 18, "VALVE",
        ("Emerson", "Flowserve", "Cameron"),
        0.24,
        {"F-LEAK": 0.45, "F-MECH": 0.25, "F-SOFT": 0.20, "F-BLOCK": 0.10},
        (
            _t("001", "Stroke test and positioner verification", "QUARTERLY", 0.8, "SOP-VAL-031"),
            _t("002", "Packing inspection and gland adjustment", "MONTHLY", 0.4, "SOP-VAL-032"),
            _t("003", "Seat leakage test", "ANNUAL", 1.5, "SOP-VAL-033"),
        ),
    ),
    AssetTypeSpec(
        "Heat Exchanger", "HX", 9, "HX",
        ("Alfa Laval", "Tranter", "API Heat Transfer"),
        0.16,
        {"F-LEAK": 0.45, "F-BLOCK": 0.30, "F-CORR": 0.25},
        (
            _t("001", "Verify differential pressure and approach temperature", "MONTHLY", 0.4, "SOP-HX-041"),
            _t("002", "Clean tube bundle / plate pack", "ANNUAL", 8.0, "SOP-HX-042"),
            _t("003", "Gasket inspection and torque check", "SEMI_ANNUAL", 3.0, "SOP-HX-043"),
        ),
    ),
    AssetTypeSpec(
        "Conveyor", "CV", 9, "CONV",
        ("Habasit", "Interroll", "Dorner"),
        0.30,
        {"F-MECH": 0.40, "F-ELEC": 0.25, "F-BLOCK": 0.20, "F-VIB": 0.15},
        (
            _t("001", "Belt tracking and tension adjustment", "MONTHLY", 0.8, "SOP-CNV-051"),
            _t("002", "Lubricate drive chain and inspect sprockets", "MONTHLY", 0.6, "SOP-CNV-052"),
            _t("003", "Gearbox oil change", "ANNUAL", 2.5, "SOP-CNV-053"),
        ),
    ),
    AssetTypeSpec(
        "Chiller", "CH", 9, "CHIL",
        ("Trane", "Carrier", "York"),
        0.38,
        {"F-SOFT": 0.25, "F-OVERHEAT": 0.25, "F-LEAK": 0.20, "F-ELEC": 0.20, "F-VIB": 0.10},
        (
            _t("001", "Check refrigerant charge and suction pressure", "MONTHLY", 0.8, "SOP-CHL-061"),
            _t("002", "Condenser coil cleaning", "QUARTERLY", 2.0, "SOP-CHL-062"),
            _t("003", "Compressor oil analysis", "ANNUAL", 1.5, "SOP-PDM-005"),
            _t("004", "Controls calibration and alarm test", "SEMI_ANNUAL", 2.5, "SOP-IAC-064"),
        ),
    ),
    AssetTypeSpec(
        "Boiler", "B", 6, "BOIL",
        ("Cleaver-Brooks", "Babcock & Wilcox", "Viessmann"),
        0.32,
        {"F-OVERHEAT": 0.25, "F-LEAK": 0.25, "F-CORR": 0.20, "F-ELEC": 0.15, "F-MECH": 0.15},
        (
            _t("001", "Flame scanner and burner inspection", "MONTHLY", 1.0, "SOP-BLR-071"),
            _t("002", "Water chemistry and blowdown verification", "WEEKLY", 0.5, "SOP-BLR-072"),
            _t("003", "Safety valve pop test", "ANNUAL", 3.0, "SOP-BLR-073"),
            _t("004", "Refractory and tube inspection", "ANNUAL", 12.0, "SOP-BLR-074"),
        ),
        doc_revision="2",
    ),
    AssetTypeSpec(
        "Fan", "FN", 9, "FAN",
        ("Greenheck", "Twin City Fan", "Howden"),
        0.18,
        {"F-VIB": 0.30, "F-MECH": 0.30, "F-ELEC": 0.20, "F-OVERHEAT": 0.20},
        (
            _t("001", "Belt inspection and replacement", "QUARTERLY", 0.6, "SOP-FAN-081"),
            _t("002", "Bearing lubrication", "SEMI_ANNUAL", 0.4, "SOP-FAN-082"),
            _t("003", "Fan balance and vibration check", "ANNUAL", 2.0, "SOP-PDM-003"),
        ),
    ),
    AssetTypeSpec(
        "Agitator", "AG", 6, "AGIT",
        ("Chemineer", "EKATO"),
        0.26,
        {"F-MECH": 0.35, "F-LEAK": 0.25, "F-VIB": 0.20, "F-ELEC": 0.20},
        (
            _t("001", "Mechanical seal flush verification", "MONTHLY", 0.5, "SOP-AGI-091"),
            _t("002", "Gearbox oil change and breather check", "ANNUAL", 2.0, "SOP-AGI-092"),
            _t("003", "Impeller and shaft runout check", "ANNUAL", 3.0, "SOP-AGI-093"),
        ),
        has_scope_doc=False,
    ),
)

TYPE_BY_NAME = {spec.name: spec for spec in ASSET_TYPES}

# Deliberate drift between the controlled scope document and the CMMS plan.
DOC_FREQUENCY_DRIFT = {"PM-V-002": "QUARTERLY"}
PLAN_REVISION_DRIFT = {"Boiler": "3"}

FREQUENCY_LABELS = {
    "DAILY": "Daily",
    "WEEKLY": "Weekly",
    "MONTHLY": "Monthly",
    "QUARTERLY": "Quarterly",
    "SEMI_ANNUAL": "Semi-Annual",
    "ANNUAL": "Annual",
    "BIENNIAL": "2-Yearly",
}


# --------------------------------------------------------------------------- #
# Ground truth recorder
# --------------------------------------------------------------------------- #
FIELD_CANONICAL = {
    "close_dt": "completed_date",
    "create_dt": "created_date",
    "sched_dt": "scheduled_date",
    "start_dt": "started_date",
    "total_cost": "cost",
    "downtime_hrs": "downtime_hours",
    "labor_hrs": "labor_hours",
    "tech_name": "technician",
    "equip_tag": "asset_id",
    "tag": "asset_id",
    "wo_number": "wo_id",
    "priority_cd": "priority",
    "wo_status": "status",
    "crit_code": "criticality",
    "status_code": "status",
    "install_dt": "install_date",
    "freq": "frequency",
    "revision": "scope_revision",
    "created": "created_date",
    "scheduled": "scheduled_date",
    "started": "started_date",
    "completed": "completed_date",
    "labor": "labor_hours",
    "downtime": "downtime_hours",
    "fail_code": "failure_code",
    "tech": "technician",
    "type": "wo_type",
}


class DefectRecorder:
    """Collects every injected defect so detection quality can be measured."""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(self, defect_type: str, dataset: str, record_key: str, field: str = "", detail: str = "") -> None:
        self.items.append(
            {
                "defect_type": defect_type,
                "dataset": dataset,
                "record_key": str(record_key),
                "field": FIELD_CANONICAL.get(field, field),
                "detail": detail,
            }
        )

    def to_payload(self, seed: int) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item["defect_type"]] = counts.get(item["defect_type"], 0) + 1
        return {
            "seed": seed,
            "generated_at": dt.datetime.now().replace(microsecond=0).isoformat(),
            "total_defects": len(self.items),
            "counts_by_type": dict(sorted(counts.items())),
            "defects": self.items,
        }


@dataclass
class SyntheticDataset:
    """In-memory bundle of every generated source table."""

    assets: pd.DataFrame
    register: pd.DataFrame
    equipment: pd.DataFrame
    work_orders: pd.DataFrame
    legacy_wos: pd.DataFrame
    pm_plan: pd.DataFrame
    task_library: pd.DataFrame
    scope_docs: list[dict[str, Any]]
    ground_truth: dict[str, Any]
    window_start: dt.date
    window_end: dt.date


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _weighted_choice(rng: random.Random, weights: dict[str, float]) -> str:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys], k=1)[0]


def _iso(d: dt.date | dt.datetime | None) -> str | None:
    if d is None:
        return None
    if isinstance(d, dt.datetime):
        return d.strftime("%Y-%m-%d %H:%M")
    return d.isoformat()


def _us(d: dt.date) -> str:
    return d.strftime("%m/%d/%Y")


def _add_days(d: dt.date, days: float) -> dt.date:
    return d + dt.timedelta(days=int(round(days)))


def _clamp_date(d: dt.date, low: dt.date, high: dt.date) -> dt.date:
    return max(low, min(high, d))


def _seasonal_date(
    rng: random.Random,
    np_rng: np.random.Generator,
    start: dt.date,
    end: dt.date,
    season: str | None,
) -> dt.date:
    span = (end - start).days
    if not season:
        return start + dt.timedelta(days=int(np_rng.integers(0, span + 1)))
    for _ in range(30):
        offset = int(np_rng.integers(0, span + 1))
        candidate = start + dt.timedelta(days=offset)
        month = candidate.month
        if season == "summer" and month in (5, 6, 7, 8, 9):
            return candidate
        if season == "winter" and month in (11, 12, 1, 2, 3):
            return candidate
    return start + dt.timedelta(days=int(np_rng.integers(0, span + 1)))


# --------------------------------------------------------------------------- #
# Builders
# --------------------------------------------------------------------------- #
def build_assets(rng: random.Random, window_end: dt.date) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for spec in ASSET_TYPES:
        per_site = spec.count // len(SITES)
        for site_idx, (site, site_code, _region, _tz) in enumerate(SITES):
            for i in range(per_site):
                tag = f"{spec.prefix}-{site_idx + 1}{i + 1:02d}"
                install = dt.date(1998, 1, 1) + dt.timedelta(
                    days=int(rng.triangular(0, (dt.date(2024, 6, 30) - dt.date(1998, 1, 1)).days, 7200))
                )
                criticality = rng.choices(["A", "B", "C", "D"], weights=[0.18, 0.32, 0.38, 0.12])[0]
                status = rng.choices(
                    ["IN_SERVICE", "STANDBY", "UNDER_REPAIR", "DECOMMISSIONED"],
                    weights=[0.88, 0.08, 0.03, 0.01],
                )[0]
                area = rng.choice(AREAS)
                rows.append(
                    {
                        "asset_id": tag,
                        "asset_name": f"{area} {spec.name}",
                        "asset_type": spec.name,
                        "site": site,
                        "site_code": site_code,
                        "area": area,
                        "manufacturer": rng.choice(spec.manufacturers),
                        "model": f"{spec.prefix}{rng.randint(100, 980)}-{rng.choice('ABCDE')}",
                        "install_date": install,
                        "criticality": criticality,
                        "status": status,
                        "parent_asset_id": None,
                        "last_updated": window_end - dt.timedelta(days=rng.randint(1, 300)),
                    }
                )
    df = pd.DataFrame(rows)
    return df.sort_values("asset_id").reset_index(drop=True)


def build_task_library() -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for spec in ASSET_TYPES:
        if not spec.has_scope_doc:
            continue
        for task in spec.tasks:
            task_id = f"PM-{spec.prefix}-{task.suffix}"
            rows.append(
                {
                    "task_id": task_id,
                    "asset_type": spec.name,
                    "task_name": task.name,
                    "frequency": DOC_FREQUENCY_DRIFT.get(task_id, task.frequency),
                    "est_hours": task.est_hours,
                    "procedure_ref": task.procedure_ref,
                    "source_document": f"OM-SCOPE-{spec.prefix}.docx",
                    "revision": spec.doc_revision,
                }
            )
    return pd.DataFrame(rows)


def build_scope_docs(task_library: pd.DataFrame) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for spec in ASSET_TYPES:
        if not spec.has_scope_doc:
            continue
        tasks = task_library[task_library["asset_type"] == spec.name]
        docs.append(
            {
                "document_no": f"OM-SCOPE-{spec.prefix}",
                "title": f"Operation & Maintenance Scope of Work - {spec.name}s",
                "asset_type": spec.name,
                "revision": spec.doc_revision,
                "effective_date": dt.date(2023, 1, 15),
                "tasks": tasks.to_dict("records"),
            }
        )
    return docs


def build_pm_plan_and_pm_work_orders(
    rng: random.Random,
    np_rng: np.random.Generator,
    assets: pd.DataFrame,
    task_library: pd.DataFrame,
    window_start: dt.date,
    window_end: dt.date,
    recorder: DefectRecorder,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    plan_rows: list[dict[str, Any]] = []
    wo_rows: list[dict[str, Any]] = []
    pm_seq = 0

    for _, asset in assets.iterrows():
        spec = TYPE_BY_NAME[asset["asset_type"]]
        tasks = [t for t in spec.tasks]
        k = 3 if asset["criticality"] == "A" else 2
        chosen = rng.sample(tasks, k=min(k, len(tasks)))
        for task in chosen:
            task_id = f"PM-{spec.prefix}-{task.suffix}"
            freq = task.frequency
            max_occ = 6 if freq in {"WEEKLY", "MONTHLY"} else 4
            n_occ = rng.randint(2, max_occ)
            interval = FREQUENCY_INTERVAL_DAYS[freq]
            for occ in range(n_occ):
                pm_seq += 1
                pm_id = f"PM-{pm_seq:05d}"
                due = window_end - dt.timedelta(days=interval * (n_occ - occ) + rng.randint(-5, 5))
                if due < window_start:
                    continue
                due = _clamp_date(due, window_start, window_end)
                plan_freq = FREQUENCY_LABELS[freq]
                # plan-level frequency drift injected for one valve task
                if task_id == "PM-V-002":
                    plan_freq = "Monthly"
                plan_rev = PLAN_REVISION_DRIFT.get(spec.name, spec.doc_revision)
                roll = rng.random()
                close_dt: dt.date | None
                status: str
                if roll < 0.72:
                    close_dt = _add_days(due, rng.gauss(0, 3))
                    status = "Completed"
                elif roll < 0.86:
                    close_dt = _add_days(due, rng.randint(9, 28))
                    status = "Completed"
                else:
                    close_dt = None
                    status = "Overdue" if due < window_end else "Open"
                if close_dt is not None:
                    close_dt = _clamp_date(close_dt, window_start, window_end)
                plan_rows.append(
                    {
                        "pm_id": pm_id,
                        "equip_tag": asset["asset_id"],
                        "task_id": task_id,
                        "freq": plan_freq,
                        "due_dt": _iso(due),
                        "close_dt": _iso(close_dt),
                        "plan_status": status,
                        "crew": f"{asset['area']} Crew",
                        "scope_rev": plan_rev,
                        "procedure_ref": task.procedure_ref,
                    }
                )
                if close_dt is not None:
                    wo_rows.append(
                        {
                            "wo_number": None,
                            "equip_tag": asset["asset_id"],
                            "wo_type": "PM",
                            "priority_cd": "P4",
                            "wo_status": "Completed",
                            "description": f"{task.name} ({task_id})",
                            "failure_code": "N/A",
                            "create_dt": _iso(_add_days(close_dt, -rng.randint(3, 12))),
                            "sched_dt": _iso(_add_days(close_dt, -rng.randint(1, 3))),
                            "start_dt": _iso(_add_days(close_dt, -rng.randint(0, 1))),
                            "close_dt": _iso(close_dt),
                            "labor_hrs": round(task.est_hours * rng.uniform(0.85, 1.6), 2),
                            "downtime_hrs": 0.0,
                            "total_cost": round(task.est_hours * rng.uniform(85, 145), 2),
                            "tech_name": rng.choice([t[0] for t in TECHNICIANS]),
                            "source_ref": pm_id,
                            "source_system": "CMMS",
                        }
                    )

    # Unknown task references: plan points at task IDs that the scope library does not contain
    valve_assets = assets[assets["asset_type"] == "Valve"].head(4)
    for idx, (_, asset) in enumerate(valve_assets.iterrows()):
        pm_seq += 1
        pm_id = f"PM-{pm_seq:05d}"
        task_id = f"PM-V-{99 + idx:03d}"
        due = window_end - dt.timedelta(days=rng.randint(10, 200))
        plan_rows.append(
            {
                "pm_id": pm_id,
                "equip_tag": asset["asset_id"],
                "task_id": task_id,
                "freq": "Annual",
                "due_dt": _iso(due),
                "close_dt": None,
                "plan_status": "Open",
                "crew": f"{asset['area']} Crew",
                "scope_rev": "3",
                "procedure_ref": "SOP-VAL-099",
            }
        )
        recorder.add("unknown_task_reference", "pm_plan", pm_id, "task_id", task_id)

    plan = pd.DataFrame(plan_rows)
    return plan, wo_rows


def build_corrective_work_orders(
    rng: random.Random,
    np_rng: np.random.Generator,
    assets: pd.DataFrame,
    window_start: dt.date,
    window_end: dt.date,
    bad_actors: set[str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    years = (window_end - window_start).days / 365.25
    crit_factor = {"A": 1.35, "B": 1.10, "C": 0.90, "D": 0.65}

    for _, asset in assets.iterrows():
        spec = TYPE_BY_NAME[asset["asset_type"]]
        if asset["status"] == "DECOMMISSIONED":
            continue
        lam = spec.failure_rate * crit_factor[asset["criticality"]] * years
        if asset["asset_id"] in bad_actors:
            lam *= 4.0
        n_failures = int(np_rng.poisson(lam))
        season = "summer" if asset["asset_type"] == "Chiller" else ("winter" if asset["asset_type"] == "Boiler" else None)
        for _ in range(n_failures):
            failure_date = _seasonal_date(rng, np_rng, window_start, window_end - dt.timedelta(days=3), season)
            code = _weighted_choice(rng, spec.failure_mix)
            downtime = float(min(np_rng.lognormal(mean=1.0, sigma=0.9), 180.0))
            if code in {"F-OVERHEAT", "F-MECH"}:
                downtime *= 1.4
            labor = round(float(np_rng.gamma(2.2, 1.6)), 2)
            priority = "P1" if downtime > 48 else ("P2" if downtime > 12 else "P3")
            wo_type = "EM" if downtime > 72 else "CM"
            tech = rng.choice([t[0] for t in TECHNICIANS if t[1] in (TRADE_BY_CODE[code], "Multi-skill")])
            start = _add_days(failure_date, rng.randint(0, 2))
            close = _add_days(start, max(0.0, downtime / 24) + rng.uniform(0.2, 2.0))
            close = _clamp_date(close, window_start, window_end)
            status = "Completed"
            close_value: str | None = _iso(close)
            if (window_end - close).days < 2 and rng.random() < 0.5:
                status = "In Progress"
                close_value = None
            rows.append(
                {
                    "wo_number": None,
                    "equip_tag": asset["asset_id"],
                    "wo_type": wo_type,
                    "priority_cd": priority,
                    "wo_status": status,
                    "description": f"{spec.name} failure - {code}",
                    "failure_code": code,
                    "create_dt": _iso(failure_date),
                    "sched_dt": _iso(start),
                    "start_dt": _iso(start) if status != "Open" else None,
                    "close_dt": close_value,
                    "labor_hrs": labor,
                    "downtime_hrs": round(downtime, 2),
                    "total_cost": round(labor * rng.uniform(95, 180) + downtime * rng.uniform(40, 120), 2),
                    "tech_name": tech,
                    "source_ref": "",
                    "source_system": "CMMS",
                }
            )
    # deliberate repeat-failure clusters on bad actors (an operational pattern, not a data defect)
    for asset_id in sorted(bad_actors)[:5]:
        match = assets[assets["asset_id"] == asset_id]
        if match.empty:
            continue
        asset = match.iloc[0]
        spec = TYPE_BY_NAME[asset["asset_type"]]
        code = _weighted_choice(rng, spec.failure_mix)
        anchor = window_end - dt.timedelta(days=rng.randint(45, 150))
        for offset in (0, 8, 19):
            failure_date = anchor + dt.timedelta(days=offset)
            downtime = float(min(np_rng.lognormal(mean=1.2, sigma=0.6), 40.0))
            labor = round(float(np_rng.gamma(2.0, 1.4)), 2)
            start = _add_days(failure_date, rng.randint(0, 1))
            close = _add_days(start, max(0.0, downtime / 24) + rng.uniform(0.2, 1.0))
            rows.append(
                {
                    "wo_number": None,
                    "equip_tag": asset["asset_id"],
                    "wo_type": "CM",
                    "priority_cd": "P2",
                    "wo_status": "Completed",
                    "description": f"{spec.name} repeat failure - {code}",
                    "failure_code": code,
                    "create_dt": _iso(failure_date),
                    "sched_dt": _iso(start),
                    "start_dt": _iso(start),
                    "close_dt": _iso(close),
                    "labor_hrs": labor,
                    "downtime_hrs": round(downtime, 2),
                    "total_cost": round(labor * rng.uniform(95, 180) + downtime * rng.uniform(40, 120), 2),
                    "tech_name": rng.choice([t[0] for t in TECHNICIANS]),
                    "source_ref": "",
                    "source_system": "CMMS",
                }
            )
    return rows


def build_routine_work_orders(
    rng: random.Random,
    assets: pd.DataFrame,
    window_start: dt.date,
    window_end: dt.date,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for _, asset in assets.iterrows():
        if asset["status"] == "DECOMMISSIONED":
            continue
        # Semi-annual condition inspection for every asset
        cursor = window_start + dt.timedelta(days=rng.randint(0, 60))
        while cursor < window_end - dt.timedelta(days=5):
            done = _add_days(cursor, rng.randint(0, 6))
            if done >= window_end:
                break
            rows.append(
                {
                    "wo_number": None,
                    "equip_tag": asset["asset_id"],
                    "wo_type": "INSPECTION",
                    "priority_cd": "P4",
                    "wo_status": "Completed",
                    "description": f"Condition inspection - {asset['asset_name']}",
                    "failure_code": "N/A",
                    "create_dt": _iso(cursor),
                    "sched_dt": _iso(cursor),
                    "start_dt": _iso(done),
                    "close_dt": _iso(done),
                    "labor_hrs": round(rng.uniform(0.4, 1.2), 2),
                    "downtime_hrs": 0.0,
                    "total_cost": round(rng.uniform(60, 220), 2),
                    "tech_name": rng.choice([t[0] for t in TECHNICIANS]),
                    "source_ref": "",
                    "source_system": "CMMS",
                }
            )
            cursor += dt.timedelta(days=182)
        # Quarterly predictive route for critical assets
        if asset["criticality"] == "A":
            cursor = window_start + dt.timedelta(days=rng.randint(0, 90))
            while cursor < window_end - dt.timedelta(days=5):
                done = _add_days(cursor, rng.randint(0, 4))
                if done >= window_end:
                    break
                rows.append(
                    {
                        "wo_number": None,
                        "equip_tag": asset["asset_id"],
                        "wo_type": "PDM",
                        "priority_cd": "P4",
                        "wo_status": "Completed",
                        "description": "Predictive route - vibration & thermography",
                        "failure_code": "N/A",
                        "create_dt": _iso(cursor),
                        "sched_dt": _iso(cursor),
                        "start_dt": _iso(done),
                        "close_dt": _iso(done),
                        "labor_hrs": round(rng.uniform(0.3, 0.9), 2),
                        "downtime_hrs": 0.0,
                        "total_cost": round(rng.uniform(80, 260), 2),
                        "tech_name": rng.choice([t[0] for t in TECHNICIANS if t[1] in ("I&C", "Mechanical")]),
                        "source_ref": "",
                        "source_system": "CMMS",
                    }
                )
                cursor += dt.timedelta(days=91)
    return rows


def build_backlog(rng: random.Random, assets: pd.DataFrame, window_end: dt.date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    candidates = assets[assets["status"] != "DECOMMISSIONED"]
    for _ in range(55):
        asset = candidates.iloc[rng.randrange(len(candidates))]
        age = rng.choices([3, 12, 25, 45, 75, 110, 160], weights=[18, 20, 18, 15, 12, 10, 7])[0]
        created = window_end - dt.timedelta(days=age)
        # Deliberate priority ageing: some P1/P2 jobs sit far beyond target response
        if age > 90 and rng.random() < 0.45:
            priority = "P1" if rng.random() < 0.5 else "P2"
        else:
            priority = rng.choices(["P1", "P2", "P3", "P4"], weights=[0.06, 0.22, 0.48, 0.24])[0]
        status = rng.choices(["OPEN", "IN_PROGRESS", "ON_HOLD"], weights=[0.55, 0.30, 0.15])[0]
        rows.append(
            {
                "wo_number": None,
                "equip_tag": asset["asset_id"],
                "wo_type": rng.choice(["CM", "PM", "INSPECTION"]),
                "priority_cd": priority,
                "wo_status": status,
                "description": "Backlog work order pending scheduling",
                "failure_code": rng.choice(list(TRADE_BY_CODE)),
                "create_dt": _iso(created),
                "sched_dt": _iso(_add_days(created, rng.randint(1, 20))),
                "start_dt": _iso(_add_days(created, rng.randint(0, 5))) if status != "OPEN" else None,
                "close_dt": None,
                "labor_hrs": round(rng.uniform(1.0, 12.0), 2),
                "downtime_hrs": 0.0,
                "total_cost": round(rng.uniform(150, 4200), 2),
                "tech_name": rng.choice([t[0] for t in TECHNICIANS]),
                "source_ref": "",
                "source_system": "CMMS",
            }
        )
    return rows


# --------------------------------------------------------------------------- #
# Defect injection
# --------------------------------------------------------------------------- #
def _record_wo(recorder: DefectRecorder, df: pd.DataFrame, idx: int, defect: str, field: str, detail: str = "") -> None:
    recorder.add(defect, "cmms_work_orders", str(df.at[idx, "wo_number"]), field, detail)


def inject_work_order_defects(
    rng: random.Random,
    df: pd.DataFrame,
    window_end: dt.date,
    recorder: DefectRecorder,
) -> pd.DataFrame:
    df = df.copy().reset_index(drop=True).astype(object)
    completed = df.index[df["wo_status"] == "Completed"].tolist()
    rng.shuffle(completed)

    def take(n: int) -> list[int]:
        return completed[:n] if len(completed) >= n else completed

    # --- unparseable dates ---------------------------------------------------
    bad_dates = ["2024-02-30", "31/02/2024", "2024-11-31", "13/45/2024"]
    for idx, value in zip(take(4), bad_dates):
        df.at[idx, "close_dt"] = value
        _record_wo(recorder, df, idx, "unparseable_date", "close_dt", value)
    completed = [i for i in completed if i not in set(take(4))]

    # --- completion before creation -----------------------------------------
    for idx in take(5)[:5]:
        created = dt.date.fromisoformat(str(df.at[idx, "create_dt"])[:10])
        df.at[idx, "close_dt"] = _iso(created - dt.timedelta(days=rng.randint(3, 20)))
        df.at[idx, "start_dt"] = _iso(created - dt.timedelta(days=rng.randint(0, 2)))
        _record_wo(recorder, df, idx, "completion_before_creation", "close_dt")
    completed = [i for i in completed if i not in set(take(5))]

    # --- future completion dates --------------------------------------------
    for idx in take(3)[:3]:
        df.at[idx, "close_dt"] = _iso(window_end + dt.timedelta(days=rng.randint(20, 90)))
        _record_wo(recorder, df, idx, "future_date", "close_dt")
    completed = [i for i in completed if i not in set(take(3))]

    # --- negative values -----------------------------------------------------
    for idx, field_name, value in zip(take(3)[:3], ["total_cost", "total_cost", "downtime_hrs"], [-450.0, -1280.0, -2.5]):
        df.at[idx, field_name] = value
        _record_wo(recorder, df, idx, "negative_value", field_name, str(value))
    completed = [i for i in completed if i not in set(take(3))]

    # --- statistical outliers ------------------------------------------------
    for idx, value in zip(take(3)[:3], [312_500.0, 268_900.0, 421_750.0]):
        df.at[idx, "total_cost"] = value
        _record_wo(recorder, df, idx, "cost_outlier", "total_cost", str(value))
    completed = [i for i in completed if i not in set(take(3))]
    for idx, value in zip(take(2)[:2], [540.0, 660.0]):
        df.at[idx, "downtime_hrs"] = value
        _record_wo(recorder, df, idx, "downtime_outlier", "downtime_hrs", str(value))
    completed = [i for i in completed if i not in set(take(2))]

    # --- duplicate work-order identifiers ------------------------------------
    for idx in take(2)[:2]:
        source_idx = rng.choice([i for i in df.index if i != idx])
        df.at[idx, "wo_number"] = df.at[source_idx, "wo_number"]
        _record_wo(recorder, df, idx, "duplicate_work_order_id", "wo_number", str(df.at[idx, "wo_number"]))
    completed = [i for i in completed if i not in set(take(2))]

    # --- missing required values --------------------------------------------
    for idx in take(8)[:8]:
        df.at[idx, "tech_name"] = None
        _record_wo(recorder, df, idx, "missing_required_value", "tech_name")
    completed = [i for i in completed if i not in set(take(8))]
    cm_rows = df.index[(df["wo_type"] == "CM") & df["failure_code"].notna()].tolist()
    rng.shuffle(cm_rows)
    for idx in cm_rows[:4]:
        df.at[idx, "failure_code"] = None
        _record_wo(recorder, df, idx, "missing_required_value", "failure_code")
    for idx in take(3)[:3]:
        df.at[idx, "labor_hrs"] = None
        _record_wo(recorder, df, idx, "missing_required_value", "labor_hrs")
    completed = [i for i in completed if i not in set(take(3))]

    # --- invalid tag formats -------------------------------------------------
    for idx, value in zip(take(3)[:3], ["PUMP101", "P--10X", "P 101 A"]):
        df.at[idx, "equip_tag"] = value
        _record_wo(recorder, df, idx, "invalid_tag_format", "equip_tag", value)
    completed = [i for i in completed if i not in set(take(3))]

    # --- orphan asset references --------------------------------------------
    for idx, value in zip(take(6)[:6], ["P-999", "C-888", "HX-777", "M-666", "V-555", "CH-444"]):
        df.at[idx, "equip_tag"] = value
        _record_wo(recorder, df, idx, "orphan_asset_reference", "equip_tag", value)
    completed = [i for i in completed if i not in set(take(6))]

    # --- invalid controlled vocabulary values -------------------------------
    enum_injections = [
        ("priority_cd", "P9"),
        ("priority_cd", "P0"),
        ("wo_status", "SNAFU"),
        ("wo_type", "WIDGET"),
    ]
    for (field_name, value), idx in zip(enum_injections, take(4)[:4]):
        df.at[idx, field_name] = value
        _record_wo(recorder, df, idx, "invalid_enum_value", field_name, value)

    # --- harmless formatting variants (auto-remediated, not defects) --------
    variant_rows = df.index[df["wo_status"] == "Completed"].tolist()
    rng.shuffle(variant_rows)
    for idx in variant_rows[:25]:
        df.at[idx, "wo_status"] = rng.choice(["Complete", "closed", "COMPLETE"])
    for idx in variant_rows[25:45]:
        df.at[idx, "wo_type"] = rng.choice(["Preventive", "Repair", "Insp", "Calibration"])
    for idx in variant_rows[45:70]:
        df.at[idx, "priority_cd"] = rng.choice(["1", "2", "3", "High", "Low"])
    for idx in variant_rows[70:95]:
        current = df.at[idx, "labor_hrs"]
        if pd.notna(current):
            hours = float(current)
            df.at[idx, "labor_hrs"] = rng.choice(
                [f"{hours:.1f}h", f"{hours:.1f} hrs", f"{hours * 60:.0f} min", f"{hours / 8:.2f}d"]
            )
    for idx in variant_rows[95:115]:
        current = df.at[idx, "total_cost"]
        if pd.notna(current):
            df.at[idx, "total_cost"] = f"${float(current):,.2f}"

    return df


def inject_equipment_defects(
    rng: random.Random,
    assets: pd.DataFrame,
    recorder: DefectRecorder,
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    """Build the CMMS equipment table and return (equipment, register, defects)."""
    equipment = pd.DataFrame(
        {
            "equip_id": [f"EQ-{i + 1:04d}" for i in range(len(assets))],
            "tag_no": assets["asset_id"].values,
            "equip_desc": assets["asset_name"].values,
            "equip_class": [TYPE_BY_NAME[t].cmms_class for t in assets["asset_type"]],
            "site_code": assets["site_code"].values,
            "manufacturer": assets["manufacturer"].values,
            "model_no": assets["model"].values,
            "install_dt": [_iso(d) for d in assets["install_date"]],
            "crit_code": assets["criticality"].map({"A": "1", "B": "2", "C": "3", "D": "4"}).values,
            "status_code": assets["status"].map(
                {"IN_SERVICE": "INS", "STANDBY": "SBY", "UNDER_REPAIR": "REP", "DECOMMISSIONED": "DEC"}
            ).values,
            "parent_tag": assets["parent_asset_id"].values,
            "last_sync": [_iso(d) for d in assets["last_updated"]],
        }
    )

    register = assets.copy()

    equipment = equipment.astype(object)

    # register-only assets (never loaded into the CMMS)
    register_only = rng.sample(list(register["asset_id"]), 5)
    equipment = equipment[~equipment["tag_no"].isin(register_only)].reset_index(drop=True)
    for tag in register_only:
        recorder.add("asset_missing_in_cmms", "asset_reconciliation", tag, "asset_id")

    # CMMS-only assets (created in the field, never registered)
    extra_rows = []
    for i, (prefix, cls) in enumerate([("P", "PUMP"), ("V", "VALVE"), ("FN", "FAN")]):
        tag = f"{prefix}-4{i + 1:02d}"
        extra_rows.append(
            {
                "equip_id": f"EQ-9{i + 1:03d}",
                "tag_no": tag,
                "equip_desc": "Field-installed asset (unregistered)",
                "equip_class": cls,
                "site_code": "NF",
                "manufacturer": "Unknown",
                "model_no": "N/A",
                "install_dt": "2023-08-01",
                "crit_code": "3",
                "status_code": "INS",
                "parent_tag": None,
                "last_sync": "2026-02-01",
            }
        )
        recorder.add("asset_missing_in_register", "asset_reconciliation", tag, "asset_id")
    equipment = pd.concat([equipment, pd.DataFrame(extra_rows)], ignore_index=True)

    # tag alias variants (should be resolved automatically by normalization)
    alias_targets = equipment.sample(6, random_state=7).index.tolist()
    for position, idx in enumerate(alias_targets):
        tag = str(equipment.at[idx, "tag_no"])
        if position == 0:
            new_tag = tag.replace("-", " ")
        elif position == 1:
            new_tag = tag.lower()
        elif position == 2:
            new_tag = tag.replace("-", "_")
        elif position == 3:
            new_tag = tag + "  "
        elif "0" in tag:
            new_tag = tag.replace("0", "O", 1)  # OCR confusion in the numeric segment
        else:
            new_tag = tag.lower()
        equipment.at[idx, "tag_no"] = new_tag

    # field conflicts between register and CMMS (values chosen to differ from the register)
    conflict_pool = equipment[equipment["tag_no"].str.match(r"^[A-Z]{1,2}-\d{3}$", na=False)].index.tolist()
    rng.shuffle(conflict_pool)
    register_by_tag = {str(row["asset_id"]): row for _, row in register.iterrows()}
    crit_codes = {"A": "1", "B": "2", "C": "3", "D": "4"}
    status_codes = {"IN_SERVICE": "INS", "STANDBY": "SBY", "UNDER_REPAIR": "REP", "DECOMMISSIONED": "DEC"}
    conflict_fields = [
        "criticality", "criticality", "criticality", "status", "status",
        "manufacturer", "manufacturer", "install_date", "install_date",
    ]
    for field_name, idx in zip(conflict_fields, conflict_pool):
        tag = str(equipment.at[idx, "tag_no"]).strip().upper()
        row = register_by_tag.get(tag)
        if row is None:
            continue
        if field_name == "criticality":
            current = crit_codes.get(str(row["criticality"]), "3")
            value = next(code for code in ("1", "2", "3", "4") if code != current)
            equipment.at[idx, "crit_code"] = value
        elif field_name == "status":
            current = status_codes.get(str(row["status"]), "INS")
            value = next(code for code in ("INS", "SBY", "REP") if code != current)
            equipment.at[idx, "status_code"] = value
        elif field_name == "manufacturer":
            current = str(row["manufacturer"])
            value = "Unknown Vendor" if current != "Unknown Vendor" else "OEM (rebadged)"
            equipment.at[idx, "manufacturer"] = value
        else:
            current = str(row["install_date"])
            value = "1995-06-01" if current != "1995-06-01" else "1994-03-15"
            equipment.at[idx, "install_dt"] = value
        recorder.add("asset_field_conflict", "asset_reconciliation", tag, field_name, str(value))

    # duplicate asset rows in the register (case / whitespace / dash variants)
    duplicates = register.sample(3, random_state=11)
    dup_rows = []
    variant_styles = [
        lambda tag: tag + " ",
        lambda tag: tag.lower(),
        lambda tag: tag.replace("-", "\u2013"),
    ]
    for (_, row), style in zip(duplicates.iterrows(), variant_styles):
        base = str(row["asset_id"])
        variant = style(base)
        copy = row.copy()
        copy["asset_id"] = variant
        dup_rows.append(copy)
        recorder.add("duplicate_asset_record", "asset_register", base, "asset_id", variant)
    register = pd.concat([register, pd.DataFrame(dup_rows)], ignore_index=True)

    return equipment, register, []


def inject_legacy_defects(
    rng: random.Random,
    work_orders: pd.DataFrame,
    assets: pd.DataFrame,
    cutover: dt.date,
    recorder: DefectRecorder,
) -> pd.DataFrame:
    """Build the legacy export (pre-cutover WOs) and record migration defects."""

    def legacy_date(value: Any) -> str:
        if value is None or (not isinstance(value, str) and pd.isna(value)):
            return ""
        try:
            return _us(dt.date.fromisoformat(str(value)[:10]))
        except ValueError:
            return ""

    pre = work_orders[work_orders["create_dt"].astype(str).str[:10] <= cutover.isoformat()].copy()
    pre = pre[pre["wo_number"].notna()]

    legacy = pd.DataFrame(
        {
            "WO_NUM": pre["wo_number"].values,
            "TAG": pre["equip_tag"].values,
            "TYPE": pre["wo_type"].values,
            "PRIORITY": pre["priority_cd"].values,
            "STATUS": pre["wo_status"].values,
            "DESCRIPTION": pre["description"].values,
            "FAIL_CODE": pre["failure_code"].values,
            "CREATED": [legacy_date(v) for v in pre["create_dt"]],
            "SCHEDULED": [legacy_date(v) for v in pre["sched_dt"]],
            "STARTED": [legacy_date(v) for v in pre["start_dt"]],
            "COMPLETED": [legacy_date(v) for v in pre["close_dt"]],
            "LABOR": pre["labor_hrs"].values,
            "DOWNTIME": pre["downtime_hrs"].values,
            "COST": pre["total_cost"].values,
            "TECH": pre["tech_name"].values,
        }
    ).reset_index(drop=True)

    # work orders lost during migration
    asset_tags = list(assets["asset_id"])
    for i in range(5):
        wo_num = f"WO-LG-{9001 + i}"
        tag = rng.choice(asset_tags)
        created = cutover - dt.timedelta(days=rng.randint(30, 300))
        legacy.loc[len(legacy)] = {
            "WO_NUM": wo_num,
            "TAG": tag,
            "TYPE": "CM",
            "PRIORITY": "P3",
            "STATUS": "Completed",
            "DESCRIPTION": "Legacy corrective work (not migrated)",
            "FAIL_CODE": "F-MECH",
            "CREATED": _us(created),
            "SCHEDULED": _us(_add_days(created, 1)),
            "STARTED": _us(_add_days(created, 2)),
            "COMPLETED": _us(_add_days(created, 4)),
            "LABOR": 4.0,
            "DOWNTIME": 6.0,
            "COST": 780.0,
            "TECH": "Marcus Bell",
        }
        recorder.add("wo_missing_in_cmms", "wo_reconciliation", wo_num, "wo_number")

    # field drift on shared work orders: choose clean rows so each conflict is unambiguous
    clean_cost = pd.to_numeric(legacy["COST"], errors="coerce")
    shared = legacy.index[
        legacy["WO_NUM"].str.startswith("WO-0", na=False)
        & legacy["STATUS"].isin(["Completed", "Complete", "closed"])
        & legacy["COMPLETED"].str.match(r"^\d{2}/\d{2}/\d{4}$", na=False)
        & clean_cost.between(1, 50_000)
        & legacy["TECH"].notna()
    ].tolist()
    rng.shuffle(shared)
    drift = [
        ("STATUS", "Open"),
        ("COST", 9999.0),
        ("COMPLETED", "01/15/1999"),
        ("STATUS", "Cancelled"),
    ]
    for (field_name, value), idx in zip(drift, shared):
        wo_num = legacy.at[idx, "WO_NUM"]
        legacy.at[idx, field_name] = value
        recorder.add("wo_field_conflict", "wo_reconciliation", str(wo_num), field_name.lower(), str(value))

    return legacy


# --------------------------------------------------------------------------- #
# Top-level build
# --------------------------------------------------------------------------- #
def generate_dataset(cfg: PipelineConfig) -> SyntheticDataset:
    rng = random.Random(cfg.seed)
    np_rng = np.random.default_rng(cfg.seed)
    recorder = DefectRecorder()

    window_end = cfg.window_end or dt.date(2026, 6, 30)
    window_start = cfg.window_start or (window_end - dt.timedelta(days=730))

    assets = build_assets(rng, window_end)
    task_library = build_task_library()
    scope_docs = build_scope_docs(task_library)

    bad_actor_pool = assets[assets["criticality"].isin(["A", "B"])]["asset_id"].tolist()
    bad_actors = set(rng.sample(bad_actor_pool, 8))

    pm_plan, pm_wos = build_pm_plan_and_pm_work_orders(
        rng, np_rng, assets, task_library, window_start, window_end, recorder
    )
    cm_wos = build_corrective_work_orders(rng, np_rng, assets, window_start, window_end, bad_actors)
    routine_wos = build_routine_work_orders(rng, assets, window_start, window_end)
    backlog_wos = build_backlog(rng, assets, window_end)

    work_orders = pd.DataFrame(pm_wos + cm_wos + routine_wos + backlog_wos)
    work_orders["create_sort"] = pd.to_datetime(work_orders["create_dt"], errors="coerce", format="mixed")
    work_orders = work_orders.sort_values("create_sort").drop(columns="create_sort").reset_index(drop=True)
    seq = 0
    for idx in work_orders.index:
        if pd.isna(work_orders.at[idx, "wo_number"]):
            seq += 1
            work_orders.at[idx, "wo_number"] = f"WO-{seq:06d}"

    work_orders = inject_work_order_defects(rng, work_orders, window_end, recorder)

    equipment, register, _ = inject_equipment_defects(rng, assets, recorder)

    cutover = window_start + dt.timedelta(days=365)
    legacy = inject_legacy_defects(rng, work_orders, assets, cutover, recorder)

    # scope document defects
    recorder.add("scope_coverage_gap", "pm_reconciliation", "Agitator", "asset_type", "no O&M scope document on file")
    recorder.add("scope_revision_mismatch", "pm_reconciliation", "Boiler", "revision", "doc Rev 2 vs plan Rev 3")
    recorder.add("pm_frequency_mismatch", "pm_reconciliation", "PM-V-002", "freq", "doc Quarterly vs plan Monthly")

    ground_truth = recorder.to_payload(cfg.seed)

    LOGGER.info(
        "Generated %d assets, %d work orders, %d PM plan rows, %d legacy rows, %d labelled defects",
        len(assets),
        len(work_orders),
        len(pm_plan),
        len(legacy),
        len(recorder.items),
    )
    return SyntheticDataset(
        assets=assets,
        register=register,
        equipment=equipment,
        work_orders=work_orders,
        legacy_wos=legacy,
        pm_plan=pm_plan,
        task_library=task_library,
        scope_docs=scope_docs,
        ground_truth=ground_truth,
        window_start=window_start,
        window_end=window_end,
    )
