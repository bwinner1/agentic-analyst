# The website

A Streamlit app with three pages:

| Page | File | What it does |
| --- | --- | --- |
| Import | `pages/1_Import.py` | Upload a CSV or Excel file and optionally say what you want from it. A model writes an Import plan, code checks it on the whole file, and the model corrects it. You see the reasoning, the findings, the check and a chart, answer the model's questions, and approve. The dataset is then written to the local TimeNet registry. |
| Datasets | `pages/2_Datasets.py` | Every imported dataset as charts and tables, how it was imported, and a CSV download. |
| Discuss | `pages/3_Discuss.py` | Ask a question over the selected sources (or load the Sensor Hero Case). Four agents plan, read the documents, compute offline and check every number; you get a verdict, a chart, the proof for each number and an evidence pack. **Demo replay (offline)** in the sidebar replays a real verified run of the hero question without a network. See `docs/DEMO.md`. |

## Run it

```
uv pip install --python .venv/bin/python -e '.[importer,app]'
.venv/bin/streamlit run app/Home.py
```

It opens at http://localhost:8501. Settings come from `.env` (copy `.env.example`): `OPENROUTER_API_KEY` for OpenRouter, `ANTHROPIC_API_KEY` for Claude, `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL` for a local model. You choose the model and privacy level in the sidebar of the Import page.

Uploaded files go to `uploads/`, run logs to `import_logs/`, datasets to `local_registry/`, and how each dataset was imported to `local_registry_imports/`. All four are git-ignored. Set `TIMENET_IMPORT_REGISTRY` to keep datasets somewhere else.

## How the Discuss page works

The page collects the selected sources (imported datasets and documents) into a `Workspace` and hands the question
to `analyst_agents.orchestrator.run_question`, which runs the four agents, the offline sandbox and the Check Gate,
and returns an `AnalystResponse`: the verdict, the summary, the next step, the chart, each checked number with its
source, the generated code and the audit record (times, model calls, cost). `docs/analyst-agents.md` describes the
engine and `docs/DEMO.md` the demo.

Settings come from the sidebar and `.env`, through `common.analyst_settings`. The backend (OpenRouter or a local
model; the analyst agents do not run on Claude) and the privacy level apply to every agent. Each agent's model and
effort can be overridden under **Per-Agent Models (Advanced)**. Below `full` privacy, the models see shapes, summaries and aliases
instead of values and file names (`timenet_import.privacy`). The **Demo replay (offline)** toggle answers the first
hero question from `demo/replay_q01` (see `analyst_agents.replay`), labelled as a replay.

The data of an imported dataset comes from `timenet_import.catalog`:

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

To add another page, put a file in `pages/`; its number sets its place in the menu. Shared helpers (page setup, the model and privacy sidebar, chart thinning) are in `common.py`.

## Tests

`tests/test_import_app.py` and `tests/test_discuss_page.py` render the pages with Streamlit's test harness, without a model or network (the Discuss tests replace the engine with stand-ins and fail if a model is asked). Run them with `.venv/bin/pytest tests/test_import_app.py tests/test_discuss_page.py`.
