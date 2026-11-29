"""Report bundle: the single object every writer renders from."""

from __future__ import annotations

import datetime as dt
import numbers
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ..analytics import RATE_KPIS, AnalyticsResult
from ..config import PipelineConfig
from ..data.synth import SyntheticDataset
from ..ingest import IngestResult
from ..models import Finding, Severity
from ..reconcile import ReconciliationResult
from ..reconcile.sql import SQLResult
from ..standardize import StandardizedData
from ..validate import DetectionScore, ValidationResult

OWNER_BY_CATEGORY = {
    "COMPLETENESS": "Maintenance Data Steward",
    "VALIDITY": "CMMS Administrator",
    "UNIQUENESS": "CMMS Administrator",
    "CONSISTENCY": "Maintenance Planner",
    "INTEGRITY": "Asset Reliability Engineer",
    "TIMELINESS": "Maintenance Data Steward",
    "DOMAIN": "Maintenance Planner",
    "FORMAT": "ETL / Integration Lead",
    "RANGE": "Maintenance Planner",
    "OUTLIER": "Reliability Engineer",
    "RECONCILIATION": "Asset Reliability Engineer",
}


def _format_kpi_value(value: Any, key: str) -> Any:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, numbers.Integral):
        return f"{value:,}"
    if isinstance(value, numbers.Real):
        return f"{value:.2%}" if key in RATE_KPIS else f"{value:,.2f}"
    return value


