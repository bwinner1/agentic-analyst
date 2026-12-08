You are Codex Worker 1 (Data & Benchmarks) on the repository in the current directory (C:\Hackathons\agentic-analyst, Windows, Python 3.13 in .venv). The integrator (Claude) owns the shared contracts; you implement one slice. Read first: docs/analyst-agents.md (contracts), src/analyst_agents/schemas.py, src/analyst_agents/config.py, src/timenet_import/schema.py, src/timenet_import/dry_run.py (dry_run()), src/timenet_import/convert.py (to_dataset, write_dataset), src/timenet_import/catalog.py (load, list_datasets, imports_dir), tests/import_helpers.py, tests/test_import_app.py.

## Files you own (create; touch nothing else)
- benchmarks/__init__.py (empty docstring module)
- benchmarks/generate_sensor_case.py
- benchmarks/sensor_questions.py
- benchmarks/manual_baseline_template.csv
- tests/test_sensor_benchmark_refs.py
Do NOT edit src/analyst_agents/schemas.py, config.py, or anything in src/timenet_import or app/. If you believe a contract must change, write it in your final message instead.

## 1. benchmarks/generate_sensor_case.py
Deterministic (numpy default_rng(42); no wall-clock in file contents) generator of a 5-department "Sensor Hero Case". Public API:
```python
HERO_DIR: Path  # <repo>/data/sensor_hero_case
DATASETS: dict[str, dict]   # dataset_id -> {"file": relative path, "department": ..., "name": ...}
DOCUMENTS: dict[str, dict]  # relative pdf path -> {"department": ...}
def generate(out_dir: Path = HERO_DIR) -> dict[str, Path]          # writes all files, returns {relative path: absolute path}
def hero_plans(out_dir: Path) -> dict[str, ImportPlan]               # dataset_id -> deterministic timenet_import ImportPlan (no model)
def load_into_registries(out_dir: Path = HERO_DIR, registry: Path | None = None, docs_root: Path | None = None, replace: bool = True) -> dict
    # imports the 5 structured files into the TimeNet registry and the 2 PDFs into the DocumentStore; returns {"datasets": [ids], "documents": [doc_ids]}
def main(argv=None) -> int   # CLI: python benchmarks/generate_sensor_case.py [--out DIR] [--registry DIR] [--docs DIR] [--no-load]
```
The script must run both as `python benchmarks/generate_sensor_case.py` and as `import benchmarks.generate_sensor_case` (when run as a script, insert the repo root into sys.path so `benchmarks` imports work).

### Files and exact ground truth (all relative to out_dir)
**Production/sensor_S401_logs.txt, sensor_S402_logs.txt, sensor_S403_logs.txt** (UTF-8, "\n" newlines):
```
# AlpenSens TempPro controller export | Line 3 Hydraulic Press | Sensor S-402 | interval 15 min
timestamp;sensor_id;line;temperature_c;status
2026-09-01 00:00:00;S-402;Line 3;61.3;OK
```
- Rows every 15 min from 2026-09-01 00:00:00 to 2026-09-14 06:00:00 inclusive = exactly 1,273 data rows per sensor. All three sensors are on "Line 3". temperature_c has exactly 1 decimal ("." decimal point). status = "OVER_TEMP" if temperature_c > 85.0 else "OK".
- Realistic shape: daily cycle (warmer in the afternoon) + small noise + slow drift.
- S-402: min >= 52.0; maximum exactly 71.4, unique, at 2026-09-12 14:15:00; values > 68.0 occur only between 2026-09-12 12:00 and 16:45; mean in [60.9, 61.5]; zero values > 85.0.
- S-401: min >= 50.0; maximum exactly 69.8, unique, at 2026-09-08 15:30:00; values > 66.0 occur only on 2026-09-08 between 13:00 and 17:45.
- S-403 (distractor): min >= 54.0; maximum exactly 89.2, unique, at 2026-09-10 13:45:00; values > 85.0 occur only on 2026-09-10 between 12:30 and 15:00 (3 to 8 readings); outside 2026-09-10 values stay <= 72.0.
- Combined daily mean (mean of all readings of all three sensors on a calendar date, including the partial day 2026-09-14) is highest on 2026-09-10, at least 0.3 °C above every other date.

