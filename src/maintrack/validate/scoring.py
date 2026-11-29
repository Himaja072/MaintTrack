"""Detection scoring: compare emitted findings against labelled ground truth."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from ..models import Finding
from ..utils import safe_div
from .rules import SCORING_MAP

# Datasets whose injected defects are in scope for scoring. The legacy export is a
# derived copy of the CMMS, so its findings mirror the primary source and are excluded.
SCORED_DATASETS = {
    "asset_register",
    "cmms_equipment",
    "cmms_work_orders",
    "pm_plan",
    "asset_reconciliation",
    "wo_reconciliation",
    "pm_reconciliation",
}


@dataclass
class DetectionScore:
    """Precision / recall / F1 of the rule engine against injected defects."""

    true_positives: int = 0
    false_negatives: int = 0
    false_positives: int = 0
    by_defect: dict[str, dict[str, int]] = field(default_factory=dict)
    missed: list[dict[str, Any]] = field(default_factory=list)
    unexpected: list[dict[str, Any]] = field(default_factory=list)

    @property
    def precision(self) -> float:
        return safe_div(self.true_positives, self.true_positives + self.false_positives, 0.0)

    @property
    def recall(self) -> float:
        return safe_div(self.true_positives, self.true_positives + self.false_negatives, 0.0)

    @property
    def f1(self) -> float:
        precision, recall = self.precision, self.recall
        return safe_div(2 * precision * recall, precision + recall, 0.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "true_positives": self.true_positives,
            "false_negatives": self.false_negatives,
            "false_positives": self.false_positives,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "by_defect": self.by_defect,
            "missed": self.missed,
            "unexpected": self.unexpected,
        }


def _key(dataset: str, record_key: str, defect_type: str, field_name: str) -> tuple[str, str, str, str]:
    return (str(dataset), str(record_key), str(defect_type), str(field_name))


def evaluate_detection(findings: Iterable[Finding], ground_truth: dict[str, Any]) -> DetectionScore:
    """Score findings against ``ground_truth['defects']``.

    A defect counts as detected when at least one finding shares its dataset, record
    key, defect family and field. Findings in scored defect families that do not
    correspond to a labelled defect count as false positives.
    """
    truth = {
        _key(item["dataset"], item["record_key"], item["defect_type"], item.get("field", ""))
        for item in ground_truth.get("defects", [])
        if item["dataset"] in SCORED_DATASETS
    }

    detected: dict[tuple[str, str, str, str], list[Finding]] = {}
    for finding in findings:
        defect_type = SCORING_MAP.get(finding.rule_id)
        if not defect_type or finding.dataset not in SCORED_DATASETS:
            continue
        detected.setdefault(
            _key(finding.dataset, finding.record_key, defect_type, finding.field), []
        ).append(finding)

    true_positive_keys = truth & detected.keys()
    false_negative_keys = truth - detected.keys()
    false_positive_keys = detected.keys() - truth

    by_defect: dict[str, dict[str, int]] = {}
    for key in truth:
        bucket = by_defect.setdefault(key[2], {"tp": 0, "fn": 0, "fp": 0})
        bucket["tp" if key in true_positive_keys else "fn"] += 1
    for key in false_positive_keys:
        bucket = by_defect.setdefault(key[2], {"tp": 0, "fn": 0, "fp": 0})
        bucket["fp"] += 1

    return DetectionScore(
        true_positives=len(true_positive_keys),
        false_negatives=len(false_negative_keys),
        false_positives=len(false_positive_keys),
        by_defect=dict(sorted(by_defect.items())),
        missed=[
            {"dataset": key[0], "record_key": key[1], "defect_type": key[2], "field": key[3]}
            for key in sorted(false_negative_keys)
        ],
        unexpected=[
            {
                "dataset": key[0],
                "record_key": key[1],
                "defect_type": key[2],
                "field": key[3],
                "rule_ids": sorted({finding.rule_id for finding in detected[key]}),
            }
            for key in sorted(false_positive_keys)
        ],
    )
