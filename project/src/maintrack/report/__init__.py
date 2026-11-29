"""Report generation: Excel workbook, Word report, PowerPoint deck and HTML dashboard."""

from __future__ import annotations

from .bundle import ReportBundle
from .excel import write_excel
from .html import write_html
from .powerpoint import write_powerpoint
from .word import write_word


def generate_reports(bundle: ReportBundle) -> dict[str, str]:
    """Write all four deliverables and return a name → path mapping."""
    output_dir = bundle.output_dir
    return {
        "excel": write_excel(bundle, output_dir / "MaintTrack_Report.xlsx"),
        "word": write_word(bundle, output_dir / "MaintTrack_Technical_Report.docx"),
        "powerpoint": write_powerpoint(bundle, output_dir / "MaintTrack_Stakeholder_Deck.pptx"),
        "html": write_html(bundle, output_dir / "dashboard.html"),
    }


__all__ = [
    "ReportBundle",
    "generate_reports",
    "write_excel",
    "write_html",
    "write_powerpoint",
    "write_word",
]
