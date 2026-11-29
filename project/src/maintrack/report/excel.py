"""Excel workbook: the analyst-facing deliverable."""

from __future__ import annotations

import datetime as dt
import json
import math
import struct
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import ColorScaleRule, DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..standardize.schema import TABLE_SPECS
from ..utils import get_logger
from .bundle import ReportBundle
from .theme import GRADE_COLORS, PALETTE, SEVERITY_COLORS, column_label

LOGGER = get_logger("excel")

NAVY = PALETTE.navy
BLUE = PALETTE.blue
GREY = PALETTE.grey
LIGHT = PALETTE.light
WHITE = "FFFFFF"

THIN = Side(style="thin", color="D0D7E0")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", fgColor=NAVY)
BAND_FILL = PatternFill("solid", fgColor=LIGHT)


def _clean(value: Any) -> Any:
    if value is None or value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, default=str)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, dt.datetime):
        return value
    if isinstance(value, dt.date):
        return dt.datetime.combine(value, dt.time())
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        header = handle.read(24)
    return struct.unpack(">II", header[16:24])


def _ox(value: str) -> str:
    """openpyxl wants RRGGBB without a leading hash."""
    return value.lstrip("#")


def _title(ws, row: int, text: str, subtitle: str = "", span: int = 8) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = Font(bold=True, size=14, color=NAVY)
    cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[row].height = 22
    row += 1
    if subtitle:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
        cell = ws.cell(row=row, column=1, value=subtitle)
        cell.font = Font(italic=True, size=9, color=GREY)
        row += 1
    return row


def _section(ws, row: int, text: str, span: int = 8) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = Font(bold=True, size=11, color=WHITE)
    cell.fill = PatternFill("solid", fgColor=BLUE)
    cell.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[row].height = 18
    return row + 1


def _write_table(
    ws,
    frame: pd.DataFrame,
    row: int,
    title: str = "",
    subtitle: str = "",
    severity_column: str | None = None,
    formats: dict[str, str] | None = None,
    widths: dict[str, float] | None = None,
    wrap_columns: Iterable[str] = (),
    max_rows: int | None = None,
    span: int = 8,
) -> int:
    if title:
        row = _title(ws, row, title, subtitle, span=span)
    if frame is None or frame.empty:
        cell = ws.cell(row=row, column=1, value="No records")
        cell.font = Font(italic=True, color=GREY)
        return row + 2

    display = frame.head(max_rows) if max_rows else frame
    formats = formats or {}
    widths = widths or {}
    wrap = set(wrap_columns)

    for column_index, column in enumerate(display.columns, start=1):
        header = ws.cell(row=row, column=column_index, value=column_label(column))
        header.font = Font(bold=True, size=9, color=WHITE)
        header.fill = HEADER_FILL
        header.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        header.border = BORDER
    header_row = row
    ws.row_dimensions[header_row].height = 28
    row += 1

    for record in display.itertuples(index=False):
        for column_index, column in enumerate(display.columns, start=1):
            cell = ws.cell(row=row, column=column_index, value=_clean(getattr(record, column)))
            cell.font = Font(size=9)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=column in wrap)
            if column in formats:
                cell.number_format = formats[column]
            if severity_column and column == severity_column:
                value = str(getattr(record, column, "")).upper()
                if value in SEVERITY_COLORS:
                    cell.fill = PatternFill("solid", fgColor=_ox(SEVERITY_COLORS[value]))
                    cell.font = Font(size=9, bold=True, color=WHITE)
                    cell.alignment = Alignment(horizontal="center", vertical="top")
        row += 1

    last_row = row - 1
    last_column = get_column_letter(len(display.columns))
    if ws.auto_filter.ref is None:
        ws.auto_filter.ref = f"A{header_row}:{last_column}{last_row}"
    if ws.freeze_panes is None:
        ws.freeze_panes = f"A{header_row + 1}"

    for column_index, column in enumerate(display.columns, start=1):
        if column in widths:
            width = widths[column]
        else:
            sample = display[column].astype(str).head(200)
            max_length = sample.str.len().max()
            max_length = 10 if pd.isna(max_length) else int(max_length)
            width = max(10, min(46, max(len(str(column)) + 2, max_length + 2)))
        ws.column_dimensions[get_column_letter(column_index)].width = width
    return row + 1


