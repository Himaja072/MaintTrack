"""Ingestion orchestration: load every source and profile it."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..config import PipelineConfig
from ..models import DatasetProfile
from ..utils import get_logger
from .sources import (
    RawTable,
    ScopeDocument,
    list_sqlite_tables,
    load_csv_table,
    load_excel_table,
    load_scope_documents,
    load_sqlite_table,
    scope_documents_to_frame,
)

LOGGER = get_logger("ingest")

CMMS_TABLES = {
    "equipment": "cmms_equipment",
    "work_orders": "cmms_work_orders",
    "pm_plan": "pm_plan",
}


@dataclass
class IngestResult:
    tables: dict[str, RawTable]
    scope_documents: list[ScopeDocument]
    profiles: list[DatasetProfile]

    def frame(self, name: str) -> pd.DataFrame:
        return self.tables[name].frame


def _require(path: Path, hint: str) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"Missing source file: {path}. {hint}")
    return path


def profile_table(table: RawTable) -> DatasetProfile:
    frame = table.frame
    if len(frame) == 0:
        null_ratio = 0.0
    else:
        null_ratio = float(frame.isna().to_numpy().mean())
    return DatasetProfile(
        dataset=table.name,
        source_system=table.source_system,
        location=table.location,
        row_count=len(frame),
        column_count=len(frame.columns),
        columns=tuple(str(c) for c in frame.columns),
        null_ratio=round(null_ratio, 4),
        duplicate_rows=int(frame.duplicated().sum()),
    )


def ingest_all(cfg: PipelineConfig) -> IngestResult:
    paths = cfg.paths
    hint = "Run `maintrack generate` to create the demonstration dataset."
    tables: dict[str, RawTable] = {}

    register_path = _require(paths["asset_register"], hint)
    register = load_excel_table(register_path, "Assets")
    tables["asset_register"] = RawTable(
        "asset_register", "REGISTER", f"{register_path.name}#Assets", register, {"sheet": "Assets"}
    )
    try:
        sites = load_excel_table(register_path, "Sites")
    except Exception:  # pragma: no cover - optional sheet
        sites = None
    if sites is not None and not sites.empty:
        tables["site_lookup"] = RawTable(
            "site_lookup", "REGISTER", f"{register_path.name}#Sites", sites, {"sheet": "Sites"}
        )

    cmms_path = _require(paths["cmms_db"], hint)
    available = set(list_sqlite_tables(cmms_path))
    for table_name, dataset_name in CMMS_TABLES.items():
        if table_name not in available:
            LOGGER.warning("CMMS table '%s' not found in %s", table_name, cmms_path.name)
            continue
        frame = load_sqlite_table(cmms_path, table_name)
        tables[dataset_name] = RawTable(dataset_name, "CMMS", f"{cmms_path.name}#{table_name}", frame, {"table": table_name})

    legacy_path = _require(paths["legacy_wo"], hint)
    legacy = load_csv_table(legacy_path, sep=";", encoding="cp1252")
    tables["legacy_work_orders"] = RawTable(
        "legacy_work_orders", "LEGACY", legacy_path.name, legacy, {"delimiter": ";", "encoding": "cp1252"}
    )

    documents = load_scope_documents(paths["scope_dir"])
    scope_frame = scope_documents_to_frame(documents)
    tables["scope_task_library"] = RawTable(
        "scope_task_library", "SCOPE_DOC", str(paths["scope_dir"]), scope_frame, {"documents": len(documents)}
    )

    profiles = [profile_table(table) for table in tables.values()]
    for profile in profiles:
        LOGGER.info(
            "%-20s %-10s rows=%-5d cols=%-3d null=%.1f%% dup=%d",
            profile.dataset,
            profile.source_system,
            profile.row_count,
            profile.column_count,
            profile.null_ratio * 100,
            profile.duplicate_rows,
        )
    return IngestResult(tables=tables, scope_documents=documents, profiles=profiles)
