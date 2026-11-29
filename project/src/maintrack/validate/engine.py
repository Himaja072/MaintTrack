"""Validation engine: executes every rule and computes quality scores."""

from __future__ import annotations

import datetime as dt
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ..config import PipelineConfig
from ..models import DataQualityScore, Finding
from ..standardize import StandardizedData
from ..standardize.schema import TABLE_SPECS, TableSpec
from ..standardize.values import TAG_PATTERN, is_missing
from ..utils import clamp, get_logger
from .rules import DEFAULT_SUGGESTED_FIX, RULE_BY_ID

LOGGER = get_logger("validate")

WORK_ORDER_DATASETS = {"cmms_work_orders", "legacy_work_orders"}
EQUIPMENT_DATASETS = {"asset_register", "cmms_equipment"}


@dataclass
class ValidationResult:
    """All findings plus per-dataset quality scores."""

    findings: list[Finding]
    scores: list[DataQualityScore]
    rule_counts: dict[str, int] = field(default_factory=dict)

    def frame(self) -> pd.DataFrame:
        rows = [finding.to_dict() for finding in self.findings]
        columns = [
            "finding_id", "dataset", "source_system", "rule_id", "category", "severity",
            "record_key", "field", "message", "observed", "expected", "auto_fixable",
            "suggested_fix", "status",
        ]
        if not rows:
            return pd.DataFrame(columns=columns)
        frame = pd.DataFrame(rows)
        rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
        frame["_rank"] = frame["severity"].map(rank)
        frame = frame.sort_values(["_rank", "dataset", "rule_id", "record_key"]).drop(columns="_rank")
        return frame[columns].reset_index(drop=True)

    @property
    def by_severity(self) -> dict[str, int]:
        return dict(Counter(finding.severity.value for finding in self.findings))

    def score_for(self, dataset: str) -> DataQualityScore | None:
        return next((score for score in self.scores if score.dataset == dataset), None)


def _obs(value: Any, limit: int = 80) -> str:
    if value is None:
        return "∅"
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _finding(
    rule_id: str,
    dataset: str,
    source_system: str,
    record_key: str = "",
    field_name: str = "",
    message: str = "",
    observed: Any = None,
    expected: Any = None,
    auto_fixable: bool = False,
    suggested_fix: str = "",
) -> Finding:
    rule = RULE_BY_ID[rule_id]
    return Finding(
        dataset=dataset,
        rule_id=rule_id,
        category=rule.category,
        severity=rule.severity,
        message=message or rule.description,
        record_key=record_key,
        field=field_name,
        observed=observed,
        expected=expected,
        auto_fixable=auto_fixable,
        suggested_fix=suggested_fix or DEFAULT_SUGGESTED_FIX.get(rule_id, ""),
        source_system=source_system,
    )


def _keys(frame: pd.DataFrame, spec: TableSpec) -> list[str]:
    if not spec.key or spec.key not in frame:
        return [""] * len(frame)
    return ["" if is_missing(value) else str(value) for value in frame[spec.key].tolist()]


def _check_schema(dataset: str, spec: TableSpec, sd: StandardizedData, frame: pd.DataFrame) -> list[Finding]:
    resolution = sd.header_resolution.get(dataset)
    if resolution is None:
        return []
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0] if len(frame) else ""
    for field_name in spec.required:
        if field_name in resolution.missing:
            findings.append(
                _finding("SCH-001", dataset, source_system, field_name=field_name,
                         message=f"Required column '{field_name}' is missing from the source extract")
            )
    for column in resolution.extra:
        findings.append(
            _finding("SCH-002", dataset, source_system, field_name=str(column),
                     message=f"Column '{column}' has no canonical mapping and was excluded from analysis")
        )
    return findings


def _check_completeness(dataset: str, spec: TableSpec, frame: pd.DataFrame) -> list[Finding]:
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0] if len(frame) else ""
    keys = _keys(frame, spec)
    for field_name in spec.required:
        raw_column = frame.get(f"{field_name}__raw")
        if raw_column is None:
            continue
        for position, raw_value in enumerate(raw_column.tolist()):
            if is_missing(raw_value):
                findings.append(
                    _finding("CMP-001", dataset, source_system, keys[position], field_name,
                             message=f"Mandatory field '{field_name}' is empty")
                )
    if dataset in WORK_ORDER_DATASETS:
        types = frame["wo_type"].tolist()
        raw_failure = frame["failure_code__raw"].tolist()
        for position, (wo_type, raw_value) in enumerate(zip(types, raw_failure)):
            if wo_type in {"CM", "EM"} and is_missing(raw_value):
                findings.append(
                    _finding("CMP-002", dataset, source_system, keys[position], "failure_code",
                             message="Corrective work order has no failure code; reliability analysis will under-count failures")
                )
    return findings


