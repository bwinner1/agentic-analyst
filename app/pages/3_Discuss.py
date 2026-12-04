"""Discuss: the agentic discussion of imported data. NOT BUILT YET: this page is the starting point.

Planned (see app/README.md): agents that work out
  a) whether OpenTSLM or another model is the right choice for this data and question, and
  b) which insights the data holds.

What the agents can use, all from timenet_import.catalog:
  list_datasets()            every imported dataset (id, name, description, licence, import record)
  load(dataset_id)           LoadedDataset: .records {label: DataFrame time x signal}, .long(), .units,
                             .record_metadata, .info.imported (intent, plan, findings, reasoning, privacy)
Replace `answer()` below with the real agents; the rest of the page can stay.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from common import page_setup, registry  # noqa: E402
from timenet_import.catalog import LoadedDataset, list_datasets, load  # noqa: E402

page_setup("Discuss")
st.title("Discuss the data")
st.info("This page is for the agentic discussion: is OpenTSLM or another model the right choice for this data, "
        "and what does the data show? It is not connected yet. Until then it shows what the agents will get.")


def answer(data: LoadedDataset, question: str, history: list[dict]) -> str:
    """The discussion agents go here: take the dataset, the question and the chat so far; return the reply."""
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


infos = list_datasets(registry())
if not infos:
    st.page_link("pages/1_Import.py", label="Import a file first", icon=":material/upload_file:")
    st.stop()
ids = [i.dataset_id for i in infos]
selected = st.session_state.get("selected_dataset")
dataset_id = st.selectbox("Dataset", ids, index=ids.index(selected) if selected in ids else 0,
                          format_func=lambda i: f"{infos[ids.index(i)].name} ({i})")
st.session_state.selected_dataset = dataset_id
data = load(dataset_id, registry())

with st.expander("What the agents get", expanded=True):
    st.dataframe(signal_table(data), width="stretch", hide_index=True)
    imported = data.info.imported
    if imported:
        st.markdown(f"Import context: intent *{imported.get('intent') or 'none'}*, privacy '{imported['privacy']}', "
                    f"{len(imported['findings'])} finding(s).")

history = st.session_state.setdefault(f"discussion_{dataset_id}", [])
for message in history:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
if question := st.chat_input("Ask about this dataset"):
    history.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    reply = answer(data, question, history)
    history.append({"role": "assistant", "content": reply})
    with st.chat_message("assistant"):
        st.markdown(reply)
