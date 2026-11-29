"""Materialize a :class:`SyntheticDataset` into the four raw source systems."""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..config import PipelineConfig
from ..utils import ensure_dir, get_logger, write_json
from .synth import SITES, SyntheticDataset

LOGGER = get_logger("writers")

REGISTER_COLUMNS = {
    "asset_id": "Asset Tag",
    "asset_name": "Asset Description",
    "asset_type": "Equipment Class",
    "site": "Site",
    "area": "System",
    "manufacturer": "Manufacturer",
    "model": "Model",
    "install_date": "Install Date",
    "criticality": "Criticality",
    "status": "Operational Status",
    "parent_asset_id": "Parent Asset",
    "last_updated": "Last Updated",
}

STATUS_LABELS = {
    "IN_SERVICE": "In Service",
    "STANDBY": "Standby",
    "UNDER_REPAIR": "Under Repair",
    "DECOMMISSIONED": "Decommissioned",
}

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
THIN = Side(style="thin", color="D9D9D9")


def _style_sheet(ws, freeze: str = "A2") -> None:
    ws.freeze_panes = freeze
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for column_cells in ws.columns:
        width = max(len(str(c.value)) if c.value is not None else 0 for c in column_cells)
        ws.column_dimensions[get_column_letter(column_cells[0].column)].width = min(max(11, width + 3), 42)
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=ws.max_column):
        for cell in row:
            cell.border = Border(bottom=THIN)


def _register_frame(ds: SyntheticDataset) -> pd.DataFrame:
    df = ds.register.copy()
    frame = pd.DataFrame(
        {
            "Asset Tag": df["asset_id"],
            "Asset Description": df["asset_name"],
            "Equipment Class": df["asset_type"],
            "Site": df["site"],
            "System": df["area"],
            "Manufacturer": df["manufacturer"],
            "Model": df["model"],
            "Install Date": [d for d in df["install_date"]],
            "Criticality": df["criticality"],
            "Operational Status": df["status"].map(STATUS_LABELS),
            "Parent Asset": df["parent_asset_id"],
            "Last Updated": [d for d in df["last_updated"]],
        }
    )
    # A handful of dates arrive as text in mixed (unambiguous) formats, as in real registers.
    for pos, style in zip([5, 17, 31, 44, 62], ["%d-%b-%Y", "%Y/%m/%d", "%d.%m.%Y", "%d-%b-%Y", "%Y/%m/%d"]):
        if pos < len(frame):
            value = frame.at[pos, "Install Date"]
            if isinstance(value, (dt.date, dt.datetime, pd.Timestamp)):
                frame.at[pos, "Install Date"] = pd.Timestamp(value).strftime(style)
    return frame


def write_asset_register(ds: SyntheticDataset, path: Path) -> Path:
    ensure_dir(path.parent)
    frame = _register_frame(ds)
    sites = pd.DataFrame(SITES, columns=["Site", "Site Code", "Region", "Time Zone"])
    change_log = pd.DataFrame(
        [
            {"Date": dt.date(2024, 2, 12), "Author": "M. Bell", "Change": "Added 6 field-installed assets pending CMMS load"},
            {"Date": dt.date(2024, 9, 3), "Author": "P. Raman", "Change": "Corrected motor frame data for M-2xx series"},
            {"Date": dt.date(2025, 1, 27), "Author": "L. Fischer", "Change": "Criticality review - Q4 2024 reliability workshop"},
            {"Date": dt.date(2025, 6, 14), "Author": "D. Whitfield", "Change": "Bulk import from engineering contractor; duplicate rows possible"},
        ]
    )
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Assets", index=False)
        sites.to_excel(writer, sheet_name="Sites", index=False)
        change_log.to_excel(writer, sheet_name="Change Log", index=False)
        for name in ("Assets", "Sites", "Change Log"):
            _style_sheet(writer.sheets[name])
    LOGGER.info("Wrote asset register: %s (%d rows)", path.name, len(frame))
    return path


