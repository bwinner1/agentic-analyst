"""Check the Sensor Hero Case against raw evidence and both registry contracts."""

from __future__ import annotations

import csv
import json
import math
from datetime import datetime
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
pymupdf = pytest.importorskip("pymupdf")
openpyxl = pytest.importorskip("openpyxl")
pytest.importorskip("fpdf", minversion="2.8")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")

from benchmarks.generate_sensor_case import DATASETS, DOCUMENTS, generate, hero_plans, load_into_registries  # noqa: E402
from benchmarks.sensor_questions import ORDER_NOUNS, QUESTIONS, REFERENCES, reference  # noqa: E402
from timenet_import import catalog  # noqa: E402

SENSORS = ("S-401", "S-402", "S-403")
CLIMATE = "Facilities/hall_climate_bms.csv"
ORDERS = "Maintenance/sap_pm_work_orders.xlsx"
CLAIM = "Quality/supplier_claim_letter.pdf"
DATASHEET = "Procurement/S402_sensor_datasheet.pdf"
DOC_IDS = ["quality/supplier_claim_letter", "procurement/s402_sensor_datasheet"]
ORDER_COLUMNS = ["order_id", "date", "equipment_id", "hall", "work_type", "notes", "downtime_min", "cost_chf"]
VIBRATION_NOTE = "Line 3 press vibration mount recalibration - high mechanical shock noted"
FAILURE_NOTE = "Sensor S-402 signal lost at 06:12 - unit removed for warranty claim"


@pytest.fixture
def case(tmp_path: Path) -> Path:
    root = tmp_path / "case"
    generate(root)
    return root


def _sensor_path(root: Path, sensor: str) -> Path:
    return root / f"Production/sensor_{sensor.replace('-', '')}_logs.txt"


def _sensor(root: Path, sensor: str) -> pd.DataFrame:
    return pd.read_csv(_sensor_path(root, sensor), sep=";", skiprows=1, parse_dates=["timestamp"])


def _daily_means(root: Path) -> pd.Series:
    readings = pd.concat([_sensor(root, sensor) for sensor in SENSORS], ignore_index=True)
    return readings.groupby(readings["timestamp"].dt.normalize())["temperature_c"].mean()


def _orders(root: Path) -> pd.DataFrame:
    orders = pd.read_excel(root / ORDERS, engine="openpyxl", sheet_name="PM_Orders")
    orders["date"] = pd.to_datetime(orders["date"], format="%d.%m.%Y")
    return orders


def _pdf_pages(path: Path) -> list[str]:
    with pymupdf.open(path) as document:
        assert document.metadata["creationDate"] == "D:20261007080000Z"
        assert all(font[3].startswith("Helvetica") for page in document for font in page.get_fonts())
        return [page.get_text() for page in document]


def test_generated_paths_and_manifest(tmp_path: Path) -> None:
    root = tmp_path / "case"
    outputs = generate(root)
    entries = [
        {"path": "Production/sensor_S401_logs.txt", "department": "Production", "kind": "timeseries",
         "dataset_id": "hero/production-sensor-s401"},
        {"path": "Production/sensor_S402_logs.txt", "department": "Production", "kind": "timeseries",
         "dataset_id": "hero/production-sensor-s402"},
        {"path": "Production/sensor_S403_logs.txt", "department": "Production", "kind": "timeseries",
         "dataset_id": "hero/production-sensor-s403"},
        {"path": CLIMATE, "department": "Facilities", "kind": "timeseries", "dataset_id": "hero/facilities-hall-climate"},
        {"path": ORDERS, "department": "Maintenance", "kind": "timeseries", "dataset_id": "hero/maintenance-pm-orders"},
        {"path": CLAIM, "department": "Quality", "kind": "document", "doc_id": DOC_IDS[0]},
        {"path": DATASHEET, "department": "Procurement", "kind": "document", "doc_id": DOC_IDS[1]},
    ]
    assert set(outputs) == {entry["path"] for entry in entries} | {"manifest.json"}
    assert all(path == root / relative and path.is_absolute() and path.is_file() for relative, path in outputs.items())
    manifest = json.loads(outputs["manifest.json"].read_text(encoding="utf-8"))
    assert sorted(manifest, key=lambda entry: entry["path"]) == sorted(entries, key=lambda entry: entry["path"])


