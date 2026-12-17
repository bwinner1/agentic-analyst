# Handoff: Agentic Analyst v2 (branch `agentic-import`)

State on 2026-12-08. The implementation plan
(`CLAUDE_IMPLEMENTATION_PLAN.md`, kept outside the repo) has Phases 1–6. Phases 1–5 are built. From Phase 6, the
demo replay cache, the screenshots, the GIF and an architecture diagram are built; see `docs/DEMO.md`. Gemini Neon
High reviewed them at Gates A, B and C, and all three pass. Gate A (sandbox and privacy) passed in round 5. After
round 3 the analysis code moved into a Windows AppContainer, and after round 4 into a fresh AppContainer for each
run (decisions D41–D43 in `docs/decision-log.md`). Batu's NotebookLM-style UI (`notebook_lm_ui`) is merged in, and
the engine runs under it on Windows and Linux (D44–D45; Gate A addendum, round 6, passed). The test suite passes on
Windows (429 passed, 24 skipped) and on Linux with Python 3.12 (427 passed, 26 skipped). On Linux the sandbox
installs its own kernel filter (seccomp, D50); on macOS, set `ANALYST_SANDBOX_ISOLATION=external` inside a container
(see `app/README.md`). Every reported result comes from the
final engine.

## What this branch adds

| Area | Where | What |
|---|---|---|
| Engine | `src/analyst_agents/` | Four agents in a plain-Python orchestrator: planner, document reader, code writer, verifier. They work over TimeNet datasets and PDFs. |
| Website | `app/Home.py`, `app/app_pages/`, `app/common.py` | Three pages in a top bar. Ask (`ask.py`): question, answer badge, chart, proof, timer, evidence pack download, privacy wording and a cloud/local badge. Datasets (`datasets.py`): imports and a chat per dataset. How it works (`about.py`). |
| Importer | `src/timenet_import/reading.py` | Machine-log `.txt` files import like CSV (test: `tests/test_import_txt_logs.py`). |
| Benchmarks | `benchmarks/` | Track A, the Sensor Hero Case: 10 questions in 5 departments with known answers. Track B, the public DABStep benchmark (15 tasks). A real local privacy check. |
| Results | `benchmarks/results/kpi_summary.md` | All KPIs, with a run history covering every run. Earlier runs are archived under `history/`. |
| Contracts | `docs/analyst-agents.md` | Interfaces between the modules, the sandbox rules, the gates and the scoring. |
| Decisions | `docs/decision-log.md` | Every decision (D1–D39) with its reason, including where the reviewer corrected it. |
| Reviews | `docs/reviews/` | The Gemini Neon gate reviews. |

Engine flow, per question:
1. **Plan:** the planner sees only schemas and picks the sources.
2. **Read documents:** in parallel; every fact carries its page and a quote that is checked.
3. **Analyse:** the code writer's Python runs in an offline sandbox and writes `computed_values.json`.
4. **Verify:** two gates.
   - Gate 1 is code: every number in the answer must equal a computed value or a document fact.
   - Gate 2 is a model audit with 5 checks.
   - An answer is shown only if both gates pass; otherwise the status is `needs_analyst_review`.
5. **Record:** every run writes one line to `import_logs/analysis_audit.jsonl` and a `trace.json` file.

## Run it

```
pip install -e ".[importer,app,analyst,test]"        # Python 3.11+
cp .env.example .env                                  # set OPENROUTER_API_KEY, or ANALYST_BACKEND=local
streamlit run app/Home.py                             # website; opens on the Ask page
python -m analyst_agents "question" [--backend local --model ...]   # one question from the shell
python -m pytest -q
```

Benchmarks:

```
python benchmarks/generate_sensor_case.py             # Hero Case files (data/sensor_hero_case/, git-ignored)
python benchmarks/run_kpi_eval.py --backend openrouter [--resume --batch 3]
python benchmarks/run_dabstep_eval.py --backend openrouter [--resume --batch 5]   # downloads DABStep first
python benchmarks/verify_local_privacy.py --model gemma4:e2b    # needs Ollama and about 7 GB of RAM
```

