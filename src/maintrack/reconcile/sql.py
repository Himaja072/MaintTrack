"""SQL evidence pack: load standardized frames into SQLite and run the query library."""

from __future__ import annotations

import datetime as dt
import math
import os
import re
import sqlite3
import sys
import sysconfig
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..config import PipelineConfig
from ..standardize import StandardizedData
from ..standardize.values import TAG_PATTERN, is_missing
from ..utils import get_logger

LOGGER = get_logger("sql")

MASTER_COLUMNS = [
    "asset_id", "asset_name", "asset_type", "site", "site_code", "area", "manufacturer",
    "model", "install_date", "criticality", "status", "parent_asset_id", "last_updated",
    "in_register", "in_cmms", "match_confidence", "record_status",
]
REGISTER_COLUMNS = [
    "asset_id", "asset_name", "asset_type", "site", "site_code", "area", "manufacturer",
    "model", "install_date", "criticality", "status", "last_updated",
]
REGISTER_RAW_COLUMNS = [
    "asset_id", "asset_name", "asset_type", "site", "manufacturer", "install_date", "criticality", "status",
]
CMMS_EQUIPMENT_COLUMNS = [
    "asset_id", "asset_name", "asset_type", "site_code", "manufacturer", "model",
    "install_date", "criticality", "status", "last_updated",
]
WORK_ORDER_COLUMNS = [
    "wo_id", "asset_id", "wo_type", "priority", "status", "description", "failure_code",
    "created_date", "scheduled_date", "started_date", "completed_date", "labor_hours",
    "downtime_hours", "cost", "technician", "source_ref", "record_status", "tag_valid",
]
LEGACY_WORK_ORDER_COLUMNS = [
    "wo_id", "asset_id", "wo_type", "priority", "status", "failure_code",
    "created_date", "completed_date", "labor_hours", "downtime_hours", "cost", "technician",
]
PM_PLAN_COLUMNS = [
    "pm_id", "asset_id", "task_id", "frequency", "due_date", "completed_date",
    "status", "crew", "scope_revision", "procedure_ref",
]
TASK_LIBRARY_COLUMNS = [
    "task_id", "asset_type", "task_name", "frequency", "estimated_hours",
    "procedure_ref", "source_document", "revision",
]


@dataclass
class SQLResult:
    queries: dict[str, pd.DataFrame] = field(default_factory=dict)
    meta: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> pd.DataFrame:
        return pd.DataFrame(self.meta)

    def get(self, name: str) -> pd.DataFrame:
        return self.queries.get(name, pd.DataFrame())