@pytest.mark.parametrize(("sensor", "minimum", "peak", "peak_time", "threshold", "start", "end"), [
    ("S-401", 50.0, 69.8, "2026-09-08 15:30", 66.0, "2026-09-08 13:00", "2026-09-08 17:45"),
    ("S-402", 52.0, 71.4, "2026-09-12 14:15", 68.0, "2026-09-12 12:00", "2026-09-12 16:45"),
    ("S-403", 54.0, 89.2, "2026-09-10 13:45", 85.0, "2026-09-10 12:30", "2026-09-10 15:00"),
])
def test_sensor_peak_and_export(case: Path, sensor: str, minimum: float, peak: float, peak_time: str,
                                threshold: float, start: str, end: str) -> None:
    content = _sensor_path(case, sensor).read_bytes()
    assert b"\r" not in content
    metadata, header, *_ = content.decode("utf-8").splitlines()
    assert metadata == f"# AlpenSens TempPro controller export | Line 3 Hydraulic Press | Sensor {sensor} | interval 15 min"
    assert header == "timestamp;sensor_id;line;temperature_c;status"
    text = pd.read_csv(_sensor_path(case, sensor), sep=";", skiprows=1, dtype=str)
    assert text["temperature_c"].str.fullmatch(r"\d+\.\d").all()
    assert text["timestamp"].str.fullmatch(r"2026-09-\d{2} \d{2}:\d{2}:00").all()

    data = _sensor(case, sensor)
    assert len(data) == 1273
    assert pd.DatetimeIndex(data["timestamp"]).equals(pd.date_range("2026-09-01", "2026-09-14 06:00", freq="15min"))
    assert data["line"].eq("Line 3").all()
    assert data["sensor_id"].eq(sensor).all()
    values = data["temperature_c"]
    assert values.min() >= minimum
    assert values.max() == peak
    assert data.loc[values.eq(peak), "timestamp"].tolist() == [pd.Timestamp(peak_time)]
    midday = data["timestamp"].dt.hour.between(13, 17)
    overnight = data["timestamp"].dt.hour.between(1, 5)
    assert values.loc[midday].mean() > values.loc[overnight].mean()
    high = data.loc[values.gt(threshold), "timestamp"]
    assert not high.empty and high.between(start, end).all()
    assert data["status"].eq(values.gt(85.0).map({True: "OVER_TEMP", False: "OK"})).all()
    if sensor == "S-402":
        assert 60.9 <= values.mean() <= 61.5
        assert not values.gt(85.0).any()
        assert content.decode("utf-8").splitlines()[2] == "2026-09-01 00:00:00;S-402;Line 3;61.3;OK"
    if sensor == "S-403":
        assert 3 <= len(high) <= 8
        outside_event_day = data["timestamp"].dt.normalize().ne(pd.Timestamp("2026-09-10"))
        assert values.loc[outside_event_day].le(72.0).all()


def test_combined_daily_mean_has_a_clear_peak(case: Path) -> None:
    daily = _daily_means(case)
    assert daily.index.equals(pd.date_range("2026-09-01", "2026-09-14", freq="D"))
    winner = pd.Timestamp("2026-09-10")
    assert daily.idxmax() == winner
    assert daily.loc[winner] - daily.drop(winner).max() >= 0.3


def test_bms_grid_ranges_and_missing_humidity(case: Path) -> None:
    text = pd.read_csv(case / CLIMATE, dtype=str, keep_default_na=False)
    assert text.columns.tolist() == ["timestamp", "hall", "ambient_temp_c", "humidity_pct"]
    assert len(text) == 720
    assert text["ambient_temp_c"].str.fullmatch(r"\d+\.\d").all()
    assert text["humidity_pct"].str.fullmatch(r"\d+\.\d|").all()
    times = pd.date_range("2026-09-01", "2026-09-15 23:00", freq="h")
    assert text["timestamp"].tolist() == times.strftime("%Y-%m-%d %H:%M").repeat(2).tolist()
    assert text["hall"].tolist() == ["Hall_1", "Hall_3"] * 360
    assert text.loc[text["humidity_pct"].eq(""), "hall"].tolist() == ["Hall_1"] * 3

    climate = pd.read_csv(case / CLIMATE, parse_dates=["timestamp"])
    hall1 = climate.loc[climate["hall"].eq("Hall_1")]
    hall3 = climate.loc[climate["hall"].eq("Hall_3")]
    assert hall1["ambient_temp_c"].between(17.5, 26.0).all()
    assert hall1["humidity_pct"].dropna().between(35, 65).all()
    assert not hall3.isna().any().any()
    temperatures = hall3["ambient_temp_c"]
    assert temperatures.min() == 19.4 and temperatures.eq(19.4).sum() == 1
    assert temperatures.max() == 28.2 and temperatures.eq(28.2).sum() == 1
    assert hall3.loc[temperatures.eq(28.2), "timestamp"].dt.strftime("%Y-%m-%d").item() == "2026-09-05"
    peak_day = hall3["timestamp"].dt.normalize().eq(pd.Timestamp("2026-09-12"))
    assert 24.0 <= temperatures.loc[peak_day].max() <= 27.0


