## Answers to the questions

1. **Scorer change (`stated_count`)**:
   - **Fair reading, not a new rule.** Both [`_answer`](file:///C:/Hackathons/agentic-analyst/benchmarks/sensor_questions.py#L53-L59) and the original [`stated_count`](file:///C:/Hackathons/agentic-analyst/benchmarks/run_kpi_eval.py#L174-L184) docstring require the narrative to state the count directly before what it counts; spelling out `"exactly one job"` / `"only one job"` satisfies that intent just as `"1 job"` does, and rejecting partitive `"one of the jobs"` via `(?!of\b)` matches the rule's purpose.
   - **Could it pass a wrong Q06 answer?** Slightly wider false-positive surface than the digit-only regex: because `stated_count` returns `True` if *any* match equals `1`, a wrong 2-job answer using natural prose like `"one other job"`, `"one more job"`, or `"one job on Sep 12 and one job on Sep 14"` would satisfy `stated_ok` (the digit version already had the last weakness). In practice, Q06 still requires `status_ok`, `WO-9041`, and `305` min, so this is a minor regex limitation rather than a broken gate.
   - **Re-scoring and substance of the 3 changed answers:** Confirmed in [rescore_old_rule.txt](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/rescore_old_rule.txt) vs [rescore_new_rule.txt](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/rescore_new_rule.txt) that only 3 branch runs changed (`ab_track_a/branch_1`, `ab_track_a/branch_6`, `clean/full1`) and 0 baseline runs changed. All three are right in substance:
     - [clean/full1/track_a/Q06.json](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/full1/track_a/Q06.json#L3-L7): names **WO-9041** only in the 72 h pre-failure window (`"exactly one job"`), explicitly reports **WO-9048** separately as not counted as prior activity, and gives **305 minutes** total September downtime.
     - [ab_track_a/branch_1/track_a/Q06.json](file:///C:/Hackathons/agentic-analyst/benchmarks/results/ab_track_a/branch_1/track_a/Q06.json#L3-L7): names **WO-9041** only (`"exactly one earlier maintenance job"`, and even wrote `"1 S-402 work order(s)"` in `final_answer`, which missed the old regex only because `S-402` contains digits), excludes the failure-day job from prior work, and gives **305 minutes**.
     - [ab_track_a/branch_6/track_a/Q06.json](file:///C:/Hackathons/agentic-analyst/benchmarks/results/ab_track_a/branch_6/track_a/Q06.json#L3-L7): names **WO-9041** only (`"only one job qualifies"`), excludes **WO-9048** from the 72 h window, and gives **305 minutes**.

2. **Spot-check of D49's numbers against the result files**:
   - **Track A `'full'`**: Branch **19/20** (0 wrong shown, 1 withheld: Q06 in rep 2; 18/20 under the old rule) matches [full1/kpi_results.csv](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/full1/kpi_results.csv) + [full2/kpi_results.csv](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/full2/kpi_results.csv) + [rescore_new_rule.txt](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/rescore_new_rule.txt). Baseline **52/60** (1 wrong shown: `base_6` Q05; 7 withheld) and reps 5-6 **15/20** match `base_1`–`base_6`. Normal-question medians match for baseline (**40.5 s** over 6 reps, **34.8 s** in reps 5-6); branch is **41.9 s** (`41.947 s`, written `42.0 s` in D49). Q09 times (**90 s**, **101 s**) match.
   - **Track A `'masked'`**: **10/10**, median **60.6 s** (normal 8: **43.2 s**) matches [masked1/kpi_results.csv](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/masked1/kpi_results.csv). Hard Q01 + Q09 across `masked1`, [mhard2/kpi_results.csv](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/mhard2/kpi_results.csv), and [mhard3/kpi_results.csv](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/mhard3/kpi_results.csv): **6/6** right, median **139.1 s** (range **42.1–257.9 s**), matching D49.
   - **DABStep**: Branch [clean/dabstep/dabstep_results.csv](file:///C:/Hackathons/agentic-analyst/benchmarks/results/clean/dabstep/dabstep_results.csv) is **9/15** (easy **6/8**, hard **3/7**), **3** wrong shown (49, 1305, 1753), **3** withheld (70, 1681, 2697), median **44.6 s**. Baseline [dabstep_results.csv](file:///C:/Hackathons/agentic-analyst/benchmarks/results/dabstep_results.csv) is **9/15** (easy **7/8**, hard **2/7**), **5** wrong shown (49, 1273, 1305, 1464, 2697), **1** withheld (1753), median **61.0 s**. Per-task gained (`1273`, `1464`), lost (`70`, `1681` — baseline 291.2 s), and changed (`1753`, `2697`) all match.
   - **One count mismatch**: D49 states **"51 answers"** for the clean runs, whereas the six clean CSVs contain **49** questions (`10 + 10 + 10 + 2 + 2 + 15 = 49`; `masked1`'s Q01/Q09 appear to be double-counted when adding `20 + 10 + 6 + 15`).

3. **Soundness of the merge decision & unmeasured local-model latency**:
   - **Sound against both conditions.** At `'masked'` (the default), hard-question completion jumps from 6/15 to 6/6 with lower median latency (139 s vs 209 s). At `'full'` Track A and DABStep, the branch is at least on par on accuracy with fewer wrong answers shown, and cloud normal-mode latency is essentially unchanged (~42 s vs 40.5 s).
   - **Local-model latency:** Acceptable to disclose rather than block on, given the hardware RAM limit and the existing local safeguards (single draft for local coders from D47, cached indexing). However, D49 should explicitly note that the unmeasured risk is **first-question local indexing time** on a small local model (`gemma4:e2b` at `medium` effort across ticked documents), which the 6–16 s cloud figure does not bound.

4. **Overstatements in D49**:
   - Claiming `"better at 'full' (19/20 against 87% over the baseline's reps)"` in the decision bullets overstates a 2-repetition sample (D46 itself noted that two repetitions are too few to call a difference, and the baseline had two 10/10 runs).
   - The DABStep comparison (`"equal on DABStep accuracy, with fewer wrong answers shown"`) is from **1 run** of 15 tasks (baseline runs ranged 5–9/15) and should state that sample size in the decision bullet.
   - The masked baseline caveat (`"No masked baseline exists for the other eight questions"`) is stated honestly and scoped properly in the decision bullet.

---

## Findings

- **IMPORTANT** — [docs/decision-log.md:340-341](file:///C:/Hackathons/agentic-analyst/docs/decision-log.md#L340-L341): D49's decision bullets claim `"better at 'full'"` from 2 repetitions (contradicting D46's own note at [docs/decision-log.md:450](file:///C:/Hackathons/agentic-analyst/docs/decision-log.md#L450) that two reps are too few to call a difference) and cite DABStep without noting it is a single 15-task run.
  - **Fix**: Qualify both bullets with sample sizes, e.g., `"on par or better at 'full' (19/20 over 2 reps vs 52/60 over 6 baseline reps; small sample)"` and `"equal on DABStep accuracy in 1 run (9/15), with fewer wrong answers shown (3 vs 5)"`.
- **MINOR** — [docs/decision-log.md:301](file:///C:/Hackathons/agentic-analyst/docs/decision-log.md#L301): States `"51 answers"`, while the six clean runs total 49 questions (`full1` 10 + `full2` 10 + `masked1` 10 + `mhard2` 2 + `mhard3` 2 + `dabstep` 15 = 49; `masked1` Q01/Q09 are rep 1 of the 3 masked hard reps).
  - **Fix**: Change `"51 answers"` to `"49 questions"` (or name the 2 extra runs if two additional calls were made).
- **MINOR** — [docs/decision-log.md:315](file:///C:/Hackathons/agentic-analyst/docs/decision-log.md#L315): Reports branch `'full'` normal-question median as `42.0 s`; the 16 `agent_sec` values give `(41.157 + 42.738) / 2 = 41.947 s` (`41.9 s`).
  - **Fix**: Change `42.0 s` to `41.9 s`.
- **MINOR** — [docs/decision-log.md:334-336](file:///C:/Hackathons/agentic-analyst/docs/decision-log.md#L334-L336): The local-model caveat does not note that first-question indexing on `gemma4:e2b` (medium effort over ticked documents) may be much slower than the 6–16 s cloud figure.
  - **Fix**: Add one clause noting that first-question local indexing time is unmeasured and not bounded by the cloud 6–16 s range.
- **MINOR** — [benchmarks/run_kpi_eval.py:182](file:///C:/Hackathons/agentic-analyst/benchmarks/run_kpi_eval.py#L182): `(?!of\b)` rejects `"one of the jobs"` but still allows natural non-total phrases like `"one other job"` or `"one more job"`.
  - **Fix**: Optionally extend the negative lookahead to `(?!of\b|other\b|more\b|additional\b)` (low priority; does not affect any archived run).

---

## Verdict
**PASS**

## MERGE
**yes** — tighten the D49 wording (the one IMPORTANT finding and the three D49 MINORs) in the merge commit or right before merging.
