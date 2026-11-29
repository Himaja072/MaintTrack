"""Pipeline configuration: paths, thresholds and controlled vocabularies."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .utils import read_json, to_native

DEFAULT_THRESHOLDS: dict[str, Any] = {
    "max_labor_hours": 24.0,
    "max_downtime_hours": 720.0,
    "max_cost": 500_000.0,
    "min_install_year": 1950,
    "stale_days": 400,
    "outlier_iqr_factor": 3.0,
    "cost_outlier_floor": 25_000.0,
    "downtime_outlier_hours": 336.0,
    "future_tolerance_days": 7,
    "pm_grace_days": 7,
    "repeat_failure_window_days": 30,
    "fuzzy_match_cutoff": 0.90,
    "backlog_buckets": [7, 30, 90],
    "p1_response_hours": 24,
    "p2_response_hours": 72,
}

DEFAULT_VOCABULARIES: dict[str, dict[str, str]] = {
    "criticality": {
        "a": "A", "1": "A", "critical": "A", "high": "A", "very high": "A",
        "b": "B", "2": "B", "medium": "B", "moderate": "B",
        "c": "C", "3": "C", "low": "C",
        "d": "D", "4": "D", "non-critical": "D", "noncritical": "D", "lowest": "D",
    },
    "priority": {
        "p1": "P1", "1": "P1", "emergency": "P1", "urgent": "P1", "critical": "P1",
        "p2": "P2", "2": "P2", "high": "P2",
        "p3": "P3", "3": "P3", "medium": "P3", "normal": "P3", "routine": "P3",
        "p4": "P4", "4": "P4", "low": "P4", "planned": "P4",
    },
    "wo_status": {
        "completed": "COMPLETED", "complete": "COMPLETED", "closed": "COMPLETED",
        "done": "COMPLETED", "finish": "COMPLETED", "finished": "COMPLETED",
        "open": "OPEN", "new": "OPEN", "requested": "OPEN",
        "in progress": "IN_PROGRESS", "in-progress": "IN_PROGRESS", "wip": "IN_PROGRESS",
        "started": "IN_PROGRESS", "on hold": "ON_HOLD", "hold": "ON_HOLD", "waiting": "ON_HOLD",
        "cancelled": "CANCELLED", "canceled": "CANCELLED", "void": "CANCELLED",
    },
    "wo_type": {
        "pm": "PM", "preventive": "PM", "preventative": "PM", "planned": "PM",
        "cm": "CM", "corrective": "CM", "repair": "CM", "breakdown": "CM",
        "em": "EM", "emergency": "EM",
        "pdm": "PDM", "predictive": "PDM", "condition": "PDM",
        "inspection": "INSPECTION", "insp": "INSPECTION", "inspect": "INSPECTION",
        "calibration": "CALIBRATION", "cal": "CALIBRATION",
    },
    "asset_status": {
        "in service": "IN_SERVICE", "inservice": "IN_SERVICE", "operational": "IN_SERVICE",
        "running": "IN_SERVICE", "active": "IN_SERVICE", "ins": "IN_SERVICE",
        "standby": "STANDBY", "spare": "STANDBY", "idle": "STANDBY", "sby": "STANDBY",
        "under repair": "UNDER_REPAIR", "repair": "UNDER_REPAIR", "in repair": "UNDER_REPAIR", "rep": "UNDER_REPAIR",
        "decommissioned": "DECOMMISSIONED", "retired": "DECOMMISSIONED", "out of service": "DECOMMISSIONED",
        "dec": "DECOMMISSIONED",
    },
    "asset_type": {
        "pump": "Pump", "pumps": "Pump", "centrifugal pump": "Pump",
        "compressor": "Compressor", "compressors": "Compressor", "air compressor": "Compressor", "comp": "Compressor",
        "motor": "Motor", "motors": "Motor", "electric motor": "Motor",
        "valve": "Valve", "valves": "Valve", "control valve": "Valve",
        "heat exchanger": "Heat Exchanger", "heat exchangers": "Heat Exchanger", "hx": "Heat Exchanger",
        "conveyor": "Conveyor", "conveyors": "Conveyor", "belt conveyor": "Conveyor", "conv": "Conveyor",
        "chiller": "Chiller", "chillers": "Chiller", "water chiller": "Chiller", "chil": "Chiller",
        "boiler": "Boiler", "boilers": "Boiler", "steam boiler": "Boiler", "boil": "Boiler",
        "fan": "Fan", "fans": "Fan", "blower": "Fan",
        "agitator": "Agitator", "agitators": "Agitator", "mixer": "Agitator", "agit": "Agitator",
    },
    "plan_status": {
        "open": "OPEN", "scheduled": "SCHEDULED", "overdue": "OVERDUE",
        "completed": "COMPLETED", "complete": "COMPLETED", "closed": "COMPLETED", "cancelled": "CANCELLED",
    },
    "frequency": {
        "daily": "DAILY", "d": "DAILY", "shift": "DAILY",
        "weekly": "WEEKLY", "w": "WEEKLY",
        "monthly": "MONTHLY", "m": "MONTHLY",
        "quarterly": "QUARTERLY", "q": "QUARTERLY", "3 monthly": "QUARTERLY",
        "semi-annual": "SEMI_ANNUAL", "semiannual": "SEMI_ANNUAL", "6 monthly": "SEMI_ANNUAL",
        "annual": "ANNUAL", "yearly": "ANNUAL", "y": "ANNUAL", "12 monthly": "ANNUAL",
        "2 yearly": "BIENNIAL", "biennial": "BIENNIAL", "24 monthly": "BIENNIAL",
    },
}

FAILURE_CODES: dict[str, str] = {
    "F-MECH": "Mechanical failure (wear, seizure, misalignment)",
    "F-ELEC": "Electrical failure (motor, wiring, controls)",
    "F-LEAK": "Leak / seal or gasket failure",
    "F-VIB": "Excessive vibration",
    "F-OVERHEAT": "Overheating",
    "F-SOFT": "Control / software fault",
    "F-BLOCK": "Blockage / fouling",
    "F-CORR": "Corrosion / erosion",
    "N/A": "Not applicable / no failure recorded",
}


@dataclass
class PipelineConfig:
    """Resolved runtime configuration for a pipeline execution."""

    data_dir: Path = Path("data/raw")
    output_dir: Path = Path("outputs")
    build_dir: Path = Path("build")
    company: str = "MaintTrack Analytics"
    author: str = "Reliability Engineering"
    title: str = "Maintenance Data Verification & Technical Documentation"
    seed: int = 42
    window_start: dt.date | None = None
    window_end: dt.date | None = None
    date_dayfirst: bool = False
    thresholds: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_THRESHOLDS))
    vocabularies: dict[str, dict[str, str]] = field(default_factory=lambda: {k: dict(v) for k, v in DEFAULT_VOCABULARIES.items()})
    failure_codes: dict[str, str] = field(default_factory=lambda: dict(FAILURE_CODES))

    def __post_init__(self) -> None:
        for key in ("data_dir", "output_dir", "build_dir"):
            setattr(self, key, Path(getattr(self, key)).expanduser())

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path: str | Path | None = None) -> PipelineConfig:
        cfg = cls()
        if path is None:
            return cfg
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"configuration file not found: {path}")
        try:
            payload = read_json(path)
        except json.JSONDecodeError as error:
            raise ValueError(f"configuration file is not valid JSON ({path}): {error}") from error
        base = path.resolve().parent.parent

        for key in ("data_dir", "output_dir", "build_dir"):
            if key in payload:
                raw = Path(payload[key])
                setattr(cfg, key, raw if raw.is_absolute() else (base / raw).resolve())
        for key in ("company", "author", "title", "date_dayfirst"):
            if key in payload:
                setattr(cfg, key, payload[key])
        if "seed" in payload:
            cfg.seed = int(payload["seed"])
        for key in ("window_start", "window_end"):
            if payload.get(key):
                setattr(cfg, key, dt.date.fromisoformat(payload[key]))
        cfg.thresholds.update(payload.get("thresholds", {}))
        for vocab, mapping in payload.get("vocabularies", {}).items():
            cfg.vocabularies.setdefault(vocab, {}).update(mapping)
        if payload.get("failure_codes"):
            cfg.failure_codes = dict(payload["failure_codes"])
        return cfg

    def to_dict(self) -> dict[str, Any]:
        return to_native(
            {
                "data_dir": str(self.data_dir),
                "output_dir": str(self.output_dir),
                "build_dir": str(self.build_dir),
                "company": self.company,
                "author": self.author,
                "title": self.title,
                "seed": self.seed,
                "window_start": self.window_start,
                "window_end": self.window_end,
                "date_dayfirst": self.date_dayfirst,
                "thresholds": self.thresholds,
                "vocabularies": self.vocabularies,
                "failure_codes": self.failure_codes,
            }
        )

    # ------------------------------------------------------------------ paths
    @property
    def paths(self) -> dict[str, Path]:
        raw = self.data_dir
        return {
            "asset_register": raw / "asset_register.xlsx",
            "cmms_db": raw / "cmms.sqlite",
            "legacy_wo": raw / "legacy_wo_history.csv",
            "scope_dir": raw / "scope_docs",
            "ground_truth": raw / "ground_truth.json",
            "data_dictionary": raw / "data_dictionary.json",
            "processed_dir": Path("data/processed"),
        }
