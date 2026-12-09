# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T03:01:59+00:00 to 2026-12-09T03:06:46+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | needs_analyst_review | 111.04 **Over 60 s** (wall 111.12 s) | False | 0/3 | False | 12 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 15.99 | True | 2/2 | True | 3 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 17.54 | True | 2/2 | True | 3 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 50.52 | True | 1/1 | True | 4 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 33.43 | True | 2/2 | True | 4 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 81.81 **Over 60 s** (wall 81.97 s) | True | 1/1 | True | 6 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 24.59 | True | 1/1 | True | 3 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 17.24 | True | 2/2 | True | 3 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 93.49 **Over 60 s** (wall 93.77 s) | True | 1/1 | True | 8 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 1.93 | True | 0/0 | True | 1 |

- Median agent time — 29.01 s.
- Median speedup vs manual — 99.6%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 12/15 (80.0%).
- Verdicts correct — 9/10.
- Self-service proxy — 9/10 answered or correctly declined without clarification.
- Traceability — 90.0% of evaluated questions.
- External model calls — 47. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.007026 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