def _check_formats(dataset: str, spec: TableSpec, frame: pd.DataFrame) -> list[Finding]:
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0] if len(frame) else ""
    keys = _keys(frame, spec)

    for field_name in spec.dates:
        raw_column = frame.get(f"{field_name}__raw")
        if raw_column is None:
            continue
        for position, (raw_value, canonical) in enumerate(zip(raw_column.tolist(), frame[field_name].tolist())):
            if not is_missing(raw_value) and is_missing(canonical):
                findings.append(
                    _finding("FMT-001", dataset, source_system, keys[position], field_name,
                             message=f"'{_obs(raw_value)}' is not a valid date", observed=raw_value,
                             expected="valid calendar date")
                )

    for field_name in spec.tags:
        raw_column = frame.get(f"{field_name}__raw")
        if raw_column is None:
            continue
        for position, (raw_value, canonical) in enumerate(zip(raw_column.tolist(), frame[field_name].tolist())):
            if is_missing(raw_value):
                continue
            if is_missing(canonical) or not TAG_PATTERN.match(str(canonical)):
                findings.append(
                    _finding("FMT-002", dataset, source_system, keys[position], field_name,
                             message=f"Asset tag '{_obs(raw_value)}' does not match PREFIX-NNN",
                             observed=raw_value, expected="e.g. P-101",
                             auto_fixable=False, suggested_fix="Confirm the tag against the asset register")
                )

    for field_name, _kind in spec.numbers:
        raw_column = frame.get(f"{field_name}__raw")
        if raw_column is None:
            continue
        for position, (raw_value, canonical) in enumerate(zip(raw_column.tolist(), frame[field_name].tolist())):
            if not is_missing(raw_value) and is_missing(canonical):
                findings.append(
                    _finding("FMT-003", dataset, source_system, keys[position], field_name,
                             message=f"'{_obs(raw_value)}' cannot be read as a number", observed=raw_value,
                             expected="numeric value")
                )
    return findings


def _check_domain(dataset: str, spec: TableSpec, frame: pd.DataFrame) -> list[Finding]:
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0] if len(frame) else ""
    keys = _keys(frame, spec)
    for field_name, vocabulary in spec.enums:
        raw_column = frame.get(f"{field_name}__raw")
        if raw_column is None:
            continue
        for position, (raw_value, canonical) in enumerate(zip(raw_column.tolist(), frame[field_name].tolist())):
            if not is_missing(raw_value) and is_missing(canonical):
                findings.append(
                    _finding("DOM-001", dataset, source_system, keys[position], field_name,
                             message=f"'{_obs(raw_value)}' is not a valid {vocabulary} value",
                             observed=raw_value, expected=vocabulary)
                )
    return findings


def _check_ranges(dataset: str, spec: TableSpec, frame: pd.DataFrame, cfg: PipelineConfig, window_end: dt.date) -> list[Finding]:
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0] if len(frame) else ""
    keys = _keys(frame, spec)
    limits = {
        "labor_hours": cfg.thresholds["max_labor_hours"],
        "downtime_hours": cfg.thresholds["max_downtime_hours"],
        "cost": cfg.thresholds["max_cost"],
    }
    for field_name, _kind in spec.numbers:
        values = frame[field_name].tolist()
        for position, value in enumerate(values):
            if is_missing(value):
                continue
            if value < 0:
                findings.append(
                    _finding("RNG-001", dataset, source_system, keys[position], field_name,
                             message=f"Negative {field_name.replace('_', ' ')}: {value:g}", observed=value,
                             expected=">= 0")
                )
            elif field_name in limits and value > limits[field_name]:
                findings.append(
                    _finding("RNG-002", dataset, source_system, keys[position], field_name,
                             message=f"{field_name.replace('_', ' ').title()} {value:g} exceeds ceiling {limits[field_name]:g}",
                             observed=value, expected=f"<= {limits[field_name]:g}")
                )

    if "install_date" in spec.dates:
        minimum = dt.date(int(cfg.thresholds["min_install_year"]), 1, 1)
        for position, value in enumerate(frame["install_date"].tolist()):
            if is_missing(value):
                continue
            if value < minimum:
                findings.append(
                    _finding("RNG-003", dataset, source_system, keys[position], "install_date",
                             message=f"Install date {value} predates {minimum.year}", observed=str(value),
                             expected=f">= {minimum.isoformat()}")
                )

    if dataset in WORK_ORDER_DATASETS:
        limit = window_end + dt.timedelta(days=int(cfg.thresholds.get("future_tolerance_days", 7)))
        for position, value in enumerate(frame["completed_date"].tolist()):
            if is_missing(value):
                continue
            if value > limit:
                findings.append(
                    _finding("RNG-004", dataset, source_system, keys[position], "completed_date",
                             message=f"Completion date {value} is beyond the data cut-off ({limit})",
                             observed=str(value), expected=f"<= {limit.isoformat()}")
                )
    return findings


