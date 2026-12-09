# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
## Public Benchmark Validation (DABStep)

DABStep is a benchmark from Adyen and Hugging Face that uses a payments CSV, JSON fee rules, a manual and supporting files. [DABStep dataset](https://huggingface.co/datasets/adyen/DABstep)

This small sample uses the official scorer. It is an independent evaluation of selected tasks.

Run date (UTC) — 2026-12-09T07:01:50+00:00 to 2026-12-09T07:17:14+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 15/15 selected tasks. References used — 10 published dev gold and 5 leaderboard-verified. For each non-dev task, we used the most frequent exact answer marked correct in at least two distinct submissions from the 25 largest available score files.

Dev sanity check — 3/3 distinct leaderboard-verified dev answers agree with dev gold.

- Accuracy overall — 9/15 (60.0%).
- Accuracy easy — 6/8 (75.0%).
- Accuracy hard — 3/7 (42.9%).
- Agent time — median 44.57 s, p90 113.88 s.
- Traceability — 80.0% of evaluated tasks.
- External model calls — 83.

| Task | Difficulty | Reference | Status | Agent s | Passed | Traceable | External calls |
| --- | --- | --- | --- | ---: | --- | --- | ---: |
| 5 | easy | dev_gold | answered | 47.17 | True | True | 9 |
| 49 | easy | dev_gold | answered | 26.36 | False | True | 3 |
| 70 | easy | dev_gold | needs_analyst_review | 101.24 | False | False | 10 |
| 1273 | hard | dev_gold | answered | 44.57 | True | True | 3 |
| 1305 | hard | dev_gold | answered | 85.28 | False | True | 6 |
| 1464 | hard | dev_gold | answered | 41.91 | True | True | 4 |
| 1681 | hard | dev_gold | needs_analyst_review | 103.77 | False | False | 5 |
| 1753 | hard | dev_gold | answered | 87.18 | False | True | 6 |
| 1871 | hard | dev_gold | answered | 120.62 | True | True | 6 |
| 2697 | hard | dev_gold | needs_analyst_review | 221.82 | False | False | 10 |
| 1 | easy | leaderboard_verified (19 submissions) | answered | 23.18 | True | True | 5 |
| 2 | easy | leaderboard_verified (16 submissions) | answered | 22.65 | True | True | 4 |
| 3 | easy | leaderboard_verified (16 submissions) | answered | 18.53 | True | True | 4 |
| 4 | easy | leaderboard_verified (16 submissions) | answered | 22.47 | True | True | 4 |
| 6 | easy | leaderboard_verified (13 submissions) | answered | 14.20 | True | True | 4 |
<!-- TRACK-B:END -->
