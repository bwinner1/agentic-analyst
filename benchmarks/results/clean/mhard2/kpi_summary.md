# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T07:26:52+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `masked`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 2/2 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | answered | 42.09 | True | 3/3 | True | 6 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 129.34 **Over 60 s** (wall 129.59 s) | True | 1/1 | True | 7 |

- Median agent time — 85.71 s.
- Median speedup vs manual — 98.8%. Baseline sources by question — 2 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 4/4 (100.0%).
- Verdicts correct — 2/10.
- Self-service proxy — 2/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 13. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.013087 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
