"""Shared visual identity for charts and Office documents."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    navy: str = "1F3864"
    blue: str = "2E86AB"
    teal: str = "3B8C6E"
    amber: str = "F18F01"
    red: str = "C73E1D"
    crimson: str = "8B1E3F"
    grey: str = "8A9BA8"
    light: str = "EEF2F7"
    dark: str = "1B1F24"
    white: str = "FFFFFF"


PALETTE = Palette()

SEVERITY_COLORS = {
    "CRITICAL": "#8B1E3F",
    "HIGH": "#C73E1D",
    "MEDIUM": "#F18F01",
    "LOW": "#8A9BA8",
}

GRADE_COLORS = {
    "A": "#3B8C6E",
    "B": "#7FB069",
    "C": "#F18F01",
    "D": "#E4572E",
    "F": "#8B1E3F",
}

COVERAGE_COLORS = {
    "COVERED": "#3B8C6E",
    "UNDER-COVERED": "#F18F01",
    "GAP": "#C73E1D",
}

CHART_COLORS = ["#1F3864", "#2E86AB", "#3B8C6E", "#F18F01", "#C73E1D", "#8B1E3F", "#8A9BA8", "#7FB069"]

FONT_FAMILY = "Calibri"


def rgb(hex_color: str) -> tuple[float, float, float]:
    value = hex_color.lstrip("#")
    return tuple(int(value[index : index + 2], 16) / 255 for index in (0, 2, 4))


_ACRONYMS = {
    "cmms": "CMMS", "pm": "PM", "wo": "WO", "id": "ID", "ids": "IDs",
    "mtbf": "MTBF", "mttr": "MTTR", "kpi": "KPI", "kpis": "KPIs", "sql": "SQL",
    "p1": "P1", "p2": "P2", "p3": "P3", "p4": "P4",
}


def column_label(name: str) -> str:
    """Turn a snake_case column into a display label, preserving acronyms."""
    words = str(name).replace("_", " ").split()
    return " ".join(_ACRONYMS.get(word.lower(), word.title()) for word in words)


def short_dataset(name: str) -> str:
    return {
        "asset_register": "Register",
        "cmms_equipment": "CMMS equipment",
        "cmms_work_orders": "CMMS work orders",
        "legacy_work_orders": "Legacy work orders",
        "pm_plan": "PM plan",
        "scope_task_library": "Task library",
        "asset_reconciliation": "Asset reconciliation",
        "wo_reconciliation": "WO reconciliation",
        "pm_reconciliation": "PM reconciliation",
    }.get(name, name.replace("_", " ").title())
