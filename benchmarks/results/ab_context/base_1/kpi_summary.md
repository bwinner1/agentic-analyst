# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T01:29:43+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `masked`

Completed 2/2 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | needs_analyst_review | 304.49 **Over 60 s** (wall 304.57 s) | False | 0/3 | False | 9 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 243.98 **Over 60 s** (wall 244.37 s) | True | 1/1 | True | 9 |

- Median agent time — 274.23 s.
- Median speedup vs manual — 96.2%. Baseline sources by question — 2 business-plan assumption (2 analyst hours). [Manual baseline template](../../../../../aa-base/benchmarks/manual_baseline_template.csv)
- Numeric accuracy — 1/4 (25.0%).
- Verdicts correct — 1/10.
- Self-service proxy — 1/10 answered or correctly declined without clarification.
- Traceability — 50.0% of evaluated questions.
- External model calls — 18. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.031379 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
