"""Shared pytest fixtures: one full pipeline run per test session."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maintrack.config import PipelineConfig  # noqa: E402
from maintrack.pipeline import PipelineResult, run_pipeline  # noqa: E402


@pytest.fixture(scope="session")
def config(tmp_path_factory: pytest.TempPathFactory) -> PipelineConfig:
    cfg = PipelineConfig()
    cfg.data_dir = tmp_path_factory.mktemp("raw")
    cfg.output_dir = tmp_path_factory.mktemp("outputs")
    return cfg


@pytest.fixture(scope="session")
def pipeline(config: PipelineConfig) -> PipelineResult:
    return run_pipeline(config, regenerate=True, write_reports=False, with_charts=True)