def _check_uniqueness(dataset: str, spec: TableSpec, frame: pd.DataFrame) -> list[Finding]:
    findings: list[Finding] = []
    if not spec.key or spec.key not in frame or frame.empty:
        return findings
    source_system = frame["source_system"].iloc[0]
    keys = frame[spec.key].tolist()
    counts = Counter(str(key) for key in keys if not is_missing(key))
    duplicates = {key for key, count in counts.items() if count > 1}
    for _position, key in enumerate(keys):
        if is_missing(key):
            continue
        key_text = str(key)
        if key_text in duplicates and dataset != "asset_register":
            findings.append(
                _finding("UNQ-001", dataset, source_system, key_text, spec.key,
                         message=f"Key '{key_text}' appears {counts[key_text]} times", observed=key_text,
                         expected="unique key")
            )
    if dataset == "asset_register":
        for key_text in sorted(duplicates):
            findings.append(
                _finding("UNQ-002", dataset, source_system, key_text, "asset_id",
                         message=f"Asset '{key_text}' is duplicated after tag normalization ({counts[key_text]} records)",
                         observed=counts[key_text], expected="1 record per asset")
            )
    return findings


def _check_integrity(
    dataset: str,
    spec: TableSpec,
    frame: pd.DataFrame,
    master_tags: set[str],
    task_ids: set[str],
    asset_type_by_tag: dict[str, str],
    doc_asset_types: set[str],
) -> list[Finding]:
    findings: list[Finding] = []
    if frame.empty:
        return findings
    source_system = frame["source_system"].iloc[0]
    keys = _keys(frame, spec)

    if dataset in WORK_ORDER_DATASETS | {"pm_plan"}:
        for position, (raw_value, canonical) in enumerate(zip(frame["asset_id__raw"].tolist(), frame["asset_id"].tolist())):
            if is_missing(raw_value) or is_missing(canonical):
                continue
            if not TAG_PATTERN.match(str(canonical)):
                continue
            if str(canonical) not in master_tags:
                findings.append(
                    _finding("REF-001", dataset, source_system, keys[position], "asset_id",
                             message=f"Asset '{canonical}' is not present in the reconciled asset master",
                             observed=canonical, expected="existing asset tag",
                             suggested_fix="Create the asset or correct the tag on the work order")
                )

    if dataset == "pm_plan":
        for position, task_id in enumerate(frame["task_id"].tolist()):
            if is_missing(task_id):
                continue
            asset_id = frame["asset_id"].iloc[position]
            asset_type = asset_type_by_tag.get(str(asset_id))
            if asset_type is None:
                continue
            if asset_type not in doc_asset_types:
                continue
            if str(task_id) not in task_ids:
                findings.append(
                    _finding("REF-002", dataset, source_system, keys[position], "task_id",
                             message=f"Task '{task_id}' is not in the controlled task library for {asset_type}",
                             observed=task_id, expected="task defined in the O&M scope document")
                )
    return findings


