# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T02:15:00+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `masked`

Document fact sheets — on (each document read once for all its facts, cached)

Completed 1/1 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | answered | 164.41 **Over 60 s** (wall 164.87 s) | True | 1/1 | True | 12 |

- Median agent time — 164.41 s.
- Median speedup vs manual — 97.7%. Baseline sources by question — 1 business-plan assumption (2 analyst hours). [Manual baseline template](../../../manual_baseline_template.csv)
- Numeric accuracy — 1/1 (100.0%).
- Verdicts correct — 1/10.
- Self-service proxy — 1/10 answered or correctly declined without clarification.
- Traceability — 100.0% of evaluated questions.
- External model calls — 12. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — 0.032729 USD.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
