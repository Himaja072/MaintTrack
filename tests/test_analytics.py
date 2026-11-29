"""Tests for reliability, bottleneck and task-selection analytics."""

from __future__ import annotations

import pytest


def test_kpis_are_consistent(pipeline):
    kpis = pipeline.bundle.analytics.kpis
    assert kpis["assets_total"] > 0
    assert kpis["work_orders_total"] > 0
    assert 0 <= kpis["availability"] <= 1
    assert kpis["mtbf_hours"] >= 0
    assert kpis["mttr_hours"] >= 0
    assert 0 <= kpis["pm_compliance"] <= 1
    assert kpis["backlog_count"] >= 0
    assert kpis["excluded_cost"] >= 0


def test_reliability_by_asset(pipeline):
    frame = pipeline.bundle.analytics.reliability_by_asset
    assert frame["asset_id"].is_unique
    assert frame["availability"].dropna().between(0, 1).all()
    assert (frame["failures"] >= 0).all()


def test_failure_pareto_is_monotonic(pipeline):
    pareto = pipeline.bundle.analytics.failure_pareto
    assert not pareto.empty
    shares = pareto["cumulative_share"].tolist()
    assert shares == sorted(shares)
    assert pytest.approx(shares[-1], abs=1e-6) == 1.0


def test_backlog_pivot_totals_match_kpis(pipeline):
    pivot = pipeline.bundle.analytics.backlog_pivot
    assert not pivot.empty
    assert int(pivot["Total"].sum()) == pipeline.bundle.analytics.kpis["backlog_count"]


def test_task_coverage_is_exhaustive(pipeline):
    selection = pipeline.bundle.analytics.task_selection
    coverage = pipeline.bundle.analytics.coverage_summary
    assert set(coverage) == {"COVERED", "UNDER-COVERED", "GAP"}
    assert sum(coverage.values()) == len(selection)
    assert set(selection["coverage_status"]) <= set(coverage)


def test_pm_compliance_bounds(pipeline):
    crew = pipeline.bundle.analytics.pm_compliance_by_crew
    assert not crew.empty
    assert crew["compliance_rate"].between(0, 1).all()
    month = pipeline.bundle.analytics.pm_compliance_by_month
    assert not month.empty
    assert month["compliance_rate"].between(0, 1).all()


def test_insights_are_actionable_text(pipeline):
    insights = pipeline.bundle.analytics.insights
    assert len(insights) >= 5
    assert all(isinstance(text, str) and len(text) > 20 for text in insights)


def test_technician_workload(pipeline):
    workload = pipeline.bundle.analytics.technician_workload
    assert not workload.empty
    assert (workload["completed_wos"] >= 0).all()
    assert workload["utilization"].ge(0).all()


def test_priority_response_targets(pipeline):
    response = pipeline.bundle.analytics.priority_response
    assert not response.empty
    assert set(response["priority"]) <= {"P1", "P2", "P3", "P4"}
    assert response["within_target"].between(0, 1).all()
