# KPI Summary — Agentic Analyst

Sensor Hero Case and public benchmark results.

<!-- TRACK-A:START -->
## Sensor Hero Case (Track A)

Run date (UTC) — 2026-12-09T02:21:51+00:00

Backend and model@effort by agent — planner `openrouter:qwen/qwen4-35b-a3b@low`, extractor `openrouter:qwen/qwen4-35b-a3b@low`, coder `openrouter:qwen/qwen4-35b-a3b@low`, verifier `openrouter:qwen/qwen4-35b-a3b@high`

Privacy level — `masked`

Completed 1/1 selected questions from the 10-question suite.

| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |
| --- | --- | --- | ---: | --- | --- | --- | ---: |
| Q09 | If overheating didn't kill sensor S-402, what other evidence in our files [...] | needs_analyst_review | 324.32 **Over 60 s** (wall 324.46 s) | False | 0/1 | False | 11 |

- Median agent time — 324.32 s.
- Median speedup vs manual — 95.5%. Baseline sources by question — 1 business-plan assumption (2 analyst hours). [Manual baseline template](../../../../../aa-base/benchmarks/manual_baseline_template.csv)
- Numeric accuracy — 0/1 (0.0%).
- Verdicts correct — 0/10.
- Self-service proxy — 0/10 answered or correctly declined without clarification.
- Traceability — 0.0% of evaluated questions.
- External model calls — 11. Local inference — no.
- Estimated local cost per answer — n/a.
- Estimated API cost per answer (tokens at list price) — n/a.
<!-- TRACK-A:END -->

<!-- TRACK-B:START -->
<!-- TRACK-B:END -->
