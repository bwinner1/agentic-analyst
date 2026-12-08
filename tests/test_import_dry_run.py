"""The Dry run on small made-up files, one per quirk of the real test files."""

import math

import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")
openpyxl = pytest.importorskip("openpyxl")

from import_helpers import make_plan, signal, write_text  # noqa: E402
from timenet_import.dry_run import dry_run  # noqa: E402

SEMICOLON_COMMA = {"delimiter": ";", "decimal_mark": ","}


def _values(report, record=0, series=0):
    return list(report.records[record].series[series].values)


def _nan_equal(actual, expected):
    assert len(actual) == len(expected)
    for a, e in zip(actual, expected):
        assert (isinstance(a, float) and math.isnan(a) and isinstance(e, float) and math.isnan(e)) or a == e, (actual, expected)


def test_gap_and_marker_stay_missing_on_a_regular_grid(tmp_path):
    # Air Quality: semicolons, comma decimals, -200 for missing; one absent hour.
    path = write_text(tmp_path, "air.csv", "time;load;state\n"
                      "2024-01-01 00:00;1,5;on\n2024-01-01 01:00;-200;off\n2024-01-01 03:00;2,0;on\n")
    plan = make_plan(layout=SEMICOLON_COMMA, missing_markers=["-200"],
                     signals=[signal("load", "load"), signal("state", "state", kind="categorical")])
    report = dry_run(plan, path)
    assert report.ok, report.summary()
    rec = report.records[0]
    assert rec.step_seconds == 3600 and len(rec.times) == 4 and rec.n_gaps == 1
    _nan_equal(_values(report), [1.5, float("nan"), float("nan"), 2.0])
    assert _values(report, series=1) == ["on", "off", None, "on"]


def test_a_numeric_marker_matches_by_value(tmp_path):
    # Air Quality writes the marker both as '-200' and '-200,0'; both mean missing.
    path = write_text(tmp_path, "m.csv", "time;co\n2024-01-01 00:00;-200\n2024-01-01 01:00;-200,0\n2024-01-01 02:00;2,6\n")
    report = dry_run(make_plan(layout=SEMICOLON_COMMA, missing_markers=["-200"], signals=[signal("co", "co")]), path)
    assert report.ok, report.summary()
    _nan_equal(_values(report), [float("nan"), float("nan"), 2.6])


def test_date_and_hour_columns_are_joined(tmp_path):
    # Bike Sharing: dteday + hr.
    path = write_text(tmp_path, "bike.csv", "dteday,hr,cnt\n2011-01-01,0,16\n2011-01-01,1,40\n2011-01-01,2,32\n")
    plan = make_plan(time={"columns": ["dteday", "hr"], "parse": "format", "format": "%Y-%m-%d %H"},
                     signals=[signal("cnt", "cnt")])
    report = dry_run(plan, path)
    assert report.ok, report.summary()
    assert str(report.records[0].times[-1]) == "2011-01-01T02:00:00.000000"


def test_long_format_newest_first_monthly_with_a_missing_month(tmp_path):
    # Basel: one row per month and origin, newest first; one origin misses a month.
    path = write_text(tmp_path, "basel.csv", "﻿datum,land,ankuenfte,jahr\n"
                      "2024-03,A,30,2024\n2024-03,B,3,2024\n2024-02,A,20,2024\n2024-01,A,10,2024\n2024-01,B,1,2024\n",
                      encoding="utf-8")
    plan = make_plan(layout={"encoding": "utf-8-sig"},
                     time={"columns": ["datum"], "parse": "format", "format": "%Y-%m", "frequency": "monthly"},
                     entity_columns=["land"], signals=[signal("arrivals", "ankuenfte")],
                     dropped_columns=[{"column": "jahr", "reason": "repeats_time", "note": None}])
    report = dry_run(plan, path)
    assert report.ok, report.summary()
    assert [r.entity for r in report.records] == [{"land": "A"}, {"land": "B"}]
    a, b = report.records
    assert a.step_seconds is None and [str(t)[:7] for t in a.times] == ["2024-01", "2024-02", "2024-03"]
    assert list(a.series[0].values) == [10.0, 20.0, 30.0] and a.n_gaps == 0
    assert len(b.times) == 2 and b.n_gaps == 1


def test_metadata_rows_and_a_filter_keep_only_monthly_labels(tmp_path):
    # ONS: metadata rows, then yearly, quarterly and monthly rows in one column.
    path = write_text(tmp_path, "ons.csv", '"Title","CPIH"\n"Unit","%"\n"Important notes",\n'
                      '"1989","5.7"\n"1989 Q1","5.5"\n"1989 JAN","5.4"\n"1989 FEB","5.6"\n')
    plan = make_plan(layout={"header_row": None, "first_data_row": 4},
                     row_filters=[{"column": "column_1", "operator": "matches", "values": [r"^\d{4} [A-Z]{3}$"]}],
                     time={"columns": ["column_1"], "parse": "format", "format": "%Y %b", "frequency": "monthly"},
                     signals=[signal("rate", "column_2", unit="percent")])
    report = dry_run(plan, path)
    assert report.ok, report.summary()
    assert report.rows_kept == 2 and list(report.records[0].series[0].values) == [5.4, 5.6]


