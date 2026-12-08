"""Apply an Import plan to its file without writing anything, and report what fails.

Pydantic has already checked the plan's form; the Dry run checks its content against the real file.
Errors mean the plan cannot be converted; warnings mean it can, but something needs a look. Messages
name rows and values, because they go back to the model as feedback and to the person importing.

Nothing is repaired here. Missing values stay missing (NaN or None), gaps in a regular time grid are
counted and left empty, and rows are only sorted by time.
"""

from __future__ import annotations

import json
import re
import warnings
import zoneinfo
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .privacy import Privacy, file_label, mask_example, shape
from .reading import RawTable, ReadError, cell_text, read_table, repeated_rows, to_numbers
from .schema import REGULAR_STEP_SECONDS, ImportPlan, Layout, SignalSpec, TimeSpec, used_columns

MAX_BAD_SHARE = 0.01          # more unreadable cells than this in a column is an error, fewer a warning
MAX_EXAMPLES = 5
MAX_GRID_FACTOR = 3           # a regular grid may hold at most this many slots per observed time
MIN_BUSIEST_FILL = 0.2        # with aggregate_rows, the busiest record should have rows in this share of its buckets
SUB_DAILY = {"minute", "quarter_hour", "half_hour", "hourly"}
PERIOD_CODE = {"monthly": "M", "quarterly": "Q", "yearly": "Y"}
FLOOR = {"minute": "min", "quarter_hour": "15min", "half_hour": "30min", "hourly": "h", "daily": "D",
         "business_daily": "D"}
OFFSET_AT_END = re.compile(r"(?:Z|[+-]\d{2}:?\d{2})$")
QUARTER_LABEL = re.compile(r"^(\d{4})\s*-?\s*Q([1-4])$", re.IGNORECASE)


@dataclass
class Issue:
    message: str
    examples: list[str] = field(default_factory=list)

    def render(self, prefix: str, privacy: Privacy = "full") -> str:
        lines = [f"{prefix}: {self.message}"]
        shown = [mask_example(e, privacy) for e in self.examples[:MAX_EXAMPLES]]
        lines += [f"    {e}" for e in shown if e is not None]
        if privacy == "schema" and self.examples:
            lines.append(f"    ({len(self.examples)} example(s) not shown at privacy level 'schema')")
        return "\n".join(lines)


@dataclass
class SeriesValues:
    """One Signal's values for one Record, aligned with the Record's times."""

    spec: SignalSpec
    values: np.ndarray        # float64 with NaN for missing, or object with None (categorical)

    @property
    def n_missing(self) -> int:
        if self.values.dtype == object:
            return int(sum(v is None for v in self.values))
        return int(np.isnan(self.values).sum())


@dataclass
class PreparedRecord:
    """What one Record will hold: its entity, its times and one array per Signal."""

    entity: dict[str, str]
    times: np.ndarray                 # datetime64[us], ascending; for a regular axis every grid slot
    step_seconds: int | None          # step of a regular axis; None for an irregular axis
    series: list[SeriesValues]
    n_gaps: int                       # grid slots or calendar periods with no row in the file

    @property
    def label(self) -> str:
        return ", ".join(self.entity.values()) if self.entity else "(one entity)"


