"""Bottleneck analytics: backlog ageing, throughput, PM compliance and workload."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..config import PipelineConfig
from ..standardize import StandardizedData
from ..utils import safe_div
from .reliability import to_datetime

OPEN_STATUSES = ("OPEN", "IN_PROGRESS", "ON_HOLD")
PRIORITY_TARGET_DAYS = {"P1": 1, "P2": 3, "P3": 7, "P4": 30}


def bottleneck_summary(sd: StandardizedData, cfg: PipelineConfig) -> dict[str, Any]:
    window_end = pd.Timestamp(sd.window_end)
    window_days = max((sd.window_end - sd.window_start).days, 1)
    work_orders = sd.work_orders_cmms.copy()
    work_orders = work_orders[work_orders["record_status"] != "QUARANTINED"].copy()
    work_orders["created_ts"] = to_datetime(work_orders["created_date"])
    work_orders["scheduled_ts"] = to_datetime(work_orders["scheduled_date"])
    work_orders["started_ts"] = to_datetime(work_orders["started_date"])
    work_orders["completed_ts"] = to_datetime(work_orders["completed_date"])

    # ------------------------------------------------------------------ backlog
    open_mask = work_orders["status"].isin(OPEN_STATUSES) & work_orders["completed_ts"].isna()
    open_wos = work_orders[open_mask].copy()
    open_wos["age_days"] = (window_end - open_wos["created_ts"]).dt.days.clip(lower=0)
    buckets = [int(value) for value in cfg.thresholds["backlog_buckets"]]
    labels = [f"0-{buckets[0]}", f"{buckets[0] + 1}-{buckets[1]}", f"{buckets[1] + 1}-{buckets[2]}", f"{buckets[2]}+"]
    open_wos["age_bucket"] = pd.cut(
        open_wos["age_days"], bins=[-1, *buckets, 10**6], labels=labels
    )
    aging = (
        open_wos.groupby(["age_bucket", "priority"], observed=True)
        .agg(count=("wo_id", "count"), labor_hours=("labor_hours", "sum"), cost=("cost", "sum"))
        .reset_index()
    )
    aging_pivot = (
        open_wos.pivot_table(index="age_bucket", columns="priority", values="wo_id", aggfunc="count", fill_value=0, observed=True)
        .reindex(labels, fill_value=0)
    )
    aging_pivot["Total"] = aging_pivot.sum(axis=1)
    oldest = (
        open_wos.sort_values("age_days", ascending=False)
        .head(20)[["wo_id", "asset_id", "wo_type", "priority", "status", "created_date", "age_days", "labor_hours", "technician"]]
        .reset_index(drop=True)
    )

    # --------------------------------------------------------------- throughput
    work_orders["created_month"] = work_orders["created_ts"].dt.to_period("M")
    work_orders["completed_month"] = work_orders["completed_ts"].dt.to_period("M")
    created = work_orders["created_month"].value_counts().sort_index()
    completed = work_orders["completed_month"].value_counts().sort_index()
    months = sorted({period for period in created.index if pd.notna(period)} | {period for period in completed.index if pd.notna(period)})
    monthly = pd.DataFrame(
        {
            "month": [str(period) for period in months],
            "created": [int(created.get(period, 0)) for period in months],
            "completed": [int(completed.get(period, 0)) for period in months],
        }
    )
    monthly["net"] = monthly["created"] - monthly["completed"]
    monthly["backlog"] = monthly["net"].cumsum()

    # ------------------------------------------------------------ PM compliance
    pm = sd.pm_plan.copy()
    pm["due_ts"] = to_datetime(pm["due_date"])
    pm["completed_ts"] = to_datetime(pm["completed_date"])
    pm = pm[pm["due_ts"].notna() & (pm["due_ts"] <= window_end)].copy()
    grace = pd.Timedelta(days=int(cfg.thresholds["pm_grace_days"]))
    pm["on_time"] = pm["completed_ts"].notna() & (pm["completed_ts"] <= pm["due_ts"] + grace)
    pm["late"] = pm["completed_ts"].notna() & ~pm["on_time"]
    pm["missed"] = pm["completed_ts"].isna()
    pm["due_month"] = pm["due_ts"].dt.to_period("M").astype(str)

    def _pm_rollup(group: pd.DataFrame) -> pd.Series:
        return pd.Series(
            {
                "due": len(group),
                "completed": int(group["completed_ts"].notna().sum()),
                "on_time": int(group["on_time"].sum()),
                "late": int(group["late"].sum()),
                "missed": int(group["missed"].sum()),
            }
        )

    pm_by_month = pm.groupby("due_month", observed=True).apply(_pm_rollup, include_groups=False).reset_index()
    pm_by_month["compliance_rate"] = pm_by_month["on_time"] / pm_by_month["due"].replace(0, np.nan)

    pm_by_crew = pm.groupby("crew", observed=True).apply(_pm_rollup, include_groups=False).reset_index()
    pm_by_crew["compliance_rate"] = pm_by_crew["on_time"] / pm_by_crew["due"].replace(0, np.nan)
    pm_by_crew = pm_by_crew.sort_values("compliance_rate")

    # ----------------------------------------------------------- workload
    completed_wos = work_orders[work_orders["completed_ts"].notna()]
    workload = (
        completed_wos.groupby("technician")
        .agg(completed_wos=("wo_id", "count"), labor_hours=("labor_hours", "sum"), cost=("cost", "sum"))
        .reset_index()
    )
    open_by_technician = open_wos.groupby("technician").size().rename("open_wos").reset_index()
    workload = workload.merge(open_by_technician, on="technician", how="outer").fillna({"completed_wos": 0, "labor_hours": 0.0, "cost": 0.0, "open_wos": 0})
    workload["avg_hours_per_wo"] = np.where(
        workload["completed_wos"] > 0, workload["labor_hours"] / workload["completed_wos"].replace(0, np.nan), np.nan
    )
    available_hours = max(window_days / 7 * 40, 1)
    workload["utilization"] = workload["labor_hours"] / available_hours
    workload = workload.sort_values("labor_hours", ascending=False).reset_index(drop=True)

    # --------------------------------------------------------- priority response
    responded = work_orders[work_orders["created_ts"].notna() & work_orders["started_ts"].notna()].copy()
    responded["response_days"] = (responded["started_ts"] - responded["created_ts"]).dt.total_seconds() / 86_400
    response_rows = []
    for priority, group in responded.groupby("priority"):
        target = PRIORITY_TARGET_DAYS.get(priority, 30)
        response_rows.append(
            {
                "priority": priority,
                "count": len(group),
                "mean_response_days": round(float(group["response_days"].mean()), 2),
                "p90_response_days": round(float(group["response_days"].quantile(0.9)), 2),
                "within_target": float((group["response_days"] <= target).mean()),
                "target_days": target,
            }
        )
    response = pd.DataFrame(response_rows).sort_values("priority").reset_index(drop=True)

    # --------------------------------------------------------- schedule adherence
    with_schedule = work_orders[work_orders["scheduled_ts"].notna() & work_orders["completed_ts"].notna()]
    on_schedule = (with_schedule["completed_ts"] <= with_schedule["scheduled_ts"] + pd.Timedelta(days=int(cfg.thresholds["pm_grace_days"]))).mean()

    backlog_p1_over = int(
        ((open_wos["priority"] == "P1") & (open_wos["age_days"] > PRIORITY_TARGET_DAYS["P1"])).sum()
    )
    kpis = {
        "pm_due": int(len(pm)),
        "pm_on_time": int(pm["on_time"].sum()),
        "pm_compliance": float(safe_div(int(pm["on_time"].sum()), len(pm), 0.0)),
        "pm_missed": int(pm["missed"].sum()),
        "backlog_count": int(len(open_wos)),
        "backlog_labor_hours": float(open_wos["labor_hours"].fillna(0).sum()),
        "backlog_avg_age_days": float(open_wos["age_days"].mean()) if len(open_wos) else 0.0,
        "backlog_max_age_days": int(open_wos["age_days"].max()) if len(open_wos) else 0,
        "backlog_p1_over_target": backlog_p1_over,
        "schedule_compliance": float(on_schedule) if len(with_schedule) else 0.0,
        "mean_response_days": float(responded["response_days"].mean()) if len(responded) else 0.0,
    }

    return {
        "kpis": kpis,
        "backlog_aging": aging,
        "backlog_pivot": aging_pivot.reset_index(),
        "oldest_open": oldest,
        "monthly_throughput": monthly,
        "pm_compliance_by_month": pm_by_month,
        "pm_compliance_by_crew": pm_by_crew,
        "technician_workload": workload,
        "priority_response": response,
    }