def _retail_xlsx(tmp_path):
    rows = [("Invoice", "Quantity", "InvoiceDate", "Price", "Customer", "Country"),
            ("1", 2, pd.Timestamp("2010-12-01 08:00"), 3.0, "c1", "UK"),
            ("1", 1, pd.Timestamp("2010-12-01 09:00"), 10.0, "c2", "UK"),
            ("1", 1, pd.Timestamp("2010-12-01 09:00"), 10.0, "c2", "UK"),     # the same line twice: may be real
            ("C2", -1, pd.Timestamp("2010-12-02 10:00"), 10.0, "c2", "UK")]
    second = rows[:1] + rows[4:] + [("3", 4, pd.Timestamp("2010-12-02 11:00"), 1.0, "c3", "FR")]   # overlaps on 2 Dec
    book = openpyxl.Workbook()
    for title, data in (("2009-2010", rows), ("2010-2011", second)):
        sheet = book.create_sheet(title)
        for r in data:
            sheet.append(list(r))
    del book["Sheet"]
    path = tmp_path / "retail.xlsx"
    book.save(path)
    return path


def _retail_plan(duplicate_rows):
    return make_plan(layout={"sheets": ["2009-2010", "2010-2011"], "delimiter": None, "encoding": None},
                     time={"columns": ["InvoiceDate"], "frequency": "daily"}, duplicate_rows=duplicate_rows,
                     entity_columns=["Country"], aggregate_rows=True, empty_buckets="zero",
                     signals=[signal("revenue", "Quantity", aggregate="sum", multiply_by="Price"),
                              signal("customers", "Customer", aggregate="count_distinct"),
                              signal("lines", None, aggregate="count_rows")],
                     dropped_columns=[{"column": "Invoice", "reason": "identifier", "note": None}])


def test_transactions_are_aggregated_and_rows_in_both_sheets_counted_once(tmp_path):
    # Online Retail: two sheets that overlap, revenue = Quantity x Price per day and country.
    report = dry_run(_retail_plan("drop_repeated_across_sheets"), _retail_xlsx(tmp_path))
    assert report.ok, report.summary()
    assert any("1 rows of a later sheet" in n.message for n in report.notes) and not report.warnings
    fr, uk = report.records                      # sorted by entity key: FR before UK
    assert [str(t)[:10] for t in uk.times] == ["2010-12-01", "2010-12-02"]
    assert list(uk.series[0].values) == [26.0, -10.0]       # 2x3 + 1x10 twice (kept); the cancellation once
    assert list(uk.series[1].values) == [2.0, 1.0]
    assert list(uk.series[2].values) == [3.0, 1.0]
    assert list(fr.series[0].values) == [4.0]


def test_dropping_every_exact_copy_also_drops_copies_within_a_sheet(tmp_path):
    report = dry_run(_retail_plan("drop_exact_duplicates"), _retail_xlsx(tmp_path))
    assert report.ok, report.summary()
    uk = report.records[1]
    assert list(uk.series[0].values) == [16.0, -10.0] and list(uk.series[2].values) == [2.0, 1.0]


SALES = "time,qty,price\n2024-01-01 09:00,1,2\n2024-01-01 15:00,1,3\n2024-01-03 10:00,2,2\n2024-01-10 10:00,1,1\n"


def _sales_plan(empty_buckets, frequency="daily"):
    return make_plan(time={"frequency": frequency}, aggregate_rows=True, empty_buckets=empty_buckets,
                     signals=[signal("revenue", "qty", aggregate="sum", multiply_by="price"),
                              signal("mean_price", "price", aggregate="mean")])


def test_empty_days_of_a_complete_event_log_are_zero_for_sums_only(tmp_path):
    report = dry_run(_sales_plan("zero"), write_text(tmp_path, "s.csv", SALES))
    assert report.ok, report.summary()
    rec = report.records[0]
    assert len(rec.times) == 10 and rec.n_gaps == 7
    assert list(rec.series[0].values[:4]) == [5.0, 0.0, 4.0, 0.0]          # day 2 and 4: no sales, so zero
    _nan_equal(list(rec.series[1].values[:3]), [2.5, float("nan"), 2.0])    # a mean of nothing stays missing


def test_sparse_events_without_zero_are_an_error_that_names_empty_buckets(tmp_path):
    sparse = "time,qty,price\n2024-01-01 09:00,1,2\n2024-01-03 10:00,2,2\n2024-02-20 10:00,1,1\n"   # 3 days in 51
    report = dry_run(_sales_plan("missing"), write_text(tmp_path, "s.csv", sparse))
    assert not report.ok and "empty_buckets to 'zero'" in report.errors[0].message


