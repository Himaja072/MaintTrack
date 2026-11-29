"""Standardization orchestration: headers, values, tags and the golden record."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

import numpy as np
import pandas as pd

from ..config import PipelineConfig
from ..ingest import IngestResult
from ..ingest.sources import RawTable, ScopeDocument
from ..models import DatasetProfile, RemediationAction
from ..utils import get_logger
from .schema import TABLE_SPECS, HeaderResolution, TableSpec, resolve_headers
from .values import (
    ParsedValue,
    is_missing,
    normalize_failure_code,
    normalize_text,
    parse_date,
    parse_enum,
    parse_number,
    parse_tag,
)

LOGGER = get_logger("standardize")

_PLAIN_NUMBER = re.compile(r"^[-+]?\d+(\.\d+)?$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

EQUIPMENT_FILL_FIELDS = (
    "asset_name", "asset_type", "site", "site_code", "area", "manufacturer",
    "model", "install_date", "criticality", "status", "parent_asset_id", "last_updated",
)


@dataclass
class StandardizedData:
    """All datasets after canonicalization, plus the audit trail."""

    register: pd.DataFrame
    equipment_cmms: pd.DataFrame
    work_orders_cmms: pd.DataFrame
    work_orders_legacy: pd.DataFrame
    pm_plan: pd.DataFrame
    task_library: pd.DataFrame
    golden: pd.DataFrame
    remediations: list[RemediationAction]
    tag_aliases: dict[str, str]
    header_resolution: dict[str, HeaderResolution]
    profiles: list[DatasetProfile]
    scope_documents: list[ScopeDocument]
    window_start: dt.date
    window_end: dt.date
    source_frames: dict[str, pd.DataFrame] = field(default_factory=dict)

    def frames(self) -> dict[str, pd.DataFrame]:
        return {
            "asset_register": self.register,
            "cmms_equipment": self.equipment_cmms,
            "cmms_work_orders": self.work_orders_cmms,
            "legacy_work_orders": self.work_orders_legacy,
            "pm_plan": self.pm_plan,
            "scope_task_library": self.task_library,
        }


def _parse_series(
    field_name: str,
    values: pd.Series,
    spec: TableSpec,
    cfg: PipelineConfig,
) -> tuple[list[ParsedValue], str]:
    if field_name in spec.dates:
        kind = "date"
        return [parse_date(value, cfg.date_dayfirst) for value in values], kind
    number_kind = spec.number_kind(field_name)
    if number_kind:
        return [parse_number(value, number_kind) for value in values], "number"
    vocabulary = spec.enum_vocabulary(field_name)
    if vocabulary:
        mapping = cfg.vocabularies.get(vocabulary, {})
        return [parse_enum(value, mapping) for value in values], "enum"
    if field_name in spec.tags:
        return [parse_tag(value) for value in values], "tag"
    if field_name == "failure_code":
        return [normalize_failure_code(value, cfg.failure_codes) for value in values], "failure"
    return [
        ParsedValue(normalize_text(value), "missing" if is_missing(value) else "ok") for value in values
    ], "text"


def _to_column(parsed: list[ParsedValue], kind: str, index: pd.Index) -> pd.Series:
    if kind == "number":
        return pd.Series([p.value if p.value is not None else np.nan for p in parsed], index=index, dtype="float64")
    return pd.Series([p.value for p in parsed], index=index, dtype="object")


def _remediation(
    field_name: str,
    kind: str,
    raw_value: Any,
    parsed: ParsedValue,
    key: str,
    dataset: str,
) -> RemediationAction | None:
    if not parsed.ok:
        return None
    raw_text = "" if raw_value is None else str(raw_value).strip()

    if kind == "tag" and parsed.value != raw_text:
        action = "tag_ocr_repaired" if parsed.detail == "ocr_repaired" else "tag_normalized"
        return RemediationAction(dataset, key, field_name, raw_text, parsed.value, action, "STD-TAG")
    if kind == "enum" and raw_text and raw_text.upper() != str(parsed.value):
        return RemediationAction(dataset, key, field_name, raw_text, parsed.value, "enum_canonicalized", "STD-ENUM")
    if kind == "failure" and raw_text and raw_text != parsed.value:
        return RemediationAction(dataset, key, field_name, raw_text, parsed.value, "failure_code_normalized", "STD-CODE")
    if kind == "number" and isinstance(raw_value, str) and not _PLAIN_NUMBER.match(raw_text):
        action = "unit_parsed" if parsed.unit else ("currency_parsed" if "$" in raw_text else "number_parsed")
        return RemediationAction(dataset, key, field_name, raw_text, parsed.value, action, "STD-NUM")
    if kind == "date" and isinstance(raw_value, str) and not _ISO_DATE.match(raw_text):
        action = "ambiguous_date_resolved" if parsed.ambiguous else "date_parsed"
        return RemediationAction(dataset, key, field_name, raw_text, parsed.value.isoformat(), action, "STD-DATE")
    return None


def resolve_tag(
    candidate: str | None,
    known: set[str],
    cutoff: float = 0.93,
) -> tuple[str | None, float]:
    """Resolve a tag against the master list, accepting only unambiguous fuzzy matches."""
    if not candidate:
        return None, 0.0
    if candidate in known:
        return candidate, 1.0
    if not known:
        return candidate, 0.0
    scored = sorted(
        ((SequenceMatcher(None, candidate, tag).ratio(), tag) for tag in known),
        reverse=True,
    )
    best_score, best_tag = scored[0]
    if best_score >= cutoff and (len(scored) == 1 or scored[1][0] < best_score):
        return best_tag, round(best_score, 3)
    return candidate, 0.0


def standardize_table(
    table: RawTable,
    spec: TableSpec,
    cfg: PipelineConfig,
    remediations: list[RemediationAction],
    known_tags: set[str] | None = None,
) -> tuple[pd.DataFrame, HeaderResolution]:
    resolution = resolve_headers(
        table.frame.columns, spec.aliases, cfg.thresholds.get("fuzzy_match_cutoff", 0.88)
    )
    raw = table.frame
    index = raw.index
    columns: dict[str, pd.Series] = {}
    parsed_by_field: dict[str, tuple[list[ParsedValue], str]] = {}

    for field_name in spec.fields:
        source_column = resolution.mapping.get(field_name)
        if source_column is not None:
            values = raw[source_column]
        else:
            values = pd.Series([None] * len(raw), index=index, dtype="object")
        parsed, kind = _parse_series(field_name, values, spec, cfg)
        parsed_by_field[field_name] = (parsed, kind)
        columns[f"{field_name}__raw"] = pd.Series(list(values), index=index, dtype="object")
        columns[field_name] = _to_column(parsed, kind, index)

    frame = pd.DataFrame(columns, index=index)

    # Resolve tags against the master list where a master exists.
    if known_tags and spec.tags:
        for tag_field in spec.tags:
            resolved_values: list[Any] = []
            confidences: list[float] = []
            for value in frame[tag_field]:
                resolved, confidence = resolve_tag(value, known_tags)
                resolved_values.append(resolved)
                confidences.append(confidence)
            frame[tag_field] = pd.Series(resolved_values, index=index, dtype="object")
            frame[f"{tag_field}_match_confidence"] = pd.Series(confidences, index=index, dtype="float64")

    frame["source_system"] = table.source_system
    frame["source_dataset"] = spec.dataset
    frame["record_status"] = "VALID"

    # Audit trail: only non-trivial transformations are recorded.
    key_values = frame[spec.key].tolist() if spec.key and spec.key in frame else list(range(len(frame)))
    for field_name, (parsed, kind) in parsed_by_field.items():
        raw_values = columns[f"{field_name}__raw"].tolist()
        for position, parsed_value in enumerate(parsed):
            key = key_values[position]
            key_text = str(key) if not is_missing(key) else f"row-{position}"
            action = _remediation(field_name, kind, raw_values[position], parsed_value, key_text, spec.dataset)
            if action is not None:
                remediations.append(action)

    LOGGER.info(
        "Standardized %-20s rows=%-5d mapped=%d fuzzy=%d missing=%d extra=%d",
        spec.dataset,
        len(frame),
        len(resolution.mapping),
        resolution.fuzzy_count,
        len(resolution.missing),
        len(resolution.extra),
    )
    return frame, resolution


def build_golden_record(register: pd.DataFrame, cmms: pd.DataFrame) -> pd.DataFrame:
    """Merge register and CMMS equipment into one golden asset record."""
    reg = register[register["asset_id"].notna()].drop_duplicates(subset=["asset_id"], keep="first").copy()
    cmm = cmms[cmms["asset_id"].notna()].drop_duplicates(subset=["asset_id"], keep="first").copy()

    merged = reg.merge(cmm, on="asset_id", how="outer", suffixes=("", "_cmms"), indicator=True)
    for field_name in EQUIPMENT_FILL_FIELDS:
        cmms_field = f"{field_name}_cmms"
        if cmms_field in merged.columns:
            merged[field_name] = merged[field_name].where(merged[field_name].notna(), merged[cmms_field])
            merged = merged.drop(columns=[cmms_field])

    merged["in_register"] = merged["_merge"].isin(["both", "left_only"])
    merged["in_cmms"] = merged["_merge"].isin(["both", "right_only"])
    merged["match_confidence"] = np.where(merged["_merge"] == "both", 1.0, 0.6)
    merged["record_status"] = "VALID"
    merged["source_system"] = "RECONCILED"
    merged = merged.drop(columns=["_merge"])
    derived = {"in_register", "in_cmms"}
    drop_columns = [c for c in merged.columns if c not in derived and (c.endswith("__raw") or c.endswith("_cmms"))]
    drop_columns += [c for c in ("asset_id_match_confidence",) if c in merged.columns]
    merged = merged.drop(columns=drop_columns)
    merged = merged.sort_values("asset_id").reset_index(drop=True)
    return merged


def standardize_all(ingest: IngestResult, cfg: PipelineConfig) -> StandardizedData:
    remediations: list[RemediationAction] = []
    resolutions: dict[str, HeaderResolution] = {}
    frames: dict[str, pd.DataFrame] = {}
    known_tags: set[str] | None = None

    order = [
        "asset_register",
        "cmms_equipment",
        "cmms_work_orders",
        "legacy_work_orders",
        "pm_plan",
        "scope_task_library",
    ]
    for dataset in order:
        if dataset not in ingest.tables:
            continue
        spec = TABLE_SPECS[dataset]
        use_master = known_tags if dataset in {"cmms_equipment", "cmms_work_orders", "pm_plan"} else None
        frame, resolution = standardize_table(ingest.tables[dataset], spec, cfg, remediations, use_master)
        frames[dataset] = frame
        resolutions[dataset] = resolution
        if dataset == "asset_register":
            known_tags = set(frame["asset_id"].dropna().astype(str))

    register = frames["asset_register"]
    cmms_equipment = frames["cmms_equipment"]
    work_orders_cmms = frames["cmms_work_orders"]
    work_orders_legacy = frames.get("legacy_work_orders", pd.DataFrame(columns=work_orders_cmms.columns))
    pm_plan = frames["pm_plan"]
    task_library = frames["scope_task_library"]

    golden = build_golden_record(register, cmms_equipment)

    tag_aliases: dict[str, str] = {}
    for frame in (cmms_equipment, work_orders_cmms, work_orders_legacy, pm_plan):
        if frame.empty or "asset_id" not in frame:
            continue
        for raw_value, canonical in zip(frame["asset_id__raw"], frame["asset_id"]):
            if is_missing(raw_value) or is_missing(canonical):
                continue
            if str(raw_value).strip() != str(canonical):
                tag_aliases[str(raw_value).strip()] = str(canonical)

    created = pd.concat(
        [work_orders_cmms.get("created_date", pd.Series(dtype=object)),
         work_orders_legacy.get("created_date", pd.Series(dtype=object))]
    ).dropna()
    if cfg.window_start and cfg.window_end:
        window_start, window_end = cfg.window_start, cfg.window_end
    elif len(created):
        window_start, window_end = min(created), max(created)
    else:  # pragma: no cover - defensive
        window_end = dt.date.today()
        window_start = window_end - dt.timedelta(days=730)

    LOGGER.info(
        "Standardization complete: %d remediations, %d tag aliases, window %s to %s",
        len(remediations),
        len(tag_aliases),
        window_start,
        window_end,
    )
    return StandardizedData(
        register=register,
        equipment_cmms=cmms_equipment,
        work_orders_cmms=work_orders_cmms,
        work_orders_legacy=work_orders_legacy,
        pm_plan=pm_plan,
        task_library=task_library,
        golden=golden,
        remediations=remediations,
        tag_aliases=tag_aliases,
        header_resolution=resolutions,
        profiles=ingest.profiles,
        scope_documents=ingest.scope_documents,
        window_start=window_start,
        window_end=window_end,
        source_frames=frames,
    )