def test_sap_orders_preserve_date_text_and_incident_details(case: Path) -> None:
    workbook = openpyxl.load_workbook(case / ORDERS, read_only=True)
    try:
        assert workbook.sheetnames == ["PM_Orders"]
        assert workbook.properties.creator == "SAP PM export"
        assert workbook.properties.created == workbook.properties.modified == datetime(2026, 10, 7, 8)
        header, *rows = workbook["PM_Orders"].iter_rows()
        assert [cell.value for cell in header] == ORDER_COLUMNS
        assert len(rows) == 25
        for row in rows:
            date, downtime, cost = row[1], row[6], row[7]
            assert date.data_type == "s" and isinstance(date.value, str)
            assert datetime.strptime(date.value, "%d.%m.%Y").strftime("%d.%m.%Y") == date.value
            assert downtime.data_type == "n" and isinstance(downtime.value, int)
            assert cost.data_type == "n" and isinstance(cost.value, (float, int))
            assert cost.number_format == "0.00" and cost.value == round(cost.value, 2)
    finally:
        workbook.close()

    orders = _orders(case)
    assert orders["order_id"].str.fullmatch(r"WO-90\d{2}").all() and orders["order_id"].is_unique
    assert orders["order_id"].is_monotonic_increasing and orders["date"].is_monotonic_increasing
    assert orders["date"].between("2026-08-18", "2026-10-06").all()
    assert set(orders["work_type"]) == {"Preventive", "Corrective", "Inspection"}
    assert set(orders["hall"]) == {"Hall_1", "Hall_3"}
    hall3_equipment = {"S-401", "S-402", "S-403", "PRESS-L3", "PUMP-L3", "HVAC-H3"}
    assert orders.loc[orders["equipment_id"].isin(hall3_equipment), "hall"].eq("Hall_3").all()
    assert not orders.duplicated(["equipment_id", "date"]).any()

    september = orders["date"].dt.to_period("M").eq(pd.Period("2026-09"))
    hall3 = orders["hall"].eq("Hall_3")
    assert 8 <= (september & hall3).sum() <= 14
    assert (~september & hall3).sum() >= 2
    assert (september & ~hall3).any()
    assert (september & orders["date"].dt.day.le(12)).sum() >= 5

    press = orders.loc[orders["equipment_id"].eq("PRESS-L3") & orders["date"].eq(pd.Timestamp("2026-09-13"))]
    assert press[["hall", "work_type", "notes"]].values.tolist() == [["Hall_3", "Inspection", "Hydraulic press seal inspection"]]
    s402 = orders.loc[orders["equipment_id"].eq("S-402")].set_index("order_id")
    assert len(s402) == 3 and s402["hall"].eq("Hall_3").all()
    assert s402.loc["WO-9041", ["date", "work_type", "notes", "downtime_min", "cost_chf"]].tolist() == [
        pd.Timestamp("2026-09-12"), "Corrective", VIBRATION_NOTE, 95, 1240.00,
    ]
    assert s402.loc["WO-9048", ["date", "work_type", "notes", "downtime_min", "cost_chf"]].tolist() == [
        pd.Timestamp("2026-09-14"), "Corrective", FAILURE_NOTE, 210, 380.00,
    ]
    assert s402.drop(["WO-9041", "WO-9048"])[["date", "work_type", "notes", "downtime_min"]].values.tolist() == [
        [pd.Timestamp("2026-08-21"), "Preventive", "Routine calibration check", 30],
    ]
    assert orders.loc[september & orders["equipment_id"].eq("S-402"), "downtime_min"].sum() == 305
    window = pd.Timestamp("2026-09-14 06:12") - s402.at["WO-9041", "date"]
    assert pd.Timedelta(0) < window <= pd.Timedelta(hours=72)


