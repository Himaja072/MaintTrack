"""Synthetic data generation package for the MaintTrack demonstration."""

from __future__ import annotations

from pathlib import Path

from ..config import PipelineConfig
from ..utils import get_logger
from .synth import SyntheticDataset, generate_dataset
from .writers import write_all

__all__ = ["SyntheticDataset", "generate", "generate_dataset", "write_all"]

LOGGER = get_logger("data")


def generate(cfg: PipelineConfig, write: bool = True) -> tuple[SyntheticDataset, dict[str, Path]]:
    """Generate the synthetic estate and optionally persist every raw source file."""
    dataset = generate_dataset(cfg)
    written: dict[str, Path] = {}
    if write:
        written = write_all(dataset, cfg)
        LOGGER.info("Raw sources written under %s", cfg.data_dir)
    return dataset, written
