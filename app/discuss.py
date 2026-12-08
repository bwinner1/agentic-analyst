"""The discussion of a dataset: NOT BUILT YET. The chat under each dataset calls `answer()` below.

Planned (see app/README.md): agents that work out
  a) whether OpenTSLM or another model is the right choice for this data and question, and
  b) which insights the data holds.

What the agents can use, all from timenet_import.catalog:
  list_datasets()            every imported dataset (id, name, description, licence, import record)
  load(dataset_id)           LoadedDataset: .records {label: DataFrame time x signal}, .long(), .units,
                             .record_metadata, .info.imported (intent, plan, findings, reasoning, privacy)
Replace `answer()` with the real agents, and change SUGGESTIONS to what they do best.
"""

from __future__ import annotations

import pandas as pd

from timenet_import.catalog import LoadedDataset

# Shown as buttons above the chat; a click asks the question.
SUGGESTIONS = ["Is OpenTSLM the right model for this data?", "What stands out in this data?",
               "What would a forecast need?"]


def answer(data: LoadedDataset, question: str, history: list[dict]) -> str:
    """The discussion agents go here: take the dataset, the question and the chat so far; return the reply
    (Markdown). `history` holds the earlier messages as {"role": "user" | "assistant", "content": text}."""
    return ("The discussion agents are not connected yet. They will get this dataset "
            f"({len(data.records)} record(s), {len(signal_table(data))} signal(s)) and your question.")


def signal_table(data: LoadedDataset) -> pd.DataFrame:
    """Per signal: how many records hold it, the period, how many values and how many are missing."""
    rows = []
    for signal in sorted({c for f in data.records.values() for c in f.columns}):
        frames = [f[signal] for f in data.records.values() if signal in f]
        values = pd.concat(frames)
        rows.append({"signal": signal, "unit": data.units.get(signal), "records": len(frames),
                     "from": values.index.min(), "to": values.index.max(), "values": int(values.notna().sum()),
                     "missing": int(values.isna().sum())})
    return pd.DataFrame(rows)