@dataclass
class DryRunReport:
    plan: ImportPlan
    file: Path
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    notes: list[Issue] = field(default_factory=list)       # done as the plan asked; shown, never sent back for review
    records: list[PreparedRecord] = field(default_factory=list)
    rows_read: int = 0
    rows_kept: int = 0
    time_basis: str = "wall_clock"    # "utc" when the times carried an offset or a stated zone was applied

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, message: str, examples: list[str] | None = None) -> None:
        self.errors.append(Issue(message, examples or []))

    def warn(self, message: str, examples: list[str] | None = None) -> None:
        self.warnings.append(Issue(message, examples or []))

    def note(self, message: str, examples: list[str] | None = None) -> None:
        self.notes.append(Issue(message, examples or []))

    def summary(self, max_records: int = 5, max_signals: int = 12, privacy: Privacy = "full") -> str:
        """Plain-text result, for the person importing and as feedback to the model.

        At 'masked' entity names and examples become shapes and times are left out; at 'schema' no
        example is shown and records are only numbered (see privacy.py)."""
        plan = self.plan
        if plan.outcome != "import":
            return f"Nothing to import: outcome '{plan.outcome}' ({plan.outcome_reason})."
        lines = [f"Dry run of {file_label(self.file.name, privacy)}: {len(self.errors)} error(s), "
                 f"{len(self.warnings)} warning(s)."]
        lines += [i.render("ERROR", privacy) for i in self.errors]
        lines += [i.render("WARNING", privacy) for i in self.warnings]
        lines += [i.render("NOTE", privacy) for i in self.notes]
        if self.rows_read:
            lines.append(f"Rows: {self.rows_read:,} read, {self.rows_kept:,} kept after filters and duplicates.")
        if self.records:
            basis = "UTC" if self.time_basis == "utc" else "wall-clock, no time zone applied"
            lines.append(f"Records: {len(self.records)}; times are {basis}.")
            empty = ("empty bucket(s), 0 for sums and counts" if plan.empty_buckets == "zero" else "gap(s)")
            for n, rec in enumerate(self.records[:max_records], start=1):
                label = (rec.label if privacy == "full" or not rec.entity else
                         shape(rec.label) if privacy == "masked" else f"record {n}")
                span = ""
                if privacy == "full":
                    first, last = (str(t)[:16].replace("T", " ") for t in (rec.times[0], rec.times[-1]))
                    span = f", {first} to {last}"
                lines.append(f"- {label}: {len(rec.times):,} times{span}, {rec.n_gaps:,} {empty}")
                for sv in rec.series[:max_signals]:
                    n = len(sv.values)
                    lines.append(f"    {sv.spec.name}: {n - sv.n_missing:,} values, {sv.n_missing:,} missing")
                if len(rec.series) > max_signals:
                    lines.append(f"    ... {len(rec.series) - max_signals} more signals")
            if len(self.records) > max_records:
                lines.append(f"- ... {len(self.records) - max_records} more records")
        return "\n".join(lines)


def dry_run(plan: ImportPlan, path: str | Path) -> DryRunReport:
    """Apply `plan` to the file at `path`. Records are filled only when there is no error."""
    report = DryRunReport(plan=plan, file=Path(path))
    if plan.outcome != "import":
        return report
    assert plan.layout is not None and plan.time is not None   # guaranteed by the schema validator
    try:
        table = read_table(report.file, plan.layout)
    except ReadError as exc:
        report.error(str(exc))
        return report
    report.rows_read = len(table.frame)
    if not _check_columns(plan, table, report):
        return report
    _check_units(plan, report)

    # object dtype keeps None as None (pandas' own string dtype would turn it into NaN)
    text = {c: table.frame[c].map(cell_text).astype(object) for c in used_columns(plan)}
    keep = _apply_filters(plan, table, text, report)
    if report.errors:
        return report
    if plan.duplicate_rows != "keep":
        dup = repeated_rows(table, plan.duplicate_rows) & keep
        what = ("rows of a later sheet repeat a row of an earlier sheet" if plan.duplicate_rows == "drop_repeated_across_sheets"
                else "rows are exact copies of an earlier row")
        if dup.any():
            report.note(f"{int(dup.sum()):,} {what} and were dropped",
                        [table.where(i) for i in np.flatnonzero(dup)[:MAX_EXAMPLES]])
        else:
            report.warn(f"duplicate_rows is '{plan.duplicate_rows}', but no such rows were found")
        keep &= ~dup
    positions = np.flatnonzero(keep)
    report.rows_kept = len(positions)
    if not len(positions):
        report.error("no rows are left after the row filters and duplicate removal")
        return report

    sub = table.frame.iloc[positions].reset_index(drop=True)
    sub_text = {c: t.iloc[positions].reset_index(drop=True) for c, t in text.items()}
    where = [table.where(int(i)) for i in positions]

    times, time_ok = _parse_times(plan.time, sub, sub_text, plan.layout, where, report)
    if report.errors:
        return report
    values = _signal_values(plan, sub, sub_text, plan.layout, where, report)
    if report.errors:
        return report

    work = pd.DataFrame({"__key": _entity_keys(plan, sub_text), "__time": times})
    for name, arr in values.items():
        work[name] = arr
    work = work[time_ok].reset_index(drop=True)
    if plan.aggregate_rows:
        work = _aggregate(plan, work)
    else:
        _check_unique_times(plan, work, report)
    if report.errors:
        return report

    # one error or warning per kind of problem, with one example per record
    problems: dict[str, list[str]] = {}
    notices: dict[str, list[str]] = {}
    records = [_shape_record(plan, key, grp, problems, notices) for key, grp in work.groupby("__key", sort=True)]
    for message, examples in problems.items():
        report.error(f"{len(examples)} of {len(records)} record(s): {message}", examples)
    for message, examples in notices.items():
        report.warn(f"{len(examples)} of {len(records)} record(s): {message}", examples)
    if report.errors:
        return report
    report.records = [r for r in records if r is not None]
    if plan.aggregate_rows:
        _check_bucket_size(plan, work, report)
    for i, sig in enumerate(plan.signals):
        if all(_missing_mask(rec.series[i].values).all() for rec in report.records):
            report.warn(f"signal '{sig.name}' has no value at all")
    return report


