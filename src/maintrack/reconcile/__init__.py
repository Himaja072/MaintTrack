"""Cross-source reconciliation: register vs CMMS, legacy vs CMMS, plan vs scope."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from ..config import PipelineConfig
from ..models import Finding, ReconciliationSummary, Severity
from ..standardize import StandardizedData
from ..standardize.values import is_missing
from ..utils import get_logger
from ..validate.rules import DEFAULT_SUGGESTED_FIX, RULE_BY_ID

LOGGER = get_logger("reconcile")

ASSET_COMPARE_FIELDS = ("criticality", "status", "manufacturer", "install_date")
WO_COMPARE_FIELDS = ("status", "cost", "completed_date")
DATE_FIELDS = {"install_date", "completed_date"}


@dataclass
class ReconciliationResult:
    checks: list[ReconciliationSummary] = field(default_factory=list)
    details: dict[str, pd.DataFrame] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    def frame(self) -> pd.DataFrame:
        if not self.details:
            return pd.DataFrame(
                columns=["check_id", "check_name", "record_key", "field", "issue", "left_value", "right_value", "severity"]
            )
        return pd.concat(self.details.values(), ignore_index=True)

    def summary_frame(self) -> pd.DataFrame:
        return pd.DataFrame([check.to_dict() for check in self.checks])


def _finding(
    rule_id: str,
    record_key: str,
    field_name: str,
    message: str,
    observed: Any,
    expected: Any,
    suggested_fix: str = "",
) -> Finding:
    rule = RULE_BY_ID[rule_id]
    return Finding(
        dataset="asset_reconciliation" if rule_id in {"REC-001", "REC-002", "REC-003"} else (
            "wo_reconciliation" if rule_id in {"REC-004", "REC-005"} else "pm_reconciliation"
        ),
        rule_id=rule_id,
        category=rule.category,
        severity=rule.severity,
        message=message,
        record_key=record_key,
        field=field_name,
        observed=observed,
        expected=expected,
        suggested_fix=suggested_fix or DEFAULT_SUGGESTED_FIX.get(rule_id, ""),
        source_system="RECONCILIATION",
    )


def _differ(field_name: str, left: Any, right: Any) -> bool:
    if is_missing(left) or is_missing(right):
        return False
    if field_name in DATE_FIELDS:
        return left != right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return abs(float(left) - float(right)) > 0.01
    return str(left).strip().lower() != str(right).strip().lower()


def _unique_by_tag(frame: pd.DataFrame) -> pd.DataFrame:
    subset = frame[frame["asset_id"].notna()].copy()
    subset["asset_id"] = subset["asset_id"].astype(str)
    return subset.drop_duplicates(subset=["asset_id"], keep="first")


def _unique_by_key(frame: pd.DataFrame, key: str) -> pd.DataFrame:
    subset = frame[frame[key].notna()].copy()
    subset[key] = subset[key].astype(str)
    return subset.drop_duplicates(subset=[key], keep="first")


def reconcile_assets(sd: StandardizedData, result: ReconciliationResult) -> None:
    register = _unique_by_tag(sd.register)
    cmms = _unique_by_tag(sd.equipment_cmms)
    left_tags = set(register["asset_id"])
    right_tags = set(cmms["asset_id"])
    only_register = sorted(left_tags - right_tags)
    only_cmms = sorted(right_tags - left_tags)
    matched = sorted(left_tags & right_tags)

    detail_rows: list[dict[str, Any]] = []
    for tag in only_register:
        result.findings.append(
            _finding("REC-001", tag, "asset_id",
                     f"Asset '{tag}' exists in the engineering register but not in the CMMS",
                     observed="REGISTER only", expected="present in both systems",
                     suggested_fix="Load the asset into the CMMS or archive the register record")
        )
        detail_rows.append({
            "check_id": "REC-001", "check_name": "Asset missing from CMMS", "record_key": tag,
            "field": "asset_id", "issue": "register_only", "left_value": "REGISTER",
            "right_value": "", "severity": "HIGH",
        })
    for tag in only_cmms:
        result.findings.append(
            _finding("REC-002", tag, "asset_id",
                     f"Asset '{tag}' exists in the CMMS but not in the engineering register",
                     observed="CMMS only", expected="present in both systems",
                     suggested_fix="Raise a register change request for the asset")
        )
        detail_rows.append({
            "check_id": "REC-002", "check_name": "Asset missing from register", "record_key": tag,
            "field": "asset_id", "issue": "cmms_only", "left_value": "", "right_value": "CMMS",
            "severity": "HIGH",
        })

    left_index = register.set_index("asset_id")
    right_index = cmms.set_index("asset_id")
    conflicting_assets: set[str] = set()
    for tag in matched:
        left_row = left_index.loc[tag]
        right_row = right_index.loc[tag]
        for field_name in ASSET_COMPARE_FIELDS:
            left_value = left_row.get(field_name)
            right_value = right_row.get(field_name)
            if not _differ(field_name, left_value, right_value):
                continue
            conflicting_assets.add(tag)
            result.findings.append(
                _finding("REC-003", tag, field_name,
                         f"'{tag}' has conflicting {field_name.replace('_', ' ')}: "
                         f"register={left_value} vs CMMS={right_value}",
                         observed=str(right_value), expected=str(left_value),
                         suggested_fix="Agree the authoritative value and align both systems")
            )
            detail_rows.append({
                "check_id": "REC-003", "check_name": "Asset attribute conflict", "record_key": tag,
                "field": field_name, "issue": "value_conflict", "left_value": str(left_value),
                "right_value": str(right_value), "severity": "MEDIUM",
            })

    result.checks.append(
        ReconciliationSummary(
            check_id="REC-AST",
            name="Asset register vs CMMS",
            left_source="asset_register",
            right_source="cmms_equipment",
            description="Assets present in one system only, and conflicting core attributes",
            left_count=len(left_tags),
            right_count=len(right_tags),
            matched=len(matched),
            left_only=len(only_register),
            right_only=len(only_cmms),
            conflicts=len(conflicting_assets),
            severity=Severity.HIGH,
            match_rate=(len(matched) / max(len(left_tags), len(right_tags), 1)),
            basis="matched / largest source",
        )
    )
    result.details["assets"] = pd.DataFrame(detail_rows)


def reconcile_work_orders(sd: StandardizedData, result: ReconciliationResult) -> None:
    cmms = _unique_by_key(sd.work_orders_cmms, "wo_id")
    legacy = _unique_by_key(sd.work_orders_legacy, "wo_id")
    left_ids = set(legacy["wo_id"])
    right_ids = set(cmms["wo_id"])
    only_legacy = sorted(left_ids - right_ids)
    only_cmms = sorted(right_ids - left_ids)
    matched = sorted(left_ids & right_ids)

    detail_rows: list[dict[str, Any]] = []
    for wo_id in only_legacy:
        result.findings.append(
            _finding("REC-004", wo_id, "wo_id",
                     f"Work order '{wo_id}' exists in the legacy export but was not migrated to the CMMS",
                     observed="LEGACY only", expected="migrated to CMMS",
                     suggested_fix="Recover the record from the legacy system and re-run the migration")
        )
        detail_rows.append({
            "check_id": "REC-004", "check_name": "Work order missing from CMMS", "record_key": wo_id,
            "field": "wo_id", "issue": "legacy_only", "left_value": "LEGACY", "right_value": "",
            "severity": "CRITICAL",
        })

    left_index = legacy.set_index("wo_id")
    right_index = cmms.set_index("wo_id")
    conflicting_wos: set[str] = set()
    for wo_id in matched:
        left_row = left_index.loc[wo_id]
        right_row = right_index.loc[wo_id]
        for field_name in WO_COMPARE_FIELDS:
            left_value = left_row.get(field_name)
            right_value = right_row.get(field_name)
            if not _differ(field_name, left_value, right_value):
                continue
            conflicting_wos.add(wo_id)
            result.findings.append(
                _finding("REC-005", wo_id, field_name,
                         f"'{wo_id}' has conflicting {field_name.replace('_', ' ')}: "
                         f"legacy={left_value} vs CMMS={right_value}",
                         observed=str(right_value), expected=str(left_value),
                         suggested_fix="Confirm which system holds the post-migration truth and correct the other")
            )
            detail_rows.append({
                "check_id": "REC-005", "check_name": "Work-order attribute conflict", "record_key": wo_id,
                "field": field_name, "issue": "value_conflict", "left_value": str(left_value),
                "right_value": str(right_value), "severity": "MEDIUM",
            })

    result.checks.append(
        ReconciliationSummary(
            check_id="REC-WO",
            name="Legacy export vs CMMS work orders",
            left_source="legacy_work_orders",
            right_source="cmms_work_orders",
            description="Work orders lost in migration and attributes that changed during migration",
            left_count=len(left_ids),
            right_count=len(right_ids),
            matched=len(matched),
            left_only=len(only_legacy),
            right_only=len(only_cmms),
            conflicts=len(conflicting_wos),
            severity=Severity.CRITICAL,
            match_rate=(len(matched) / max(len(left_ids), 1)),
            basis="matched / legacy records (migration completeness)",
        )
    )
    result.details["work_orders"] = pd.DataFrame(detail_rows)


def reconcile_preventive_scope(sd: StandardizedData, result: ReconciliationResult) -> None:
    library = sd.task_library.dropna(subset=["task_id"]).drop_duplicates(subset=["task_id"], keep="first")
    library_freq = {
        str(task): str(freq)
        for task, freq in zip(library["task_id"], library["frequency"])
        if not is_missing(freq)
    }
    doc_revisions: dict[str, set[str]] = {}
    for document in sd.scope_documents:
        if document.asset_type:
            doc_revisions.setdefault(document.asset_type, set()).add(document.revision)

    plan = sd.pm_plan.dropna(subset=["task_id"])
    detail_rows: list[dict[str, Any]] = []

    frequency_conflicts = 0
    for task_id, group in plan.groupby("task_id", dropna=True):
        plan_freq = Counter(str(value) for value in group["frequency"].dropna())
        if not plan_freq or str(task_id) not in library_freq:
            continue
        planned = plan_freq.most_common(1)[0][0]
        documented = library_freq[str(task_id)]
        if planned != documented:
            frequency_conflicts += 1
            result.findings.append(
                _finding("REC-006", str(task_id), "frequency",
                         f"PM plan runs '{task_id}' {planned.lower()} but the controlled scope specifies {documented.lower()}",
                         observed=planned, expected=documented,
                         suggested_fix="Align the PM plan interval with the controlled scope document")
            )
            detail_rows.append({
                "check_id": "REC-006", "check_name": "PM frequency conflict", "record_key": str(task_id),
                "field": "frequency", "issue": "value_conflict", "left_value": documented,
                "right_value": planned, "severity": "HIGH",
            })

    revision_conflicts = 0
    asset_type_by_tag = {
        str(tag): str(asset_type)
        for tag, asset_type in zip(sd.golden["asset_id"], sd.golden["asset_type"])
        if not is_missing(asset_type)
    }
    plan_with_type = plan.assign(
        asset_type=plan["asset_id"].map(lambda tag: asset_type_by_tag.get(str(tag)))
    )
    for asset_type, group in plan_with_type.dropna(subset=["asset_type"]).groupby("asset_type"):
        planned_revs = {str(value) for value in group["scope_revision"].dropna()}
        documented = doc_revisions.get(str(asset_type), set())
        if not documented or not planned_revs:
            continue
        if not planned_revs <= documented:
            revision_conflicts += 1
            result.findings.append(
                _finding("REC-007", str(asset_type), "scope_revision",
                         f"{asset_type} PM plan was built from revision {sorted(planned_revs)} "
                         f"but the controlled document is revision {sorted(documented)}",
                         observed=sorted(planned_revs), expected=sorted(documented),
                         suggested_fix="Rebuild the PM plan from the current controlled revision")
            )
            detail_rows.append({
                "check_id": "REC-007", "check_name": "Scope revision conflict", "record_key": str(asset_type),
                "field": "scope_revision", "issue": "revision_mismatch",
                "left_value": ",".join(sorted(documented)), "right_value": ",".join(sorted(planned_revs)),
                "severity": "MEDIUM",
            })

    coverage_gaps = 0
    planned_types = {value for value in plan_with_type["asset_type"].dropna().astype(str)}
    for asset_type in sorted(planned_types):
        if asset_type in doc_revisions:
            continue
        coverage_gaps += 1
        result.findings.append(
            _finding("REC-008", asset_type, "asset_type",
                     f"{asset_type} has preventive work in the plan but no controlled O&M scope document",
                     observed="no scope document", expected="controlled scope document",
                     suggested_fix="Publish an O&M scope document for this asset class")
        )
        detail_rows.append({
            "check_id": "REC-008", "check_name": "Scope coverage gap", "record_key": asset_type,
            "field": "asset_type", "issue": "missing_document", "left_value": "document present",
            "right_value": "no document", "severity": "HIGH",
        })

    result.checks.append(
        ReconciliationSummary(
            check_id="REC-PM",
            name="PM plan vs controlled scope documents",
            left_source="scope_docs",
            right_source="pm_plan",
            description="Task frequencies, document revisions and asset classes without a scope document",
            left_count=len(library_freq),
            right_count=len(plan["task_id"].dropna().unique()),
            matched=len(set(library_freq) & set(plan["task_id"].dropna().astype(str))),
            left_only=len(set(library_freq) - set(plan["task_id"].dropna().astype(str))),
            right_only=len(set(plan["task_id"].dropna().astype(str)) - set(library_freq)),
            conflicts=frequency_conflicts + revision_conflicts + coverage_gaps,
            severity=Severity.HIGH,
            match_rate=(
                len(set(library_freq) & set(plan["task_id"].dropna().astype(str)))
                / max(len(set(plan["task_id"].dropna().astype(str))), 1)
            ),
            basis="planned tasks with a controlled task definition",
        )
    )
    result.details["preventive_scope"] = pd.DataFrame(detail_rows)


def reconcile_work_orders_to_assets(sd: StandardizedData, result: ReconciliationResult) -> None:
    """Summarize orphan references across work orders and the PM plan."""
    master = {str(tag) for tag in sd.golden["asset_id"].dropna()}
    detail_rows: list[dict[str, Any]] = []
    for dataset, frame in (("cmms_work_orders", sd.work_orders_cmms), ("pm_plan", sd.pm_plan)):
        tags = {str(tag) for tag in frame["asset_id"].dropna()}
        orphans = sorted(tags - master)
        for tag in orphans:
            count = int((frame["asset_id"].astype(str) == tag).sum())
            detail_rows.append({
                "check_id": "REF-001", "check_name": "Orphan asset reference", "record_key": tag,
                "field": "asset_id", "issue": f"{dataset}: {count} record(s)", "left_value": "asset master",
                "right_value": "unknown tag", "severity": "CRITICAL",
            })
    if detail_rows:
        result.details["orphans"] = pd.DataFrame(detail_rows)


def run_reconciliation(sd: StandardizedData, cfg: PipelineConfig) -> ReconciliationResult:
    result = ReconciliationResult()
    reconcile_assets(sd, result)
    reconcile_work_orders(sd, result)
    reconcile_preventive_scope(sd, result)
    reconcile_work_orders_to_assets(sd, result)
    LOGGER.info(
        "Reconciliation produced %d findings across %d checks",
        len(result.findings),
        len(result.checks),
    )
    return result
