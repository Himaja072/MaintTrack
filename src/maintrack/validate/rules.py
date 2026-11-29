"""Validation rule registry: identifiers, categories, severities and scoring map."""

from __future__ import annotations

from dataclasses import dataclass

from ..models import Category, Severity


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str
    category: Category
    severity: Severity
    description: str
    dimension: str


RULES: tuple[Rule, ...] = (
    Rule("SCH-001", "Required column missing", Category.SCHEMA, Severity.CRITICAL,
         "A column required by the canonical schema is absent from the source extract.", "completeness"),
    Rule("SCH-002", "Unmapped source column", Category.SCHEMA, Severity.LOW,
         "A source column could not be mapped to the canonical schema and was retained for audit only.", "completeness"),
    Rule("CMP-001", "Required value missing", Category.COMPLETENESS, Severity.HIGH,
         "A field defined as mandatory for the dataset is null or blank.", "completeness"),
    Rule("CMP-002", "Failure code missing on corrective work", Category.COMPLETENESS, Severity.HIGH,
         "Corrective and emergency work orders must carry a failure code for reliability analysis.", "completeness"),
    Rule("FMT-001", "Unparseable date", Category.FORMAT, Severity.HIGH,
         "A date value does not resolve to a valid calendar date under any supported convention.", "validity"),
    Rule("FMT-002", "Invalid asset tag format", Category.FORMAT, Severity.HIGH,
         "An asset tag does not conform to the PREFIX-NNN convention, even after normalization.", "validity"),
    Rule("FMT-003", "Non-numeric value in numeric field", Category.FORMAT, Severity.MEDIUM,
         "A numeric field contains text that cannot be interpreted as a number, even with units.", "validity"),
    Rule("DOM-001", "Value outside controlled vocabulary", Category.DOMAIN, Severity.MEDIUM,
         "A coded field carries a value that is not part of the approved vocabulary.", "validity"),
    Rule("RNG-001", "Negative value in non-negative field", Category.RANGE, Severity.HIGH,
         "Hours, downtime and cost must not be negative.", "validity"),
    Rule("RNG-002", "Value above operational maximum", Category.RANGE, Severity.MEDIUM,
         "A value exceeds the configured operational ceiling and is implausible for a single work order.", "validity"),
    Rule("RNG-003", "Install date before plausible minimum", Category.RANGE, Severity.MEDIUM,
         "The installation date predates the configured minimum year for the estate.", "validity"),
    Rule("RNG-004", "Completion date in the future", Category.RANGE, Severity.HIGH,
         "A completion date lies beyond the data cut-off, indicating a typo or clock error.", "consistency"),
    Rule("UNQ-001", "Duplicate primary key", Category.UNIQUENESS, Severity.CRITICAL,
         "The dataset key occurs more than once, which breaks joins and inflates counts.", "uniqueness"),
    Rule("UNQ-002", "Duplicate asset record", Category.UNIQUENESS, Severity.HIGH,
         "The same asset appears multiple times after tag normalization.", "uniqueness"),
    Rule("REF-001", "Orphan asset reference", Category.INTEGRITY, Severity.CRITICAL,
         "A work order or PM task references an asset that does not exist in the reconciled asset master.", "integrity"),
    Rule("REF-002", "Unknown preventive task reference", Category.INTEGRITY, Severity.HIGH,
         "The PM plan references a task identifier that is absent from the controlled task library.", "integrity"),
    Rule("CON-001", "Completion before creation", Category.CONSISTENCY, Severity.CRITICAL,
         "The completion date precedes the work-order creation date.", "consistency"),
    Rule("CON-002", "Completion before start", Category.CONSISTENCY, Severity.HIGH,
         "The completion date precedes the start date.", "consistency"),
    Rule("CON-003", "Status and completion date disagree", Category.CONSISTENCY, Severity.HIGH,
         "A work order marked complete has no completion date, or an open order already has one.", "consistency"),
    Rule("TML-001", "Stale asset record", Category.TIMELINESS, Severity.MEDIUM,
         "The asset record has not been synchronized within the configured retention window.", "timeliness"),
    Rule("OUT-001", "Cost outlier", Category.OUTLIER, Severity.MEDIUM,
         "Work-order cost exceeds the log-scale Tukey fence and the materiality floor.", "validity"),
    Rule("OUT-002", "Downtime outlier", Category.OUTLIER, Severity.MEDIUM,
         "Reported downtime exceeds the plausible ceiling for a single work order.", "validity"),
    Rule("REC-001", "Asset missing from CMMS", Category.RECONCILIATION, Severity.HIGH,
         "The engineering register lists an asset that the CMMS does not contain.", "integrity"),
    Rule("REC-002", "Asset missing from register", Category.RECONCILIATION, Severity.HIGH,
         "The CMMS contains an asset that is absent from the engineering register.", "integrity"),
    Rule("REC-003", "Asset attribute conflict", Category.RECONCILIATION, Severity.MEDIUM,
         "The register and CMMS disagree on a core asset attribute.", "consistency"),
    Rule("REC-004", "Work order missing from CMMS", Category.RECONCILIATION, Severity.CRITICAL,
         "The legacy export contains a work order that was not migrated into the CMMS.", "integrity"),
    Rule("REC-005", "Work-order attribute conflict", Category.RECONCILIATION, Severity.MEDIUM,
         "The legacy export and CMMS disagree on a migrated work-order attribute.", "consistency"),
    Rule("REC-006", "PM frequency conflict", Category.RECONCILIATION, Severity.HIGH,
         "The CMMS PM plan frequency differs from the controlled scope document.", "consistency"),
    Rule("REC-007", "Scope revision conflict", Category.RECONCILIATION, Severity.MEDIUM,
         "The PM plan was built from a different scope document revision than the current controlled copy.", "consistency"),
    Rule("REC-008", "Scope coverage gap", Category.RECONCILIATION, Severity.HIGH,
         "An asset class has a PM plan but no controlled O&M scope document.", "completeness"),
)