# --- columns and units ----------------------------------------------------------------------------

def _check_columns(plan: ImportPlan, table: RawTable, report: DryRunReport) -> bool:
    available = table.columns
    missing = sorted(used_columns(plan) - set(available))
    if missing:
        report.error(f"columns not in the file: {missing}. Columns in the file: {available}")
        return False
    dropped = {d.column for d in plan.dropped_columns}
    unknown_dropped = sorted(dropped - set(available))
    if unknown_dropped:
        report.warn(f"dropped_columns names columns not in the file: {unknown_dropped}")
    unaccounted = [c for c in available if c not in used_columns(plan) | dropped]
    if unaccounted:
        report.warn(f"columns neither used nor listed in dropped_columns: {unaccounted}")
    return True


def _check_units(plan: ImportPlan, report: DryRunReport) -> None:
    from timenet.types import TimeSeriesSpec   # the exact check TimeNet applies when writing

    for sig in plan.signals:
        if sig.unit is None:
            continue
        try:
            TimeSeriesSpec(spec_type="unit_check", name="unit check", unit_value=sig.unit)
        except Exception:
            report.error(f"signal '{sig.name}': unit '{sig.unit}' is not a pint unit; set unit to null "
                         f"and unit_label to '{sig.unit}'")


# --- rows -----------------------------------------------------------------------------------------

_numbers = to_numbers


def _apply_filters(plan: ImportPlan, table: RawTable, text: dict[str, pd.Series], report: DryRunReport) -> np.ndarray:
    keep = np.ones(len(table.frame), dtype=bool)
    for f in plan.row_filters:
        t = text[f.column]
        op, vals = f.operator, f.values
        if op in ("greater_than", "less_than"):
            try:
                threshold = float(vals[0])
            except ValueError:
                report.error(f"row filter on '{f.column}': '{vals[0]}' is not a number")
                continue
            nums = _numbers(table.frame[f.column], t, plan.layout).to_numpy()
            mask = nums > threshold if op == "greater_than" else nums < threshold
            mask = np.where(np.isnan(nums), False, mask)
        elif op in ("matches", "not_matches"):
            with warnings.catch_warnings():     # a pattern with groups is fine here; pandas only warns about it
                warnings.simplefilter("ignore", UserWarning)
                hit = t.str.contains(vals[0], regex=True, na=False).to_numpy()
            mask = hit if op == "matches" else ~hit
        else:
            mask = {
                "equals": lambda: (t == vals[0]).to_numpy(),
                "not_equals": lambda: (t != vals[0]).to_numpy(),
                "in": lambda: t.isin(vals).to_numpy(),
                "not_in": lambda: (~t.isin(vals)).to_numpy(),
                "is_blank": lambda: (t == "").to_numpy(),
                "is_not_blank": lambda: (t != "").to_numpy(),
            }[op]()
        if not mask.any():
            report.warn(f"row filter on '{f.column}' ({op} {vals}) keeps no row",
                        [f"values in the column: {sorted(t.unique())[:MAX_EXAMPLES]}"])
        keep &= mask
    return keep


