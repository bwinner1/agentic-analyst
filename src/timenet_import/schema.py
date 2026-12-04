"""The Import plan: the model's typed answer for how to turn one file into a TimeNet dataset.

The same JSON schema is sent to Claude (structured outputs) and to OpenAI-compatible servers (strict
`response_format`), so it follows their common rules: every field is required (a field that may be
absent is `X | None`), choices are closed `Literal` lists, no type contains itself, and there are no
length or range limits in the schema. Rules that span fields are checked by the validators below;
rules that need the file are checked by the Dry run.

Field descriptions are written for the model: they are part of the schema it sees.
Row numbers are 1-based, counted in the file or sheet as a spreadsheet shows them.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Frequency = Literal[
    "minute", "quarter_hour", "half_hour", "hourly", "daily", "business_daily", "weekly",
    "monthly", "quarterly", "yearly", "irregular",
]
REGULAR_STEP_SECONDS: dict[str, int] = {
    "minute": 60, "quarter_hour": 900, "half_hour": 1800, "hourly": 3600, "daily": 86400, "weekly": 604800,
}
LicenseName = Literal[
    "NONE", "OTHER", "MIT", "APACHE_2_0", "BSD_2_CLAUSE", "BSD_3_CLAUSE", "GPL_3_0", "LGPL_3_0", "MPL_2_0",
    "CC0_1_0", "CC_BY_4_0", "CC_BY_SA_4_0", "CC_BY_NC_4_0", "ODC_BY_1_0", "ODBL_1_0",
]
DATASET_ID = re.compile(r"^[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*$")


class Strict(BaseModel):
    """Base for every part of the plan: unknown keys are rejected (`additionalProperties: false`)."""

    model_config = ConfigDict(extra="forbid")


class Layout(Strict):
    """Where the table is in the file and how its cells are written."""

    sheets: list[str] = Field(description=(
        "Excel only: the sheet names to read, in order; rows of all listed sheets are stacked. "
        "Empty for CSV."))
    header_row: int | None = Field(description=(
        "Row number of the column names, or null if the table has no header row. Without a header, "
        "columns are named column_1, column_2, ... as in the Profile."))
    first_data_row: int = Field(description="Row number of the first data row. Rows above it are skipped.")
    last_data_row: int | None = Field(description=(
        "Row number of the last data row, to skip notes below the table, or null to read to the end."))
    delimiter: Literal[",", ";", "\t", "|"] | None = Field(description="CSV only: the field separator. Null for Excel.")
    decimal_mark: Literal[".", ","] = Field(description="Decimal mark of numbers written as text: '2,6' needs ','.")
    thousands_separator: Literal[",", ".", " ", "'"] | None = Field(description=(
        "Thousands separator of numbers written as text, or null if there is none."))
    encoding: Literal["utf-8", "utf-8-sig", "latin-1", "cp1252", "utf-16"] | None = Field(description=(
        "CSV only: text encoding. Use utf-8-sig when the file starts with a byte-order mark. Null for Excel."))


class TimeSpec(Strict):
    """Which column holds the time, how to read it, and how often values occur."""

    columns: list[str] = Field(description=(
        "One column, or two (a date and a time-of-day or hour column) that are joined with a space "
        "before parsing."))
    parse: Literal["iso", "format", "excel_serial", "unix_seconds", "quarter_label"] = Field(description=(
        "iso: ISO 8601 text such as 2016-07-01 00:00:00 or 2021-09-28T22:00:00Z, or cells Excel already "
        "stores as dates. format: text read with `format`. excel_serial: numbers counting days since "
        "1899-12-30. unix_seconds: seconds since 1970-01-01 UTC. quarter_label: text like '1989 Q1'."))
    format: str | None = Field(description=(
        "strftime format for parse='format', applied to the joined text, e.g. '%d/%m/%Y %H.%M.%S' or "
        "'%Y %b'. Null otherwise."))
    timezone: str | None = Field(description=(
        "IANA time zone the times are written in (e.g. Europe/Zurich) when the text carries no offset "
        "and the file or Intent states it. Null if unknown; never guess."))
    frequency: Frequency = Field(description=(
        "How often values occur after filtering and aggregation. business_daily: trading days, so "
        "weekends are not gaps. irregular: no fixed spacing."))


class RowFilter(Strict):
    """Keep only rows whose cell in `column` passes the test. Several filters must all pass."""

    column: str
    operator: Literal[
        "equals", "not_equals", "in", "not_in", "matches", "not_matches",
        "is_blank", "is_not_blank", "greater_than", "less_than",
    ] = Field(description=(
        "Compared against the cell as text. matches/not_matches: a Python regular expression searched "
        "in the text. greater_than/less_than: the cell and the value as numbers."))
    values: list[str] = Field(description=(
        "One value for equals, not_equals, matches, not_matches, greater_than and less_than; one or "
        "more for in and not_in; none for is_blank and is_not_blank."))


class SignalSpec(Strict):
    """One output series."""

    name: str = Field(description="Name of the series in the dataset, lower_snake_case, unique.")
    column: str | None = Field(description="Source column. Null only for aggregate='count_rows'.")
    kind: Literal["numeric", "categorical"] = Field(description=(
        "Kind of the output series: categorical for text or codes that name a state (weather, status), "
        "numeric otherwise. Counts (count_rows, count_distinct) are numeric even when the column is text."))
    unit: str | None = Field(description=(
        "Physical unit as a pint unit string (degC, kW, kWh, percent, count, km/h), or null if the file "
        "does not state one or it is not a physical unit (currencies, index points)."))
    unit_label: str | None = Field(description=(
        "The unit as the file states it when `unit` cannot express it, e.g. 'millions of USD' or "
        "'dollars per barrel'. Null otherwise."))
    aggregate: Literal["sum", "mean", "min", "max", "count_rows", "count_distinct", "first", "last"] | None = Field(
        description="How rows in one time bucket combine. Required when aggregate_rows is true, null otherwise.")
    multiply_by: str | None = Field(description=(
        "A second column multiplied with `column` row by row before aggregating, e.g. Quantity times "
        "Price for revenue. Null otherwise."))


class DroppedColumn(Strict):
    """A column of the file that becomes no series, and why."""

    column: str
    reason: Literal[
        "identifier", "calendar_helper", "repeats_time", "total_of_other_columns",
        "breakdown_of_other_columns", "constant", "empty", "free_text", "quality_flag",
        "not_requested", "other",
    ]
    note: str | None = Field(description="Short explanation when the reason alone is not clear, else null.")


class Finding(Strict):
    """Something the person importing should know about the data."""

    severity: Literal["info", "warning"]
    message: str
    columns: list[str] = Field(description="Columns it concerns, possibly empty.")


class Clarification(Strict):
    """A choice the file cannot settle. The plan already uses `assumed`; the person importing may change it."""

    question: str
    options: list[str]
    assumed: str = Field(description="The option this plan uses. Must be one of `options`.")


class DatasetCard(Strict):
    """Identity of the dataset written to the local TimeNet registry."""

    dataset_id: str = Field(description="org/name, lowercase, e.g. 'local/basel-hotel-arrivals'.")
    name: str
    description: str = Field(description="One or two sentences: what the series are, where from, what period.")
    license: LicenseName = Field(description=(
        "Licence of the data if the file or Intent states it; NONE if unknown or private. OTHER needs license_url."))
    license_url: str | None
    source_url: str | None


class ImportPlan(Strict):
    """How to turn one file into a TimeNet dataset: one Record per entity, one Signal per series."""

    reasoning: str = Field(description=(
        "Work through the file before deciding: layout and header rows; the time column and its format; "
        "frequency and gaps; entities; which columns are values and which are identifiers, calendar "
        "helpers, repeats of the time or totals of other columns; missing-value markers; duplicate rows; "
        "whether rows are events that must be aggregated; units; what is still uncertain."))
    outcome: Literal["import", "not_time_series", "unsupported_layout"] = Field(description=(
        "import if this plan can turn the file into series. not_time_series if no column holds time. "
        "unsupported_layout if it holds series this plan cannot express (e.g. time running across the "
        "columns)."))
    outcome_reason: str | None = Field(description="Why, when outcome is not 'import'. Null otherwise.")
    layout: Layout | None = Field(description="Null only when outcome is not 'import'.")
    time: TimeSpec | None = Field(description="Null only when outcome is not 'import'.")
    row_filters: list[RowFilter]
    missing_markers: list[str] = Field(description=(
        "Cell texts that mean 'no value' in the series columns, e.g. '-200', '(S)', '?', 'NA'. Blank cells "
        "are always missing and need no marker."))
    duplicate_rows: Literal["keep", "drop_repeated_across_sheets", "drop_exact_duplicates"] = Field(description=(
        "drop_repeated_across_sheets: drop rows of a later sheet that already appear in an earlier sheet "
        "(sheets whose periods overlap); copies within one sheet are kept, as they may be real. "
        "drop_exact_duplicates: drop every row that copies an earlier row, in any sheet; only when "
        "identical rows cannot be real."))
    entity_columns: list[str] = Field(description=(
        "Columns whose values identify separate series (a country, a sensor). One Record per distinct "
        "value. Empty when the file holds one entity."))
    aggregate_rows: bool = Field(description=(
        "true when rows are events (transactions, readings) to combine into one value per time bucket "
        "of `time.frequency` per entity."))
    empty_buckets: Literal["zero", "missing"] | None = Field(description=(
        "With aggregate_rows: what a time bucket without any row means. 'zero' when the file is a complete "
        "log of events, so a day without sales had zero revenue (applies to sum, count_rows and "
        "count_distinct; other aggregates stay missing). 'missing' when the log may have holes. Null when "
        "aggregate_rows is false."))
    signals: list[SignalSpec]
    dropped_columns: list[DroppedColumn] = Field(description=(
        "Every column not used as time, entity, signal, multiply_by or filter, with its reason."))
    findings: list[Finding]
    clarifications: list[Clarification]
    dataset: DatasetCard | None = Field(description="Null only when outcome is not 'import'.")

    @model_validator(mode="after")
    def _consistent(self) -> ImportPlan:
        problems = _plan_problems(self)
        if problems:
            raise ValueError("; ".join(problems))
        return self


def _plan_problems(plan: ImportPlan) -> list[str]:
    """Rules that span fields. Returned as text, because they go back to the model as feedback."""
    problems: list[str] = []
    if plan.outcome != "import":
        if not plan.outcome_reason:
            problems.append(f"outcome '{plan.outcome}' needs an outcome_reason")
        return problems
    for name in ("layout", "time", "dataset"):
        if getattr(plan, name) is None:
            problems.append(f"outcome 'import' needs {name}")
    if not plan.signals:
        problems.append("outcome 'import' needs at least one signal")

    if plan.layout is not None:
        lay = plan.layout
        if lay.first_data_row < 1:
            problems.append("layout.first_data_row starts at 1")
        if lay.header_row is not None and not 1 <= lay.header_row < lay.first_data_row:
            problems.append("layout.header_row must be at least 1 and above first_data_row")
        if lay.last_data_row is not None and lay.last_data_row < lay.first_data_row:
            problems.append("layout.last_data_row must not be above first_data_row")
        if lay.thousands_separator is not None and lay.thousands_separator == lay.decimal_mark:
            problems.append("layout.thousands_separator must differ from decimal_mark")

    if plan.time is not None:
        t = plan.time
        if not 1 <= len(t.columns) <= 2:
            problems.append("time.columns needs one or two columns")
        if (t.parse == "format") != (t.format is not None):
            problems.append("time.format is required for parse='format' and must be null otherwise")
        if plan.aggregate_rows and t.frequency == "irregular":
            problems.append("aggregate_rows needs a fixed time.frequency, not 'irregular'")
    if plan.aggregate_rows and plan.empty_buckets is None:
        problems.append("aggregate_rows is true, so empty_buckets must be set: 'zero' if a time bucket without rows "
                        "means nothing happened (a complete log of events), 'missing' if the log may have holes")
    if not plan.aggregate_rows and plan.empty_buckets is not None:
        problems.append("empty_buckets must be null when aggregate_rows is false")

    names = [s.name for s in plan.signals]
    if len(names) != len(set(names)):
        problems.append("signal names must be unique")
    for s in plan.signals:
        if plan.aggregate_rows and s.aggregate is None:
            problems.append(f"signal '{s.name}': aggregate_rows is true, so aggregate is required")
        if not plan.aggregate_rows and (s.aggregate is not None or s.multiply_by is not None):
            problems.append(f"signal '{s.name}': aggregate and multiply_by need aggregate_rows true")
        if (s.aggregate == "count_rows") != (s.column is None):
            problems.append(f"signal '{s.name}': column is null exactly when aggregate is 'count_rows'")
        if s.aggregate in ("count_rows", "count_distinct") and s.kind != "numeric":
            problems.append(f"signal '{s.name}': a count is numeric, so kind must be 'numeric'")
        if s.kind == "categorical" and s.aggregate not in (None, "first", "last"):
            problems.append(f"signal '{s.name}': a categorical signal can only aggregate first or last")
        if s.kind == "categorical" and (s.unit is not None or s.unit_label is not None or s.multiply_by is not None):
            problems.append(f"signal '{s.name}': a categorical signal has no unit, unit_label or multiply_by")
        if s.unit is not None and s.unit_label is not None:
            problems.append(f"signal '{s.name}': give unit or unit_label, not both")

    for f in plan.row_filters:
        needs = {"is_blank": 0, "is_not_blank": 0, "in": None, "not_in": None}.get(f.operator, 1)
        if needs is None and not f.values or needs is not None and len(f.values) != needs:
            problems.append(f"row filter on '{f.column}' ({f.operator}) has the wrong number of values")
        if f.operator in ("matches", "not_matches") and f.values:
            try:
                re.compile(f.values[0])
            except re.error as exc:
                problems.append(f"row filter on '{f.column}': invalid regular expression ({exc})")

    for c in plan.clarifications:
        if c.assumed not in c.options:
            problems.append(f"clarification '{c.question}': assumed must be one of its options")

    if plan.dataset is not None:
        if not DATASET_ID.match(plan.dataset.dataset_id):
            problems.append("dataset.dataset_id must be lowercase org/name")
        if plan.dataset.license == "OTHER" and not plan.dataset.license_url:
            problems.append("dataset.license OTHER needs license_url")
    return problems


def used_columns(plan: ImportPlan) -> set[str]:
    """Every column the plan reads: time, entities, signals, multiply_by and filters."""
    cols: set[str] = set(plan.entity_columns) | {f.column for f in plan.row_filters}
    if plan.time is not None:
        cols |= set(plan.time.columns)
    for s in plan.signals:
        cols |= {c for c in (s.column, s.multiply_by) if c is not None}
    return cols
