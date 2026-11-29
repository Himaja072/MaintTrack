"""Core domain models shared across the MaintTrack pipeline."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """Finding severity, ordered from most to least urgent."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"

    @property
    def rank(self) -> int:
        return _SEVERITY_RANK[self]

    @property
    def weight(self) -> int:
        return _SEVERITY_WEIGHT[self]

    @classmethod
    def ordered(cls) -> tuple[Severity, ...]:
        return tuple(sorted(cls, key=lambda s: s.rank))


_SEVERITY_RANK = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.MEDIUM: 2, Severity.LOW: 3}
_SEVERITY_WEIGHT = {Severity.CRITICAL: 10, Severity.HIGH: 5, Severity.MEDIUM: 2, Severity.LOW: 1}


class Category(str, Enum):
    """Validation finding category, aligned with ISO 8000 data quality dimensions."""

    SCHEMA = "SCHEMA"
    COMPLETENESS = "COMPLETENESS"
    FORMAT = "FORMAT"
    DOMAIN = "DOMAIN"
    RANGE = "RANGE"
    UNIQUENESS = "UNIQUENESS"
    INTEGRITY = "INTEGRITY"
    CONSISTENCY = "CONSISTENCY"
    TIMELINESS = "TIMELINESS"
    OUTLIER = "OUTLIER"
    RECONCILIATION = "RECONCILIATION"


class FindingStatus(str, Enum):
    OPEN = "OPEN"
    AUTO_FIXED = "AUTO_FIXED"
    QUARANTINED = "QUARANTINED"
    ACCEPTED = "ACCEPTED"


@dataclass(frozen=True)
class Finding:
    """A single data-quality or reconciliation defect tied to one record."""

    dataset: str
    rule_id: str
    category: Category
    severity: Severity
    message: str
    record_key: str = ""
    field: str = ""
    observed: Any = None
    expected: Any = None
    auto_fixable: bool = False
    suggested_fix: str = ""
    source_system: str = ""
    status: FindingStatus = FindingStatus.OPEN

    @property
    def finding_id(self) -> str:
        raw = "|".join(
            str(part) for part in (self.dataset, self.rule_id, self.record_key, self.field, self.observed)
        )
        return "F-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10].upper()

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "dataset": self.dataset,
            "source_system": self.source_system,
            "rule_id": self.rule_id,
            "category": self.category.value,
            "severity": self.severity.value,
            "record_key": self.record_key,
            "field": self.field,
            "message": self.message,
            "observed": self.observed,
            "expected": self.expected,
            "auto_fixable": self.auto_fixable,
            "suggested_fix": self.suggested_fix,
            "status": self.status.value,
        }


@dataclass(frozen=True)
class DatasetProfile:
    """Structural profile of one ingested source table."""

    dataset: str
    source_system: str
    location: str
    row_count: int
    column_count: int
    columns: tuple[str, ...]
    null_ratio: float
    duplicate_rows: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "source_system": self.source_system,
            "location": self.location,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "columns": list(self.columns),
            "null_ratio": round(self.null_ratio, 4),
            "duplicate_rows": self.duplicate_rows,
        }


@dataclass
class DataQualityScore:
    """Composite quality score for one dataset (0-100, higher is better)."""

    dataset: str
    row_count: int
    completeness: float
    validity: float
    uniqueness: float
    consistency: float
    integrity: float
    overall: float
    findings_by_severity: dict[str, int] = field(default_factory=dict)
    records_affected: int = 0

    @property
    def grade(self) -> str:
        if self.overall >= 98:
            return "A"
        if self.overall >= 95:
            return "B"
        if self.overall >= 90:
            return "C"
        if self.overall >= 80:
            return "D"
        return "F"

    @property
    def affected_rate(self) -> float:
        return self.records_affected / self.row_count if self.row_count else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "row_count": self.row_count,
            "completeness": round(self.completeness, 4),
            "validity": round(self.validity, 4),
            "uniqueness": round(self.uniqueness, 4),
            "consistency": round(self.consistency, 4),
            "integrity": round(self.integrity, 4),
            "overall": round(self.overall, 2),
            "grade": self.grade,
            "records_affected": self.records_affected,
            "affected_rate": round(self.affected_rate, 4),
            "findings_by_severity": dict(self.findings_by_severity),
        }


@dataclass
class ReconciliationSummary:
    """Aggregate outcome of one cross-source reconciliation check."""

    check_id: str
    name: str
    left_source: str
    right_source: str
    description: str
    left_count: int
    right_count: int
    matched: int
    left_only: int
    right_only: int
    conflicts: int
    severity: Severity = Severity.MEDIUM
    match_rate: float = 0.0
    basis: str = "matched / (matched + left-only + right-only)"

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "name": self.name,
            "left_source": self.left_source,
            "right_source": self.right_source,
            "description": self.description,
            "left_count": self.left_count,
            "right_count": self.right_count,
            "matched": self.matched,
            "left_only": self.left_only,
            "right_only": self.right_only,
            "conflicts": self.conflicts,
            "match_rate": round(self.match_rate, 4),
            "basis": self.basis,
            "severity": self.severity.value,
        }


@dataclass
class RemediationAction:
    """A standardization or auto-fix action applied to a record."""

    dataset: str
    record_key: str
    field: str
    before: Any
    after: Any
    action: str
    rule_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "record_key": self.record_key,
            "field": self.field,
            "before": self.before,
            "after": self.after,
            "action": self.action,
            "rule_id": self.rule_id,
        }