def _sheet(book: Workbook, name: str, tab_color: str = NAVY):
    ws = book.create_sheet(title=name[:31])
    ws.sheet_properties.tabColor = tab_color
    ws.sheet_view.showGridLines = False
    return ws


def _cover(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Cover", NAVY)
    for column, width in {"A": 2, "B": 24, "C": 20, "D": 2, "E": 24, "F": 20, "G": 2, "H": 12}.items():
        ws.column_dimensions[column].width = width

    ws.merge_cells("A1:H1")
    cell = ws["A1"]
    cell.value = "MAINTTRACK"
    cell.font = Font(bold=True, size=30, color=WHITE)
    cell.fill = PatternFill("solid", fgColor=NAVY)
    cell.alignment = Alignment(vertical="center", indent=2)
    ws.row_dimensions[1].height = 50

    ws.merge_cells("A2:H2")
    cell = ws["A2"]
    cell.value = "Multi-Source Maintenance Data Verification & Technical Documentation"
    cell.font = Font(size=14, color=NAVY, bold=True)
    cell.fill = PatternFill("solid", fgColor=LIGHT)
    cell.alignment = Alignment(vertical="center", indent=2)
    ws.row_dimensions[2].height = 26

    details = [
        ("Prepared for", bundle.cfg.company),
        ("Prepared by", bundle.cfg.author),
        ("Report date", bundle.generated_at.strftime("%d %B %Y")),
        ("Data window", f"{bundle.standardized.window_start:%d %b %Y} to {bundle.standardized.window_end:%d %b %Y}"),
        ("Sites in scope", ", ".join(sorted(bundle.standardized.golden["site"].dropna().unique()))),
        ("Classification", "Internal - Reliability Engineering"),
        ("Workbook version", "1.0"),
    ]
    row = 4
    for label, value in details:
        ws.cell(row=row, column=2, value=label).font = Font(bold=True, size=10, color=NAVY)
        ws.merge_cells(start_row=row, start_column=3, end_row=row, end_column=6)
        ws.cell(row=row, column=3, value=value).font = Font(size=10)
        row += 1

    row += 1
    row = _section(ws, row, "Headline metrics", span=8)
    metrics = bundle.summary_metrics()
    for index, metric in enumerate(metrics):
        column = 2 if index % 2 == 0 else 5
        tile_row = row + index // 2
        ws.merge_cells(start_row=tile_row, start_column=column, end_row=tile_row, end_column=column + 1)
        cell = ws.cell(row=tile_row, column=column, value=metric["label"].upper())
        cell.font = Font(size=8, bold=True, color=GREY)
        cell.fill = PatternFill("solid", fgColor=LIGHT)
        cell.alignment = Alignment(indent=1, vertical="center")
        ws.row_dimensions[tile_row].height = 14

        value_row = tile_row + 1
        ws.merge_cells(start_row=value_row, start_column=column, end_row=value_row, end_column=column + 1)
        value_cell = ws.cell(row=value_row, column=column, value=metric["value"])
        value_cell.font = Font(size=18, bold=True, color=NAVY)
        value_cell.fill = PatternFill("solid", fgColor=LIGHT)
        value_cell.alignment = Alignment(indent=1, vertical="center")
        ws.row_dimensions[value_row].height = 24

        note_row = value_row + 1
        ws.merge_cells(start_row=note_row, start_column=column, end_row=note_row, end_column=column + 1)
        note_cell = ws.cell(row=note_row, column=column, value=metric["note"])
        note_cell.font = Font(size=8, color=GREY)
        note_cell.fill = PatternFill("solid", fgColor=LIGHT)
        note_cell.alignment = Alignment(indent=1, vertical="center", wrap_text=True)
        ws.row_dimensions[note_row].height = 14

    row = row + (len(metrics) + 1) // 2 * 3 + 1
    row = _section(ws, row, "Workbook contents", span=8)
    contents = [
        ("Executive Summary", "Headline metrics, insights and quality/reconciliation scorecards"),
        ("Data Quality", "Dataset scores across completeness, validity, uniqueness, consistency and integrity"),
        ("Findings Register", "Every validation and reconciliation finding with evidence and recommended fix"),
        ("Findings by Rule", "Rule-level counts, severity and affected datasets"),
        ("Asset Master", "Golden asset record after entity resolution across register and CMMS"),
        ("Work Orders (Validated)", "Standardised CMMS work orders with quarantine status"),
        ("Work Orders (Quarantined)", "Records excluded from KPI calculation and the reason why"),
        ("Reconciliation", "Cross-source check summary and record-level discrepancies"),
        ("Reliability KPIs", "Per-asset MTBF, MTTR, availability, cost and open work"),
        ("Failure Pareto", "Failure-mode ranking and highest-cost assets"),
        ("Backlog Ageing", "Open work by age bucket and priority, plus oldest items"),
        ("PM Compliance", "On-time preventive maintenance by month and by crew"),
        ("Task Selection", "Failure modes mapped to preventive scope coverage"),
        ("Remediation Log", "Prioritised action list with owners"),
        ("SQL Evidence", "Index and results of the SQL reconciliation and analytics queries"),
        ("Charts", "Charts used in the Word and PowerPoint deliverables"),
        ("Data Dictionary", "Canonical fields, controlled vocabularies and validation thresholds"),
    ]
    for name, description in contents:
        ws.cell(row=row, column=2, value=name).font = Font(bold=True, size=9, color=NAVY)
        ws.merge_cells(start_row=row, start_column=3, end_row=row, end_column=7)
        ws.cell(row=row, column=3, value=description).font = Font(size=9, color=PALETTE.dark)
        row += 1

    ws.merge_cells(start_row=row + 2, start_column=2, end_row=row + 2, end_column=7)
    note = ws.cell(
        row=row + 2,
        column=2,
        value="Generated by MaintTrack. All source files are synthetic but structurally faithful to plant "
        "registers, CMMS exports, legacy systems and controlled O&M scope documents.",
    )
    note.font = Font(italic=True, size=8, color=GREY)
    note.alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[row + 2].height = 26


def _executive(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Executive Summary", BLUE)
    for column, width in {"A": 3, "B": 34, "C": 16, "D": 14, "E": 14, "F": 14, "G": 16}.items():
        ws.column_dimensions[column].width = width

    row = _title(ws, 1, "Executive summary", "What the data says, what is wrong with it, and what to do next")
    row = _section(ws, row, "Headline metrics")
    metrics = pd.DataFrame(bundle.summary_metrics())[["label", "value", "note"]]
    row = _write_table(ws, metrics, row, formats={}, widths={"label": 30, "value": 16, "note": 62}, wrap_columns=("note",))

    row = _section(ws, row, "Key insights")
    for insight in bundle.insights():
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=7)
        cell = ws.cell(row=row, column=2, value=f"•  {insight}")
        cell.font = Font(size=9)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = 26
        row += 1

    row += 1
    row = _section(ws, row, "Data quality by dataset")
    scores = pd.DataFrame([score.to_dict() for score in bundle.validation.scores])
    scores = scores[["dataset", "row_count", "completeness", "validity", "uniqueness", "consistency", "integrity", "overall", "grade", "records_affected", "affected_rate"]]
    start = row
    row = _write_table(
        ws, scores, row, formats={"overall": "0.00", "affected_rate": "0.0%"},
        widths={"dataset": 26, "grade": 8, "records_affected": 16, "affected_rate": 14},
    )
    if len(scores):
        for offset in range(len(scores)):
            value = str(scores.iloc[offset]["grade"])
            ws.cell(row=start + 1 + offset, column=list(scores.columns).index("grade") + 1).fill = PatternFill(
                "solid", fgColor=_ox(GRADE_COLORS.get(value, GREY))
            )
            ws.cell(row=start + 1 + offset, column=list(scores.columns).index("grade") + 1).font = Font(bold=True, color=WHITE)
        ws.conditional_formatting.add(
            f"{get_column_letter(list(scores.columns).index('overall') + 1)}{start + 1}:"
            f"{get_column_letter(list(scores.columns).index('overall') + 1)}{start + len(scores)}",
            ColorScaleRule(start_type="num", start_value=90, start_color="F8CBAD", end_type="num", end_value=100, end_color="C6E0B4"),
        )

    row += 1
    row = _section(ws, row, "Reconciliation outcomes")
    checks = bundle.reconciliation.summary_frame()
    if not checks.empty:
        checks = checks[["check_id", "name", "left_source", "right_source", "left_count", "right_count", "matched", "left_only", "right_only", "conflicts", "match_rate", "basis"]]
    row = _write_table(ws, checks, row, formats={"match_rate": "0.0%"}, widths={"name": 34, "description": 40, "basis": 34})

    row += 1
    row = _section(ws, row, "Detection benchmark (injected defects)")
    benchmark = pd.DataFrame(
        [
            {"metric": "Injected defects", "value": bundle.detection.true_positives + bundle.detection.false_negatives},
            {"metric": "True positives", "value": bundle.detection.true_positives},
            {"metric": "False negatives", "value": bundle.detection.false_negatives},
            {"metric": "False positives", "value": bundle.detection.false_positives},
            {"metric": "Precision", "value": bundle.detection.precision},
            {"metric": "Recall", "value": bundle.detection.recall},
            {"metric": "F1", "value": bundle.detection.f1},
        ]
    )
    row = _write_table(ws, benchmark, row, formats={"value": "0.000"}, widths={"metric": 26, "value": 14})


def _quality(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Data Quality", PALETTE.teal)
    for column, width in {"A": 3, "B": 26, "C": 12, "D": 14, "E": 12, "F": 14, "G": 14, "H": 12, "I": 10, "J": 16, "K": 14}.items():
        ws.column_dimensions[column].width = width
    row = _title(ws, 1, "Data quality scorecard", "Scores are weighted by dataset size; grades A-F follow the 98/95/90/80 thresholds")
    scores = pd.DataFrame([score.to_dict() for score in bundle.validation.scores])
    if not scores.empty:
        scores = scores[["dataset", "row_count", "completeness", "validity", "uniqueness", "consistency", "integrity", "overall", "grade", "records_affected", "affected_rate", "findings_by_severity"]]
        scores["findings_by_severity"] = scores["findings_by_severity"].map(lambda value: json.dumps(value) if isinstance(value, dict) else value)
    row = _write_table(
        ws, scores, row,
        formats={"completeness": "0.0%", "validity": "0.0%", "uniqueness": "0.0%", "consistency": "0.0%", "integrity": "0.0%", "overall": "0.00", "affected_rate": "0.0%"},
        widths={"dataset": 26, "grade": 8, "records_affected": 16, "findings_by_severity": 40},
    )
    row += 1
    row = _section(ws, row, "Findings by severity")
    severity = bundle.severity_counts()
    severity_frame = pd.DataFrame([{"severity": key, "count": value} for key, value in severity.items()])
    row = _write_table(ws, severity_frame, row, severity_column="severity", widths={"severity": 16, "count": 10})
    row = _section(ws, row, "Findings by rule")
    frame = bundle.findings_frame()
    if not frame.empty:
        by_rule = (
            frame.groupby(["rule_id", "category", "severity"], as_index=False)
            .agg(findings=("finding_id", "count"), datasets=("dataset", lambda values: ", ".join(sorted(set(values)))))
            .sort_values(["severity", "findings"], ascending=[True, False])
        )
        by_rule["severity"] = pd.Categorical(by_rule["severity"], categories=["CRITICAL", "HIGH", "MEDIUM", "LOW"], ordered=True)
        by_rule = by_rule.sort_values(["severity", "findings"], ascending=[True, False]).astype({"severity": str})
    else:
        by_rule = frame
    row = _write_table(ws, by_rule, row, severity_column="severity", widths={"rule_id": 12, "category": 16, "datasets": 46})


def _findings(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Findings Register", PALETTE.red)
    widths = {"finding_id": 12, "severity": 11, "category": 14, "dataset": 22, "rule_id": 10, "record_key": 16, "field": 18, "message": 62, "observed": 22, "expected": 22, "suggested_fix": 52}
    row = _title(ws, 1, "Findings register", f"{len(bundle.findings)} findings from validation and cross-source reconciliation, sorted by severity")
    frame = bundle.findings_frame()
    if not frame.empty:
        frame = frame[["finding_id", "severity", "category", "dataset", "rule_id", "record_key", "field", "message", "observed", "expected", "suggested_fix", "source_system"]]
    _write_table(ws, frame, row, severity_column="severity", widths=widths, wrap_columns=("message", "observed", "expected", "suggested_fix"))


def _reconciliation(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Reconciliation", PALETTE.amber)
    row = _title(ws, 1, "Cross-source reconciliation", "Register vs CMMS, legacy vs CMMS, and PM plan vs controlled scope documents")
    checks = bundle.reconciliation.summary_frame()
    if not checks.empty:
        checks = checks[["check_id", "name", "left_source", "right_source", "left_count", "right_count", "matched", "left_only", "right_only", "conflicts", "match_rate", "basis"]]
    row = _write_table(ws, checks, row, formats={"match_rate": "0.0%"}, widths={"name": 36, "left_source": 22, "right_source": 22, "description": 44, "basis": 36}, wrap_columns=("description",))
    row += 1
    detail = bundle.reconciliation.frame()
    row = _section(ws, row, "Record-level discrepancies")
    _write_table(
        ws, detail, row, severity_column="severity",
        widths={"check_id": 10, "check_name": 30, "record_key": 16, "field": 18, "issue": 20, "left_value": 26, "right_value": 26},
        wrap_columns=("issue", "left_value", "right_value"),
    )


def _tables(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Asset Master", PALETTE.blue)
    golden = bundle.standardized.golden.copy()
    columns = ["asset_id", "asset_name", "asset_type", "site", "site_code", "area", "manufacturer", "model",
               "install_date", "criticality", "status", "parent_asset_id", "in_register", "in_cmms",
               "match_confidence", "record_status"]
    golden = golden[[column for column in columns if column in golden.columns]]
    row = _title(ws, 1, "Golden asset master", f"{len(golden)} resolved assets after register/CMMS entity resolution")
    _write_table(ws, golden, row, formats={"match_confidence": "0.00"}, widths={"asset_name": 30, "asset_id": 12, "site": 14})

    ws = _sheet(book, "Work Orders (Validated)", PALETTE.teal)
    work_orders = bundle.standardized.work_orders_cmms.copy()
    keep = ["wo_id", "asset_id", "wo_type", "priority", "status", "failure_code", "created_date",
            "scheduled_date", "started_date", "completed_date", "labor_hours", "downtime_hours", "cost",
            "technician", "record_status"]
    work_orders = work_orders[[column for column in keep if column in work_orders.columns]]
    work_orders = work_orders.sort_values("created_date", ascending=False)
    row = _title(ws, 1, "Validated work orders", "Standardised CMMS work orders; QUARANTINED records are excluded from KPI calculation")
    _write_table(ws, work_orders, row, formats={"labor_hours": "0.00", "downtime_hours": "0.0", "cost": "#,##0.00"},
                 widths={"wo_id": 12, "asset_id": 12, "failure_code": 12, "technician": 16})

    ws = _sheet(book, "Work Orders (Quarantined)", PALETTE.crimson)
    quarantined = bundle.standardized.work_orders_cmms
    quarantined = quarantined[quarantined["record_status"] == "QUARANTINED"].copy()
    frame = bundle.findings_frame()
    if not quarantined.empty and not frame.empty:
        reasons = (
            frame[frame["dataset"] == "cmms_work_orders"]
            .groupby("record_key")
            .agg(rule_ids=("rule_id", lambda values: ", ".join(sorted(set(values)))), reasons=("message", lambda values: " | ".join(sorted(set(values)))))
        )
        quarantined = quarantined.merge(reasons, left_on="wo_id", right_index=True, how="left")
    keep = ["wo_id", "asset_id", "wo_type", "status", "completed_date", "cost", "downtime_hours", "rule_ids", "reasons"]
    quarantined = quarantined[[column for column in keep if column in quarantined.columns]]
    row = _title(ws, 1, "Quarantined work orders", f"{len(quarantined)} records excluded from analytics to protect KPI integrity")
    _write_table(ws, quarantined, row, formats={"cost": "#,##0.00", "downtime_hours": "0.0"},
                 widths={"reasons": 80, "rule_ids": 22}, wrap_columns=("reasons",))

    ws = _sheet(book, "Reliability KPIs", PALETTE.navy)
    by_asset = bundle.analytics.reliability_by_asset.copy()
    keep = ["asset_id", "asset_name", "asset_type", "site", "criticality", "failures", "downtime_hours",
            "failure_cost", "work_orders", "total_cost", "open_work_orders", "mtbf_hours", "mttr_hours", "availability"]
    by_asset = by_asset[[column for column in keep if column in by_asset.columns]].head(80)
    row = _title(ws, 1, "Reliability KPIs by asset", "MTBF and MTTR are computed on validated work orders over the observation window")
    _write_table(ws, by_asset, row, formats={"mtbf_hours": "#,##0", "mttr_hours": "0.0", "availability": "0.00%", "total_cost": "#,##0", "failure_cost": "#,##0", "downtime_hours": "0.0"},
                 widths={"asset_name": 30, "asset_id": 12})

    ws = _sheet(book, "Failure Pareto", PALETTE.amber)
    row = _title(ws, 1, "Failure Pareto and cost drivers", "Concentration of corrective events, downtime and spend")
    pareto = bundle.analytics.failure_pareto.copy()
    row = _write_table(ws, pareto, row, formats={"share": "0.0%", "cumulative_share": "0.0%", "downtime_share": "0.0%", "cumulative_downtime_share": "0.0%", "cost": "#,##0", "downtime_hours": "0.0"},
                       widths={"failure_code": 12, "description": 46})
    if not pareto.empty:
        column = list(pareto.columns).index("failures") + 1
        ws.conditional_formatting.add(
            f"{get_column_letter(column)}2:{get_column_letter(column)}{len(pareto) + 1}",
            DataBarRule(start_type="num", start_value=0, end_type="max", color="2E86AB"),
        )
    row += 1
    row = _section(ws, row, "Highest-cost assets")
    _write_table(ws, bundle.analytics.cost_by_asset, row, formats={"total_cost": "#,##0", "downtime_hours": "0.0"}, widths={"asset_name": 30})

    ws = _sheet(book, "Backlog Ageing", PALETTE.red)
    row = _title(ws, 1, "Backlog ageing", "Open work orders bucketed by age and priority")
    row = _write_table(ws, bundle.analytics.backlog_pivot, row)
    row += 1
    row = _section(ws, row, "Oldest open work orders")
    _write_table(ws, bundle.analytics.oldest_open, row, formats={"labor_hours": "0.00"}, widths={"asset_id": 12})

    ws = _sheet(book, "PM Compliance", PALETTE.teal)
    row = _title(ws, 1, "Preventive maintenance compliance", "On-time completion against a 7-day grace period")
    row = _write_table(ws, bundle.analytics.pm_compliance_by_month, row, formats={"compliance_rate": "0.0%"})
    row += 1
    row = _section(ws, row, "Compliance by crew")
    _write_table(ws, bundle.analytics.pm_compliance_by_crew, row, formats={"compliance_rate": "0.0%"}, widths={"crew": 26})

    ws = _sheet(book, "Task Selection", PALETTE.amber)
    row = _title(ws, 1, "Task selection summary", "Observed failure modes mapped to controlled preventive scope")
    row = _write_table(ws, bundle.analytics.task_selection, row,
                       formats={"failure_share": "0.0%", "downtime_share": "0.0%", "downtime_hours": "0.0"},
                       widths={"failure_description": 44, "covering_tasks": 22, "recommended_action": 60},
                       wrap_columns=("recommended_action",))
    row += 1
    row = _section(ws, row, "Task effectiveness")
    _write_table(ws, bundle.analytics.task_effectiveness, row,
                 formats={"on_time_rate": "0.0%", "estimated_hours": "0.0"},
                 widths={"task_name": 44})

    ws = _sheet(book, "Remediation Log", PALETTE.crimson)
    row = _title(ws, 1, "Remediation log", "Prioritised actions with accountable owners")
    _write_table(ws, bundle.remediation_frame(), row, severity_column="priority",
                 widths={"issue": 60, "recommended_action": 54, "record_key": 16, "owner": 26},
                 wrap_columns=("issue", "recommended_action"))


def _sql_sheet(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "SQL Evidence", PALETTE.navy)
    row = _title(ws, 1, "SQL evidence pack", "Named queries executed against the standardised data in an in-memory SQLite database")
    row = _write_table(ws, bundle.sql.summary(), row, widths={"query": 30, "description": 66, "source_file": 26})
    row += 1
    row = _section(ws, row, "Query results - reconciliation")
    selected = ["asset_missing_in_cmms", "asset_missing_in_register", "asset_attribute_conflicts",
                "duplicate_asset_records", "orphan_work_orders", "duplicate_work_order_ids",
                "legacy_work_orders_not_migrated", "work_order_attribute_conflicts",
                "pm_tasks_not_in_library", "pm_frequency_conflicts", "scope_coverage_gaps"]
    frames = []
    for name in selected:
        frame = bundle.sql.get(name)
        if not frame.empty:
            frame = frame.copy()
            frame.insert(0, "query", name)
            frames.append(frame)
    if frames:
        combined = pd.concat(frames, ignore_index=True)
        _write_table(ws, combined, row, widths={"query": 30, "description": 40, "message": 50}, wrap_columns=("register_value", "cmms_value", "legacy_value"))


def _charts_sheet(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Charts", PALETTE.blue)
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 3
    row = _title(ws, 1, "Report charts", "PNG renderings reused in the Word report and PowerPoint deck", span=12)
    order = [
        ("quality_scorecard", "Data quality scorecard"),
        ("findings_by_severity", "Findings by severity"),
        ("reconciliation", "Cross-source reconciliation"),
        ("failure_pareto", "Failure Pareto"),
        ("bad_actors", "Bad actors"),
        ("failure_heatmap", "Failure heatmap"),
        ("backlog_aging", "Backlog ageing"),
        ("throughput", "Throughput and backlog trend"),
        ("pm_compliance", "PM compliance"),
        ("task_coverage", "Task coverage"),
    ]
    for name, caption in order:
        path = bundle.charts.get(name)
        if not path or not path.exists():
            continue
        cell = ws.cell(row=row, column=2, value=caption)
        cell.font = Font(bold=True, size=10, color=NAVY)
        row += 1
        image = XLImage(str(path))
        original_width, original_height = _png_size(path)
        width = 680
        image.width = width
        image.height = int(original_height * width / original_width)
        ws.add_image(image, f"B{row}")
        row += int(image.height / 18) + 2


def _dictionary_sheet(book: Workbook, bundle: ReportBundle) -> None:
    ws = _sheet(book, "Data Dictionary", PALETTE.grey)
    for column, width in {"A": 3, "B": 26, "C": 20, "D": 22, "E": 12, "F": 14, "G": 26}.items():
        ws.column_dimensions[column].width = width
    row = _title(ws, 1, "Data dictionary", "Canonical fields, controlled vocabularies and validation thresholds", span=7)

    rows = []
    for dataset, spec in TABLE_SPECS.items():
        for field_name in spec.fields:
            if field_name in spec.dates:
                dtype = "date"
            elif spec.number_kind(field_name):
                dtype = "number"
            elif spec.enum_vocabulary(field_name):
                dtype = "enum"
            elif field_name in spec.tags:
                dtype = "tag"
            else:
                dtype = "text"
            rows.append(
                {
                    "dataset": dataset,
                    "source_system": spec.source_system,
                    "field": field_name,
                    "dtype": dtype,
                    "required": "yes" if field_name in spec.required else "",
                    "key": "PK" if field_name == spec.key else "",
                    "vocabulary": spec.enum_vocabulary(field_name) or "",
                }
            )
    row = _write_table(ws, pd.DataFrame(rows), row, widths={"dataset": 26, "field": 18, "vocabulary": 22})

    row += 1
    row = _section(ws, row, "Controlled vocabularies", span=7)
    vocab_rows = [
        {"vocabulary": name, "canonical_values": ", ".join(sorted(set(values.values())))}
        for name, values in bundle.cfg.vocabularies.items()
    ]
    row = _write_table(ws, pd.DataFrame(vocab_rows), row, widths={"vocabulary": 20, "canonical_values": 90}, wrap_columns=("canonical_values",))

    row += 1
    row = _section(ws, row, "Validation thresholds", span=7)
    descriptions = {
        "max_labor_hours": "Upper plausibility bound for labour hours on a single work order",
        "max_downtime_hours": "Upper plausibility bound for downtime hours",
        "max_cost": "Absolute cost ceiling before a record is treated as invalid",
        "min_install_year": "Earliest credible asset installation year",
        "stale_days": "Age after which an asset record is considered stale",
        "outlier_iqr_factor": "IQR multiplier for statistical outlier detection",
        "cost_outlier_floor": "Minimum cost before IQR outlier screening applies",
        "downtime_outlier_hours": "Minimum downtime before outlier screening applies",
        "future_tolerance_days": "Allowed forward tolerance for completion dates",
        "pm_grace_days": "Grace period before a PM is considered late",
        "repeat_failure_window_days": "Window used to classify a failure as a repeat",
        "fuzzy_match_cutoff": "Minimum similarity for fuzzy header mapping",
        "backlog_buckets": "Age bucket boundaries in days",
        "p1_response_hours": "P1 response target",
        "p2_response_hours": "P2 response target",
    }
    threshold_rows = [
        {"threshold": key, "value": json.dumps(value) if isinstance(value, list) else value, "description": descriptions.get(key, "")}
        for key, value in bundle.cfg.thresholds.items()
    ]
    row = _write_table(ws, pd.DataFrame(threshold_rows), row, widths={"threshold": 26, "value": 14, "description": 72}, wrap_columns=("description",))

    row += 1
    row = _section(ws, row, "Failure codes", span=7)
    code_rows = [{"code": code, "description": description} for code, description in bundle.cfg.failure_codes.items()]
    _write_table(ws, pd.DataFrame(code_rows), row, widths={"code": 14, "description": 80})


def write_excel(bundle: ReportBundle, path: Path) -> Path:
    book = Workbook()
    book.remove(book.active)
    _cover(book, bundle)
    _executive(book, bundle)
    _quality(book, bundle)
    _findings(book, bundle)
    _reconciliation(book, bundle)
    _tables(book, bundle)
    _sql_sheet(book, bundle)
    _charts_sheet(book, bundle)
    _dictionary_sheet(book, bundle)

    book.properties.title = "MaintTrack - Maintenance Data Verification Report"
    book.properties.creator = bundle.cfg.author
    book.properties.company = bundle.cfg.company
    # Pin both timestamps to the run timestamp so re-running with the same data yields
    # an identical workbook apart from that single field.
    book.properties.created = bundle.generated_at
    book.properties.modified = bundle.generated_at
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    LOGGER.info("Wrote Excel workbook: %s", path)
    return path
