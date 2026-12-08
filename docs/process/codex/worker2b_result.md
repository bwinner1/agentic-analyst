Hardened [sandbox.py](C:/Hackathons/agentic-analyst/src/analyst_agents/sandbox.py) and added regressions in [test_analyst_schemas_and_sandbox.py](C:/Hackathons/agentic-analyst/tests/test_analyst_schemas_and_sandbox.py). Both Review Gate A probes were refused through `execute()`. The Arrow `OSFile` probe also raised `PermissionError` when tested independently of AST validation.

1. Removed `string`, `typing`, and `dataclasses` from the import allowlist.
2. Blocked the requested attributes and retained the private-attribute ban. DuckDB `query` remains available.
3. Gave generated code reduced builtins, a restricted importer, and guarded `open`. Libraries retain their normal builtins.
4. Blocked private pandas string dispatch, expression evaluation, styling, and Jinja environment construction.
5. Guarded native PyArrow I/O and restricted Arrow to a path-checked local filesystem. Verified pandas parquet reads, writes, and `string[pyarrow]`.
6. Rejected UNC and device paths, NUL bytes, and alternate data streams before resolution. Guarded `Path` metadata and resolution methods, blocked home expansion, and added source and destination checks for Python 3.14 copy methods. [Python 3.14 pathlib reference](https://docs.python.org/3.14/library/pathlib.html#pathlib.Path.copy_into)
7. Made the `open` audit hook check both mode and flags and reject integer descriptors.
8. Gave guarded `open` the requested signature and rejected custom openers and `closefd=False`.
9. Checked every list and tuple I/O target, added the requested pandas and DuckDB keywords, guarded Excel constructors, and disabled HDFStore.
10. Restricted DuckDB connection settings to `threads` from 1 through 8 and string values for `memory_limit` or `max_memory`.
11. Locked matplotlib to Agg through both backend APIs and `rcParams`.
12. Assigned the suspended Windows child to a Job Object before resuming it, with a one-process limit, a 3 GiB memory cap, kill-on-close, and unhandled-exception handling. The regression confirmed that the job refused process creation. POSIX runs use a new session and kill the process group on timeout. Stdout and stderr go to files, and the parent reads only the final 8,000 characters of each. The 50 MiB stdout test passed. [Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
13. Capped `computed_values.json` at 1 MiB and validated scalar values, flat lists of up to 1,000 items, and the `_units` and `_sources` formats.
14. Documented the guards as defence in depth. Production network and file-read isolation still requires a networkless container or VM, or an appropriately restricted AppContainer. The on-disk logs can grow until the child exits.

**Tests on Windows 11 and Python 3.13:** focused suite **65 passed**. Full suite **243 passed, 22 skipped**. Pytest used a workspace temporary directory because its default directory was inaccessible.

Median wall time per trivial `execute()` call:

| Matplotlib cache | Before | After | Added |
|---|---:|---:|---:|
| Warm | 1.353 s | 1.571 s | 0.218 s |
| Fresh | 1.769 s | 2.270 s | 0.501 s |