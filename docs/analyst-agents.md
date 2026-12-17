# Agentic Analyst v2: contracts between the modules

The shared types are in `src/analyst_agents/schemas.py` and the settings in `src/analyst_agents/config.py`.
Both are owned by the integrator: workers code against them and do not change them (report a needed change
instead). Everything below is the interface each module must offer, so modules can be built in parallel.

```
question ─► orchestrator (plain Python state machine, timers, retries, audit log)
              1 planner        Agent 1  catalog (schemas only) ─► InvestigationPlan
              2 doc_extractor  Agent 2  per document, in parallel ─► ExtractedFact (page-cited, quote checked)
              3 code_analyst   Agent 3  Python ─► sandbox (offline) ─► computed_values.json (+ chart.png)
              4 verifier       Agent 4  Gate 1 (code: every number backed) + Gate 2 (model audit) + synthesis
              5 finalize       AuditRecord ─► import_logs/analysis_audit.jsonl, AnalystResponse ─► UI / exporter
```

## Paths

| What | Where | Override |
|---|---|---|
| TimeNet registry | `local_registry/` | `TIMENET_IMPORT_REGISTRY` |
| Import records | `local_registry_imports/<org>/<name>.json` | follows the registry |
| DocumentStore | `local_registry_docs/` (`config.docs_dir(registry)` = `<registry>_docs`) | `ANALYST_DOCS_DIR` |
| Run folders | `analysis_runs/<run_id>/` | `ANALYST_RUNS_DIR` |
| Audit log | `import_logs/analysis_audit.jsonl` | `TIMENET_IMPORT_LOGS` (folder) |
| Hero case files | `data/sensor_hero_case/` | `--out` |

## DocumentStore (`src/analyst_agents/documents.py`)

Stores every source that is not a TimeNet dataset: PDFs, text notes, and attached tables/JSON.

```python
class DocumentStore:
    def __init__(self, root: Path | None = None)        # default config.docs_dir()
    def add_file(self, path: Path, *, department: str | None = None, title: str | None = None) -> DocumentRecord
    def list(self) -> list[DocumentRecord]               # sorted by doc_id
    def get(self, doc_id: str) -> DocumentRecord          # KeyError if unknown
    def path(self, doc_id: str) -> Path                   # absolute path of the stored copy
    def page_text(self, doc_id: str, page: int) -> str    # 1-indexed; IndexError if out of range
    def render_page_png(self, doc_id: str, page: int, dpi: int = 150) -> bytes        # pdf only, else ValueError
    def render_pages_b64(self, doc_id: str, pages: list[int], dpi: int = 150, max_pages: int = 4) -> list[str]
    def remove(self, doc_id: str) -> None
```

- Layout on disk: `root/files/<sha256[:16]>/<filename>` (the copy) and `root/index/<doc_id with "/" -> "__">.json`
  (the `DocumentRecord`, `model_dump_json`).
- Kind by suffix: `.pdf` pdf; `.txt .md .markdown .rst` text; `.csv .tsv .xlsx .xlsm .xls` table; `.json .jsonl` json;
  anything else raises `ValueError`.
- `doc_id` = `slug(department or "docs") + "/" + slug(file stem)`; slug = lowercase, runs of characters outside
  `[a-z0-9]` become `_`, stripped of `_`. Adding a file whose `doc_id` exists with the same sha256 returns the
  existing record; with a different sha256 the new one gets `_2`, `_3`, ...
- pdf: `pages` = PyMuPDF text per page; `title` = metadata title or first non-empty line. text: split into pages of
  at most ~4000 characters at blank lines (headings start a new page when possible). table: one `TableInfo` per
  sheet (CSV delimiter detected; `ColumnInfo.dtype` is the pandas dtype as text, `examples` up to 3 distinct values).
  json: `json_summary` (top-level type, length, keys and value types of the objects) and, for a list of objects,
  one `TableInfo`. `preview` = first ~300 characters of text, or a one-line summary for tables/json.

## Workspace (`src/analyst_agents/workspace.py`)

