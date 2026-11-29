"""PowerPoint deck: the stakeholder-facing validation read-out."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

from ..utils import get_logger
from ..validate.rules import RULES
from .bundle import ReportBundle
from .theme import PALETTE

LOGGER = get_logger("powerpoint")

NAVY = RGBColor.from_string(PALETTE.navy)
BLUE = RGBColor.from_string(PALETTE.blue)
TEAL = RGBColor.from_string(PALETTE.teal)
AMBER = RGBColor.from_string(PALETTE.amber)
RED = RGBColor.from_string(PALETTE.red)
GREY = RGBColor.from_string(PALETTE.grey)
LIGHT = RGBColor.from_string(PALETTE.light)
WHITE = RGBColor.from_string("FFFFFF")
DARK = RGBColor.from_string(PALETTE.dark)

SEVERITY_RGB = {
    "CRITICAL": RGBColor.from_string("8B1E3F"),
    "HIGH": RGBColor.from_string("C73E1D"),
    "MEDIUM": RGBColor.from_string("F18F01"),
    "LOW": RGBColor.from_string("8A9BA8"),
}

SLIDE_WIDTH = Inches(13.333)
SLIDE_HEIGHT = Inches(7.5)


def _blank(prs: Presentation):
    return prs.slides.add_slide(prs.slide_layouts[6])


def _rect(slide, left, top, width, height, color: RGBColor, line: bool = False):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    if not line:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _text(
    slide,
    text: str,
    left,
    top,
    width,
    height,
    size: float = 14,
    bold: bool = False,
    color: RGBColor = DARK,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    italic: bool = False,
    font: str = "Calibri",
):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = Inches(0.05)
    frame.margin_right = Inches(0.05)
    frame.margin_top = Inches(0.02)
    frame.margin_bottom = Inches(0.02)
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = font
    run.font.color.rgb = color
    return box


def _bullets(slide, items: Iterable[str], left, top, width, height, size: float = 15, color: RGBColor = DARK, spacing: float = 8):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = Inches(0.05)
    for index, item in enumerate(items):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.space_after = Pt(spacing)
        run = paragraph.add_run()
        run.text = f"▸  {item}"
        run.font.size = Pt(size)
        run.font.color.rgb = color
        run.font.name = "Calibri"
    return box


def _header(slide, title: str, subtitle: str = "", bundle: ReportBundle | None = None, index: int | None = None) -> None:
    _rect(slide, 0, 0, SLIDE_WIDTH, Inches(0.09), AMBER)
    _text(slide, title, Inches(0.55), Inches(0.32), Inches(11.6), Inches(0.6), size=26, bold=True, color=NAVY)
    if subtitle:
        _text(slide, subtitle, Inches(0.57), Inches(0.92), Inches(11.9), Inches(0.4), size=12.5, color=GREY)
    if bundle and index is not None:
        _text(slide, f"{bundle.cfg.company}  |  Maintenance Data Verification", Inches(0.55), Inches(7.08), Inches(8), Inches(0.3), size=9, color=GREY)
        _text(slide, str(index), Inches(12.2), Inches(7.08), Inches(0.6), Inches(0.3), size=9, color=GREY, align=PP_ALIGN.RIGHT)


def _kpi_tiles(slide, metrics: list[dict[str, str]], left, top, width, height, columns: int = 4) -> None:
    rows = (len(metrics) + columns - 1) // columns
    gap = Inches(0.16)
    tile_width = int((width - gap * (columns - 1)) / columns)
    tile_height = int((height - gap * (rows - 1)) / rows)
    for index, metric in enumerate(metrics):
        row, column = divmod(index, columns)
        x = left + column * (tile_width + gap)
        y = top + row * (tile_height + gap)
        _rect(slide, x, y, tile_width, tile_height, LIGHT)
        _rect(slide, x, y, Inches(0.06), tile_height, BLUE)
        _text(slide, metric["label"].upper(), x + Inches(0.16), y + Inches(0.1), tile_width - Inches(0.2), Inches(0.25), size=8.5, bold=True, color=GREY)
        _text(slide, metric["value"], x + Inches(0.14), y + Inches(0.32), tile_width - Inches(0.2), Inches(0.5), size=24, bold=True, color=NAVY)
        _text(slide, metric["note"], x + Inches(0.16), y + tile_height - Inches(0.42), tile_width - Inches(0.24), Inches(0.38), size=8, color=GREY)


def _table(
    slide,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    left,
    top,
    width,
    column_widths: Sequence[float],
    row_height: float = 0.3,
    font_size: float = 10.5,
    severity_column: int | None = None,
    max_rows: int | None = None,
):
    rows = list(rows)
    if max_rows:
        rows = rows[:max_rows]
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), left, top, width, Inches(row_height * (len(rows) + 1)))
    table = shape.table
    total = sum(column_widths)
    for index, column_width in enumerate(column_widths):
        table.columns[index].width = Emu(int(width * column_width / total))
    table.rows[0].height = Inches(row_height)

    for column, header in enumerate(headers):
        cell = table.cell(0, column)
        cell.text = ""
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        cell.margin_left = Inches(0.06)
        cell.margin_right = Inches(0.04)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        paragraph = cell.text_frame.paragraphs[0]
        run = paragraph.add_run()
        run.text = str(header)
        run.font.size = Pt(font_size - 0.5)
        run.font.bold = True
        run.font.color.rgb = WHITE
        run.font.name = "Calibri"

    for row_index, row in enumerate(rows, start=1):
        table.rows[row_index].height = Inches(row_height)
        for column, value in enumerate(row):
            cell = table.cell(row_index, column)
            cell.text = ""
            cell.margin_left = Inches(0.06)
            cell.margin_right = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = WHITE if row_index % 2 else LIGHT
            if severity_column is not None and column == severity_column:
                color = SEVERITY_RGB.get(str(value).upper())
                if color:
                    cell.fill.fore_color.rgb = color
            paragraph = cell.text_frame.paragraphs[0]
            run = paragraph.add_run()
            run.text = str(value)
            run.font.size = Pt(font_size)
            run.font.name = "Calibri"
            run.font.color.rgb = WHITE if (severity_column is not None and column == severity_column and str(value).upper() in SEVERITY_RGB) else DARK
    return table


def _picture(slide, path: Path | None, left, top, width):
    if not path or not path.exists():
        return
    slide.shapes.add_picture(str(path), left, top, width=width)


def _title_slide(prs: Presentation, bundle: ReportBundle) -> None:
    slide = _blank(prs)
    _rect(slide, 0, 0, SLIDE_WIDTH, SLIDE_HEIGHT, NAVY)
    _rect(slide, Inches(0.9), Inches(2.05), Inches(1.6), Inches(0.07), AMBER)
    _text(slide, "MAINTTRACK", Inches(0.85), Inches(1.15), Inches(9), Inches(0.9), size=48, bold=True, color=WHITE)
    _text(
        slide,
        "Multi-Source Maintenance Data Verification\n& Technical Documentation",
        Inches(0.9),
        Inches(2.3),
        Inches(10.8),
        Inches(1.3),
        size=28,
        bold=True,
        color=RGBColor.from_string("DCE6F2"),
    )
    _text(
        slide,
        "Reliability data quality, cross-source reconciliation and task-selection review",
        Inches(0.9),
        Inches(3.75),
        Inches(9.5),
        Inches(0.5),
        size=15,
        color=RGBColor.from_string("9FB3CC"),
    )
    meta = (
        f"{bundle.cfg.author}  ·  {bundle.cfg.company}\n"
        f"{bundle.generated_at:%d %B %Y}  ·  Data window {bundle.standardized.window_start:%b %Y} – {bundle.standardized.window_end:%b %Y}"
    )
    _text(slide, meta, Inches(0.9), Inches(5.75), Inches(10), Inches(0.8), size=12, color=RGBColor.from_string("9FB3CC"))
    _text(slide, "Internal – Reliability Engineering", Inches(0.9), Inches(6.75), Inches(6), Inches(0.3), size=9, color=RGBColor.from_string("7E93AD"))


def _executive_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _header(slide, "Executive summary", "What the data says, what is wrong with it, and what to fix first", bundle, index)
    metrics = [metric for metric in bundle.summary_metrics() if metric["label"] in {
        "Assets reconciled", "Work orders analysed", "Findings raised", "Overall data quality",
        "PM compliance", "Fleet availability", "Open backlog", "Maintenance spend",
    }]
    _kpi_tiles(slide, metrics, Inches(0.55), Inches(1.45), Inches(12.25), Inches(2.6), columns=4)
    _text(slide, "Key insights", Inches(0.55), Inches(4.3), Inches(6), Inches(0.35), size=15, bold=True, color=NAVY)
    _bullets(slide, bundle.insights()[:5], Inches(0.55), Inches(4.68), Inches(7.4), Inches(2.2), size=11.5, spacing=6)
    _rect(slide, Inches(8.25), Inches(4.3), Inches(4.55), Inches(2.45), LIGHT)
    _text(slide, "Data quality score", Inches(8.45), Inches(4.42), Inches(4), Inches(0.3), size=10, bold=True, color=GREY)
    _text(slide, f"{bundle.overall_quality():.2f}", Inches(8.45), Inches(4.7), Inches(2.4), Inches(0.8), size=40, bold=True, color=NAVY)
    _text(slide, "/ 100", Inches(10.2), Inches(5.05), Inches(1.2), Inches(0.4), size=14, color=GREY)
    _text(
        slide,
        f"Detection F1 {bundle.detection.f1:.2f}  ·  {len(bundle.findings)} findings\n"
        f"{bundle.analytics.kpis['excluded_work_orders']} work orders quarantined  ·  ${bundle.analytics.kpis['excluded_cost']:,.0f} excluded",
        Inches(8.45),
        Inches(5.55),
        Inches(4.2),
        Inches(0.8),
        size=10,
        color=DARK,
    )


def _approach_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _header(slide, "Approach", "Five sources, one canonical model, four verification layers", bundle, index)
    steps = [
        ("1  Ingest", "Excel, CSV (cp1252), SQLite\nand 9 O&M Word documents"),
        ("2  Standardise", "Header mapping, tag and\ndate/number normalisation"),
        ("3  Validate", f"{len(RULES)} rules across six\ndata-quality dimensions"),
        ("4  Reconcile", "Register vs CMMS, legacy\nvs CMMS, plan vs scope"),
        ("5  Analyse", "MTBF/MTTR, Pareto, backlog,\nPM compliance, task coverage"),
    ]
    box_width = Inches(2.32)
    gap = Inches(0.16)
    for position, (title, body) in enumerate(steps):
        x = Inches(0.55) + position * (box_width + gap)
        _rect(slide, x, Inches(1.5), box_width, Inches(1.45), LIGHT)
        _rect(slide, x, Inches(1.5), box_width, Inches(0.07), BLUE)
        _text(slide, title, x + Inches(0.12), Inches(1.63), box_width - Inches(0.2), Inches(0.3), size=13, bold=True, color=NAVY)
        _text(slide, body, x + Inches(0.12), Inches(1.98), box_width - Inches(0.2), Inches(0.85), size=9.5, color=DARK)

    _text(slide, "Sources in scope", Inches(0.55), Inches(3.25), Inches(5), Inches(0.3), size=14, bold=True, color=NAVY)
    rows = [
        (profile.dataset, profile.source_system, f"{profile.row_count:,}", f"{profile.null_ratio:.1%}")
        for profile in bundle.ingest.profiles
    ]
    _table(slide, ["Dataset", "System", "Rows", "Null rate"], rows, Inches(0.55), Inches(3.62), Inches(6.2), [2.2, 1.3, 0.9, 0.9], row_height=0.29, font_size=9.5)

    _rect(slide, Inches(7.05), Inches(3.25), Inches(5.75), Inches(3.3), LIGHT)
    _text(slide, "What makes the result trustworthy", Inches(7.25), Inches(3.38), Inches(5.3), Inches(0.3), size=13, bold=True, color=NAVY)
    _bullets(
        slide,
        [
            f"{len(bundle.standardized.remediations):,} standardisation actions logged with before/after values",
            "Raw values retained for every normalised field",
            f"{len(bundle.findings)} findings traceable to record, field and rule",
            f"{len(bundle.sql.queries)} named SQL queries reproduce the reconciliation and analytics",
            "Detection benchmark against deliberately injected defects",
        ],
        Inches(7.2),
        Inches(3.75),
        Inches(5.4),
        Inches(2.6),
        size=10.5,
        spacing=6,
    )


def _quality_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _header(slide, "Data quality", "Six datasets scored across completeness, validity, uniqueness, consistency and integrity", bundle, index)
    _picture(slide, bundle.charts.get("quality_scorecard"), Inches(0.45), Inches(1.4), Inches(8.0))
    counts = bundle.severity_counts()
    x = Inches(8.7)
    _text(slide, "Findings by severity", x, Inches(1.45), Inches(4.2), Inches(0.3), size=13, bold=True, color=NAVY)
    for position, severity in enumerate(["CRITICAL", "HIGH", "MEDIUM", "LOW"]):
        y = Inches(1.85 + position * 0.62)
        _rect(slide, x, y, Inches(4.1), Inches(0.5), SEVERITY_RGB[severity])
        _text(slide, severity, x + Inches(0.15), y + Inches(0.1), Inches(2.2), Inches(0.3), size=11, bold=True, color=WHITE)
        _text(slide, str(counts[severity]), x + Inches(3.3), y + Inches(0.05), Inches(0.7), Inches(0.4), size=16, bold=True, color=WHITE, align=PP_ALIGN.RIGHT)
    _text(slide, "Most affected datasets", x, Inches(4.45), Inches(4.2), Inches(0.3), size=13, bold=True, color=NAVY)
    worst = sorted([score for score in bundle.validation.scores if score.row_count], key=lambda score: score.overall)[:3]
    _bullets(
        slide,
        [f"{score.dataset.replace('_', ' ')}: {score.overall:.2f} ({score.grade}), {score.records_affected} records affected" for score in worst],
        x,
        Inches(4.82),
        Inches(4.2),
        Inches(1.2),
        size=10,
        spacing=4,
    )
    _text(
        slide,
        f"{bundle.analytics.kpis['excluded_work_orders']} work orders quarantined from KPI calculation\n(${bundle.analytics.kpis['excluded_cost']:,.0f} of spend excluded)",
        x,
        Inches(6.05),
        Inches(4.2),
        Inches(0.7),
        size=9.5,
        italic=True,
        color=GREY,
    )


def _findings_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _header(slide, "Critical and high findings", "Every finding carries a record key, field, evidence pair and a recommended fix", bundle, index)
    frame = bundle.findings_frame()
    focus = frame[frame["severity"].isin(["CRITICAL", "HIGH"])].head(8) if not frame.empty else frame
    rows = [(row.severity, row.rule_id, row.record_key, _truncate(row.message, 70)) for row in focus.itertuples()]
    _table(slide, ["Severity", "Rule", "Record", "Finding"], rows, Inches(0.5), Inches(1.4), Inches(12.35), [1.0, 0.7, 1.1, 8.4], row_height=0.44, font_size=9.5, severity_column=0)
    _text(slide, f"Showing {len(rows)} of {len(bundle.findings)} findings · full register in the Excel workbook", Inches(0.5), Inches(6.5), Inches(10), Inches(0.3), size=9, italic=True, color=GREY)


def _reconciliation_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _header(slide, "Cross-source reconciliation", "Register vs CMMS, legacy vs CMMS, and PM plan vs controlled scope", bundle, index)
    _picture(slide, bundle.charts.get("reconciliation"), Inches(0.4), Inches(1.35), Inches(8.2))
    checks = bundle.reconciliation.summary_frame()
    x = Inches(8.85)
    _text(slide, "What the checks found", x, Inches(1.45), Inches(4.1), Inches(0.3), size=13, bold=True, color=NAVY)
    items = []
    for _, row in checks.iterrows():
        items.append(f"{row['name']}: {row['conflicts']} conflicts, {row['left_only']} left-only, {row['right_only']} right-only")
    _bullets(slide, items, x, Inches(1.82), Inches(4.05), Inches(2.2), size=9.5, spacing=6)
    _rect(slide, x, Inches(4.25), Inches(4.0), Inches(2.4), LIGHT)
    _text(slide, "Migration integrity", x + Inches(0.18), Inches(4.38), Inches(3.7), Inches(0.3), size=11, bold=True, color=NAVY)
    legacy = bundle.reconciliation.checks[1] if len(bundle.reconciliation.checks) > 1 else None
    if legacy:
        _text(slide, f"{legacy.match_rate:.1%}", x + Inches(0.18), Inches(4.68), Inches(2.2), Inches(0.6), size=30, bold=True, color=NAVY)
        _text(
            slide,
            f"of legacy work orders migrated\n{legacy.left_only} lost in migration, {legacy.conflicts} attributes changed",
            x + Inches(0.18),
            Inches(5.3),
            Inches(3.6),
            Inches(1.0),
            size=10,
            color=DARK,
        )


def _reliability_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    kpis = bundle.analytics.kpis
    _header(slide, "Reliability performance", "Validated work orders only: quarantined records are excluded from every KPI", bundle, index)
    tiles = [
        {"label": "MTBF", "value": f"{kpis['mtbf_hours']:,.0f} h", "note": "mean time between failures"},
        {"label": "MTTR", "value": f"{kpis['mttr_hours']:.1f} h", "note": "mean downtime per failure"},
        {"label": "Availability", "value": f"{kpis['availability']:.2%}", "note": "fleet, in-service assets"},
        {"label": "Repeat failures", "value": f"{kpis['repeat_failure_rate']:.0%}", "note": f"within {bundle.cfg.thresholds['repeat_failure_window_days']} days"},
    ]
    _kpi_tiles(slide, tiles, Inches(0.55), Inches(1.4), Inches(12.2), Inches(1.0), columns=4)
    _picture(slide, bundle.charts.get("failure_pareto"), Inches(0.45), Inches(2.6), Inches(7.9))
    _text(slide, "Concentration", Inches(8.6), Inches(2.65), Inches(4.2), Inches(0.3), size=13, bold=True, color=NAVY)
    pareto = bundle.analytics.failure_pareto
    bullets = []
    if not pareto.empty:
        bullets.append(f"{pareto.iloc[0]['failure_code']} leads with {pareto.iloc[0]['share']:.0%} of corrective events")
        top_three = pareto.head(3)["cumulative_share"].max()
        bullets.append(f"Top 3 modes account for {top_three:.0%} of corrective work")
    bad = bundle.analytics.bad_actors
    if not bad.empty:
        bullets.append(f"{bad.iloc[0]['asset_id']} is the worst asset: {bad.iloc[0]['failures']} failures, {bad.iloc[0]['downtime_hours']:.0f} h downtime")
    bullets.append(f"Total corrective spend ${kpis['total_cost']:,.0f} on validated records")
    _bullets(slide, bullets, Inches(8.55), Inches(3.0), Inches(4.3), Inches(2.2), size=10.5, spacing=8)
    _picture(slide, bundle.charts.get("bad_actors"), Inches(8.85), Inches(4.3), Inches(3.8))


def _bottleneck_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    kpis = bundle.analytics.kpis
    _header(slide, "Maintenance bottlenecks", f"Backlog {kpis['backlog_count']} orders · PM compliance {kpis['pm_compliance']:.0%} · {kpis['pm_missed']} PMs missed", bundle, index)
    _picture(slide, bundle.charts.get("backlog_aging"), Inches(0.35), Inches(1.4), Inches(6.25))
    _picture(slide, bundle.charts.get("pm_compliance"), Inches(6.75), Inches(1.4), Inches(6.3))
    _rect(slide, Inches(0.55), Inches(5.0), Inches(3.85), Inches(1.65), LIGHT)
    _text(slide, "Backlog", Inches(0.72), Inches(5.1), Inches(3.5), Inches(0.3), size=11, bold=True, color=NAVY)
    _text(
        slide,
        f"{kpis['backlog_count']} open orders\n{kpis['backlog_labor_hours']:,.0f} labour hours\noldest {kpis['backlog_max_age_days']} days\n{kpis['backlog_p1_over_target']} P1 past target",
        Inches(0.72),
        Inches(5.4),
        Inches(3.5),
        Inches(1.2),
        size=10,
        color=DARK,
    )
    _rect(slide, Inches(4.65), Inches(5.0), Inches(3.95), Inches(1.65), LIGHT)
    _text(slide, "Preventive maintenance", Inches(4.82), Inches(5.1), Inches(3.6), Inches(0.3), size=11, bold=True, color=NAVY)
    _text(
        slide,
        f"{kpis['pm_compliance']:.0%} on time vs 90% target\n{kpis['pm_missed']} occurrences missed\n{kpis['schedule_compliance']:.1%} schedule adherence",
        Inches(4.82),
        Inches(5.4),
        Inches(3.6),
        Inches(1.2),
        size=10,
        color=DARK,
    )
    _rect(slide, Inches(8.85), Inches(5.0), Inches(3.95), Inches(1.65), LIGHT)
    _text(slide, "Response", Inches(9.02), Inches(5.1), Inches(3.6), Inches(0.3), size=11, bold=True, color=NAVY)
    _text(
        slide,
        f"{kpis['mean_response_days']:.1f} days mean response\n{kpis['backlog_p1_over_target']} P1 orders over 24 h target",
        Inches(9.02),
        Inches(5.4),
        Inches(3.6),
        Inches(1.2),
        size=10,
        color=DARK,
    )


def _task_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _header(slide, "Task selection and scope coverage", "Observed failure modes mapped to the controlled preventive scope", bundle, index)
    _picture(slide, bundle.charts.get("task_coverage"), Inches(0.45), Inches(1.5), Inches(5.4))
    selection = bundle.analytics.task_selection
    focus = selection[selection["coverage_status"].isin(["GAP", "UNDER-COVERED"])].head(7) if not selection.empty else selection
    rows = [(row.asset_type, row.failure_code, row.failures, f"{row.failure_share:.0%}", row.coverage_status) for row in focus.itertuples()]
    _table(slide, ["Asset class", "Mode", "Events", "Share", "Status"], rows, Inches(6.15), Inches(1.5), Inches(6.7), [1.5, 0.8, 0.7, 0.6, 1.2], row_height=0.4, font_size=10)
    _text(
        slide,
        f"{bundle.analytics.coverage_summary.get('GAP', 0)} failure modes uncovered · "
        f"{bundle.analytics.coverage_summary.get('UNDER-COVERED', 0)} under-covered · "
        f"{bundle.analytics.coverage_summary.get('COVERED', 0)} covered",
        Inches(6.15),
        Inches(4.95),
        Inches(6.7),
        Inches(0.35),
        size=11,
        bold=True,
        color=NAVY,
    )
    gaps = selection[selection["coverage_status"] == "GAP"].head(3) if not selection.empty else selection
    _bullets(slide, [f"{row.asset_type}: {row.recommended_action}" for row in gaps.itertuples()], Inches(6.15), Inches(5.35), Inches(6.7), Inches(1.4), size=9.5, spacing=4)


def _recommendations_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _header(slide, "Recommendations", "Ten actions with named owners; critical items first", bundle, index)
    from .word import build_recommendations

    recommendations = build_recommendations(bundle)
    rows = [(position + 1, priority, _truncate(action, 84), owner) for position, (priority, action, owner, _) in enumerate(recommendations)]
    _table(slide, ["#", "Priority", "Action", "Owner"], rows, Inches(0.5), Inches(1.4), Inches(12.35), [0.4, 0.9, 8.0, 2.1], row_height=0.44, font_size=9, severity_column=1)


def _closing_slide(prs: Presentation, bundle: ReportBundle, index: int) -> None:
    slide = _blank(prs)
    _rect(slide, 0, 0, SLIDE_WIDTH, SLIDE_HEIGHT, NAVY)
    _text(slide, "Questions and next steps", Inches(0.9), Inches(2.2), Inches(11), Inches(0.8), size=36, bold=True, color=WHITE)
    _bullets(
        slide,
        [
            "Review and sign off the critical findings this week",
            "Assign owners from the remediation log and set target dates",
            "Re-run MaintTrack after remediation to measure improvement",
            "Extend the rule set to spares, calibration and inspection records",
        ],
        Inches(0.95),
        Inches(3.3),
        Inches(10.5),
        Inches(2.4),
        size=15,
        color=RGBColor.from_string("DCE6F2"),
        spacing=10,
    )
    _text(
        slide,
        f"{bundle.cfg.author}  ·  {bundle.cfg.company}  ·  {bundle.generated_at:%d %B %Y}",
        Inches(0.95),
        Inches(6.4),
        Inches(10),
        Inches(0.4),
        size=11,
        color=RGBColor.from_string("9FB3CC"),
    )


def _truncate(text: Any, length: int) -> str:
    value = str(text).replace("\n", " ").strip()
    return value if len(value) <= length else value[: length - 1] + "…"


def write_powerpoint(bundle: ReportBundle, path: Path) -> Path:
    prs = Presentation()
    prs.slide_width = SLIDE_WIDTH
    prs.slide_height = SLIDE_HEIGHT

    _title_slide(prs, bundle)
    _executive_slide(prs, bundle, 2)
    _approach_slide(prs, bundle, 3)
    _quality_slide(prs, bundle, 4)
    _findings_slide(prs, bundle, 5)
    _reconciliation_slide(prs, bundle, 6)
    _reliability_slide(prs, bundle, 7)
    _bottleneck_slide(prs, bundle, 8)
    _task_slide(prs, bundle, 9)
    _recommendations_slide(prs, bundle, 10)
    _closing_slide(prs, bundle, 11)

    prs.core_properties.title = "MaintTrack – Maintenance Data Verification"
    prs.core_properties.author = bundle.cfg.author
    prs.core_properties.subject = "Reliability data quality and reconciliation read-out"
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(path)
    LOGGER.info("Wrote PowerPoint deck: %s", path)
    return path
