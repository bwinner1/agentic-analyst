# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-08T11:17:19+00:00 to 2026-12-08T11:55:53+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 69.89 **Over 60 s** (wall 70.12 s) | True | 3/3 | True | 5 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 152.17 **Over 60 s** (wall 152.24 s) | True | 2/2 | True | 9 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 61.08 **Over 60 s** (wall 61.18 s) | True | 2/2 | True | 3 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 187.86 **Over 60 s** (wall 188.02 s) | True | 1/1 | True | 7 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 99.47 **Over 60 s** (wall 99.70 s) | True | 2/2 | True | 3 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 190.23 **Over 60 s** (wall 190.41 s) | True | 1/1 | True | 6 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 94.65 **Over 60 s** (wall 94.84 s) | True | 1/1 | True | 5 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 73.36 **Over 60 s** (wall 73.45 s) | True | 2/2 | True | 4 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | needs_analyst_review | 316.48 **Over 60 s** (wall 316.54 s) | False | 0/1 | False | 9 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 6.67 | True | 0/0 | True | 1 |

- Median agent time — 97.06 s.
- Median speedup vs manual — 98.7%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../manual_baseline_template.csv)
- Numeric accuracy — 14/15 (93.3%).
- Verdicts correct — 9/10.
- Self-service proxy — 9/10 answered or correctly declined without clarification.
- Traceability — 90.0% of evaluated questions.
- External model calls — 52. Local inference — no.
- Estimated local cost per answer — n/a.
- Measured API cost per answer — 0.007267 USD.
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

<!-- RUN-HISTORY:START -->
## Run History and Variance

Every Track A run made today, newest last. Verdicts are re-scored with the current scorer (the Gate C review
tightened it: a verdict also needs the right status and strings; a contradiction in the code's verdict, the
badge or the headline's leading YES/NO fails it; Q06 must state the count "1 work order/job" before the failure, as
the plan's expected answer is WO-9041 only; numbers count only on an answered run; a decline is traceable only
where declining was right).
Archived runs are under `history/`.

| Run | Engine | Verdicts | Numbers | Traceable | Median | Max | Over 60 s | Total API cost (10 questions) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A/B, verifier high | before D20; prompts held Hero Case examples | 9/10 | 15/15 | 10/10 | 40.8 s | 264.3 s | 3 | 0.0878 USD |
| A/B, verifier medium | same | 8/10 | 13/15 | 9/10 | 41.7 s | 113.0 s | 3 | 0.0418 USD |
| Run 1 | before D20; prompts held Hero Case examples | 10/10 | 15/15 | 10/10 | 90.5 s | 139.9 s | 7 | 0.0704 USD |
| Run 2 | D20; prompts held Hero Case examples | 9/10 | 15/15 | 10/10 | 83.2 s | 407.1 s | 6 | 0.0845 USD |
| Run 3 | prompts cleaned (D24) | 9/10 | 14/15 | 9/10 | 97.1 s | 316.5 s | 9 | 0.0787 USD |

- Until the Gate C review, the model prompts carried example values from the Sensor Hero Case (e.g. 71.4 °C,
  85.0 °C, a near-complete Q01 script). Runs before run 3 are therefore not clean measurements; they are kept for
  the record. A test now blocks Hero Case and DABStep names from every prompt and schema.
- Time KPI: the 20-45 s median target is **not met** on the official runs (83-97 s); only the two A/B runs reached
  about 41 s. The speedup is still above 98% because the manual baseline is a business-plan assumption of 2 analyst
  hours per question, not a stopwatch measurement. Provider speed varies between runs (median output speed 297 vs
  244 tokens/s between the A/B high run and run 1).
- Why questions take over 60 s: the bounded repair loops. Real catches by the audit (a hard-coded peak instead of the
  computed one, a pre-failure window that included the failure day, climate data from the wrong hall), writer
  claims attached to the wrong figure, and code errors. Run 3's Q09 failed after 3 repairs, partly on a sandbox bug
  (pandas' date formatting imports `time` internally, which the sandbox refused); fixed after run 3.
- Track B (DABStep): 15 tasks (10 published dev tasks, 5 with leaderboard-verified references), not the full
  benchmark; run 1 used the engine before D20 and before the prompt clean-up (the removed examples were Hero Case
  values, not DABStep ones).
<!-- RUN-HISTORY:END -->
