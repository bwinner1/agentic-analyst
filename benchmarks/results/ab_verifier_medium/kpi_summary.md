# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-08T08:47:03+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@medium`

Privacy level — `full`

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 38.80 | True | 3/3 | True | 5 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | out_of_coverage | 11.20 | False | 0/2 | True | 1 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 24.08 | True | 2/2 | True | 3 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 44.67 | True | 1/1 | True | 4 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 69.55 **Over 60 s** (wall 69.66 s) | True | 2/2 | True | 4 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 71.88 **Over 60 s** (wall 71.99 s) | True | 1/1 | True | 6 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 47.97 | True | 1/1 | True | 5 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 36.43 | True | 2/2 | True | 4 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 113.04 **Over 60 s** (wall 113.22 s) | True | 1/1 | True | 7 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 2.99 | True | 0/0 | True | 1 |

- Median agent time — 41.73 s.
- Median speedup vs manual — 99.4%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../manual_baseline_template.csv)
- Numeric accuracy — 13/15 (86.7%).
- Verdicts correct — 9/10.
- Self-service proxy — 9/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 40. Local inference — no.
- Estimated local cost per answer — n/a.
- Measured API cost per answer — 0.005066 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
