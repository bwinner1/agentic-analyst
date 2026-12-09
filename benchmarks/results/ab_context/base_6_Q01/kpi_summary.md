# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T02:18:28+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `masked`

Completed 1/1 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | needs_analyst_review | 129.38 **Over 60 s** (wall 129.49 s) | False | 0/3 | False | 9 |

- Median agent time — 129.38 s.
- Median speedup vs manual — 98.2%. Baseline sources by question — 1 business-plan assumption (2 analyst hours). [Manual baseline template](../../../../../aa-base/benchmarks/manual_baseline_template.csv)
- Numeric accuracy — 0/3 (0.0%).
- Verdicts correct — 0/10.
- Self-service proxy — 0/10 answered or correctly declined without clarification.
- Traceability — 0.0% of evaluated questions.
- External model calls — 9. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — n/a.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
