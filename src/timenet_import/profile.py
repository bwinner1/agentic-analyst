"""The Profile: a summary of a file that code builds, and the model reads before it writes an Import plan.

The Profile is built without a plan, so it guesses where the table is (header row, first data row) from
the kinds of cells, then describes every column, the columns that look like time, and what repeats.
Guesses are labelled as guesses; the model decides, and the Dry run checks.

`FileProfile.render(privacy)` decides what leaves the machine:

- full:   sample rows and values, as the file has them.
- masked: no cell values: digits become 'd' and letters 'a'/'A' ("10/03/2004" -> "dd/dd/dddd"). Column
          and sheet names, the guessed header row, counts, formats and candidate missing-value markers
          (codes such as -200 or (S), which the plan must name exactly) are shown as they are.
- schema: column and sheet names, counts, kinds and formats only: no rows, no values, no shapes.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path

import numpy as np
import pandas as pd

from .privacy import Privacy, file_label, shape
from .reading import (RawTable, cell_text, file_kind, is_blank, read_rows, repeated_from_keys, row_keys, sheet_names,
                      stack_tables, table_from_rows, to_numbers)
from .schema import Layout

DELIMITERS = [",", ";", "\t", "|"]
NUMBER_RE = re.compile(r"^[-+]?(?:\d+(?:[.,]\d+)?|\d{1,3}(?:[.,' ]\d{3})+(?:[.,]\d+)?)(?:[eE][-+]?\d+)?$")
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_RES = [
    re.compile(r"^\d{4}-\d{1,2}(?:-\d{1,2})?(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?(?:Z|[+-]\d{2}:?\d{2})?$"),
    re.compile(r"^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}(?:[ T]\d{1,2}[:.]\d{2}(?:[:.]\d{2})?)?$"),
    re.compile(r"^\d{4}/\d{1,2}/\d{1,2}(?: \d{1,2}:\d{2}(?::\d{2})?)?$"),
    re.compile(rf"^(?:\d{{1,2}} )?{MONTH},? \d{{4}}$", re.IGNORECASE),
    re.compile(rf"^\d{{4}} {MONTH}$", re.IGNORECASE),
    re.compile(r"^\d{4}\s*-?\s*Q[1-4]$", re.IGNORECASE),
]
TIME_OF_DAY_RE = re.compile(r"^\d{1,2}[:.]\d{2}(?:[:.]\d{2})?$")
QUARTER_RE = re.compile(r"^(\d{4})\s*-?\s*Q([1-4])$", re.IGNORECASE)
DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d.%m.%Y", "%Y/%m/%d", "%d-%m-%Y", "%m-%d-%Y", "%Y%m%d",
                "%Y-%m", "%Y %b", "%b %Y", "%B %Y", "%b. %Y", "%Y %B", "%d %b %Y", "%d %B %Y"]
DATETIME_FORMATS = [d + t for d in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d.%m.%Y", "%Y/%m/%d")
                    for t in (" %H:%M:%S", " %H:%M", " %H.%M.%S", " %H.%M")]
TIME_OF_DAY_FORMATS = ["%H:%M:%S", "%H:%M", "%H.%M.%S", "%H.%M", "%H"]
SAMPLE = 3000          # values tried per format
TOP_ROWS, BOTTOM_ROWS, ROW_CELLS, CELL_CHARS = 12, 3, 14, 28


# --- the profile ------------------------------------------------------------------------------------

@dataclass
class TableGuess:
    header_row: int | None
    first_data_row: int | None
    last_data_row: int | None          # set only when rows below it look like notes


@dataclass
class SheetProfile:
    name: str                          # "" for CSV
    n_rows: int
    n_cols: int
    top: list[tuple[int, list[str]]]   # (row number, cell texts)
    bottom: list[tuple[int, list[str]]]
    guess: TableGuess


@dataclass
class ColumnProfile:
    name: str
    filled: int
    blank: int
    distinct: int
    kind: str
    samples: list[str] = field(default_factory=list)
    frequent: list[tuple[str, int]] = field(default_factory=list)
    minimum: float | None = None
    maximum: float | None = None
    markers: list[tuple[str, int, str]] = field(default_factory=list)   # (text, count, why)
    text_cells: tuple[int, int, list[str]] | None = None   # many different texts in a numeric column: count, distinct, examples
    note: str | None = None


@dataclass
class TimeCandidate:
    columns: list[str]
    parse: str                         # iso | format | excel_serial | unix_seconds | quarter_label | mixed
    format: str | None
    share: float                       # of filled rows that parse
    first: str = ""
    last: str = ""
    order: str = ""                    # ascending | descending | unsorted
    distinct: int = 0
    rows: int = 0
    spacing: list[tuple[str, float]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    parts: list[tuple[str, float, str]] = field(default_factory=list)   # mixed labels: (kind, share, example)
    midnight: bool = False             # every time is at midnight: a date-only column


@dataclass
class FileProfile:
    file: str
    kind: str
    size_bytes: int
    encoding: str | None = None
    delimiter: str | None = None
    delimiter_note: str = ""
    sheets: list[SheetProfile] = field(default_factory=list)
    main_sheets: list[str] = field(default_factory=list)
    layout_guess: Layout | None = None
    number_styles: dict[str, int] = field(default_factory=dict)
    n_data_rows: int = 0
    columns: list[ColumnProfile] = field(default_factory=list)
    time_candidates: list[TimeCandidate] = field(default_factory=list)
    exact_copies: int = 0
    repeated_across_sheets: int | None = None
    relationships: list[str] = field(default_factory=list)
    entity_candidates: list[tuple[str, int, int]] = field(default_factory=list)   # column, distinct, rows sharing time
    rows_per_time: float | None = None
    problem: str | None = None

    def render(self, privacy: Privacy = "full") -> str:
        return _render(self, privacy)


# --- building it -------------------------------------------------------------------------------------

def profile_file(path: str | Path) -> FileProfile:
    """Profile one CSV or Excel file. Reads the whole file; nothing is sent anywhere."""
    path = Path(path)
    kind = file_kind(path)
    prof = FileProfile(file=path.name, kind="Excel workbook" if kind == "excel" else "delimited text",
                       size_bytes=path.stat().st_size)
    if kind == "csv":
        raw = path.read_bytes()
        prof.encoding = detect_encoding(raw)
        prof.delimiter, prof.delimiter_note = detect_delimiter(raw.decode(prof.encoding, errors="replace"))
        all_rows = {"": read_rows(path, sheet=None, delimiter=prof.delimiter, encoding=prof.encoding)}
    else:
        all_rows = {name: read_rows(path, sheet=name, delimiter=None, encoding=None) for name in sheet_names(path)}

    for name, rows in all_rows.items():
        prof.sheets.append(_sheet_profile(name, rows))
    main = _main_sheets(prof.sheets)
    prof.main_sheets = [s for s in main if s]
    first = next(s for s in prof.sheets if s.name == main[0])
    if first.guess.first_data_row is None:
        prof.problem = "no rows with numbers or dates were found"
        return prof

    data_cells = [c for s in main for r in all_rows[s][first.guess.first_data_row - 1:][:20000] for c in r
                  if isinstance(c, str) and c.strip()]
    prof.number_styles = number_styles(data_cells)
    commas, dots = prof.number_styles["comma decimal (2,6)"], prof.number_styles["dot decimal (2.6)"]
    decimal = "," if commas > 2 * dots and commas >= 0.05 * max(len(data_cells), 1) else "."
    thousands = "'" if prof.number_styles["apostrophe thousands (1'234)"] else None
    layout = Layout(sheets=prof.main_sheets, header_row=first.guess.header_row,
                    first_data_row=first.guess.first_data_row, last_data_row=first.guess.last_data_row,
                    delimiter=prof.delimiter, decimal_mark=decimal, thousands_separator=thousands,
                    encoding=prof.encoding)
    prof.layout_guess = layout
    table = stack_tables([table_from_rows(all_rows[s], layout, s or None) for s in main], prof.main_sheets)
    prof.n_data_rows = len(table.frame)
    if not prof.n_data_rows:
        prof.problem = "the guessed table has no rows"
        return prof

    text = {c: table.frame[c].map(cell_text).astype(object) for c in table.columns}
    numbers = {c: to_numbers(table.frame[c], text[c], layout) for c in table.columns}
    prof.columns = [_column_profile(c, table.frame[c], text[c], numbers[c]) for c in table.columns]
    prof.time_candidates = _time_candidates(prof.columns, table, text, numbers)
    keys, sheets = row_keys(pd.DataFrame(text)), table.sheets.to_numpy()
    prof.exact_copies = int(repeated_from_keys(keys, sheets, "drop_exact_duplicates").sum())
    if len(prof.main_sheets) > 1:
        prof.repeated_across_sheets = int(repeated_from_keys(keys, sheets, "drop_repeated_across_sheets").sum())
    prof.relationships = _relationships(prof.columns, numbers, prof.time_candidates)
    _entities(prof, table, text)
    return prof


def detect_encoding(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"


def detect_delimiter(text: str) -> tuple[str, str]:
    """The separator that splits the most lines into the same number of fields (at least two)."""
    lines = [line for line in text.splitlines()[:300] if line.strip()]
    best, best_score, note = ",", (0.0, 0), "no separator splits the lines; the file may have one column"
    for d in DELIMITERS:
        counts = [len(r) for r in csv.reader(io.StringIO("\n".join(lines)), delimiter=d)]
        if not counts:
            continue
        mode = max(set(counts), key=counts.count)
        share = counts.count(mode) / len(counts)
        if mode >= 2 and (share, mode) > best_score:
            best, best_score = d, (share, mode)
            note = f"{mode} fields in {share:.0%} of the first {len(counts)} lines"
    return best, note


def number_styles(cells: list[str]) -> dict[str, int]:
    patterns = {
        "dot decimal (2.6)": r"^-?\d+\.\d+$",
        "comma decimal (2,6)": r"^-?\d+,\d+$",
        "comma thousands (1,234,567)": r"^-?\d{1,3}(?:,\d{3}){2,}(?:\.\d+)?$",
        "dot thousands (1.234.567)": r"^-?\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?$",
        "apostrophe thousands (1'234)": r"^-?\d{1,3}(?:'\d{3})+(?:[.,]\d+)?$",
    }
    series = pd.Series(cells, dtype=object).str.strip()
    return {name: int(series.str.match(p).sum()) if len(series) else 0 for name, p in patterns.items()}


def _cell_class(v: object) -> str:
    if is_blank(v):
        return "blank"
    if isinstance(v, bool):
        return "text"
    if isinstance(v, (int, float, np.integer, np.floating)):
        return "number"
    if isinstance(v, (datetime, date, time)):
        return "date"
    t = str(v).strip()
    if NUMBER_RE.match(t):
        return "number"
    if TIME_OF_DAY_RE.match(t) or any(r.match(t) for r in DATE_RES):
        return "date"
    return "text"


def guess_table(rows: list[list[object]]) -> TableGuess:
    """Header row, first and last data row, from the kinds of cells (1-based; a guess)."""
    head = [[_cell_class(v) for v in r] for r in rows[:400]]
    widths = [sum(c != "blank" for c in r) for r in head]

    def datalike(classes: list[str]) -> bool:
        return any(c in ("number", "date") for c in classes)

    # Data starts where six rows in a row hold numbers or dates. Rows may be filled unevenly (a sensor
    # with fewer zones), so a row only needs 40% of the widest row's cells.
    first, top = None, 0
    for s in range(min(len(head), 80)):
        if not widths[s] or not datalike(head[s]):
            continue
        window = [i for i in range(s, len(head)) if widths[i]][:6]
        top = max(widths[i] for i in window)
        if all(datalike(head[i]) and widths[i] >= 0.4 * top for i in window):
            first = s
            break
    if first is None:
        nonblank = next((i for i, w in enumerate(widths) if w), None)
        return TableGuess(None, None if nonblank is None else nonblank + 1, None)

    header = None
    if first > 0 and widths[first - 1]:
        cells = [c for c in head[first - 1] if c != "blank"]
        if widths[first - 1] >= 0.8 * widths[first] and sum(c == "text" for c in cells) >= 0.8 * len(cells):
            header = first

    last_data = last_nonblank = None
    for i in range(len(rows) - 1, first - 1, -1):
        classes = [_cell_class(v) for v in rows[i]]
        width = sum(c != "blank" for c in classes)
        if not width:
            continue
        last_nonblank = i if last_nonblank is None else last_nonblank
        if datalike(classes) and width >= 0.4 * top:
            last_data = i
            break
    last = last_data + 1 if last_data is not None and last_data < (last_nonblank or 0) else None
    return TableGuess(header, first + 1, last)


def _sheet_profile(name: str, rows: list[list[object]]) -> SheetProfile:
    def cells(r: list[object]) -> list[str]:
        out = [cell_text(v) for v in r]
        while out and not out[-1]:
            out.pop()
        return out

    numbered = [(i + 1, cells(r)) for i, r in enumerate(rows)]
    nonblank = [(n, c) for n, c in numbered if any(c)]
    return SheetProfile(name, len(rows), max((len(r) for r in rows), default=0), nonblank[:TOP_ROWS],
                        nonblank[TOP_ROWS:][-BOTTOM_ROWS:], guess_table(rows))


def _main_sheets(sheets: list[SheetProfile]) -> list[str]:
    """The group of sheets with the same header and width that holds the most data rows."""
    groups: dict[tuple, list[SheetProfile]] = {}
    for s in sheets:
        if s.guess.first_data_row is None:
            continue
        header = tuple(dict(s.top).get(s.guess.header_row, ())) if s.guess.header_row else None
        groups.setdefault((header, s.n_cols, s.guess.header_row, s.guess.first_data_row), []).append(s)
    if not groups:
        return [sheets[0].name]
    best = max(groups.values(), key=lambda g: sum(s.n_rows - (s.guess.first_data_row or 1) + 1 for s in g))
    return [s.name for s in best]


def _column_profile(name: str, raw: pd.Series, text: pd.Series, nums: pd.Series) -> ColumnProfile:
    mask = (text != "").to_numpy()
    vals = text[mask]
    filled = int(mask.sum())
    col = ColumnProfile(name, filled, len(text) - filled, int(vals.nunique()), "empty")
    if not filled:
        return col
    n = nums[mask]
    num_share = float(n.notna().mean())
    sample = vals.iloc[np.linspace(0, filled - 1, min(SAMPLE, filled)).astype(int)]
    date_cells = float(raw[mask].iloc[:SAMPLE].map(lambda v: isinstance(v, (datetime, date)) and not isinstance(v, bool)).mean())
    datelike = float(sample.map(lambda t: any(r.match(t) for r in DATE_RES)).mean())
    time_of_day = float(sample.str.match(TIME_OF_DAY_RE).mean())
    if date_cells >= 0.95:
        col.kind = "date cells"
    elif num_share >= 0.95:
        col.kind = "integer" if bool((n.dropna() % 1 == 0).all()) else "number"
    elif time_of_day >= 0.95:
        col.kind = "time of day"
    elif datelike >= 0.95:
        col.kind = "date-like text"
    elif datelike >= 0.3:
        col.kind = "mixed date-like text"
    elif num_share >= 0.5:
        col.kind = "mostly numbers"
    else:
        col.kind = "text"

    counts = vals.value_counts()
    col.samples = [str(v) for v in vals.drop_duplicates().head(3)]
    if col.distinct <= 12:
        col.frequent = [(str(v), int(c)) for v, c in counts.items()]
    else:
        col.frequent = [(str(v), int(c)) for v, c in counts.head(3).items() if c >= max(2, 0.05 * filled)]
    if num_share >= 0.5:
        clean = n.dropna()
        col.minimum, col.maximum = float(clean.min()), float(clean.max())
        if num_share < 1:
            texts = vals[n.isna().to_numpy()].value_counts()
            # A few repeated texts without digits among numbers ('(S)', 'NA', '?') are likely codes for 'no
            # value'; texts with digits ('C570867', '4411,4412') or many different ones are identifiers or codes.
            no_digits = texts[~texts.index.astype(str).str.contains(r"\d")]
            if 0 < len(no_digits) <= 5:
                col.markers += [(str(t), int(c), "text in a numeric column") for t, c in no_digits.items()]
            other = texts.drop(no_digits.index) if 0 < len(no_digits) <= 5 else texts
            if len(other):
                col.text_cells = (int(other.sum()), len(other), [str(t) for t in other.index[:3]])
        col.markers += _outlier_marker(clean, vals[n.notna().to_numpy()], n.dropna())
        if col.markers:
            marked = {t for t, _, _ in col.markers}
            col.frequent = [(t, c) for t, c in col.frequent if t not in marked]
    if col.distinct == filled == len(text) and col.kind in ("integer", "text"):
        steps = np.diff(n.to_numpy()) if col.kind == "integer" else None
        col.note = ("counts up by 1 in every row (row number?)" if steps is not None and len(steps) and (steps == 1).all()
                    else "unique in every row (identifier?)")
    elif col.distinct == 1:
        col.note = "the same value in every filled row"
    return col


def _outlier_marker(clean: pd.Series, texts: pd.Series, nums: pd.Series) -> list[tuple[str, int, str]]:
    """A frequent whole number at the minimum or maximum that looks like a code for 'missing':
    negative in a column that is otherwise never negative (-200, -999), or farther from the other values
    than they are spread (in a column with at least 10 distinct values, so codes such as 1-4 are not flagged)."""
    if len(clean) < 20:
        return []
    counts = clean.value_counts()
    value, count = counts.index[0], int(counts.iloc[0])
    if count < max(3, 0.01 * len(clean)) or len(counts) < 3 or float(value) % 1:
        return []
    rest = clean[clean != value]
    spread = rest.max() - rest.min()
    if value < rest.min():
        why = ("negative, while every other value is 0 or more" if value < 0 <= rest.min()
               else "far below all other values" if len(counts) >= 10 and rest.min() - value > spread else None)
    elif value > rest.max():
        why = "far above all other values" if len(counts) >= 10 and value - rest.max() > spread else None
    else:
        why = None
    if why is None:
        return []
    forms = texts[(nums == value).to_numpy()].value_counts()
    return [(str(t), int(c), f"frequent value, {why}") for t, c in forms.items()]


# --- time ------------------------------------------------------------------------------------------

def _parse(values: pd.Series, parse: str, fmt: str | None, nums: pd.Series | None = None) -> pd.Series:
    """Parse like the Dry run does; naive times (UTC when the text carries an offset)."""
    if parse == "iso":
        out = pd.to_datetime(values, format="ISO8601", errors="coerce", utc=True).dt.tz_localize(None)
    elif parse == "format":
        out = pd.to_datetime(values, format=fmt, errors="coerce")
    elif parse == "excel_serial":
        out = pd.to_datetime(nums, unit="D", origin="1899-12-30", errors="coerce")
    elif parse == "unix_seconds":
        out = pd.to_datetime(nums, unit="s", errors="coerce")
    else:
        m = values.str.extract(QUARTER_RE)
        out = pd.to_datetime(pd.DataFrame({"year": m[0].astype("float64"),
                                           "month": (m[1].astype("float64") - 1) * 3 + 1, "day": 1}), errors="coerce")
    return pd.Series(out, index=values.index)


def _trials(col: ColumnProfile) -> list[tuple[str, str | None]]:
    trials: list[tuple[str, str | None]] = []
    if col.kind in ("date cells", "date-like text", "mixed date-like text"):
        trials = [("iso", None)] + [("format", f) for f in DATE_FORMATS + DATETIME_FORMATS] + [("quarter_label", None)]
    elif col.kind == "integer" and col.minimum is not None and col.maximum is not None:
        if 1800 <= col.minimum and col.maximum <= 2100:
            trials.append(("format", "%Y"))
        if 15000 <= col.minimum and col.maximum <= 80000:
            trials.append(("excel_serial", None))
        if 1e8 <= col.minimum and col.maximum <= 4e9:
            trials.append(("unix_seconds", None))
    elif col.kind == "number" and col.minimum is not None and 15000 <= col.minimum and (col.maximum or 0) <= 80000:
        trials.append(("excel_serial", None))
    return trials


def _try(values: pd.Series, nums: pd.Series, trials: list[tuple[str, str | None]]) -> list[tuple[str, str | None, float, pd.Series]]:
    out = []
    for parse, fmt in trials:
        try:
            parsed = _parse(values, parse, fmt, nums)
        except (ValueError, TypeError):
            continue
        out.append((parse, fmt, float(parsed.notna().mean()), parsed))
    return out


def _distinct_readings(good: list[tuple[str, str | None, float, pd.Series]]) -> list[tuple[str, str | None, float, pd.Series]]:
    """Trials that read something new: ISO and '%Y-%m-%d' read the same, and '%Y %B' reads only rows '%Y %b'
    already reads; '%d/%m' and '%m/%d' read different times. Expects the best trials first."""
    kept: list[tuple[str, str | None, float, pd.Series]] = []
    for trial in good:
        read = trial[3].notna()
        covered = any(k[3][read].notna().all() and (k[3][read] == trial[3][read]).all() for k in kept)
        if read.any() and not covered:
            kept.append(trial)
    return kept


def _time_candidates(columns: list[ColumnProfile], table: RawTable, text: dict[str, pd.Series],
                     numbers: dict[str, pd.Series]) -> list[TimeCandidate]:
    cands: list[TimeCandidate] = []
    date_only: list[tuple[ColumnProfile, str, str | None]] = []
    for col in columns:
        trials = _trials(col)
        if not trials:
            continue
        t = text[col.name]
        mask = (t != "").to_numpy()
        idx = np.flatnonzero(mask)
        pick = idx[np.linspace(0, len(idx) - 1, min(SAMPLE, len(idx))).astype(int)]
        results = _try(t.iloc[pick], numbers[col.name].iloc[pick], trials)
        good = [r for r in results if r[2] >= 0.9]
        if good:
            readings = _distinct_readings(sorted(good, key=lambda r: -r[2]))
            parse, fmt = readings[0][0], readings[0][1]
            cand = _full_candidate([col.name], t, numbers[col.name], parse, fmt, mask)
            for other in readings[1:]:
                cand.notes.append(f"also reads {other[2]:.0%} with {_spec(other[0], other[1])}, giving different times")
            cands.append(cand)
            if cand.midnight and cand.distinct > 1:
                date_only.append((col, parse, fmt))
        elif col.kind == "mixed date-like text":
            parts = [(_spec(p, f), s, str(t.iloc[pick][r.notna()].iloc[0])) for p, f, s, r in _distinct_readings(
                sorted([r for r in results if r[2] >= 0.03], key=lambda r: -r[2]))]
            if parts:
                cands.append(TimeCandidate([col.name], "mixed", None, sum(s for _, s, _ in parts), parts=parts,
                                           rows=len(t)))

    hour_name = re.compile(r"^(?:h|hr|hrs|hour|hours|stunde|heure|ora)$", re.IGNORECASE)
    partners = [c for c in columns if c.kind == "time of day"
                or (c.kind == "integer" and c.minimum is not None and c.minimum >= 0 and (c.maximum or 99) <= 23
                    and (c.distinct >= 20 or hour_name.match(c.name.strip())))]
    for col, parse, fmt in date_only:
        base = "%Y-%m-%d" if parse == "iso" else fmt
        if parse not in ("iso", "format"):
            continue
        for partner in partners:
            joined = (text[col.name] + " " + text[partner.name]).str.strip()
            mask = ((text[col.name] != "") & (text[partner.name] != "")).to_numpy()
            idx = np.flatnonzero(mask)
            pick = idx[np.linspace(0, len(idx) - 1, min(SAMPLE, len(idx))).astype(int)]
            for tf in TIME_OF_DAY_FORMATS:
                trial = _try(joined.iloc[pick], joined.iloc[pick], [("format", f"{base} {tf}")])
                if trial and trial[0][2] >= 0.9:
                    cands.append(_full_candidate([col.name, partner.name], joined, None, "format", f"{base} {tf}", mask))
                    break
    cands.sort(key=lambda c: (c.parse != "mixed", c.distinct, c.share), reverse=True)
    return cands[:5]


def _spec(parse: str, fmt: str | None) -> str:
    return f"format '{fmt}'" if parse == "format" else parse


def _full_candidate(columns: list[str], values: pd.Series, nums: pd.Series | None, parse: str, fmt: str | None,
                    mask: np.ndarray) -> TimeCandidate:
    parsed = _parse(values[mask], parse, fmt, None if nums is None else nums[mask])
    ok = parsed.dropna()
    cand = TimeCandidate(columns, parse, fmt, float(len(ok) / max(len(parsed), 1)), rows=int(mask.sum()))
    if not len(ok):
        return cand
    cand.first, cand.last = (str(x)[:19] for x in (ok.min(), ok.max()))
    cand.order = ("ascending" if ok.is_monotonic_increasing else "descending" if ok.is_monotonic_decreasing
                  else "unsorted")
    uniq = np.unique(ok.to_numpy(dtype="datetime64[ns]"))          # sorted
    cand.distinct = len(uniq)
    stamps = pd.DatetimeIndex(uniq)
    midnight = bool((stamps.normalize() == stamps).all())
    cand.midnight = midnight
    if midnight and bool((stamps.day == 1).all()) and len(stamps) > 1:
        months = np.diff(stamps.year * 12 + stamps.month)
        values_, counts = np.unique(months, return_counts=True)
        cand.spacing = [(f"{v} month{'s' if v != 1 else ''}", c / len(months)) for v, c in
                        sorted(zip(values_, counts), key=lambda x: -x[1])[:3]]
        cand.notes.append("every time is the first of a month")
    elif len(stamps) > 1:
        secs = np.diff(uniq.astype("datetime64[s]").astype(np.int64))
        values_, counts = np.unique(secs, return_counts=True)
        cand.spacing = [(_duration(int(v)), c / len(secs)) for v, c in sorted(zip(values_, counts), key=lambda x: -x[1])[:3]]
        if midnight:
            weekend = float((stamps.day_of_week >= 5).mean())
            cand.notes.append("no time on a Saturday or Sunday" if weekend == 0 else f"{weekend:.0%} of days are Saturday or Sunday")
    if midnight:
        cand.notes.append("every time is at midnight (dates only)")
    if parse == "iso" and values[mask].str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", na=False).any():
        cand.notes.append("the text carries a UTC offset")
    return cand


def _duration(seconds: int) -> str:
    for unit, size in (("week", 604800), ("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds % size == 0 and seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''}"
    return f"{seconds} seconds"


# --- relationships and entities ----------------------------------------------------------------------

def _relationships(columns: list[ColumnProfile], numbers: dict[str, pd.Series], times: list[TimeCandidate]) -> list[str]:
    """Columns that equal the sum or difference of two others in at least 99% of rows."""
    time_cols = {c for t in times for c in t.columns}
    names = [c.name for c in columns if c.kind in ("integer", "number") and c.name not in time_cols
             and c.distinct >= 3                      # flags and codes add up by chance
             and not (c.note or "").startswith(("counts up", "unique", "the same"))][:25]
    if len(names) < 3:
        return []
    frame = pd.DataFrame({n: numbers[n] for n in names})
    frame = frame.iloc[np.linspace(0, len(frame) - 1, min(5000, len(frame))).astype(int)].to_numpy()
    found: list[str] = []
    seen: set[frozenset] = set()
    steps = [_rounding_step(frame[:, i]) for i in range(len(names))]

    def holds(x: np.ndarray, y: np.ndarray, rounding: float) -> bool:
        ok = ~(np.isnan(x) | np.isnan(y))
        if ok.sum() < 20:
            return False
        # Values written to a decimal step (0.1) may be off by their rounding, but never by more than
        # 0.01% of the value: integers that add up must add up exactly.
        tol = np.minimum(rounding, 1e-4 * np.abs(x[ok])) + 1e-9
        return bool(np.mean(np.abs(x[ok] - y[ok]) <= tol) >= 0.99)

    # sums first, so 'cnt = casual + registered' is found rather than 'casual = cnt - registered'
    for form in ("sum", "difference"):
        for a in range(len(names)):
            for b in range(len(names)):
                for c in range(len(names)):
                    if len({a, b, c}) < 3 or frozenset((a, b, c)) in seen or (form == "sum" and c < b):
                        continue
                    y, z = frame[:, b], frame[:, c]
                    if not np.nanmax(np.abs(y), initial=0) or not np.nanmax(np.abs(z), initial=0):
                        continue
                    tol = 1.5 * max(steps[a], steps[b], steps[c])     # each value rounded by up to half a step
                    if holds(frame[:, a], y + z if form == "sum" else y - z, tol):
                        found.append(f"{names[a]} = {names[b]} {'+' if form == 'sum' else '-'} {names[c]}")
                        seen.add(frozenset((a, b, c)))
    return found[:10]


def _rounding_step(values: np.ndarray) -> float:
    """The decimal step the values are written to (0.1 for 162063.7), or 0 if they have more than 6 decimals."""
    v = values[~np.isnan(values)]
    for k in range(7):
        scaled = v * 10 ** k
        if np.all(np.abs(scaled - np.round(scaled)) < 1e-6):
            return 10.0 ** -k
    return 0.0


def _entities(prof: FileProfile, table: RawTable, text: dict[str, pd.Series]) -> None:
    """When several rows share a time: which column tells them apart."""
    cands = [c for c in prof.time_candidates if c.parse != "mixed" and c.share >= 0.9]
    if not cands:
        return
    best = cands[0]
    values = (text[best.columns[0]] if len(best.columns) == 1
              else (text[best.columns[0]] + " " + text[best.columns[1]]).str.strip())
    prof.rows_per_time = best.rows / max(best.distinct, 1)
    if prof.rows_per_time <= 1.05:
        return
    out = []
    for col in prof.columns:
        if col.name in best.columns or not 2 <= col.distinct <= min(2000, max(prof.n_data_rows // 2, 2)):
            continue
        if col.kind not in ("text", "mostly numbers") and not (col.kind == "integer" and col.distinct <= 200):
            continue
        shared = int(pd.DataFrame({"t": values, "e": text[col.name]}).duplicated(keep=False).sum())
        if shared < prof.n_data_rows:          # the column separates at least some rows
            out.append((col.name, col.distinct, shared))
    prof.entity_candidates = sorted(out, key=lambda x: (x[2], x[1]))[:6]


# --- rendering ---------------------------------------------------------------------------------------

def _cut(text: str) -> str:
    return text if len(text) <= CELL_CHARS else text[:CELL_CHARS - 1] + "…"


def _value(text: str, privacy: Privacy) -> str:
    return _cut(text) if privacy == "full" else _cut(shape(text))


def _pct(share: float) -> str:
    return "<1%" if 0 < share < 0.005 else f"{share:.0%}"


def _num(x: float) -> str:
    return f"{x:,.0f}" if float(x).is_integer() else f"{x:,.4g}"


def _render(p: FileProfile, privacy: Privacy) -> str:
    out: list[str] = [f"File: {file_label(p.file, privacy)} ({p.kind}, {p.size_bytes / 1024:,.0f} KB). "
                      f"Privacy level: {privacy}."]
    if p.encoding:
        out.append(f"Encoding: {p.encoding}. Separator guess: {p.delimiter!r} ({p.delimiter_note}).")
    if p.kind == "Excel workbook":
        out.append("Sheets: " + "; ".join(f"'{s.name}' ({s.n_rows:,} rows x {s.n_cols} columns)" for s in p.sheets))

    # Rows: the first main sheet in full; the other main sheets have the same columns, so only their names;
    # up to three other sheets briefly.
    if privacy != "schema":
        first_main = p.main_sheets[0] if p.main_sheets else ""
        others = [s for s in p.sheets if s.name and s.name not in p.main_sheets]
        for s in [s for s in p.sheets if s.name == first_main] + others[:3]:
            main = s.name == first_main
            title = f"sheet '{s.name}'" if s.name else "the file"
            out.append(f"\nFirst rows of {title} (row number: cells separated by ' | '):")
            header = p.layout_guess.header_row if (p.layout_guess and main) else None
            for n, cells in (s.top if main else s.top[:5]):
                out.append(f"{n}: " + _row(cells, privacy, verbatim=(n == header)))
            if main and s.bottom:
                out.append("Last rows:")
                out += [f"{n}: " + _row(cells, privacy, verbatim=False) for n, cells in s.bottom]
        if len(others) > 3:
            out.append(f"(rows of {len(others) - 3} more sheets not shown: {[s.name for s in others[3:]]})")

    if p.problem:
        out.append(f"\nNo table found: {p.problem}.")
        return "\n".join(out)
    lay = p.layout_guess
    assert lay is not None
    stacked = ""
    if len(p.main_sheets) > 1:
        names = p.main_sheets if len(p.main_sheets) <= 6 else p.main_sheets[:3] + ["..."] + p.main_sheets[-2:]
        stacked = f" in {len(p.main_sheets)} sheets with the same columns, stacked: {names}"
    out.append(f"\nTable guess: header row {lay.header_row if lay.header_row else 'none (columns are named column_1, column_2, ...)'}, "
               f"first data row {lay.first_data_row}" + (f", last data row {lay.last_data_row} (rows below look like notes)"
                                                           if lay.last_data_row else "")
               + f"; {p.n_data_rows:,} data rows{stacked}.")
    styles = ", ".join(f"{k}: {v:,}" for k, v in p.number_styles.items() if v)
    out.append(f"Numbers written as text: {styles or 'none'}. Decimal mark guess: '{lay.decimal_mark}'.")

    out.append("\nColumns (filled/blank; kind; distinct values; details):")
    for c in p.columns:
        out.append("- " + _column_line(c, privacy))

    out.append("\nTime candidates:" if p.time_candidates else "\nTime candidates: none found.")
    for t in p.time_candidates:
        out.append("- " + _time_line(t, privacy))

    out.append("\nRows:")
    out.append(f"- {p.exact_copies:,} rows are exact copies of an earlier row.")
    if p.repeated_across_sheets is not None:
        out.append(f"- {p.repeated_across_sheets:,} rows of a later sheet repeat a row of an earlier sheet.")
    if p.rows_per_time is not None and p.rows_per_time > 1.05:
        out.append(f"- {p.rows_per_time:,.2f} rows per distinct time of the first time candidate.")
        if p.entity_candidates:
            out.append("- Columns that tell rows with the same time apart (rows still sharing a time with another "
                       "row when time and this column are combined):")
            out += [f"    {name}: {distinct:,} distinct; {shared:,} rows still share" for name, distinct, shared in p.entity_candidates]
        if not p.entity_candidates or all(shared for _, _, shared in p.entity_candidates):
            out.append("- No single column separates rows with the same time: the rows may be events to aggregate.")
    if p.relationships:
        out.append("- In at least 99% of rows: " + "; ".join(p.relationships) + ".")
    return "\n".join(out)


def _row(cells: list[str], privacy: Privacy, verbatim: bool) -> str:
    shown = [_cut(c) if verbatim or privacy == "full" else _value(c, privacy) for c in cells[:ROW_CELLS]]
    more = f" | … (+{len(cells) - ROW_CELLS} more)" if len(cells) > ROW_CELLS else ""
    return " | ".join(shown) + more


def _column_line(c: ColumnProfile, privacy: Privacy) -> str:
    parts = [f"{c.name}: {c.filled:,}/{c.blank:,}", c.kind, f"{c.distinct:,} distinct"]
    if privacy != "schema":
        if c.minimum is not None and privacy == "full":
            parts.append(f"range {_num(c.minimum)} to {_num(c.maximum)}")
        if c.frequent and privacy == "full":
            parts.append("frequent: " + ", ".join(f"{_value(v, privacy)} x{n:,}" for v, n in c.frequent))
        elif c.samples:
            parts.append("e.g. " + ", ".join(dict.fromkeys(_value(v, privacy) for v in c.samples)))
        if c.markers:
            parts.append("possible missing-value markers: " + ", ".join(f"'{t}' x{n:,} ({why})" for t, n, why in c.markers))
        if c.text_cells:
            count, distinct, examples = c.text_cells
            parts.append(f"{count:,} cells are text ({distinct:,} different), e.g. "
                         + ", ".join(_value(e, privacy) for e in examples))
    else:
        if c.markers:
            parts.append(f"{len(c.markers)} possible missing-value marker(s), values hidden")
        if c.text_cells:
            parts.append(f"{c.text_cells[0]:,} cells are text ({c.text_cells[1]:,} different)")
    if c.note:
        parts.append(c.note)
    return "; ".join(parts)


def _time_line(t: TimeCandidate, privacy: Privacy) -> str:
    cols = " + ".join(t.columns)
    if t.parse == "mixed":
        parts = ", ".join(f"{share:.0%} read with {spec}" + (f" (e.g. {_value(ex, privacy)})" if privacy != "schema" else "")
                          for spec, share, ex in t.parts)
        return f"{cols}: mixed labels, no single format reads 90%: {parts}"
    line = f"{cols}{' joined with a space' if len(t.columns) > 1 else ''}: {t.share:.1%} read with {_spec(t.parse, t.format)}"
    if t.distinct:
        if privacy == "full":
            line += f"; {t.first} to {t.last}"
        line += f"; {t.order} in file order; {t.distinct:,} distinct times in {t.rows:,} rows"
    if t.spacing:
        line += "; spacing " + ", ".join(f"{label} ({_pct(share)})" for label, share in t.spacing)
    if t.notes:
        line += "; " + "; ".join(t.notes)
    return line
