"""Source loaders for Excel, CSV, SQLite and Word documents.

Loaders deliberately preserve raw values (mixed types, unit-bearing strings,
ambiguous dates) so that the standardization layer can detect and repair them.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from docx import Document

from ..utils import get_logger, normalize_header

LOGGER = get_logger("ingest")

SCOPE_TASK_HEADERS = ("task id", "task description", "frequency", "est hours", "procedure ref")


@dataclass
class RawTable:
    """One raw table as loaded from a source system."""

    name: str
    source_system: str
    location: str
    frame: pd.DataFrame
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def row_count(self) -> int:
        return len(self.frame)


@dataclass
class ScopeDocument:
    """An O&M scope document parsed into metadata, prose and a task table."""

    document_no: str
    title: str
    revision: str
    effective_date: str | None
    asset_type: str
    source_file: str
    tasks: pd.DataFrame
    paragraphs: list[str] = field(default_factory=list)


def load_excel_table(path: Path, sheet: str) -> pd.DataFrame:
    frame = pd.read_excel(path, sheet_name=sheet, dtype=object)
    frame.columns = [str(c).strip() for c in frame.columns]
    return frame


def load_csv_table(path: Path, sep: str = ",", encoding: str = "utf-8") -> pd.DataFrame:
    frame = pd.read_csv(
        path,
        sep=sep,
        encoding=encoding,
        dtype=str,
        keep_default_na=False,
        na_values=[""],
        skipinitialspace=True,
    )
    frame.columns = [str(c).strip() for c in frame.columns]
    return frame


def load_sqlite_table(path: Path, table: str) -> pd.DataFrame:
    with sqlite3.connect(path) as conn:
        frame = pd.read_sql_query(f'SELECT * FROM "{table}"', conn)
    frame.columns = [str(c).strip() for c in frame.columns]
    return frame


def list_sqlite_tables(path: Path) -> list[str]:
    with sqlite3.connect(path) as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    return [r[0] for r in rows]


def _cell_text(cell: Any) -> str:
    return re.sub(r"\s+", " ", str(cell.text if hasattr(cell, "text") else cell)).strip()


def _parse_revision(value: str) -> str:
    match = re.search(r"(\d+[A-Za-z]?)", str(value))
    return match.group(1) if match else str(value).strip()


def _parse_effective_date(value: str) -> str | None:
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(str(value).strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_scope_document(path: Path) -> ScopeDocument:
    """Extract document control metadata, prose and the task table from a .docx."""
    document = Document(path)
    metadata: dict[str, str] = {}
    task_rows: list[dict[str, Any]] = []

    for table in document.tables:
        if not table.rows:
            continue
        header = [_cell_text(c).lower() for c in table.rows[0].cells]
        if "task id" in header:
            index = {name: i for i, name in enumerate(header)}
            for row in table.rows[1:]:
                cells = [_cell_text(c) for c in row.cells]
                if not any(cells):
                    continue
                task_rows.append(
                    {
                        "task_id": cells[index.get("task id", 0)],
                        "task_name": cells[index.get("task description", 1)],
                        "frequency": cells[index.get("frequency", 2)],
                        "est_hours": cells[index.get("est hours", 3)],
                        "procedure_ref": cells[index.get("procedure ref", 4)],
                    }
                )
        elif len(table.columns) == 2:
            for row in table.rows:
                cells = [_cell_text(c) for c in row.cells]
                if len(cells) >= 2:
                    metadata[cells[0].rstrip(".:").strip().lower()] = cells[1]

    paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    title = paragraphs[0] if paragraphs else path.stem

    document_no = metadata.get("document no", path.stem)
    revision = _parse_revision(metadata.get("revision", "0"))
    asset_type = metadata.get("asset class", "")
    effective = _parse_effective_date(metadata.get("effective date", ""))

    return ScopeDocument(
        document_no=document_no,
        title=title,
        revision=revision,
        effective_date=effective,
        asset_type=asset_type,
        source_file=path.name,
        tasks=pd.DataFrame(task_rows),
        paragraphs=paragraphs,
    )


def load_scope_documents(directory: Path) -> list[ScopeDocument]:
    if not directory.exists():
        LOGGER.warning("Scope document directory not found: %s", directory)
        return []
    documents: list[ScopeDocument] = []
    for path in sorted(directory.glob("*.docx")):
        if path.name.startswith("~$"):
            continue
        try:
            documents.append(parse_scope_document(path))
        except Exception as exc:  # pragma: no cover - defensive
            LOGGER.error("Failed to parse scope document %s: %s", path.name, exc)
    LOGGER.info("Parsed %d scope documents from %s", len(documents), directory)
    return documents


def scope_documents_to_frame(documents: list[ScopeDocument]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for doc in documents:
        if doc.tasks.empty:
            continue
        for _, task in doc.tasks.iterrows():
            rows.append(
                {
                    "task_id": task.get("task_id"),
                    "asset_type": doc.asset_type,
                    "task_name": task.get("task_name"),
                    "frequency": task.get("frequency"),
                    "est_hours": task.get("est_hours"),
                    "procedure_ref": task.get("procedure_ref"),
                    "source_document": doc.source_file,
                    "revision": doc.revision,
                }
            )
    frame = pd.DataFrame(rows)
    if not frame.empty:
        frame = frame.drop_duplicates(subset=["task_id"], keep="first").reset_index(drop=True)
    return frame


def header_mapping_confidence(columns: list[str], canonical: dict[str, tuple[str, ...]]) -> float:
    """Share of canonical fields that can be resolved from the given headers."""
    normalized = {normalize_header(c) for c in columns}
    hits = 0
    for aliases in canonical.values():
        if any(normalize_header(a) in normalized for a in aliases):
            hits += 1
    return hits / len(canonical) if canonical else 0.0
