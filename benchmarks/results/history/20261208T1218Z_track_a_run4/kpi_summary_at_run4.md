# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-08T12:00:20+00:00 to 2026-12-08T12:27:56+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 114.29 **Over 60 s** (wall 114.51 s) | True | 3/3 | True | 6 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 106.89 **Over 60 s** (wall 107.02 s) | True | 2/2 | True | 6 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 35.07 | True | 2/2 | True | 3 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 83.05 **Over 60 s** (wall 83.17 s) | True | 1/1 | True | 4 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 132.53 **Over 60 s** (wall 132.73 s) | True | 2/2 | True | 6 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 81.33 **Over 60 s** (wall 81.45 s) | False | 1/1 | True | 6 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 89.50 **Over 60 s** (wall 89.69 s) | True | 1/1 | True | 5 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 38.93 | True | 2/2 | True | 3 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 432.16 **Over 60 s** (wall 432.44 s) | True | 0/1 | True | 8 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 7.51 | True | 0/0 | True | 1 |

- Median agent time — 86.28 s.
- Median speedup vs manual — 98.8%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../manual_baseline_template.csv)
- Numeric accuracy — 14/15 (93.3%).
- Verdicts correct — 9/10.
- Self-service proxy — 10/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 48. Local inference — no.
- Estimated local cost per answer — n/a.
- Measured API cost per answer — 0.007475 USD.
<!-- TRACK-A:END -->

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
local tier assumes a dedicated GPU server and a larger model. This check ran before the Gate C prompt clean-up and
sandbox fix; the code that makes and counts model calls (llm.py, config.is_local_url) has not changed since, and
the check was not repeated because the laptop's free memory had dropped to 2-3 GB (the local model needs about 7 GB).
<!-- PRIVACY:END -->

<!-- RUN-HISTORY:START -->
## Run History and Variance

Every Track A run made today, newest last; run 4 is the official result reported above. Verdicts are re-scored with the current scorer (the Gate C review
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
| **Run 4 (official, above)** | final engine: prompts cleaned, scorer and sandbox fixed | 9/10 | 14/15 | 10/10 | 86.3 s | 432.2 s | 7 | 0.0677 USD |

- Until the Gate C review, the model prompts carried example values from the Sensor Hero Case (e.g. 71.4 °C,
  85.0 °C, a near-complete Q01 script). Runs before run 3 are therefore not clean measurements; they are kept for
  the record. A test now blocks Hero Case and DABStep names from every prompt and schema.
- Accuracy KPI: the plan's targets (at least 95% numeric accuracy, 100% verdicts) are **not met** on the final
  engine: run 4 has 14/15 numbers (93.3%) and 9/10 verdicts. Its misses: Q06 listed the failure-day removal
  WO-9048 as work done before the failure (right in only 2 of the 6 runs above: the workbook dates orders by day
  only, and the removal is dated the failure day), and Q09 gave the right verdict without the 5.0 G RMS vibration
  limit.
- Time KPI: the 20-45 s median target is **not met** on runs 1-4 (83-97 s); only the two A/B runs reached
  about 41 s. The speedup is still above 98% because the manual baseline is a business-plan assumption of 2 analyst
  hours per question, not a stopwatch measurement. Provider speed varies between runs (median output speed 297 vs
  244 tokens/s between the A/B high run and run 1).
- Why questions take over 60 s: the bounded repair loops. Real catches by the audit (a hard-coded peak instead of the
  computed one, a pre-failure window that included the failure day, climate data from the wrong hall), writer
  claims attached to the wrong figure, and code errors. Run 3's Q09 failed after 3 repairs, partly on a sandbox bug
  (pandas' date formatting imports `time` internally, which the sandbox refused); fixed after run 3.
- Harness limits: runs 3 and 4 were run in the foreground, a few questions per call, after the background run
  was stopped for low memory (other applications). One call is limited to 590 s. Run 4's Q09 was cut at 590 s
  without an answer; under a rule fixed before retrying (one retry, then counted as failed) it was run once more
  and finished in 432 s. Track B run 2's task 2697 was handled the same way (cut, then 510 s, wrong answer).
- Track B (DABStep): 15 tasks (10 published dev tasks, 5 with leaderboard-verified references), not the full
  benchmark. Run 2 (official, above, final engine): 7/15 (easy 6/8, hard 1/7), median 50.7 s. Run 1 (engine
  before D20 and the prompt clean-up, archived in `history/`): also 7/15, median 56.3 s; task 1753 passed only in
  run 2 and task 1871 only in run 1. Traceability counts answers whose numbers are linked to their source; it says
  nothing about whether the answer is right.
<!-- RUN-HISTORY:END -->
