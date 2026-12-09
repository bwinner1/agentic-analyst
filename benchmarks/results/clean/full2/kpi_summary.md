# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T07:17:56+00:00 to 2026-12-09T07:21:36+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 42.09 | True | 3/3 | True | 5 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 28.74 | True | 2/2 | True | 3 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 33.26 | True | 2/2 | True | 4 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 60.85 **Over 60 s** (wall 61.05 s) | True | 1/1 | True | 6 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 79.95 **Over 60 s** (wall 80.10 s) | True | 2/2 | True | 6 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | needs_analyst_review | 136.52 **Over 60 s** (wall 136.61 s) | False | 0/1 | False | 7 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 24.37 | True | 1/1 | True | 3 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 31.07 | True | 2/2 | True | 3 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 101.25 **Over 60 s** (wall 101.47 s) | True | 1/1 | True | 6 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 2.80 | True | 0/0 | True | 1 |

- Median agent time — 37.68 s.
- Median speedup vs manual — 99.5%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 14/15 (93.3%).
- Verdicts correct — 9/10.
- Self-service proxy — 9/10 answered or correctly declined without clarification.
- Traceability — 90.0% of evaluated questions.
- External model calls — 44. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.006409 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
