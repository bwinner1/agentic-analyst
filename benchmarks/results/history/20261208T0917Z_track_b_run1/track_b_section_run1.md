<!-- TRACK-B:START -->
## Public Benchmark Validation (DABStep)

DABStep is a benchmark from Adyen and Hugging Face that uses a payments CSV, JSON fee rules, a manual and supporting files. [DABStep dataset](https://huggingface.co/datasets/adyen/DABstep)

This small sample uses the official scorer. It is an independent evaluation of selected tasks.

Run date (UTC) — 2026-12-08T10:10:27+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 15/15 selected tasks. References used — 10 published dev gold and 5 leaderboard-verified. For each non-dev task, we used the most frequent exact answer marked correct in at least two distinct submissions from the 25 largest available score files.

Dev sanity check — 3/3 distinct leaderboard-verified dev answers agree with dev gold.

- Accuracy overall — 7/15 (46.7%).
- Accuracy easy — 6/8 (75.0%).
- Accuracy hard — 1/7 (14.3%).
- Agent time — median 56.35 s, p90 279.84 s.
- Traceability — 80.0% of evaluated tasks.
- External model calls — 87.

| Task | Difficulty | Reference | Status | Agent s | Passed | Traceable | External calls |
| --- | --- | --- | --- | ---: | --- | --- | ---: |
| 5 | easy | dev_gold | answered | 50.92 | True | True | 4 |
| 49 | easy | dev_gold | answered | 29.56 | False | True | 4 |
| 70 | easy | dev_gold | needs_analyst_review | 241.43 | False | False | 10 |
| 1273 | hard | dev_gold | answered | 119.74 | False | True | 4 |
| 1305 | hard | dev_gold | answered | 107.90 | False | True | 5 |
| 1464 | hard | dev_gold | answered | 56.35 | False | True | 4 |
| 1681 | hard | dev_gold | needs_analyst_review | 215.57 | False | False | 9 |
| 1753 | hard | dev_gold | answered | 219.22 | False | True | 7 |
| 1871 | hard | dev_gold | answered | 305.44 | True | True | 10 |
| 2697 | hard | dev_gold | needs_analyst_review | 677.26 | False | False | 12 |
| 1 | easy | leaderboard_verified (19 submissions) | answered | 20.26 | True | True | 4 |
| 2 | easy | leaderboard_verified (16 submissions) | answered | 42.07 | True | True | 4 |
| 3 | easy | leaderboard_verified (16 submissions) | answered | 32.68 | True | True | 4 |
| 4 | easy | leaderboard_verified (16 submissions) | answered | 22.61 | True | True | 3 |
| 6 | easy | leaderboard_verified (13 submissions) | answered | 28.96 | True | True | 3 |
<!-- TRACK-B:END -->
