### 1. Diagnosis Verification

Claude’s core diagnosis is **mostly right**, verified in code:
- **Blind planning below `full`**: [workspace.py](../../src/analyst_agents/workspace.py#L211-L224) strips `title`/`preview` and replaces IDs with `doc1`, `doc2` ([L252-L254](../../src/analyst_agents/workspace.py#L252-L254)). (Minor correction: Agent 1 also sees `department` and `kind`, not *only* alias + page count.) Agent 1 guesses `target_keys` (capped at 4 questions/doc, [planner.py](../../src/analyst_agents/planner.py#L27)), and Agent 2 is instructed to return only what was asked ([doc_extractor.py](../../src/analyst_agents/doc_extractor.py#L98-L100)).
- **One-shot extraction, uniform depth**: [orchestrator.py](../../src/analyst_agents/orchestrator.py#L163) calls `_read_documents` once. Failed audits loop only to Agent 3 ([L226-L227](../../src/analyst_agents/orchestrator.py#L226-L227)), never Agent 2. `expected_verdict_type` never changes depth: `planner`, `extractor`, and `coder` all run at `effort="low"` ([config.py](../../src/analyst_agents/config.py#L33)); `coder` escalates to `high` only after two sandbox crashes ([orchestrator.py](../../src/analyst_agents/orchestrator.py#L399)), never on hard plans or audit critiques.
- **Verifier sufficiency**: Gate 1 ([verifier.py](../../src/analyst_agents/agents/verifier.py#L360-L434)) checks number/date backing only. Gate 2’s `verdict_logic` ([L33-L34](../../src/analyst_agents/agents/verifier.py#L33-L34)) checks documented limits only against `model_facts`, never raw docs—so missing facts are invisible.

**What Claude got wrong or missed:**
1. **Hidden bug in Agent 3’s facts prompt**: [code_analyst.py](../../src/analyst_agents/agents/code_analyst.py#L107-L114) **omits `verbatim_quote`** from `facts_text()` (unlike [verifier.py](../../src/analyst_agents/agents/verifier.py#L62-L67)). Agent 2’s prompt targets short scalars in `value` ([doc_extractor.py](../../src/analyst_agents/doc_extractor.py#L26-L29)), so conditional rules in `verbatim_quote` never reach the code-writing LLM.
2. **Text docs *are* staged**: [workspace.py](../../src/analyst_agents/workspace.py#L293-L297) skips only `pdf`. Markdown files like `manual.md` (`kind="text"`, [documents.py](../../src/analyst_agents/documents.py#L25)) *are* copied to `DATA_DIR/files/` (and at `full`—used for DABStep—Agent 1 and 3 see `title` + 300-char `preview`, [workspace.py](../../src/analyst_agents/workspace.py#L217-L223)). The real gap is that Agent 3 writes its entire script in one blind shot ([orchestrator.py](../../src/analyst_agents/orchestrator.py#L415-L416)) without reading `manual.md` or inspecting `fees.json` first.
3. **Blind JSON/table profiling**: [documents.py](../../src/analyst_agents/documents.py#L75-L90) shows at most 3 sample values (`head(3)`) and `_value_type([])` ([L110-L114](../../src/analyst_agents/documents.py#L110-L114)) hides empty-list vs. `null` prevalence—directly explaining why `fees.json` edge cases break even when rules are extracted (task 1305).

---

### 2. Review of Proposals P1–P5

- **P1 (Cached per-document fact sheet by `sha256`, keys shown to planner) — MODIFY.**
  Strong fix for Hero Case variance (`sha256` already exists in [documents.py](../../src/analyst_agents/documents.py#L151)). **Risks/fixes:** (a) *Privacy*: never build or show sheet keys at `schema` with a cloud extractor ([orchestrator.py](../../src/analyst_agents/orchestrator.py#L315-L320)); at `masked`, force generic entity-free key names so keys don’t leak company/claim names and undermine `D40/D41` aliases; key the cache by `(sha256, prompt_version)` and never cross-expose a `full` cache to `schema`. (b) Run one-time extraction at `effort="medium"`. (c) Cap to scalar/short docs; prose rule books still fail in flat key/value form.
- **P2 (Verbatim section text for definitional docs to Agent 3) — AGREE, MODIFY.**
  First, add `verbatim_quote` to [code_analyst.py](../../src/analyst_agents/agents/code_analyst.py#L112). Second, pass full text (if `<= 15k` chars) or matched sections of `kind="text"` docs to Agent 3 and Agent 4 at `full`/`masked`, never at `schema` (cloud). Update privacy notices (`D25`) if coder/verifier can be cloud while extractor is local. Keep `FACTS` for Check Gate citations (`fact:...`).
- **P3 (Pre-code sufficiency check for planner-rated hard questions) — MODIFY.**
  Don’t trust a `low`-effort blind planner to self-rate hardness (task 49 was "easy"). Trigger structurally: `root_cause`/`comparison`, multi-source joins, or any `text` rule doc. More importantly, **let Gate 2 route back to Agent 2** on missing doc facts ([orchestrator.py](../../src/analyst_agents/orchestrator.py#L226-L227)); pre-code checks alone miss *data* surprises (`[]` vs `null`).
- **P4 (Offline-learned domain helpers, NVIDIA/CoCoEvolve) — DISAGREE for core engine/benchmarks; DEFER as opt-in enterprise feature.**
  Even learned on disjoint dev tasks, baking a compiled DABStep fee engine into `helper.py` measures offline Opus engineering, not runtime generalisation, weakens `D19`/`D24` integrity, requires Gate A sandbox re-review (`D40-D44`), and doesn’t fit SME users uploading ad-hoc files without labeled dev sets.
- **P5 (2-way self-consistency on hard numeric questions) — MODIFY.**
  Good zero-contamination check for silent wrong-method errors (`D37`), **but only after fixing context and coder effort**—two `low`-effort runs on missing rules correlate on the same bug. Run 2 scripts **in parallel** (e.g., `medium` + `high`), compare normalized `final_answer`, and pass any discrepancy to a tie-break/Verifier rather than immediately returning `needs_analyst_review`.

---

### 3. What Claude Missed from the DABStep Leaders

1. **DS-STAR’s Data-File Analyzer (biggest ablation: 45.24 -> 26.98)**: Deterministic profiling of attached JSON/tables (null counts, empty-list `[]` counts, cardinality, and at `full` enum values for low-cardinality columns) costs **zero LLM calls** and prevents silent schema bugs like `fees.json`.
2. **Coder effort & DS-STAR plan-revision routing**: We spend ~33 s verifying (`high`) code written at `low` effort ([config.py](../../src/analyst_agents/config.py#L33)). Raising `coder` to `medium`/`high` on hard/rule tasks directly addresses task 1305.
3. **AgenticData intermediate checkpoints**: Requiring scripts on multi-step tasks to `print()` intermediate checkpoints (matched entity, volume tier, matched fee IDs) lets Gate 2—which already reads `stdout[-3000:]` ([verifier.py](../../src/analyst_agents/agents/verifier.py#L77))—audit each sub-step instead of only the final number.

---

### 4. Prioritised Plan

**(a) Before today’s 16:00 demo:**
- **Freeze the engine.** Track A is 10/10 verdicts, 15/15 numbers, 100% traceable, and Gate A/C passed (`D37-D45`); changing prompts/orchestration invalidates committed benchmarks (`D36`).
- **Only safe optional tweak**: clarify the UI status text ([orchestrator.py](../../src/analyst_agents/orchestrator.py#L343)) so `"facts read"` vs `"verified figures (quoted + computed)"` doesn’t confuse viewers.

**(b) After the demo (in order, with measurements):**
1. **Include `verbatim_quote` in [code_analyst.py](../../src/analyst_agents/agents/code_analyst.py#L112) + deterministic JSON/table profiler** (null/`[]` counts, cardinality, `full`-only enums).
   *Measure*: DABStep 15-task accuracy (especially 1273/1305/1464/1753/2697) + `masked`/`schema` leak tests.
2. **Modified P1 (content-hashed doc fact sheet, `effort="medium"`, entity-free keys, off at cloud `schema`)**.
   *Measure*: 10-run Q01 & Q09 repeatability at `masked` (100% recall of claim #, CHF 18,500, failure date, 85 °C, 5.0 G RMS; 0 fact-count variance after warm cache) + Track A 10/10, 15/15.
3. **Modified P2 (verbatim text/sections for `kind="text"` docs to Agent 3/4, privacy-gated)**.
   *Measure*: DABStep hard accuracy on the 15-task set + a **sealed held-out dev split** (20–30 untouched DABStep dev tasks).
4. **Structural hard-mode routing (Modified P3 + coder `medium`/`high` + checkpoint `print()`s + Gate 2 -> Agent 2 re-extraction loop)**.
   *Measure*: Held-out DABStep hard accuracy, Track A Q06/Q09 stability, median latency (`<= 100 s`).
5. **Modified P5 (parallel 2-way code consistency on hard numeric tasks)**.
   *Measure*: Held-out DABStep hard accuracy, wrong-answer rate, p50/p90 latency, USD/question.
6. **Optional P4 (opt-in workspace helper library)**: Enterprise feature only; if benchmarked, learn on a disjoint dev split and report separately from zero-shot.
