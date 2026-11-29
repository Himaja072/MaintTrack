"""Matplotlib chart factory used by every report format."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

from ..analytics import AnalyticsResult
from ..models import ReconciliationSummary
from ..utils import ensure_dir, get_logger
from ..validate import ValidationResult
from .theme import CHART_COLORS, COVERAGE_COLORS, GRADE_COLORS, PALETTE, SEVERITY_COLORS, short_dataset

LOGGER = get_logger("charts")


def _hx(value: str) -> str:
    return value if value.startswith("#") else f"#{value}"


# Matplotlib requires '#'-prefixed hex colours; Office needs them without.
PALETTE = type("MplPalette", (), {key: _hx(value) for key, value in vars(PALETTE).items()})
SEVERITY_COLORS = {key: _hx(value) for key, value in SEVERITY_COLORS.items()}
GRADE_COLORS = {key: _hx(value) for key, value in GRADE_COLORS.items()}
COVERAGE_COLORS = {key: _hx(value) for key, value in COVERAGE_COLORS.items()}
CHART_COLORS = [_hx(value) for value in CHART_COLORS]

plt.rcParams.update(
    {
        "figure.dpi": 150,
        "savefig.dpi": 150,
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.edgecolor": "#C9D2DC",
        "axes.labelcolor": PALETTE.dark,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.titlecolor": PALETTE.navy,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#E4E9F0",
        "grid.linewidth": 0.7,
        "xtick.color": "#4A5560",
        "ytick.color": "#4A5560",
    }
)


def _save(fig: plt.Figure, name: str, out_dir: Path) -> Path:
    path = out_dir / f"{name}.png"
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def _empty_chart(title: str, out_dir: Path, name: str) -> Path:
    fig, ax = plt.subplots(figsize=(7, 3))
    ax.text(0.5, 0.5, "No data available", ha="center", va="center", color=PALETTE.grey, fontsize=11)
    ax.set_axis_off()
    ax.set_title(title)
    return _save(fig, name, out_dir)


def chart_quality_scorecard(validation: ValidationResult, out_dir: Path) -> Path:
    scores = [score for score in validation.scores if score.row_count > 0]
    if not scores:
        return _empty_chart("Data quality scorecard", out_dir, "quality_scorecard")
    scores = sorted(scores, key=lambda score: score.overall)
    labels = [short_dataset(score.dataset) for score in scores]
    values = [score.overall for score in scores]
    colors = [GRADE_COLORS.get(score.grade, PALETTE.grey) for score in scores]

    fig, ax = plt.subplots(figsize=(8, 0.55 * len(scores) + 1.4))
    bars = ax.barh(labels, values, color=colors, height=0.6)
    ax.set_xlim(80, 100.5)
    ax.set_xlabel("Weighted quality score (0-100)")
    ax.set_title("Data quality scorecard by dataset")
    ax.grid(axis="y", visible=False)
    for bar, score in zip(bars, scores):
        ax.text(
            bar.get_width() + 0.15,
            bar.get_y() + bar.get_height() / 2,
            f"{score.overall:.2f}  ({score.grade})  ·  {score.records_affected} records affected",
            va="center",
            fontsize=8,
            color=PALETTE.dark,
        )
    return _save(fig, "quality_scorecard", out_dir)


def chart_findings_by_severity(validation: ValidationResult, out_dir: Path) -> Path:
    frame = validation.frame()
    if frame.empty:
        return _empty_chart("Findings by severity", out_dir, "findings_by_severity")
    pivot = frame.pivot_table(index="dataset", columns="severity", values="finding_id", aggfunc="count", fill_value=0)
    order = [severity for severity in ("CRITICAL", "HIGH", "MEDIUM", "LOW") if severity in pivot.columns]
    pivot = pivot[order]
    pivot.index = [short_dataset(name) for name in pivot.index]
    pivot = pivot.loc[pivot.sum(axis=1).sort_values().index]

    fig, ax = plt.subplots(figsize=(8, 0.55 * len(pivot) + 1.6))
    left = np.zeros(len(pivot))
    for severity in order:
        values = pivot[severity].to_numpy()
        ax.barh(pivot.index, values, left=left, color=SEVERITY_COLORS[severity], label=severity, height=0.6)
        left += values
    ax.set_xlabel("Findings")
    ax.set_title("Validation findings by dataset and severity")
    ax.grid(axis="y", visible=False)
    ax.legend(ncol=4, frameon=False, fontsize=8, loc="lower right")
    return _save(fig, "findings_by_severity", out_dir)


def chart_failure_pareto(analytics: AnalyticsResult, out_dir: Path) -> Path:
    pareto = analytics.failure_pareto
    if pareto.empty:
        return _empty_chart("Failure Pareto", out_dir, "failure_pareto")
    pareto = pareto.head(9)
    labels = pareto["failure_code"].tolist()
    failures = pareto["failures"].to_numpy()
    cumulative = pareto["cumulative_share"].to_numpy() * 100

    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    bars = ax.bar(labels, failures, color=PALETTE.navy, width=0.62)
    for bar, value in zip(bars, failures):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.4, str(int(value)),
                ha="center", fontsize=8, color=PALETTE.dark)
    ax.set_ylabel("Corrective events")
    ax.set_title("Failure Pareto - corrective events by failure code")
    ax.set_ylim(0, max(failures) * 1.18 if len(failures) else 1)

    twin = ax.twinx()
    twin.plot(labels, cumulative, color=PALETTE.amber, marker="o", linewidth=2, markersize=4)
    twin.set_ylabel("Cumulative share (%)", color=PALETTE.amber)
    twin.set_ylim(0, 105)
    twin.grid(False)
    twin.tick_params(axis="y", colors=PALETTE.amber)
    twin.axhline(80, color=PALETTE.amber, linestyle=":", linewidth=1)
    twin.text(len(labels) - 0.5, 82, "80% threshold", color=PALETTE.amber, fontsize=7, ha="right")
    ax.grid(axis="x", visible=False)
    return _save(fig, "failure_pareto", out_dir)


def chart_backlog_aging(analytics: AnalyticsResult, out_dir: Path) -> Path:
    pivot = analytics.backlog_pivot
    if pivot.empty or "Total" not in pivot.columns:
        return _empty_chart("Backlog ageing", out_dir, "backlog_aging")
    frame = pivot.set_index("age_bucket").drop(columns=["Total"], errors="ignore")
    priorities = [column for column in ("P1", "P2", "P3", "P4") if column in frame.columns]
    frame = frame[priorities]

    fig, ax = plt.subplots(figsize=(8, 3.8))
    bottom = np.zeros(len(frame))
    priority_colors = {"P1": PALETTE.crimson, "P2": PALETTE.red, "P3": PALETTE.amber, "P4": PALETTE.blue}
    for priority in priorities:
        values = frame[priority].to_numpy()
        ax.bar(frame.index.astype(str), values, bottom=bottom, color=priority_colors[priority], label=priority, width=0.6)
        bottom += values
    for position, total in enumerate(bottom):
        ax.text(position, total + 0.3, str(int(total)), ha="center", fontsize=8, color=PALETTE.dark)
    ax.set_ylabel("Open work orders")
    ax.set_xlabel("Age bucket (days)")
    ax.set_title("Backlog ageing by priority")
    ax.grid(axis="x", visible=False)
    ax.legend(ncol=4, frameon=False, fontsize=8)
    return _save(fig, "backlog_aging", out_dir)


def chart_throughput(analytics: AnalyticsResult, out_dir: Path) -> Path:
    monthly = analytics.monthly_throughput
    if monthly.empty:
        return _empty_chart("Throughput", out_dir, "throughput")
    fig, ax = plt.subplots(figsize=(8.8, 3.8))
    ax.plot(monthly["month"], monthly["created"], color=PALETTE.blue, marker="o", markersize=3, label="Created")
    ax.plot(monthly["month"], monthly["completed"], color=PALETTE.teal, marker="s", markersize=3, label="Completed")
    ax.set_ylabel("Work orders per month")
    ax.set_title("Work-order throughput and backlog trend")
    ax.tick_params(axis="x", rotation=45)
    for label in ax.get_xticklabels()[::2]:
        label.set_visible(True)

    twin = ax.twinx()
    twin.fill_between(monthly["month"], monthly["backlog"], color=PALETTE.amber, alpha=0.18)
    twin.plot(monthly["month"], monthly["backlog"], color=PALETTE.amber, linewidth=1.6, label="Backlog (cumulative)")
    twin.set_ylabel("Cumulative backlog", color=PALETTE.amber)
    twin.tick_params(axis="y", colors=PALETTE.amber)
    twin.grid(False)

    lines = ax.get_lines() + twin.get_lines()
    ax.legend(lines, [line.get_label() for line in lines], frameon=False, fontsize=8, loc="upper left")
    return _save(fig, "throughput", out_dir)


def chart_pm_compliance(analytics: AnalyticsResult, out_dir: Path) -> Path:
    frame = analytics.pm_compliance_by_month
    if frame.empty:
        return _empty_chart("PM compliance", out_dir, "pm_compliance")
    fig, ax = plt.subplots(figsize=(8.8, 3.6))
    ax.bar(frame["due_month"], frame["due"], color="#DCE4EE", label="PM due")
    ax.bar(frame["due_month"], frame["on_time"], color=PALETTE.teal, label="On time")
    ax.set_ylabel("PM occurrences")
    ax.set_title("Preventive maintenance compliance by month")
    ax.tick_params(axis="x", rotation=45)

    twin = ax.twinx()
    twin.plot(frame["due_month"], frame["compliance_rate"] * 100, color=PALETTE.crimson, marker="o", markersize=3, label="Compliance %")
    twin.axhline(90, color=PALETTE.crimson, linestyle="--", linewidth=1)
    twin.set_ylim(0, 105)
    twin.set_ylabel("Compliance (%)", color=PALETTE.crimson)
    twin.tick_params(axis="y", colors=PALETTE.crimson)
    twin.grid(False)

    handles, labels = ax.get_legend_handles_labels()
    twin_handles, twin_labels = twin.get_legend_handles_labels()
    ax.legend(handles + twin_handles, labels + twin_labels, frameon=False, fontsize=8, loc="lower left")
    return _save(fig, "pm_compliance", out_dir)


def chart_bad_actors(analytics: AnalyticsResult, out_dir: Path) -> Path:
    frame = analytics.bad_actors.head(8)
    if frame.empty:
        return _empty_chart("Bad actors", out_dir, "bad_actors")
    fig, ax = plt.subplots(figsize=(8, 0.5 * len(frame) + 1.5))
    bars = ax.barh(frame["asset_id"], frame["downtime_hours"], color=PALETTE.red, height=0.6)
    for bar, row in zip(bars, frame.itertuples()):
        ax.text(
            bar.get_width() + 0.5,
            bar.get_y() + bar.get_height() / 2,
            f"{row.failures} failures · {row.downtime_hours:.0f} h · {row.downtime_share:.0%}",
            va="center",
            fontsize=8,
        )
    ax.invert_yaxis()
    ax.set_xlabel("Corrective downtime (hours)")
    ax.set_title("Bad actors - assets driving corrective downtime")
    ax.grid(axis="y", visible=False)
    return _save(fig, "bad_actors", out_dir)


def chart_failure_heatmap(analytics: AnalyticsResult, out_dir: Path) -> Path:
    heatmap = analytics.failure_heatmap
    if heatmap.empty:
        return _empty_chart("Failure heatmap", out_dir, "failure_heatmap")
    fig, ax = plt.subplots(figsize=(8.4, 0.45 * len(heatmap) + 1.8))
    data = heatmap.to_numpy()
    image = ax.imshow(data, cmap="YlOrRd", aspect="auto")
    ax.set_xticks(range(len(heatmap.columns)))
    ax.set_xticklabels(heatmap.columns, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(len(heatmap.index)))
    ax.set_yticklabels(heatmap.index, fontsize=8)
    ax.set_title("Failure mode concentration by asset class")
    ax.grid(False)
    threshold = data.max() / 2 if data.size and data.max() else 0
    for row in range(data.shape[0]):
        for column in range(data.shape[1]):
            value = int(data[row, column])
            if value:
                ax.text(column, row, str(value), ha="center", va="center", fontsize=7,
                        color="white" if value > threshold else PALETTE.dark)
    fig.colorbar(image, ax=ax, shrink=0.75, label="Events")
    return _save(fig, "failure_heatmap", out_dir)


def chart_task_coverage(analytics: AnalyticsResult, out_dir: Path) -> Path:
    summary = analytics.coverage_summary
    if not summary:
        return _empty_chart("Task coverage", out_dir, "task_coverage")
    labels = list(summary.keys())
    values = [summary[label] for label in labels]
    colors = [COVERAGE_COLORS.get(label, PALETTE.grey) for label in labels]
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    bars = ax.bar(labels, values, color=colors, width=0.55)
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.2, str(value), ha="center", fontsize=9)
    ax.set_ylabel("Failure modes")
    ax.set_title("Preventive coverage of observed failure modes")
    ax.grid(axis="x", visible=False)
    return _save(fig, "task_coverage", out_dir)


def chart_reconciliation(checks: list[ReconciliationSummary], out_dir: Path) -> Path:
    if not checks:
        return _empty_chart("Reconciliation", out_dir, "reconciliation")
    labels = [
        f"{check.name}\n{check.match_rate:.1%} matched · {check.left_only} left-only · {check.right_only} right-only · {check.conflicts} conflicts"
        for check in checks
    ]
    rates = [check.match_rate * 100 for check in checks]
    fig, ax = plt.subplots(figsize=(9, 0.9 * len(checks) + 1.6))
    bars = ax.barh(labels, rates, color=PALETTE.blue, height=0.55)
    for bar, rate in zip(bars, rates):
        ax.text(bar.get_width() + 0.8, bar.get_y() + bar.get_height() / 2, f"{rate:.1f}%",
                va="center", fontsize=9, fontweight="bold", color=PALETTE.navy)
    ax.set_xlim(0, 108)
    ax.set_xlabel("Match rate (%)")
    ax.set_title("Cross-source reconciliation outcomes")
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", labelsize=8)
    return _save(fig, "reconciliation", out_dir)


def build_charts(
    validation: ValidationResult,
    analytics: AnalyticsResult,
    checks: list[ReconciliationSummary],
    out_dir: Path,
) -> dict[str, Path]:
    ensure_dir(out_dir)
    charts = {
        "quality_scorecard": chart_quality_scorecard(validation, out_dir),
        "findings_by_severity": chart_findings_by_severity(validation, out_dir),
        "failure_pareto": chart_failure_pareto(analytics, out_dir),
        "backlog_aging": chart_backlog_aging(analytics, out_dir),
        "throughput": chart_throughput(analytics, out_dir),
        "pm_compliance": chart_pm_compliance(analytics, out_dir),
        "bad_actors": chart_bad_actors(analytics, out_dir),
        "failure_heatmap": chart_failure_heatmap(analytics, out_dir),
        "task_coverage": chart_task_coverage(analytics, out_dir),
        "reconciliation": chart_reconciliation(checks, out_dir),
    }
    LOGGER.info("Rendered %d charts", len(charts))
    return charts
