"""The Profile: layout guesses, column and time findings, privacy levels, and agreement with the Expected plans."""

import json
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")
openpyxl = pytest.importorskip("openpyxl")

from import_helpers import write_text  # noqa: E402
from timenet_import.dry_run import dry_run  # noqa: E402
from timenet_import.profile import profile_file  # noqa: E402
from timenet_import.schema import ImportPlan  # noqa: E402

AIR = ("Date;Time;CO(GT);T;;\n"
       + "".join(f"10/03/2004;{h:02d}.00.00;{'-200' if h % 7 == 0 else '-200,0' if h == 9 else f'2,{h % 10}'};"
                 f"{10 + h % 5},{h % 10};;\n" for h in range(24))
       + "".join(f"11/03/2004;{h:02d}.00.00;1,{h % 10};{12 + h % 3},5;;\n" for h in range(24)))


def _cols(profile):
    return {c.name: c for c in profile.columns}


def test_separator_decimal_comma_date_time_pair_and_markers(tmp_path):
    p = profile_file(write_text(tmp_path, "air.csv", AIR))
    lay = p.layout_guess
    assert (p.delimiter, lay.decimal_mark, lay.header_row, lay.first_data_row) == (";", ",", 1, 2)
    best = p.time_candidates[0]
    assert (best.columns, best.parse, best.format) == (["Date", "Time"], "format", "%d/%m/%Y %H.%M.%S")
    assert best.spacing[0][0] == "1 hour"
    markers = {t for t, _, _ in _cols(p)["CO(GT)"].markers}
    assert markers == {"-200", "-200,0"}
    assert not _cols(p)["T"].markers


