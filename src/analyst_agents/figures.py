"""Finding and comparing the numbers and dates written in text, for the Check Gate and the quote check.

Identifiers are not numbers (S-402, WO-9041, #WC-2026-884, S402, CO2: upper-case letters, an optional - _ #, then
digits; "Over-500" and "Max95" are not identifiers), neither are file names; currency codes are units, not identifiers
(CHF500 and chf500 are 500 CHF), a hyphen between two numbers is a range, not a minus sign (19.4-28.2), and dates are
read as dates, not as three numbers. Numbers and dates inside markdown emphasis (**71.4**, __31.10.2026__),
leading-dot decimals (.5) and scientific notation (1.5e6, precision taken from the exponent) are read. The tokenizer
fails closed: a digit still visible that is not part of a well-formed number (999,0  1.2.3  a number glued to a
word) is a token of its own. Number words (three) are not read: the writer is told to write quantities in digits.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime

import pandas as pd
from dateutil import parser as dateparser

_MONTHS = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
           r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
_MONTH_RE = re.compile(rf"(?<![A-Za-z])(?:{_MONTHS})(?![A-Za-z])", re.IGNORECASE)
_TIME = r"(?:,?\s+(?:at\s+)?\d{1,2}:\d{2}(?::\d{2})?(?!\d))?"
# Boundaries are "no letter or digit", not \b: markdown emphasis (__31.10.2026__) must not hide a date.
_L, _R = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"
DATE_RE = re.compile("|".join([
    _L + r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?(?!\d)",
    _L + r"\d{1,2}\.\d{1,2}\.\d{4}(?!\d)" + _TIME,
    _L + r"\d{1,2}/\d{1,2}/\d{2,4}(?!\d)" + _TIME,
    rf"(?<![A-Za-z])(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?{_R}(?:,?\s+\d{{4}}(?!\d))?" + _TIME,
    _L + rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTHS})(?![A-Za-z])\.?(?:,?\s+\d{{4}}(?!\d))?" + _TIME,
    rf"(?<![A-Za-z])(?:{_MONTHS})\.?\s+\d{{4}}(?!\d)",
    _L + r"\d{1,2}:\d{2}(?::\d{2})?(?!\d)",
]), re.IGNORECASE)
CURRENCIES = ("CHF", "EUR", "USD", "GBP", "JPY", "SEK", "NOK", "DKK", "CAD", "AUD", "CNY", "Fr")
_CURRENCY_CODES = {c.upper() for c in CURRENCIES}
_CURRENCY_GLUED = re.compile(rf"(?<![A-Za-z])({'|'.join(CURRENCIES)})\.?(?=[\d.])", re.IGNORECASE)
ID_RE = re.compile(r"(?<![A-Za-z0-9])#?([A-Z]{1,6})[-_#]?\d+[A-Za-z]?(?:[-_/][A-Za-z0-9]+)*(?![A-Za-z0-9])")
FILE_RE = re.compile(r"[\w.\-/\\]+\.(?:csv|tsv|parquet|pdf|txt|json|jsonl|xlsx?|md|png|py)(?![A-Za-z0-9])",
                     re.IGNORECASE)
# Digits that belong to a unit or a statistic's name, not to a quantity: m3/h, kg/m3, m/s2, W/m2, CO2e, p95.
UNIT_DIGITS_RE = re.compile(r"(?<![A-Za-z0-9])(?:(?:[kcmµu]?m|ft|in|s)[23]|p(?:99\.9|1|5|10|25|50|75|90|95|99))"
                            r"(?![A-Za-z0-9])")
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9.])(?:[-+](?=\.?\d))?"
                       r"(?:\d{1,3}(?:[,'’]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?(?!\d)")
_UNIT_AFTER = re.compile(r"[*_]*\s*-?\s*(%|°\s?[CFcf]\b|[A-Za-z]+)")
_NOT_UNITS = {"to", "or", "and", "of", "in", "on", "at", "the", "a", "an", "is", "was", "were", "by", "for", "with",
              "from", "than", "vs", "versus", "per"}
_CURRENCY_BEFORE = re.compile(rf"(?<![A-Za-z])({'|'.join(CURRENCIES)})\.?\s*$", re.IGNORECASE)
PERCENT_UNITS = {"%", "percent", "pct", "percentage"}
_DASHES = str.maketrans({"−": "-", "–": "-", "—": "-", "‑": "-", "­": "", " ": " ", "’": "'"})


def normalize(text: str) -> str:
    """Lowercase, one space between words, unicode minus/dashes/quotes made plain (for quote matching)."""
    text = str(text).translate(_DASHES).replace("“", '"').replace("”", '"').replace("‘", "'")
    return " ".join(text.lower().split())


@dataclass(frozen=True)
class Token:
    text: str
    value: float
    decimals: int
    percent: bool
    unit: str = ""          # the word or symbol right after the number ("°c", "%", "hours"), or a currency before it


def _blank(text: str, start: int, end: int) -> str:
    return text[:start] + " " * (end - start) + text[end:]


def is_percent_unit(unit: object) -> bool:
    unit = str(unit or "").strip().lower()
    return unit in PERCENT_UNITS or unit.startswith("%")     # also "% RH"


def _mask_phrases(text: str, phrases) -> str:
    """Blank each phrase where it is written exactly (case-sensitive: "Line 3" is a name, "line 3" need not be)."""
    for phrase in sorted({p for p in phrases if p}, key=len, reverse=True):
        for m in list(re.finditer(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", text)):
            text = _blank(text, m.start(), m.end())
    return text


def number_tokens(text: str, *, skip_dates: bool = True, mask=()) -> list[Token]:
    """The numbers written in `text`, ignoring identifiers, file names, the `mask` phrases (entity names such as
    "Hall 3") and (unless asked) dates and times. Every digit still visible ends up in a token (fails closed)."""
    text = _CURRENCY_GLUED.sub(r"\1 ", str(text or "").translate(_DASHES))
    text = _mask_phrases(text, mask)
    for pattern in (FILE_RE, UNIT_DIGITS_RE):
        for m in list(pattern.finditer(text)):
            text = _blank(text, m.start(), m.end())
    if skip_dates:
        for m in list(DATE_RE.finditer(text)):
            text = _blank(text, m.start(), m.end())
    for m in list(ID_RE.finditer(text)):
        if m.group(1).upper() not in _CURRENCY_CODES:
            text = _blank(text, m.start(), m.end())
    tokens = []
    covered: list[tuple[int, int]] = []
    for match in NUMBER_RE.finditer(text):
        raw = match.group(0)
        if not re.search(r"\d", raw):
            continue
        covered.append(match.span())
        plain = re.sub(r"[,'’]", "", raw)
        mantissa, _, exponent = re.sub(r"[eE]", "e", plain).partition("e")
        decimals = (len(mantissa.split(".")[1]) if "." in mantissa else 0) - (int(exponent) if exponent else 0)
        after = _UNIT_AFTER.match(text, match.end())
        unit = after.group(1).replace(" ", "").lower() if after else ""
        unit = "" if unit in _NOT_UNITS else unit
        before = _CURRENCY_BEFORE.search(text[:match.start()].rstrip("*_ "))
        if before:
            unit = before.group(1).lower()
        tokens.append(Token(raw, float(plain), decimals, unit == "%", unit))
    for match in re.finditer(r"\d+", text):      # digits no well-formed number took: still a number to check
        if not any(a <= match.start() < b for a, b in covered):
            tokens.append(Token(match.group(0), float(match.group(0)), 0, False, ""))
    return tokens


def numbers_in(text: str) -> list[float]:
    return [t.value for t in number_tokens(text)]


def date_tokens(text: str) -> list[str]:
    """The dates and times written in `text` (a date inside a file name, sensor_2026-09-14.csv, is not one)."""
    text = str(text or "").translate(_DASHES)
    for m in list(FILE_RE.finditer(text)):
        text = _blank(text, m.start(), m.end())
    return [m.group(0) for m in DATE_RE.finditer(text)]


def matches_number(token: Token, value: float, *, percent_unit: bool = False, rel: float = 1e-3) -> bool:
    """True if the written number is `value` up to rounding to its written precision (71 or 71.4 for 71.43, not
    71.45 or 72), or within a relative 1e-3 of a non-zero value. A written percent stands for a fraction
    (12.5% for 0.125) unless the value is itself in percent (`percent_unit`)."""
    if value is None or isinstance(value, bool) or not math.isfinite(value):
        return False
    v = value * 100 if token.percent and not percent_unit and abs(value) <= 1.5 else value
    if token.value and v and (token.value > 0) != (v > 0):
        return False                           # -71.4 is not 71.4 at any tolerance
    diff = abs(token.value - v)
    return diff <= 0.5 * 10 ** -token.decimals + 1e-9 or (v != 0 and diff <= rel * abs(v))


def as_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, str):
        text = value.strip().translate(_DASHES)
        if re.fullmatch(r"[-+]?(?:\d{1,3}(?:[,']\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
            return float(re.sub(r"[,']", "", text))
    return None


def as_timestamp(value: object) -> pd.Timestamp | None:
    """A computed value that is a date: ISO text (what save_values writes) or DD.MM.YYYY."""
    if not isinstance(value, str) or not re.match(r"^\s*\d{4}-\d{2}-\d{2}|^\s*\d{1,2}\.\d{1,2}\.\d{4}", value):
        return None
    try:
        if re.match(r"^\s*\d{1,2}\.", value):
            return pd.Timestamp(datetime.strptime(value.strip()[:10], "%d.%m.%Y"))
        stamp = pd.Timestamp(value.strip())
        return stamp.tz_convert("UTC").tz_localize(None) if stamp.tzinfo is not None else stamp
    except (ValueError, TypeError):
        return None


def written_parts(token: str) -> dict[str, int] | None:
    """The parts of a written date that are actually written: year, month, day, hour, minute."""
    token = token.strip()
    has_time = re.search(r"\d{1,2}:\d{2}", token)
    if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", token):
        hour, minute = (int(x) for x in token.split(":")[:2])
        return {"hour": hour, "minute": minute}
    numeric = re.match(r"(\d{4})-(\d{2})-(\d{2})|(\d{1,2})[./](\d{1,2})[./](\d{2,4})", token)
    has_month_name = bool(_MONTH_RE.search(token))
    has_year = bool(re.search(r"\b\d{4}\b", token)) or bool(numeric)
    has_day = bool(numeric) or bool(re.search(
        rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTHS})|(?:{_MONTHS})\.?\s+\d{{1,2}}(?!\d)", token, re.IGNORECASE))
    try:
        parsed = dateparser.parse(token, default=datetime(1904, 1, 1), dayfirst=bool(re.match(r"\d{1,2}\.", token)))
    except (ValueError, OverflowError):
        return None
    parts: dict[str, int] = {}
    if has_year:
        parts["year"] = parsed.year
    if has_month_name or numeric:
        parts["month"] = parsed.month
    if has_day:
        parts["day"] = parsed.day
    if has_time:
        parts["hour"], parts["minute"] = parsed.hour, parsed.minute
    return parts or None


def written_date_matches(token: str, when: pd.Timestamp) -> bool:
    """True if the date written in `token` names `when`: every part written (year, month, day, hh:mm) agrees."""
    parts = written_parts(token)
    return bool(parts) and all(getattr(when, name) == value for name, value in parts.items())


def same_written_date(token: str, other: str) -> bool:
    """True if `other` writes every part that `token` writes, with the same values (September 12 is backed by
    12 September 2026; 2 September 2026 is not, and neither is a time that `other` does not state)."""
    mine, theirs = written_parts(token), written_parts(other)
    return bool(mine) and bool(theirs) and all(name in theirs and theirs[name] == v for name, v in mine.items())
