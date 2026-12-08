# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-08T14:26:51+00:00 to 2026-12-08T14:28:47+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@medium`

Privacy level — `full`

Completed 4/10 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q03 | What were the average and peak temperatures of sensor S-402 between [...] | answered | 51.41 | True | 2/2 | True | 6 |
| Q04 | Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which [...] | answered | 98.05 **Over 60 s** (wall 98.24 s) | True | 1/1 | True | 5 |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 149.38 **Over 60 s** (wall 149.81 s) | True | 3/3 | True | 7 |
| Q02 | What is the maximum continuous operating temperature for the S-400 series [...] | answered | 49.18 | True | 2/2 | True | 6 |

- Median agent time — 74.73 s.
- Median speedup vs manual — 99.0%. Baseline sources by question — 4 business-plan assumption (2 analyst hours). [Manual baseline template](../../manual_baseline_template.csv)
- Numeric accuracy — 8/8 (100.0%).
- Verdicts correct — 4/10.
- Self-service proxy — 4/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 24. Local inference — no.
- Estimated local cost per answer — n/a.
- Measured API cost per answer — 0.007089 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
