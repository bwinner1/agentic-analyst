"""Build and optionally register the deterministic, five-department Sensor Hero Case."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
import pandas as pd
from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.writer.excel import ExcelWriter

REPO = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(REPO))

from timenet_import import catalog
from timenet_import.convert import to_dataset, write_dataset
from timenet_import.dry_run import dry_run
from timenet_import.schema import DatasetCard, DroppedColumn, ImportPlan, Layout, SignalSpec, TimeSpec

HERO_DIR: Path = REPO / "data" / "sensor_hero_case"
SENSORS = ("S-401", "S-402", "S-403")
CLIMATE_FILE = "Facilities/hall_climate_bms.csv"
ORDERS_FILE = "Maintenance/sap_pm_work_orders.xlsx"
CLAIM_FILE = "Quality/supplier_claim_letter.pdf"
DATASHEET_FILE = "Procurement/S402_sensor_datasheet.pdf"
EXPORT_TIME = datetime(2026, 10, 7, 8, tzinfo=timezone.utc)

# TimeNet 0.12 can write manifests using the Windows locale. Keep dataset cards ASCII.
DATASETS: dict[str, dict] = {
    f"hero/production-sensor-{sensor.replace('-', '').lower()}": {
        "file": f"Production/sensor_{sensor.replace('-', '')}_logs.txt",
        "department": "Production",
        "name": f"Production - Sensor {sensor} logs",
    }
    for sensor in SENSORS
}
DATASETS.update({
    "hero/facilities-hall-climate": {
        "file": CLIMATE_FILE, "department": "Facilities", "name": "Facilities - Hall climate",
    },
    "hero/maintenance-pm-orders": {
        "file": ORDERS_FILE, "department": "Maintenance", "name": "Maintenance - SAP PM work orders",
    },
})
DOCUMENTS: dict[str, dict] = {CLAIM_FILE: {"department": "Quality"}, DATASHEET_FILE: {"department": "Procurement"}}


def _write_sensor_logs(out_dir: Path, rng: np.random.Generator) -> None:
    times = pd.date_range("2026-09-01 00:00", "2026-09-14 06:00", freq="15min")
    hours = times.hour.to_numpy() + times.minute.to_numpy() / 60
    cycle = np.cos(2 * np.pi * (hours - 15) / 24)
    drift = np.linspace(-0.6, 0.6, len(times))
    temperatures = {
        "S-401": np.clip(59.0 + 3.8 * cycle + drift + rng.normal(0, 0.65, len(times)), 50.0, 66.0),
        "S-402": np.clip(61.2 + 4.0 * cycle + drift + rng.normal(0, 0.65, len(times)), 52.0, 68.0),
        "S-403": np.clip(63.4 + 4.2 * cycle + drift + rng.normal(0, 0.65, len(times)), 54.0, 72.0),
    }
    temperatures["S-402"][0] = 61.3
    for sensor, peak_time, peak, rise in (
        ("S-401", "2026-09-08 15:30", 69.8, 6.5),
        ("S-402", "2026-09-12 14:15", 71.4, 6.2),
    ):
        offsets = (times - pd.Timestamp(peak_time)) / pd.Timedelta(hours=1)
        near_peak = abs(offsets) <= 2.5
        bump = rise * (1 + np.cos(np.pi * offsets[near_peak] / 2.5)) / 2
        values = temperatures[sensor]
        values[near_peak] = np.minimum(values[near_peak] + bump, peak - 0.1)
        values[times.get_loc(peak_time)] = peak

    # The S-403 event raises the whole day's mean and briefly crosses the continuous limit.
    event_day = times.normalize() == pd.Timestamp("2026-09-10")
    temperatures["S-403"][event_day] += 4.5 * np.exp(-((hours[event_day] - 14) / 7) ** 2) + 2.0
    event_profile = [77.1, 79.3, 81.0, 82.0, 84.7, 85.5, 86.4, 87.8, 89.2, 88.1, 86.7, 85.4,
                     84.9, 83.2, 81.4, 79.2, 77.7]
    event_start = times.get_loc("2026-09-10 11:45")
    temperatures["S-403"][event_start:event_start + len(event_profile)] = event_profile

    for sensor, values in temperatures.items():
        path = out_dir / f"Production/sensor_{sensor.replace('-', '')}_logs.txt"
        with path.open("w", encoding="utf-8", newline="\n") as output:
            output.write(f"# AlpenSens TempPro controller export | Line 3 Hydraulic Press | Sensor {sensor} | interval 15 min\n")
            output.write("timestamp;sensor_id;line;temperature_c;status\n")
            for time, value in zip(times, values.round(1)):
                status = "OVER_TEMP" if value > 85.0 else "OK"
                output.write(f"{time:%Y-%m-%d %H:%M:%S};{sensor};Line 3;{value:.1f};{status}\n")


def _write_climate(path: Path, rng: np.random.Generator) -> None:
    times = pd.date_range("2026-09-01 00:00", "2026-09-15 23:00", freq="h")
    hours = times.hour.to_numpy()
    cycle = np.cos(2 * np.pi * (hours - 15) / 24)
    weather = 0.55 * np.sin(np.arange(len(times)) * 2 * np.pi / (24 * 8))
    hall1 = np.clip(21.0 + 2.4 * cycle + weather + rng.normal(0, 0.4, len(times)), 17.5, 26.0)
    hall3 = np.clip(22.8 + 2.3 * cycle + weather + rng.normal(0, 0.4, len(times)), 19.5, 28.1)
    hall3[times.get_loc("2026-09-03 04:00")] = 19.4
    hall3[times.get_loc("2026-09-05 15:00")] = 28.2
    humidity1 = np.clip(51 - 6 * cycle + rng.normal(0, 2, len(times)), 35.0, 65.0)
    humidity3 = np.clip(48 - 5 * cycle + rng.normal(0, 2, len(times)), 35.0, 65.0)
    missing_humidity_rows = {57, 173, 308}
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("timestamp", "hall", "ambient_temp_c", "humidity_pct"))
        for i, time in enumerate(times):
            stamp = time.strftime("%Y-%m-%d %H:%M")
            humidity = "" if i in missing_humidity_rows else f"{humidity1[i]:.1f}"
            writer.writerow((stamp, "Hall_1", f"{hall1[i]:.1f}", humidity))
            writer.writerow((stamp, "Hall_3", f"{hall3[i]:.1f}", f"{humidity3[i]:.1f}"))


def _write_orders(path: Path) -> None:
    workbook = Workbook()
    workbook.properties.creator = "SAP PM export"
    workbook.properties.created = workbook.properties.modified = EXPORT_TIME.replace(tzinfo=None)
    sheet = workbook.active
    sheet.title = "PM_Orders"
    sheet.append(("order_id", "date", "equipment_id", "hall", "work_type", "notes", "downtime_min", "cost_chf"))
    orders = [
        (9020, "18.08.2026", "CONV-L1", "Preventive", "Belt alignment and lubrication", 40, 225.50),
        (9022, "21.08.2026", "S-402", "Preventive", "Routine calibration check", 30, 185.00),
        (9024, "25.08.2026", "ROBOT-L1", "Inspection", "Checked gripper backlash", 15, 87.50),
        (9025, "28.08.2026", "PUMP-L3", "Corrective", "Replaced worn coupling insert", 85, 640.75),
        (9028, "01.09.2026", "HVAC-H1", "Preventive", "Replaced air intake filters", 35, 310.00),
        (9029, "02.09.2026", "HVAC-H3", "Preventive", "Cleaned coils and changed filters", 45, 345.50),
        (9030, "03.09.2026", "PRESS-L3", "Inspection", "Checked cylinder pressure and seals", 25, 205.00),
        (9031, "04.09.2026", "CONV-L1", "Corrective", "Replaced infeed roller", 55, 462.50),
        (9032, "05.09.2026", "S-401", "Preventive", "Verified reference probe offset", 20, 148.75),
        (9033, "07.09.2026", "ROBOT-L1", "Preventive", "Lubricated joint bearings", 45, 272.00),
        (9035, "08.09.2026", "S-401", "Inspection", "Checked probe lead and connector", 15, 110.00),
        (9037, "09.09.2026", "HVAC-H1", "Inspection", "Checked supply damper travel", 10, 84.25),
        (9038, "10.09.2026", "S-403", "Inspection", "Reviewed high temperature alarm and checked probe seating", 35, 215.75),
        (9040, "11.09.2026", "CONV-L1", "Preventive", "Adjusted photoelectric gate", 20, 105.00),
        (9041, "12.09.2026", "S-402", "Corrective", "Line 3 press vibration mount recalibration - high mechanical shock noted", 95, 1240.00),
        (9044, "13.09.2026", "PRESS-L3", "Inspection", "Hydraulic press seal inspection", 40, 280.00),
        (9048, "14.09.2026", "S-402", "Corrective", "Sensor S-402 signal lost at 06:12 - unit removed for warranty claim", 210, 380.00),
        (9050, "16.09.2026", "PUMP-L3", "Preventive", "Flushed oil strainer", 45, 260.50),
        (9052, "19.09.2026", "ROBOT-L1", "Corrective", "Replaced wrist position switch", 80, 670.00),
        (9053, "21.09.2026", "HVAC-H3", "Inspection", "Checked air balance after filter service", 15, 96.75),
        (9056, "24.09.2026", "PRESS-L3", "Preventive", "Changed pressure return filter", 60, 420.00),
        (9059, "28.09.2026", "S-403", "Preventive", "Verified readings against shop reference", 25, 165.25),
        (9061, "01.10.2026", "CONV-L1", "Inspection", "Checked belt tension before shift", 10, 75.00),
        (9064, "03.10.2026", "HVAC-H3", "Corrective", "Replaced damper actuator", 75, 540.25),
        (9066, "06.10.2026", "PRESS-L3", "Preventive", "Checked oil and cleaned reservoir breather", 40, 295.50),
    ]
    for order, date, equipment, work_type, notes, downtime, cost in orders:
        hall = "Hall_1" if equipment.endswith(("-L1", "-H1")) else "Hall_3"
        sheet.append((f"WO-{order}", date, equipment, hall, work_type, notes, downtime, cost))
        sheet.cell(sheet.max_row, 2).number_format = "@"
        sheet.cell(sheet.max_row, 8).number_format = "0.00"

    # Workbook.save() replaces the modified date, and ZIP entries otherwise get the build time.
    buffer = BytesIO()
    ExcelWriter(workbook, ZipFile(buffer, "w", ZIP_DEFLATED)).save()
    with ZipFile(buffer) as original, ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name in original.namelist():
            entry = ZipInfo(name, EXPORT_TIME.timetuple()[:6])
            archive.writestr(entry, original.read(name), compress_type=ZIP_DEFLATED)


def _new_pdf(title: str) -> FPDF:
    pdf = FPDF()
    pdf.set_creation_date(EXPORT_TIME)
    pdf.set_title(title)
    pdf.set_author("AlpenSens GmbH")
    pdf.set_margins(22, 24, 22)
    pdf.add_page()
    return pdf


def _heading(pdf: FPDF, title: str, *, size: int = 18) -> None:
    pdf.set_font("Helvetica", "B", size)
    pdf.cell(h=10, text=title, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", size=11)


def _paragraph(pdf: FPDF, text: str) -> None:
    pdf.multi_cell(w=0, h=6, text=text, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)


def _write_claim(path: Path) -> None:
    pdf = _new_pdf("Claim #WC-2026-884")
    _heading(pdf, "AlpenSens GmbH - Warranty Department", size=16)
    _paragraph(pdf, "To: Customer Quality Team\n7 October 2026")
    _heading(pdf, "Claim #WC-2026-884")
    _paragraph(pdf, "Equipment: Line 3 Hydraulic Press\nSensor: S-402\nReported failure date: 2026-09-14")
    _paragraph(pdf, "Dear Quality Team,")
    _paragraph(pdf, "We have completed our initial assessment of the returned sensor. The damage is consistent with "
                    "thermal overload exceeding the rated operating temperature. We are declining warranty coverage "
                    "on that basis. The amount in dispute is CHF 18,500.")
    _paragraph(pdf, "If you wish us to review the decision, please send the controller export and any service records "
                    "covering the days before the failure. We will retain the returned unit pending your reply.")
    _paragraph(pdf, "Kind regards,\nMarta Keller\nWarranty Department")
    pdf.output(path)


def _write_datasheet(path: Path) -> None:
    pdf = _new_pdf("AlpenSens TempPro S-400 Series")
    _heading(pdf, "AlpenSens TempPro S-400 Series")
    _paragraph(pdf, "Product overview | Models S-401 - S-405")
    _paragraph(pdf, "The TempPro series monitors equipment temperature on presses, pumps and conveyor drives. "
                    "A sealed stainless steel housing and locking connector suit continuous industrial service.")
    _heading(pdf, "Installation", size=13)
    _paragraph(pdf, "Use a rigid mounting surface and secure the cable near the connector. Verify the measurement "
                    "against a reference probe after installation or service.")
    pdf.add_page()
    _heading(pdf, "Environmental Specifications")
    _paragraph(pdf, "Limits apply to all models in the series when mounted as specified.")
    _paragraph(pdf, "Continuous Operating Temperature: -20.0 °C to +85.0 °C\n"
                    "Short-Term Surge Limit: 95.0 °C (< 5 min)\n"
                    "Max Mechanical Vibration: 5.0 G RMS\n"
                    "Warranty Period: 24 months")
    _paragraph(pdf, "Ingress Protection: IP67 with mating connector installed\n"
                    "Measurement Accuracy: ±0.3 °C under reference conditions")
    pdf.output(path)


def generate(out_dir: Path = HERO_DIR) -> dict[str, Path]:
    """Write the seven sources and their manifest, returning paths keyed by relative filename."""
    root = out_dir.resolve()
    manifest = [
        {"path": source["file"], "department": source["department"], "kind": "timeseries", "dataset_id": dataset_id}
        for dataset_id, source in DATASETS.items()
    ]
    for relative, source in DOCUMENTS.items():
        department = source["department"]
        manifest.append({"path": relative, "department": department, "kind": "document",
                         "doc_id": f"{department.lower()}/{Path(relative).stem.lower()}"})
    paths = {entry["path"]: root / entry["path"] for entry in manifest}
    for path in paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    _write_sensor_logs(root, rng)
    _write_climate(paths[CLIMATE_FILE], rng)
    _write_orders(paths[ORDERS_FILE])
    _write_claim(paths[CLAIM_FILE])
    _write_datasheet(paths[DATASHEET_FILE])
    paths["manifest.json"] = root / "manifest.json"
    _write_json(paths["manifest.json"], manifest)
    return paths


def _write_json(path: Path, data: dict | list[dict]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _signal(name: str, kind: Literal["numeric", "categorical"] = "numeric", *, unit: str | None = None,
            unit_label: str | None = None) -> SignalSpec:
    return SignalSpec(name=name, column=name, kind=kind, unit=unit, unit_label=unit_label,
                      aggregate=None, multiply_by=None)


def hero_plans(out_dir: Path) -> dict[str, ImportPlan]:
    """Describe the known export layouts without a model or data-dependent inference."""
    plans = {}
    for dataset_id, source in DATASETS.items():
        path = out_dir / source["file"]
        department = source["department"]
        sheets = []
        dropped = []
        header_row = 1
        delimiter = ","
        encoding = "utf-8"
        time_column = "timestamp"
        date_format = None
        if department == "Production":
            header_row, delimiter = 2, ";"
            frequency, entity = "quarter_hour", "sensor_id"
            signals = [_signal("temperature_c", unit="degC"), _signal("status", "categorical")]
            dropped = [DroppedColumn(column="line", reason="constant", note="All readings are on Line 3.")]
        elif department == "Facilities":
            frequency, entity = "hourly", "hall"
            signals = [_signal("ambient_temp_c", unit="degC"), _signal("humidity_pct", unit="percent")]
        else:
            sheets, delimiter, encoding = ["PM_Orders"], None, None
            frequency, entity = "irregular", "equipment_id"
            time_column, date_format = "date", "%d.%m.%Y"
            signals = [_signal(name, "categorical") for name in ("order_id", "hall", "work_type", "notes")]
            signals += [_signal("downtime_min", unit="min"), _signal("cost_chf", unit_label="CHF")]
        reasoning = f"Known {department} export layout. Keep each row as recorded and group by {entity}."
        if date_format:
            reasoning += " Read SAP date text as day, month, year."
        plans[dataset_id] = ImportPlan(
            reasoning=reasoning, outcome="import", outcome_reason=None,
            layout=Layout(sheets=sheets, header_row=header_row, first_data_row=header_row + 1, last_data_row=None,
                          delimiter=delimiter, decimal_mark=".", thousands_separator=None, encoding=encoding),
            time=TimeSpec(columns=[time_column], parse="format" if date_format else "iso", format=date_format,
                          timezone=None, frequency=frequency),
            row_filters=[], missing_markers=[], duplicate_rows="keep", entity_columns=[entity],
            aggregate_rows=False, empty_buckets=None, signals=signals, dropped_columns=dropped,
            findings=[], clarifications=[],
            dataset=DatasetCard(dataset_id=dataset_id, name=source["name"], license="NONE", license_url=None,
                                source_url=None, description=f"Sensor Hero Case source: {path.name}."),
        )
    return plans


def load_into_registries(out_dir: Path = HERO_DIR, registry: Path | None = None, docs_root: Path | None = None,
                         replace: bool = True, *, load_documents: bool = True) -> dict[str, list[str]]:
    """Apply the fixed import plans and index the PDFs using the shared DocumentStore."""
    registry = registry if registry is not None else catalog.default_registry()
    if load_documents:
        from analyst_agents.config import docs_dir
        from analyst_agents.documents import DocumentStore

        store = DocumentStore(docs_root if docs_root is not None else docs_dir(registry))

    reports = [dry_run(plan, out_dir / DATASETS[dataset_id]["file"])
               for dataset_id, plan in hero_plans(out_dir).items()]
    for report in reports:
        if not report.ok:
            raise ValueError(report.summary())

    datasets = []
    for report in reports:
        plan = report.plan
        assert plan.dataset is not None
        dataset_id = plan.dataset.dataset_id
        version = write_dataset(to_dataset(report), registry, replace=replace)
        path = catalog.imports_dir(registry) / f"{dataset_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(path, {
            "dataset_id": dataset_id, "version": version.name, "imported_at": EXPORT_TIME.isoformat(),
            "source_file": report.file.name, "intent": "Load the Sensor Hero Case for the analyst benchmark.",
            "privacy": "full", "backend": {"backend": "deterministic", "model": "hero-case plan (no model)"},
            "rounds": 0, "seconds": 0.0, "usage": {}, "reasoning": plan.reasoning,
            "findings": [], "clarifications": [], "dry_run": report.summary(), "plan": plan.model_dump(mode="json"),
            "department": DATASETS[dataset_id]["department"], "source_path": DATASETS[dataset_id]["file"],
        })
        datasets.append(dataset_id)

    documents = []
    if load_documents:
        for relative, source in DOCUMENTS.items():
            record = store.add_file(out_dir / relative, department=source["department"])
            documents.append(record.doc_id)
    return {"datasets": datasets, "documents": documents}


def main(argv: list[str] | None = None) -> int:
    """Generate the case, optionally skipping both registries."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERO_DIR)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--docs", type=Path)
    parser.add_argument("--no-load", action="store_true")
    args = parser.parse_args(argv)
    files = generate(args.out)
    print(f"Wrote {len(files)} files to {args.out.resolve()}")
    if not args.no_load:
        loaded = load_into_registries(args.out, registry=args.registry, docs_root=args.docs)
        print(f"Loaded {len(loaded['datasets'])} datasets and {len(loaded['documents'])} documents")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