def _cell(value: Any) -> Any:
    if value is None or value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, (pd.Timestamp, dt.datetime)):
        return pd.Timestamp(value).date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _prepare(frame: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    columns = list(columns)
    out = pd.DataFrame(index=frame.index)
    for column in columns:
        out[column] = frame[column] if column in frame else None
    return out.map(_cell)


def _table_frames(sd: StandardizedData) -> dict[str, tuple[pd.DataFrame, list[str]]]:
    register = sd.register.drop_duplicates(subset=["asset_id"], keep="first")
    cmms = sd.equipment_cmms.drop_duplicates(subset=["asset_id"], keep="first")
    work_orders = sd.work_orders_cmms.copy()
    work_orders["tag_valid"] = [
        bool(TAG_PATTERN.match(str(tag))) if not is_missing(tag) else False
        for tag in work_orders["asset_id"]
    ]
    return {
        "equipment_master": (sd.golden, MASTER_COLUMNS),
        "equipment_register": (register, REGISTER_COLUMNS),
        "equipment_register_raw": (sd.register, REGISTER_RAW_COLUMNS),
        "equipment_cmms": (cmms, CMMS_EQUIPMENT_COLUMNS),
        "work_orders": (work_orders, WORK_ORDER_COLUMNS),
        "work_orders_legacy": (sd.work_orders_legacy, LEGACY_WORK_ORDER_COLUMNS),
        "pm_plan": (sd.pm_plan, PM_PLAN_COLUMNS),
        "task_library": (sd.task_library, TASK_LIBRARY_COLUMNS),
    }


def build_database(sd: StandardizedData) -> sqlite3.Connection:
    """Create an in-memory SQLite database holding the standardized datasets."""
    connection = sqlite3.connect(":memory:")
    for table, (frame, columns) in _table_frames(sd).items():
        _prepare(frame, columns).to_sql(table, connection, index=False, if_exists="replace")
    return connection


def parse_query_library(text: str) -> list[tuple[str, str, str]]:
    """Split a named-query file into (name, description, sql) tuples."""
    marker = re.compile(r"^-- name:\s*(\S+)\s*$", re.MULTILINE)
    matches = list(marker.finditer(text))
    queries: list[tuple[str, str, str]] = []
    for position, match in enumerate(matches):
        start = match.end()
        end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
        body = text[start:end]
        description = ""
        lines = body.splitlines()
        while lines and not lines[0].strip():
            lines.pop(0)
        if lines and lines[0].strip().lower().startswith("-- description:"):
            description = lines[0].split(":", 1)[1].strip()
            lines = lines[1:]
        sql = "\n".join(line for line in lines if not line.strip().startswith("--")).strip().rstrip(";")
        if sql:
            queries.append((match.group(1), description, sql))
    return queries


def run_query_library(
    connection: sqlite3.Connection,
    path: Path,
    params: dict[str, Any] | None = None,
) -> list[tuple[str, str, pd.DataFrame]]:
    params = params or {}
    results: list[tuple[str, str, pd.DataFrame, str | None]] = []
    for name, description, sql in parse_query_library(path.read_text(encoding="utf-8")):
        try:
            frame = pd.read_sql_query(sql, connection, params=params)
        except Exception as exc:  # pragma: no cover - surfaced in the evidence index
            LOGGER.error("SQL query '%s' failed: %s", name, exc)
            results.append((name, description, pd.DataFrame(), str(exc)))
            continue
        results.append((name, description, frame, None))
    return results


def _resolve_query_dir(candidates: list[Path]) -> Path:
    for candidate in candidates:
        if (candidate / "reconciliation_queries.sql").exists():
            return candidate
    searched = "\n  ".join(str(candidate) for candidate in candidates)
    raise FileNotFoundError(
        "SQL query library not found; set MAINTRACK_SQL_DIR to the directory holding "
        f"reconciliation_queries.sql. Searched:\n  {searched}"
    )


def default_query_dir() -> Path:
    """Locate the SQL library in source checkouts and installed distributions.

    Resolution order: the ``MAINTRACK_SQL_DIR`` override, the repository checkout, the
    install scheme's data directory (handles venvs and ``--user`` installs), then the
    current working directory.
    """
    candidates = []
    override = os.environ.get("MAINTRACK_SQL_DIR")
    if override:
        candidates.append(Path(override))
    candidates.append(Path(__file__).resolve().parents[3] / "sql")
    try:
        data_dir = Path(sysconfig.get_path("data"))
    except KeyError:  # pragma: no cover - exotic install schemes
        data_dir = Path(sys.prefix)
    candidates.append(data_dir / "share" / "maintrack" / "sql")
    candidates.append(Path.cwd() / "sql")
    return _resolve_query_dir(candidates)


def sql_evidence(sd: StandardizedData, cfg: PipelineConfig, query_dir: Path | None = None) -> SQLResult:
    """Execute the full SQL library against the standardized data."""
    directory = query_dir or default_query_dir()
    connection = build_database(sd)
    params = {"as_of": sd.window_end.isoformat(), "window_start": sd.window_start.isoformat()}
    result = SQLResult()
    try:
        for filename in ("reconciliation_queries.sql", "analytics_queries.sql"):
            path = directory / filename
            if not path.exists():
                LOGGER.warning("SQL library not found: %s", path)
                continue
            for name, description, frame, error in run_query_library(connection, path, params):
                result.queries[name] = frame
                result.meta.append(
                    {
                        "query": name,
                        "description": description,
                        "source_file": filename,
                        "rows_returned": len(frame),
                        "status": "FAILED" if error else "OK",
                        "error": error or "",
                    }
                )
    finally:
        connection.close()
    LOGGER.info("SQL evidence pack executed %d queries", len(result.queries))
    return result
