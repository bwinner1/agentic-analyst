# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T04:20:10+00:00 to 2026-12-09T04:25:09+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `full`

Completed 10/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 43.23 | True | 3/3 | True | 5 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | needs_analyst_review | 102.94 **Over 60 s** (wall 102.94 s) | False | 0/2 | False | 10 |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 32.34 | True | 2/2 | True | 4 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | needs_analyst_review | 65.80 **Over 60 s** (wall 65.87 s) | False | 0/1 | False | 9 |
| Q05 | Was Hall 3 unusually hot on the day sensor S-402 reached its highest [...] | answered | 24.26 | False | 2/2 | True | 3 |
| Q06 | What maintenance work happened on sensor S-402 in the 72 hours before it [...] | answered | 56.05 | True | 1/1 | True | 7 |
| Q07 | Which day in September had the highest average temperature across all three [...] | answered | 18.33 | True | 1/1 | True | 3 |
| Q08 | How many total maintenance work orders were logged for Hall 3 in September, [...] | answered | 40.65 | True | 2/2 | True | 5 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | needs_analyst_review | 126.00 **Over 60 s** (wall 126.01 s) | False | 0/1 | False | 9 |
| Q10 | What was sensor S-402's peak temperature in October 2026? | out_of_coverage | 2.15 | True | 0/0 | True | 1 |

- Median agent time — 41.94 s.
- Median speedup vs manual — 99.4%. Baseline sources by question — 10 business-plan assumption (2 analyst hours). [Manual baseline template](../../../../../aa-base/benchmarks/manual_baseline_template.csv)
- Numeric accuracy — 11/15 (73.3%).
- Verdicts correct — 6/10.
- Self-service proxy — 7/10 answered or correctly declined without clarification.
- Traceability — 70.0% of evaluated questions.
- External model calls — 56. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.006075 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