def test_pdfs_contain_only_the_intended_claim_and_specs(case: Path) -> None:
    letter, = _pdf_pages(case / CLAIM)
    for phrase in ("AlpenSens GmbH - Warranty Department", "Claim #WC-2026-884", "S-402", "Line 3 Hydraulic Press",
                   "2026-09-14", "CHF 18,500", "thermal overload exceeding the rated operating temperature"):
        assert phrase in letter
    letter.encode("latin-1")
    assert "85" not in letter

    overview, specifications = _pdf_pages(case / DATASHEET)
    assert "AlpenSens TempPro S-400 Series" in overview and "S-401 - S-405" in overview
    assert "85" not in overview and specifications.count("85.0") == 1
    assert "Environmental Specifications" in specifications
    for line in ("Continuous Operating Temperature: -20.0 °C to +85.0 °C", "Short-Term Surge Limit: 95.0 °C (< 5 min)",
                 "Max Mechanical Vibration: 5.0 G RMS", "Warranty Period: 24 months"):
        assert line in specifications.splitlines()
    for term in ("95", "5.0 G", "24 months"):
        assert (overview + specifications).count(term) == 1


def test_deterministic_exports_and_reference_answers(case: Path, tmp_path: Path) -> None:
    new_case = tmp_path / "second"
    paths = generate(new_case)
    for relative, path in paths.items():
        assert (case / relative).read_bytes() == path.read_bytes(), relative
        if path.suffix == ".pdf":
            assert _pdf_pages(case / relative) == _pdf_pages(path)
    pd.testing.assert_frame_equal(_orders(case), _orders(new_case))
    assert hero_plans(case) == hero_plans(new_case)

    readings = _sensor(case, "S-402")
    climate = pd.read_csv(case / CLIMATE)
    hall3_peak_day = climate["hall"].eq("Hall_3") & climate["timestamp"].str.startswith("2026-09-12")
    orders = _orders(case)
    september = orders["date"].dt.month.eq(9)
    hall3 = orders.loc[september & orders["hall"].eq("Hall_3")]
    expected = {
        "Q01": ("REJECTED", {"s402_peak_c": 71.4, "datasheet_limit_c": 85.0, "readings_above_limit": 0.0}, {}),
        "Q02": (None, {"max_continuous_temp_c": 85.0, "claim_amount_chf": 18500.0}, {}),
        "Q03": (None, {"s402_mean_c": round(readings["temperature_c"].mean(), 2), "s402_peak_c": 71.4},
                {"peak_time": "2026-09-12 14:15"}),
        "Q04": ("YES", {"peak_c": 89.2}, {"sensor": "S-403"}),
        "Q05": ("NO", {"hall3_max_c": climate.loc[hall3_peak_day, "ambient_temp_c"].max(), "s402_peak_c": 71.4},
                {"date": "2026-09-12"}),
        "Q06": (None, {"s402_september_downtime_min": 305.0}, {"order_id": "WO-9041"}),
        "Q07": (None, {"combined_mean_c": round(_daily_means(case).loc["2026-09-10"], 2)}, {"date": "2026-09-10"}),
        "Q08": (None, {"hall3_september_orders": len(hall3), "hall3_september_cost_chf": round(hall3["cost_chf"].sum(), 2)}, {}),
        "Q09": (None, {"vibration_limit_g_rms": 5.0}, {"order_id": "WO-9041"}),
        "Q10": (None, {}, {"data_end": "2026-09-14"}),
    }
    assert list(REFERENCES) == [question.id for question in QUESTIONS] == list(expected)
    for question in QUESTIONS:
        qid = question.id
        result = reference(qid, case)
        verdict, numbers, strings = expected[qid]
        status = "out_of_coverage" if qid == "Q10" else "answered"
        assert set(result) == {"status", "verdict", "numbers", "strings", "details", "stated"}
        assert result["stated"] == ({"s402_orders_in_72h_before_failure": (1.0, ORDER_NOUNS)} if qid == "Q06" else {})
        assert result["status"] == question.expected_status == status
        assert (result["verdict"], result["numbers"], result["strings"]) == (verdict, numbers, strings)
        assert all(isinstance(value, float) and math.isfinite(value) for value in result["numbers"].values())
        assert result == REFERENCES[qid](new_case)

    assert reference("Q02", case)["details"] == {"datasheet_page": 2, "claim_page": 1}
    work = reference("Q06", case)["details"]
    assert work["failure_time"] == "2026-09-14 06:12" and work["window_start"] == "2026-09-11 06:12"
    assert work["prior_orders"] == [{"order_id": "WO-9041", "date": "2026-09-12", "work_type": "Corrective",
                                    "notes": VIBRATION_NOTE}]
    evidence = reference("Q09", case)["details"]
    assert evidence["hypothesis"] and "co-occurrence" in evidence["evidence_strength"].lower()