def test_monthly_buckets_of_a_complete_log_are_filled_with_zero(tmp_path):
    path = write_text(tmp_path, "m.csv", "time,qty,price\n2024-01-05 09:00,1,2\n2024-03-01 10:00,2,2\n")
    report = dry_run(_sales_plan("zero", frequency="monthly"), path)
    assert report.ok, report.summary()
    rec = report.records[0]
    assert [str(t)[:7] for t in rec.times] == ["2024-01", "2024-02", "2024-03"]
    assert list(rec.series[0].values) == [2.0, 0.0, 4.0]


def test_a_bucket_too_fine_for_the_busiest_record_is_a_warning(tmp_path):
    # Receipts every few hours, summed per minute: almost every minute is empty, so the model should coarsen.
    rows = "".join(f"2024-01-{d:02d} {h:02d}:{m:02d},Nord,1,2\n" for d in range(1, 4) for h in (9, 12, 15) for m in (5, 40))
    rows += "2024-01-01 10:00,Sued,1,2\n2024-01-03 10:00,Sued,1,2\n"        # a quiet branch does not decide it
    path = write_text(tmp_path, "s.csv", "time,branch,qty,price\n" + rows)

    def plan(frequency):
        return make_plan(time={"frequency": frequency}, aggregate_rows=True, empty_buckets="zero",
                         entity_columns=["branch"], signals=[signal("revenue", "qty", aggregate="sum", multiply_by="price")])

    minute = dry_run(plan("minute"), path)
    assert minute.ok and len(minute.warnings) == 1, minute.summary()
    warning = minute.warnings[0]
    assert "busiest record has rows in only 1% of its minutes (18 of 3,276)" in warning.message and "coarser" in warning.message
    assert warning.examples == ["Nord"]
    assert dry_run(plan("daily"), path).warnings == []          # Sued has rows on 2 of 3 days, Nord on all


def test_rows_sharing_entity_and_time_are_an_error(tmp_path):
    path = write_text(tmp_path, "dup.csv", "time,sensor,load\n2024-01-01 00:00,a,1\n2024-01-01 00:00,b,2\n")
    report = dry_run(make_plan(dropped_columns=[{"column": "sensor", "reason": "other", "note": None}]), path)
    assert not report.ok and "entity_columns" in report.errors[0].message


def test_unknown_column_lists_the_columns_of_the_file(tmp_path):
    path = write_text(tmp_path, "a.csv", "time,value\n2024-01-01 00:00,1\n")
    report = dry_run(make_plan(), path)
    assert not report.ok and "['load']" in report.errors[0].message and "'value'" in report.errors[0].message


def test_unreadable_times_name_the_row(tmp_path):
    path = write_text(tmp_path, "t.csv", "time,load\n2024-01-01 00:00,1\nnot a time,2\n")
    report = dry_run(make_plan(), path)
    assert not report.ok and "row 3: 'not a time'" in report.errors[0].examples


def test_a_non_numeric_cell_in_a_numeric_column(tmp_path):
    path = write_text(tmp_path, "n.csv", "time,load\n2024-01-01 00:00,1\n2024-01-01 01:00,n/a\n")
    report = dry_run(make_plan(), path)
    assert not report.ok and "add it to missing_markers" in report.errors[0].message


def test_currency_is_not_a_pint_unit(tmp_path):
    path = write_text(tmp_path, "u.csv", "time,load\n2024-01-01 00:00,1\n")
    report = dry_run(make_plan(signals=[signal("load", "load", unit="USD")]), path)
    assert not report.ok and "unit_label" in report.errors[0].message


def test_times_off_the_stated_grid(tmp_path):
    path = write_text(tmp_path, "g.csv", "time,load\n2024-01-01 00:00,1\n2024-01-01 00:30,2\n")
    report = dry_run(make_plan(), path)
    assert not report.ok and "not on the hourly grid" in report.errors[0].message


def test_stated_time_zone_is_converted_to_utc(tmp_path):
    path = write_text(tmp_path, "z.csv", "time,load\n2024-01-01 10:00,1\n2024-01-01 11:00,2\n")
    report = dry_run(make_plan(time={"timezone": "Europe/Zurich"}), path)
    assert report.ok and report.time_basis == "utc"
    assert str(report.records[0].times[0])[:16] == "2024-01-01T09:00"


def test_utc_offsets_in_the_text(tmp_path):
    path = write_text(tmp_path, "o.csv", "time,load\n2021-09-28T22:00:00Z,1\n2021-09-28T23:00:00Z,2\n")
    report = dry_run(make_plan(), path)
    assert report.ok and report.time_basis == "utc"


def test_columns_neither_used_nor_dropped_are_a_warning(tmp_path):
    path = write_text(tmp_path, "w.csv", "time,load,extra\n2024-01-01 00:00,1,x\n")
    report = dry_run(make_plan(), path)
    assert report.ok and "['extra']" in report.warnings[0].message


def test_not_a_time_series_imports_nothing(tmp_path):
    path = write_text(tmp_path, "iris.csv", "5.1,3.5,1.4,0.2,Iris-setosa\n")
    plan = make_plan(outcome="not_time_series", outcome_reason="No time column.", layout=None, time=None,
                     signals=[], dataset=None)
    report = dry_run(plan, path)
    assert report.ok and not report.records and report.summary().startswith("Nothing to import")