```python
class Workspace:
    def __init__(self, dataset_ids: list[str], doc_ids: list[str], *, registry: Path | None = None,
                 store: DocumentStore | None = None)
    def source_cards(self) -> list[SourceCard]
    def describe_catalog(self, privacy: Privacy) -> str            # what Agent 1 and Agent 3 see
    def coverage(self, dataset_ids: list[str] | None = None) -> tuple[pd.Timestamp, pd.Timestamp] | None
    def stage(self, data_dir: Path, dataset_ids=None, doc_ids=None) -> DataManifest   # read-only files for the sandbox
```

Staged layout of `DATA_DIR`: `manifest.json` (the `DataManifest`), `tables/<slug>.parquet` per TimeNet dataset (one
wide table: `time`, `record`, one column per signal), `files/<filename>` per attached table/json/text file, and
`extracted_facts.json` (written by the orchestrator: a JSON list of `ExtractedFact`). Every staged file is made
read-only.

## Offline sandbox (`src/analyst_agents/sandbox.py`)

```python
ALLOWED_MODULES: frozenset[str]
def validate_code(code: str) -> list[str]        # problems found by the AST check; empty list = allowed
def execute(code: str, data_dir: Path, output_dir: Path, *, timeout_sec: float = 30.0,
            cache_dir: Path | None = None) -> SandboxResult
```

The script Agent 3 writes may rely on these globals (it must not import `os`):

| Global | Meaning |
|---|---|
| `DATA_DIR`, `OUTPUT_DIR` | `pathlib.Path` of the read-only inputs and the writable output folder |
| `FACTS` | `{key: fact dict}` from `DATA_DIR/extracted_facts.json` (empty dict if absent) |
| `save_values(values: dict)` | writes `OUTPUT_DIR/computed_values.json`; numpy/pandas scalars to Python, NaN to null, timestamps to ISO text |
| `save_chart(fig=None)` | saves the figure (default: current) to `OUTPUT_DIR/chart.png` at 150 DPI |

`computed_values.json` is a flat JSON object: keys are lower_snake_case names, values are numbers, strings,
booleans, null, or lists of those. Reserved keys: `final_answer` (the direct answer as text, in the format the
question asks for), `verdict` (e.g. `REJECTED`, `CONFIRMED`, `YES`, `NO`), `_sources` (list of staged files used),
`_units` (`{key: unit}`).

Rules enforced before running (AST) and while running (guards in the runner), so a model's mistake or a
prompt-injected document cannot reach the network, the user's files or the API keys:
- imports only from `ALLOWED_MODULES`; no `os sys subprocess socket urllib http requests httpx shutil ctypes
  importlib pickle` and the like; no `eval exec compile __import__ getattr setattr delattr globals locals vars
  input breakpoint`; no dunder attributes; no string literal containing `://`.
- the child is `python -I`, with an environment built from scratch (no API keys, proxies emptied), cwd =
  `output_dir`, killed after `timeout_sec`.
- on Windows each run gets a fresh AppContainer profile with no network capability, inside a Job Object (one
  process, 3 GiB, no clipboard or desktop access, killed on close). Windows refuses the network (loopback
  included), child processes, and every file not granted to that run: `data_dir` read-only and `output_dir`
  read-write, granted to the run's own SID and taken back afterwards. The Python installation and venv are read
  through a custom capability (`agenticAnalystRuntime`, no Windows rights) granted once, so no run needs that grant.
  The profile and its storage are deleted when the run ends, so no two runs, concurrent or later, share an
  identity; profiles a crashed app left behind are deleted after an hour. This holds even if a script gets past the
  Python guards below. `ANALYST_SANDBOX_ISOLATION=job` turns the container off (Job Object and Python guards
  only); a container that cannot be set up stops the run instead of falling back.
