"""Scoring compares the datasets plans produce, not how the plans are written."""

import pytest

pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")

from import_helpers import make_plan, signal, write_text  # noqa: E402
from timenet_import.dry_run import dry_run  # noqa: E402
from timenet_import.scoring import score_plan  # noqa: E402

CSV = ("month,sensor,sensor_id,load,state,total\n"
       + "".join(f"2024-{m:02d},{s},{i},{m * (i + 1)},{1 + m % 3},{m * (i + 1) + 1}\n"
                 for m in range(1, 7) for i, s in enumerate(["north", "south"])))
CASE = {"id": "t", "optional_signals": ["total"], "accepted_units": {"load": [None, "kW"]}}


def _plan(**changes):
    base = dict(time={"columns": ["month"], "parse": "format", "format": "%Y-%m", "frequency": "monthly"},
                entity_columns=["sensor"], signals=[signal("load", "load"), signal("state", "state", kind="categorical"),
                                                     signal("total", "total")])
    base.update(changes)
    return make_plan(**base)


@pytest.fixture
def path(tmp_path):
    return write_text(tmp_path, "s.csv", CSV)


def _score(path, plan, case=CASE):
    expected = _plan()
    return score_plan(case, plan, dry_run(plan, path), [("expected", expected, dry_run(expected, path))])


def test_another_way_to_write_the_same_dataset_is_correct(path):
    plan = _plan(time={"columns": ["month"], "parse": "iso", "format": None, "frequency": "monthly"},
                 entity_columns=["sensor_id"],                                     # the same partition
                 signals=[signal("x", "total"), signal("s", "state"), signal("l", "load", unit="kW")])   # codes as numbers
    s = _score(path, plan)
    assert s.dataset_correct and s.units_correct == s.units_checked == 3       # 'kW' is accepted for load
    assert s.kinds_correct == 2 and s.kinds_checked == 3                         # state as numbers: same data, other kind


def test_an_optional_signal_may_be_left_out_and_extras_are_reported(path):
    s = _score(path, _plan(signals=[signal("load", "load"), signal("state", "state", kind="categorical"),
                                    signal("id", "sensor_id")]))
    assert s.dataset_correct and s.extra_signals == ["sensor_id"] and s.signals_required == 2


def test_a_missing_required_signal_and_wrong_values(path):
    s = _score(path, _plan(signals=[signal("load", "total")]))     # 'total' read where 'load' was expected
    assert not s.dataset_correct and s.missing_signals == ["load", "state"]
    s = _score(path, _plan(missing_markers=["12"]))                 # a value turned into a gap
    assert not s.dataset_correct and s.wrong_values == ["load"] and s.times_correct


def test_wrong_times_and_wrong_outcome(path):
    s = _score(path, _plan(entity_columns=[], aggregate_rows=True, empty_buckets="zero",
                           signals=[signal("load", "load", aggregate="sum")]))
    assert not s.dataset_correct and not s.times_correct
    no = make_plan(outcome="not_time_series", outcome_reason="x", layout=None, time=None, signals=[], dataset=None)
    s = _score(path, no)
    assert not s.outcome_correct and not s.dataset_correct


def test_the_best_of_several_accepted_plans_counts(path):
    without_north = _plan(row_filters=[{"column": "sensor", "operator": "not_equals", "values": ["north"]}])
    accepted = [("all", _plan(), dry_run(_plan(), path)), ("south only", without_north, dry_run(without_north, path))]
    s = score_plan(CASE, without_north, dry_run(without_north, path), accepted)
    assert s.dataset_correct and s.matched_plan == "south only"


def test_an_expected_non_import(path):
    no = make_plan(outcome="unsupported_layout", outcome_reason="x", layout=None, time=None, signals=[], dataset=None)
    s = score_plan(CASE, no, dry_run(no, path), [("expected", no, dry_run(no, path))])
    assert s.outcome_correct and s.dataset_correct
    assert not score_plan(CASE, None, None, [("expected", no, None)]).outcome_correct