RULE_BY_ID: dict[str, Rule] = {rule.rule_id: rule for rule in RULES}

# Only these rules participate in detection scoring against the labelled ground truth.
SCORING_MAP: dict[str, str] = {
    "CMP-001": "missing_required_value",
    "CMP-002": "missing_required_value",
    "FMT-001": "unparseable_date",
    "FMT-002": "invalid_tag_format",
    "DOM-001": "invalid_enum_value",
    "RNG-001": "negative_value",
    "RNG-004": "future_date",
    "UNQ-001": "duplicate_work_order_id",
    "UNQ-002": "duplicate_asset_record",
    "REF-001": "orphan_asset_reference",
    "REF-002": "unknown_task_reference",
    "CON-001": "completion_before_creation",
    "CON-002": "completion_before_creation",
    "OUT-001": "cost_outlier",
    "OUT-002": "downtime_outlier",
    "REC-001": "asset_missing_in_cmms",
    "REC-002": "asset_missing_in_register",
    "REC-003": "asset_field_conflict",
    "REC-004": "wo_missing_in_cmms",
    "REC-005": "wo_field_conflict",
    "REC-006": "pm_frequency_mismatch",
    "REC-007": "scope_revision_mismatch",
    "REC-008": "scope_coverage_gap",
}


DEFAULT_SUGGESTED_FIX: dict[str, str] = {
    "SCH-001": "Obtain a complete extract or add the missing column to the source query",
    "SCH-002": "Confirm whether the column is needed; map it or exclude it from the extract",
    "CMP-001": "Populate the mandatory field from the source system or a controlled reference",
    "CMP-002": "Record the failure code when closing corrective work",
    "FMT-001": "Correct the date to ISO 8601 (YYYY-MM-DD)",
    "FMT-002": "Re-key the tag to the PREFIX-NNN convention",
    "FMT-003": "Remove units or text and store a numeric value",
    "DOM-001": "Map the value to the approved controlled vocabulary",
    "RNG-001": "Correct the negative value or move the credit to a separate field",
    "RNG-002": "Validate the value against the work order and correct or split it",
    "RNG-003": "Confirm the installation date with engineering",
    "RNG-004": "Correct the completion date to the actual close date",
    "UNQ-001": "Merge or retire the duplicate record and enforce the key",
    "UNQ-002": "Merge the duplicate asset records and keep one authoritative row",
    "REF-001": "Create the asset or correct the tag on the record",
    "REF-002": "Add the task to the controlled library or correct the reference",
    "CON-001": "Re-key the completion date so it follows the creation date",
    "CON-002": "Re-key the completion or start date so the sequence is logical",
    "CON-003": "Align the status with the completion date",
    "TML-001": "Re-synchronise the record and set a refresh SLA",
    "OUT-001": "Validate the cost against the work order and correct or split it",
    "OUT-002": "Validate the downtime against the work order and correct or split it",
    "REC-001": "Load the asset into the CMMS or archive the register record",
    "REC-002": "Raise a register change request for the asset",
    "REC-003": "Agree the authoritative value and align both systems",
    "REC-004": "Recover the record from the legacy system and re-run the migration",
    "REC-005": "Confirm the post-migration truth and correct the other system",
    "REC-006": "Align the PM plan interval with the controlled scope document",
    "REC-007": "Rebuild the PM plan from the current controlled revision",
    "REC-008": "Publish an O&M scope document for this asset class",
}
