"""How a system must answer, and how an answer is scored.

Every system gets the same instruction: think as it likes, then end with one line `ANSWER: <answer>` in a
stated form. Scoring reads only that line. A reply without it counts as wrong and as a format failure, so
the two kinds of failure can be told apart.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import pandas as pd

from .questions import Question

ANSWER_LINE = re.compile(r"^\W*answer\W*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
NUMBER = re.compile(r"[-+−]?\d[\d,' ]*(?:\.\d+)?(?:[eE][-+]?\d+)?")
DATE_FORMS = {"day": "a date as YYYY-MM-DD", "month": "a month as YYYY-MM", "year": "a year as YYYY"}


def instruction(q: Question) -> str:
    if q.answer_type == "number":
        form = "a number only, without units or thousands separators (for example -1234.5)"
    elif q.answer_type == "date":
        form = DATE_FORMS[q.granularity or "day"]
    elif q.answer_type == "yes_no":
        form = "yes or no"
    elif q.options and len(q.options) <= 12:
        form = "one of: " + ", ".join(q.options)
    else:
        form = "the name exactly as it is written in the data"
    return f"End your reply with a last line of the form 'ANSWER: <answer>', where <answer> is {form}."


def prompt(q: Question) -> str:
    """The question as every system receives it."""
    return f"{q.text}\n{instruction(q)}"


def final_answer(reply: str | None) -> str | None:
    """The text after the last 'ANSWER:' line, without Markdown around it."""
    found = ANSWER_LINE.findall(reply or "")
    if not found:
        return None
    return found[-1].strip().strip("*_`'\" ").strip()


def parse_number(text: str) -> float | None:
    match = NUMBER.search(text.replace("−", "-"))
    if not match:
        return None
    raw = match.group(0).replace("−", "-")
    raw = re.sub(r"[,' ](?=\d{3}\b)", "", raw)          # thousands separators: 1,234,567 / 1'234 / 1 234
    raw = raw.replace(",", ".") if raw.count(",") == 1 and "." not in raw else raw.replace(",", "")
    try:
        return float(raw)
    except ValueError:
        return None


LENGTH = {"day": 10, "month": 7, "year": 4}


def parse_date(text: str, granularity: str) -> str | None:
    """'2020-04-20', '2020-04' or '2020' cut to the question's granularity; otherwise a date in words."""
    match = re.search(r"\d{4}-\d{2}-\d{2}|\d{4}-\d{2}(?!\d)|\b\d{4}\b", text)
    if match and len(match.group(0)) >= LENGTH[granularity]:
        return match.group(0)[: LENGTH[granularity]]
    try:
        t = pd.Timestamp(text.strip())
    except (ValueError, TypeError):
        return None
    return None if pd.isna(t) else f"{t:%Y-%m-%d}"[: LENGTH[granularity]]


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\s.\"'`*_]+", " ", text).strip(" .")


@dataclass
class Scored:
    correct: bool
    parsed: str | None             # what was read from the ANSWER line, in canonical form
    format_ok: bool


def score(q: Question, reply: str | None) -> Scored:
    raw = final_answer(reply)
    if raw is None:
        return Scored(False, None, False)
    if q.answer_type == "number":
        value = parse_number(raw)
        if value is None:
            return Scored(False, None, False)
        truth = float(q.answer)
        tol = q.tolerance or {}
        ok = abs(value - truth) <= max(tol.get("abs", 0.0), tol.get("rel", 0.0) * abs(truth))
        return Scored(ok, f"{value:g}", True)
    if q.answer_type == "date":
        value = parse_date(raw, q.granularity or "day")
        return Scored(value == q.answer, value, value is not None)
    if q.answer_type == "yes_no":
        word = _norm(raw).split(" ")[0] if raw else ""
        value = word if word in ("yes", "no") else None
        return Scored(value == q.answer, value, value is not None)
    value = _norm(raw)
    options = q.options or [str(q.answer)]
    exact = [o for o in options if _norm(o) == value]
    if not exact:          # 'Deutschland (Germany)': accept when exactly one option is named
        exact = [o for o in options if re.search(rf"(?<!\w){re.escape(_norm(o))}(?!\w)", value)]
        exact = exact if len(exact) == 1 else []
    chosen = exact[0] if exact else None
    return Scored(chosen == q.answer, chosen, chosen is not None)
