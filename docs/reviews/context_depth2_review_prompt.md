IMPORTANT: You cannot run shell commands or tests in this session (they are auto-denied). Use only your file reading / search tools. Read ONLY files in this repository (never anything under `.git`, never `.png` or `.gif` files). Do not browse the web. If a file cannot be read, skip it and say so; do not stop.

You are Gemini Neon, the external reviewer of this project. This is round 2 of your review of the branch `context-depth`. Your round-1 review is `docs/reviews/context_depth_review.md` (FAIL: 2 BLOCKING, 7 IMPORTANT, 5 MINOR). Claude's response is decision D47 in `docs/decision-log.md` (near line 298): what was fixed, and three points Claude did not change, with reasons. D46 (below D47) was corrected as you asked.

## Read
- `docs/reviews/context_depth2.diff`: the complete diff of the branch against `agentic-import` after the fixes.
- `docs/reviews/context_depth_fixes.diff`: only the changes made after your round 1.
- The changed files in full where needed: `src/analyst_agents/orchestrator.py` (`_drafts`, `_analysis`, `_index_documents`, `_save_sheets`, `_read_documents`, `_text_documents`, `_sheet_facts`, the verify loop, `_finalize`), `src/analyst_agents/agents/verifier.py` (`unsaved_numbers`, `_written_in`, `facts_used`), `src/analyst_agents/agents/doc_extractor.py` (`SHEET_SYSTEM`, `sheet_path`, `cached_sheet`, `save_sheet`, `sheet_parts`, `same_fact`), `src/analyst_agents/agents/planner.py`, `src/analyst_agents/documents.py` (`_table`, rendering, `remove`), `src/analyst_agents/config.py`, `src/analyst_agents/workspace.py` (module docstring), `benchmarks/run_kpi_eval.py` (`_finished_rows`).
- Tests: `tests/test_analyst_fact_sheets.py`, `tests/test_analyst_orchestrator.py` (the two tests on numbers the code saved only inside a text / the writer got wrong), `tests/test_analyst_prompts_no_benchmark_leak.py`.
- `docs/analyst-agents.md` (Orchestrator section: the paragraphs on documents and privacy, fact sheets, two tiers, text documents, the verify loop).

## Verified by Claude
Windows 449 passed / 24 skipped; Linux (WSL Ubuntu 24.04) 447 passed / 26 skipped. No live runs were possible (OpenRouter credits exhausted), so D46's measurements predate these fixes and are marked for repetition.

## Questions
1. Is each round-1 finding fixed as D47 says? Name any that is not, or whose fix introduced a new bug (concurrency of `_drafts` and the background wait in `_finalize`, the `unsaved_numbers` evidence rule, the `facts_used` regex, the Windows retry in `save_sheet`).
2. The three points Claude did not change (I1.2 indexing all ticked documents before planning; I1.3 sheet keys at 'masked' and privacy not in the cache key; I1.1 quotes to the code writer at every level, as the verifier already received them). Is the reasoning sound and is the documentation now accurate? If you still disagree, say exactly what must change.
3. Does D46 + D47 now describe the branch and its evidence honestly?

## Output format
Findings as BLOCKING / IMPORTANT / MINOR, each with file:line, what is wrong and the concrete fix. A residual risk that would need an adversarial writer to exploit is IMPORTANT at most. Then `VERDICT: PASS` or `VERDICT: FAIL`, and `MERGE: yes | not yet | no` with one sentence why.
