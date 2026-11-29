"""Tests for shared helpers."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from maintrack.utils import clamp, normalize_header, pct, safe_div, slugify, to_native


def test_safe_div_handles_zero_and_none():
    assert safe_div(10, 2) == 5
    assert safe_div(1, 0) == 0
    assert safe_div(1, 0, default=-1) == -1


def test_clamp_bounds():
    assert clamp(1.4) == 1.0
    assert clamp(-0.2) == 0.0
    assert clamp(0.5) == 0.5


def test_normalize_header_strips_punctuation_and_case():
    assert normalize_header("WO  Number.") == "wo number"
    assert normalize_header("Close_Dt") == "close dt"
    assert normalize_header("  Tag No  ") == "tag no"


def test_slugify():
    assert slugify("Asset Register (2024)") == "asset-register-2024"


def test_pct_formatting():
    assert pct(0.1234) == "12.3%"
    assert pct(0.5, digits=0) == "50%"


def test_to_native_converts_numpy_and_timestamps():
    assert to_native(np.int64(7)) == 7
    assert isinstance(to_native(pd.Timestamp("2025-01-02")), str)
    assert to_native({"a": np.float64(1.5)}) == {"a": 1.5}
    assert to_native(dt.date(2025, 1, 2)) == "2025-01-02"


@pytest.mark.parametrize("value", [None, float("nan"), pd.NA])
def test_to_native_missing_is_none(value):
    assert to_native(value) is None
