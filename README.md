# OpenAnalyst

**Ask a question across several departments' files and get an answer in which every number is proven.**

[![Try the live demo at openanalyst.cloud.run](https://img.shields.io/badge/Try_the_live_demo-openanalyst.cloud.run-1D4ED8?style=for-the-badge)](https://openanalyst.cloud.run)

**Live demo: <https://openanalyst.cloud.run>**. It runs in your browser, with no sign-up and no install. See
[the three steps to try it](#try-it-now).

OpenAnalyst works in two stages:
1. **Import.** An import agent turns each CSV, Excel or log file into a [TimeNet](https://timenet.ai) dataset.
   Code checks the agent's import plan on the whole file before anything is saved.
2. **Ask.** Four analyst agents answer questions across those datasets and your PDFs. They plan the work, read
   the documents and write the analysis code. Plain Python runs that code offline in a sandbox, then checks every
   number in the answer against what the code computed or a quoted PDF page.

If a number cannot be proven, the answer is not shown, and the system says it needs an analyst.

[Try it now](#try-it-now) · [How it works](#how-it-works) · [Results](#results) ·
[Run it yourself](#run-it-yourself)

[![A question across five departments' files, answered with a chart and a proof of every number. Click to open the live demo.](docs/demo/hero_case.gif)](https://openanalyst.cloud.run)

## Try it now

1. Open **[openanalyst.cloud.run](https://openanalyst.cloud.run)**. After a quiet spell, the first visit can take about
   10 seconds while the server wakes up.
2. Click **Load the Sensor Hero Case**. Seven files from five departments appear on the left, all ticked.
3. Click one of the suggested questions, such as *"Did any sensor exceed the 85°C limit in September?"*. The answer
   arrives in a minute or two, with a chart.

Then open **Proof** under the answer, to see where each number comes from: a line of the analysis code or a page
of a PDF.

- **Live and recorded answers.** The first suggested question replays a recorded, verified run, so it answers in
  seconds. To run it live, turn off **Demo replay** in the sidebar. Every other question runs live.
- **Your own files.** You can upload a CSV, Excel or log file, or type your own question. The demo is shared with
  every visitor, so please do not upload anything confidential.

## The demo: the Sensor Hero Case

A supplier refused a CHF 18,500 warranty claim, saying sensor S-402 broke because it ran too hot. The evidence is
spread over five departments: Quality's claim letter, Production's sensor logs, Facilities' hall climate,
Maintenance's work orders and Procurement's datasheet. Done by hand, this takes an analyst about two hours.

OpenAnalyst answers in about a minute. **No:** the sensor peaked at 71.4 °C, 13.6 °C below its 85 °C limit, and
none of its 1,273 readings crossed that limit. The only fault in the plant's own records is mechanical shock at the press
mounting. Every number in the answer (11 in the recorded run) is checked against a line of the analysis code or a page of the
datasheet. The evidence pack, ready for the supplier, downloads as a PDF.

## How it works

### 1. Import: any file becomes a TimeNet dataset

Business data arrives as CSV and Excel files in every shape: rows of notes above the header, date and time in
separate columns, `-200` meaning missing, transactions instead of a series. OpenAnalyst needs no connector per
file. Instead the import agent works in four steps:

1. **Profile.** Code summarizes the file: its sheets, the likely header rows and the column statistics. It adds
   sample rows only if the privacy level allows.
2. **Plan.** A model reads that summary and writes an import plan, a typed description of the import. The plan
   says which rows to read, which column holds the time and in what format, and which columns become signals, with
   what units. It also says what marks a missing value and how transactions are summed. The model never sees the
   whole file and never writes code.
3. **Check.** Code runs the plan on the whole file and sends what fails back to the model, for at most three
   rounds.
4. **Save.** The dataset goes into a local [TimeNet](https://timenet.ai) registry, with a record of how it was
   imported:
   - the model's reasoning,
   - what the check found,
   - the assumptions it made. You can change these, and the file is imported again with your answers.

A file that is not a time series, or a layout the plan cannot express, is refused, not guessed at
([ADR 0003](docs/adr/0003-model-writes-import-plan-code-runs-it.md), [design](docs/import-plan.md)).
The import is scored on 14 public files against hand-written plans: [`evaluation/import/`](evaluation/import/README.md).
The analyst agents read every dataset through TimeNet, with its records, signals, units and import record. The Hero
Case's five tables are TimeNet datasets too.

### 2. Ask: four agents, and every number checked

![Four agents and two steps of plain code between the question and the answer](docs/architecture/architecture.png)

| Step | Done by | What happens |
|---|---|---|
| Plan | Agent | Picks the files and the steps; asks at most one question back. |
| Read documents | Agent | Takes facts from the PDFs, each with its quote and page number. |
| Write the code | Agent | Writes Python and DuckDB for this question, and repairs its own errors. |
| Run it offline | Code | Runs the code in a sandbox without network, on a read-only copy of the data. |
| Audit and write | Agent | Checks entity, units, dates and lost rows, then writes the answer. |
| Check every number | Code | Each number shown must equal a computed value or a quoted page. |

The models only do the language work. Everything that must be exact is plain code: running the analysis, timing
each step, capping the retries and the final check
([ADR 0001: the model spots, code measures](docs/adr/0001-model-spots-code-measures.md); the contracts between
the parts: [docs/analyst-agents.md](docs/analyst-agents.md)).

## Results

![Share of answers right, wrong or held back for an analyst, on three benchmarks](benchmarks/results/figures/09_benchmarks.png)

- **Accuracy:**
  - Sensor Hero Case: 19 of 20 answers right, none wrong.
  - Our benchmark: 138 of 142 questions on 9 public datasets right, one wrong.
  - [DABStep](https://huggingface.co/datasets/adyen/DABstep), the public benchmark by Adyen and Hugging Face: 9 of
    15 tasks right.
  - Every other answer was held back for an analyst, because its numbers could not be proven.
- **Time:** the median answer to the Hero Case questions takes 45 s, against about two hours by hand.
- **Cost:** about USD 0.015 per answer in cloud API fees, with Qwen4 35B-A3B through OpenRouter.
- **Privacy:** with a local model (`gemma4:e2b` through Ollama), the same agents answered with 0 external calls.

Every run is listed in [`benchmarks/results/kpi_summary.md`](benchmarks/results/kpi_summary.md). The charts for the
slides are in [`benchmarks/results/figures/`](benchmarks/results/figures/).

## Privacy and safety

- **Choose what the models see.** At `masked`, the default, the models see column names and the shape of values
  ("10/05/2004" becomes "dd/dd/dddd"). Documents appear as `doc1`, `doc2`, never under their file names. `schema`
  sends even less, and `full` sends sample values. At every level, the results the analysis code computes go to
  the model that writes the answer.
- **One switch to a local model.** `ANALYST_BACKEND=local` moves every agent to an OpenAI-compatible server inside
  the company, such as Ollama, vLLM or LM Studio. The audit log then shows 0 external calls.
- **A sandbox for the generated code**, in three layers:
  1. A static check of the script.
  2. Python guards inside the process.
  3. An operating-system boundary. On Windows this is a fresh AppContainer per run, without network. On Linux it is a
     seccomp filter that refuses the network, new processes and the server's memory.

  In a red-team test on Windows, each of 8 attacks was blocked by at least two layers
  ([figure 07](benchmarks/results/figures/07_sandbox_security.png)).
- **Every answer is recorded.** Each question adds one line to the audit log, plus a trace of the model calls, the
  code and the checks.

## Run it yourself

You need Python 3.11 or newer, and an [OpenRouter](https://openrouter.ai) key or a local model server.

```bash
git clone https://github.com/bwinner1/agentic-analyst.git && cd agentic-analyst
python -m venv .venv
.venv/bin/pip install -e ".[importer,app,analyst,test]"   # Windows: .venv\Scripts\pip
cp .env.example .env                                        # add OPENROUTER_API_KEY, or set ANALYST_BACKEND=local
.venv/bin/streamlit run app/Home.py                         # opens http://localhost:8501
```

The site has three pages:
- **Ask** answers questions over several datasets and PDFs. The Hero Case is here.
- **Datasets** is where you drop in a CSV, Excel or log file. The import agent turns it into a TimeNet dataset,
  and you can then chat about that one dataset.
- **How it works** shows the architecture and the measured results.

Or run it in a container. The public demo runs this same image on Cloud Run; see
[`deploy/cloudrun/`](deploy/cloudrun/README.md).

```bash
docker build -t openanalyst .
docker run --rm -p 8080:8080 -e OPENROUTER_API_KEY openanalyst      # opens http://localhost:8080
```

From the shell:

```bash
python -m analyst_agents "Did any sensor exceed the 85°C limit in September?"   # one question
python benchmarks/generate_sensor_case.py                                       # the Hero Case files
python benchmarks/run_kpi_eval.py --backend openrouter                          # the Hero Case benchmark
python benchmarks/run_dabstep_eval.py --backend openrouter                      # DABStep
python -m pytest -q
```

## What it cannot do yet

- **Hard, many-step questions still go wrong:** OpenAnalyst got 3 of DABStep's 7 hard tasks right.
- **A check proves a number, not the method.** It shows that each number was computed or quoted, not that the
  analysis asked the right question. The proof shows the code and the sources, so a person can judge.
- **Imports are slow:** importing a new file takes a model a minute or two. Later questions about that file do not
  repeat the import.

## Repository

| Folder | What it holds |
|---|---|
| [`app/`](app/README.md) | The website (Streamlit): `Home.py` and the three pages in `app_pages/` |
| `src/analyst_agents/` | The engine: the orchestrator, the four agents, the sandbox, the number check, evidence packs and the demo replay |
| `src/timenet_import/` | The import agent: the profile, the import plan, the check on the whole file and the conversion into TimeNet datasets |
| `benchmarks/` | The Sensor Hero Case, the benchmark runners, results and figures |
| `evaluation/` | Our 142-question benchmark ([`discuss/`](evaluation/discuss/README.md)) and the import benchmark on 14 public files ([`import/`](evaluation/import/README.md)) |
| [`deploy/cloudrun/`](deploy/cloudrun/README.md) | The public demo on Cloud Run |
| `docs/` | The [engine's contracts](docs/analyst-agents.md), the [import design](docs/import-plan.md), the [decision log](docs/decision-log.md), the gate reviews and the [business case](docs/business-case.md) |
| [`opentslm-cik/`](opentslm-cik/README.md) | An earlier experiment: OpenTSLM fine-tuned on Context is Key |
| [`src/agentic_analyst/`](src/agentic_analyst/README.md), `prototypes/` | The first prototype: questions about one KPI series |

## Licence

MIT, see [`LICENSE`](LICENSE). The DABStep tasks and the public datasets used by the benchmarks keep their own
licences; they are downloaded, not committed.
