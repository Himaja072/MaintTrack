"""Word report: the formal technical documentation deliverable."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

from ..utils import get_logger
from ..validate.rules import RULES
from .bundle import ReportBundle
from .theme import PALETTE

LOGGER = get_logger("word")

NAVY = RGBColor.from_string(PALETTE.navy)
BLUE = RGBColor.from_string(PALETTE.blue)
GREY = RGBColor.from_string(PALETTE.grey)
DARK = RGBColor.from_string(PALETTE.dark)
WHITE = RGBColor.from_string("FFFFFF")
LIGHT_HEX = PALETTE.light
ZEBRA_HEX = "F7F9FC"
SEVERITY_HEX = {"CRITICAL": "8B1E3F", "HIGH": "C73E1D", "MEDIUM": "F18F01", "LOW": "8A9BA8"}


def _shade(cell, color: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), color.lstrip("#"))
    properties.append(shading)


def _cell_text(cell, text: Any, bold: bool = False, size: float = 8.5, color: RGBColor | None = None, align=None) -> None:
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(1)
    paragraph.paragraph_format.space_before = Pt(1)
    if align:
        paragraph.alignment = align
    run = paragraph.add_run(str(text))
    run.font.size = Pt(size)
    run.font.name = "Calibri"
    run.bold = bold
    if color:
        run.font.color.rgb = color


def _repeat_header(row) -> None:
    properties = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    properties.append(header)


def _table(
    doc,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    widths: Sequence[float] | None = None,
    font_size: float = 8.5,
    severity_column: int | None = None,
    header_fill: str = PALETTE.navy,
    align_right: Sequence[int] = (),
) -> Any:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    header_cells = table.rows[0].cells
    for index, header in enumerate(headers):
        _cell_text(header_cells[index], header, bold=True, size=font_size, color=WHITE,
                   align=WD_ALIGN_PARAGRAPH.CENTER)
        _shade(header_cells[index], header_fill)
    _repeat_header(table.rows[0])

    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        for column_index, value in enumerate(row):
            align = WD_ALIGN_PARAGRAPH.RIGHT if column_index in align_right else None
            _cell_text(cells[column_index], value, size=font_size, align=align)
            if severity_column is not None and column_index == severity_column:
                color = SEVERITY_HEX.get(str(value).upper())
                if color:
                    _shade(cells[column_index], color)
                    for run in cells[column_index].paragraphs[0].runs:
                        run.font.color.rgb = WHITE
                        run.bold = True
            elif row_index % 2 == 1:
                _shade(cells[column_index], ZEBRA_HEX)

    if widths:
        for row in table.rows:
            for index, width in enumerate(widths):
                if index < len(row.cells):
                    row.cells[index].width = Inches(width)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return table


def _caption(doc, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(text)
    run.italic = True
    run.font.size = Pt(8)
    run.font.color.rgb = GREY
    paragraph.paragraph_format.space_after = Pt(8)


def _picture(doc, path: Path, width: float = 6.1, caption: str = "") -> None:
    if not path or not path.exists():
        return
    doc.add_picture(str(path), width=Inches(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    if caption:
        _caption(doc, caption)


def _bullets(doc, items: Iterable[str], style: str = "List Bullet") -> None:
    for item in items:
        paragraph = doc.add_paragraph(item, style=style)
        paragraph.paragraph_format.space_after = Pt(2)
        for run in paragraph.runs:
            run.font.size = Pt(9.5)


def _heading(doc, text: str, level: int = 1) -> None:
    heading = doc.add_heading(text, level=level)
    for run in heading.runs:
        run.font.name = "Calibri"
        run.font.color.rgb = NAVY if level == 1 else BLUE
        run.font.size = Pt(16 if level == 1 else 12.5 if level == 2 else 11)
        run.bold = True
    heading.paragraph_format.space_before = Pt(14 if level == 1 else 10)
    heading.paragraph_format.space_after = Pt(6)


def _body(doc, text: str, size: float = 10, bold: bool = False, italic: bool = False) -> None:
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def _field(paragraph, instruction: str) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = instruction
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)


def _kpi_grid(doc, metrics: list[dict[str, str]], columns: int = 2) -> None:
    rows = (len(metrics) + columns - 1) // columns
    table = doc.add_table(rows=rows, cols=columns)
    table.autofit = True
    for index, metric in enumerate(metrics):
        cell = table.cell(index // columns, index % columns)
        cell.text = ""
        label = cell.paragraphs[0]
        label.paragraph_format.space_before = Pt(4)
        label.paragraph_format.space_after = Pt(0)
        run = label.add_run(metric["label"].upper())
        run.font.size = Pt(7.5)
        run.bold = True
        run.font.color.rgb = GREY

        value = cell.add_paragraph()
        value.paragraph_format.space_after = Pt(0)
        run = value.add_run(metric["value"])
        run.font.size = Pt(17)
        run.bold = True
        run.font.color.rgb = NAVY

        note = cell.add_paragraph()
        note.paragraph_format.space_after = Pt(4)
        run = note.add_run(metric["note"])
        run.font.size = Pt(7.5)
        run.font.color.rgb = GREY
        _shade(cell, LIGHT_HEX)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def _header_footer(section, bundle: ReportBundle) -> None:
    header = section.header.paragraphs[0]
    header.text = ""
    run = header.add_run(f"{bundle.cfg.company}  |  {bundle.cfg.title}")
    run.font.size = Pt(8)
    run.font.color.rgb = GREY
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    footer = section.footer.paragraphs[0]
    footer.text = ""
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run("Internal - Reliability Engineering  |  Page ")
    run.font.size = Pt(8)
    run.font.color.rgb = GREY
    _field(footer, "PAGE")
    run = footer.add_run(" of ")
    run.font.size = Pt(8)
    run.font.color.rgb = GREY
    _field(footer, "NUMPAGES")


def _title_page(doc, bundle: ReportBundle) -> None:
    for _ in range(3):
        doc.add_paragraph()
    paragraph = doc.add_paragraph()
    run = paragraph.add_run("MAINTTRACK")
    run.font.size = Pt(40)
    run.bold = True
    run.font.color.rgb = NAVY
    paragraph.paragraph_format.space_after = Pt(0)

    paragraph = doc.add_paragraph()
    run = paragraph.add_run("Multi-Source Maintenance Data Verification\n& Technical Documentation")
    run.font.size = Pt(20)
    run.font.color.rgb = BLUE
    run.bold = True
    paragraph.paragraph_format.space_after = Pt(18)

    line = doc.add_paragraph()
    line.paragraph_format.space_after = Pt(24)
    run = line.add_run("─" * 58)
    run.font.color.rgb = RGBColor.from_string(PALETTE.amber)
    run.font.size = Pt(10)

    metadata = [
        ("Prepared for", bundle.cfg.company),
        ("Prepared by", bundle.cfg.author),
        ("Report date", bundle.generated_at.strftime("%d %B %Y")),
        ("Data window", f"{bundle.standardized.window_start:%d %b %Y} – {bundle.standardized.window_end:%d %b %Y}"),
        ("Sites", ", ".join(sorted(bundle.standardized.golden["site"].dropna().unique()))),
        ("Document reference", f"MT-REL-{bundle.generated_at:%Y%m}-001"),
        ("Revision", "1.0"),
        ("Classification", "Internal – Reliability Engineering"),
    ]
    table = doc.add_table(rows=0, cols=2)
    for label, value in metadata:
        cells = table.add_row().cells
        _cell_text(cells[0], label, bold=True, size=9.5, color=NAVY)
        _cell_text(cells[1], value, size=9.5)

    doc.add_paragraph()
    _body(
        doc,
        "This report consolidates the engineering asset register, the CMMS equipment and work-order "
        "extracts, the legacy maintenance export and the controlled O&M scope documents into a single "
        "verified view of asset health, maintenance performance and documentation coverage. It records "
        "every discrepancy found, the reconciliation outcome and the corrective actions required before "
        "the data can be relied upon for reliability decisions.",
        size=9.5,
        italic=True,
    )
    doc.add_page_break()


def _contents(doc) -> None:
    _heading(doc, "Contents", 1)
    entries = [
        ("1.", "Executive summary"),
        ("2.", "Scope, sources and method"),
        ("3.", "Data quality assessment"),
        ("4.", "Cross-source reconciliation"),
        ("5.", "Reliability performance"),
        ("6.", "Maintenance bottlenecks"),
        ("7.", "Task selection and scope validation"),
        ("8.", "Recommendations and remediation plan"),
        ("9.", "Conclusion"),
        ("A.", "Appendix A – Validation rule catalogue"),
        ("B.", "Appendix B – SQL query index"),
        ("C.", "Appendix C – Data dictionary summary"),
    ]
    for number, title in entries:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(3)
        run = paragraph.add_run(f"{number}\t{title}")
        run.font.size = Pt(10)
        run.font.color.rgb = DARK
    doc.add_page_break()


def _executive(doc, bundle: ReportBundle) -> None:
    _heading(doc, "1. Executive summary", 1)
    kpis = bundle.analytics.kpis
    counts = bundle.severity_counts()
    _body(
        doc,
        f"MaintTrack verified {kpis['assets_total']} assets and {kpis['work_orders_total']:,} work orders across "
        f"{bundle.standardized.golden['site'].nunique()} sites and {len(bundle.ingest.profiles)} source extracts. "
        f"The reconciled dataset supports a fleet availability of "
        f"{kpis['availability']:.2%}, an MTBF of {kpis['mtbf_hours']:,.0f} hours and an MTTR of {kpis['mttr_hours']:.1f} hours. "
        f"Preventive maintenance compliance is {kpis['pm_compliance']:.0%}, and {kpis['backlog_count']} work orders "
        f"remain open, the oldest aged {kpis['backlog_max_age_days']} days.",
    )
    _body(
        doc,
        f"The verification raised {len(bundle.findings)} findings: {counts['CRITICAL']} critical, {counts['HIGH']} high, "
        f"{counts['MEDIUM']} medium and {counts['LOW']} low. {kpis['excluded_work_orders']} work orders worth "
        f"${kpis['excluded_cost']:,.0f} were quarantined from KPI calculation, and the validated maintenance spend "
        f"is ${kpis['total_cost']:,.0f}. The rule engine recovered {bundle.detection.true_positives} of "
        f"{bundle.detection.true_positives + bundle.detection.false_negatives} deliberately injected defects "
        f"(F1 {bundle.detection.f1:.2f}), confirming the checks behave as designed.",
    )
    _kpi_grid(doc, bundle.summary_metrics())
    _heading(doc, "1.1 Key insights", 2)
    _bullets(doc, bundle.insights())

    _heading(doc, "1.2 Priority actions", 2)
    recommendations = build_recommendations(bundle)
    _table(
        doc,
        ["#", "Priority", "Action", "Owner"],
        [(index + 1, priority, action, owner) for index, (priority, action, owner, _) in enumerate(recommendations[:6])],
        widths=[0.35, 0.75, 4.0, 1.25],
        severity_column=1,
        font_size=8,
    )


def _scope(doc, bundle: ReportBundle) -> None:
    _heading(doc, "2. Scope, sources and method", 1)
    _body(
        doc,
        "The review covers the full maintenance data chain for the Northfield, Riverside and Eastgate sites: "
        "the engineering asset register, the CMMS equipment master and work-order history, the legacy "
        "maintenance export retained after the system migration, the preventive maintenance plan and the "
        "controlled O&M scope documents. Each source is extracted as-is, profiled, standardised to a common "
        "schema, validated, reconciled and finally analysed.",
    )
    _heading(doc, "2.1 Sources in scope", 2)
    rows = []
    for profile in bundle.ingest.profiles:
        rows.append(
            (
                profile.dataset,
                profile.source_system,
                f"{profile.row_count:,}",
                profile.column_count,
                f"{profile.null_ratio:.1%}",
                profile.duplicate_rows,
            )
        )
    _table(
        doc,
        ["Dataset", "System", "Rows", "Columns", "Null rate", "Duplicate rows"],
        rows,
        widths=[1.5, 1.1, 0.8, 0.8, 0.9, 1.1],
        align_right=(2, 3, 4, 5),
    )
    _body(
        doc,
        f"In addition, {len(bundle.standardized.scope_documents)} controlled O&M scope documents were parsed, yielding "
        f"{len(bundle.standardized.task_library)} preventive task definitions across the asset classes in scope.",
        size=9.5,
    )

    _heading(doc, "2.2 Processing pipeline", 2)
    steps = [
        ("Ingest", "Read Excel, CSV (cp1252, semicolon-delimited), SQLite and DOCX sources; profile every table."),
        ("Standardise", "Resolve headers against a canonical schema, normalise tags, dates, numbers and controlled vocabularies."),
        ("Resolve entities", "Match register and CMMS assets into a golden record using exact and fuzzy tag matching."),
        ("Validate", f"Apply {len(RULES)} rule-based checks across completeness, validity, uniqueness, consistency, integrity and timeliness."),
        ("Reconcile", "Compare register vs CMMS, legacy vs CMMS and PM plan vs controlled scope; run the SQL evidence pack."),
        ("Analyse", "Compute reliability KPIs, backlog ageing, PM compliance, workload and task-selection coverage."),
        ("Report", "Produce this report, the Excel workbook, the PowerPoint deck and the HTML dashboard."),
    ]
    _table(doc, ["Stage", "What happens"], steps, widths=[1.1, 5.2])

    _heading(doc, "2.3 Standardisation rules applied", 2)
    remediation = bundle.standardized.remediations
    actions: dict[str, int] = {}
    for item in remediation:
        actions[item.action] = actions.get(item.action, 0) + 1
    top_actions = sorted(actions.items(), key=lambda pair: pair[1], reverse=True)[:10]
    _table(
        doc,
        ["Remediation action", "Records"],
        [(action.replace("_", " ").title(), count) for action, count in top_actions],
        widths=[4.6, 1.0],
        align_right=(1,),
    )
    _body(
        doc,
        f"{len(remediation):,} individual standardisation actions were applied and logged. No source record was "
        "overwritten: the raw value is retained alongside the normalised value for audit.",
        size=9.5,
    )


def _quality_section(doc, bundle: ReportBundle) -> None:
    _heading(doc, "3. Data quality assessment", 1)
    _body(
        doc,
        f"The row-weighted data quality score is {bundle.overall_quality():.2f}/100. Scores combine completeness of "
        "mandatory fields, validity of formats and domains, uniqueness of keys, internal consistency and "
        "referential integrity. Findings are severity-weighted so that a single critical defect counts for more "
        "than a cosmetic one.",
    )
    scores = [score for score in bundle.validation.scores if score.row_count]
    _table(
        doc,
        ["Dataset", "Rows", "Complete", "Valid", "Unique", "Consistent", "Integrity", "Score", "Grade"],
        [
            (
                score.dataset.replace("_", " "),
                f"{score.row_count:,}",
                f"{score.completeness:.1%}",
                f"{score.validity:.1%}",
                f"{score.uniqueness:.1%}",
                f"{score.consistency:.1%}",
                f"{score.integrity:.1%}",
                f"{score.overall:.2f}",
                score.grade,
            )
            for score in scores
        ],
        widths=[1.35, 0.55, 0.7, 0.6, 0.6, 0.8, 0.7, 0.55, 0.45],
        align_right=(1, 2, 3, 4, 5, 6, 7),
        font_size=8,
    )
    _picture(doc, bundle.charts.get("quality_scorecard", Path()), 5.6, "Figure 1 – Data quality scorecard by dataset")

    counts = bundle.severity_counts()
    _table(
        doc,
        ["Severity", "Findings", "Share"],
        [(severity, count, f"{count / max(len(bundle.findings), 1):.0%}") for severity, count in counts.items()],
        widths=[1.2, 1.0, 1.0],
        severity_column=0,
        align_right=(1, 2),
    )
    _picture(doc, bundle.charts.get("findings_by_severity", Path()), 5.6,
             "Figure 2 – Findings by dataset and severity")

    _heading(doc, "3.1 Most significant findings", 2)
    frame = bundle.findings_frame()
    top = frame.head(14) if not frame.empty else frame
    _table(
        doc,
        ["Severity", "Rule", "Record", "Finding"],
        [
            (row.severity, row.rule_id, row.record_key, _truncate(row.message, 92))
            for row in top.itertuples()
        ],
        widths=[0.8, 0.65, 0.9, 4.0],
        severity_column=0,
        font_size=7.8,
    )
    _caption(doc, "Table 3 – Highest-severity findings (full register in the Excel workbook)")

    _heading(doc, "3.2 Remediation ownership", 2)
    remediation = bundle.remediation_frame()
    if not remediation.empty:
        summary = (
            remediation.groupby(["owner", "priority"], as_index=False)
            .agg(actions=("rule_id", "count"))
            .sort_values(["owner", "priority"])
        )
        pivot = summary.pivot_table(index="owner", columns="priority", values="actions", aggfunc="sum", fill_value=0)
        pivot = pivot.reindex(columns=["CRITICAL", "HIGH", "MEDIUM", "LOW"], fill_value=0)
        rows = [(owner, *(int(pivot.loc[owner, column]) for column in pivot.columns), int(pivot.loc[owner].sum())) for owner in pivot.index]
        _table(
            doc,
            ["Owner", "Critical", "High", "Medium", "Low", "Total"],
            rows,
            widths=[2.6, 0.7, 0.6, 0.7, 0.6, 0.7],
            align_right=(1, 2, 3, 4, 5),
        )
        _caption(doc, "Table 4 – Remediation actions by accountable owner and severity")


def _reconciliation_section(doc, bundle: ReportBundle) -> None:
    _heading(doc, "4. Cross-source reconciliation", 1)
    _body(
        doc,
        "Reconciliation tests whether the same real-world object is described consistently across systems. "
        "Three comparisons are performed: the engineering register against the CMMS equipment master, the "
        "legacy export against the CMMS work-order history, and the preventive plan against the controlled "
        "scope documents. Match rates use the denominator stated for each check so that a system holding "
        "additional post-migration records is not unfairly penalised.",
    )
    checks = bundle.reconciliation.summary_frame()
    _table(
        doc,
        ["Check", "Left", "Right", "Matched", "Left only", "Right only", "Conflicts", "Match rate"],
        [
            (row["name"], row["left_count"], row["right_count"], row["matched"], row["left_only"], row["right_only"], row["conflicts"], f"{row['match_rate']:.1%}")
            for _, row in checks.iterrows()
        ],
        widths=[1.9, 0.55, 0.55, 0.6, 0.6, 0.65, 0.65, 0.7],
        align_right=(1, 2, 3, 4, 5, 6, 7),
        font_size=8,
    )
    _picture(doc, bundle.charts.get("reconciliation", Path()), 5.9,
             "Figure 3 – Cross-source reconciliation outcomes")

    detail = bundle.reconciliation.frame()
    if not detail.empty:
        _heading(doc, "4.1 Principal discrepancies", 2)
        rows = [
            (row.check_id, row.record_key, row.field, _truncate(str(row.left_value), 26), _truncate(str(row.right_value), 26))
            for row in detail.head(16).itertuples()
        ]
        _table(doc, ["Check", "Record", "Field", "Left value", "Right value"], rows,
               widths=[0.7, 1.0, 0.9, 2.0, 2.0], font_size=7.8)
        _caption(doc, "Table 5 – Record-level reconciliation exceptions (full list in the workbook)")


def _reliability_section(doc, bundle: ReportBundle) -> None:
    kpis = bundle.analytics.kpis
    _heading(doc, "5. Reliability performance", 1)
    _body(
        doc,
        f"Reliability metrics are computed only on validated work orders. {kpis['excluded_work_orders']} work orders "
        f"worth ${kpis['excluded_cost']:,.0f} were quarantined, preventing impossible dates and cost outliers from "
        f"distorting MTBF and MTTR. Over the {kpis['window_days']}-day observation window the fleet recorded "
        f"{kpis['failures']} corrective failures and {kpis['total_downtime_hours']:,.0f} hours of downtime. "
        f"{kpis['failures'] - kpis['uncoded_failures']} of those failures carry a failure code and populate the "
        f"Pareto below; the remaining {kpis['uncoded_failures']} are uncoded and are raised as completeness findings.",
    )
    _table(
        doc,
        ["Metric", "Value", "Interpretation"],
        [
            ("MTBF", f"{kpis['mtbf_hours']:,.0f} h", "Mean operating time between corrective failures"),
            ("MTTR", f"{kpis['mttr_hours']:.1f} h", "Mean downtime per corrective failure"),
            ("Availability", f"{kpis['availability']:.2%}", "MTBF / (MTBF + MTTR) across in-service assets"),
            ("Repeat failure rate", f"{kpis['repeat_failure_rate']:.0%}", f"Same asset and code within {bundle.cfg.thresholds['repeat_failure_window_days']} days"),
            ("Corrective spend", f"${bundle.analytics.kpis['total_cost']:,.0f}", "Validated maintenance cost in scope"),
        ],
        widths=[1.4, 1.1, 3.8],
        align_right=(1,),
    )
    _picture(doc, bundle.charts.get("failure_pareto", Path()), 5.9,
             "Figure 4 – Failure Pareto: corrective events by failure code")

    pareto = bundle.analytics.failure_pareto
    if not pareto.empty:
        _table(
            doc,
            ["Code", "Description", "Events", "Downtime (h)", "Cost", "Cumulative"],
            [
                (row.failure_code, _truncate(row.description, 44), row.failures, f"{row.downtime_hours:,.1f}",
                 f"${row.cost:,.0f}", f"{row.cumulative_share:.0%}")
                for row in pareto.itertuples()
            ],
            widths=[0.6, 2.5, 0.55, 0.75, 0.8, 0.7],
            align_right=(2, 3, 4, 5),
            font_size=8,
        )
        _caption(doc, "Table 6 – Failure-mode Pareto")

    _heading(doc, "5.1 Bad actors", 2)
    _body(
        doc,
        "A small number of assets drive a disproportionate share of downtime. These are the first candidates "
        "for root-cause analysis and preventive-scope redesign.",
        size=9.5,
    )
    _picture(doc, bundle.charts.get("bad_actors", Path()), 5.6, "Figure 5 – Assets driving corrective downtime")
    bad = bundle.analytics.bad_actors
    if not bad.empty:
        _table(
            doc,
            ["Asset", "Type", "Failures", "Downtime (h)", "Share", "Cumulative"],
            [
                (row.asset_id, row.asset_type, row.failures, f"{row.downtime_hours:,.1f}",
                 f"{row.downtime_share:.0%}", f"{row.cumulative_downtime_share:.0%}")
                for row in bad.head(8).itertuples()
            ],
            widths=[0.8, 1.0, 0.65, 0.9, 0.6, 0.8],
            align_right=(2, 3, 4, 5),
        )
        _caption(doc, "Table 7 – Top bad actors by corrective downtime")


def _bottleneck_section(doc, bundle: ReportBundle) -> None:
    kpis = bundle.analytics.kpis
    _heading(doc, "6. Maintenance bottlenecks", 1)
    _body(
        doc,
        f"The open backlog stands at {kpis['backlog_count']} work orders carrying {kpis['backlog_labor_hours']:,.0f} "
        f"labour hours, with an average age of {kpis['backlog_avg_age_days']:.0f} days. {kpis['backlog_p1_over_target']} "
        f"P1 orders exceed the 24-hour response target. Preventive compliance is {kpis['pm_compliance']:.0%} against a "
        f"90% target; {kpis['pm_missed']} occurrences were missed entirely.",
    )
    _picture(doc, bundle.charts.get("backlog_aging", Path()), 5.6, "Figure 6 – Backlog ageing by priority")
    _table(
        doc,
        ["Age bucket", "P1", "P2", "P3", "P4", "Total"],
        [
            (row.age_bucket, row.P1, row.P2, row.P3, row.P4, row.Total)
            for row in bundle.analytics.backlog_pivot.itertuples()
        ],
        widths=[1.1, 0.6, 0.6, 0.6, 0.6, 0.7],
        align_right=(1, 2, 3, 4, 5),
    )
    _caption(doc, "Table 8 – Open work orders by age bucket and priority")

    _picture(doc, bundle.charts.get("pm_compliance", Path()), 5.9,
             "Figure 7 – Preventive maintenance compliance by month")
    crew = bundle.analytics.pm_compliance_by_crew
    if not crew.empty:
        _table(
            doc,
            ["Crew", "Due", "On time", "Late", "Missed", "Compliance"],
            [
                (row.crew, row.due, row.on_time, row.late, row.missed, f"{row.compliance_rate:.1%}")
                for row in crew.itertuples()
            ],
            widths=[2.2, 0.6, 0.7, 0.6, 0.6, 0.8],
            align_right=(1, 2, 3, 4, 5),
        )
        _caption(doc, "Table 9 – PM compliance by crew")

    _heading(doc, "6.1 Workload and response", 2)
    workload = bundle.analytics.technician_workload.head(6)
    _table(
        doc,
        ["Technician", "Completed", "Labour (h)", "Open", "Utilisation"],
        [
            (row.technician, row.completed_wos, f"{row.labor_hours:,.0f}", row.open_wos, f"{row.utilization:.0%}")
            for row in workload.itertuples()
        ],
        widths=[1.6, 0.8, 0.8, 0.6, 0.8],
        align_right=(1, 2, 3, 4),
    )
    _caption(doc, "Table 10 – Technician workload (utilisation against 40 h/week)")

    response = bundle.analytics.priority_response
    if not response.empty:
        _table(
            doc,
            ["Priority", "Samples", "Mean response (d)", "P90 (d)", "Within target", "Target (d)"],
            [
                (row.priority, row.count, f"{row.mean_response_days:.1f}", f"{row.p90_response_days:.1f}",
                 f"{row.within_target:.0%}", row.target_days)
                for row in response.itertuples()
            ],
            widths=[0.8, 0.7, 1.1, 0.7, 0.9, 0.8],
            align_right=(1, 2, 3, 4, 5),
        )
        _caption(doc, "Table 11 – Response performance by priority")


def _task_section(doc, bundle: ReportBundle) -> None:
    _heading(doc, "7. Task selection and scope validation", 1)
    _body(
        doc,
        "The task-selection analysis maps observed failure modes to the preventive tasks defined in the "
        "controlled scope documents. A failure mode is covered when at least one task for that asset class "
        "addresses it; it is under-covered when the only matching tasks run annually or less often despite a "
        "high failure share; and it is a gap when no task addresses it at all.",
    )
    _picture(doc, bundle.charts.get("task_coverage", Path()), 4.8,
             "Figure 8 – Preventive coverage of observed failure modes")
    selection = bundle.analytics.task_selection
    if not selection.empty:
        focus = selection[selection["coverage_status"].isin(["GAP", "UNDER-COVERED"])].head(12)
        _table(
            doc,
            ["Asset class", "Failure mode", "Events", "Share", "Status", "Recommended action"],
            [
                (row.asset_type, row.failure_code, row.failures, f"{row.failure_share:.0%}",
                 row.coverage_status, _truncate(row.recommended_action, 58))
                for row in focus.itertuples()
            ],
            widths=[1.0, 0.7, 0.55, 0.5, 0.9, 2.9],
            align_right=(2, 3),
            font_size=7.8,
        )
        _caption(doc, "Table 12 – Coverage gaps and under-covered failure modes")
    _body(
        doc,
        f"{bundle.analytics.coverage_summary.get('GAP', 0)} failure modes have no preventive coverage and "
        f"{bundle.analytics.coverage_summary.get('UNDER-COVERED', 0)} are under-covered. These results feed "
        "directly into the task-selection review with maintenance and reliability engineering.",
        size=9.5,
    )


def build_recommendations(bundle: ReportBundle) -> list[tuple[str, str, str, str]]:
    """Return (priority, action, owner, benefit) tuples."""
    kpis = bundle.analytics.kpis
    counts = bundle.severity_counts()
    recommendations = [
        (
            "CRITICAL",
            f"Recover the {bundle.reconciliation.checks[1].left_only if len(bundle.reconciliation.checks) > 1 else 0} work orders lost in the "
            "legacy migration and re-run the reconciliation before closing the migration project.",
            "Asset Reliability Engineer",
            "Restores full maintenance history and prevents blind spots in reliability analysis",
        ),
        (
            "CRITICAL",
            f"Correct the {counts['CRITICAL']} critical findings first: duplicate keys, orphan asset references and "
            "completion dates that precede creation.",
            "CMMS Administrator",
            "Removes joins that inflate counts and impossible timelines that corrupt MTBF",
        ),
        (
            "HIGH",
            f"Resolve the {bundle.reconciliation.checks[0].conflicts if bundle.reconciliation.checks else 0} asset attribute conflicts between the "
            "register and CMMS, agreeing a single authoritative source per attribute.",
            "Asset Reliability Engineer",
            "Aligns criticality, status and manufacturer data used for prioritisation and spares",
        ),
        (
            "HIGH",
            "Align PM-V-002 and any other frequency conflicts with the controlled scope, then re-baseline the PM plan.",
            "Maintenance Planner",
            "Ensures the plan delivers the strategy approved in the controlled documentation",
        ),
        (
            "HIGH",
            f"Publish an O&M scope document for the Agitator class, which has "
            f"{bundle.analytics.coverage_summary.get('GAP', 0)} uncovered failure modes.",
            "Reliability Engineering Manager",
            "Closes the largest documentation gap and gives planners an approved task basis",
        ),
        (
            "HIGH",
            f"Lift PM compliance from {kpis['pm_compliance']:.0%} to 90% by scheduling the {kpis['pm_missed']} missed "
            "occurrences and reviewing crew capacity.",
            "Maintenance Manager",
            "Reduces reactive work and protects availability",
        ),
        (
            "MEDIUM",
            f"Launch root-cause analysis on the top five bad actors and the {kpis['repeat_failure_rate']:.0%} repeat-failure "
            "population.",
            "Reliability Engineer",
            "Targets the small asset set driving most corrective downtime",
        ),
        (
            "MEDIUM",
            f"Clear the {kpis['backlog_p1_over_target']} P1 orders past target and re-plan the {kpis['backlog_count']}-order "
            f"backlog, oldest {kpis['backlog_max_age_days']} days.",
            "Maintenance Planner",
            "Restores response discipline and frees locked labour hours",
        ),
        (
            "MEDIUM",
            "Add validation at the point of entry: mandatory fields, tag-format masks, date-order checks and "
            "controlled-vocabulary picklists in the CMMS.",
            "CMMS Administrator",
            "Prevents recurrence of the defects found in this review",
        ),
        (
            "LOW",
            f"Formalise a quarterly data-quality review using this workbook; current score is {bundle.overall_quality():.2f}/100.",
            "Maintenance Data Steward",
            "Sustains data quality between migrations and audits",
        ),
    ]
    return recommendations


def _recommendations_section(doc, bundle: ReportBundle) -> None:
    _heading(doc, "8. Recommendations and remediation plan", 1)
    _body(
        doc,
        "The actions below are ordered by severity and dependency. Each has a single accountable owner and a "
        "stated benefit so that progress can be tracked in the monthly reliability review.",
    )
    recommendations = build_recommendations(bundle)
    _table(
        doc,
        ["#", "Priority", "Action", "Owner", "Expected benefit"],
        [
            (index + 1, priority, action, owner, benefit)
            for index, (priority, action, owner, benefit) in enumerate(recommendations)
        ],
        widths=[0.3, 0.7, 2.7, 1.1, 1.6],
        severity_column=1,
        font_size=7.6,
    )
    _caption(doc, "Table 13 – Prioritised remediation plan")

    remediation = bundle.remediation_frame()
    if not remediation.empty:
        by_category = (
            remediation.groupby("category", as_index=False)
            .agg(actions=("rule_id", "count"))
            .sort_values("actions", ascending=False)
        )
        _table(
            doc,
            ["Category", "Actions", "Typical fix"],
            [
                (row.category, row.actions, _typical_fix(row.category))
                for row in by_category.itertuples()
            ],
            widths=[1.3, 0.7, 4.2],
            align_right=(1,),
            font_size=8,
        )
        _caption(doc, "Table 14 – Remediation volume by category")


def _typical_fix(category: str) -> str:
    return {
        "COMPLETENESS": "Populate the mandatory field from the source system or a controlled reference",
        "VALIDITY": "Correct the value to the approved format or vocabulary",
        "UNIQUENESS": "Merge or retire the duplicate record and enforce the key",
        "CONSISTENCY": "Re-key the dates so the sequence is logical",
        "INTEGRITY": "Create the missing asset/task reference or repoint the record",
        "TIMELINESS": "Re-synchronise the record and set a refresh SLA",
        "DOMAIN": "Map the value to the controlled vocabulary",
        "FORMAT": "Re-format or re-key the value; add an input mask",
        "RANGE": "Investigate and correct the implausible value",
        "OUTLIER": "Validate against the work order and adjust or annotate",
        "RECONCILIATION": "Agree the authoritative value and align both systems",
    }.get(category, "Review and correct the record")


def _conclusion(doc, bundle: ReportBundle) -> None:
    _heading(doc, "9. Conclusion", 1)
    _body(
        doc,
        f"The maintenance dataset is fit for reliability analysis once the {bundle.severity_counts()['CRITICAL']} critical "
        f"and {bundle.severity_counts()['HIGH']} high findings are corrected. The underlying equipment population is "
        f"stable, with fleet availability of {bundle.analytics.kpis['availability']:.2%}, but preventive execution "
        f"({bundle.analytics.kpis['pm_compliance']:.0%}) and documentation coverage are the binding constraints on "
        "further improvement.",
    )
    _body(
        doc,
        "Three themes emerge. First, the migration from the legacy system lost a small number of work orders and "
        "changed key attributes on others; these must be recovered before the legacy system is decommissioned. "
        "Second, preventive scope is incomplete for at least one asset class and misaligned for at least one task "
        "interval, which explains part of the repeat-failure population. Third, data entry controls are the "
        "cheapest long-term fix: most findings are the kind of error that a mandatory field, a picklist or a "
        "date-order check would have prevented.",
    )
    _body(
        doc,
        "Implementing the ten actions in Section 8, with the owners named, addresses every critical finding and "
        "the majority of high findings. Re-running this pipeline after remediation will quantify the improvement "
        "against the baseline recorded in this report.",
    )


def _appendix_rules(doc, bundle: ReportBundle) -> None:
    doc.add_page_break()
    _heading(doc, "Appendix A – Validation rule catalogue", 1)
    frame = bundle.findings_frame()
    counts = frame.groupby("rule_id").size().to_dict() if not frame.empty else {}
    rows = [
        (rule.rule_id, rule.name, rule.category.value, rule.severity.value, counts.get(rule.rule_id, 0), _truncate(rule.description, 62))
        for rule in RULES
    ]
    _table(
        doc,
        ["ID", "Rule", "Dimension", "Severity", "Found", "Description"],
        rows,
        widths=[0.55, 1.25, 0.8, 0.7, 0.45, 2.7],
        severity_column=3,
        font_size=7.2,
    )
    _caption(doc, "Table A1 – Rule catalogue and findings count")


def _appendix_sql(doc, bundle: ReportBundle) -> None:
    _heading(doc, "Appendix B – SQL query index", 1)
    summary = bundle.sql.summary()
    if not summary.empty:
        _table(
            doc,
            ["Query", "Description", "Rows"],
            [(row.query, _truncate(row.description, 78), row.rows_returned) for row in summary.itertuples()],
            widths=[1.7, 4.2, 0.5],
            align_right=(2,),
            font_size=7.6,
        )
        _caption(doc, "Table B1 – Named SQL queries executed against the standardised data")


def _appendix_dictionary(doc, bundle: ReportBundle) -> None:
    _heading(doc, "Appendix C – Data dictionary summary", 1)
    from ..standardize.schema import TABLE_SPECS

    rows = []
    for dataset, spec in TABLE_SPECS.items():
        rows.append(
            (
                dataset,
                spec.source_system,
                len(spec.fields),
                len(spec.required),
                ", ".join(spec.required[:5]) + ("…" if len(spec.required) > 5 else ""),
                spec.key,
            )
        )
    _table(
        doc,
        ["Dataset", "System", "Fields", "Mandatory", "Mandatory fields", "Key"],
        rows,
        widths=[1.3, 0.9, 0.5, 0.7, 3.0, 0.8],
        align_right=(2, 3),
        font_size=8,
    )
    _caption(doc, "Table C1 – Canonical datasets and mandatory fields")
    _body(
        doc,
        "Controlled vocabularies, validation thresholds and the full field-level dictionary are provided in the "
        "Data Dictionary sheet of the accompanying Excel workbook.",
        size=9,
        italic=True,
    )


def _truncate(text: Any, length: int) -> str:
    value = str(text).replace("\n", " ").strip()
    return value if len(value) <= length else value[: length - 1] + "…"


def write_word(bundle: ReportBundle, path: Path) -> Path:
    doc = Document()
    section = doc.sections[0]
    section.page_height = Cm(29.7)
    section.page_width = Cm(21.0)
    section.top_margin = Cm(1.9)
    section.bottom_margin = Cm(1.8)
    section.left_margin = Cm(2.0)
    section.right_margin = Cm(2.0)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    normal.paragraph_format.space_after = Pt(4)

    _header_footer(section, bundle)
    _title_page(doc, bundle)
    _contents(doc)
    _executive(doc, bundle)
    _scope(doc, bundle)
    _quality_section(doc, bundle)
    _reconciliation_section(doc, bundle)
    _reliability_section(doc, bundle)
    _bottleneck_section(doc, bundle)
    _task_section(doc, bundle)
    _recommendations_section(doc, bundle)
    _conclusion(doc, bundle)
    _appendix_rules(doc, bundle)
    _appendix_sql(doc, bundle)
    _appendix_dictionary(doc, bundle)

    core = doc.core_properties
    core.title = "MaintTrack – Maintenance Data Verification & Technical Documentation"
    core.author = bundle.cfg.author
    core.company = bundle.cfg.company
    core.subject = "Multi-source maintenance data verification, reconciliation and reliability analysis"
    core.comments = "Generated by MaintTrack"

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    LOGGER.info("Wrote Word report: %s", path)
    return path
