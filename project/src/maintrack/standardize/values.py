"""Value-level normalization: dates, numbers with units, tags and vocabularies."""

from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass
from typing import Any

import pandas as pd

MISSING_TOKENS = {
    "", "-", "--", "?", "none", "null", "nan", "tbd", "tba",
    "unknown", "not available", "#n/a", "#value!",
}

TAG_PATTERN = re.compile(r"^[A-Z]{1,3}-\d{3,4}[A-Z]?$")
_DASH_TRANSLATION = str.maketrans({char: "-" for char in "\u2013\u2014\u2212\u2010\u2011"})

_DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y", "%b %d %Y",
    "%d.%m.%Y", "%Y%m%d", "%d-%m-%Y",
)


@dataclass(frozen=True)
class ParsedValue:
    """Outcome of parsing one raw cell."""

    value: Any = None
    status: str = "ok"          # ok | missing | invalid | ambiguous
    detail: str = ""
    unit: str | None = None
    ambiguous: bool = False

    @property
    def ok(self) -> bool:
        return self.status in {"ok", "ambiguous"}


def is_missing(value: Any) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, (pd.Timestamp, dt.datetime, dt.date)):
        return bool(pd.isna(value))
    return str(value).strip().lower() in MISSING_TOKENS


def normalize_text(value: Any) -> str | None:
    if is_missing(value):
        return None
    return re.sub(r"\s+", " ", str(value)).strip()


def _enum_key(text: Any) -> str:
    text = str(text).strip().lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_enum(value: Any, mapping: dict[str, str]) -> ParsedValue:
    """Map a free-text value onto a controlled vocabulary."""
    if is_missing(value):
        return ParsedValue(None, "missing")
    key = _enum_key(value)
    lookup = {_enum_key(k): v for k, v in mapping.items()}
    if key in lookup:
        return ParsedValue(lookup[key], "ok")
    collapsed = key.replace(" ", "")
    for candidate, target in lookup.items():
        if candidate.replace(" ", "") == collapsed:
            return ParsedValue(target, "ok")
    return ParsedValue(None, "invalid", f"value '{value}' not in vocabulary")


def _repair_ocr(tag: str) -> tuple[str, bool]:
    """Repair common OCR confusions inside the numeric segment of a tag."""
    parts = tag.split("-")
    if len(parts) < 2:
        return tag, False
    confusions = str.maketrans("OILSB", "01158")
    fixed = [parts[0]]
    changed = False
    for part in parts[1:]:
        if part and all(ch.isdigit() or ch in "OILSB" for ch in part):
            new = part.translate(confusions)
            changed = changed or new != part
            fixed.append(new)
        else:
            fixed.append(part)
    return "-".join(fixed), changed


def parse_tag(value: Any) -> ParsedValue:
    """Normalize an asset tag: case, separators, whitespace and OCR errors."""
    if is_missing(value):
        return ParsedValue(None, "missing")
    text = str(value).strip().strip("\"'")
    text = text.translate(_DASH_TRANSLATION)
    text = text.replace("_", "-").replace(" ", "-").replace("/", "-").replace("\\", "-")
    text = re.sub(r"-{2,}", "-", text).strip("-").upper()
    text = re.sub(r"^[^A-Z0-9]+|[^A-Z0-9]+$", "", text)
    repaired, changed = _repair_ocr(text)
    if TAG_PATTERN.match(repaired):
        return ParsedValue(repaired, "ok", "ocr_repaired" if changed else "")
    return ParsedValue(repaired or None, "invalid", f"tag '{value}' does not match PREFIX-123")


def _valid_year(year: int) -> bool:
    return 1900 <= year <= 2100