def test_metadata_rows_no_header_and_mixed_period_labels(tmp_path):
    text = ('"Title","CPIH"\n"Unit","%"\n"Release date","18-11-2026"\n"Important notes",\n'
            + "".join(f'"{y}","{y % 7}.1"\n' for y in range(1989, 1992))
            + "".join(f'"{y} Q{q}","5.{q}"\n' for y in range(1989, 1992) for q in range(1, 5))
            + "".join(f'"{y} {m}","4.{i}"\n' for y in range(1989, 1992) for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN"])))
    p = profile_file(write_text(tmp_path, "ons.csv", text))
    assert (p.layout_guess.header_row, p.layout_guess.first_data_row) == (None, 5)
    assert [c.name for c in p.columns] == ["column_1", "column_2"]
    mixed = next(t for t in p.time_candidates if t.parse == "mixed")
    kinds = {spec for spec, _, _ in mixed.parts}
    assert {"format '%Y %b'", "quarter_label"} <= kinds and "format '%Y %B'" not in kinds


def test_date_and_hour_pair_row_number_sum_and_codes(tmp_path):
    rows = ["instant,dteday,hr,yr,holiday,temp,weathersit,casual,registered,cnt"]
    for i in range(72):
        casual, registered = i % 9, 3 * i % 50
        rows.append(f"{i + 1},2011-01-0{1 + i // 24},{i % 24},{i // 48},{int(i % 24 == 3)},{(i % 17) / 40:.2f},"
                    f"{1 + (i % 11 == 0) + (i % 13 == 0)},{casual},{registered},{casual + registered}")
    p = profile_file(write_text(tmp_path, "bike.csv", "\n".join(rows) + "\n"))
    best = p.time_candidates[0]
    assert (best.columns, best.format) == (["dteday", "hr"], "%Y-%m-%d %H")
    assert "row number" in _cols(p)["instant"].note
    # only the real total: flags (yr, holiday) and fractions (temp) must not add up by tolerance
    assert p.relationships == ["cnt = casual + registered"]
    assert not _cols(p)["weathersit"].markers


def test_long_format_entity_newest_first_and_byte_order_mark(tmp_path):
    rows = ["﻿datum,land,ankuenfte"] + [f"2024-{m:02d},{land},{m * 10}" for m in range(12, 0, -1) for land in ("A", "B", "C")]
    p = profile_file(write_text(tmp_path, "basel.csv", "\n".join(rows) + "\n"))
    assert p.encoding == "utf-8-sig" and p.columns[0].name == "datum"
    best = p.time_candidates[0]
    assert best.order == "descending" and best.spacing[0][0] == "1 month"
    assert p.rows_per_time == 3 and p.entity_candidates[0][:3] == ("land", 3, 0)


def test_notes_below_the_table(tmp_path):
    rows = ["time,value"] + [f"2024-01-01 {h:02d}:00,{h}" for h in range(10)] + ["", "Source: somewhere", "Note: provisional"]
    p = profile_file(write_text(tmp_path, "notes.csv", "\n".join(rows) + "\n"))
    assert p.layout_guess.last_data_row == 11


def _retail_book(tmp_path):
    book = openpyxl.Workbook()
    header = ["Invoice", "Quantity", "InvoiceDate", "Price", "Country"]
    first = [[f"{1000 + i}" if i % 10 else f"C{1000 + i}", 1 + i % 3, pd.Timestamp("2010-12-01 08:00") + pd.Timedelta(minutes=i // 3),
              2.5, "UK" if i % 4 else "FR"] for i in range(60)]
    for title, rows in (("Year 2009-2010", first), ("Year 2010-2011", first[-12:] + first[:0])):
        sheet = book.create_sheet(title)
        sheet.append(header)
        for r in rows:
            sheet.append(r)
    del book["Sheet"]
    path = tmp_path / "retail.xlsx"
    book.save(path)
    return path


def test_stacked_sheets_repeats_codes_and_events(tmp_path):
    p = profile_file(_retail_book(tmp_path))
    assert p.main_sheets == ["Year 2009-2010", "Year 2010-2011"] and p.repeated_across_sheets == 12
    invoice = _cols(p)["Invoice"]
    assert not invoice.markers and invoice.text_cells[:2] == (7, 6)   # cancellation codes, not missing values
    assert "events to aggregate" in p.render("full")


def test_privacy_levels_hide_values(tmp_path):
    rows = ["﻿datum,land,ankuenfte"] + [f"2024-{m:02d},Belgien,{m * 1234}" for m in range(12, 0, -1)]
    p = profile_file(write_text(tmp_path, "basel.csv", "\n".join(rows) + "\n"))
    full, masked, schema = (p.render(level) for level in ("full", "masked", "schema"))
    assert "Belgien" in full and "14,808" in full and "basel.csv" in full
    for hidden in ("Belgien", "14808", "14,808", "2024-12", "basel"):
        assert hidden not in masked and hidden not in schema, hidden
    assert "Aaaaaaa" in masked and "datum" in masked                       # shapes, and column names as they are
    assert "First rows" not in schema and "Aaaaaaa" not in schema


def test_markers_shown_when_masked_and_hidden_in_schema(tmp_path):
    p = profile_file(write_text(tmp_path, "air.csv", AIR))
    assert "'-200'" in p.render("masked")
    assert "-200" not in p.render("schema") and "values hidden" in p.render("schema")


# --- agreement with the Expected plans on the real development files --------------------------------

ROOT = Path(__file__).resolve().parents[1] / "evaluation" / "import"
# development files only: the Profile is tuned on these, never on the test files
CASES = [c for c in json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))["cases"] if c["split"] == "development"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_profile_guesses_agree_with_the_expected_plan(case):
    path = ROOT / "data" / case["file"]
    if not path.exists():
        pytest.skip(f"{path} not downloaded; run evaluation/import/fetch.py {case['id']}")
    plan = ImportPlan.model_validate_json((ROOT / case["expected_plan"]).read_text(encoding="utf-8"))
    p = profile_file(path)
    lay, exp = p.layout_guess, plan.layout
    for name in ("header_row", "first_data_row", "delimiter", "decimal_mark", "encoding"):
        assert getattr(lay, name) == getattr(exp, name), name

    if plan.row_filters:              # ONS: the profile must expose the label kind the plan filters for
        mixed = next(t for t in p.time_candidates if t.parse == "mixed")
        assert any(plan.time.format in spec for spec, _, _ in mixed.parts)
        return
    best = p.time_candidates[0]
    assert best.columns == plan.time.columns
    # The profile's reading may differ in form (iso vs '%Y-%m') but must give the same dataset.
    swapped = plan.model_copy(update={"time": plan.time.model_copy(update={"parse": best.parse, "format": best.format})})
    a, b = dry_run(plan, path), dry_run(swapped, path)
    assert b.ok, b.summary()
    assert [list(r.times) for r in a.records] == [list(r.times) for r in b.records]
    if plan.entity_columns and not plan.aggregate_rows:     # in an event log no column separates the rows
        assert p.entity_candidates[0][0] == plan.entity_columns[0] and p.entity_candidates[0][2] == 0
    if plan.aggregate_rows:
        assert "events to aggregate" in p.render("full")
