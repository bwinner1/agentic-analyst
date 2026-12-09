IMPORTANT: You cannot run shell commands or tests in this session (they are auto-denied). Use only your file reading / search tools. Read ONLY files in this repository (never anything under `.git`, never `.png` or `.gif` files). Do not browse the web. If a file cannot be read, skip it and say so; do not stop.

You are Gemini Neon, the external reviewer of this project. Review the branch `context-depth` against `agentic-import` (the finished version). Your job includes auditing Claude's own decisions: no invented rules, decisions consistent with what the user approved, honest reporting of the measurements.

## Background
After testing, the user said the system seemed not to get all the facts before writing the analysis. You and Claude discussed it (`docs/reviews/improvements_discussion_neon.md`: read its agreed order of steps). The user approved the proposals "if the normal mode isn't made that much slower", and noted the company runs local models; the cloud API is only for the demo. Claude built them on a branch and measured them. Decision D46 in `docs/decision-log.md` (near line 298) states what was built, why, what was measured and what is not merged yet.

## Read
- `docs/reviews/context_depth.diff`: the complete diff of the branch (source, tests, benchmarks, .env.example).
- The changed files in full where the diff is not enough: `src/analyst_agents/orchestrator.py` (`_index_documents`, `_read_documents`, `_sheet_facts`, `_is_hard`, `_text_documents`, `_analysis`, the verify loop in `_pipeline`), `src/analyst_agents/agents/doc_extractor.py`, `src/analyst_agents/agents/verifier.py` (`facts_used`, `facts_block`, `unsaved_numbers`), `src/analyst_agents/agents/planner.py`, `src/analyst_agents/agents/code_analyst.py`, `src/analyst_agents/documents.py`, `src/analyst_agents/workspace.py`, `src/analyst_agents/schemas.py`, `src/analyst_agents/config.py`.
- Tests: `tests/test_analyst_fact_sheets.py`, the new test in `tests/test_analyst_orchestrator.py`.
- `docs/decision-log.md` D46, and `docs/analyst-agents.md` (Orchestrator section: privacy rules per level).

## Verified so far
Windows 444 passed / 24 skipped; Linux (WSL Ubuntu 24.04) 442 passed / 26 skipped. Live measurements are in D46; OpenRouter credits ran out, so DABStep was not run on the branch.

## Questions
1. Correctness: bugs in the new code paths (cache keying and atomic writes, concurrency of the sheet build and the two drafts, retry accounting with two drafts, the dedupe of a doc_task fact against a sheet fact, `unsaved_numbers` routing: can it loop, or send a writer's invented number to the code writer as if it were needed?).
2. Privacy at each level (`full`, `masked`, `schema`; cloud vs local): indexing every document of the workspace before planning, fact keys shown to the planner below `full`, full document text to the coder for hard questions, the profile's value lists, the constant-column note. Is anything sent that the documented rules do not allow, or does the documentation now misdescribe it?
3. Claude's decisions: is anything a made-up rule (D46 records one mistake, reverted)? Are the "hard" criteria (root_cause, or 4+ sources) and the two tiers justified by the evidence in D46, or overfitted to the Track A questions? Is the planner's new period rule consistent with the auditor's existing date_window rule?
4. Measurements: is D46 an honest summary? Is the merge decision (not yet: DABStep unmeasured, published results from the old engine) right, or should the branch be merged now, or dropped?

## Output format
Findings as BLOCKING / IMPORTANT / MINOR, each with file:line, what is wrong, and the concrete fix. A residual risk that would need an adversarial writer to exploit is IMPORTANT at most. Then a verdict line: `VERDICT: PASS` or `VERDICT: FAIL`, and `MERGE: yes | not yet | no` with one sentence why.