def _check_consistency(dataset: str, spec: TableSpec, frame: pd.DataFrame, cfg: PipelineConfig) -> list[Finding]:
    if dataset not in WORK_ORDER_DATASETS:
        return []
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0]
    keys = _keys(frame, spec)

    created = frame["created_date"].tolist()
    started = frame["started_date"].tolist()
    completed = frame["completed_date"].tolist()
    completed_raw = frame["completed_date__raw"].tolist()
    statuses = frame["status"].tolist()

    for position in range(len(frame)):
        create_dt, start_dt, close_dt = created[position], started[position], completed[position]
        if not is_missing(create_dt) and not is_missing(close_dt) and close_dt < create_dt:
            findings.append(
                _finding("CON-001", dataset, source_system, keys[position], "completed_date",
                         message=f"Completed {close_dt} before created {create_dt}", observed=str(close_dt),
                         expected=f">= {create_dt}")
            )
        if not is_missing(start_dt) and not is_missing(close_dt) and close_dt < start_dt:
            findings.append(
                _finding("CON-002", dataset, source_system, keys[position], "completed_date",
                         message=f"Completed {close_dt} before started {start_dt}", observed=str(close_dt),
                         expected=f">= {start_dt}")
            )
        status = statuses[position]
        if status == "COMPLETED" and is_missing(completed_raw[position]):
            findings.append(
                _finding("CON-003", dataset, source_system, keys[position], "status",
                         message="Status is COMPLETED but no completion date is recorded",
                         observed=status, expected="completion date present")
            )
        elif status in {"OPEN", "IN_PROGRESS", "ON_HOLD"} and not is_missing(close_dt):
            findings.append(
                _finding("CON-003", dataset, source_system, keys[position], "status",
                         message=f"Status is {status} but a completion date is recorded",
                         observed=str(close_dt), expected="completion date empty")
            )
    return findings


def _check_timeliness(dataset: str, spec: TableSpec, frame: pd.DataFrame, cfg: PipelineConfig, sd: StandardizedData) -> list[Finding]:
    if dataset not in EQUIPMENT_DATASETS or "last_updated" not in spec.dates or frame.empty:
        return []
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0]
    keys = _keys(frame, spec)
    cutoff = sd.window_end - dt.timedelta(days=int(cfg.thresholds["stale_days"]))
    for position, value in enumerate(frame["last_updated"].tolist()):
        if is_missing(value):
            continue
        if value < cutoff:
            findings.append(
                _finding("TML-001", dataset, source_system, keys[position], "last_updated",
                         message=f"Last synchronized {value}, before the {cutoff} retention window",
                         observed=str(value), expected=f">= {cutoff.isoformat()}")
            )
    return findings


def _log_fence(values: Iterable[float], factor: float) -> float | None:
    positive = np.asarray([value for value in values if value is not None and not pd.isna(value) and value > 0], dtype=float)
    if len(positive) < 20:
        return None
    logs = np.log1p(positive)
    q1, q3 = np.quantile(logs, [0.25, 0.75])
    iqr = q3 - q1
    return float(np.expm1(q3 + factor * iqr))


def _check_outliers(dataset: str, spec: TableSpec, frame: pd.DataFrame, cfg: PipelineConfig) -> list[Finding]:
    if dataset not in WORK_ORDER_DATASETS or frame.empty:
        return []
    findings: list[Finding] = []
    source_system = frame["source_system"].iloc[0]
    keys = _keys(frame, spec)
    factor = float(cfg.thresholds["outlier_iqr_factor"])

    cost_fence = _log_fence(frame["cost"].tolist(), factor) or 0.0
    cost_floor = float(cfg.thresholds.get("cost_outlier_floor", 25_000))
    cost_threshold = max(cost_fence, cost_floor)
    for position, value in enumerate(frame["cost"].tolist()):
        if is_missing(value) or value <= 0:
            continue
        if value >= cost_threshold:
            findings.append(
                _finding("OUT-001", dataset, source_system, keys[position], "cost",
                         message=f"Cost {value:,.0f} exceeds the outlier threshold {cost_threshold:,.0f}",
                         observed=value, expected=f"<= {cost_threshold:,.0f}",
                         suggested_fix="Validate against the invoice and correct the cost allocation")
            )

    downtime_threshold = float(cfg.thresholds.get("downtime_outlier_hours", 336))
    for position, value in enumerate(frame["downtime_hours"].tolist()):
        if is_missing(value) or value <= 0:
            continue
        if value > downtime_threshold:
            findings.append(
                _finding("OUT-002", dataset, source_system, keys[position], "downtime_hours",
                         message=f"Downtime {value:g} h exceeds the plausible ceiling {downtime_threshold:g} h",
                         observed=value, expected=f"<= {downtime_threshold:g}")
            )
    return findings


