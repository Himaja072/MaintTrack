"""Tests for cross-source reconciliation and the SQL evidence pack."""

from __future__ import annotations

import pytest


def test_three_reconciliation_checks_run(pipeline):
    checks = pipeline.bundle.reconciliation.checks
    assert len(checks) == 3
    assert len({check.check_id for check in checks}) == 3
    for check in checks:
        assert 0.0 <= check.match_rate <= 1.0
        assert check.matched + check.left_only >= 0
        assert check.conflicts >= 0
        assert check.basis


def test_reconciliation_summary_columns(pipeline):
    frame = pipeline.bundle.reconciliation.summary_frame()
    expected = {
        "check_id", "name", "left_source", "right_source", "left_count", "right_count",
        "matched", "left_only", "right_only", "conflicts", "match_rate", "severity", "basis",
    }
    assert expected <= set(frame.columns)
    assert len(frame) == 3


def test_asset_discrepancies_match_sql(pipeline):
    checks = {check.check_id: check for check in pipeline.bundle.reconciliation.checks}
    assets = next(check for check in checks.values() if "asset" in check.name.lower())
    sql = pipeline.bundle.sql
    assert len(sql.get("asset_missing_in_cmms")) == assets.left_only
    assert len(sql.get("asset_missing_in_register")) == assets.right_only
    assert len(sql.get("asset_attribute_conflicts")) == assets.conflicts


def test_work_order_reconciliation_finds_migration_losses(pipeline):
    check = next(check for check in pipeline.bundle.reconciliation.checks if "work order" in check.name.lower())
    assert check.left_only > 0
    assert check.matched > 0
    assert len(pipeline.bundle.sql.get("legacy_work_orders_not_migrated")) == check.left_only


def test_orphan_work_orders_detected(pipeline):
    orphans = pipeline.bundle.sql.get("orphan_work_orders")
    assert not orphans.empty
    assert len(orphans) >= 1


def test_sql_queries_all_execute(pipeline):
    summary = pipeline.bundle.sql.summary()
    assert not summary.empty
    assert summary["rows_returned"].ge(0).all()
    assert (summary["status"] == "OK").all()
    assert summary["description"].str.len().gt(0).all()


def test_query_library_parses_metadata():
    from maintrack.reconcile.sql import default_query_dir, parse_query_library

    library = default_query_dir() / "reconciliation_queries.sql"
    queries = parse_query_library(library.read_text(encoding="utf-8"))
    assert len(queries) >= 10
    assert all(description for _, description, _ in queries)
    assert all(sql.upper().startswith(("SELECT", "WITH")) for _, _, sql in queries)


def test_reconciliation_findings_are_traceable(pipeline):
    findings = pipeline.bundle.reconciliation.findings
    assert findings
    for finding in findings:
        assert finding.rule_id.startswith("REC-")
        assert finding.record_key


@pytest.mark.parametrize(
    "query",
    [
        "duplicate_asset_records",
        "duplicate_work_order_ids",
        "pm_tasks_not_in_library",
        "pm_frequency_conflicts",
    ],
)
def test_integrity_queries_return_expected_rows(pipeline, query):
    assert not pipeline.bundle.sql.get(query).empty


def test_sql_cost_total_reconciles_with_kpi(pipeline):
    """The SQL evidence pack and the KPI layer must agree on validated spend."""
    sql_total = float(pipeline.bundle.sql.get("cost_by_asset_type")["total_cost"].sum())
    kpi_total = float(pipeline.bundle.analytics.kpis["total_cost"])
    assert sql_total == pytest.approx(kpi_total, abs=0.01)


def test_sql_queries_exclude_quarantined_records(pipeline):
    kpis = pipeline.bundle.analytics.kpis
    backlog = int(pipeline.bundle.sql.get("backlog_ageing")["count"].sum())
    assert backlog == kpis["backlog_count"]
    assert len(pipeline.bundle.sql.get("repeat_failures")) == kpis["repeat_failures"]


def test_every_query_runs(pipeline):
    for meta in pipeline.bundle.sql.meta:
        assert meta["status"] == "OK", meta


def test_uncoded_failure_kpi_is_consistent(pipeline):
    kpis = pipeline.bundle.analytics.kpis
    pareto_total = int(pipeline.bundle.analytics.failure_pareto["failures"].sum())
    assert kpis["uncoded_failures"] == kpis["failures"] - pareto_total
    assert kpis["uncoded_failures"] >= 0


def test_missing_query_library_raises_actionable_error(tmp_path):
    from maintrack.reconcile.sql import _resolve_query_dir

    with pytest.raises(FileNotFoundError, match="MAINTRACK_SQL_DIR"):
        _resolve_query_dir([tmp_path / "nowhere"])


def test_query_dir_env_override_is_honoured(tmp_path, monkeypatch):
    from maintrack.reconcile import sql as sql_module

    library = tmp_path / "library"
    library.mkdir()
    (library / "reconciliation_queries.sql").write_text("-- name: x\nSELECT 1;", encoding="utf-8")
    monkeypatch.setenv("MAINTRACK_SQL_DIR", str(library))
    assert sql_module.default_query_dir() == library
