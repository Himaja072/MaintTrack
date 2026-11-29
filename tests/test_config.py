"""Tests for pipeline configuration loading and validation."""

from __future__ import annotations

import json

import pytest

from maintrack.config import PipelineConfig
from maintrack.pipeline import run_pipeline


def test_string_paths_are_coerced(tmp_path):
    cfg = PipelineConfig(data_dir=str(tmp_path / "raw"), output_dir=str(tmp_path / "out"))
    assert cfg.data_dir == tmp_path / "raw"
    assert cfg.output_dir == tmp_path / "out"
    assert cfg.paths["asset_register"] == tmp_path / "raw" / "asset_register.xlsx"


def test_string_paths_run_the_pipeline(tmp_path):
    cfg = PipelineConfig(data_dir=str(tmp_path / "raw"), output_dir=str(tmp_path / "out"))
    result = run_pipeline(cfg, regenerate=True, write_reports=False, with_charts=False)
    assert result.bundle.analytics.kpis["assets_total"] > 0


def test_load_reads_json_and_resolves_relative_paths(tmp_path):
    (tmp_path / "config").mkdir()
    payload = {"data_dir": "raw", "output_dir": "out", "company": "Test Co"}
    path = tmp_path / "config" / "settings.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    cfg = PipelineConfig.load(path)
    assert cfg.company == "Test Co"
    assert cfg.data_dir == (tmp_path / "raw").resolve()
    assert cfg.output_dir == (tmp_path / "out").resolve()


def test_load_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="configuration file not found"):
        PipelineConfig.load(tmp_path / "absent.json")


def test_load_rejects_malformed_json(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        PipelineConfig.load(path)