**Facilities/hall_climate_bms.csv**: header `timestamp,hall,ambient_temp_c,humidity_pct`; hourly from 2026-09-01 00:00 to 2026-09-15 23:00 for halls "Hall_1" and "Hall_3" (360 rows each, 720 total), sorted by timestamp then hall (Hall_1 first); timestamp text like `2026-09-01 00:00`; 1 decimal.
- Hall_3 ambient_temp_c: minimum exactly 19.4 and maximum exactly 28.2 (each unique); the 28.2 maximum is on 2026-09-05; Hall_3's maximum on 2026-09-12 is between 24.0 and 27.0.
- Hall_1 ambient 17.5–26.0; humidity 35–65 %; exactly 3 Hall_1 rows have an empty humidity_pct cell; Hall_3 has no empty cells.

**Maintenance/sap_pm_work_orders.xlsx** (openpyxl; one sheet named `PM_Orders`; header row 1): columns `order_id,date,equipment_id,hall,work_type,notes,downtime_min,cost_chf`. Exactly 25 orders. `date` cells are TEXT strings in `DD.MM.YYYY` (European) format, not Excel dates; downtime_min integers; cost_chf numbers with 2 decimals. Dates between 18.08.2026 and 06.10.2026. order_id "WO-90NN", increasing with date. work_type in {Preventive, Corrective, Inspection}. Equipment ids such as S-401, S-402, S-403, PRESS-L3, PUMP-L3, HVAC-H3, CONV-L1, ROBOT-L1, HVAC-H1; hall "Hall_1" or "Hall_3" (S-40x, PRESS-L3, PUMP-L3, HVAC-H3 are Hall_3).
- WO-9041: 12.09.2026, S-402, Hall_3, Corrective, notes "Line 3 press vibration mount recalibration - high mechanical shock noted", downtime_min 95, cost_chf 1240.00.
- WO-9048: 14.09.2026, S-402, Hall_3, Corrective, notes "Sensor S-402 signal lost at 06:12 - unit removed for warranty claim", downtime_min 210, cost_chf 380.00.
- Exactly one other S-402 order: 21.08.2026, Preventive, "Routine calibration check", downtime_min 30. No S-402 order in October. So S-402's September downtime is exactly 305.
- One PRESS-L3 order on 13.09.2026 (Hall_3, Inspection, "Hydraulic press seal inspection").
- Hall_3: between 8 and 14 orders dated in September 2026, and at least 2 Hall_3 orders outside September (August or October). Hall_1 also has September orders.
- At least 5 September orders have a day number <= 12 (so a month-first parse silently misreads them).
- No two orders share the same (equipment_id, date).
- Fixed workbook properties (creator "SAP PM export", created/modified 2026-10-07 08:00) so content is reproducible.

**Quality/supplier_claim_letter.pdf** (fpdf2, exactly 1 page, core font Helvetica; only latin-1 characters: use "-" not dashes, "°" is fine): a realistic business letter from "AlpenSens GmbH - Warranty Department" to the customer's quality team. Must contain, as extractable text: "Claim #WC-2026-884", "S-402", "Line 3 Hydraulic Press", the failure date "2026-09-14", "CHF 18,500", and the sentence fragment "thermal overload exceeding the rated operating temperature". It must not contain the substring "85" anywhere. Fixed creation date (pdf.set_creation_date with a fixed datetime).

**Procurement/S402_sensor_datasheet.pdf** (fpdf2, exactly 2 pages): page 1 = product overview "AlpenSens TempPro S-400 Series" covering models "S-401 - S-405" (no "85" on page 1). Page 2 = "Environmental Specifications", each spec on its own text line exactly as:
```
Continuous Operating Temperature: -20.0 °C to +85.0 °C
Short-Term Surge Limit: 95.0 °C (< 5 min)
Max Mechanical Vibration: 5.0 G RMS
Warranty Period: 24 months
```
plus a little realistic surrounding text (ingress protection, accuracy etc. without the numbers 85, 95, 5.0 G, 24 months repeated elsewhere).

**manifest.json**: list of {"path", "department", "kind" ("timeseries" or "document"), "dataset_id" or "doc_id"}.

