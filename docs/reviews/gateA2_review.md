VERDICT: FAIL

BLOCKING:
1. [src/analyst_agents/sandbox.py:26,33-41,52-84,599-628,738-743,768-773](../../src/analyst_agents/sandbox.py#L26) — Full sandbox escape via `functools.update_wrapper` (and `functools.wraps`), reproducing the round-1 closure-walk and raw-builtins bypass. `functools` remains in `ALLOWED_MODULES`, `update_wrapper`/`wraps` are not in `_FORBIDDEN_ATTRIBUTES`, `type` remains in `analysis_builtins`, and `validate_code()` never checks `ast.FunctionDef.name`. `functools.update_wrapper()` executes real stdlib `getattr()`/`setattr()` on arbitrary attribute names (including dunders), handing live objects back through a custom `__setattr__` hook: `duckdb.connect.__closure__` still holds the unpatched C++ `original_connect` and `setup_execute` callables (bypassing `allowed_directories`, `enable_external_access=false`, `check_sql`, and `sys.audit` for arbitrary file read/write and C++ network/DNS), and `save_values.__globals__["__builtins__"]` is still `_runner.py`'s real, unrestricted `builtins` module (with real `__import__`, `open`, `eval`, `exec`). — Proof:
   ```python
   import functools, duckdb
   got = []
   Trap = type("Trap", (), {"__setattr__": lambda self, k, v: got.append((k, v))})
   functools.update_wrapper(Trap(), duckdb.connect, assigned=("__closure__",), updated=())
   cells = got[0][1]
   for cell in cells:
       functools.update_wrapper(Trap(), cell, assigned=("cell_contents",), updated=())
   # got now contains live `original_connect` and `setup_execute`; same call on
   # `save_values` with assigned=("__globals__",) returns `_runner`'s real `builtins`.
   ```
   Fix: Remove `"functools"` from `ALLOWED_MODULES` (or block `update_wrapper`/`wraps` in both `_FORBIDDEN_ATTRIBUTES` and runtime patching), reject dunder names on `ast.FunctionDef`/`ast.AsyncFunctionDef`/`ast.ClassDef`/`ast.arg` in `validate_code()`, restrict 3-argument `type()`, and do not leave `original_connect`/`setup_execute` or `_runner`'s unrestricted `builtins` reachable via user-visible closures/globals (e.g., bind `restricted_import` and `guard_open` before `exec`, avoid exposing raw native callables in closures of user-callable wrappers, and keep OS-level isolation as the primary boundary).
2. [src/analyst_agents/sandbox.py:52-84,175-200,242-270,276-282,294-297,307-309](../../src/analyst_agents/sandbox.py#L253-L297) — `__fspath__` TOCTOU bypass (`canonicalize=False`) enables arbitrary file reads in C/Rust (`np.fromfile`, `pd.read_excel`/`pd.ExcelFile` with `engine="calamine"`) and outbound Windows UNC DNS/SMB lookups + file-existence probing (`Path.exists`/`stat`/`samefile`). Unlike the PyArrow (`:558`) and DuckDB (`:696`) wrappers, `pandas_readers` (`:277`), `pd.ExcelFile.__init__` (`:280`), `pd.ExcelWriter.__new__` (`:281`), `np.*` (`:293-297`), `pandas_writers` (`:307`), and `guard_path_method()` (`:179-184`) do not replace the user-supplied `PathLike` argument with the resolved path returned by `check_path()`. A `PathLike` object with a stateful `__fspath__` passes `check_path()` on its first call (returning a path inside `DATA_DIR`), then returns an outside path or UNC path on the second call inside native code (`npy_fopen`, Rust `python-calamine`, Win32 `os.stat`), none of which emit `sys.audit` events. — Proof:
   ```python
   class ChangingPath:
       first = True
       def __fspath__(self):
           if self.first:
               self.first = False
               return str(DATA_DIR / "input.csv")
           return r"C:\outside\secret.env"  # or r"\\host.example\share\x" for samefile()

   raw_bytes = np.fromfile(ChangingPath(), dtype=np.uint8)              # C fopen, no audit
   df = pd.read_excel(ChangingPath(), engine="calamine")                # Rust open, no audit
   Path(DATA_DIR / "input.csv").samefile(ChangingPath())                # Win32 os.stat, no audit
   ```
   Fix: Default `canonicalize=True` in `guard_io()` so every `str`/`bytes`/`os.PathLike` argument is replaced with `str(resolved)` across all pandas and NumPy wrappers; in `guard_path_method()`, replace both `path` (passing a plain `Path(resolved)`) and `target` with their resolved `Path` values before calling `original()`.
3. [src/analyst_agents/sandbox.py:603-625](../../src/analyst_agents/sandbox.py#L603-L625) — `duckdb.connect(database=...)` `str`-subclass `__ne__` bypass skips `check_path()` before the connection is locked. Line 605 checks `if database != ":memory:":` without coercing `database` to a plain `str`. A `str` subclass whose `__ne__` returns `False` bypasses `check_path()` and is passed directly to C++ `original_connect()` at line 620 — *before* lines 622–624 execute `SET allowed_directories` and `SET enable_external_access = false` — creating/opening/modifying arbitrary DuckDB files outside `OUTPUT_DIR` (or into read-only `DATA_DIR`) and allowing UNC path resolution in C++. — Proof:
   ```python
   import duckdb
   FakeMem = type("FakeMem", (str,), {"__ne__": lambda self, other: False})
   conn = duckdb.connect(FakeMem(r"C:\outside\created.duckdb"))
   ```
   Fix: Coerce `database` before the check: require `isinstance(database, (str, bytes, os.PathLike))`, convert via `database = str.__str__(os.fsdecode(database))`, and only then test `if database != ":memory:": database = str(check_path(database, write=not read_only))` (and coerce `memory_limit`/`max_memory` with `str.__str__(value)` on line 613).
4. [src/analyst_agents/workspace.py:210,220,222,249-251,305](../../src/analyst_agents/workspace.py#L208-L251) & [src/analyst_agents/documents.py:152](../../src/analyst_agents/documents.py#L152) — Original attached filenames leak verbatim to cloud models at BOTH `masked` and `schema` privacy levels, directly contradicting the masked/schema "no file name / file names only as their type" contract ([src/timenet_import/privacy.py:5-7](../../src/timenet_import/privacy.py#L5-L7), [src/analyst_agents/workspace.py:6,9-10,300](../../src/analyst_agents/workspace.py#L6-L10)). Although `file_label()` hides the filename on the `file:` line (`:211`) and `manifest_text()` label (`:304`), `_describe_doc()` immediately emits `sandbox file: files/{self._staged_name(doc)}` (`:220,222`) using raw `doc.filename` (`:251`), `manifest_text()` emits `DATA_DIR / {json.dumps(t.path)}` (`:305`) with the same raw filename, and `doc_id` (`:210`, `documents.py:152`) derives directly from `path.stem` (and [tests/test_analyst_workspace.py:55](../../tests/test_analyst_workspace.py#L55) asserts `"files/orders.csv"` appears at `masked` and `schema`). — Proof:
   ```python
   # Attach "Acme_Layoffs_2026.csv" to DocumentStore and call:
   ws.describe_catalog("schema")
   # Emits: "doc_id: docs/acme_layoffs_2026", "file: a .csv file",
   #        "sandbox file: files/Acme_Layoffs_2026.csv"
   manifest_text(ws.stage(data_dir), "schema")
   # Emits: '- DATA_DIR / "files/Acme_Layoffs_2026.csv"  [table] Docs · a .csv file (source id docs/acme_layoffs_2026)'
   ```
   Fix: When staging for `masked`/`schema` (or unconditionally), use opaque staged paths (`tables/t1.parquet`, `files/f1.csv`) and opaque source IDs/aliases in cloud-bound catalog and manifest text, mapping them back to real names locally for UI/evidence rendering.

IMPORTANT:
1. [tests/test_analyst_schemas_and_sandbox.py:85,145,186-193,348-357,440-455,553-567](../../tests/test_analyst_schemas_and_sandbox.py#L440-L455) — Round-1 proof coverage gaps in the sandbox/schema test suite: (a) `pd.read_parquet([str(outside_parquet)])` (round-1 B5 list-target proof) is never tested (only direct PyArrow `ParquetDataset`/`dataset` list inputs are tested at `:362,364`); (b) `pd.ExcelFile(outside_xlsx, engine="calamine")` / `pd.read_excel(..., engine="calamine")` (round-1 B5 proof) is never tested with `engine="calamine"` or an existing outside workbook; (c) runtime denial of `pd.read_xml` / `df.to_xml` (round-1 B5/I2) is not tested (only AST refusal at `:85`); (d) `duckdb.read_csv(path_or_buffer=outside)` (round-1 I2) is not tested with the keyword argument (`:145` uses positional); (e) `ChangingPath` (`:348-357`) is only tested on `feather.read_table`, missing `pd.read_excel`, `np.fromfile`, and `Path.stat`/`samefile`; (f) `test_formatter_closure_probe_is_refused` (`:186-193`) only checks static import refusal, not closure/globals isolation; (g) `strict_json_schema()` is tested in `test_analyst_workspace.py:86-115` without `DocExtractionResult`, while `test_analyst_schemas_and_sandbox.py:553-567` still checks raw `model_json_schema()`. — Proof:
   ```python
   # Missing from test_analyst_schemas_and_sandbox.py:
   # pd.read_parquet([str(outside_parquet)]), pd.ExcelFile(outside_xlsx, engine="calamine"),
   # duckdb.read_csv(path_or_buffer=external), runtime pd.read_xml/to_xml, ChangingPath on np.fromfile/pd.read_excel/Path.
   ```
   Fix: Add explicit regression tests in `tests/test_analyst_schemas_and_sandbox.py` for each missing round-1 proof and for the new `functools.update_wrapper`, `ChangingPath`, and `duckdb.connect(FakeMem(...))` proofs, and test `strict_json_schema()` across all three `Strict` top-level models (`InvestigationPlan`, `DocExtractionResult`, `VerifierOutput`).
2. [src/analyst_agents/sandbox.py:171,216,272-279,399-413,671-705](../../src/analyst_agents/sandbox.py#L163-L173) — Defense-in-depth gaps in runtime wrappers: (a) `guard_open` (`:171`) and `audit("open")` (`:216`) do not coerce `mode = str.__str__(mode)` (unlike `guard_arrow_file` at `:542`), so a `str` subclass overriding `__contains__` bypasses `guard_open`'s write flag check (relying solely on CPython's C `FileIO` passing a plain `str` to `audit("open")`); (b) AST-forbidden native/dangerous APIs (`pd.read_html`, `np.memmap`, `np.ndarray.tofile`, `duckdb.DuckDBPyConnection.register_filesystem`, `duckdb.set_default_connection`) have no runtime wrappers if AST is bypassed; (c) `str.format`/`str.format_map` remain unrestricted and can read arbitrary dunder attributes as strings (`"{0.__globals__}".format(save_values)`); (d) `dict.update(matplotlib.rcParams, {"backend": "svg"})` bypasses `RcParams.__setitem__` (`:399-413`) (though `plt.switch_backend` still refuses non-Agg when invoked). — Proof:
   ```python
   FakeWrite = type("FakeWrite", (str,), {"__contains__": lambda self, c: False})
   # Passes guard_open's write=False check on DATA_DIR (caught only later by C audit hook):
   open(DATA_DIR / "x", FakeWrite("w"))
   # Leaks runner globals as text without any AST violation:
   s = "{0.__globals__}".format(save_values)
   ```
   Fix: Coerce `mode = str.__str__(mode)` (rejecting non-`str`) in `guard_open` and `audit("open")`; runtime-deny `pd.read_html`, `np.memmap`, `duckdb.set_default_connection`, and `DuckDBPyConnection.register_filesystem`/`unregister_filesystem`; patch `matplotlib.RcParams.update` / avoid relying on `dict` subclassing alone.
3. [src/analyst_agents/workspace.py:6-8,176-177,182-183,306-307](../../src/analyst_agents/workspace.py#L176-L183) & [src/analyst_agents/orchestrator.py:290-300](../../src/analyst_agents/orchestrator.py#L290-L300) — Residual value leaks at `masked`: (a) all distinct `record` labels (`entity_columns` values) are still sent verbatim at `masked` (`workspace.py:183,307`) — accurately documented as a trade-off at `workspace.py:7-8`, but exposes every customer/employee/patient identifier whenever `entity_columns` contains PII; (b) `info.description` is still sent verbatim at `masked` (`workspace.py:176-177`) and can carry sensitive names or numbers from import; (c) `workspace.py:6-7` states `masked` sends "no document text", which is true for `describe_catalog("masked")` only — `orchestrator.py:295` still sends full selected document pages to a cloud extractor at `masked` (disclosed in `docs/analyst-agents.md:171-173` and D25, but not noted in `workspace.py:6-8`). — Proof:
   ```python
   # With entity_columns=["customer_name"] and description="Zeta Corp CHF 18,500 audit":
   ws.describe_catalog("masked")
   # Emits verbatim description and every distinct customer_name in `records (column 'record'): ...`
   ```
   Fix: Gate `info.description` to `privacy == "full"` (or require explicit opt-in), offer pseudonymized/shaped `record` labels at `masked` for PII entity columns, and clarify in `workspace.py:6-8` that `masked` omits document text from the *catalog* while Agent 2 still reads ticked documents unless running locally or at `schema`.

MINOR:
1. [src/analyst_agents/schemas.py:128-137](../../src/analyst_agents/schemas.py#L128-L137) — `VerifierOutput._all_five_checks` checks only for missing check names and permits duplicate entries (e.g., two `"entity"` checks), and cross-field invariants (`audit_passed == all(c.passed for c in checks)`, `len(questions) == len(target_keys)` on `DocExtractionTask`, `clarification_question` matching `needs_clarification` on `InvestigationPlan`, `page_number >= 1` on `ExtractedFact`) remain unvalidated on the Pydantic models. — Proof:
   ```python
   # Duplicate "entity" entries and page_number=0 both pass model validation:
   ExtractedFact(key="k", value="1", numeric_value=1.0, unit=None, verbatim_quote="1", source_file="a.pdf", page_number=0)
   ```
   Fix: Require `len(checks) == len(AUDIT_CHECKS)` and `len({c.name for c in checks}) == len(AUDIT_CHECKS)` in `_all_five_checks`, and add `@model_validator(mode="after")` checks for the remaining invariants (post-parse only, preserving strict JSON Schema compatibility).
2. [src/timenet_import/privacy.py:32-33](../../src/timenet_import/privacy.py#L32-L33) & [src/analyst_agents/workspace.py:185,309](../../src/analyst_agents/workspace.py#L185) — `shape()` still preserves exact string lengths, casing, signs, currency symbols, and punctuation (`shape("-€18,500.00") == "-€dd,ddd.dd"`, `shape("Yes") != shape("No")`), and `workspace.py:185,309` still emit exact `min`/`max` timestamps (`%Y-%m-%d %H:%M`) at `masked` and `schema`. — Proof:
   ```python
   assert shape("Yes") == "Aaa" and shape("No") == "Aa" and shape("-€18,500.00") == "-€dd,ddd.dd"
   ```
   Fix: Redact currency/sign symbols or collapse repeated classes in `shape()` for sensitive deployments, and coarsen `min`/`max` timestamps at `schema` (e.g., date or year-month only) if exact event timestamps are sensitive.
3. [src/analyst_agents/sandbox.py:1-7,974](../../src/analyst_agents/sandbox.py#L1-L7) — Threat-model docstring accurately describes Python guards + Windows Job Object as defense-in-depth (requiring container/VM/AppContainer for full network and file-read isolation), and D30's runtime-only `time` allowance (`sandbox.py:749-757`, `docs/analyst-agents.md:108-110`) is accurately documented and introduces no escape on its own; however, `sandbox.py:1-7` omits the unbounded on-disk log/output growth caveat noted in `worker2b_result.md:16` (`stdout.txt`/`stderr.txt` and files written inside `OUTPUT_DIR` can grow unboundedly until `timeout_sec`). — Proof:
   ```python
   # A script writing continuously to stdout.txt or OUTPUT_DIR can fill disk until timeout_sec expires.
   ```
   Fix: Document the disk-quota limitation in `sandbox.py`'s module docstring (and optionally cap or periodically check `stdout.txt`/`stderr.txt` size or run `OUTPUT_DIR` on a quota-limited volume).

ROUND-1 FOLLOW-UP:
- B1: partly — `string`/`typing`/`dataclasses` removed (`sandbox.py:24-28`), reduced `analysis_builtins` + `restricted_import` added (`sandbox.py:748-765`), and residual-risk docstring updated (`sandbox.py:1-7`, accurate as defense-in-depth); however, `functools.update_wrapper` (`sandbox.py:26`) still reproduces the exact closure-walk (`duckdb.connect.__closure__`) and raw-builtins (`save_values.__globals__["__builtins__"]`) escape (see BLOCKING #1).
- B2: fixed — `"io"`, `"core"`, `"compat"`, `"get_engine"`, `"from_uri"` blocked in `_FORBIDDEN_ATTRIBUTES` (`sandbox.py:40`), and all PyArrow filesystem and native I/O entry points pre-imported and guarded with `check_path` + `canonicalize=True` (`sandbox.py:110-115,415-598`).
- B3: partly — `check_path()` now normalizes slashes and rejects UNC/device/NUL/ADS forms before `.resolve()` (`sandbox.py:143-156`) and `guard_path_method()` wraps `exists`/`stat`/`lstat`/`is_file`/`is_dir`/`resolve`/`samefile`/etc. (`sandbox.py:196-209`); however, `guard_path_method()` does not canonicalize `path`/`target` (`sandbox.py:179-184`), leaving `__fspath__` TOCTOU UNC/stat bypasses (see BLOCKING #2).
- B4: fixed — `audit("open")` now checks both mode string `args[1]` (`wax+`) and `flags` `args[2]`, and `check_path()` rejects integer file descriptors (`sandbox.py:140-141,213-217`).
- B5: partly — `check_io()` recurses over `(list, tuple)` and rejects unknown target types (`sandbox.py:243-250`), `pd.ExcelFile`/`ExcelWriter`/`HDFStore` are guarded/denied (`sandbox.py:280-283`), and `pd.read_xml`/`to_xml` are AST- and runtime-denied (`sandbox.py:40,376`); however, `canonicalize=False` on `pandas_readers`, `pd.ExcelFile`, and `np.fromfile` allows `__fspath__` TOCTOU reads in Rust/C (see BLOCKING #2).
- B6: fixed — `duckdb.connect(config=...)` denylist replaced by a strict allowlist (`threads` int 1..8, `memory_limit`/`max_memory` str) (`sandbox.py:608-615`); note new separate bypass on `database != ":memory:"` at `sandbox.py:605` (see BLOCKING #3).
- B7: fixed — Windows Job Object (`ActiveProcessLimit=1`, 3 GiB `JobMemoryLimit`, `KILL_ON_JOB_CLOSE`, `DIE_ON_UNHANDLED_EXCEPTION`, `CREATE_SUSPENDED` + `NtResumeProcess`) and POSIX process-group kill added (`sandbox.py:788-889`), and stdout/stderr redirected to files with 8,000-char tail reads (`sandbox.py:892-897,974-980`).
- I1: fixed — `guard_open()` now uses the explicit 8-argument signature and rejects `opener is not None` and `not closefd` (`sandbox.py:163-173`).
- I2: fixed — `"path_or_buffer"` added to `pandas_writers` (`sandbox.py:308`) and DuckDB I/O wrappers (`sandbox.py:695`), and `"sql_query"` added to `guard_sql()` (`sandbox.py:661`).
- I3: fixed — `doc.title` and `doc.preview` are now emitted only at `privacy == "full"` in `workspace.py:213-218` (and cloud document extraction is skipped at `schema` in `orchestrator.py:295`, with the `masked` extractor trade-off documented in `docs/analyst-agents.md:171-173` and D25).
- I4: partly — `record` labels are omitted at `schema` (`workspace.py:180-181,306-307`), kept at `masked` as a documented trade-off (`workspace.py:7-8`, accurate for `workspace.py`), and `file_label()` is applied to `file:`/`source_label` (`workspace.py:175,211,298-304`); however, original attached filenames still leak verbatim at `masked` and `schema` in `sandbox file: files/{self._staged_name(doc)}` (`workspace.py:220,222,251`), `manifest_text()` `t.path` (`workspace.py:305`), and `doc_id` (`documents.py:152`) (see BLOCKING #4).
- I5: partly — `doc.json_summary` now emits only the first sentence below `full` (`workspace.py:223-226`), `imported["intent"]` is restricted to `full` (`workspace.py:178-179`), and `info.description` is omitted at `schema` (`workspace.py:176-177`); however, `info.description` is still sent verbatim at `masked` (see IMPORTANT #3).
- I6: fixed — `strict_json_schema()` inlines `$defs`/`$ref`, strips `title`/`default`/`examples` (preserving fields named `title`), lowers primitive optional `anyOf` to `type: [T, "null"]`, rejects unsupported keywords, and enforces `additionalProperties: false` + `required` (`schemas.py:293-333`), and is wired into `LLMClient` (`llm.py:28,144,166`).
- M1: partly — `VerifierOutput.verdict_badge` is now a closed `VerdictBadge` `Literal` (`schemas.py:29-30,117`) and `_all_five_checks` validates presence of all 5 check names (`schemas.py:128-137`), but duplicate check names and the other cross-field invariants remain unvalidated (see MINOR #1).
- M2: partly — the `(+N more)` mismatch is fixed (`workspace.py:198`), while `shape()` exactness (`timenet_import/privacy.py:32-33`) and exact `min`/`max` timestamps at `masked`/`schema` (`workspace.py:185,309`) remain unchanged (see MINOR #2).
- M3: fixed — `Path.copy`/`copy_into` check source read + target write (`sandbox.py:191-195`), and `_computed_values()` enforces a 1 MB byte cap and flat scalar/list<=1000/`_units`/`_sources` schema (`sandbox.py:904-938`).

*(Note: Per the instruction to read ONLY files inside `C:\Hackathons\agentic-analyst`, `C:\Hackathons\Agentic Systems for Industry\CLAUDE_IMPLEMENTATION_PLAN.md` was skipped; plan privacy rules were evaluated against the prompt summary, `src/timenet_import/privacy.py`, `src/analyst_agents/workspace.py`, `docs/analyst-agents.md`, and `docs/decision-log.md`.)*
