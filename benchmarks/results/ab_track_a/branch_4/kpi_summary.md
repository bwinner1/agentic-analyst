# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T03:49:05+00:00 to 2026-12-09T03:56:33+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 137.19 **Over 60 s** (wall 137.51 s) | True | 3/3 | True | 11 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 90.87 **Over 60 s** (wall 90.99 s) | True | 2/2 | True | 5 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 74.26 **Over 60 s** (wall 74.35 s) | True | 2/2 | True | 6 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 39.90 | True | 1/1 | True | 4 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 71.79 **Over 60 s** (wall 71.93 s) | True | 2/2 | True | 4 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 101.75 **Over 60 s** (wall 102.02 s) | False | 1/1 | True | 5 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 54.70 | True | 1/1 | True | 6 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 31.65 | True | 2/2 | True | 3 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 266.52 **Over 60 s** (wall 266.81 s) | True | 1/1 | True | 10 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 3.94 | True | 0/0 | True | 1 |

- Median agent time — 73.02 s.
- Median speedup vs manual — 99.0%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 15/15 (100.0%).
- Verdicts correct — 9/10.
- Self-service proxy — 10/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 55. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.011263 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