def _sqlite_safe(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for column in out.columns:
        out[column] = out[column].astype(object).where(pd.notna(out[column]), None)
    return out


def write_cmms_database(ds: SyntheticDataset, path: Path) -> Path:
    ensure_dir(path.parent)
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as conn:
        _sqlite_safe(ds.equipment).to_sql("equipment", conn, index=False, if_exists="replace")
        _sqlite_safe(ds.work_orders).to_sql("work_orders", conn, index=False, if_exists="replace")
        _sqlite_safe(ds.pm_plan).to_sql("pm_plan", conn, index=False, if_exists="replace")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_wo_tag ON work_orders(equip_tag)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pm_tag ON pm_plan(equip_tag)")
        conn.commit()
    LOGGER.info("Wrote CMMS database: %s", path.name)
    return path


def write_legacy_export(ds: SyntheticDataset, path: Path) -> Path:
    ensure_dir(path.parent)
    ds.legacy_wos.to_csv(path, sep=";", index=False, encoding="cp1252", lineterminator="\n")
    LOGGER.info("Wrote legacy export: %s (%d rows, cp1252, ';' delimited)", path.name, len(ds.legacy_wos))
    return path


def _add_table(document: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None) -> None:
    table = document.add_table(rows=1, cols=len(headers))
    table.style = "Light Grid Accent 1"
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = header
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.bold = True
                run.font.size = Pt(9)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            cells[i].text = str(value)
            for paragraph in cells[i].paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(9)
    if widths:
        for row in table.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = width


def write_scope_documents(ds: SyntheticDataset, directory: Path) -> list[Path]:
    ensure_dir(directory)
    written: list[Path] = []
    for doc in ds.scope_docs:
        document = Document()
        style = document.styles["Normal"]
        style.font.name = "Calibri"
        style.font.size = Pt(10)

        heading = document.add_heading(doc["title"], level=0)
        heading.alignment = WD_ALIGN_PARAGRAPH.LEFT

        control = document.add_table(rows=0, cols=2)
        control.style = "Light List Accent 1"
        for label, value in (
            ("Document No.", doc["document_no"]),
            ("Revision", f"Rev {doc['revision']}"),
            ("Effective Date", doc["effective_date"].strftime("%d %b %Y")),
            ("Asset Class", doc["asset_type"]),
            ("Document Owner", "Reliability Engineering"),
            ("Review Cycle", "24 months"),
        ):
            cells = control.add_row().cells
            cells[0].text = label
            cells[1].text = str(value)
            for run in cells[0].paragraphs[0].runs:
                run.bold = True

        document.add_heading("1. Purpose and Process Description", level=1)
        document.add_paragraph(
            f"This scope of work defines the preventive and condition-based maintenance activities "
            f"required to sustain the availability, reliability and regulatory compliance of "
            f"{doc['asset_type'].lower()} assets across the estate. Tasks are derived from OEM "
            f"recommendations, statutory inspection requirements and the site reliability strategy. "
            f"Execution is coordinated through the CMMS weekly schedule; deferrals require "
            f"reliability engineering approval and must be recorded against the work order."
        )
        document.add_paragraph(
            "Isolation, lock-out/tag-out and permit-to-work controls apply to every task in this "
            "document. Where a task reveals a defect outside the scope of the planned activity, a "
            "corrective work request shall be raised and prioritised in accordance with the site "
            "criticality matrix."
        )

        document.add_heading("2. Preventive Maintenance Task Scope", level=1)
        rows = [
            [
                task["task_id"],
                task["task_name"],
                str(task["frequency"]).replace("_", "-").title(),
                f"{float(task['est_hours']):.1f}",
                task["procedure_ref"],
            ]
            for task in doc["tasks"]
        ]
        _add_table(document, ["Task ID", "Task Description", "Frequency", "Est. Hours", "Procedure Ref"], rows)

        document.add_heading("3. Execution Notes", level=1)
        for note in (
            "Tasks marked quarterly or less frequent require a documented condition assessment.",
            "All measurement results shall be entered in the CMMS task form, not free text.",
            "Spare parts shall be reserved 72 hours before the scheduled due date.",
            "Tasks overdue by more than one interval must be escalated to the area reliability engineer.",
        ):
            document.add_paragraph(note, style="List Bullet")

        document.add_heading("4. Revision History", level=1)
        _add_table(
            document,
            ["Revision", "Date", "Description", "Author"],
            [
                ["1", "12 Jan 2021", "Initial issue", "Reliability Engineering"],
                ["2", "08 Mar 2023", "Frequency review following failure analysis", "Reliability Engineering"],
                ["3", "15 Jan 2024", "Added condition-monitoring tasks", "Reliability Engineering"],
            ],
        )

        footer = document.sections[0].footer.paragraphs[0]
        footer.text = f"{doc['document_no']}  Rev {doc['revision']}  -  Controlled document, uncontrolled when printed"
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in footer.runs:
            run.font.size = Pt(8)
            run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

        path = directory / f"{doc['document_no']}.docx"
        document.save(path)
        written.append(path)
    LOGGER.info("Wrote %d O&M scope documents", len(written))
    return written


def write_data_dictionary(cfg: PipelineConfig, path: Path) -> Path:
    payload: dict[str, Any] = {
        "description": "MaintTrack canonical data model and source mappings",
        "generated_for": cfg.title,
        "canonical_datasets": {
            "equipment_master": {
                "description": "Golden asset record after cross-source reconciliation",
                "key": "asset_id",
                "fields": [
                    "asset_id", "asset_name", "asset_type", "site", "site_code", "area",
                    "manufacturer", "model", "install_date", "criticality", "status",
                    "parent_asset_id", "last_updated", "record_status", "match_confidence",
                ],
            },
            "work_orders": {
                "description": "Standardized maintenance work-order history",
                "key": "wo_id",
                "fields": [
                    "wo_id", "asset_id", "wo_type", "priority", "status", "description",
                    "failure_code", "created_date", "scheduled_date", "started_date",
                    "completed_date", "labor_hours", "downtime_hours", "cost", "technician",
                    "source_ref", "source_system", "record_status",
                ],
            },
            "pm_plan": {
                "description": "Preventive maintenance schedule occurrences",
                "key": "pm_id",
                "fields": [
                    "pm_id", "asset_id", "task_id", "frequency", "due_date", "completed_date",
                    "status", "crew", "scope_rev", "procedure_ref", "source_system",
                ],
            },
            "task_library": {
                "description": "Preventive task library extracted from O&M scope documents",
                "key": "task_id",
                "fields": [
                    "task_id", "asset_type", "task_name", "frequency", "estimated_hours",
                    "procedure_ref", "source_document", "revision",
                ],
            },
        },
        "source_systems": {
            "asset_register.xlsx": "Engineering asset register (metadata system of record)",
            "cmms.sqlite": "Computerized maintenance management system (equipment, work_orders, pm_plan)",
            "legacy_wo_history.csv": "Legacy work-order export, semicolon delimited, cp1252",
            "scope_docs/*.docx": "O&M scope documents containing the preventive task library",
        },
        "controlled_vocabularies": cfg.vocabularies,
        "failure_codes": cfg.failure_codes,
        "thresholds": cfg.thresholds,
    }
    return write_json(path, payload)


def write_raw_readme(cfg: PipelineConfig, path: Path) -> Path:
    text = f"""# Raw source data - {cfg.title}

Synthetic but structurally realistic data for the MaintTrack demonstration.

| File | System | Format | Notes |
|------|--------|--------|-------|
| `asset_register.xlsx` | Engineering | Excel (3 sheets) | Asset metadata system of record; includes a site lookup and a change log |
| `cmms.sqlite` | CMMS | SQLite | Tables: `equipment`, `work_orders`, `pm_plan` |
| `legacy_wo_history.csv` | Legacy CMMS | CSV, `;` delimited, cp1252 | Pre-migration work orders only |
| `scope_docs/*.docx` | Document control | Word | O&M scope of work, one per asset class |
| `ground_truth.json` | Evaluation | JSON | Labelled defects injected during generation |

The data intentionally contains the defects found in real maintenance estates:
inconsistent tag formats, mixed date conventions, unit-bearing numeric strings,
duplicate records, orphan references, controlled-vocabulary drift and
cross-system conflicts.

Regenerate with:

```bash
maintrack generate --seed {cfg.seed}
```
"""
    path.write_text(text, encoding="utf-8")
    return path


def write_all(ds: SyntheticDataset, cfg: PipelineConfig) -> dict[str, Path]:
    paths = cfg.paths
    outputs = {
        "asset_register": write_asset_register(ds, paths["asset_register"]),
        "cmms_db": write_cmms_database(ds, paths["cmms_db"]),
        "legacy_wo": write_legacy_export(ds, paths["legacy_wo"]),
        "scope_docs": paths["scope_dir"],
        "ground_truth": write_json(paths["ground_truth"], ds.ground_truth),
        "data_dictionary": write_data_dictionary(cfg, paths["data_dictionary"]),
        "readme": write_raw_readme(cfg, cfg.data_dir / "README.md"),
    }
    write_scope_documents(ds, paths["scope_dir"])
    return outputs
