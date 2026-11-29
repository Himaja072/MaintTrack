"""End-to-end tests for generation, ingestion, standardisation and validation."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from maintrack.data.synth import generate_dataset
from maintrack.standardize.values import TAG_PATTERN


def test_generation_is_deterministic(config):
    first = generate_dataset(config)
    second = generate_dataset(config)
    assert len(first.work_orders) == len(second.work_orders)
    assert first.work_orders["wo_number"].tolist() == second.work_orders["wo_number"].tolist()
    assert len(first.ground_truth["defects"]) == len(second.ground_truth["defects"])


def test_generation_injects_labelled_defects(config):
    dataset = generate_dataset(config)
    defects = dataset.ground_truth["defects"]
    assert len(defects) >= 50
    for defect in defects:
        assert {"dataset", "record_key", "defect_type"} <= set(defect)
    assert len(dataset.scope_docs) == 9


def test_ingestion_profiles_every_source(pipeline):
    profiles = pipeline.bundle.ingest.profiles
    assert len(profiles) == 7
    assert all(profile.row_count > 0 for profile in profiles)
    assert all(profile.column_count > 0 for profile in profiles)
    assert {profile.dataset for profile in profiles} == {
        "asset_register",
        "site_lookup",
        "cmms_equipment",
        "cmms_work_orders",
        "legacy_work_orders",
        "pm_plan",
        "scope_task_library",
    }


def test_scope_documents_parsed(pipeline):
    standardized = pipeline.bundle.standardized
    assert len(standardized.scope_documents) == 9
    assert len(standardized.task_library) >= 30


def test_golden_asset_master_is_unique_and_normalised(pipeline):
    golden = pipeline.bundle.standardized.golden
    assert golden["asset_id"].is_unique
    assert golden["asset_id"].map(lambda tag: bool(TAG_PATTERN.match(str(tag)))).all()
    assert set(golden["criticality"].dropna()) <= {"A", "B", "C", "D"}
    assert golden["in_register"].sum() > 100
    assert golden["in_cmms"].sum() > 100


def test_work_orders_are_typed_and_flagged(pipeline):
    work_orders = pipeline.bundle.standardized.work_orders_cmms
    created = work_orders["created_date"].dropna()
    assert created.map(lambda value: isinstance(value, dt.date)).all()
    assert pd.api.types.is_numeric_dtype(work_orders["cost"])
    assert set(work_orders["record_status"].unique()) <= {"VALID", "QUARANTINED"}
    assert work_orders["record_status"].eq("VALID").sum() > 1000


def test_validation_scores_are_bounded(pipeline):
    validation = pipeline.bundle.validation
    assert len(validation.scores) == 6
    for score in validation.scores:
        assert 0 <= score.overall <= 100
        assert score.grade in {"A", "B", "C", "D", "F"}
    assert 0 <= pipeline.bundle.overall_quality() <= 100


def test_findings_are_well_formed(pipeline):
    findings = pipeline.bundle.findings
    assert len(findings) >= 50
    for finding in findings:
        assert finding.severity.value in {"CRITICAL", "HIGH", "MEDIUM", "LOW"}
        assert finding.rule_id
        assert finding.message
        assert finding.suggested_fix


def test_quarantine_excludes_records_from_analytics(pipeline):
    quarantine = pipeline.bundle.quarantine
    assert sum(quarantine.values()) > 0
    assert quarantine["cmms_work_orders"] > 0
    work_orders = pipeline.bundle.standardized.work_orders_cmms
    quarantined = work_orders[work_orders["record_status"] == "QUARANTINED"]
    assert len(quarantined) == quarantine["cmms_work_orders"]


def test_detection_recovers_injected_defects(pipeline):
    detection = pipeline.bundle.detection
    assert detection.true_positives + detection.false_negatives >= 50
    assert detection.precision >= 0.9
    assert detection.recall >= 0.9
    assert detection.f1 >= 0.9


@pytest.mark.parametrize("dataset", ["asset_register", "cmms_work_orders"])
def test_remediations_are_logged(pipeline, dataset):
    actions = [item for item in pipeline.bundle.standardized.remediations if item.dataset == dataset]
    assert actions
    assert all(action.before is not None or action.after is not None for action in actions)
