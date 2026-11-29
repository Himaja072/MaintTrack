"""Tests for the command-line interface."""

from __future__ import annotations

import pytest

from maintrack.cli import main


def test_version_flag_exits(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert "maintrack" in capsys.readouterr().out


def test_generate_then_full_run(tmp_path, capsys):
    raw = tmp_path / "raw"
    output = tmp_path / "output"
    assert main(["generate", "--data-dir", str(raw), "--output-dir", str(output), "--quiet"]) == 0
    assert (raw / "ground_truth.json").exists()
    assert (raw / "cmms.sqlite").exists()

    assert main(
        ["all", "--skip-data", "--data-dir", str(raw), "--output-dir", str(output), "--quiet"]
    ) == 0
    for name in (
        "MaintTrack_Report.xlsx",
        "MaintTrack_Technical_Report.docx",
        "MaintTrack_Stakeholder_Deck.pptx",
        "dashboard.html",
        "data/metrics.json",
    ):
        assert (output / name).exists(), name
    printed = capsys.readouterr().out
    assert "MaintTrack run complete" in printed
    assert "Detection F1" in printed


def test_unknown_command_rejected():
    with pytest.raises(SystemExit):
        main(["nonsense"])


def test_missing_config_reports_cleanly(tmp_path, capsys):
    code = main(["all", "--config", str(tmp_path / "absent.json"), "--quiet"])
    captured = capsys.readouterr()
    assert code == 1
    assert "configuration file not found" in captured.err
    assert "Traceback" not in captured.err


def test_malformed_config_reports_cleanly(tmp_path, capsys):
    path = tmp_path / "broken.json"
    path.write_text("{oops", encoding="utf-8")
    code = main(["all", "--config", str(path), "--quiet"])
    captured = capsys.readouterr()
    assert code == 1
    assert "not valid JSON" in captured.err
    assert "Traceback" not in captured.err


def test_analyze_formats_rates_as_percentages(tmp_path, capsys):
    raw = tmp_path / "raw"
    assert main(["generate", "--data-dir", str(raw), "--output-dir", str(tmp_path / "out"), "--quiet"]) == 0
    capsys.readouterr()
    assert main(["analyze", "--skip-data", "--data-dir", str(raw), "--output-dir", str(tmp_path / "out"), "--quiet"]) == 0
    printed = capsys.readouterr().out
    assert "%" in printed
    assert "availability" in printed
