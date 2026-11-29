"""Self-contained HTML dashboard (single file, images embedded as base64)."""

from __future__ import annotations

import base64
import html
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from ..utils import get_logger
from ..validate.rules import RULES
from .bundle import ReportBundle
from .theme import column_label, short_dataset
from .word import build_recommendations

LOGGER = get_logger("html")

CSS = """
:root {
  --navy: #1F3864; --blue: #2E86AB; --teal: #3B8C6E; --amber: #F18F01;
  --red: #C73E1D; --crimson: #8B1E3F; --grey: #8A9BA8; --ink: #1B1F24;
  --muted: #5B6672; --line: #E4E9F0; --bg: #F4F6F9; --card: #FFFFFF;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font-family: "Segoe UI", Calibri, "Helvetica Neue", Arial, sans-serif; line-height: 1.45; }
a { color: var(--blue); text-decoration: none; }
.hero { background: linear-gradient(135deg, #16294a 0%, #1F3864 45%, #2E86AB 100%); color: #fff; padding: 52px 0 38px; }
.wrap { max-width: 1280px; margin: 0 auto; padding: 0 28px; }
.eyebrow { letter-spacing: .22em; font-size: 12px; font-weight: 700; color: #F3B65A; text-transform: uppercase; }
h1 { font-size: 46px; line-height: 1.05; margin: 10px 0 12px; font-weight: 800; letter-spacing: -.5px; }
.subtitle { font-size: 18px; color: #D6E2F0; max-width: 880px; }
.meta { margin-top: 22px; display: flex; flex-wrap: wrap; gap: 10px 28px; font-size: 13px; color: #AFC2D8; }
nav { position: sticky; top: 0; z-index: 20; background: rgba(255,255,255,.96); backdrop-filter: blur(6px);
  border-bottom: 1px solid var(--line); }
nav .wrap { display: flex; gap: 18px; overflow-x: auto; padding-top: 10px; padding-bottom: 10px; }
nav a { font-size: 12.5px; font-weight: 600; color: var(--muted); white-space: nowrap; padding: 4px 2px; }
nav a:hover { color: var(--navy); }
section { padding: 34px 0 6px; }
h2 { font-size: 24px; color: var(--navy); margin: 0 0 4px; letter-spacing: -.2px; }
h3 { font-size: 15px; color: var(--navy); margin: 20px 0 8px; }
.lede { color: var(--muted); font-size: 14px; margin: 0 0 18px; max-width: 980px; }
.grid { display: grid; gap: 16px; }
.kpis { grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); }
.two { grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); }
.card { background: var(--card); border-radius: 10px; padding: 16px 18px; border: 1px solid var(--line);
  box-shadow: 0 1px 2px rgba(16,24,40,.04); }
.kpi .label { font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: var(--grey); font-weight: 700; }
.kpi .value { font-size: 27px; font-weight: 800; color: var(--navy); margin: 2px 0 2px; }
.kpi .note { font-size: 11.5px; color: var(--muted); }
.kpi { border-left: 4px solid var(--blue); }
.insights { display: grid; gap: 8px; }
.insight { display: flex; gap: 12px; background: #fff; border: 1px solid var(--line); border-left: 4px solid var(--amber);
  border-radius: 8px; padding: 10px 14px; font-size: 13.5px; }
.insight .n { color: var(--amber); font-weight: 800; }
table { border-collapse: collapse; width: 100%; font-size: 12.5px; }
th { background: var(--navy); color: #fff; text-align: left; padding: 8px 10px; font-weight: 600; position: sticky; top: 0; z-index: 1; }
td { padding: 6px 10px; border-bottom: 1px solid var(--line); vertical-align: top; overflow-wrap: anywhere; }
td.nowrap { white-space: nowrap; overflow-wrap: normal; }
tbody tr:nth-child(even) td { background: #FAFBFD; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.scroll { max-height: 620px; overflow: auto; border: 1px solid var(--line); border-radius: 8px; background: #fff; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10px; font-weight: 700; color: #fff; letter-spacing: .04em; white-space: nowrap; }
.sev-CRITICAL { background: #8B1E3F; } .sev-HIGH { background: #C73E1D; }
.sev-MEDIUM { background: #F18F01; } .sev-LOW { background: #8A9BA8; }
.grade { font-weight: 800; padding: 2px 7px; border-radius: 4px; color: #fff; }
.grade-A { background: #3B8C6E; } .grade-B { background: #7FB069; }
.grade-C { background: #F18F01; } .grade-D { background: #E4572E; } .grade-F { background: #8B1E3F; }
.chip { display: inline-block; padding: 3px 10px; border-radius: 999px; background: var(--light); color: var(--muted); font-size: 11.5px; font-weight: 600; }
img.chart { width: 100%; height: auto; display: block; border-radius: 8px; border: 1px solid var(--line); background: #fff; }
.footer { margin-top: 44px; padding: 26px 0 40px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12px; }
code { background: #EEF2F7; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
@media (max-width: 720px) { h1 { font-size: 32px; } .two { grid-template-columns: 1fr; } }
@media print { nav { display: none; } .hero { -webkit-print-color-adjust: exact; print-color-adjust: exact; } .scroll { max-height: none; } }
"""


