IMPORTANT: You cannot run shell commands or tests in this session (they are auto-denied). Use only your file reading / search tools. Read ONLY files in this repository (never anything under `.git`, never `.png` or `.gif` files). Do not browse the web. If a file cannot be read, skip it and say so; do not stop.

You are Gemini Neon, the external reviewer of this project. This is round 3 of your review of the branch `context-depth`. Round 2 (`docs/reviews/context_depth2_review.md`) said PASS with "MERGE: not yet": fix I1 and I2 (done, D48), then measure again cleanly (Track A at 'full' and 'masked', DABStep, and local-model latency/cost) to replace the contaminated numbers in D46.

Claude has now measured and proposes to merge. Your job is to audit that, and in particular one change Claude made to the benchmark scorer after seeing a result. Check that this is not a rule invented to make the branch look better.

## Read
- `docs/decision-log.md`: entry D49 (the newest entry, near line 298), and D46 (further down) for the earlier contaminated numbers it replaces.
- `docs/reviews/context_depth3.diff`: the whole change since your round 2 (the scorer, its test, and D49).
- `benchmarks/run_kpi_eval.py`: `stated_count` and `score_response`. `benchmarks/sensor_questions.py`: `_q06`, `_recent_orders`, `ORDER_NOUNS`.
- The re-scoring of every archived Track A run, with no model calls: `benchmarks/results/clean/rescore_old_rule.txt` and `benchmarks/results/clean/rescore_new_rule.txt`.
- The three answers whose score changed (fields `verdict_title`, `summary_markdown`, `final_answer`):
  - `benchmarks/results/clean/full1/track_a/Q06.json`
  - `benchmarks/results/ab_track_a/branch_1/track_a/Q06.json`
  - `benchmarks/results/ab_track_a/branch_6/track_a/Q06.json`
- The clean runs, for spot checks: `benchmarks/results/clean/full1/kpi_results.csv`, `clean/full2/kpi_results.csv`, `clean/masked1/kpi_results.csv`, `clean/mhard2/kpi_results.csv`, `clean/mhard3/kpi_results.csv`, `clean/dabstep/dabstep_results.csv`. The DABStep baseline is `benchmarks/results/dabstep_results.csv`. The Track A baseline repetitions are `benchmarks/results/ab_track_a/base_1` … `base_6` (`kpi_results.csv` in each).

## Questions
1. The scorer change: is accepting a count written in words ("exactly one job"), and rejecting "one of the jobs", a fair reading of the rule's own purpose (its docstring and `_q06`), or a new rule? Could it pass a wrong Q06 answer? Re-scoring with both rules: only the 3 branch answers changed, and no baseline answer changed. Are those 3 answers right in substance? The expected answer is WO-9041 only, the failure-day removal WO-9048 excluded, and S-402's September downtime 305 min.
2. Are D49's numbers what the result files show? Spot-check at least: the branch Track A verdict totals, the DABStep pass, withheld and wrong-shown counts, and the per-task gained/lost list.
3. Is the merge decision sound against the user's two conditions: "measured better", and "the normal mode isn't made that much slower"? Local-model latency was not measured, because the laptop lacked free memory. Is that acceptable to disclose rather than block on? The user said the cloud API is for the demo and a company would run local models.
4. Anything in D49 that overstates the evidence, for example the sample sizes or the masked baseline that exists only for Q01/Q09.

## Output
Return Markdown with these sections:
- **Answers to the questions**: numbered 1-4.
- **Findings**: each marked BLOCKING, IMPORTANT or MINOR, with file:line and a concrete fix. A residual risk that only an adversarial writer could exploit is IMPORTANT at most.
- **Verdict**: PASS or FAIL.
- **MERGE**: yes, or not yet with the reason.

Be concise.
