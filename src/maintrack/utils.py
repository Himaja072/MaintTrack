"""Shared helpers: logging, JSON serialization, filesystem and math utilities."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import math
import os
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

_LOGGER_NAME = "maintrack"


def get_logger(name: str | None = None) -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME if name is None else f"{_LOGGER_NAME}.{name}")
    if not logging.getLogger(_LOGGER_NAME).handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%H:%M:%S"))
        root = logging.getLogger(_LOGGER_NAME)
        root.addHandler(handler)
        root.setLevel(logging.INFO)
        root.propagate = False
    return logger


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _is_pandas_missing(value: Any) -> bool:
    try:
        import pandas as pd
    except ImportError:  # pragma: no cover
        return False
    return value is pd.NA or value is pd.NaT


def to_native(value: Any) -> Any:
    """Recursively convert numpy/pandas/datetime values into JSON-safe natives."""
    if value is None or _is_pandas_missing(value):
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): to_native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_native(v) for v in value]
    if hasattr(value, "item"):  # numpy scalar
        with contextlib.suppress(Exception):
            return to_native(value.item())
    if hasattr(value, "isoformat"):
        with contextlib.suppress(Exception):
            return value.isoformat()
    return str(value)


def write_json(path: str | Path, payload: Any, indent: int = 2) -> Path:
    p = Path(path)
    ensure_dir(p.parent)
    p.write_text(json.dumps(to_native(payload), indent=indent, ensure_ascii=False), encoding="utf-8")
    return p


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    if denominator in (0, None) or (isinstance(denominator, float) and math.isnan(denominator)):
        return default
    return numerator / denominator


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def normalize_header(name: str) -> str:
    """Normalize a column header for alias matching."""
    text = str(name).strip().lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def human_duration(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 60:
        return f"{seconds:.2f} s"
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes} m {secs} s"


@contextlib.contextmanager
def timer(label: str, logger: logging.Logger | None = None) -> Iterator[dict[str, float]]:
    log = logger or get_logger()
    box: dict[str, float] = {}
    start = time.perf_counter()
    log.info("▶ %s", label)
    try:
        yield box
    finally:
        elapsed = time.perf_counter() - start
        box["elapsed"] = elapsed
        log.info("✔ %s (%s)", label, human_duration(elapsed))


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}