def _esc(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value))


def _image(path: Path | None, alt: str) -> str:
    if not path or not path.exists():
        return f'<p class="lede">Chart unavailable: {_esc(alt)}</p>'
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<img class="chart" alt="{_esc(alt)}" src="data:image/png;base64,{encoded}">'


def _table(
    frame: pd.DataFrame,
    columns: Sequence[str],
    headers: Sequence[str] | None = None,
    severity_column: str | None = None,
    grade_column: str | None = None,
    numeric: Iterable[str] = (),
    max_rows: int | None = None,
    formats: dict[str, Callable[[Any], str]] | None = None,
    nowrap: Sequence[str] = (),
) -> str:
    if frame is None or frame.empty:
        return '<p class="lede">No records.</p>'
    display = frame.head(max_rows) if max_rows else frame
    headers = headers or [column_label(column) for column in columns]
    numeric = set(numeric)
    formats = formats or {}
    head = "".join(f"<th>{_esc(header)}</th>" for header in headers)
    body = []
    for record in display.itertuples(index=False):
        cells = []
        for column in columns:
            value = getattr(record, column)
            if column in formats:
                rendered = formats[column](value)
            elif isinstance(value, float):
                rendered = f"{value:,.2f}"
            elif isinstance(value, int):
                rendered = f"{value:,}"
            else:
                rendered = _esc(value)
            if column == severity_column:
                cells.append(f'<td><span class="badge sev-{_esc(value)}">{_esc(value)}</span></td>')
            elif column == grade_column:
                cells.append(f'<td><span class="grade grade-{_esc(value)}">{_esc(value)}</span></td>')
            elif column in numeric:
                cells.append(f'<td class="num">{rendered}</td>')
            elif column in nowrap:
                cells.append(f'<td class="nowrap">{rendered}</td>')
            else:
                cells.append(f"<td>{rendered}</td>")
        body.append(f"<tr>{''.join(cells)}</tr>")
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def write_html(bundle: ReportBundle, path: Path) -> Path:
    kpis = bundle.analytics.kpis
    counts = bundle.severity_counts()
    quality = bundle.overall_quality()

    kpi_cards = "".join(
        f'<div class="card kpi"><div class="label">{_esc(metric["label"])}</div>'
        f'<div class="value">{_esc(metric["value"])}</div><div class="note">{_esc(metric["note"])}</div></div>'
        for metric in bundle.summary_metrics()
    )
    insights = "".join(
        f'<div class="insight"><span class="n">{index + 1:02d}</span><span>{_esc(text)}</span></div>'
        for index, text in enumerate(bundle.insights())
    )

    scores = pd.DataFrame([score.to_dict() for score in bundle.validation.scores])
    scores_html = _table(
        scores,
        ["dataset", "row_count", "completeness", "validity", "uniqueness", "consistency", "integrity", "overall", "grade", "records_affected"],
        ["Dataset", "Rows", "Complete", "Valid", "Unique", "Consistent", "Integrity", "Score", "Grade", "Records affected"],
        grade_column="grade",
        numeric=("row_count", "completeness", "validity", "uniqueness", "consistency", "integrity", "overall", "records_affected"),
        formats={
            "completeness": lambda v: f"{v:.1%}", "validity": lambda v: f"{v:.1%}",
            "uniqueness": lambda v: f"{v:.1%}", "consistency": lambda v: f"{v:.1%}",
            "integrity": lambda v: f"{v:.1%}", "overall": lambda v: f"{v:.2f}",
        },
    )

    findings = bundle.findings_frame()
    findings["dataset"] = findings["dataset"].map(short_dataset)
    findings_html = _table(
        findings,
        ["severity", "rule_id", "dataset", "record_key", "field", "message", "suggested_fix"],
        ["Severity", "Rule", "Dataset", "Record", "Field", "Finding", "Recommended fix"],
        severity_column="severity",
        nowrap=("rule_id", "record_key", "field"),
    )

    checks = bundle.reconciliation.summary_frame()
    checks_html = _table(
        checks,
        ["check_id", "name", "left_source", "right_source", "left_count", "right_count", "matched", "left_only", "right_only", "conflicts", "match_rate", "basis"],
        ["Check", "Name", "Left", "Right", "Left rows", "Right rows", "Matched", "Left only", "Right only", "Conflicts", "Match rate", "Basis"],
        numeric=("left_count", "right_count", "matched", "left_only", "right_only", "conflicts", "match_rate"),
        formats={"match_rate": lambda v: f"{v:.1%}"},
    )

    pareto = bundle.analytics.failure_pareto
    pareto_html = _table(
        pareto,
        ["failure_code", "description", "failures", "downtime_hours", "cost", "share", "cumulative_share"],
        ["Code", "Description", "Events", "Downtime (h)", "Cost", "Share", "Cumulative"],
        numeric=("failures", "downtime_hours", "cost", "share", "cumulative_share"),
        formats={"share": lambda v: f"{v:.0%}", "cumulative_share": lambda v: f"{v:.0%}",
                 "downtime_hours": lambda v: f"{v:,.1f}", "cost": lambda v: f"${v:,.0f}"},
    )

    bad = bundle.analytics.bad_actors
    bad_html = _table(
        bad,
        ["asset_id", "asset_name", "asset_type", "failures", "downtime_hours", "downtime_share", "cumulative_downtime_share"],
        ["Asset", "Description", "Type", "Failures", "Downtime (h)", "Share", "Cumulative"],
        numeric=("failures", "downtime_hours", "downtime_share", "cumulative_downtime_share"),
        formats={"downtime_hours": lambda v: f"{v:,.1f}", "downtime_share": lambda v: f"{v:.0%}",
                 "cumulative_downtime_share": lambda v: f"{v:.0%}"},
    )

    backlog = bundle.analytics.backlog_pivot
    backlog_html = _table(backlog, list(backlog.columns), numeric=tuple(backlog.columns[1:]))

    pm = bundle.analytics.pm_compliance_by_crew
    pm_html = _table(
        pm,
        ["crew", "due", "completed", "on_time", "late", "missed", "compliance_rate"],
        ["Crew", "Due", "Completed", "On time", "Late", "Missed", "Compliance"],
        numeric=("due", "completed", "on_time", "late", "missed", "compliance_rate"),
        formats={"compliance_rate": lambda v: f"{v:.1%}"},
    )

    selection = bundle.analytics.task_selection
    selection_html = _table(
        selection,
        ["asset_type", "failure_code", "failures", "failure_share", "coverage_status", "covering_tasks", "recommended_action"],
        ["Asset class", "Mode", "Events", "Share", "Coverage", "Covering tasks", "Recommended action"],
        numeric=("failures", "failure_share"),
        formats={"failure_share": lambda v: f"{v:.0%}"},
    )

    recommendations = build_recommendations(bundle)
    recommendations_html = _table(
        pd.DataFrame(
            [
                {"priority": priority, "action": action, "owner": owner, "benefit": benefit}
                for priority, action, owner, benefit in recommendations
            ]
        ),
        ["priority", "action", "owner", "benefit"],
        ["Priority", "Action", "Owner", "Expected benefit"],
        severity_column="priority",
    )

    rule_counts = findings.groupby("rule_id").size().to_dict() if not findings.empty else {}
    rules_html = _table(
        pd.DataFrame(
            [
                {
                    "rule_id": rule.rule_id, "name": rule.name, "category": rule.category.value,
                    "severity": rule.severity.value, "found": rule_counts.get(rule.rule_id, 0),
                    "description": rule.description,
                }
                for rule in RULES
            ]
        ),
        ["rule_id", "name", "category", "severity", "found", "description"],
        ["ID", "Rule", "Dimension", "Severity", "Found", "Description"],
        severity_column="severity",
        numeric=("found",),
    )

    sql_html = _table(
        bundle.sql.summary(),
        ["query", "description", "source_file", "rows_returned"],
        ["Query", "Description", "File", "Rows"],
        numeric=("rows_returned",),
    )

    kpi_table_html = _table(
        bundle.kpi_display_table(),
        ["metric", "value"],
        ["Metric", "Value"],
    )

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MaintTrack – Maintenance Data Verification</title>
<style>{CSS}</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="eyebrow">Reliability engineering · data assurance</div>
    <h1>MaintTrack</h1>
    <p class="subtitle">Multi-source maintenance data verification, cross-source reconciliation and technical documentation for {_esc(bundle.cfg.company)}.</p>
    <div class="meta">
      <span>Report date: {bundle.generated_at:%d %B %Y}</span>
      <span>Data window: {bundle.standardized.window_start:%d %b %Y} – {bundle.standardized.window_end:%d %b %Y}</span>
      <span>Sites: {_esc(", ".join(sorted(bundle.standardized.golden["site"].dropna().unique())))}</span>
      <span>Prepared by: {_esc(bundle.cfg.author)}</span>
      <span>Classification: Internal</span>
    </div>
  </div>
