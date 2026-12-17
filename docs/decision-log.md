# Decision log (autonomous choices by Claude) — for the Gemini Neon audit at Review Gate C

Each entry: decision · why · source it rests on (plan section / transcript / measurement) · status.
The reviewer should flag any entry that rests on a rule Claude invented rather than on the plan, the transcript,
the code's contracts or a measurement.

## Phase 3 / Gate B
D1. Check Gate: every number in title/summary/action must equal a verified claim's number (value, sign, percent),
    or restate a question number with the same unit; dates must match part by part; a claim holds exactly one
    number or date (also for text claims); the tokenizer fails closed (any visible digit is checked).
    Why: plan non-negotiable "100% code-computed numbers verified by the Check Gate"; Gate B rounds 1-4.
D2. OVERRULED REVIEWER: `final_answer` and `verdict` stay allowed claim source keys.
    Why: they are code-computed values like any other; the real risk (one claim backing several numbers) is
    closed by D1's one-figure-per-claim rule. Rests on: plan's definition of computed_values / final_answer.
D3. OVERRULED REVIEWER: a computed YES/NO does not constrain the verdict badge; only CONFIRMED/REJECTED/
    INCONCLUSIVE do. Why: "Did any sensor exceed?" YES = SPEC EXCEEDED, "Is it within spec?" YES = WITHIN SPEC, so
    polarity depends on the question; the model audit's verdict_logic check judges it.
D4. Identifiers (upper-case codes S-402, WO-9041), file names and entity names (record labels like Hall_3, and
    capitalized 'Word N' names from the question/documents, not led by function or quantity words, not followed by
    a unit) are not quantities. Why: honest answers name sensors/lines; without this every answer fails Gate 1.
D5. Code-repair budget (3) is per run, not per audit loop; effort escalates to high from the run's 2nd repair.
    Rests on: plan "bounded loops (3 code retries, 2 verify loops), effort escalation high from 2nd repair".
D6. A chart is returned only for an answered run. Why: a chart from a run that failed the gates is unverified
    evidence shown to a manager.
D7. A clarifying question whose numbers/dates are not in the question or catalog is replaced by a plain one.
    Why: non-negotiable "no unchecked numbers" extended to the only other model-written text a manager sees.
D8. Cloud runs show measured API cost (USD) or "n/a", never the local CHF estimate. Why: honesty of the cost KPI.

## Phase 4
D9. In the cloud, the analyst agents keep their own default model (qwen/qwen4-35b-a3b) instead of the sidebar's
    import-agent model, unless the manager types another one; on a local server they use the sidebar model.
    Why: measured — the sidebar default (a free nemotron model) wrongly declined Q01 as out of coverage in the live
    UI check; qwen answered correctly in every run.
D10. Streamlit is bound to 127.0.0.1 via .streamlit/config.toml. Why: measured — it listened on LAN and external
    addresses; privacy non-negotiable.

## Phase 5
D11. Heavy background jobs run one at a time after a low-memory kill (Codex worker, then the Ollama run).
    Why: measured — both were killed at low RAM; user said to decide.
D12. A reply cut off by the token cap (finish_reason "length") is asked again once per step at a lower effort
    (high -> medium -> low); the step-down is recorded in the new AuditRecord.model_notes (with format/effort
    step-downs, which were recorded on the client but never surfaced before). Why: measured — Track A Q09, the
    verifier at high effort spent all 16,000 tokens reasoning on its 2nd pass and the run failed. Rests on: plan
    "bounded loops", llm.py's existing step-down-on-rejection pattern; the gates still check whatever comes back.
D13. Coder prompt states pandas 3 frequency aliases ("h" not "1H") and resample(on="time"). Why: measured — two
    of Q09's three code attempts failed on exactly these. Environment fact, not question-specific.
