# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T07:24:05+00:00 to 2026-12-09T07:31:30+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `masked`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 148.90 **Over 60 s** (wall 149.23 s) | True | 3/3 | True | 11 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 35.71 | True | 2/2 | True | 4 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 21.61 | True | 2/2 | True | 3 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 50.63 | True | 1/1 | True | 4 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 70.62 **Over 60 s** (wall 71.03 s) | True | 2/2 | True | 4 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 92.15 **Over 60 s** (wall 92.32 s) | True | 1/1 | True | 6 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 104.21 **Over 60 s** (wall 104.35 s) | True | 1/1 | True | 6 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 29.43 | True | 2/2 | True | 3 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 257.94 **Over 60 s** (wall 258.21 s) | True | 1/1 | True | 12 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 7.39 | True | 0/0 | True | 1 |

- Median agent time — 60.62 s.
- Median speedup vs manual — 99.2%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 15/15 (100.0%).
- Verdicts correct — 10/10.
- Self-service proxy — 10/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 54. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.010898 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
