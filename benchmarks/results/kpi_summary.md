# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-08T15:32:03+00:00 to 2026-12-08T15:42:53+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 98.40 **Over 60 s** (wall 98.70 s) | True | 3/3 | True | 6 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 83.80 **Over 60 s** (wall 83.99 s) | True | 2/2 | True | 7 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 51.32 | True | 2/2 | True | 4 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 69.14 **Over 60 s** (wall 69.50 s) | True | 1/1 | True | 5 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 117.58 **Over 60 s** (wall 117.73 s) | True | 2/2 | True | 6 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 196.14 **Over 60 s** (wall 196.29 s) | True | 1/1 | True | 9 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 26.36 | True | 1/1 | True | 3 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 79.10 **Over 60 s** (wall 79.17 s) | True | 2/2 | True | 4 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 280.15 **Over 60 s** (wall 280.55 s) | True | 1/1 | True | 9 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 4.55 | True | 0/0 | True | 1 |

- Median agent time — 81.45 s.
- Median speedup vs manual — 98.9%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../manual_baseline_template.csv)
- Numeric accuracy — 15/15 (100.0%).
- Verdicts correct — 10/10.
- Self-service proxy — 10/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 54. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.011041 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
## Public Benchmark Validation (DABStep)

DABStep is a benchmark from Adyen and Hugging Face that uses a payments CSV, JSON fee rules, a manual and supporting files. [DABStep dataset](https://huggingface.co/datasets/adyen/DABstep)

This small sample uses the official scorer. It is an independent evaluation of selected tasks.

Run date (UTC) — 2026-12-08T15:54:08+00:00 to 2026-12-08T16:14:51+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 15/15 selected tasks. References used — 10 published dev gold and 5 leaderboard-verified. For each non-dev task, we used the most frequent exact answer marked correct in at least two distinct submissions from the 25 largest available score files.

Dev sanity check — 3/3 distinct leaderboard-verified dev answers agree with dev gold.

- Accuracy overall — 9/15 (60.0%).
- Accuracy easy — 7/8 (87.5%).
- Accuracy hard — 2/7 (28.6%).
- Agent time — median 60.98 s, p90 203.86 s.
- Traceability — 93.3% of evaluated tasks.
- External model calls — 74.

| Task | Difficulty | Reference | Status | Agent s | Passed | Traceable | External calls |
| --- | --- | --- | --- | ---: | --- | --- | ---: |
| 5 | easy | dev_gold | answered | 41.36 | True | True | 3 |
| 49 | easy | dev_gold | answered | 28.55 | False | True | 3 |
| 70 | easy | dev_gold | answered | 98.20 | True | True | 5 |
| 1273 | hard | dev_gold | answered | 73.58 | False | True | 4 |
| 1305 | hard | dev_gold | answered | 60.98 | False | True | 5 |
| 1464 | hard | dev_gold | answered | 85.27 | False | True | 5 |
| 1681 | hard | dev_gold | answered | 291.22 | True | True | 9 |
| 1753 | hard | dev_gold | needs_analyst_review | 212.82 | False | False | 8 |
| 1871 | hard | dev_gold | answered | 119.08 | True | True | 6 |
| 2697 | hard | dev_gold | answered | 190.42 | False | True | 10 |
| 1 | easy | leaderboard_verified (19 submissions) | answered | 11.91 | True | True | 3 |
| 2 | easy | leaderboard_verified (16 submissions) | answered | 19.09 | True | True | 3 |
| 3 | easy | leaderboard_verified (16 submissions) | answered | 14.71 | True | True | 3 |
| 4 | easy | leaderboard_verified (16 submissions) | answered | 27.33 | True | True | 4 |
| 6 | easy | leaderboard_verified (13 submissions) | answered | 22.01 | True | True | 3 |
<!-- TRACK-B:END -->

<!-- PRIVACY:START -->
## Local Privacy Check (REAL)

2026-12-08T17:31:49+00:00 UTC · `http://127.0.0.1:11434/v1` · `gemma4:e2b`

Status `answered`. External network calls 0. LLM calls 5. Wall time 3905.24 s. Socket-level check: 4 connections opened by the analyst process during the question, 0 to a non-local address (audit hook on socket.connect; the sandboxed analysis process has no network imports). Check passed. This counts connections made by this machine's analyst process; it is not a packet capture of the whole machine.
<!-- PRIVACY:END -->

<!-- RUN-HISTORY:START -->
## Run History and Variance

Every Track A run made today, newest last; run 6 is the official result reported above. Verdicts are re-scored with
the current scorer (the Gate C review tightened it: a verdict also needs the right status and strings; a
contradiction in the code's verdict, the badge or the headline's leading YES/NO fails it; Q06 must state the count
"1 work order/job" before the failure, in digits or in words (D49), as the plan's expected answer is WO-9041 only;
numbers count only on an answered run; a decline is traceable only where declining was right).
Archived runs are under `history/`. The context-depth runs of 9 Dec are under `clean/`; the baseline engine's
repetitions that day are under `ab_track_a/` (`base_*`) and `ab_context/` (`base_*`, 'masked').

| Run | Engine | Verdicts | Numbers | Traceable | Median | Max | Over 60 s | Estimated API cost (10 questions, list price) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A/B, verifier high | before D20; prompts held Hero Case examples | 9/10 | 15/15 | 10/10 | 40.8 s | 264.3 s | 3 | 0.0878 USD |
| A/B, verifier medium | same | 8/10 | 13/15 | 9/10 | 41.7 s | 113.0 s | 3 | 0.0418 USD |
| Run 1 | before D20; prompts held Hero Case examples | 10/10 | 15/15 | 10/10 | 90.5 s | 139.9 s | 7 | 0.0704 USD |
| Run 2 | D20; prompts held Hero Case examples | 9/10 | 15/15 | 10/10 | 83.2 s | 407.1 s | 6 | 0.0845 USD |
| Run 3 | prompts cleaned (D24) | 9/10 | 14/15 | 9/10 | 97.1 s | 316.5 s | 9 | 0.0787 USD |
| Run 4 | Gate C engine: prompts cleaned, scorer and sandbox fixed | 9/10 | 14/15 | 10/10 | 86.3 s | 432.2 s | 7 | 0.0677 USD |
| Run 5 | run 4 + D33 (fast-provider routing, before-event and root-cause rules; their examples echoed Q06/Q09) | 10/10 | 15/15 | 10/10 | 74.7 s | 320.4 s | 7 | 0.1058 USD |
| Speed arm, verifier medium (partial) | D33 engine, `--effort verifier=medium` | 4/4 run | 8/8 run | 4/4 run | n/a (4 of 10 run) | 149.4 s | 2 | 0.0284 USD (4 questions) |
| **Run 6 (official, above)** | final engine: run 5 with neutral rule wording (D36) | 10/10 | 15/15 | 10/10 | 81.4 s | 280.1 s | 7 | 0.1000 USD |
| Context depth, rep 1 (9 Dec) | run 6 + fact sheets, two tiers, two drafts (D46-D49) | 10/10 | 15/15 | 10/10 | 51.7 s | 89.8 s | 4 | 0.0625 USD |
| Context depth, rep 2 (9 Dec) | same | 9/10 | 14/15 | 9/10 | 37.7 s | 136.5 s | 4 | 0.0644 USD |
| Context depth, 'masked' (9 Dec) | same, privacy 'masked' (the app's default) | 10/10 | 15/15 | 10/10 | 60.6 s | 257.9 s | 5 | 0.0986 USD |

- Context depth (D49): the engine in agentic-import since 9 Dec. Run 6 above was made with the engine before it.
  - Baseline: the engine before it, repeated six times the same day at 'full', scored 52/60, median 47.8 s (41.9 s
    in the last two repetitions). Provider speed that day was faster than in run 6.
  - Normal questions (all but Q01 and Q09): median 41.9 s on the new engine and 40.5 s on the old one.
  - Hard questions Q01 and Q09 at 'masked': 6/6 over three repetitions (median 139 s), against 6/15 (median
    209 s) for the old engine.
  - Two repetitions are a small sample.

- Until the Gate C review, the model prompts carried example values from the Sensor Hero Case (e.g. 71.4 °C,
  85.0 °C, a near-complete Q01 script). Runs before run 3 are therefore not clean measurements; they are kept for
  the record. A test now blocks Hero Case and DABStep names from every prompt and schema.
- Accuracy KPI: met on the final engine. Run 6 has 15/15 numbers and 10/10 verdicts, as did run 5. Run 4 (9/10, 14/15) missed Q06,
  which listed the failure-day removal WO-9048 as work done before the failure (right in only 2 of the 6 runs before
  run 5: the workbook dates orders by day only), and Q09's 5.0 G RMS vibration limit. D33 added two generic rules
  for these failure types, with no Hero Case value in them: a day-only record on an event's own day, or one that
  describes the event itself, is not "before" it; and a why-question compares each named cause with every limit its
  specification documents state. The Gate C round-4 review found the examples in that wording too close to Q06 and
  Q09 (no answer leaked), so D36 made it neutral and run 6 re-measured on that engine. A run of 10 questions is a
  small sample. Q06 was right in 4 of 8 runs overall, including both runs with the new rule.
- Time KPI: the 20-45 s median target is **not met** (run 6: 81.4 s; run 5: 74.7 s; runs 1-4: 83-97 s; only the two A/B runs, whose
  prompts still held Hero Case examples, reached about 41 s). The user accepted this on 2026-12-08: accuracy is
  measurable and 75 s is fast enough. So the high-effort verifier stays the default. The speedup is still 99%,
  but the manual baseline is a business-plan assumption of 2 analyst hours per question, not a stopwatch time.
  A clean single pass costs about planner 11 s + documents 5 s + code 18 s + verifier 33 s (median calls in run 5).
  D33 routes OpenRouter calls to the fastest provider and leaves out 4-bit ones (`OPENROUTER_PROVIDER_SORT`,
  `OPENROUTER_QUANTIZATIONS`). Output speed had varied from 162 to 297 tokens/s between runs as OpenRouter
  balanced 11 providers by price.
- Costs are estimates: tokens times one list price for the model (0.06 / 0.36 USD per million prompt / completion
  tokens), whatever provider served the call. Providers charge 0.03-0.12 / 0.18-0.72. Venice, which served most
  calls after D33, charges 0.04 / 0.30. Runs 5 and 6 cost more than run 4 because they used more tokens (prompt /
  completion: run 4 207k / 154k, run 5 292k / 245k, run 6 263k / 234k), mainly on Q01 and Q09 in run 5 and on
  Q06 and Q09 in run 6.
- The verifier=medium speed arm was stopped after 4 of 10 questions by the user's decision above, not by its
  results. Its first Q01 and Q02 attempts failed during a Wi-Fi outage on this laptop (Windows WLAN log:
  disconnected 14:54:40, reconnected 15:26:01 local time). Each got one re-run, and the failed attempts are kept
  in `speed_verifier_medium/failed_attempts_wifi_outage/`.
- Why questions take over 60 s: the bounded repair loops. They catch real errors in the audit (a hard-coded peak
  instead of the computed one, a pre-failure window that included the failure day, climate data from the wrong
  hall), writer claims attached to the wrong figure, and code errors.
- Harness limits: runs 3-6 ran in the foreground, a few questions per call, after the background run was stopped
  for low memory (other applications). One call is limited to about 590 s. A question cut at that limit without an
  answer gets one retry, then counts as failed (rule fixed before the first retry). Run 4's Q09 was cut and
  finished on its retry in 432 s. Task 2697 was cut once in Track B run 2 (then 510 s, wrong) and once in run 3
  (then 438 s, not verified).
- Track B (DABStep): 15 tasks (10 published dev tasks, 5 with leaderboard-verified references), not the full
  benchmark. Traceability counts answers whose numbers are linked to their source; it says nothing about whether
  the answer is right.

| Track B run | Engine | Accuracy | Easy | Hard | Median | Wrong answers shown | Withheld for analyst review | Estimated API cost (list price) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Run 1 | before D20 and the prompt clean-up | 7/15 | 6/8 | 1/7 | 56.3 s | 5 | 3 | 0.1525 USD |
| Run 2 | Gate C engine | 7/15 | 6/8 | 1/7 | 50.7 s | 8 | 0 | 0.1206 USD |
| Run 3 | D33 engine | 5/15 | 5/8 | 0/7 | 57.4 s | 5 | 4 (+1 false decline) | 0.1470 USD |
| **Run 4 (official, above)** | final engine (D36 wording) | 9/15 | 7/8 | 2/7 | 61.0 s | 5 | 1 | 0.1354 USD |
| Context depth (9 Dec, `clean/dabstep/`) | run 4 + fact sheets, two tiers, two drafts (D46-D49) | 9/15 | 6/8 | 3/7 | 44.6 s | 3 | 3 | 0.1520 USD |

- Context depth against run 4, task by task:
  - gained: the hard tasks 1273 and 1464;
  - lost: the easy task 70 and the hard task 1681, both withheld;
  - 1753 went from withheld to a wrong answer shown, and 2697 from a wrong answer shown to withheld.
  - This is one run of 15 tasks, and the four runs before it scored 5-9.

- Track B run 4 is the official result, as fixed in D36 before it ran. The same 15 tasks scored 7, 7, 5 and 9
  in four runs, so one run of 15 tasks shows a run-to-run spread of several tasks. No task was cut at the time
  limit in run 4.
- Track B run 3 against run 2, task by task:
  - Lost task 1: the planner wrote steps that load `payments.csv` but selected no source and planned a decline
    (answered correctly again in run 4).
  - Lost task 1753: the code writer hit its 16,000-token reply limit (held for review in run 4).
  - Tasks 49, 70 and 2697: answered wrongly in run 2; in run 3 they stopped at the code limit or the fact-check
    and were withheld for analyst review.
  - The task 1753 failure showed that the screen said "the model service did not respond" for every model error.
    It now says the model gave no usable reply (unreachable, cut off or malformed), with the details in the
    proof section.
- Local privacy check (above), on the final engine with the local model `gemma4:e2b` on Q03: status `answered`,
  0 external calls, 5 model calls, 4 connections, all local.
  - The first attempt was cut at the 585 s limit with 2.2 GB of RAM free (the model needs about 6 GB beyond the
    GPU). The model was unloaded, and its one retry under the fixed rule is the result above.
  - Its wall time of 3,905 s includes 42 minutes in which the laptop was asleep (Windows Kernel-Power event 42 at
    17:45:38, wake at 18:27:45 local time). The rest is slow CPU inference with little free memory. The check
    measures where connections go, not speed or answer quality.
  - Earlier checks: on the D33 engine, 0 external calls, but the small model's code failed the sandbox check
    (`exit` is not allowed) and never reached verification. On the D20 engine, `answered`. Both archived in
    `history/`.
- Presentation charts: `figures/` (made by `benchmarks/make_figures.py` from these result files, with
  `figure_data.csv` as the table view). Since 9 Dec they show the current engine (context depth, D49): Track A from
  `clean/full1` and `clean/full2`, DABStep run 5 from `clean/dabstep`. `06_before_after.png` compares it with the
  engine before it. The privacy tile is still the check of 8 Dec, made on the engine before context depth.
  `07_sandbox_security.png`: the sandbox red team (`benchmarks/sandbox_redteam.py`, `sandbox_redteam.json`): 8
  attacks a faulty or manipulated script could try, with no sandbox (all work), against each layer alone
  (static check 5/8 blocked, Python guards 8/8, Windows AppContainer 8/8) and in the full sandbox (8/8).
  A mock local-model check of the current engine (9 Dec, `clean/privacy_mock/`): 5 connections, 0 non-local,
  including reading both PDFs into fact sheets.
  `01_time_vs_manual.png` compares with the manager's waiting time today, 1-4 weeks per request (Sigma
  survey, cited in the business plan). The speedup KPI above compares with the analyst's own work (2 hours).
  `08_cost_per_answer.png`: what the cloud API billed on 9 Dec (`api_spend.json`: US$0.71 for 49 answers,
  measured) and the three hosting estimates (`benchmarks/cost_assumptions.csv`: CHF 1.50 / 3.22 / 5.14), each bar
  split into hardware and setup (over 3 years), power and upkeep, or rent, with the amounts and the yearly total.
  At 3,360 questions a year these are almost all fixed costs: one more answer adds only about 45 s of GPU power.
  No option is singled out. In 01 and 08 a bar too short to see at the chart's scale is drawn 4 px wide, with its value as label.
  `09_benchmarks.png`: one bar per benchmark, no run picked for its result. Hero Case: both clean runs of the
  current engine (19/20); DABStep: run 5, the current engine's only run (9/15); Batu's discussion benchmark: his
  8 Dec run (138/142), counts in `discuss_bench.json` (taken from the deck; the run's answers are not in the repo).
<!-- RUN-HISTORY:END -->