`--resume --batch N` keeps the finished rows and runs only N more. It refuses to resume when the models, efforts
or privacy level differ from the earlier rows. Run long benchmarks in the foreground a few questions at a time:
on this laptop, background jobs get stopped when memory runs low.

## Results (details: `benchmarks/results/kpi_summary.md`)

- **Track A** (Sensor Hero Case, run 6, final engine):
  - Accuracy: 10/10 verdicts, 15/15 numbers, 10/10 traceable.
  - Time: median 81.4 s, about 0.10 USD for 10 questions at list price.
  - The plan's accuracy targets are met. The 20–45 s time target is **not met**; the user accepted about 75–80 s
    because accuracy is the measurable KPI.
- **Track B** (DABStep, 15 tasks, run 4, final engine): 9/15 (easy 7/8, hard 2/7), median 61 s. The same 15
  tasks scored 7, 7, 5 and 9 in four runs, so a single run varies by several tasks.
- **Privacy** (final engine, local model `gemma4:e2b` through Ollama): status `answered`, 0 external calls, and
  all 4 connections were local.
- **Charts for the presentation:** `benchmarks/results/figures/` holds nine 16:9 PNGs and `figure_data.csv`. Since 9 Dec they show the merged context-depth engine (D49); 06 compares it with the engine before it, and 07 is the sandbox red team (`python benchmarks/sandbox_redteam.py`, Windows, no model calls): 8 attacks, each blocked by at least two layers. 08 is the cost per answer (business-plan estimates in `benchmarks/cost_assumptions.csv`; the cloud API's real bill for reference). 09 shows the three benchmarks side by side, Batu's included (counts in `benchmarks/results/discuss_bench.json`).
  Regenerate them with `python benchmarks/make_figures.py`; it reads only the committed result files and makes no
  model calls.

## Open items

1. **Time target:** the plan's 20–45 s median is not met; the user accepted this. Most of the time goes to code
   repairs and verification (chart `02_time_per_question.png`).
2. **Wrong answers that pass the checks:** DABStep still shows 5 of 15 answers that are wrong but pass the checks.
   The gates confirm that each number matches the computed data. They cannot tell whether the analysis method
   was right.
3. **Known failure modes, not fixed:**
   - The planner sometimes writes steps that use a file but selects no source, then declines (DABStep task 1).
   - The code writer can hit its 16,000-token reply limit on very long outputs (DABStep task 1753).
4. **Locked folders:** folders made by the Codex sandbox can only be deleted from an admin shell. They are
   git-ignored and harmless:
   - `benchmarks/external/pytest-benchmark-worker1-*`
   - `benchmarks/external/dabstep/*_codex_sandbox`
   - `__pycache__/discuss-verification/`
5. **Repository is public:** `benchmarks/results/dabstep_results.csv` and the archived copies hold reference
   answers. Ten come from DABStep's published dev set, including all seven hard tasks. Five are easy-task
   answers derived from public leaderboard submissions. Remove the `expected` column for those five if you prefer not to republish them.

## Merging with the other branches

- `agentic-import` has been rebased onto Batu's `d795232 fix import crash`. That commit and this branch had fixed
  the same TimeNet regular-axis timestamp bug; this branch now uses Batu's version (`catalog._offsets_us`).
- `origin/main` has nothing that this branch lacks, so it can fast-forward to this branch.
- **`notebook_lm_ui`** is built on `d795232`. It changes the same website files as this branch: `app/Home.py`,
  `app/common.py`, `app/README.md`, `.streamlit/config.toml`, `.env.example` and `.gitignore`. Expect conflicts.
  When resolving, keep:
  - this branch's privacy wording and `CLOUD_RESULTS_NOTE` in `app/common.py`;
  - the `page_setup(title, sidebar=...)` signature;
  - the `127.0.0.1` server address in `.streamlit/config.toml`. The analyst should serve this machine only.
- **`dmitry/*` branches** overlap with this one only in `pyproject.toml` (and `.gitignore` for
  `round2-kpi-triage`). Keep both sides' optional dependency groups.
- After merging, run `python -m pytest -q`. `tests/test_discuss_page.py` and `tests/test_benchmark_runners.py`
  catch most integration mistakes.