D14. Verifier default effort stays HIGH (plan §4 default). The plan says both "verifier reasoning_effort high" and
    "target 20-45 s per question; inspect any question > 60 s". A/B Track A on identical code
    (benchmarks/results/ab_verifier_high|medium): high = median 40.8 s, mean 76.5 s, max 264 s, verdicts 10/10,
    numbers 15/15, traceable 10/10, USD 0.088; medium = median 41.7 s, mean 46.1 s, max 113 s, verdicts 9/10,
    numbers 13/15, traceable 10/10, USD 0.042. High meets the median target with the best accuracy, so the plan
    default holds; medium (--effort verifier=medium) is documented as the speed/cost option.
    CORRECTED after Neon's review (d14_review.md): my first version said all slow loops "caught real errors, not
    waste" and quoted examples from other runs — wrong. Classified from the traces of both verifier=high runs:
    real audit catches = 5 (official Q02 hard-coded peak 66.1 °C instead of computed 71.4 °C; Q06 window closed at
    bare midnight / 96 h window pulling in the failure-day removal WO-9048 — twice; Q09 climate not filtered to the
    sensor's hall / post-failure data — twice); wasted = 2 loops where the verifier returned no checks at all
    (A/B Q01 loop 0, Q09 loop 1); avoidable Gate 1 format failures = 4 (two figures in one claim — A/B Q02, Q06;
    a signed delta -2.6 written as "2.6 °C" below — official Q05; a made-up fact key — official Q04).
    The official run (benchmarks/results, after D15) has median 90.5 s, 10/10 verdicts, 15/15 numbers; it is the
    reported result. Neon: keep HIGH, do NOT re-roll unchanged code for a faster provider day (cherry-picking);
    re-run only after real code/prompt changes (see D20).
D15. The planner's "out_of_coverage" label is accepted only when the plan also selected no source; a plan that
    selects sources and asks questions of them goes on to the analysis. Why: measured — A/B medium arm Q02 (a
    documents-only question) was declined although the plan selected both documents with extraction tasks.
    Rests on: plan §6 step (line 277) "If plan.expected_verdict_type == out_of_coverage: verify against catalog date
    bounds; if truly outside available data, return out_of_coverage" — the old code declined on the label alone.
    The period rule stays decided by code; the "no source selected" case is Claude's reading of "truly outside
    available data" when no period is asked about.
D17. Track B: the DABStep document store and registry had been built inside the Codex sandbox (owner
    CodexSandboxOffline) and their files were unreadable for the normal user, so the first 3 tasks failed with
    PermissionError before any analysis ran. Those 3 rows were deleted and rerun on a fresh store (the locked
    folders were renamed *_codex_sandbox). Why: they measured the environment, not the agent. Every row now in
    dabstep_results.csv is a real agent attempt; no answered task was ever rerun.
D18. Track B runs in batches with a new generic --resume/--batch option (finished rows kept, errored rows rerun)
    after the background run was stopped by Claude Code's low-memory reaper (system-wide pressure: free RAM ~4.5 GB
    with the user's PowerPoint/Edge; measured runner setup peak 0.74 GB working set). Long tasks run one per
    invocation in the background so a reaper stop loses at most one task.
D19. Track B is reported as an untuned baseline: no prompt change was made between DABStep tasks, even after
    seeing task 49 (fraud ranked by count instead of the manual's volume-based fraud rate).
D20. DONE after Track B (DABStep final: 7/15, easy 6/8, hard 1/7, median 56 s, all on the pre-D20 engine): remove the two avoidable loop
    causes found in D14, generically: (a) a verifier reply without all five audit checks is re-asked as a format
    error inside the LLM call (pydantic validator) instead of costing a verify loop; (b) the coder saves a
    difference that the answer states with a direction word as a positive magnitude with the direction in the key
    name (margin_below_limit_c = 13.6), a signed delta only when the sign is the answer. Then archive the current
    official Track A run under benchmarks/results/history/ and re-run Track A once with verifier=high; report both
    runs. Rests on: plan Phase 5 step 3 "tighten prompts/schemas", Neon's d14 review ("re-run only if prompts/code
    are actually changed").
D21. verify_local_privacy.py gains an independent socket-level observer (Python audit hook on socket.connect in
    the analyst process); the check passes only if the engine's own counter is 0 AND no connection went to a
    non-loopback/non-private address AND at least one connection was seen (the local model was really used).
    The report states its scope (analyst process; the sandboxed analysis subprocess has no network imports; not a
    packet capture). Why: the engine's counter is URL-based (Worker 1b's own caveat); plan Gate C asks for
    "truthful privacy reporting".
D22. Track A run 2 (after D20, verifier=high) is the official result in benchmarks/results; run 1 is archived in
    benchmarks/results/history/20261208T0858Z_track_a_run1 and reported next to it. Run 2: 10/10 verdicts, 15/15
    numbers, 100% traceable, median 83.2 s (run 1 90.5 s; A/B high arm 40.8 s), 0 empty-audit loops (was 2 in the
    A/B). Remaining time sinks, all generic and caught by the bounded loops: writer mis-keyed claims (Q02, Q05,
    Q06 loop 1), audit catching hard-coded conclusions (Q06, Q09), Q09 three sandbox errors (format-string bug,
    blocked `import time`, shape mismatch) plus slow generations (coder calls of 97 s and 80 s) -> 407 s.
    No further re-runs: the 20-45 s median is not met on these runs and is reported as such (Neon d14: no
    re-rolling unchanged code).
D23. Real local privacy check (Ollama gemma4:e2b, the only local model installed; Quadro T1000 4 GB, 1.4 GB of
    the model in VRAM): Q01 timed out at 585 s (planner, extractor, coder ran; verifier unfinished), so Q03 was
    used: passed — 5 LLM calls, 0 external calls, 3 socket connections all local, 398 s. Its answer was not fully
    correct (window ended 13 Sep: mean 61.20 vs 61.15; badge CLAIM CONFIRMED instead of ANSWERED) — disclosed in
    the PRIVACY section; the check measures network behaviour, not local answer quality. Foreground run (no
    background job) because the model load itself is what creates the memory pressure.
    CORRECTION (Gate C): "reported next to it" and "reported as such" were intentions, not yet in kpi_summary.md
    when Neon read it. Now done in the RUN-HISTORY section of kpi_summary.md (D29).
D24. Gate C BLOCKING 1 — benchmark answers were in model-facing text: the coder's EXAMPLE was a near-complete Q01
    script (S-402 file, 85 °C limit fact, REJECTED logic); schema descriptions and prompts carried 71.4 °C,
    85.0, CHF 18,500, S402_sensor_datasheet.pdf, "NO - Supplier Claim Rejected", Q10's October-2026 period,
    Q05's 12 September date, Q01's question wording. Origin: the plan's own style examples (plan lines 304-305)
    copied into prompts in Phase 3. Fixed: neutral examples from another domain (pump P-100, bar, EUR, 2025),
    rules unchanged; the claim-title example now shows both polarities ("YES - Rated Pressure Exceeded" / "NO -
    Carrier Claim Rejected") so it does not hint at REJECTED. Regression test
    tests/test_analyst_prompts_no_benchmark_leak.py scans every prompt and the JSON schemas for Hero Case and
    DABStep names. Rests on: plan Gate C "no hardcoded answers" (overrides the illustrative example text).
    Consequence: every earlier Track A run (A/B arms, run 1, run 2) was made with leaked examples; all are archived
    and reported as such; Track A and Track B are re-run on the de-leaked engine (D29).
D25. Gate C BLOCKING 2 — privacy wording. PRIVACY_HELP (written for the importer) said masked/schema send
    "no file name" and only shapes; for the analyst, ticked documents are read by the model at masked, and computed
    results go to the writer model at every level (docs/analyst-agents.md already said so). Fixed the help text,
    added "Only a local model keeps everything on this machine or your company network" (is_local_url allows the
    private LAN), Home and server help likewise. Cloud badge: plan line 38 asks for a green badge for both
    variants; I deviate for the cloud variant (amber, "data goes to the cloud model", the ✓ kept only on
    "1-click local ready") because the transcript's checkmark means "data stays inside the company" (transcript
    line 17), which cloud mode does not satisfy. Local badge shows the call count only when the last run was local.
D26. Gate C IMPORTANT — scoring tightened (benchmarks/run_kpi_eval.py): (1) a verdict question also needs the
    right status and expected strings; (2) a contradiction anywhere in the structured verdict fields (code verdict,
    badge) or in the headline's leading YES/NO word fails the verdict — free headline text is not scanned for
    positive/negative words because correct answers like "Normal Conditions Confirmed" would fail; (3) Q06's
    reference adds stated = 1 pre-failure order (plan line 340: WO-9041 only), which must appear in the text the
    manager reads (title/summary/direct answer; any number there must be a verified claim), not in any computed
    value ("PUMP-L3: 1 orders" would have matched); (4) a decline counts as traceable only when declining was
    right. Re-scored archived runs (no model calls): run 1 10/10 (unchanged); run 2 9/10 (Q06); A/B high 9/10
    (Q06); A/B medium 8/10, traceable 9/10 (Q02 false decline). No other question changed, i.e. no false fails.
D27. Gate C IMPORTANT/MINOR — UI simplicity: Discuss page opens with the sidebar collapsed (Neon said plan §6
    requires it; it does not — done on the Discuss page only, as a simplicity call; other pages unchanged);
    sidebar caption names the model that answers questions; Home step 2 links to the question page (was the
    datasets page); "NotebookLM-style" removed from the button label (plan line 104 names NotebookLM as the
    design inspiration, not as user-facing text); proof and downloads hidden when a reply has no evidence;
    model_notes (effort downgrades) shown in the proof; markdown stripped from the banner headline; raw error text
    moved from the summary into the proof/audit (the summary says plainly what happened).
D28. Gate C MINOR — DABStep --resume refuses rows made with other settings (dabstep_run.json) and the summary
    shows the run date range; link-local addresses (169.254.x) no longer count as local in the privacy check;
    Streamlit floor raised to the tested version 1.68 (the exact minimum was not verified).
D29. Re-runs after D24-D28 (real engine changes, so not a re-roll — Neon d14): Track A run 3 is the official
    result; runs 1-2 archived under benchmarks/results/history with re-scores; Track B is re-run in full on the
    same engine (run 1 archived) so both tracks report the final engine. kpi_summary.md gets a RUN-HISTORY section.
D30. Track A run 3 (de-leaked engine; resumed in the foreground with a new generic --resume/--batch on
    run_kpi_eval after the low-memory reaper stopped the background run during Q05 — Q01-Q04 kept, re-scored from
    their saved responses, settings checked against each saved audit): 9/10 verdicts, 15/15 numbers, 90%
    traceable, median 97.1 s. Q06 now correct (excluded WO-9048 itself). Q09 needs_analyst_review: repair budget
    used by (a) `re` used without import (twice), (b) "import of 'time' is disabled" — a SANDBOX BUG: pandas'
    compiled Timestamp.strftime runs `import time` through the analysis code's builtins, so ordinary pandas code
    crashed (also hit Q09 in run 2), (c) a TypeError after a correct audit catch. Fixes: the runtime import guard
    lets `time` through (library lazy import; the caller cannot be identified — pandas passes a nameless globals
    dict, verified), the static check still refuses `import time` in analysis code; pd, np, plt, re, math, json
    are pre-bound in the analysis namespace (all already allowed). Regression tests: pandas strftime + re without
    import succeed; importer('os'/'socket', fake globals) still refused. Gate A covered the sandbox, so this goes
    to Neon in Gate C round 2. Plan basis: Phase 5 step 3 "inspect any question that fails ... tighten".
    Order: Gate C round 2 on code + current results first, then the final re-runs (Track A run 4, Track B run 2),
    so a further engine change does not force a third round of re-runs.
D31. Gate C round 2 (gateC2_review.md, FAIL on 1 BLOCKING) — all accepted after checking the code:
    BLOCKING: numbers were credited from internal document facts on a run that showed no number (run 3 Q09,
    needs_analyst_review). Numbers now count only on an answered run; run 3 re-scored in place from its saved
    responses: 14/15 (93.3%, below the plan's 95% target), 9/10 verdicts, 90% traceable. D26 and D30's "15/15"
    for run 3 were wrong. Q06 check (Neon: bare "1" anywhere could false-pass on "page 1" or a list "1.", and
    false-fail): now the narrative must state the count right before a word for the whole set ("1 work order",
    "only 1 maintenance job"; repairs/recalibrations do not count); other counts for another scope (2 orders in
    the month) are allowed. A narrative that never states the count still fails — accepted, disclosed. Re-scoring
    all archived runs gives the same verdicts as before (run 1 10/10, run 2 9/10, A/B high 9/10, A/B medium 8/10).
    Also: Q02 phrasing left in a schema example removed; leak test widened (planner clarification texts, AlpenSens,
    TempPro, 89.2/69.8/28.2, CHF, DABStep file names); the proof section shows for early errors (the summary points
    there); CONTRADICTS["REJECTED"] adds EXCEEDED; cloud note says "results ... and printed output"; local label
    "this machine or company network"; run-history cost column labelled as the 10-question total.
    D27 CORRECTION: plan line 397 does say "Sidebar (Collapsed by default)" — my search was case-sensitive and
    missed it; Neon was right. Discuss collapsed (done); the other pages stay as they were (Neon agrees).
D32. Final runs on the final engine (after D31; Neon round 2 agreed with the re-run plan), foreground, a few
    questions per call because of the low-memory reaper and 2-4 GB free RAM (other applications):
    Track A run 4 = official: 9/10 verdicts, 14/15 numbers (93.3%), 10/10 traceable, median 86.3 s, 0.0677 USD.
    Misses: Q06 counted the failure-day removal WO-9048 as pre-failure work (right in 2 of 6 runs overall: the
    workbook has day-only dates and the removal is dated the failure day), Q09 right verdict without the 5.0 G RMS
    limit. Track B run 2 = official: 7/15 (easy 6/8, hard 1/7), median 50.7 s (run 1 also 7/15; 1753 and 1871
    swapped). Rule for the 590 s per-call limit, fixed before any retry: a cut attempt (no answer) gets one retry,
    then counts as failed; used twice (Track A Q09 -> 432 s, right verdict; Track B 2697 -> 510 s, wrong).
    Both targets (95% numbers/100% verdicts; 20-45 s median) are reported as NOT met in the RUN-HISTORY section.
    Real local privacy check not repeated (free RAM 2-3 GB, model ~7 GB); its network path (llm.py 09:33,
    config.py 03:59) predates the check (11:50 local) — disclosed in the PRIVACY section. Live UI check on the final
    code passed (Q01 via the real Discuss page: CLAIM REJECTED, 7/7 verified, ⏱ 193 s, downloads, no exception).
D33. After the goal check flagged the unmet Phase 5 targets (run 4: 9/10 verdicts, 93.3% numbers, median 86 s), three
    generic changes, each from a measured cause (plan Phase 5 step 3 "inspect ... tighten"):
    (a) Speed: the verify stage was 630 of run 4's 1,120 s; output speed varied 297 -> 244 -> 162 tok/s between
    runs because OpenRouter balances 11 providers of this model by price (fp4/fp8/bf16). Every OpenRouter call now
    asks for provider sort = throughput and excludes 4-bit providers (config.openrouter_routing; env overrides
    OPENROUTER_PROVIDER_SORT / OPENROUTER_QUANTIZATIONS), and each call records the provider that served it. Live
    probe, same prompt at high effort: default 5.4-14.7 s (Alibaba, AkashML), throughput 3.6-4.7 s (Venice fp8).
    Cost per call may rise slightly (still cents per question; approved key).
    (b) Before-an-event rule (coder + audit date_window): a day-only record on the event's own day, or a record that
    describes the event or its aftermath, is not "before" it. Cause: Q06 counted the failure-day removal in 4 of 6
    runs. Generic temporal-granularity rule; no Hero Case value.
    (c) Root cause (planner + audit verdict_logic): ask specification documents for every rating they state and
    compare each named cause with its limit. Cause: Q09 named mechanical shock without the documented limit.
    Rule fixed BEFORE running: Track A run 5 (final code) is the result after these changes whatever it shows;
    run 4 is archived and reported next to it; no re-roll of unchanged code. Track B and the real privacy check are
    re-run on the same code if memory allows (privacy needs ~4.5 GB free).
D34. Track A run 5 (final code, D33): 10/10 verdicts, 15/15 numbers, 10/10 traceable, median 74.7 s. Accuracy
    targets met; the time target (20-45 s) is not. A clean single pass already costs about plan 11 s + documents
    5 s + code 18 s + verifier 33 s (high effort, ~7,400 output tokens), so no routing change alone reaches 45 s.
    Speed arm on the same code: --effort verifier=medium -> benchmarks/results/speed_verifier_medium. Rule fixed
    before its results were read: medium becomes the default only if that run holds the accuracy targets (10/10
    verdicts, >= 95% numbers, 10/10 traceable) AND its median is <= 45 s; otherwise high stays the default, run 5 is
    the official result, and the speed arm is reported next to it as the measured trade-off. One arm, no re-rolls.
D35. USER DECISION (2026-12-08, mid-run): "since we can measure accuracy speed is not as important, 75s sounds
    pretty fast". So: high verifier stays the default; Track A run 5 (10/10, 15/15, median 74.7 s) is official; the
    20-45 s target is reported as not met and accepted by the user. The verifier=medium speed arm was stopped at 4/10
    questions by this decision, not by its results (Q01 149 s, Q02 49 s, Q03 51 s, Q04 98 s, all correct; no median
    computed for 4 questions); kept as a partial run. Its Q01/Q02 first attempts failed during a Wi-Fi outage
    (WLAN log: disconnected 14:54:40, reconnected 15:26:01) and got their one retry (folder
    failed_attempts_wifi_outage). Remaining: Track B and the real privacy check on the final code, Neon review of
    D33-D35.
D36. Gate C round 4 (gateC4_review.md, FAIL: 2 BLOCKING, 2 IMPORTANT, 4 MINOR); all checked and accepted:
    B1 my RUN-HISTORY claim "run 5 cost more because the faster providers charge more" was wrong: api_cost_usd is
    tokens x one list price (config.MODEL_PRICES_USD: 0.06 / 0.36 USD per M tokens) whatever the provider; run 5
    used more tokens. Live price list: providers charge 0.03-0.12 / 0.18-0.72; Venice (fastest, most run-5 calls)
    0.04 / 0.30, i.e. below the list price. Text corrected; costs labelled as list-price estimates.
    B2 privacy wording wrong twice: the repeat check never reached verification (3 code repairs failed on the
    sandbox's "exit is not allowed"), and the first check ran on the D20 engine (before D24), not the Gate C engine.
    I1/I2 the D33 prompt rules were generic but their examples echoed Q06 ("a removal, a replacement, a claim",
    "work before it", on_event_day_orders) and Q09 ("operating, environmental and mechanical limits"). Neutralized
    as Neon proposed. MINOR: quantization values lower-cased; speed-arm cost marked "4 questions"; test renamed and
    the model_extra path tested; outage README no longer cites the timeout rule.
    Because the prompts change, run 5 and Track B run 3 are no longer on the final engine. Rule fixed BEFORE running:
    Track A run 6 and Track B run 4 on the neutral-wording engine are the official results whatever they show (even
    if below run 5); run 5 and Track B run 3 are archived and reported next to them; no re-roll. The privacy check
    is repeated on the same engine if memory allows (prompts only changed; the network path did not).
D37. Results on the final engine (D36 wording; after the rebase onto the teammate's d795232 "fix import crash",
    which fixed the same TimeNet regular-axis timestamp bug as this branch: their version kept, mine dropped; both
    give identical tables on all 5 Hero Case datasets, and DABStep loads no TimeNet dataset, so run 6 stands):
    Track A run 6 10/10 verdicts, 15/15 numbers, 10/10 traceable, median 81.5 s (official per D36). Track B run 4
    9/15 (easy 7/8, hard 2/7), median 61.0 s, no cuts (official per D36). Privacy check: first attempt cut at 585 s
    with 2.2 GB free; model unloaded; its one retry passed: answered, 0 external calls, 5 model calls, 4 local
    connections; wall 3,905 s includes 42 min of laptop sleep (Kernel-Power 42 at 17:45:38, wake 18:27:45).
    USER REQUESTS (2026-12-08): "Make the commits and push what you have now with a handoff" -> five commits on
    agentic-import, rebased onto origin (no force), 358 passed / 22 skipped, pushed; docs/HANDOFF.md written; local
    paths scrubbed from the committed reviews. "You should make some nice graphs for the presentation" ->
    benchmarks/make_figures.py renders 5 PNGs from the committed result files (dataviz method: validated palette,
    status colours with symbols and labels, figure_data.csv as the table view). Chart claims kept honest: the manual
    2 h is labelled an assumption; the outcomes chart says the checks cannot catch a wrong method (red bars).
D38. Gate C round 5 (gateC5_review.md, FAIL: 2 BLOCKING, 1 IMPORTANT, 4 MINOR; D36/D37 agreed; all round-4
    findings confirmed fixed). All checked against the files and accepted:
    B1 the KPI-tile chart put cloud accuracy (10 questions, qwen/qwen4-35b-a3b on OpenRouter, 54 external calls)
    next to "0 calls leaving the company" from the separate 1-question local check, naming only the local model:
    a reader would think 10/10 was reached locally. Subtitle and tile notes now say which run is which (model and
    call count read from the results); tile 1 renamed "Questions answered right" (lookups and the right decline
    count, not only claims).
    B2 the Q08 chart label said "downtime"; Q08 asks for work orders and combined repair cost. Fixed.
    I1 HANDOFF said the five leaderboard-derived DABStep references are hard tasks; they are easy (1, 2, 3, 4, 6);
    all 7 hard tasks are dev gold. Fixed.
    MINOR: _outcomes counts status "declined" with out_of_coverage and needs all numbers for a Track A "correct";
    "Measured API cost" renamed "Estimated API cost (tokens at list price)" in the runner and the summary; run 6's
    cost rise attributed to Q06 and Q09 (verified per question); run 6 median written 81.4 s (81.4485 s; was
    double-rounded to 81.5); HANDOFF says the plan has Phases 1-6 and Phase 6 (demo hardening) is not built -
    outside the goal's Phases 1-5; D37 copied into docs/decision-log.md.
D39. Gate C round 6 (gateC6_review.md): PASS, no BLOCKING or IMPORTANT; every round-5 finding confirmed fixed;
    D38 agreed. Its one MINOR (HANDOFF decision range D1-D37 -> D1-D38) fixed.
D40. Review Gate A round 2 (gateA2_review.md; round 1 was FAIL, followed by Codex worker 2's hardening pass).
    Run as a follow-up because round 1 never got a re-review. FAIL: 4 BLOCKING, 3 IMPORTANT, 3 MINOR; 8 of the 16
    round-1 findings confirmed fixed, 8 partly. Each proof was run against the real sandbox:
    B1 functools.update_wrapper walks a guard's closure to the unguarded duckdb.connect: ESCAPED (read a file
    outside the sandbox). B3 a str subclass whose __ne__ says ':memory:': ESCAPED (created a database outside).
    B2 a path whose __fspath__ changes between check and read: stopped, but only by a later guard.
    A scan of what allowed modules expose as attributes found the same class elsewhere (matplotlib.inspect,
    matplotlib.ticker.string, matplotlib.cbook.types, fractions.operator), so the fix closes the class:
    static: dunder method definitions and other dunder bindings (def/case/except/keyword), dunder text in
    strings, class keywords (metaclass=), and those modules and their walking members as attribute names;
    runtime: guards no longer carry __wrapped__, functools.update_wrapper copies only its default attributes,
    type() is the 1-argument form without metaclasses, every I/O guard passes on the checked path (not the
    caller's object), DuckDB's database argument and open()'s mode are coerced to plain str, and
    set_default_connection, register_filesystem and pd.read_html are denied at run time too.
    B4 (privacy) was right against the code's own contract (timenet_import.privacy: no file name below 'full'):
    the sandbox path and the doc_id carried the file name. Below 'full' documents now go out as doc1, doc2 with
    staged files files/doc1.csv, and the orchestrator maps the planner's ids back; 'full' is unchanged, so the
    benchmark results (run at 'full') are unaffected. Also from I3: dataset descriptions only at 'full'; the
    workspace docstring now says a cloud Agent 2 still reads ticked documents at 'masked'.
    Not changed, with reasons: record labels at 'masked' (documented trade-off); shape() and exact timestamps
    (timenet_import's existing contract, shared with the import agent); duplicate audit check names (harmless:
    any failing entry fails the audit, verifier.py); str.format can still render an object's attributes as text
    (no live object comes back); dict.update on rcParams can name another backend (saving still goes through
    the guarded paths).
    Checks: all 311 generated scripts in analysis_runs give the same validation result as before; 218 past
    successful attempts replayed: 211 identical, 2 differ only in an output-folder path, 5 fail the same way under
    the previous sandbox (older output rules). One regression found and fixed on the way (an ExcelWriter is
    path-like and was being replaced by its path). Regression tests added for every round-2 proof and the
    round-1 proofs the review listed as untested; 376 passed, 22 skipped.
D50. A Linux OS boundary of our own for the sandbox (17 Dec 2026, after the user asked for the public demo to cost
    nothing but model calls). The Cloud Run demo had made its container the boundary (`external`) with a VPC, Cloud
    NAT and an FQDN firewall policy that let out only openrouter.ai; the NAT's IP address alone cost about 3.60 USD
    a month. Two findings: (1) that lock did not cover the API key. On Linux the run is the app's own user, so a
    script past the Python guards could read the key from /proc/<app pid>/environ and print it into the answer.
    (2) The network rule belongs on the run, not the container: the app needs the internet, the run never does.
    DECISION: on Linux, `seccomp` is the new default. Each run installs a seccomp-BPF filter first thing in the
    runner (ctypes and prctl, no new dependency): sockets other than AF_UNIX, fork/vfork/execve/execveat, clone
    without CLONE_THREAD (clone3 answers ENOSYS so glibc falls back to clone), ptrace, process_vm_*, kcmp,
    pidfd_*, io_uring, namespaces, mounts, bpf, perf_event_open, userfaultfd and the keyring are refused; kill,
    tgkill, sigqueue, prlimit64 and sched_setaffinity may target only the run itself; another ABI (32-bit, x32)
    stops the process. The run and the app both set PR_SET_DUMPABLE 0, which closes their /proc environ and memory
    to a process of the same user. A filter that cannot be installed stops the run. Not covered: files (a script
    past the guards could read the app user's files, e.g. other sessions' uploads, and show them in its own
    output; the old network lock had the same gap). `external` stays for an operator's own boundary and is still
    required on macOS. The deploy drops the VPC, NAT and firewall policy and sets `seccomp`.
    Tests: the filter program checked call by call with a small BPF interpreter (x86_64 and aarch64, any OS); on
    Linux a probe makes the real calls with and without the filter (network, fork, exec, io_uring, clone3,
    signals and limits on its parent, the parent's environ and memory; threads still work); a real run installs
    the filter before the analysis code. The whole suite passes on Linux with the filter on.

D49. Clean measurement of the context-depth branch (254a0fe plus the scorer fix below; 9 Dec 2026, after the user
    added credits and asked for less token use in testing). These numbers replace D46's contaminated ones. Token
    budget: only the branch was run. The baseline is the old engine's earlier results (agentic-import e389cad; that
    code did not change and had no leak). Cost: 0.71 USD on the OpenRouter key for 49 answers. The fact sheets were
    rebuilt (the v1 cache from the leaking prompt has another file name, so it was not used).
    - Scorer fix (benchmarks/run_kpi_eval.py stated_count): Q06's count may be written in words ("exactly one job")
      as well as in digits. "one of the jobs", "one other job" or "one more job" names a part of a set and is not a
      count (the last two added after Neon's round 3).
      - Why: D46 had left the scorer alone. Reading the clean run's Q06 showed a right answer (WO-9041 only, the
        failure-day removal left out, 305 min) that failed only because the count was spelled out.
      - Re-scoring: every archived Track A run was scored with both the old and the new rule, with no model calls.
        Only 3 answers change, all branch Q06 answers that spell the count ("exactly one earlier maintenance job",
        "only one job qualifies"). Each was checked by reading:
        - A/B branch reps 1 and 6: 8/10 -> 9/10 each;
        - clean full rep 1: 9/10 -> 10/10.
      - No baseline answer changes, so the baseline totals below are the same under both rules. The widened
        exclusion changes no score.
      - Tests cover both new forms: words, and a part of a set.
    - 'full', Track A, 2 repetitions:
      - branch 19/20 (0 wrong answers shown, 1 withheld: Q06 in rep 2); 18/20 under the old rule. Baseline
        52/60 over 6 repetitions (1 wrong shown, 7 withheld); reps 5-6 15/20.
      - Median on the 8 normal questions (Q02-Q08, Q10): branch 41.9 s, baseline 40.5 s over 6 reps (34.8 s in reps
        5-6). Normal mode is not measurably slower; provider speed varies more than this between runs.
      - Q09 was right in both reps (90 s and 101 s).
    - 'masked' (the app's default):
      - Track A, 1 repetition: 10/10, median 60.6 s (normal questions 43.2 s).
      - Hard questions Q01 + Q09 over 3 repetitions: 6/6 answered and right, median 139 s (42-258 s). Baseline on
        9 Dec: 6/15 answered, median 209 s.
      - No masked baseline exists for the other eight questions.
    - DABStep, the same 15 tasks:
      - branch 9/15 (easy 6/8, hard 3/7), 3 wrong answers shown, 3 withheld, median 44.6 s.
      - Baseline official run 4: 9/15 (7/8, 2/7), 5 wrong shown, 1 withheld, median 61.0 s. Its four runs scored
        7, 7, 5 and 9.
      - By task:
        - gained: the hard tasks 1273 and 1464 (cause not examined);
        - lost: the easy task 70 and the hard task 1681, both withheld (1681 passed in 291 s in the baseline);
        - changed but still not passed: 1753 is now a wrong answer shown (the baseline withheld it), and 2697 is now
          withheld (the baseline showed a wrong answer).
    - Indexing: the two Hero Case documents take 6-16 s once per store (the "documents" stage of the first
      question).
    - Not measured: latency with a local model. gemma4:e2b needs about 4.5 GB free and the laptop had 2.0-4.0 GB
      (other applications open). With a local coder the branch writes one draft (D47), and the indexing above runs
      once per document and is cached.
      - The open risk is the first question's indexing on a small local model (effort medium over every ticked
        document). The cloud's 6-16 s does not bound it.
    Decision: merge into agentic-import (Neon round 3, docs/reviews/context_depth3_review.md: PASS, MERGE yes). The
    user's conditions were "measured better" and "the normal mode isn't made that much slower":
    - better at 'masked' on the hard questions: 6/6 over 3 reps, against 6/15 in the baseline;
    - at 'full', on par or better: 19/20 over 2 reps, against 52/60 over 6 baseline reps. That is a small
      sample, and two of the baseline reps were 10/10;
    - DABStep, 1 run of 15 tasks: equal accuracy (9/15), with fewer wrong answers shown (3 against 5). The
      baseline's four runs scored 5-9;
    - normal questions about the same speed.
    The published official results (Track A run 6, Track B run 4) stay as made with the old engine. The branch runs
    are added to the run history.
D48. Neon's round 2 (docs/reviews/context_depth2_review.md): PASS, no BLOCKING; MERGE: not yet (measure first).
    Neon accepted the three points D47 kept (indexing the ticked documents, keys at 'masked', quotes to the code
    writer) and called D46 + D47 honest. All findings checked and fixed:
    - I1: a spare draft no longer outlives its use. The drafts share a cancel event, set as soon as one has run
      (the loop is closed); the client checks it before every retry and before asking a cut-off reply again, so a
      spare is never retried. The answer waits at most SPARE_WAIT_SEC (20 s) for a spare still being written; if
      it is still running, the audit record says its tokens are not counted.
    - I2: the evidence rule compares a number the text writes as a percent in percent units, and a document fact
      with its own unit (the gate's own rule). Test: 0.504% in a text supports "0.5%" and not "50%".
    - M1: facts_used reads the script's syntax tree instead of a regex: FACTS["k"] and FACTS.get("k") with a
      written key count; `in` tests read nothing; any other use (copy, pop, a computed key, an alias) or a script
      that does not parse means every fact may be used. M2: a record from before fact sheets counts as "off" for
      --resume. M3: adding a PDF opens it under the render lock too (always after the store lock: one order).
      M4: same key and same value is one fact also for dates and texts. M5: tests for the Windows save retry,
      the oversized page and hard_drafts=0 (one draft).
    Windows 454 passed / 24 skipped plus the runner test fixed after that run (its file: 31 passed); Linux 453
    passed / 26 skipped. The --resume test needed the canned audit to record fact_sheets, as run_question does.
D47. Neon's review of the context-depth branch (docs/reviews/context_depth_review.md, FAIL: 2 BLOCKING,
    7 IMPORTANT, 5 MINOR; MERGE: not yet). Every finding was checked against the code; all were real except where
    noted. Fixed:
    - B1 (benchmark leak): the fact-sheet prompt's example keys are now from another domain (inlet pressure,
      shipment reference). The leak test now reads every upper-case string constant of the agents and the
      orchestrator, so a new prompt cannot be missed again; it fails on the old prompt. SHEET_VERSION 2 drops the
      sheets read with the old prompt.
    - B2 (the unsaved-number route): a failed claim goes to the code writer only when its number is a rounding of a
      number the code wrote into a saved text or list, or printed. A number found nowhere (a misreading or a
      miscalculation), one a key or a document fact holds, or a key that holds another single value goes back to
      the writer. The critique names the claim and where the number is, never the number, and says to save the
      variable it was computed in, never to type a number in. Percent keys are compared as percent. Test: a
      writer's wrong number goes to the writer, and the code writer is not called again.
    - I2: the planner prompt said every fact reaches the code (true only of the first version). It now says the
      keys the plan writes are the facts that reach the code.
    - I3: one draft's failed model call no longer stops the run while the other can arrive; drafts run in the order
      they arrive; a spare draft still being written is left running, and the run waits for it before recording its
      cost. A local coder writes one draft unless ANALYST_HARD_DRAFTS says otherwise (one GPU may serve two
      requests one after the other; not measured). Agreed: this is not step 5's self-consistency (D46 corrected).
    - I4, partly: short text documents go in full to every question that selects them, not only hard ones. The
      agreed step 3 never tied them to hard questions; the evidence for the tiers concerned PDF fact sheets (Track A
      has no text documents), while DABStep's fee errors concern manual.md's rules. The hard criteria themselves are
      unchanged: there is no measurement to choose others by.
    - I5: the cache name holds the reading effort, and the model's name as a hash, not cut text; the version is
      checked; on Windows a sheet another run has open is retried, and if another run wrote a valid sheet meanwhile
      it is kept. I6: before planning, a document whose reading fails is skipped (event) and read again only if a
      plan selects it; a page over MAX_DOC_CHARS is left out of a sheet, as the question-time reader leaves it out.
    - I7: D46 corrected (step 5 is a crash fallback; Track A behind over all versions, one ahead in the final two
      repetitions, named per engine because Neon read the medians reversed; what is unmeasured; the contamination).
    - M1: a doc_task fact and a sheet fact with the same key and number are one fact. M2: the documents stage
      records the sheet effort. M3: page rendering under a lock (MuPDF is not thread-safe); profiling hashes before
      turning values into text (150,000 rows in 0.33 s); an empty text, like an empty list, is counted as empty
      and not listed as a value; removing a document removes its cached sheets unless another document has the
      same content. M4: `"k" in FACTS` no longer counts as reading every fact; a computed key, an alias or FACTS
      passed whole does. M5: the two-draft test is deterministic and checks the crashing draft ran first; the
      audit record keeps fact_sheets and the Track A runner's --resume refuses rows made with the other setting.
    Not changed, with reasons (for the next round to check):
    - I1.2, indexing before planning: kept. The workspace is the documents the user ticked for the question
      (app/pages/3_Discuss.py), and the workspace docstring already said "at 'masked' a cloud Agent 2 still reads
      the ticked documents' pages". What changed is that the planner's sub-selection no longer limits which ticked
      documents are read once; the engine doc said "selected" and now says this.
    - I1.3, sheet keys at 'masked' and privacy not in the cache key: kept. Keys are names, like the column names the
      catalog shows at 'masked'; the model that wrote them had read the whole document; no key goes to a cloud
      planner at 'schema'. Re-reading a document per privacy level would send it again for no protection.
    - I1.1, quotes: kept for the code writer at every level. The verifier model already received every fact with
      its quote at every level before this branch (documented); the code writer now gets the same. Changed instead:
      full document text goes to a cloud code writer only with a cloud extractor, not at 'schema' (before, a local
      extractor with a cloud code writer at 'masked' would have sent it). Docs and the workspace docstring updated.
    - B2(b): when the code is asked to save a number, the writer gets no notes, as after any audit critique: the
      new run gets a fresh answer, and max_verify_loops bounds a repeat.
    The branch measurements in D46 predate these changes and the clean prompt; they are to be repeated when
    credits allow. Windows and Linux suites run after the fixes.
D46. Context depth (branch context-depth, 9 Dec 2026), after the user's observation that the system "doesn't get
    all the facts" and the design discussion with Neon (docs/reviews/improvements_discussion_neon.md). The user
    approved the proposals, provided "the normal mode isn't made that much slower", and noted that the company runs
    local models (the cloud API is for the demo), so the privacy limits below matter for cloud use.
    Built (steps 1-4 of the agreed order, and step 5 only as a crash fallback: the discussion's step 5 compares the
    answers of two scripts, this keeps the first that runs; step 6, a learned helper library, not started):
    - Fact sheets: each pdf/text document is read once for every fact it states (parts of at most 8,000 characters,
      extractor effort medium, every fact quote-checked as before) and cached by SHA-256 + reader model + vision
      mode (store/fact_sheets). New documents of the workspace are indexed before planning (at most 16 calls; else
      the selected ones after planning), and the planner sees each document's fact keys (names only, no values; not
      at 'schema' with a cloud planner). A doc_task whose keys are all on a cached sheet is not read again.
    - Two tiers: a hard question (root_cause, or 4+ selected sources; decided from the plan's structure, not from
      the question's words) gets every fact of its documents, the full text of short text documents (30,000
      characters in all; not at 'schema' with a cloud code writer), coder effort medium and two drafts written at
      once (the first that runs is kept; a failed pair costs one repair). Any other question gets the facts its
      plan names. Why two tiers: with every fact for every question, Track A Q04 and Q06 drifted into side details
      of the claim letter (Q04 even narrowed "Line 3" to the one sensor the letter names).
    - Coder sees each fact's quote. Tables/JSON profiled with empty-list and distinct counts, every value of a
      column with at most 12 (shown at 'full'; shapes below). A dataset column dropped at import for having one
      value in every row is named in the catalog (with the import's note at 'full'; this was the real cause of the
      Q04 error: "All readings are on Line 3" was hidden from the agents). The planner no longer narrows the data to a
      window of its own when the question names no period (the auditor's existing date_window rule; seen in Q01).
    - Verify loop: when the Check Gate finds a number the answer needs that no key holds on its own (missing, or
      only inside a text), the critique goes to the code writer, which can save it (the writer could not). The
      verifier sees the facts the code used first and the others apart. MISTAKE, reverted the same hour: the first
      wording also told the auditor that any ignored limit fails verdict_logic, wider than its existing rule (only
      causes the answer names); it made the auditor demand a vibration comparison the data cannot support.
    Measured (OpenRouter qwen/qwen4-35b-a3b, efforts as before; the baseline is agentic-import e389cad run from a
    worktree at the same time):
    - 'masked' (the app's default), Q01 + Q09 repeated: key-fact recall (claim number, CHF 18,500, failure date,
      85 °C, 5.0 G RMS reaching the code) 40% -> 100%; answered 6/15 -> 8/10, median 209 s -> 133 s (version
      before the two tiers; Q01/Q09 are hard questions, so the tiers do not change their path). Four more runs of
      the final version: 2/4. Both engines' remaining failures are verify loops that do not converge.
    - 'full', Track A: six repetitions of the suite. Over all branch versions the branch is behind: base 52/60
      (1 wrong answer shown, 7 withheld), branch 49/60 (5 wrong shown, 6 withheld). Final version (reps 5-6): base
      15/20 (1 wrong shown, 4 withheld, median 48 s on Q01-Q09), branch 16/20 (1 wrong shown, 3 withheld, median
      37 s). Two repetitions are too few to call a difference either way. Q06 fails the scorer's stated-count rule on the branch in 5 of 6 runs although the answer is
      right in substance ("only one job qualifies: WO-9041"): the writer spells the count out. The scorer was not
      changed.
    - Not measured: DABStep on the branch; token cost; the one-time cost of indexing; questions that are not hard
      at 'masked'; latency with a local model. OpenRouter credits ran out (HTTP 402) during the runs.
    - CONTAMINATION (found by Neon, D47): every branch run above used a fact-sheet prompt whose example keys
      included max_operating_temp_c and claim_number, names from the Sensor Hero Case (D24 forbids them). The leak
      test did not cover that prompt. All branch numbers above must be measured again with the clean prompt.
    Not merged into agentic-import yet: the evidence favours the branch at 'masked' (but is contaminated), is mixed
    at 'full', and DABStep is unmeasured; the published results were made with the old engine.
D45. The plan against the merged UI (plan re-read in full on 8 Dec 2026, after the merge):
    - Non-negotiable 6 says not to break app/pages/1_Import.py and 2_Datasets.py. Batu's branch deleted them and
      moved import (drop zone, background imports, assumptions you can change) and datasets (chart, data, CSV
      download, how it was imported) into one page, app/Home.py. tests/test_import_app.py covers both there.
      Accepted: the user asked for Batu's UI to work with the engine, and nothing those pages did was lost. The rule
      protected the features from the analyst work, not the file names.
    - Phase 4.2 asks Home to link directly into the analyst workspace, with a one-click Hero Case entry. Batu's Home
      had only Streamlit's page menu for that. Added: a sidebar link "Ask across datasets and PDFs" on every view,
      and "Or try the Sensor Hero Case" in the empty state, both to the Discuss page, where the case loads in one
      click. Tested. No other change to Batu's layout.
D44. Batu's NotebookLM-style UI (branch notebook_lm_ui) merged into agentic-import, and the engine made to work
    under it on Windows and Linux. Its chat (app/discuss.py) calls run_question with one dataset, which needed no
    engine change. Its two sandbox fixes (mimetypes.init before the guards; os.path.realpath instead of Path.resolve,
    which recursed on Python 3.12) merged cleanly alongside the per-run AppContainer. Checked on Windows (426 passed)
    and on Linux, WSL Ubuntu 24.04 with Python 3.12 (424 passed, 26 skipped). On Linux a live question through
    discuss.respond() was answered with 8/8 numbers checked. Changes:
    - POSIX memory cap 3 GiB -> 5 GiB of address space, with MALLOC_ARENA_MAX=2, BLAS/OpenMP threads 1 and DuckDB
      at most 8 threads by default. RLIMIT_AS counts reserved address space, not memory in use. On Linux, at 3 GiB,
      DuckDB failed to allocate in a script that used 0.2 GB: the libraries reserved 2.9 GB (1.7 GB with the pins),
      and the reservation grows with the number of cores. Without the pins the cap could not be set independently
      of the machine. 5 GiB leaves about the 3 GiB the Job Object allows on Windows. The container's own memory
      limit stays the real cap under 'external'. Windows is unchanged.
    - An unusable isolation setting now stops a question before any model is asked, with a reply that names the
      setting. Before, the code writer was asked four times (the first try and three repairs), every run failed
      to start, and Batu's chat showed only "The numbers could not be computed".
    - The 'external' wording no longer says "networkless container", which cannot work with a cloud model: the
      container may reach the model service and nothing else.
    - UI: the home page's chart opens on the first numeric signal (sensor logs list `status` first). Batu's
      background-import tests polled the page every 50 ms, which starved the import thread on Windows; they now
      poll every 0.25 s, still faster than the page's own once-a-second refresh. Both tests failed the same way on
      notebook_lm_ui alone.
    Review Gate A round 6 (gateA6_review.md, Gemini Neon High, an addendum for these changes): PASS, no BLOCKING.
    It found each part of D44 justified and consistent with D41-D43. It judged RLIMIT_AS the only portable
    in-process cap, since RLIMIT_DATA does not cap mmap and RLIMIT_RSS is not enforced. It found that realpath
    resolves symlinks and junctions as Path.resolve does. Its six MINOR findings were checked against the code:
    - Fixed: the cap now keeps a lower soft limit, not only a lower hard one.
    - Fixed: the isolation stop no longer calls _finalize inside the try, so it cannot run twice.
    - Fixed: Batu's chat now sends back which reply was a clarifying question, and app/discuss.respond passes
      allow_clarification=False when one was asked before the last six messages, as the Discuss page does.
      Before, a second clarifying question was possible in the dataset chat.
    - Fixed: a reply that was not answered no longer ends with "0/0 numbers checked".
    - Fixed: the POSIX test also checks the MKL pin and that a 6 GiB allocation fails with MemoryError.
    - Already covered, not changed: PyArrow sizes its CPU pool from OMP_NUM_THREADS, so the pin makes it 1
      (measured: 12 without, 1 with), and its IO pool is a fixed 8. The comment now says so.
    Windows 428 passed, 24 skipped; Linux 426 passed, 26 skipped.
D43. Review Gate A round 5 (gateA5_review.md): PASS, no BLOCKING. Neon confirmed the round-4 BLOCKING finding
    fixed. It checked the Win32 structure layouts, attribute values, SID lifetimes and the capability's lack of
    rights, and agreed with D42, including leaving out the meta_path blocker. All its other findings were checked
    against the files, accepted and fixed:
    I1 replay.save() did not enforce what a shared file needs. It now refuses a run whose answer or evidence pack
    holds a local path (drive, UNC, /Users, /home, ...), a key-shaped string (sk-or-, sk-ant-, Bearer, hf_), or
    the value of a configured API key. It refuses a chart outside the run folder. It makes the evidence packs
    again from the checked response instead of copying them. Tested with five planted cases.
    I2 the page header ("Last run") and the footer showed a replay's figures as if this session had run it. They
    now read "Last run (replay)" and "Recorded run ·", a REPLAY pill sits on the verdict, and a replay's call
    count never fills the local "0 external calls" badge. The test also checks that the toggle starts off.
    MINOR: the sweep survives a profile vanishing between listing and stat, and LOCALAPPDATA being unset, and
    counts as done only when finished. The launcher creates the job and opens the null device inside its try, so
    the run's profile is always deleted. All three PIL.features tables are frozen (features, modules, codecs) and
    their accessor names forbidden. On POSIX the memory cap never exceeds a lower limit the container set. The
    evidence pack calls the cloud cost "tokens at list price", as decided in D38. The System-variables warning
    sits on the API key in .env.example. The cache_dir overlap check has a test. Also: .env.example no longer
    sets ANALYST_SANDBOX_ISOLATION=appcontainer, which copied onto Linux would stop every analysis; unset means
    appcontainer on Windows. 399 passed, 22 skipped.
D42. Review Gate A round 4 (gateA4_review.md, FAIL: 1 BLOCKING, 2 IMPORTANT, 4 MINOR). Neon endorsed D41 (the
    AppContainer and its fail-closed set-up) and the severity rule, and confirmed B2, B4, I2, I3 and M2 fixed. The
    one BLOCKING finding was real: every run shared one AppContainer profile. A run that got past the Python
    guards could leave a copy of its data in that profile's own storage (LOCALAPPDATA\Packages\<name>\AC) for a
    later run to read; two concurrent runs could read each other's folders; one run's clean-up removed the
    other's grants; and a crashed parent left grants that every later run inherited.
    DECISION: one fresh profile per run (agentic-analyst-run-<random>), deleted with its storage when the run
    ends, so no two runs ever share a SID. The Python installation and venv are read through a custom capability
    (DeriveCapabilitySidsFromName("agenticAnalystRuntime"), no Windows rights; Chromium grants its install folder
    the same way), granted once, so no run needs that grant. Failed revocations are logged, not swallowed.
    Profiles a crashed app left behind are deleted after an hour, and the old shared profile and its grants are
    removed on first use. Measured: a probe with no Python guards in two consecutive runs. Loopback, child
    processes and the folder of another run in progress are now refused, on top of the round-3 checks. The two
    runs had different SIDs, and both profiles were gone afterwards. A run costs about 0.1 s more. One correction
    on the way: the first sweep re-walked the whole venv on every process start (22 s); it now looks at the
    access list first and runs icacls only if the old SID is there. 218 past attempts replayed: the same as
    under D41 (210 identical, the same 5 failures, 3 path or tie-order differences).
    IMPORTANT 1 (PIL.features reached through matplotlib's Agg backend imports any module; font_manager.get_font;
    pandas plot(backend=...)): the AppContainer contains them, and they are closed anyway: the names are forbidden,
    PIL's feature table is frozen, pandas plots only through matplotlib, and backend loading is limited to Agg on
    the class too. Not adopted: a sys.meta_path import blocker, because modules that are already imported never
    reach it, and the escape it targets used one. IMPORTANT 2 (non-Windows): agreed, it now fails closed. Without
    ANALYST_SANDBOX_ISOLATION=external, which states that the app runs in a networkless container, every analysis
    stops with that instruction. The child caps its own memory at 3 GiB and turns off core dumps (RLIMIT_AS,
    RLIMIT_CORE); RLIMIT_NPROC is per user, so it is left to the container. MINOR: the set-up check now reads the
    access list as SDDL ("AC", SIDs) instead of localized icacls text, under a lock. The Job Object blocks the
    clipboard, global atoms, desktops, user handles and system settings. The environment block is de-duplicated
    and sorted ignoring case. Teardown waits for the process before revoking. cache_dir may not overlap the data
    or output folder. The misplaced skipif is fixed. Two caveats are documented: no credentials in the venv, and
    the API key not in Windows System environment variables.
D41. Review Gate A round 3 (gateA3_review.md, FAIL: 4 BLOCKING, 3 IMPORTANT, 3 MINOR; B3 and M3 confirmed fixed,
    M1 and M2 reasons accepted). Three new Python-level escapes (np.testing.runstring runs code with the real
    builtins; matplotlib's backend_registry.load_backend_module("module://...") imports any module, e.g. raw
    _duckdb; Path.parser is ntpath, unguarded), plus file names still reaching Agents 2-4 at 'masked'.
    DECISION: stop chasing Python escapes one by one and add the OS boundary the sandbox docstring already named as
    the real fix. With numpy, pandas and matplotlib in the process, every round finds another library function that
    reaches unguarded code; an AppContainer makes Windows enforce the rules instead. On Windows the sandbox child now
    runs in an AppContainer with no capabilities (no network at all) inside the existing Job Object; it may read the
    Python installation, the venv and DATA_DIR and write OUTPUT_DIR, granted per run and taken back afterwards.
    Set-up failure stops the run (no silent fallback); ANALYST_SANDBOX_ISOLATION=job turns it off explicitly.
    Measured: a plain interpreter with no Python guards, started in the container, cannot read a file outside its
    folders or the user's home, cannot write DATA_DIR, and has no network or DNS (test); 218 past attempts replayed
    inside it: 210 identical, 2 differ only in an output-folder path, 1 in the order of tied options (set order
    follows Python's per-process hash seed), 5 fail as before. One full replay first failed at start with a bare
    "file not found" for every attempt and did not recur in three later runs; icacls is now called by its full
    path and start-up errors name the failing step.
    Also fixed (defence in depth): those entry points and cbook/prepare_class/rcsetup/ft2font/test/read_iceberg as
    forbidden names, backend loading limited to Agg at run time, update_wrapper checks assigned and updated
    separately, ExcelWriter.__init__ passes on the checked path, np.memmap and the test runners denied; "signal"
    and "unwrap" removed from the forbidden names (false positives: df.signal, np.unwrap). Privacy: below 'full' the
    extractor prompt, the facts the code writer and verifier see, extracted_facts.json and manifest.json name
    documents by alias; the manager's answer keeps real names. strict_json_schema(DocExtractionResult) now tested.
    384 passed, 22 skipped.
D16. Seven pytest temp folders the Codex worker left in benchmarks/external (created under the Codex sandbox
    identity) could not be removed without admin rights; they are git-ignored. Reported to the user.
