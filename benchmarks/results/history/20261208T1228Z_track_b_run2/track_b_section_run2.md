<!-- TRACK-B:START -->
## Public Benchmark Validation (DABStep)

DABStep is a benchmark from Adyen and Hugging Face that uses a payments CSV, JSON fee rules, a manual and supporting files. [DABStep dataset](https://huggingface.co/datasets/adyen/DABstep)

This small sample uses the official scorer. It is an independent evaluation of selected tasks.

Run date (UTC) — 2026-12-08T12:28:38+00:00 to 2026-12-08T13:10:22+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 15/15 selected tasks. References used — 10 published dev gold and 5 leaderboard-verified. For each non-dev task, we used the most frequent exact answer marked correct in at least two distinct submissions from the 25 largest available score files.

Dev sanity check — 3/3 distinct leaderboard-verified dev answers agree with dev gold.

- Accuracy overall — 7/15 (46.7%).
- Accuracy easy — 6/8 (75.0%).
- Accuracy hard — 1/7 (14.3%).
- Agent time — median 50.67 s, p90 411.20 s.
- Traceability — 100.0% of evaluated tasks.
- External model calls — 74.

| Task | Difficulty | Reference | Status | Agent s | Passed | Traceable | External calls |
| --- | --- | --- | --- | ---: | --- | --- | ---: |
| 5 | easy | dev_gold | answered | 21.37 | True | True | 3 |
| 49 | easy | dev_gold | answered | 83.53 | False | True | 4 |
| 70 | easy | dev_gold | answered | 137.24 | False | True | 4 |
| 1273 | hard | dev_gold | answered | 45.82 | False | True | 4 |
| 1305 | hard | dev_gold | answered | 47.10 | False | True | 4 |
| 1464 | hard | dev_gold | answered | 78.79 | False | True | 4 |
| 1681 | hard | dev_gold | answered | 78.97 | False | True | 4 |
| 1753 | hard | dev_gold | answered | 421.33 | True | True | 9 |
| 1871 | hard | dev_gold | answered | 395.99 | False | True | 11 |
| 2697 | hard | dev_gold | answered | 510.15 | False | True | 8 |
| 1 | easy | leaderboard_verified (19 submissions) | answered | 18.34 | True | True | 3 |
| 2 | easy | leaderboard_verified (16 submissions) | answered | 20.97 | True | True | 3 |
| 3 | easy | leaderboard_verified (16 submissions) | answered | 43.73 | True | True | 4 |
| 4 | easy | leaderboard_verified (16 submissions) | answered | 23.71 | True | True | 3 |
| 6 | easy | leaderboard_verified (13 submissions) | answered | 50.67 | True | True | 6 |
<!-- TRACK-B:END -->