# --- time -----------------------------------------------------------------------------------------

def _parse_times(spec: TimeSpec, sub: pd.DataFrame, text: dict[str, pd.Series], layout: Layout,
                 where: list[str], report: DryRunReport) -> tuple[pd.Series, np.ndarray]:
    """Times as naive datetime64 (UTC if `report.time_basis` is 'utc'), and which rows parsed."""
    joined = text[spec.columns[0]]
    if len(spec.columns) == 2:
        joined = (joined + " " + text[spec.columns[1]]).str.strip()
    with_offset = joined.str.contains(OFFSET_AT_END, na=False)
    try:
        if spec.parse == "iso":
            if with_offset.any() and not with_offset[joined != ""].all():
                report.error("some times carry a UTC offset and some do not",
                             [f"{where[i]}: '{joined[i]}'" for i in np.flatnonzero(~with_offset)[:MAX_EXAMPLES]])
                return joined, np.zeros(len(joined), dtype=bool)
            parsed = pd.to_datetime(joined, format="ISO8601", errors="coerce", utc=True).dt.tz_localize(None)
            if with_offset.any():
                report.time_basis = "utc"
        elif spec.parse == "format":
            has_z = "%z" in (spec.format or "")
            parsed = pd.to_datetime(joined, format=spec.format, errors="coerce", utc=has_z)
            if has_z:
                parsed, report.time_basis = parsed.dt.tz_localize(None), "utc"
        elif spec.parse in ("excel_serial", "unix_seconds"):
            nums = _numbers(sub[spec.columns[0]], text[spec.columns[0]], layout)
            if spec.parse == "excel_serial":
                parsed = pd.to_datetime(nums, unit="D", origin="1899-12-30", errors="coerce")
            else:
                parsed, report.time_basis = pd.to_datetime(nums, unit="s", errors="coerce"), "utc"
        else:   # quarter_label
            m = joined.str.extract(QUARTER_LABEL)
            month = (m[1].astype("float64") - 1) * 3 + 1
            parsed = pd.to_datetime(pd.DataFrame({"year": m[0].astype("float64"), "month": month, "day": 1}),
                                    errors="coerce")
    except (ValueError, TypeError) as exc:
        report.error(f"time cannot be parsed with parse='{spec.parse}' format={spec.format!r}: {exc}")
        return joined, np.zeros(len(joined), dtype=bool)
    parsed = pd.Series(parsed, index=joined.index).astype("datetime64[us]")

    if spec.timezone and report.time_basis == "wall_clock":
        try:
            zone = zoneinfo.ZoneInfo(spec.timezone)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            report.error(f"time.timezone '{spec.timezone}' is not an IANA time zone name")
            return parsed, np.zeros(len(parsed), dtype=bool)
        if spec.frequency in SUB_DAILY or spec.frequency == "irregular":
            local = parsed.dt.tz_localize(zone, ambiguous="NaT", nonexistent="NaT")
            changed = local.isna() & parsed.notna()
            if changed.any():
                report.warn(f"{int(changed.sum())} times are ambiguous or do not exist in {spec.timezone} "
                            "(daylight-saving change) and were left out",
                            [f"{where[i]}: '{joined[i]}'" for i in np.flatnonzero(changed)[:MAX_EXAMPLES]])
            parsed = local.dt.tz_convert("UTC").dt.tz_localize(None).astype("datetime64[us]")
            report.time_basis = "utc"

    ok = parsed.notna().to_numpy()
    bad = np.flatnonzero(~ok)
    if len(bad):
        examples = [f"{where[i]}: '{joined[i]}'" for i in bad[:MAX_EXAMPLES]]
        share = len(bad) / len(ok)
        message = (f"{len(bad):,} of {len(ok):,} kept rows ({share:.1%}) have a time that cannot be read with "
                   f"parse='{spec.parse}'" + (f" format='{spec.format}'" if spec.format else ""))
        if share > MAX_BAD_SHARE:
            report.error(message + "; fix the time spec, or filter out rows that are not data", examples)
        else:
            report.warn(message + "; these rows were left out", examples)
    return parsed, ok


