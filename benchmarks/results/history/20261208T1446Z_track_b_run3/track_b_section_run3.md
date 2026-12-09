<!-- TRACK-B:START -->
## Public Benchmark Validation (DABStep)

DABStep is a benchmark from Adyen and Hugging Face that uses a payments CSV, JSON fee rules, a manual and supporting files. [DABStep dataset](https://huggingface.co/datasets/adyen/DABstep)

This small sample uses the official scorer. It is an independent evaluation of selected tasks.

Run date (UTC) — 2026-12-08T14:32:44+00:00 to 2026-12-08T15:08:47+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 15/15 selected tasks. References used — 10 published dev gold and 5 leaderboard-verified. For each non-dev task, we used the most frequent exact answer marked correct in at least two distinct submissions from the 25 largest available score files.

Dev sanity check — 3/3 distinct leaderboard-verified dev answers agree with dev gold.

- Accuracy overall — 5/15 (33.3%).
- Accuracy easy — 5/8 (62.5%).
- Accuracy hard — 0/7 (0.0%).
- Agent time — median 57.40 s, p90 263.62 s.
- Traceability — 66.7% of evaluated tasks.
- External model calls — 78.

| Task | Difficulty | Reference | Status | Agent s | Passed | Traceable | External calls |
| --- | --- | --- | --- | ---: | --- | --- | ---: |
| 5 | easy | dev_gold | answered | 22.12 | True | True | 3 |
| 49 | easy | dev_gold | needs_analyst_review | 42.04 | False | False | 5 |
| 70 | easy | dev_gold | needs_analyst_review | 183.73 | False | False | 8 |
| 1273 | hard | dev_gold | answered | 83.27 | False | True | 6 |
| 1305 | hard | dev_gold | answered | 57.40 | False | True | 4 |
| 1464 | hard | dev_gold | answered | 52.58 | False | True | 4 |
| 1681 | hard | dev_gold | answered | 316.88 | False | True | 9 |
| 1753 | hard | dev_gold | needs_analyst_review | 82.48 | False | False | 4 |
| 1871 | hard | dev_gold | answered | 130.08 | False | True | 6 |
| 2697 | hard | dev_gold | needs_analyst_review | 438.24 | False | False | 11 |
| 1 | easy | leaderboard_verified (19 submissions) | out_of_coverage | 3.25 | False | False | 1 |
| 2 | easy | leaderboard_verified (16 submissions) | answered | 15.18 | True | True | 3 |
| 3 | easy | leaderboard_verified (16 submissions) | answered | 39.43 | True | True | 4 |
| 4 | easy | leaderboard_verified (16 submissions) | answered | 71.29 | True | True | 5 |
| 6 | easy | leaderboard_verified (13 submissions) | answered | 54.32 | True | True | 5 |
<!-- TRACK-B:END -->
