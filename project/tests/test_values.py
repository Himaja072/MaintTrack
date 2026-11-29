"""Tests for value parsing: tags, dates, numbers and controlled vocabularies."""

from __future__ import annotations

import datetime as dt

import pytest

from maintrack.config import DEFAULT_VOCABULARIES, FAILURE_CODES
from maintrack.standardize.values import (
    normalize_failure_code,
    parse_date,
    parse_enum,
    parse_number,
    parse_tag,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("cv-102", "CV-102"),
        ("V 102", "V-102"),
        (" v_102 ", "V-102"),
        ("P--205", "P-205"),
        ("HX/777", "HX-777"),
    ],
)
def test_tag_normalisation(raw, expected):
    assert parse_tag(raw).value == expected


def test_tag_ocr_repair():
    parsed = parse_tag("V-1O2")
    assert parsed.value == "V-102"
    assert parsed.detail == "ocr_repaired"


@pytest.mark.parametrize("raw", ["", None, "TBD", "unknown"])
def test_missing_tag(raw):
    assert parse_tag(raw).status == "missing"


def test_invalid_tag():
    parsed = parse_tag("PUMP ONE")
    assert parsed.status == "invalid"


@pytest.mark.parametrize(
    "raw",
    ["15-Mar-2025", "2025/03/15", "15.03.2025", "2025-03-15", "15 Mar 2025"],
)
def test_date_formats_converge(raw):
    assert parse_date(raw).value == dt.date(2025, 3, 15)


def test_unparseable_date():
    assert parse_date("sometime last year").status == "invalid"


def test_date_dayfirst_disambiguation():
    assert parse_date("03/04/2025", dayfirst=False).value == dt.date(2025, 3, 4)
    assert parse_date("03/04/2025", dayfirst=True).value == dt.date(2025, 4, 3)


def test_number_with_units_and_thousands():
    assert parse_number("1,234.5 hrs").value == pytest.approx(1234.5)
    assert parse_number("$2,500").value == pytest.approx(2500)
    assert parse_number("12%").value == pytest.approx(12)


def test_negative_and_invalid_numbers():
    assert parse_number("-45.5").value == pytest.approx(-45.5)
    assert parse_number("TBD").status == "missing"
    assert parse_number("about ten").status == "invalid"


def test_enum_mapping_is_case_and_punctuation_insensitive():
    vocabulary = DEFAULT_VOCABULARIES["criticality"]
    assert parse_enum("High", vocabulary).value == "A"
    assert parse_enum("  non critical ", vocabulary).value == "D"
    assert parse_enum("banana", vocabulary).status == "invalid"


def test_failure_code_normalisation():
    assert normalize_failure_code("f mech", FAILURE_CODES).value == "F-MECH"
    assert normalize_failure_code("f_overheat", FAILURE_CODES).value == "F-OVERHEAT"