def test_manual_timing_template_matches_questions() -> None:
    path = Path(__file__).resolve().parents[1] / "benchmarks" / "manual_baseline_template.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == ["id", "question", "manual_sec", "timed_by", "tool", "notes"]
        assert list(reader) == [
            {"id": question.id, "question": question.question, "manual_sec": "", "timed_by": "",
             "tool": "Excel (no LLM)", "notes": ""} for question in QUESTIONS
        ]


def test_load_hero_timenet_registry(case: Path, tmp_path: Path) -> None:
    registry, docs = tmp_path / "reg", tmp_path / "docs"
    loaded = load_into_registries(case, registry=registry, docs_root=docs, load_documents=False)
    assert loaded == {"datasets": list(DATASETS), "documents": []}
    infos = catalog.list_datasets(registry)
    assert [info.dataset_id for info in infos] == sorted(DATASETS)
    for info in infos:
        record = info.imported
        source = DATASETS[info.dataset_id]
        assert record is not None
        assert set(record) == {"dataset_id", "version", "imported_at", "source_file", "intent", "privacy", "backend",
                               "rounds", "seconds", "usage", "reasoning", "findings", "clarifications", "dry_run", "plan",
                               "department", "source_path"}
        assert record["department"] == source["department"] and record["source_path"] == source["file"]
        assert record["dataset_id"] == info.dataset_id and record["version"] == info.version
        assert record["backend"] == {"backend": "deterministic", "model": "hero-case plan (no model)"}
        assert record["privacy"] == "full" and record["rounds"] == 0 and record["seconds"] == 0.0
        assert record["usage"] == {} and record["findings"] == record["clarifications"] == []
        assert "0 error(s), 0 warning(s)" in record["dry_run"] and record["plan"]["dataset"]["license"] == "NONE"

    s402 = catalog.load("hero/production-sensor-s402", registry)
    assert list(s402.records) == ["S-402"]
    temperatures = s402.records["S-402"]["temperature_c"]
    assert len(temperatures) == 1273 and temperatures.notna().all()
    assert temperatures.idxmax() == pd.Timestamp("2026-09-12 14:15") and temperatures.max() == 71.4

    climate = catalog.load("hero/facilities-hall-climate", registry)
    assert set(climate.records) == {"Hall_1", "Hall_3"}
    assert all(len(hall) == 360 for hall in climate.records.values())
    assert climate.records["Hall_1"]["humidity_pct"].isna().sum() == 3

    maintenance = catalog.load("hero/maintenance-pm-orders", registry)
    orders = _orders(case)
    assert set(maintenance.records) == set(orders["equipment_id"])
    assert sum(len(frame) for frame in maintenance.records.values()) == 25
    for equipment, frame in maintenance.records.items():
        raw = orders.loc[orders["equipment_id"].eq(equipment)].set_index("date")
        assert frame["order_id"].to_dict() == raw["order_id"].to_dict()
    row = maintenance.records["S-402"].loc[pd.Timestamp("2026-09-12")]
    assert row["order_id"] == "WO-9041" and row["downtime_min"] == 95
    assert maintenance.units["cost_chf"] == "CHF"


def test_load_hero_document_store(case: Path, tmp_path: Path) -> None:
    documents = pytest.importorskip("analyst_agents.documents")
    docs_root = tmp_path / "docs"
    loaded = load_into_registries(case, registry=tmp_path / "reg", docs_root=docs_root)
    assert loaded == {"datasets": list(DATASETS), "documents": DOC_IDS}
    store = documents.DocumentStore(docs_root)
    for doc_id, (relative, source) in zip(DOC_IDS, DOCUMENTS.items()):
        record = store.get(doc_id)
        assert record.department == source["department"] and record.kind == "pdf"
        assert record.pages == _pdf_pages(case / relative)
        assert store.path(doc_id).read_bytes() == (case / relative).read_bytes()
