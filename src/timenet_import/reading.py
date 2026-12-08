"""Read the raw table of a CSV or Excel file, as the Layout of an Import plan describes it.

Cells are kept as the file gives them (text for CSV; text, numbers, dates for Excel). Nothing is
converted or repaired here, except that rows and unnamed columns with no value at all are left out.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

import numpy as np
import pandas as pd

from .schema import Layout

EXCEL_SUFFIXES = {".xlsx", ".xlsm", ".xls"}
EXCEL_ENGINE = "calamine"   # reads .xlsx and .xls; same cells as openpyxl/xlrd on the test files, 4-6x faster


class ReadError(Exception):
    """The file cannot be read with this Layout. The message is meant for the model and the person importing."""


@dataclass
class RawTable:
    """The data rows of the file, with named columns, and where each row came from."""

    frame: pd.DataFrame          # one column per file column, object cells as read
    row_numbers: pd.Series       # 1-based row number of each data row in its sheet or file
    sheets: pd.Series            # sheet of each row ("" for CSV)

    @property
    def columns(self) -> list[str]:
        return list(self.frame.columns)

    def where(self, position: int) -> str:
        """Human-readable location of the row at `position`, e.g. 'row 12' or "sheet 'Data 1' row 12"."""
        sheet = self.sheets.iloc[position]
        row = int(self.row_numbers.iloc[position])
        return f"sheet '{sheet}' row {row}" if sheet else f"row {row}"


def file_kind(path: Path) -> str:
    """'excel' for .xlsx, .xlsm and .xls; anything else is read as delimited text ('csv'), so machine logs
    such as a semicolon- or tab-delimited `.txt` export import like a CSV (the Profile guesses the separator)."""
    return "excel" if path.suffix.lower() in EXCEL_SUFFIXES else "csv"


def is_blank(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()


def cell_text(value: object) -> str:
    """A cell as text: what filters, missing-value markers and time formats are compared against.

    Whole floats lose their '.0' (Excel stores 1989 as 1989.0); a date at midnight is written as a date,
    so a date cell joined with a time cell reads '2004-03-10 18:00:00'.
    """
    if is_blank(value):
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        if value.time() == time(0) and value.tzinfo is None:
            return value.date().isoformat()
        return value.isoformat(sep=" ")
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value).strip()


def read_rows(path: Path, *, sheet: str | None, delimiter: str | None, encoding: str | None) -> list[list[object]]:
    """Every row of one sheet or CSV file, header and notes included, as lists of cells."""
    kind = file_kind(path)
    if kind == "csv":
        if sheet:
            raise ReadError("a CSV file has no sheets; layout.sheets must be empty")
        try:
            with path.open(newline="", encoding=encoding or "utf-8") as fh:
                return [list(row) for row in csv.reader(fh, delimiter=delimiter or ",")]
        except UnicodeDecodeError as exc:
            raise ReadError(f"the file is not valid {encoding or 'utf-8'} text ({exc.reason} at byte {exc.start})") from exc
        except csv.Error as exc:
            raise ReadError(f"the CSV cannot be parsed with delimiter {delimiter!r}: {exc}") from exc
    try:
        frame = pd.read_excel(path, sheet_name=sheet if sheet is not None else 0, header=None, dtype=object,
                              engine=EXCEL_ENGINE)
    except ValueError as exc:
        names = sheet_names(path)
        raise ReadError(f"cannot read sheet {sheet!r}: {exc}. Sheets in the file: {names}") from exc
    return frame.astype(object).where(frame.notna(), None).values.tolist()


def sheet_names(path: Path) -> list[str]:
    if file_kind(path) != "excel":
        return []
    return list(pd.ExcelFile(path, engine=EXCEL_ENGINE).sheet_names)


def _column_names(header: list[object] | None, width: int) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for i in range(width):
        cell = header[i] if header is not None and i < len(header) else None
        name = cell_text(cell) or f"column_{i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        names.append(name)
    return names


def _one_table(path: Path, layout: Layout, sheet: str | None) -> RawTable:
    rows = read_rows(path, sheet=sheet, delimiter=layout.delimiter, encoding=layout.encoding)
    return table_from_rows(rows, layout, sheet)


def table_from_rows(rows: list[list[object]], layout: Layout, sheet: str | None) -> RawTable:
    """The data rows of one sheet or CSV file, from rows already read (header and notes included)."""
    if layout.first_data_row > len(rows):
        where = f"sheet '{sheet}'" if sheet else "the file"
        raise ReadError(f"{where} has {len(rows)} rows, so first_data_row {layout.first_data_row} is past the end")
    header = rows[layout.header_row - 1] if layout.header_row else None
    end = layout.last_data_row if layout.last_data_row is not None else len(rows)
    body = rows[layout.first_data_row - 1:end]
    width = max([len(header or [])] + [len(r) for r in body])
    names = _column_names(header, width)
    padded = [list(r) + [None] * (width - len(r)) for r in body]
    frame = pd.DataFrame(padded, columns=names, dtype=object)
    row_numbers = pd.Series(range(layout.first_data_row, layout.first_data_row + len(body)), dtype="int64")

    filled = frame.map(lambda v: not is_blank(v))
    keep_rows = filled.any(axis=1).to_numpy()
    frame, row_numbers = frame[keep_rows].reset_index(drop=True), row_numbers[keep_rows].reset_index(drop=True)
    generated = {f"column_{i + 1}" for i in range(width)}
    empty_unnamed = [c for c in frame.columns if c in generated and not filled.loc[keep_rows, c].any()]
    frame = frame.drop(columns=empty_unnamed)
    return RawTable(frame, row_numbers, pd.Series([sheet or ""] * len(frame), dtype=object))


def read_table(path: Path, layout: Layout) -> RawTable:
    """The data rows of the file, as the Layout describes them. Sheets are stacked in the given order."""
    if not path.exists():
        raise ReadError(f"file not found: {path}")
    kind = file_kind(path)
    if kind == "excel" and not layout.sheets:
        raise ReadError(f"an Excel file needs layout.sheets; sheets in the file: {sheet_names(path)}")
    if kind == "excel":
        missing = [s for s in layout.sheets if s not in sheet_names(path)]
        if missing:
            raise ReadError(f"sheets not in the file: {missing}; sheets in the file: {sheet_names(path)}")
    tables = [_one_table(path, layout, s) for s in (layout.sheets if kind == "excel" else [None])]
    return stack_tables(tables, layout.sheets)


def stack_tables(tables: list[RawTable], sheets: list[str]) -> RawTable:
    """Stack the tables of several sheets, which must have the same columns."""
    first = tables[0].columns
    for sheet, table in zip(sheets[1:], tables[1:]):
        if table.columns != first:
            raise ReadError(f"sheet '{sheet}' has columns {table.columns}, unlike the first sheet's {first}")
    return RawTable(
        pd.concat([t.frame for t in tables], ignore_index=True),
        pd.concat([t.row_numbers for t in tables], ignore_index=True),
        pd.concat([t.sheets for t in tables], ignore_index=True),
    )


def to_numbers(raw: pd.Series, text: pd.Series, layout: Layout) -> pd.Series:
    """Numbers of a column: numeric cells as they are, text read with the layout's marks; NaN if not a number."""
    cleaned = text
    if layout.thousands_separator:
        cleaned = cleaned.str.replace(layout.thousands_separator, "", regex=False)
    if layout.decimal_mark == ",":
        cleaned = cleaned.str.replace(",", ".", regex=False)
    from_text = pd.to_numeric(cleaned.where(cleaned != ""), errors="coerce").astype("float64")
    numeric_cell = raw.map(lambda v: isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool))
    from_cell = pd.to_numeric(raw.where(numeric_cell), errors="coerce").astype("float64")
    return from_cell.where(numeric_cell, from_text)


def repeated_rows(table: RawTable, mode: str) -> np.ndarray:
    """Rows that repeat an earlier row: any earlier row ('drop_exact_duplicates'), or only a row of an
    earlier sheet ('drop_repeated_across_sheets', so copies within one sheet are kept)."""
    rows = table.frame.map(cell_text).astype(object)
    return repeated_from_keys(row_keys(rows), table.sheets.to_numpy(), mode)


def row_keys(rows_text: pd.DataFrame) -> np.ndarray:
    """One 64-bit hash per row of cell texts; equal rows get equal keys."""
    return pd.util.hash_pandas_object(rows_text, index=False).to_numpy()


def repeated_from_keys(keys: np.ndarray, sheets: np.ndarray, mode: str) -> np.ndarray:
    if mode == "drop_exact_duplicates":
        return pd.Series(keys).duplicated(keep="first").to_numpy()
    drop = np.zeros(len(keys), dtype=bool)
    seen: set[int] = set()
    for sheet in pd.unique(sheets):
        in_sheet = sheets == sheet
        drop[in_sheet] = np.isin(keys[in_sheet], list(seen))
        seen.update(keys[in_sheet].tolist())
    return drop