</header>
<nav><div class="wrap">
  <a href="#summary">Summary</a><a href="#quality">Data quality</a><a href="#findings">Findings</a>
  <a href="#reconciliation">Reconciliation</a><a href="#reliability">Reliability</a><a href="#bottlenecks">Bottlenecks</a>
  <a href="#tasks">Task selection</a><a href="#actions">Actions</a><a href="#appendix">Appendix</a>
</div></nav>
<main class="wrap">

<section id="summary">
  <h2>Executive summary</h2>
  <p class="lede">Overall data quality is <strong>{quality:.2f}/100</strong>. The review raised <strong>{len(bundle.findings)}</strong> findings, of which <strong>{counts['CRITICAL']}</strong> are critical and <strong>{counts['HIGH']}</strong> high. Detection F1 against injected defects is <strong>{bundle.detection.f1:.2f}</strong>.</p>
  <div class="grid kpis">{kpi_cards}</div>
  <h3>Key insights</h3>
  <div class="insights">{insights}</div>
</section>

<section id="quality">
  <h2>Data quality</h2>
  <p class="lede">Scores combine completeness, validity, uniqueness, consistency and referential integrity, weighted by dataset size and finding severity.</p>
  <div class="grid two">
    <div class="card">{_image(bundle.charts.get("quality_scorecard"), "Data quality scorecard")}</div>
    <div class="card">{_image(bundle.charts.get("findings_by_severity"), "Findings by severity")}</div>
  </div>
  <h3>Scorecard</h3>
  {scores_html}
