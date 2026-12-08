# The website

One page, laid out like NotebookLM:

- **Left: the datasets.** "Add dataset" opens a drop zone. Every file dropped there is imported in the background: a model writes an Import plan, code checks it on the whole file, the model corrects it, and the dataset is saved in the local TimeNet registry as soon as the plan passes. Meanwhile the file is in the list with a clock. Several files can be imported at once, and closing the browser does not stop an import. The gear holds the settings: model and privacy level (default: OpenRouter Nemotron at `masked`).
- **Middle: the selected dataset.** A chart; the assumptions the model made, which you can change, and the file is then imported again with your answers; the data; how it was imported (reasoning, findings, the check on the whole file, what the model was sent, the plan); and **next steps**: suggested questions and a chat for the discussion agents, which are not built yet (see below). The ⋮ menu downloads the dataset as CSV or deletes it.

An import that fails says why, with "Try again" (with the settings now chosen) and "Remove from the list". If the model's dataset id is taken, the next free one is used (`local/sales-2`).

| File | What it holds |
| --- | --- |
| `Home.py` | The page |
| `jobs.py` | Imports in the background: one thread per file, the dataset saved when the plan passes |
| `discuss.py` | `answer()`, the hook for the discussion agents, and the suggested questions |
| `common.py` | Page setup, the model and privacy settings, uploads, chart thinning |

## Run it

```
uv pip install --python .venv/bin/python -e '.[importer,app]'
.venv/bin/streamlit run app/Home.py
```

It opens at http://localhost:8501. Settings come from `.env` (copy `.env.example`): `OPENROUTER_API_KEY` for OpenRouter, `ANTHROPIC_API_KEY` for Claude, `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL` for a local model. You choose the model and privacy level under the gear at the top left.

Uploaded files go to `uploads/`, run logs to `import_logs/`, datasets to `local_registry/`, and how each dataset was imported to `local_registry_imports/`. All four are git-ignored. Set `TIMENET_IMPORT_REGISTRY` to keep datasets somewhere else.

## Building the discussion

Under every dataset there are suggested questions and a chat. Both call `answer(data, question, history)` in `discuss.py`, which returns a placeholder; replace it with the agents, and change `SUGGESTIONS` to what they do best. Everything about the data comes from `timenet_import.catalog`:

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

Two things to keep in mind:
- **Privacy.** The settings let the user choose what a model may see. The discussion agents should respect the same choice. A dataset's privacy level at import is in `data.info.imported["privacy"]`. Anything sent to a cloud model at `masked` or `schema` should be summaries, not values. `timenet_import.privacy` has the helpers.
- **Models.** `timenet_import.backends.make_backend("openrouter" | "local" | "claude")` gives the same model choice as the settings. Its `propose()` is specific to Import plans, but `backend.client` is the underlying OpenAI or Anthropic client.

## Tests

`tests/test_import_app.py` runs the site with Streamlit's test harness and a scripted model instead of a real one, without network: dropping a file, the import in the background, a second file with the same id, changed answers, a failed import, the chat. It also tests the catalog. Run it with `.venv/bin/pytest tests/test_import_app.py`.
