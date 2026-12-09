# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T03:18:22+00:00 to 2026-12-09T03:33:43+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 108.01 **Over 60 s** (wall 108.46 s) | True | 3/3 | True | 13 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 45.50 | True | 2/2 | True | 5 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | needs_analyst_review | 51.06 | False | 0/2 | False | 5 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 58.76 | True | 1/1 | True | 7 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 85.17 **Over 60 s** (wall 85.35 s) | True | 2/2 | True | 6 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 39.72 | False | 1/1 | True | 3 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 60.76 **Over 60 s** (wall 60.97 s) | True | 1/1 | True | 4 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 97.60 **Over 60 s** (wall 97.70 s) | True | 2/2 | True | 6 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | needs_analyst_review | 202.75 **Over 60 s** (wall 202.83 s) | False | 0/1 | False | 12 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 2.95 | True | 0/0 | True | 1 |

- Median agent time — 59.76 s.
- Median speedup vs manual — 99.2%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 12/15 (80.0%).
- Verdicts correct — 7/10.
- Self-service proxy — 8/10 answered or correctly declined without clarification.
- Traceability — 80.0% of evaluated questions.
- External model calls — 62. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.009194 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
