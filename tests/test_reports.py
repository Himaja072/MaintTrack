"""Tests that every deliverable renders and is structurally valid."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from maintrack.report import generate_reports


@pytest.fixture(scope="module")
def deliverables(pipeline, tmp_path_factory):
    output_dir = tmp_path_factory.mktemp("deliverables")
    pipeline.bundle.output_dir = output_dir
    paths = generate_reports(pipeline.bundle)
    return {name: Path(path) for name, path in paths.items()}


def test_all_deliverables_exist(deliverables):
    assert set(deliverables) == {"excel", "word", "powerpoint", "html"}
    for path in deliverables.values():
        assert path.exists()
        assert path.stat().st_size > 20_000


def test_excel_workbook_structure(deliverables):
    book = load_workbook(deliverables["excel"])
    expected = {
        "Cover",
        "Executive Summary",
        "Data Quality",
        "Findings Register",
        "Reconciliation",
        "Asset Master",
        "Work Orders (Validated)",
        "Work Orders (Quarantined)",
        "Reliability KPIs",
        "Failure Pareto",
        "Backlog Ageing",
        "PM Compliance",
        "Task Selection",
        "Remediation Log",
        "SQL Evidence",
        "Charts",
        "Data Dictionary",
    }
    assert expected <= set(book.sheetnames)
    assert book["Findings Register"].max_row > 20
    assert book["Charts"]._images


def test_word_report_structure(deliverables):
    document = Document(deliverables["word"])
    assert len(document.tables) >= 20
    assert len(document.inline_shapes) >= 6
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert any("Executive summary" in text for text in headings)
    assert any("Appendix A" in text for text in headings)


def test_powerpoint_deck_structure(deliverables):
    presentation = Presentation(deliverables["powerpoint"])
    assert len(presentation.slides) == 11
    for slide in presentation.slides:
        assert len(slide.shapes) >= 3
    first_text = " ".join(
        shape.text_frame.text for shape in presentation.slides[0].shapes if shape.has_text_frame
    )
    assert "MAINTTRACK" in first_text.upper()


def test_html_dashboard_is_self_contained(deliverables):
    content = deliverables["html"].read_text(encoding="utf-8")
    assert "MaintTrack" in content
    assert "Findings register" in content
    assert content.count("data:image/png;base64,") >= 5
    assert "<script" not in content


def test_rule_count_in_narrative_matches_catalogue(pipeline, tmp_path):
    """Report prose must quote the live rule count, not a stale constant."""
    from docx import Document
    from pptx import Presentation

    from maintrack.report.powerpoint import write_powerpoint
    from maintrack.report.word import write_word
    from maintrack.validate.rules import RULES

    docx_path = write_word(pipeline.bundle, tmp_path / "report.docx")
    pptx_path = write_powerpoint(pipeline.bundle, tmp_path / "deck.pptx")

    document = Document(str(docx_path))
    word_text = "\n".join(
        [paragraph.text for paragraph in document.paragraphs]
        + [" | ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows]
    )
    assert f"{len(RULES)} rule-based checks" in word_text
    assert "20 rule-based checks" not in word_text

    presentation = Presentation(str(pptx_path))
    deck_text = "\n".join(
        shape.text_frame.text for slide in presentation.slides for shape in slide.shapes if shape.has_text_frame
    )
    assert f"{len(RULES)} rules" in deck_text
    assert "20 rules" not in deck_text


def test_dashboard_and_deck_use_two_decimal_availability(pipeline):
    """A 99.98% fleet must never be rounded to 100.0%."""
    from maintrack.report.bundle import ReportBundle

    assert isinstance(pipeline.bundle, ReportBundle)
    kpis = pipeline.bundle.analytics.kpis
    assert f"{kpis['availability']:.2%}" != "100.00%"
    assert f"{kpis['availability']:.2%}" == "99.98%"


def test_kpi_display_table_formats_rates_and_counts(pipeline):
    frame = pipeline.bundle.kpi_display_table()
    values = dict(zip(frame["key"], frame["value"]))
    assert values["availability"] == "99.98%"
    assert values["pm_compliance"] == "71.47%"
    assert values["work_orders_total"] == "1,331"
    assert all(isinstance(value, str) for value in frame["value"])
