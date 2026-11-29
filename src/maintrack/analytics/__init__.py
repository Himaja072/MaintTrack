"""Analytics orchestration: reliability, bottlenecks and task selection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from ..config import PipelineConfig
from ..standardize import StandardizedData
from ..utils import get_logger
from .bottlenecks import bottleneck_summary
from .reliability import reliability_summary
from .task_selection import task_selection_summary

LOGGER = get_logger("analytics")

# KPI keys whose values are proportions and read better as percentages.
RATE_KPIS = frozenset(
    {"availability", "completion_rate", "pm_compliance", "repeat_failure_rate", "schedule_compliance"}
)


@dataclass
class AnalyticsResult:
    kpis: dict[str, Any] = field(default_factory=dict)
    reliability_by_asset: pd.DataFrame = field(default_factory=pd.DataFrame)
    failure_pareto: pd.DataFrame = field(default_factory=pd.DataFrame)
    bad_actors: pd.DataFrame = field(default_factory=pd.DataFrame)
    repeat_events: pd.DataFrame = field(default_factory=pd.DataFrame)
    failure_heatmap: pd.DataFrame = field(default_factory=pd.DataFrame)
    cost_by_asset: pd.DataFrame = field(default_factory=pd.DataFrame)
    backlog_pivot: pd.DataFrame = field(default_factory=pd.DataFrame)
    oldest_open: pd.DataFrame = field(default_factory=pd.DataFrame)
    monthly_throughput: pd.DataFrame = field(default_factory=pd.DataFrame)
    pm_compliance_by_month: pd.DataFrame = field(default_factory=pd.DataFrame)
    pm_compliance_by_crew: pd.DataFrame = field(default_factory=pd.DataFrame)
    technician_workload: pd.DataFrame = field(default_factory=pd.DataFrame)
    priority_response: pd.DataFrame = field(default_factory=pd.DataFrame)
    task_selection: pd.DataFrame = field(default_factory=pd.DataFrame)
    task_effectiveness: pd.DataFrame = field(default_factory=pd.DataFrame)
    coverage_summary: dict[str, int] = field(default_factory=dict)
    insights: list[str] = field(default_factory=list)


def build_insights(kpis: dict[str, Any], reliability: dict[str, Any], bottlenecks: dict[str, Any], tasks: dict[str, Any], cfg: PipelineConfig) -> list[str]:
    insights: list[str] = []
    bad_actors = reliability["bad_actors"]
    if not bad_actors.empty:
        top = bad_actors.head(5)
        insights.append(
            f"The top {len(top)} assets account for {top['downtime_share'].sum():.0%} of corrective downtime, "
            f"led by {top.iloc[0]['asset_id']} ({top.iloc[0]['failures']} failures)."
        )

    if kpis["pm_compliance"] < 0.9:
        insights.append(
            f"PM compliance is {kpis['pm_compliance']:.0%} against a 90% target; {kpis['pm_missed']} PM occurrences were missed entirely."
        )
    if kpis["backlog_p1_over_target"]:
        insights.append(
            f"{kpis['backlog_p1_over_target']} P1 work orders exceed the 24-hour response target, with the oldest backlog item "
            f"aged {kpis['backlog_max_age_days']} days."
        )
    if kpis["repeat_failure_rate"] > 0.10:
        insights.append(
            f"{kpis['repeat_failure_rate']:.0%} of failures repeat within {cfg.thresholds['repeat_failure_window_days']} days on the same "
            "asset and failure code, pointing to ineffective root-cause repair."
        )

    pareto = reliability["failure_pareto"]
    if not pareto.empty:
        top = pareto.iloc[0]
        insights.append(
            f"{top['failure_code']} is the dominant failure mode at {top['share']:.0%} of corrective events and "
            f"{top['downtime_share']:.0%} of corrective downtime."
        )

    gap_count = tasks.get("gap_count", 0)
    if gap_count:
        insights.append(
            f"{gap_count} failure modes in the task-selection matrix have no matching preventive task in the controlled scope."
        )

    cost_by_asset = reliability["cost_by_asset"]
    if not cost_by_asset.empty and kpis["total_cost"] > 0:
        top = cost_by_asset.iloc[0]
        insights.append(
            f"{top['asset_id']} is the highest-cost asset at ${top['total_cost']:,.0f} "
            f"({top['total_cost'] / kpis['total_cost']:.1%} of total maintenance spend)."
        )

    if kpis["failures"]:
        insights.append(
            f"Fleet availability is {kpis['availability']:.2%}, with MTBF of {kpis['mtbf_hours']:,.0f} h and MTTR of "
            f"{kpis['mttr_hours']:.1f} h across {kpis['assets_in_service']} in-service assets."
        )
    return insights


def run_analytics(sd: StandardizedData, cfg: PipelineConfig) -> AnalyticsResult:
    reliability = reliability_summary(sd, cfg)
    bottlenecks = bottleneck_summary(sd, cfg)
    tasks = task_selection_summary(sd, cfg)

    kpis = {**reliability["kpis"], **bottlenecks["kpis"], "task_coverage_gaps": tasks["gap_count"]}
    insights = build_insights(kpis, reliability, bottlenecks, tasks, cfg)

    LOGGER.info(
        "Analytics: %d failures, PM compliance %.0f%%, backlog %d, %d coverage gaps",
        kpis["failures"],
        kpis["pm_compliance"] * 100,
        kpis["backlog_count"],
        tasks["gap_count"],
    )
    return AnalyticsResult(
        kpis=kpis,
        reliability_by_asset=reliability["reliability_by_asset"],
        failure_pareto=reliability["failure_pareto"],
        bad_actors=reliability["bad_actors"],
        repeat_events=reliability["repeat_events"],
        failure_heatmap=reliability["failure_heatmap"],
        cost_by_asset=reliability["cost_by_asset"],
        backlog_pivot=bottlenecks["backlog_pivot"],
        oldest_open=bottlenecks["oldest_open"],
        monthly_throughput=bottlenecks["monthly_throughput"],
        pm_compliance_by_month=bottlenecks["pm_compliance_by_month"],
        pm_compliance_by_crew=bottlenecks["pm_compliance_by_crew"],
        technician_workload=bottlenecks["technician_workload"],
        priority_response=bottlenecks["priority_response"],
        task_selection=tasks["task_selection"],
        task_effectiveness=tasks["task_effectiveness"],
        coverage_summary=tasks["coverage_summary"],
        insights=insights,
    )
