# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T01:39:00+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `masked`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 2/2 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q01 | Supplier says the sensor broke because it was too hot. True? | needs_analyst_review | 247.08 **Over 60 s** (wall 247.18 s) | False | 0/3 | False | 8 |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | needs_analyst_review | 284.33 **Over 60 s** (wall 284.34 s) | False | 0/1 | False | 8 |

- Median agent time — 265.70 s.
- Median speedup vs manual — 96.3%. Baseline sources by question — 2 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 0/4 (0.0%).
- Verdicts correct — 0/10.
- Self-service proxy — 0/10 answered or correctly declined without clarification.
- Traceability — 0.0% of evaluated questions.
- External model calls — 16. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — n/a.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