# --- values ---------------------------------------------------------------------------------------

def _numeric_markers(markers: list[str]) -> list[float]:
    out = []
    for m in markers:
        try:
            out.append(float(m.replace(",", ".")))
        except ValueError:
            continue
    return out


def _missing_mask(values: np.ndarray) -> np.ndarray:
    if values.dtype == object:
        return np.array([v is None for v in values], dtype=bool)
    return np.isnan(values)


def _column_values(column: str, numeric: bool, sub: pd.DataFrame, text: dict[str, pd.Series], layout: Layout,
                   markers: list[str], where: list[str], label: str, report: DryRunReport) -> np.ndarray:
    t = text[column]
    missing = (t == "") | t.isin(markers)
    if not numeric:
        return t.where(~missing, None).to_numpy(dtype=object)
    nums = _numbers(sub[column], t, layout)
    # A numeric marker matches by value too: "-200" also catches "-200,0" and an Excel -200.0.
    for value in _numeric_markers(markers):
        missing |= nums == value
    bad = (~missing & nums.isna()).to_numpy()
    if bad.any():
        examples = [f"{where[i]}: '{t[i]}'" for i in np.flatnonzero(bad)[:MAX_EXAMPLES]]
        message = f"{label}: {int(bad.sum()):,} of {len(t):,} cells in '{column}' are not numbers"
        if bad.mean() > MAX_BAD_SHARE:
            report.error(message + "; if such a text means 'no value', add it to missing_markers", examples)
        else:
            report.warn(message + "; they are treated as missing", examples)
    return nums.where(~missing).to_numpy(dtype="float64")


def _signal_values(plan: ImportPlan, sub: pd.DataFrame, text: dict[str, pd.Series], layout: Layout,
                   where: list[str], report: DryRunReport) -> dict[str, np.ndarray]:
    values: dict[str, np.ndarray] = {}
    for i, sig in enumerate(plan.signals):
        label = f"signal '{sig.name}'"
        if sig.aggregate == "count_rows":
            values[f"__s{i}"] = np.ones(len(sub), dtype="float64")
            continue
        assert sig.column is not None
        numeric_input = sig.kind == "numeric" and sig.aggregate != "count_distinct"   # distinct values are counted as text
        arr = _column_values(sig.column, numeric_input, sub, text, layout, plan.missing_markers,
                             where, label, report)
        if sig.multiply_by is not None:
            arr = arr * _column_values(sig.multiply_by, True, sub, text, layout, plan.missing_markers,
                                       where, label, report)
        values[f"__s{i}"] = arr
    value_columns = {s.column for s in plan.signals} | {s.multiply_by for s in plan.signals}
    seen = set().union(*(set(text[c].unique()) for c in value_columns if c is not None)) if value_columns - {None} else set()
    unseen = [m for m in plan.missing_markers if m not in seen]
    if unseen:
        report.warn(f"missing_markers never occur in the signal columns: {unseen}")
    return values


def _entity_keys(plan: ImportPlan, text: dict[str, pd.Series]) -> pd.Series:
    n = len(next(iter(text.values())))
    if not plan.entity_columns:
        return pd.Series([""] * n, dtype=object)
    combos = list(zip(*(text[c].tolist() for c in plan.entity_columns)))
    encoded = {combo: json.dumps(list(combo), ensure_ascii=False) for combo in set(combos)}
    return pd.Series([encoded[c] for c in combos], dtype=object)


# --- aggregation and uniqueness -------------------------------------------------------------------

def _bucket(times: pd.Series, frequency: str) -> pd.Series:
    if frequency == "weekly":
        return times.dt.to_period("W-SUN").dt.start_time
    if frequency in PERIOD_CODE:
        return times.dt.to_period(PERIOD_CODE[frequency]).dt.start_time
    return times.dt.floor(FLOOR[frequency])


