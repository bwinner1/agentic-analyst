# OpenAnalyst

**Ask a question across several departments' files and get an answer in which every number is proven.**

Four AI agents plan the work, read the PDFs and write the analysis code. Plain Python runs that code offline in a
sandbox and checks every number in the answer against what the code computed or a quoted PDF page. If a number
cannot be proven, the answer is not shown, and the system says it needs an analyst.

**[Try the live demo](https://openanalyst.cloud.run)** · [Three-minute demo script](docs/DEMO.md) ·
[How the engine works](docs/analyst-agents.md) · Built for the [TimeNet Hackathon](https://challenge.timenet.ai)

![A question across five departments' files, answered with a chart and a proof of every number](docs/demo/hero_case.gif)

## The demo: the Sensor Hero Case

A supplier refused a CHF 18,500 warranty claim, saying sensor S-402 broke because it ran too hot. The evidence is
spread over five departments: Quality's claim letter, Production's sensor logs, Facilities' hall climate,
Maintenance's work orders and Procurement's datasheet. Done by hand, this takes an analyst about two hours.

OpenAnalyst answers in about a minute. **No:** the sensor peaked at 71.4 °C, 13.6 °C below its 85 °C limit, and
none of its 1,273 readings crossed that limit. The only fault in the plant's own records is mechanical shock at the press
mounting. Every number in the answer (11 in the recorded run) is checked against a line of the analysis code or a page of the
datasheet. The evidence pack, ready for the supplier, downloads as a PDF.

To try it, open the [live demo](https://openanalyst.cloud.run), click **Load the Sensor Hero Case**, then a
suggested question. The first question replays a recorded, verified run; turn off **Demo replay** in the sidebar to
run it live. Every other question runs live, in about a minute.

## How it works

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
([ADR 0001: the model spots, code measures](docs/adr/0001-model-spots-code-measures.md)). Any CSV, Excel or log
file becomes a dataset the same way: a model writes an import plan, code checks it on the whole file, and the file
is saved as a [TimeNet](https://timenet.ai) dataset ([ADR 0003](docs/adr/0003-model-writes-import-plan-code-runs-it.md)).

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
- **Datasets** imports a file you drop in and chats about one dataset.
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
| `src/timenet_import/` | The agentic import of CSV, Excel and log files into TimeNet datasets |
| `benchmarks/` | The Sensor Hero Case, the benchmark runners, results and figures |
| `evaluation/` | Our 142-question benchmark (`discuss/`) and the import benchmark (`import/`) |
| [`deploy/cloudrun/`](deploy/cloudrun/README.md) | The public demo on Cloud Run |
| `docs/` | The [demo script](docs/DEMO.md), the [engine's contracts](docs/analyst-agents.md), the [decision log](docs/decision-log.md), the gate reviews and the [business case](docs/business-case.md) |
| [`opentslm-cik/`](opentslm-cik/README.md) | Round 1: OpenTSLM fine-tuned on Context is Key |
| [`src/agentic_analyst/`](src/agentic_analyst/README.md), `prototypes/` | The first prototype: questions about one KPI series |

## Licence

MIT, see [`LICENSE`](LICENSE). The DABStep tasks and the public datasets used by the benchmarks keep their own
licences; they are downloaded, not committed.
