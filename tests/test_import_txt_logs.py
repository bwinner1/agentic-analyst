"""A delimited `.txt` machine log (a note line above the header, semicolons) imports like a CSV."""

import pytest

pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")

from import_helpers import make_plan, signal, write_text  # noqa: E402
from timenet_import.catalog import load  # noqa: E402
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402
from timenet_import.dry_run import dry_run  # noqa: E402
from timenet_import.profile import profile_file  # noqa: E402

LOG = "# controller export | Line 3 | Sensor S-402 | interval 15 min\ntimestamp;sensor_id;line;temperature_c;status\n" + "".join(
    f"2026-09-01 {h:02d}:{m:02d}:00;S-402;Line 3;{60 + h + m / 100:.1f};OK\n" for h in range(3) for m in (0, 15, 30, 45))


def _plan(delimiter=";", **changes):
    return make_plan(
        layout={"header_row": 2, "first_data_row": 3, "delimiter": delimiter},
        time={"columns": ["timestamp"], "parse": "iso", "format": None, "timezone": None, "frequency": "quarter_hour"},
        entity_columns=["sensor_id"],
        signals=[signal("temperature_c", "temperature_c", unit="degC"), signal("status", "status", kind="categorical")],
        dropped_columns=[{"column": "line", "reason": "constant", "note": None}],
        dataset={"dataset_id": "local/s402", "name": "S-402", "description": "Test log."}, **changes)


@pytest.mark.parametrize("delimiter", [";", "\t", "|"])
def test_profile_finds_the_separator_of_a_txt_log(tmp_path, delimiter):
    path = write_text(tmp_path, "sensor_S402_logs.txt", LOG.replace(";", delimiter))
    assert profile_file(path).delimiter == delimiter


def test_a_txt_log_imports_into_timenet(tmp_path):
    path = write_text(tmp_path, "sensor_S402_logs.txt", LOG)
    report = dry_run(_plan(), path)
    assert report.ok, report.summary()
    registry = tmp_path / "registry"
    write_dataset(to_dataset(report), registry)
    data = load("local/s402", registry)
    frame = data.records["S-402"]
    assert len(frame) == 12 and frame["temperature_c"].max() == pytest.approx(62.5)
    assert data.units["temperature_c"] == "degree_Celsius"   # TimeNet stores the pint name