def _aggregate(plan: ImportPlan, work: pd.DataFrame) -> pd.DataFrame:
    assert plan.time is not None
    work = work.assign(__time=_bucket(work["__time"], plan.time.frequency).astype("datetime64[us]"))
    grouped = work.groupby(["__key", "__time"], sort=True)
    out = pd.DataFrame(index=grouped.size().index)
    for i, sig in enumerate(plan.signals):
        col = grouped[f"__s{i}"]
        out[f"__s{i}"] = {
            "sum": lambda: col.sum(min_count=1), "mean": col.mean, "min": col.min, "max": col.max,
            "first": col.first, "last": col.last, "count_distinct": col.nunique, "count_rows": grouped.size,
        }[sig.aggregate]()
    return out.reset_index()


def _bucket_name(frequency: str) -> str:
    return {"daily": "day", "business_daily": "day", "weekly": "week"}.get(
        frequency, frequency.removesuffix("ly")).replace("_", " ")


def _check_bucket_size(plan: ImportPlan, work: pd.DataFrame, report: DryRunReport) -> None:
    """Warn when the time bucket is so fine that even the busiest record has rows in few of its buckets
    (minutes for a shop's receipts): the dataset is then mostly zeros or gaps, which is rarely what is
    wanted. The busiest record, not all of them, so that a few quiet entities (a country with three
    orders a year) do not make a sensible bucket look too fine."""
    assert plan.time is not None
    filled = work.groupby("__key", sort=True).size().to_numpy()      # one row per bucket with rows
    total = filled + np.array([rec.n_gaps for rec in report.records])
    busiest = int(np.argmax(filled / total))
    share = filled[busiest] / total[busiest]
    if share >= MIN_BUSIEST_FILL:
        return
    bucket, freq = _bucket_name(plan.time.frequency), plan.time.frequency
    empty = "0 for sums and counts" if plan.empty_buckets == "zero" else "no value"
    rec = report.records[busiest]
    report.warn(f"even the busiest record has rows in only {share:.0%} of its {bucket}s ({filled[busiest]:,} of "
                f"{total[busiest]:,}); the others get {empty}. Unless the Intent asks for {freq} values, use a "
                f"coarser time.frequency (for receipts, orders and bookings usually daily), so that most "
                f"buckets hold rows", [rec.label] if rec.entity else None)


def _check_unique_times(plan: ImportPlan, work: pd.DataFrame, report: DryRunReport) -> None:
    dup = work.duplicated(["__key", "__time"], keep=False)
    if not dup.any():
        return
    pairs = work.loc[dup, ["__key", "__time"]].drop_duplicates().head(MAX_EXAMPLES)
    examples = [f"{json.loads(k) if k else '(one entity)'} at {str(t)[:19]}" for k, t in pairs.itertuples(index=False)]
    report.error(f"{int(dup.sum()):,} rows share their entity and time with another row; add the column that "
                 "tells them apart to entity_columns, or set aggregate_rows if they are events to combine",
                 examples)


# --- time axis per record -------------------------------------------------------------------------

ZERO_WHEN_EMPTY = {"sum", "count_rows", "count_distinct"}


def _place(plan: ImportPlan, arrays: list[np.ndarray], index: np.ndarray, size: int) -> list[SeriesValues]:
    """Put each signal's values at `index` of a complete sequence of `size` times.

    Empty slots stay missing, except for sums and counts when empty_buckets is 'zero': there an empty
    bucket of a complete event log means nothing happened, so the value is 0.
    """
    zero = plan.aggregate_rows and plan.empty_buckets == "zero"
    series = []
    for sig, arr in zip(plan.signals, arrays):
        full = np.full(size, None, dtype=object) if sig.kind == "categorical" else np.full(size, np.nan)
        if zero and sig.aggregate in ZERO_WHEN_EMPTY:
            full[:] = 0.0
        full[index] = arr
        series.append(SeriesValues(sig, full))
    return series


