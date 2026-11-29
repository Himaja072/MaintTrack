"""Validation package: rule engine, detection scoring and record quarantine."""

from __future__ import annotations

import pandas as pd

from ..models import Finding
from ..standardize import StandardizedData
from ..standardize.schema import TABLE_SPECS
from ..utils import get_logger
from .engine import ValidationResult, run_validation
from .scoring import DetectionScore, evaluate_detection

LOGGER = get_logger("validate")

# Findings that make a record unsafe for KPI calculation (wrong dates, impossible
# values, duplicates). Records carrying them are quarantined from analytics.
EXCLUSION_RULES = {
    "FMT-001", "RNG-001", "RNG-002", "OUT-001", "OUT-002",
    "CON-001", "CON-002", "UNQ-001",
}

__all__ = [
    "EXCLUSION_RULES",
    "DetectionScore",
    "ValidationResult",
    "apply_quarantine",
    "evaluate_detection",
    "run_validation",
]


def apply_quarantine(sd: StandardizedData, findings: list[Finding]) -> dict[str, int]:
    """Flag records with KPI-blocking defects as QUARANTINED; return counts per dataset."""
    keys = {
        (finding.dataset, finding.record_key)
        for finding in findings
        if finding.rule_id in EXCLUSION_RULES and finding.record_key
    }
    counts: dict[str, int] = {}
    for dataset, frame in sd.frames().items():
        spec = TABLE_SPECS[dataset]
        if not spec.key or spec.key not in frame or frame.empty:
            continue
        mask = pd.Series(
            [(dataset, str(key)) in keys for key in frame[spec.key]],
            index=frame.index,
        )
        frame.loc[mask, "record_status"] = "QUARANTINED"
        counts[dataset] = int(mask.sum())
    total = sum(counts.values())
    if total:
        LOGGER.info("Quarantined %d records from KPI calculation: %s", total, counts)
    return counts
