# The website

Three pages in a bar at the top (`Home.py` holds the navigation; the pages are in `app_pages/`):

- **Ask** (`ask.py`, the first page): questions over several datasets and documents (PDFs) at once. Left, the sources: the Sensor Hero Case in one click, or your own files. Right, the conversation: each answer with its verdict, chart, the proof for every number, the evidence packs and what the run cost. **Demo replay (offline)** in the sidebar replays a real verified run of the first hero question without a network (see `docs/DEMO.md`).
- **Datasets** (`datasets.py`), laid out like NotebookLM. Left, the datasets: "Add dataset" opens a drop zone. Every file dropped there is imported in the background: a model writes an Import plan, code checks it on the whole file, the model corrects it, and the dataset is saved in the local TimeNet registry as soon as the plan passes. Meanwhile the file is in the list with a clock. Several files can be imported at once, and closing the browser does not stop an import. The gear holds the settings: model and privacy level (default: OpenRouter Nemotron at `masked`). Middle, the selected dataset: a chart; the assumptions the model made, which you can change, and the file is then imported again with your answers; the data; how it was imported (reasoning, findings, the check on the whole file, what the model was sent, the plan); and **Ask about the data**: suggested questions and a chat answered by the analyst agents (see below). The ⋮ menu downloads the dataset as CSV or deletes it.
- **How it works** (`about.py`): the architecture diagram, the measured results and the limits. Its copies of the numbers (from `benchmarks/results/figures/figure_data.csv`) and of the diagram (`app/assets/architecture.png`, from `docs/architecture/`) are checked against the originals by `tests/test_discuss_page.py`, because the container image holds only `app/`.

An import that fails says why, with "Try again" (with the settings now chosen) and "Remove from the list". If the model's dataset id is taken, the next free one is used (`local/sales-2`).

| File | What it holds |
| --- | --- |
| `Home.py` | The entry point: the navigation between the three pages |
| `app_pages/ask.py`, `app_pages/datasets.py`, `app_pages/about.py` | The pages |
| `jobs.py` | Imports in the background: one thread per file, the dataset saved when the plan passes |
| `discuss.py` | `respond()` and `answer()`: the dataset chat's link to the analyst agents (`src/analyst_agents`), and the suggested questions |
| `common.py` | Page setup, the model and privacy settings, the step log shown while the agents work, uploads, chart thinning |
| `assets/` | The architecture diagram shown on How it works |

The look (colours for light and dark mode) is in `.streamlit/config.toml`. It keeps Streamlit's bundled font, so a visitor's browser loads nothing from a font service.

## Run it

```
uv pip install --python .venv/bin/python -e '.[importer,app,analyst]'
.venv/bin/streamlit run app/Home.py
```

It opens at http://localhost:8501. Settings come from `.env` (copy `.env.example`): `OPENROUTER_API_KEY` for OpenRouter, `ANTHROPIC_API_KEY` for Claude, `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL` for a local model. You choose the model and privacy level in the sidebar (on Datasets, under the gear).

**As a public website** (`Dockerfile`, `deploy/cloudrun/README.md`), set `ANALYST_PUBLIC_DEMO=1`: the sidebar then offers no backend, model, server address or per-agent model, because visitors spend the operator's key and the engine refuses anything but the default cloud models. Every page says that the data is shared and temporary, and Demo replay starts switched on.

**On Windows and Linux** there is nothing to set. The analyst agents' code runs in a sandbox with an OS boundary of its own: on Windows a fresh AppContainer per run, on Linux a kernel (seccomp) filter per run. Either way a run has no network and cannot start programs or read the app's environment, where the API key is. **On macOS**, set `ANALYST_SANDBOX_ISOLATION=external` in `.env`, and only where the app runs in a container or VM that can reach nothing but the model service: there the container is the boundary. Without the setting, every question is answered with "The sandbox is not set up on this computer" before any model is asked. Imports do not need it.

Uploaded files go to `uploads/`, run logs to `import_logs/`, datasets to `local_registry/`, and how each dataset was imported to `local_registry_imports/`. All four are git-ignored. Set `TIMENET_IMPORT_REGISTRY` to keep datasets somewhere else.

## The discussion

Under every dataset there are suggested questions and a chat. Both call `respond(data, question, history)` in `discuss.py`, which asks the analyst agents in `src/analyst_agents` (see `docs/analyst-agents.md`) about this one dataset. Per question a planner picks the sources, a code writer's Python runs in an offline sandbox on the data, and a verifier checks every number in the reply against what the code computed; if a check fails, the reply says so instead of giving an answer. The chat shows the steps while they run, the reply, the agents' chart and how many numbers were checked.

The agents use the gear's settings: backend (OpenRouter or a local model; not Claude), and privacy level. With OpenRouter they keep their own default model (`qwen/qwen4-35b-a3b`, `ANALYST_MODEL` in `.env`) unless you type another model under the gear; that model is paid, so an OpenRouter key without credit needs a free model there, such as `nvidia/nemotron-3.5-super-vl:free`. The Ask page asks the same agents over several datasets and documents at once.

## The Ask page

The page collects the selected sources (imported datasets and documents) into a `Workspace` and hands the question
to `analyst_agents.orchestrator.run_question`, which runs the four agents, the offline sandbox and the Check Gate,
and returns an `AnalystResponse`: the verdict, the summary, the next step, the chart, each checked number with its
source, the generated code and the audit record (times, model calls, cost). Each agent's model and effort can be
overridden under **Models per agent** in the sidebar. Below `full` privacy, the models see shapes, summaries and
aliases (`doc1`, `doc2`) instead of values and file names (`timenet_import.privacy`). The **Demo replay (offline)**
toggle answers the first hero question from `demo/replay_q01` (see `analyst_agents.replay`), labelled as a replay.
`docs/analyst-agents.md` describes the engine and `docs/DEMO.md` the demo.

Everything about the data comes from `timenet_import.catalog`:

```python
from timenet_import.catalog import list_datasets, load

infos = list_datasets()                # every imported dataset: id, name, description, licence, .imported
data = load("local/basel-hotel-arrivals")
data.records                           # {record label: DataFrame}, one row per time, one column per signal
data.long()                            # one table: time, record, signal, value
data.units                             # {signal: unit or unit label, or None}
data.record_metadata                   # per record: entity, frequency, time zone, source file
data.info.imported                     # intent, privacy level, model, plan, findings, reasoning of the import
```

## Tests

`tests/test_import_app.py` runs the site with Streamlit's test harness and a scripted model instead of a real one, without network: dropping a file, the import in the background, a second file with the same id, changed answers, a failed import, the chat (with the agents replaced by a stand-in). It also tests the catalog. Run it with `.venv/bin/pytest tests/test_import_app.py`.
`tests/test_discuss_page.py` does the same for the Ask page (the engine replaced by stand-ins that fail the test if a model is asked), including the demo replay.