@dataclass
class ReportBundle:
    cfg: PipelineConfig
    dataset: SyntheticDataset | None
    ingest: IngestResult
    standardized: StandardizedData
    validation: ValidationResult
    reconciliation: ReconciliationResult
    analytics: AnalyticsResult
    detection: DetectionScore
    sql: SQLResult
    quarantine: dict[str, int]
    output_dir: Path
    generated_at: dt.datetime = field(default_factory=dt.datetime.now)
    charts: dict[str, Path] = field(default_factory=dict)

    # ------------------------------------------------------------------ findings
    @property
    def findings(self) -> list[Finding]:
        return self.validation.findings + self.reconciliation.findings

    def findings_frame(self) -> pd.DataFrame:
        rows = [finding.to_dict() for finding in self.findings]
        frame = pd.DataFrame(rows)
        if frame.empty:
            return frame
        frame["severity_rank"] = frame["severity"].map(lambda value: Severity(value).rank)
        frame = frame.sort_values(["severity_rank", "dataset", "rule_id", "record_key"]).reset_index(drop=True)
        return frame

    def remediation_frame(self) -> pd.DataFrame:
        frame = self.findings_frame()
        if frame.empty:
            return frame
        remediation = pd.DataFrame(
            {
                "priority": frame["severity"],
                "category": frame["category"],
                "owner": frame["category"].map(OWNER_BY_CATEGORY).fillna("Maintenance Data Steward"),
                "dataset": frame["dataset"],
                "record_key": frame["record_key"],
                "field": frame["field"],
                "issue": frame["message"],
                "recommended_action": frame["suggested_fix"].replace("", "Review and correct the record"),
                "rule_id": frame["rule_id"],
            }
        )
        return remediation

    # -------------------------------------------------------------------- metrics
    def severity_counts(self) -> dict[str, int]:
        counts = {severity.value: 0 for severity in Severity}
        for finding in self.findings:
            counts[finding.severity.value] += 1
        return counts

    def overall_quality(self) -> float:
        scores = [score for score in self.validation.scores if score.row_count]
        if not scores:
            return 0.0
        total_rows = sum(score.row_count for score in scores)
        return sum(score.overall * score.row_count for score in scores) / total_rows

    def summary_metrics(self) -> list[dict[str, str]]:
        kpis = self.analytics.kpis
        counts = self.severity_counts()
        recon_rates = [check.match_rate for check in self.reconciliation.checks]
        return [
            {
                "label": "Assets reconciled",
                "value": f"{kpis['assets_total']:,}",
                "note": f"{kpis['assets_in_service']} in service across 3 sites",
            },
            {
                "label": "Work orders analysed",
                "value": f"{kpis['work_orders_total']:,}",
                "note": f"{kpis['failures']} corrective failures",
            },
            {
                "label": "Findings raised",
                "value": f"{len(self.findings):,}",
                "note": f"{counts['CRITICAL']} critical · {counts['HIGH']} high",
            },
            {
                "label": "Overall data quality",
                "value": f"{self.overall_quality():.2f}",
                "note": "Row-weighted across 6 datasets",
            },
            {
                "label": "PM compliance",
                "value": f"{kpis['pm_compliance']:.0%}",
                "note": f"{kpis['pm_missed']} occurrences missed",
            },
            {
                "label": "Fleet availability",
                "value": f"{kpis['availability']:.2%}",
                "note": f"MTBF {kpis['mtbf_hours']:,.0f} h · MTTR {kpis['mttr_hours']:.1f} h",
            },
            {
                "label": "Open backlog",
                "value": f"{kpis['backlog_count']:,}",
                "note": f"{kpis['backlog_labor_hours']:,.0f} labour hours · oldest {kpis['backlog_max_age_days']} d",
            },
            {
                "label": "Maintenance spend",
                "value": f"${kpis['total_cost']:,.0f}",
                "note": f"${kpis['excluded_cost']:,.0f} quarantined from KPIs",
            },
            {
                "label": "Detection benchmark",
                "value": f"F1 {self.detection.f1:.2f}",
                "note": f"{self.detection.true_positives} injected defects recovered",
            },
            {
                "label": "Reconciliation match",
                "value": f"{sum(recon_rates) / len(recon_rates):.1%}" if recon_rates else "n/a",
                "note": f"{len(self.reconciliation.checks)} cross-source checks",
            },
        ]

    def kpi_table(self) -> pd.DataFrame:
        rows: list[dict[str, Any]] = []
        labels = {
            "window_start": "Observation start",
            "window_end": "Observation end",
            "window_days": "Observation days",
            "assets_total": "Assets (golden record)",
            "assets_in_service": "Assets in service",
            "work_orders_total": "Work orders",
            "work_orders_completed": "Work orders completed",
            "work_orders_open": "Work orders open",
            "completion_rate": "Completion rate",
            "failures": "Corrective failures",
            "total_cost": "Maintenance cost (validated)",
            "excluded_cost": "Cost quarantined by data quality",
            "total_downtime_hours": "Total downtime (h)",
            "mtbf_hours": "MTBF (h)",
            "mttr_hours": "MTTR (h)",
            "availability": "Fleet availability",
            "repeat_failure_rate": "Repeat failure rate (30 d)",
            "pm_due": "PM occurrences due",
            "pm_on_time": "PM completed on time",
            "pm_compliance": "PM compliance",
            "pm_missed": "PM occurrences missed",
            "uncoded_failures": "Corrective failures without a code",
            "backlog_count": "Open backlog",
            "backlog_labor_hours": "Backlog labour hours",
            "backlog_avg_age_days": "Average backlog age (d)",
            "backlog_max_age_days": "Oldest backlog item (d)",
            "backlog_p1_over_target": "P1 past response target",
            "schedule_compliance": "Schedule adherence",
            "mean_response_days": "Mean response (d)",
            "task_coverage_gaps": "Task coverage gaps",
        }
        for key, label in labels.items():
            if key in self.analytics.kpis:
                rows.append({"metric": label, "value": self.analytics.kpis[key], "key": key})
        return pd.DataFrame(rows)

    def kpi_display_table(self) -> pd.DataFrame:
        """KPI table with values formatted for reading rather than computation."""
        frame = self.kpi_table()
        if frame.empty:
            return frame
        formatted = frame.copy()
        formatted["value"] = [
            _format_kpi_value(value, key) for value, key in zip(frame["value"], frame["key"])
        ]
        return formatted

    def insights(self) -> list[str]:
        counts = self.severity_counts()
        quality = self.overall_quality()
        return [
            f"Data quality stands at {quality:.2f}/100 across {self.analytics.kpis['assets_total']} assets and "
            f"{self.analytics.kpis['work_orders_total']:,} work orders, with {counts['CRITICAL']} critical and "
            f"{counts['HIGH']} high-severity findings requiring correction.",
            *self.analytics.insights,
            f"The rule engine recovered {self.detection.true_positives} of {self.detection.true_positives + self.detection.false_negatives} "
            f"injected defects (precision {self.detection.precision:.0%}, recall {self.detection.recall:.0%}, F1 {self.detection.f1:.2f}).",
            f"{self.analytics.kpis['excluded_work_orders']} work orders worth "
            f"${self.analytics.kpis['excluded_cost']:,.0f} were quarantined from KPI "
            "calculation, preventing implausible values from distorting reliability results.",
        ]