def _quality_scores(frames: dict[str, pd.DataFrame], findings: list[Finding]) -> list[DataQualityScore]:
    scores: list[DataQualityScore] = []
    for dataset, frame in frames.items():
        spec = TABLE_SPECS[dataset]
        row_count = max(len(frame), 1)
        dataset_findings = [finding for finding in findings if finding.dataset == dataset]
        severity_counts = Counter(finding.severity.value for finding in dataset_findings)

        missing = sum(1 for finding in dataset_findings if finding.rule_id == "CMP-001")
        invalid = sum(
            1 for finding in dataset_findings
            if finding.rule_id in {"FMT-001", "FMT-002", "FMT-003", "DOM-001", "RNG-001", "RNG-002", "RNG-003"}
        )
        duplicates = sum(1 for finding in dataset_findings if finding.rule_id == "UNQ-001")
        consistency = sum(1 for finding in dataset_findings if finding.rule_id.startswith("CON-"))
        integrity = sum(1 for finding in dataset_findings if finding.rule_id.startswith("REF-"))

        required_cells = max(row_count * len(spec.required), 1)
        validated_fields = (
            len(spec.dates)
            + len(spec.numbers)
            + len(spec.enums)
            + len(spec.tags)
            + (1 if "failure_code" in spec.fields else 0)
        )
        validated_cells = max(row_count * max(validated_fields, 1), 1)

        completeness = clamp(1 - missing / required_cells)
        validity = clamp(1 - invalid / validated_cells)
        uniqueness = clamp(1 - duplicates / row_count)
        consistency_score = clamp(1 - consistency / row_count)
        integrity_score = clamp(1 - integrity / row_count)

        severity_weight = {"CRITICAL": 10, "HIGH": 5, "MEDIUM": 2, "LOW": 1}
        penalty = sum(severity_weight[finding.severity.value] for finding in dataset_findings)
        overall = 100 * (1 - min(penalty / (row_count * 10), 1.0))
        records_affected = len({finding.record_key for finding in dataset_findings if finding.record_key})

        scores.append(
            DataQualityScore(
                dataset=dataset,
                row_count=len(frame),
                completeness=completeness,
                validity=validity,
                uniqueness=uniqueness,
                consistency=consistency_score,
                integrity=integrity_score,
                overall=overall,
                findings_by_severity=dict(severity_counts),
                records_affected=records_affected,
            )
        )
    return scores


def run_validation(sd: StandardizedData, cfg: PipelineConfig) -> ValidationResult:
    master_tags = {str(tag) for tag in sd.golden["asset_id"].dropna()}
    library = sd.task_library.dropna(subset=["task_id"])
    task_ids = {str(task) for task in library["task_id"]}
    asset_type_by_tag = {
        str(tag): str(asset_type)
        for tag, asset_type in zip(sd.golden["asset_id"], sd.golden["asset_type"])
        if not is_missing(asset_type)
    }
    doc_asset_types = {doc.asset_type for doc in sd.scope_documents if doc.asset_type}

    findings: list[Finding] = []
    for dataset, frame in sd.frames().items():
        spec = TABLE_SPECS[dataset]
        findings.extend(_check_schema(dataset, spec, sd, frame))
        findings.extend(_check_completeness(dataset, spec, frame))
        findings.extend(_check_formats(dataset, spec, frame))
        findings.extend(_check_domain(dataset, spec, frame))
        findings.extend(_check_ranges(dataset, spec, frame, cfg, sd.window_end))
        findings.extend(_check_uniqueness(dataset, spec, frame))
        findings.extend(_check_integrity(dataset, spec, frame, master_tags, task_ids, asset_type_by_tag, doc_asset_types))
        findings.extend(_check_consistency(dataset, spec, frame, cfg))
        findings.extend(_check_timeliness(dataset, spec, frame, cfg, sd))
        findings.extend(_check_outliers(dataset, spec, frame, cfg))

    # de-duplicate identical findings produced by overlapping rules
    unique: dict[tuple[str, str, str, str, str], Finding] = {}
    for finding in findings:
        unique.setdefault(
            (finding.dataset, finding.rule_id, finding.record_key, finding.field, str(finding.observed)),
            finding,
        )
    findings = list(unique.values())

    rule_counts = dict(Counter(finding.rule_id for finding in findings))
    scores = _quality_scores(sd.frames(), findings)
    LOGGER.info(
        "Validation produced %d findings (%s) across %d datasets",
        len(findings),
        ", ".join(f"{severity}:{count}" for severity, count in Counter(f.severity.value for f in findings).most_common()),
        len(sd.frames()),
    )
    return ValidationResult(findings=findings, scores=scores, rule_counts=rule_counts)