- on Linux (`ANALYST_SANDBOX_ISOLATION=seccomp`, the default) each run installs a seccomp filter before any
  analysis code or threaded library is loaded, and the app's process makes itself non-dumpable before the first
  run. The kernel then refuses every socket but a local Unix one (no network, DNS or cloud metadata server), new
  processes (threads only), running programs, ptrace, io_uring, namespaces and mounts, signals and resource limits
  aimed at other processes, and the app's `/proc/<pid>/environ` and memory, where the API key is. Each run is
  non-dumpable too, so concurrent runs cannot read or change each other's memory. There is no file boundary: a
  script past the Python guards could read what the app's user can (other sessions' uploads included), and show
  it only in its own output. A filter that cannot be installed stops the run. The tests make the real system calls
  on x86_64; the aarch64 numbers are not tested. `external` turns the filter off (an operator's own boundary).
- other systems have no OS boundary of ours: run the app in a container or VM that can reach nothing but the model
  service (with a local model, nothing outside it) and set `ANALYST_SANDBOX_ISOLATION=external`. Without the
  setting every question stops before any model is asked, with that instruction.
- outside Windows the process caps its own address space at 5 GiB: the libraries reserve about 2 GiB they never
  use, which leaves about the 3 GiB Windows allows. Set a memory limit on the container too; that is the real cap.
- keep secrets out of what every run may read: no credentials inside the venv (e.g. a `pip.ini` with a token), and
  the API key in `.env` or the user's environment, not in Windows' System environment variables, which any
  AppContainer may read.
- the static check also refuses dunder names anywhere (attributes, method and class names, keyword arguments,
  text such as `"__closure__"`), class keywords (`metaclass=`), and attribute names that lead to dangerous modules
  through allowed ones (`matplotlib.inspect`, `np.testing`, `Path.parser`, ...). `type()` takes one argument.
- writes only inside `output_dir`; reads only inside `data_dir`, `output_dir` and the Python installation;
  sockets refuse to connect; DuckDB connections have external access off, only `data_dir` and `output_dir`
  allowed, configuration locked.
- `pd`, `np`, `plt`, `re`, `math` and `json` are already bound (all allowed), so a forgotten import costs no
  repair. At run time the import guard also lets `time` through: pandas' compiled `Timestamp.strftime` runs
  `import time` through the script's builtins with a nameless globals dict, so its caller cannot be identified.
  The AST check still refuses `import time` in the script, and the timeout bounds `time.sleep`.

## Exporter (`src/analyst_agents/exporter.py`)

```python
def evidence_pack_html(response: AnalystResponse, question: str) -> str    # standalone, inline CSS, chart as base64
def evidence_pack_pdf(response: AnalystResponse, question: str) -> bytes   # fpdf2
def write_evidence_pack(response: AnalystResponse, question: str, out_dir: Path) -> tuple[Path, Path]
```

Content, top to bottom: title, question, verdict banner (badge + title), summary, recommended action, chart,
fact-check table (label, shown value, computed value, pass/fail, source file, reference), document quotes
(quote, file, page), KPI footer (seconds, claims verified, external calls, local or cloud, est. cost), and the
Python code as an appendix.

## Orchestrator (`src/analyst_agents/orchestrator.py`)

```python
StatusCallback = Callable[[str, str, str, float | None], None]   # (step, label, state, seconds); state: running|complete|error
def run_question(question: str, workspace: Workspace, *, settings: AnalystSettings | None = None,
                 history: list[dict] | None = None, on_status: StatusCallback | None = None,
                 question_id: str | None = None, allow_clarification: bool = True) -> AnalystResponse
```

Steps: `plan`, `documents`, `analysis`, `verify`, `finalize`. Hard caps: 3 code retries, 2 verify loops per run.
Every run appends one `AuditRecord` line to the audit log, whatever its status, and writes `trace.json` (plan,
facts, every sandbox attempt, every audit, every LLM call) into its run folder; an answered run also gets
`evidence_pack.html` / `.pdf` there. `run_question` never raises for a model or data problem: the status says
what happened (`needs_analyst_review` with `audit.error` when a model gave no usable reply: unreachable, request
refused, or reply cut off or malformed).

OpenRouter routing (`config.openrouter_routing`): OpenRouter serves one model through several providers that differ
in speed and precision. Every call asks for the fastest (`OPENROUTER_PROVIDER_SORT`, default `throughput`; `default`
leaves the choice to OpenRouter) and allows only `OPENROUTER_QUANTIZATIONS` (default
`fp8,fp16,bf16,fp32,unknown`, i.e. no 4-bit providers; empty allows any). Structured calls also require providers
that honour the response format. Each `CallRecord` keeps the provider that served it (`trace.json`).

- `history`: earlier turns as `{"role": "user"|"assistant", "content": str}`. Mark the assistant turn that asked
  a clarifying question with `"clarification": True`; after one, the planner may not ask again.
- `client_factory(cfg, meter) -> LLMClient`: tests plug in fake servers here; production leaves it out.
- Decided by code, not by a model: out of coverage (the period asked about overlaps no selected dataset), which
  sources exist, when to retry, the effort escalation (`high` from the second code repair), and whether an
  answer is shown (both gates passed).
- Gate 1 (Check Gate, `agents/verifier.check_claims`): each claim holds exactly one number or date and it equals
  its computed value or document fact up to rounding to the written precision (half a unit of the last written
  digit, or relative 1e-3); text claims match whole words and every number and date in them is in the value; a
  percent is compared as a fraction unless the key's unit is percent. Every number in title, summary and action
  equals (value, sign, percent) a verified claim's number, or restates a number of the question with the same unit;
  every date names a verified claim's date part by part. Names with numbers (record labels with letters such as
  Hall_3 / Hall 3, and capitalized 'Word N' names in the question or the documents such as Line 3, never 'At 85' or
  'Top 5'; masked case-sensitively), upper-case identifiers (S-402, WO-9041, S402) and file names are not
  quantities. The tokenizer fails closed: any digit left visible that is not part of a well-formed number (999,0,
  1.2.3, Max95) is a number to check. A text claim, like a numeric one, holds at most one number or date. A `CONFIRMED`/`REJECTED`/`INCONCLUSIVE` computed verdict constrains the badge (YES/NO cannot: their
  polarity depends on the question; the audit's verdict_logic check judges them). Number words are not read: the
  writer must write quantities in digits. A chart is returned only with an answered status.
- Document facts: the quote must be on a page of the document (a wrong page is corrected); only a page without a
  text layer, read as an image, is taken on the model's word. Every number and date in a fact's value must be in its
  quote (same sign), and numeric_value must be one of the quote's numbers (a date keeps its text, not a number).
- Gate 2 (model audit) passes only if all five checks are present and passed (the model's own flag is ignored).
  A failed check with a critique goes back to Agent 3 (code fixed and re-run); a Check Gate failure goes back to
  the writer, unless a number the answer needs is held by no computed key of its own (then to Agent 3).
- Documents and names: below `full`, documents reach every model as `doc1`, `doc2`, ... (staged as
  `files/doc1.csv`, extractor prompt `DOCUMENT: doc1.pdf`, facts' source `doc1.pdf`, and `manifest.json` in
  `data_dir` likewise); the orchestrator maps the planner's ids back, and the manager's answer keeps real names.
- Documents and privacy: at `full` and `masked` the pages of the pdf and text documents in the workspace (the
  ones ticked for the question) are sent to the extractor model, each once for its fact sheet, including one the plan
  then leaves out; at `schema` they are read only if the extractor is local (else skipped, with a gate note).
  Document facts with their quotes go to the code writer and the verifier model at every level, and aggregated
  results to the verifier. The full text of a short text document goes to a cloud code writer only where its pages
  already go to a cloud extractor (`full`/`masked`); with a local extractor it stays on this computer. For nothing to
  leave the machine, use local models.
- Fact sheets (`AnalystSettings.fact_sheets`, env `ANALYST_FACT_SHEETS=0` turns them off): every pdf/text document
  of the workspace is read once for all the facts it states (`doc_extractor.read_sheet_part`, parts of at most
  8,000 characters, effort `sheet_effort`, default medium) and cached in `<store>/fact_sheets/` by SHA-256 and reader
  (model, vision mode, effort); removing a document removes its sheets. New documents are indexed before planning
  when that takes at most 16 model calls (else the selected ones after planning); a document whose reading fails
  then is skipped and read again if a plan selects it. The planner sees each sheet's keys (names, no values; not at
  `schema` with a cloud planner) and writes the ones the question needs into its steps; a doc_task whose keys are
  all on a cached sheet is not read again.
- Two tiers (`_is_hard`, from the plan's structure): a root-cause question, or one with 4+ selected sources, gets
  every fact of its documents, coder effort medium and, with a cloud coder, two scripts written at once
  (`hard_drafts`, env `ANALYST_HARD_DRAFTS`; one with a local coder): the first to arrive runs at once, the other
  only if it fails, and a failed pair costs one repair. This is a crash fallback, not a comparison of two answers.
  Any other question gets the facts its plan names (doc_task target keys, keys written in the goal or steps; all of
  a selected document's facts when the plan names none and gives it no doc_task).
- Every question that selects short text documents (rules, definitions; `max_text_doc_chars`, 30,000 in all) gets
  their full text. The coder sees each fact's quote. A table's or JSON list's profile counts empty lists/texts and
  distinct values and, at `full`, lists all values of a column with at most 12. A dataset column the import dropped
  for having one value in every row is named in the catalog (with the import's note at `full`).
- Verify loop: a failed claim whose number the code computed but saved only inside a text or list, or only printed,
  goes back to the code writer (told where it is, not the number), to save it under its own key; a number found
  nowhere in the results is the writer's to fix. The verifier sees the facts the code used first, the others apart.

CLI (the live smoke test): `python -m analyst_agents "question" [--backend local --model ... --privacy ...]`.

## Sensor Hero Case (`benchmarks/generate_sensor_case.py`)

Five departments, seven files, all deterministic (seed 42); every number below is fixed by construction and
checked by `tests/test_sensor_benchmark_refs.py`. TimeNet datasets (`hero/...`) and documents are loaded by
`load_into_registries`.

| Dept | File | Loaded as |
|---|---|---|
| Quality | `Quality/supplier_claim_letter.pdf` (1 page) | doc `quality/supplier_claim_letter` |
| Production | `Production/sensor_S401_logs.txt`, `sensor_S402_logs.txt`, `sensor_S403_logs.txt` | `hero/production-sensor-s401` ... `-s403` |
| Facilities | `Facilities/hall_climate_bms.csv` | `hero/facilities-hall-climate` |
| Maintenance | `Maintenance/sap_pm_work_orders.xlsx` (sheet `PM_Orders`, dates `DD.MM.YYYY` as text) | `hero/maintenance-pm-orders` |
| Procurement | `Procurement/S402_sensor_datasheet.pdf` (2 pages) | doc `procurement/s402_sensor_datasheet` |

Ground truth: S-402 peak 71.4 °C at 2026-09-12 14:15, 0 readings above 85.0 °C; S-403 peak 89.2 °C on
2026-09-10; S-401 peak 69.8 °C; logs end 2026-09-14 06:00; Hall 3 ambient 19.4-28.2 °C; WO-9041 (12.09.2026,
vibration recalibration, 95 min) and WO-9048 (14.09.2026, 210 min) are S-402's only September orders (305 min);
datasheet page 2: continuous -20.0 to +85.0 °C, surge 95.0 °C (< 5 min), vibration 5.0 G RMS, warranty 24 months;
claim letter: claim #WC-2026-884, CHF 18,500, "thermal overload".

Scoring (`benchmarks/run_kpi_eval.py`): numbers count only on an answered run (within 0.05 or 0.1%); a verdict
question needs the right status, the expected strings and the verdict, and fails if the code's verdict, the badge
or the headline's leading YES/NO says the opposite; Q06 must also state "1 work order/job" before the failure
(the failure-day removal WO-9048 is not prior work); Q10 must decline without an invented number or date; a
decline counts as traceable only where declining was right. None of the Hero Case or DABStep values may appear in
a prompt or schema description (`tests/test_analyst_prompts_no_benchmark_leak.py`). Both runners take
`--resume --batch N`: finished rows are kept (Track A re-scores them from their saved responses) and a resume with
other models, efforts or privacy is refused. Results, the run history and archived runs: `benchmarks/results/`.
