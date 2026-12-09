# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-08T10:14:28+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 142.55 **Over 60 s** (wall 142.78 s) | True | 3/3 | True | 7 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 105.64 **Over 60 s** (wall 105.70 s) | True | 2/2 | True | 6 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 36.67 | True | 2/2 | True | 3 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 60.78 **Over 60 s** (wall 60.89 s) | True | 1/1 | True | 4 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 125.43 **Over 60 s** (wall 125.55 s) | True | 2/2 | True | 4 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 174.37 **Over 60 s** (wall 174.53 s) | True | 1/1 | True | 8 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 29.79 | True | 1/1 | True | 3 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 24.06 | True | 2/2 | True | 3 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 407.08 **Over 60 s** (wall 407.37 s) | True | 1/1 | True | 10 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 4.16 | True | 0/0 | True | 1 |

- Median agent time — 83.21 s.
- Median speedup vs manual — 98.8%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../manual_baseline_template.csv)
- Numeric accuracy — 15/15 (100.0%).
- Verdicts correct — 10/10.
- Self-service proxy — 10/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 49. Local inference — no.
- Estimated local cost per answer — n/a.
- Measured API cost per answer — 0.009330 USD.
<!-- TRACK-A:END -->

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

<!-- PRIVACY:START -->
## Local Privacy Check (REAL)

2026-12-08T10:50:57+00:00 UTC · `http://127.0.0.1:11434/v1` · `gemma4:e2b`

Status `answered`. External network calls 0. LLM calls 5. Wall time 398.64 s. Socket-level check: 3 connections opened by the analyst process during the question, 0 to a non-local address (audit hook on socket.connect; the sandboxed analysis process has no network imports). Check passed. This counts connections made by this machine's analyst process; it is not a packet capture of the whole machine.

Notes on this run. Question: Q03 (average and peak of S-402, 1-14 September). A first attempt with Q01 ran
the planner, document extractor and coder locally but hit the 585 s limit before the verifier finished, so the
data-only Q03 was used. Hardware: laptop with a 4 GB Quadro T1000; only 1.4 GB of the 6.8 GB model fit in GPU
memory, the rest ran on the CPU, hence 398 s. Answer quality is not what this check measures, but for the record:
peak 71.4 °C correct; average 61.20 °C over 1,248 readings because the model ended the window on 13 September
(expected 61.15 °C over 1,273 readings); badge CLAIM CONFIRMED where ANSWERED was expected. The business plan's
local tier assumes a dedicated GPU server and a larger model.
<!-- PRIVACY:END -->