</section>

<section id="findings">
  <h2>Findings register</h2>
  <p class="lede">Every validation and reconciliation finding, sorted by severity. Each row is traceable to a rule, record, field and evidence pair.</p>
  <p><span class="chip">{len(bundle.findings)} findings</span> <span class="chip">{counts['CRITICAL']} critical</span> <span class="chip">{counts['HIGH']} high</span> <span class="chip">{sum(bundle.quarantine.values())} records quarantined</span></p>
  {findings_html}
</section>

<section id="reconciliation">
  <h2>Cross-source reconciliation</h2>
  <p class="lede">Register vs CMMS, legacy export vs CMMS, and preventive plan vs controlled scope documents.</p>
  <div class="card" style="margin-bottom:16px">{_image(bundle.charts.get("reconciliation"), "Reconciliation outcomes")}</div>
  {checks_html}
</section>

<section id="reliability">
  <h2>Reliability performance</h2>
  <p class="lede">Computed on validated work orders only; {kpis['excluded_work_orders']} quarantined work orders worth ${kpis['excluded_cost']:,.0f} are excluded. {kpis['failures'] - kpis['uncoded_failures']} of {kpis['failures']} corrective failures carry a failure code and populate the Pareto; {kpis['uncoded_failures']} are uncoded.</p>
  <div class="grid two">
    <div class="card">{_image(bundle.charts.get("failure_pareto"), "Failure Pareto")}</div>
    <div class="card">{_image(bundle.charts.get("bad_actors"), "Bad actors")}</div>
  </div>
  <h3>Failure Pareto</h3>
  {pareto_html}
  <h3>Bad actors</h3>
  {bad_html}
  <h3>All KPIs</h3>
  {kpi_table_html}
