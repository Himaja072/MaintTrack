"""Reliability analytics: MTBF, MTTR, availability, Pareto and repeat failures."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..config import PipelineConfig
from ..standardize import StandardizedData
from ..utils import safe_div

FAILURE_TYPES = ("CM", "EM")


def to_datetime(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce")


def completed_failures(work_orders: pd.DataFrame) -> pd.DataFrame:
    mask = (
        work_orders["wo_type"].isin(FAILURE_TYPES)
        & (work_orders["status"] == "COMPLETED")
        & work_orders["completed_date"].notna()
    )
    return work_orders[mask].copy()


def reliability_summary(sd: StandardizedData, cfg: PipelineConfig) -> dict[str, Any]:
    window_days = max((sd.window_end - sd.window_start).days, 1)
    window_hours = window_days * 24

    work_orders = sd.work_orders_cmms.copy()
    quarantined = work_orders[work_orders["record_status"] == "QUARANTINED"]
    work_orders = work_orders[work_orders["record_status"] != "QUARANTINED"].copy()
    golden = sd.golden.copy()
    in_service = golden[golden["status"] == "IN_SERVICE"]
    failures = completed_failures(work_orders)

    total_downtime = float(work_orders["downtime_hours"].fillna(0).sum())
    failure_count = len(failures)
    failure_downtime = float(failures["downtime_hours"].fillna(0).sum())
    available_hours = max(in_service.shape[0] * window_hours - total_downtime, 1.0)
    mtbf = safe_div(available_hours, failure_count, float("nan"))
    mttr = safe_div(failure_downtime, failure_count, float("nan"))
    availability = safe_div(mtbf, mtbf + mttr, float("nan")) if failure_count else float("nan")

    # ---------------------------------------------------------------- by asset
    failure_agg = failures.groupby("asset_id").agg(
        failures=("wo_id", "count"),
        downtime_hours=("downtime_hours", "sum"),
        failure_cost=("cost", "sum"),
    )
    wo_agg = work_orders.groupby("asset_id").agg(
        work_orders=("wo_id", "count"),
        total_cost=("cost", "sum"),
    )
    open_mask = work_orders["status"].isin(["OPEN", "IN_PROGRESS", "ON_HOLD"]) & work_orders["completed_date"].isna()
    open_agg = work_orders[open_mask].groupby("asset_id").size().rename("open_work_orders")

    by_asset = (
        golden[["asset_id", "asset_name", "asset_type", "site", "criticality", "status"]]
        .merge(failure_agg, on="asset_id", how="left")
        .merge(wo_agg, on="asset_id", how="left")
        .merge(open_agg, on="asset_id", how="left")
    )
    for column in ("failures", "downtime_hours", "failure_cost", "work_orders", "total_cost", "open_work_orders"):
        by_asset[column] = by_asset[column].fillna(0)
    by_asset["failures"] = by_asset["failures"].astype(int)
    by_asset["work_orders"] = by_asset["work_orders"].astype(int)
    by_asset["open_work_orders"] = by_asset["open_work_orders"].astype(int)
    by_asset["available_hours"] = window_hours - by_asset["downtime_hours"]
    by_asset["mtbf_hours"] = np.where(
        by_asset["failures"] > 0, by_asset["available_hours"] / by_asset["failures"].replace(0, np.nan), np.nan
    )
    by_asset["mttr_hours"] = np.where(
        by_asset["failures"] > 0, by_asset["downtime_hours"] / by_asset["failures"].replace(0, np.nan), np.nan
    )
    by_asset["availability"] = np.where(
        by_asset["mtbf_hours"].notna() & by_asset["mttr_hours"].notna(),
        by_asset["mtbf_hours"] / (by_asset["mtbf_hours"] + by_asset["mttr_hours"]),
        np.nan,
    )
    by_asset["cost_per_work_order"] = np.where(
        by_asset["work_orders"] > 0, by_asset["total_cost"] / by_asset["work_orders"].replace(0, np.nan), np.nan
    )
    by_asset = by_asset.sort_values(["failures", "downtime_hours"], ascending=False).reset_index(drop=True)

    # ------------------------------------------------------------- Pareto
    pareto = (
        failures.dropna(subset=["failure_code"])
        .groupby("failure_code")
        .agg(failures=("wo_id", "count"), downtime_hours=("downtime_hours", "sum"), cost=("cost", "sum"))
        .sort_values("failures", ascending=False)
        .reset_index()
    )
    pareto = pareto[pareto["failure_code"] != "N/A"].reset_index(drop=True)
    if not pareto.empty:
        pareto["share"] = pareto["failures"] / pareto["failures"].sum()
        pareto["cumulative_share"] = pareto["share"].cumsum()
        pareto["downtime_share"] = pareto["downtime_hours"] / max(pareto["downtime_hours"].sum(), 1e-9)
        pareto["cumulative_downtime_share"] = pareto["downtime_share"].cumsum()
        pareto["description"] = pareto["failure_code"].map(cfg.failure_codes)

    # ------------------------------------------------------------- bad actors
    bad_actors = by_asset[by_asset["failures"] > 0].head(10).copy()
    total_failure_downtime = max(float(failures["downtime_hours"].fillna(0).sum()), 1e-9)
    bad_actors["downtime_share"] = bad_actors["downtime_hours"] / total_failure_downtime
    bad_actors["cumulative_downtime_share"] = bad_actors["downtime_share"].cumsum()

    # --------------------------------------------------------- repeat failures
    repeat_source = failures[["wo_id", "asset_id", "failure_code", "completed_date", "downtime_hours", "cost"]].copy()
    repeat_source["completed_ts"] = to_datetime(repeat_source["completed_date"])
    repeat_source = repeat_source.dropna(subset=["failure_code", "completed_ts"])
    repeat_source = repeat_source[repeat_source["failure_code"] != "N/A"]
    repeat_source = repeat_source.sort_values(["asset_id", "failure_code", "completed_ts"])
    repeat_source["previous_date"] = repeat_source.groupby(["asset_id", "failure_code"])["completed_ts"].shift()
    repeat_source["gap_days"] = (repeat_source["completed_ts"] - repeat_source["previous_date"]).dt.days
    window = int(cfg.thresholds["repeat_failure_window_days"])
    repeat_source["is_repeat"] = repeat_source["gap_days"].notna() & (repeat_source["gap_days"] <= window)
    repeats = repeat_source[repeat_source["is_repeat"]].copy()
    repeat_rate = safe_div(len(repeats), len(repeat_source), 0.0)

    # ------------------------------------------------------------- heatmap
    asset_type_map = dict(zip(golden["asset_id"], golden["asset_type"]))
    heat_source = failures.copy()
    heat_source["asset_type"] = heat_source["asset_id"].map(asset_type_map)
    heatmap = (
        heat_source.dropna(subset=["asset_type", "failure_code"])
        .query("failure_code != 'N/A'")
        .pivot_table(index="asset_type", columns="failure_code", values="wo_id", aggfunc="count", fill_value=0)
    )
    heatmap = heatmap.reindex(sorted(heatmap.index), axis=0)

    # ------------------------------------------------------------- cost drivers
    cost_by_asset = (
        by_asset.sort_values("total_cost", ascending=False)
        .head(15)[["asset_id", "asset_name", "asset_type", "site", "work_orders", "failures", "total_cost", "downtime_hours"]]
        .reset_index(drop=True)
    )

    kpis = {
        "window_start": sd.window_start,
        "window_end": sd.window_end,
        "window_days": window_days,
        "assets_total": int(len(golden)),
        "assets_in_service": int(len(in_service)),
        "work_orders_total": int(len(work_orders)),
        "work_orders_completed": int((work_orders["status"] == "COMPLETED").sum()),
        "work_orders_open": int(open_mask.sum()),
        "completion_rate": safe_div(int((work_orders["status"] == "COMPLETED").sum()), len(work_orders), 0.0),
        "failures": failure_count,
        "total_cost": float(work_orders["cost"].fillna(0).sum()),
        "total_downtime_hours": total_downtime,
        "mtbf_hours": float(mtbf),
        "mttr_hours": float(mttr),
        "availability": float(availability),
        "repeat_failure_rate": repeat_rate,
        "repeat_failures": int(len(repeats)),
        "uncoded_failures": int(failure_count - int(pareto["failures"].sum())) if not pareto.empty else failure_count,
        "mean_cost_per_work_order": safe_div(float(work_orders["cost"].fillna(0).sum()), len(work_orders), 0.0),
        "excluded_work_orders": int(len(quarantined)),
        "excluded_cost": float(quarantined["cost"].fillna(0).sum()) if len(quarantined) else 0.0,
    }

    return {
        "kpis": kpis,
        "reliability_by_asset": by_asset,
        "failure_pareto": pareto,
        "bad_actors": bad_actors,
        "repeat_failures": repeat_source,
        "repeat_events": repeats,
        "failure_heatmap": heatmap,
        "cost_by_asset": cost_by_asset,
    }
