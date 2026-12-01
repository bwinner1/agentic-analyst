"""Converting a passed Dry run to TimeNet, and reading it back."""

import math

import pytest

pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")

from import_helpers import make_plan, signal, write_text  # noqa: E402
from timenet.reader import TimeFReader  # noqa: E402
from timenet_import.convert import ConvertError, to_dataset, write_dataset  # noqa: E402
from timenet_import.dry_run import dry_run  # noqa: E402


def _read_back(tmp_path, plan, path):
    report = dry_run(plan, path)
    assert report.ok, report.summary()
    version = write_dataset(to_dataset(report), tmp_path / "registry")
    with TimeFReader.open(version) as reader:
        return reader.read()


def test_regular_axis_with_gap_marker_and_categories(tmp_path):
    path = write_text(tmp_path, "air.csv", "time;load;state\n"
                      "2024-01-01 00:00;1,5;on\n2024-01-01 01:00;-200;off\n2024-01-01 03:00;2,0;on\n")
    plan = make_plan(layout={"delimiter": ";", "decimal_mark": ","}, missing_markers=["-200"],
                     signals=[signal("load", "load", unit="kW"), signal("state", "state", kind="categorical")])
    back = _read_back(tmp_path, plan, path)
    assert back.metadata.dataset_id == "local/test" and len(back.records) == 1 and not list(back.iter_tasks())
    signals = {s.name: s for s in back.records[0].walk_signals()}
    load = signals["load"].to_arrow().to_pylist()
    assert load[0] == 1.5 and load[1] is None and load[2] is None and load[3] == 2.0
    assert signals["state"].to_arrow().to_pylist() == ["on", "off", None, "on"]
    assert str(signals["load"].spec.unit_value) == "kilowatt"
    assert signals["load"].spec.missing is not None
    assert back.records[0].metadata["time_basis"] == "wall_clock"


def test_monthly_entities_on_an_irregular_axis(tmp_path):
    path = write_text(tmp_path, "m.csv", "month,land,usd\n2024-03,A,3\n2024-01,A,1\n2024-01,B,5\n")
    plan = make_plan(time={"columns": ["month"], "parse": "format", "format": "%Y-%m", "frequency": "monthly"},
                     entity_columns=["land"], signals=[signal("exports", "usd", unit_label="millions of USD")])
    back = _read_back(tmp_path, plan, path)
    a = next(r for r in back.records if r.metadata["entity"] == {"land": "A"})
    sig = next(iter(a.walk_signals()))
    assert sig.to_arrow().to_pylist() == [1.0, 3.0]
    days = [int(o) // 86_400_000_000 for o in sig.time_offsets_us()]
    assert days == [0, 60]                                   # 1 Jan to 1 Mar 2024
    assert a.metadata["unit_labels"] == {"exports": "millions of USD"}
    assert sig.spec.missing is None                          # nothing missing, so nulls stay forbidden
    assert not any(math.isnan(v) for v in sig.to_arrow().to_pylist())


def test_a_failed_dry_run_is_not_converted(tmp_path):
    path = write_text(tmp_path, "bad.csv", "time,load\nnot a time,1\n")
    with pytest.raises(ConvertError, match="did not pass"):
        to_dataset(dry_run(make_plan(), path))
