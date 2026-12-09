# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T02:48:14+00:00 to 2026-12-09T02:54:39+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 66.18 **Over 60 s** (wall 66.44 s) | True | 3/3 | True | 6 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 47.60 | True | 2/2 | True | 6 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 25.76 | True | 2/2 | True | 4 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 73.21 **Over 60 s** (wall 73.46 s) | True | 1/1 | True | 4 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 31.45 | True | 2/2 | True | 3 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | needs_analyst_review | 101.81 **Over 60 s** (wall 101.82 s) | False | 0/1 | False | 8 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 33.53 | True | 1/1 | True | 3 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 28.18 | True | 2/2 | True | 3 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | needs_analyst_review | 195.05 **Over 60 s** (wall 195.06 s) | False | 0/1 | False | 11 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 2.17 | True | 0/0 | True | 1 |

- Median agent time — 40.56 s.
- Median speedup vs manual — 99.4%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../../../../aa-base/benchmarks/manual_baseline_template.csv)
- Numeric accuracy — 13/15 (86.7%).
- Verdicts correct — 8/10.
- Self-service proxy — 8/10 answered or correctly declined without clarification.
- Traceability — 80.0% of evaluated questions.
- External model calls — 49. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.004544 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