def parse_date(value: Any, dayfirst: bool = False) -> ParsedValue:
    """Parse the date conventions seen in maintenance exports."""
    if is_missing(value):
        return ParsedValue(None, "missing")
    if isinstance(value, pd.Timestamp):
        return ParsedValue(value.date(), "ok")
    if isinstance(value, dt.datetime):
        return ParsedValue(value.date(), "ok")
    if isinstance(value, dt.date):
        return ParsedValue(value, "ok")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        serial = float(value)
        if 20_000 <= serial <= 80_000:
            return ParsedValue(dt.date(1899, 12, 30) + dt.timedelta(days=int(serial)), "ok", unit="excel_serial")
        return ParsedValue(None, "invalid", "numeric value outside Excel date range")

    text = str(value).strip()
    if not text:
        return ParsedValue(None, "missing")

    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        try:
            return ParsedValue(dt.date.fromisoformat(text[:10]), "ok")
        except ValueError:
            return ParsedValue(None, "invalid", f"'{text}' is not a valid calendar date")

    if re.match(r"^\d{4}/\d{1,2}/\d{1,2}$", text):
        try:
            year, month, day = (int(part) for part in text.split("/"))
            if not _valid_year(year):
                return ParsedValue(None, "invalid", "year out of range")
            return ParsedValue(dt.date(year, month, day), "ok")
        except ValueError:
            return ParsedValue(None, "invalid", f"'{text}' is not a valid calendar date")

    match = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", text)
    if match:
        first, second, year = (int(group) for group in match.groups())
        if not _valid_year(year):
            return ParsedValue(None, "invalid", "year out of range")
        candidates: list[tuple[str, dt.date]] = []
        for label, (day, month) in (("dmy", (first, second)), ("mdy", (second, first))):
            try:
                candidates.append((label, dt.date(year, month, day)))
            except ValueError:
                continue
        if not candidates:
            return ParsedValue(None, "invalid", f"'{text}' is not a valid calendar date")
        if len({candidate[1] for candidate in candidates}) == 1:
            return ParsedValue(candidates[0][1], "ok")
        chosen = next(candidate for candidate in candidates if candidate[0] == ("dmy" if dayfirst else "mdy"))
        return ParsedValue(chosen[1], "ambiguous", "day/month order inferred from locale", ambiguous=True)

    for fmt in _DATE_FORMATS:
        try:
            parsed = dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
        if _valid_year(parsed.year):
            return ParsedValue(parsed, "ok")
        return ParsedValue(None, "invalid", "year out of range")

    return ParsedValue(None, "invalid", f"'{text}' does not match a known date format")


_HOUR_FACTORS = {
    "h": 1.0, "hr": 1.0, "hrs": 1.0, "hour": 1.0, "hours": 1.0,
    "d": 8.0, "day": 8.0, "days": 8.0,
    "min": 1 / 60, "mins": 1 / 60, "minute": 1 / 60, "minutes": 1 / 60,
}


def parse_number(value: Any, kind: str = "generic") -> ParsedValue:
    """Parse numbers with currency symbols, thousands separators and unit suffixes."""
    if is_missing(value):
        return ParsedValue(None, "missing")
    if isinstance(value, bool):
        return ParsedValue(None, "invalid", "boolean is not numeric")
    if isinstance(value, (int, float)):
        number = float(value)
        if math.isnan(number):
            return ParsedValue(None, "missing")
        return ParsedValue(number, "ok")

    text = str(value).strip()
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    match = re.search(r"[-+]?\d[\d,]*\.?\d*", text)
    if not match:
        return ParsedValue(None, "invalid", f"'{value}' contains no numeric value")
    try:
        number = float(match.group().replace(",", ""))
    except ValueError:
        return ParsedValue(None, "invalid", f"'{value}' is not numeric")

    tail = re.sub(r"[^a-z]", "", text[match.end():].lower())
    head = re.sub(r"[^a-z]", "", text[: match.start()].lower())
    unit = tail or head or None
    factor = 1.0
    if unit:
        if kind == "hours" and unit in _HOUR_FACTORS:
            factor = _HOUR_FACTORS[unit]
        elif unit == "k":
            factor = 1_000.0
        elif unit in {"m", "mm"} and kind == "cost":
            factor = 1_000_000.0

    number *= factor
    if negative:
        number = -abs(number)
    return ParsedValue(round(number, 6), "ok", unit=unit)


def normalize_failure_code(value: Any, vocabulary: dict[str, str]) -> ParsedValue:
    """Validate a failure code, treating common 'no failure' tokens as N/A."""
    if is_missing(value):
        return ParsedValue(None, "missing")
    text = str(value).strip().upper().replace("_", "-")
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"-+", "-", text)
    aliases = {
        "NA": "N/A", "N/A": "N/A", "NONE": "N/A", "NONE-FAILURE": "N/A",
        "NO-FAILURE": "N/A", "NOT-APPLICABLE": "N/A", "NIL": "N/A",
    }
    if text in aliases:
        return ParsedValue(aliases[text], "ok")
    if text in vocabulary:
        return ParsedValue(text, "ok")
    return ParsedValue(text, "invalid", f"failure code '{value}' not recognised")