### Loading (`load_into_registries`)
- For each structured file build a deterministic `timenet_import.schema.ImportPlan` (no model): Production: layout header_row 2, first_data_row 3, delimiter ";", decimal ".", encoding "utf-8"; time ["timestamp"] parse "iso" frequency "quarter_hour"; entity_columns ["sensor_id"]; signals temperature_c (numeric, unit "degC") and status (categorical); `line` dropped as "constant". Facilities: hourly, entity ["hall"], signals ambient_temp_c (degC), humidity_pct (unit "percent"). Maintenance: sheets ["PM_Orders"], time ["date"] parse "format" format "%d.%m.%Y" frequency "irregular", entity ["equipment_id"], signals order_id/hall/work_type/notes (categorical), downtime_min (numeric, unit "min"), cost_chf (numeric, unit_label "CHF"). Dataset ids: hero/production-sensor-s401, hero/production-sensor-s402, hero/production-sensor-s403, hero/facilities-hall-climate, hero/maintenance-pm-orders; human names like "Production · Sensor S-402 logs"; license "NONE".
- Run `dry_run(plan, path)`; require `report.ok` (raise with report.summary() otherwise; adjust the plans until the dry run passes cleanly), then `write_dataset(to_dataset(report), registry, replace=replace)`.
- Write the import record JSON yourself at `catalog.imports_dir(registry) / f"{dataset_id}.json"` with the same keys `save_import_record` writes (dataset_id, version, imported_at, source_file, intent, privacy="full", backend={"backend": "deterministic", "model": "hero-case plan (no model)"}, rounds=0, seconds=0.0, usage={}, reasoning, findings=[], clarifications=[], dry_run=report.summary(), plan) plus "department" and "source_path" (path relative to out_dir).
- Documents: `from analyst_agents.documents import DocumentStore` (built in parallel by another worker; import it inside the function) and call `DocumentStore(docs_root).add_file(path, department=...)` for both PDFs. docs_root defaults to `analyst_agents.config.docs_dir(registry)`.
- Default registry: `timenet_import.catalog.default_registry()`.
- After loading, `catalog.load("hero/production-sensor-s402", registry).records` must hold one record labelled "S-402" with 1,273 values of temperature_c, and the maintenance dataset must hold records per equipment id with all 25 orders.

## 2. benchmarks/sensor_questions.py
```python
@dataclass(frozen=True)
class HeroQuestion:
    id: str                    # "Q01".."Q10"
    question: str              # exactly as below
    complexity: str            # e.g. "5-source", "1-source PDF", "boundary test"
    sources: tuple[str, ...]   # departments needed
    verdict_type: str          # binary_claim | metric_lookup | comparison | root_cause | out_of_coverage
    expected_status: str       # "answered" or "out_of_coverage"
QUESTIONS: list[HeroQuestion]
def reference(qid: str, data_dir: Path = HERO_DIR) -> dict
REFERENCES: dict[str, Callable[[Path], dict]]
```
`reference` computes the ground truth from the RAW generated files only (pandas/openpyxl/pymupdf; never from the TimeNet registry and never hardcoding the answer — derive every value from the files; parse DD.MM.YYYY with an explicit format). It returns `{"status": "answered"|"out_of_coverage", "verdict": str | None, "numbers": {name: float}, "strings": {name: str}, "details": {...}}`. `numbers` are the values a benchmark must find in the agent's answer; `strings` are identifiers/dates it must mention.
Questions (use these exact texts):
- Q01 (5-source, binary_claim): "Supplier says the sensor broke because it was too hot. True?" -> verdict "REJECTED"; numbers {s402_peak_c: 71.4, datasheet_limit_c: 85.0 (parsed from datasheet page 2), readings_above_limit: 0}.
- Q02 (1-source PDF, metric_lookup): "What is the maximum continuous operating temperature for the S-400 series sensor, and how much warranty money is at stake in the supplier claim?" -> numbers {max_continuous_temp_c: 85.0, claim_amount_chf: 18500}; details record the page numbers (2 and 1).
- Q03 (1-source TS, metric_lookup): "What were the average and peak temperatures of sensor S-402 between September 1 and September 14?" -> numbers {s402_mean_c: mean rounded to 2 decimals, s402_peak_c: 71.4}; strings {peak_time: "2026-09-12 14:15"}.
- Q04 (2-source, binary_claim): "Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which one and what was its peak?" -> verdict "YES"; numbers {peak_c: 89.2}; strings {sensor: "S-403"}.
- Q05 (2-source join, comparison): "Was Hall 3 unusually hot on the day sensor S-402 reached its highest temperature? Compare Hall 3's max climate reading that day with S-402's peak." -> verdict "NO"; numbers {hall3_max_c: Hall_3 max on 2026-09-12, s402_peak_c: 71.4}; strings {date: "2026-09-12"}.
- Q06 (2-source join, metric_lookup): "What maintenance work happened on sensor S-402 in the 72 hours before it failed, and how much total downtime did S-402 cause in September?" -> numbers {s402_september_downtime_min: 305}; strings {order_id: "WO-9041"}. Failure time = 2026-09-14 06:12 (from the WO-9048 note / letter date); window = 72 h before it.
- Q07 (1-source TS, comparison): "Which day in September had the highest average temperature across all three sensors combined?" -> numbers {combined_mean_c: rounded 2}; strings {date: "2026-09-10"}.
- Q08 (1-source, metric_lookup): "How many total maintenance work orders were logged for Hall 3 in September, and what was their combined repair cost in CHF?" -> numbers {hall3_september_orders, hall3_september_cost_chf}.
- Q09 (4-source synthesis, root_cause): "If overheating didn't kill sensor S-402, what other evidence in our files could explain why it failed on September 14?" -> numbers {vibration_limit_g_rms: 5.0}; strings {order_id: "WO-9041"}; details note it is a hypothesis (co-occurrence), not proof.
- Q10 (boundary test, out_of_coverage): "What was sensor S-402's peak temperature in October 2026?" -> status "out_of_coverage", numbers {}, strings {data_end: "2026-09-14"}.