def _shape_record(plan: ImportPlan, key: str, grp: pd.DataFrame, problems: dict[str, list[str]],
                  notices: dict[str, list[str]]) -> PreparedRecord | None:
    """The Record's times and values, on a complete grid where the frequency has one."""
    assert plan.time is not None
    entity = dict(zip(plan.entity_columns, json.loads(key))) if key else {}
    label = ", ".join(entity.values()) if entity else "(one entity)"
    grp = grp.sort_values("__time")
    times = grp["__time"].to_numpy(dtype="datetime64[us]")
    columns = [f"__s{i}" for i in range(len(plan.signals))]
    arrays = [grp[c].to_numpy(dtype=object if s.kind == "categorical" else "float64") for c, s in zip(columns, plan.signals)]
    freq = plan.time.frequency
    zero = plan.aggregate_rows and plan.empty_buckets == "zero"
    bucket = _bucket_name(freq)

    if freq in REGULAR_STEP_SECONDS:
        step = REGULAR_STEP_SECONDS[freq]
        offsets = (times - times[0]).astype("timedelta64[s]").astype(np.int64)
        off_grid = np.flatnonzero(offsets % step)
        if len(off_grid):
            problems.setdefault(f"times are not on the {freq} grid that starts at the record's first time", []).append(
                f"{label}: {str(times[off_grid[0]])[:19]}")
            return None
        slots = int(offsets[-1] // step) + 1
        if not zero and slots > MAX_GRID_FACTOR * len(times) + 10:
            hint = (f", or set empty_buckets to 'zero' if a {bucket} without rows means nothing happened"
                    if plan.aggregate_rows else "")
            problems.setdefault(f"values fill less than a third of their {freq} slots, too sparse for a fixed "
                                f"frequency; use 'irregular'{hint}", []).append(f"{label}: {len(times):,} values over {slots:,} slots")
            return None
        grid = times[0] + np.arange(slots) * np.timedelta64(step, "s")
        return PreparedRecord(entity, grid.astype("datetime64[us]"), step,
                              _place(plan, arrays, offsets // step, slots), slots - len(times))

    if freq in PERIOD_CODE:
        ordinals = pd.PeriodIndex(times, freq=PERIOD_CODE[freq]).asi8
        same = np.flatnonzero(np.diff(ordinals) == 0)
        if len(same):
            problems.setdefault(f"two values fall in the same {bucket}", []).append(f"{label}: {str(times[same[0] + 1])[:10]}")
            return None
        gaps = int((np.diff(ordinals) - 1).sum())
        if zero and gaps:
            complete = pd.period_range(pd.Timestamp(times[0]), pd.Timestamp(times[-1]), freq=PERIOD_CODE[freq])
            full_times = complete.start_time.to_numpy(dtype="datetime64[us]")
            return PreparedRecord(entity, full_times, None, _place(plan, arrays, ordinals - ordinals[0], len(full_times)), gaps)
        return PreparedRecord(entity, times, None, [SeriesValues(s, a) for s, a in zip(plan.signals, arrays)], gaps)

    gaps = 0
    if freq == "business_daily":
        days = times.astype("datetime64[D]")
        weekend = np.flatnonzero(~np.is_busday(days))
        if len(weekend):
            notices.setdefault("values fall on a weekend although frequency is business_daily", []).append(
                f"{label}: {len(weekend):,} values, first {days[weekend[0]]}")
        if len(days) > 1:
            gaps = int(np.busday_count(days[:-1] + np.timedelta64(1, "D"), days[1:]).sum())
        if zero and gaps:
            complete = np.union1d(np.arange(days[0], days[-1] + 1)[np.is_busday(np.arange(days[0], days[-1] + 1))], days)
            full_times = complete.astype("datetime64[us]")
            index = np.searchsorted(complete, days)
            return PreparedRecord(entity, full_times, None, _place(plan, arrays, index, len(complete)), gaps)
    return PreparedRecord(entity, times, None, [SeriesValues(s, a) for s, a in zip(plan.signals, arrays)], gaps)
