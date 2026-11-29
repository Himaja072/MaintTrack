"""Task-selection analysis: map observed failure modes to preventive scope coverage."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..config import PipelineConfig
from ..standardize import StandardizedData
from ..utils import safe_div
from .reliability import completed_failures, to_datetime

FAILURE_MODE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "F-MECH": ("lubric", "bearing", "align", "overhaul", "tension", "chain", "belt", "coupling", "runout"),
    "F-ELEC": ("insulation", "winding", "terminal", "electrical", "cable", "thermograph"),
    "F-LEAK": ("seal", "leak", "gasket", "packing", "refrigerant", "flush"),
    "F-VIB": ("vibration", "balance", "runout", "alignment"),
    "F-OVERHEAT": ("temperature", "cooling", "thermograph", "cooler", "coil", "chemistry", "blowdown"),
    "F-SOFT": ("control", "calibrat", "positioner", "stroke", "alarm", "scada"),
    "F-BLOCK": ("clean", "flush", "strainer", "filter", "fouling", "tube"),
    "F-CORR": ("corrosion", "coating", "refractory", "tube", "inspect"),
}

LOW_FREQUENCY = {"ANNUAL", "BIENNIAL", "SEMI_ANNUAL"}


def _covering_tasks(tasks: pd.DataFrame, failure_code: str) -> pd.DataFrame:
    keywords = FAILURE_MODE_KEYWORDS.get(failure_code, ())
    if not keywords or tasks.empty:
        return tasks.iloc[0:0]
    mask = tasks["task_name"].fillna("").str.lower().apply(lambda name: any(keyword in name for keyword in keywords))
    return tasks[mask]


def task_selection_summary(sd: StandardizedData, cfg: PipelineConfig) -> dict[str, Any]:
    failures = completed_failures(sd.work_orders_cmms)
    asset_type_map = dict(zip(sd.golden["asset_id"], sd.golden["asset_type"]))
    failures = failures.assign(asset_type=failures["asset_id"].map(asset_type_map))
    failures = failures[
        failures["failure_code"].notna() & (failures["failure_code"] != "N/A") & failures["asset_type"].notna()
    ]

    library = sd.task_library.copy()
    library["task_name"] = library["task_name"].fillna("")

    rows: list[dict[str, Any]] = []
    for asset_type, group in failures.groupby("asset_type"):
        tasks = library[library["asset_type"] == asset_type]
        total = len(group)
        downtime_total = float(group["downtime_hours"].fillna(0).sum())
        for failure_code, mode_group in group.groupby("failure_code"):
            covering = _covering_tasks(tasks, failure_code)
            share = safe_div(len(mode_group), total, 0.0)
            if covering.empty:
                coverage = "GAP"
                recommendation = f"Add a preventive task addressing {failure_code.lower().replace('f-', '')} failures"
            elif share >= 0.25 and set(covering["frequency"].dropna()) <= LOW_FREQUENCY:
                coverage = "UNDER-COVERED"
                recommendation = (
                    f"Increase frequency of {', '.join(sorted(covering['task_id']))} "
                    f"given {share:.0%} of failures"
                )
            else:
                coverage = "COVERED"
                recommendation = "Maintain current scope"
            rows.append(
                {
                    "asset_type": asset_type,
                    "failure_code": failure_code,
                    "failure_description": cfg.failure_codes.get(failure_code, ""),
                    "failures": len(mode_group),
                    "downtime_hours": round(float(mode_group["downtime_hours"].fillna(0).sum()), 1),
                    "failure_share": round(share, 4),
                    "downtime_share": round(safe_div(float(mode_group["downtime_hours"].fillna(0).sum()), downtime_total, 0.0), 4),
                    "covering_tasks": ", ".join(sorted(covering["task_id"])) if not covering.empty else "—",
                    "coverage_status": coverage,
                    "recommended_action": recommendation,
                }
            )
    selection = pd.DataFrame(rows)
    if not selection.empty:
        selection = selection.sort_values(["coverage_status", "failures"], ascending=[True, False]).reset_index(drop=True)

    pm = sd.pm_plan.copy()
    pm["due_ts"] = to_datetime(pm["due_date"])
    pm["completed_ts"] = to_datetime(pm["completed_date"])
    grace = pd.Timedelta(days=int(cfg.thresholds["pm_grace_days"]))
    pm["on_time"] = pm["completed_ts"].notna() & (pm["completed_ts"] <= pm["due_ts"] + grace)
    effectiveness = (
        pm.groupby("task_id", observed=True)
        .agg(
            planned_occurrences=("pm_id", "count"),
            completed_occurrences=("completed_ts", lambda values: int(values.notna().sum())),
            on_time_occurrences=("on_time", "sum"),
        )
        .reset_index()
    )
    effectiveness["on_time_rate"] = np.where(
        effectiveness["planned_occurrences"] > 0,
        effectiveness["on_time_occurrences"] / effectiveness["planned_occurrences"].replace(0, np.nan),
        np.nan,
    )
    effectiveness = effectiveness.merge(
        library[["task_id", "asset_type", "task_name", "frequency", "estimated_hours"]],
        on="task_id",
        how="left",
    )
    effectiveness = effectiveness.sort_values(["asset_type", "task_id"]).reset_index(drop=True)

    coverage_counts = selection["coverage_status"].value_counts().to_dict() if not selection.empty else {}
    return {
        "task_selection": selection,
        "task_effectiveness": effectiveness,
        "coverage_summary": coverage_counts,
        "gap_count": int(coverage_counts.get("GAP", 0)),
    }