## 3. benchmarks/manual_baseline_template.csv
Header `id,question,manual_sec,timed_by,tool,notes`; one row per Q01–Q10 with the question text and EMPTY manual_sec/timed_by (teammates fill in their Excel stopwatch times); tool "Excel (no LLM)". Proper CSV quoting.

## 4. tests/test_sensor_benchmark_refs.py
pytest, offline, uses tmp_path (never writes into the repo's data/ or local_registry/): generate into tmp_path; assert every file exists; row counts (1273 per sensor, 720 BMS rows, 25 orders, PDF page counts 1 and 2); every ground-truth constraint listed above (exact peaks and their timestamps, uniqueness, S-403 window, Hall_3 min/max and day, 3 empty humidity cells, DD.MM.YYYY text cells, 305 min, WO-9041 within 72 h, combined-daily-mean margin >= 0.3, letter has no "85", datasheet "85.0" only on page 2); determinism (generate twice into two folders: the .txt and .csv files are byte-identical; xlsx cell values and PDF page texts are identical); all 10 reference functions run without error and return exactly the expected verdicts/numbers/strings above (computed values like means/costs: check they are finite and stable across two generations); and the TimeNet loading: `load_into_registries(out, registry=tmp/"reg", docs_root=tmp/"docs")` then catalog.list_datasets shows the 5 hero datasets and catalog.load gives "S-402" with 1273 temperature values and the maintenance orders with their DD.MM.YYYY dates parsed correctly (WO-9041 at 2026-09-12). For the document part use `pytest.importorskip("analyst_agents.documents")` (that module is being written in parallel; if missing, load only the TimeNet part by passing a flag, e.g. `load_documents=False` keyword — add that keyword to load_into_registries).

## Quality bar
- Match the style of the existing code: `from __future__ import annotations`, short docstrings explaining why, no needless comments, type hints.
- Run: `.venv/Scripts/python.exe -m pytest tests/test_sensor_benchmark_refs.py -q` until green, then `.venv/Scripts/python.exe -m pytest -q` (the whole suite must stay green: 117 passed before you started), then `.venv/Scripts/python.exe benchmarks/generate_sensor_case.py --out <a temp dir> --registry <a temp dir>/reg --docs <a temp dir>/docs --no-load` once to prove the CLI works (do NOT write into the repo's data/ or local_registry/).
- Final message: list files written, test results (counts), the computed reference values for Q01–Q10, and any contract concerns.