</section>

<section id="bottlenecks">
  <h2>Maintenance bottlenecks</h2>
  <p class="lede">Backlog ageing, throughput, preventive compliance and response performance.</p>
  <div class="grid two">
    <div class="card">{_image(bundle.charts.get("backlog_aging"), "Backlog ageing")}</div>
    <div class="card">{_image(bundle.charts.get("pm_compliance"), "PM compliance")}</div>
  </div>
  <h3>Backlog by age and priority</h3>
  {backlog_html}
  <h3>PM compliance by crew</h3>
  {pm_html}
</section>

<section id="tasks">
  <h2>Task selection and scope coverage</h2>
  <p class="lede">Observed failure modes mapped to the controlled preventive scope, with a recommended action per gap.</p>
  <div class="card" style="margin-bottom:16px;max-width:640px">{_image(bundle.charts.get("task_coverage"), "Task coverage")}</div>
  {selection_html}
</section>

<section id="actions">
  <h2>Recommendations</h2>
  <p class="lede">Prioritised actions with a single accountable owner and the expected benefit.</p>
  {recommendations_html}
</section>

<section id="appendix">
  <h2>Appendix</h2>
  <h3>Validation rule catalogue</h3>
  {rules_html}
  <h3>SQL evidence pack</h3>
  <p class="lede">Named queries executed against the standardised data in an in-memory SQLite database. The query files live in <code>sql/reconciliation_queries.sql</code> and <code>sql/analytics_queries.sql</code>.</p>
  {sql_html}
  <h3>Reproduce this report</h3>
  <p class="lede"><code>python -m maintrack all --seed 42</code> regenerates the synthetic sources, runs the full pipeline and rewrites every deliverable. The ground-truth file produced by the generator is used to benchmark detection quality.</p>
</section>

<footer class="footer">
  <div>MaintTrack v1.0 · Generated {bundle.generated_at:%d %B %Y %H:%M} · {_esc(bundle.cfg.company)}</div>
  <div>All source data is synthetic but structurally faithful to plant registers, CMMS exports, legacy systems and controlled O&amp;M documents.</div>
</footer>
</main>
</body>
</html>
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
    LOGGER.info("Wrote HTML dashboard: %s", path)
    return path
