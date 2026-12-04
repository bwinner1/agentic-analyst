"""Datasets: everything imported so far, as charts and tables, and how each dataset was imported."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from common import chart_frame, page_setup, registry  # noqa: E402
from timenet_import.catalog import list_datasets, load  # noqa: E402

page_setup("Datasets")
st.title("Imported datasets")

infos = list_datasets(registry())
if not infos:
    st.info("No dataset has been imported yet.")
    st.page_link("pages/1_Import.py", label="Import a file", icon=":material/upload_file:")
    st.stop()


@st.cache_data(show_spinner="Loading the dataset...")
def cached_load(dataset_id: str, version: str, registry_path: str):
    return load(dataset_id, Path(registry_path))


labels = [f"{i.name} ({i.dataset_id})" for i in infos]
ids = [i.dataset_id for i in infos]
selected = st.session_state.get("selected_dataset")
choice = st.selectbox("Dataset", labels, index=ids.index(selected) if selected in ids else 0)
info = infos[labels.index(choice)]
st.session_state.selected_dataset = info.dataset_id
data = cached_load(info.dataset_id, info.version, str(registry()))

st.write(info.description)
signals = sorted({c for frame in data.records.values() for c in frame.columns})
columns = st.columns(4)
columns[0].metric("Records", len(data.records))
columns[1].metric("Signals", len(signals))
columns[2].metric("Values", f"{sum(f.size for f in data.records.values()):,}")
columns[3].metric("Licence", info.license)

if info.imported:
    imp = info.imported
    with st.expander("How it was imported"):
        model = imp["backend"].get("model", imp["backend"].get("backend"))
        st.markdown(f"From **{imp['source_file']}** on {imp['imported_at'][:10]}, by {model} at privacy level "
                    f"'{imp['privacy']}', in {imp['rounds']} round(s)."
                    + (f" Intent: *{imp['intent']}*" if imp.get("intent") else ""))
        st.markdown(imp["reasoning"])
        for f in imp["findings"]:
            st.markdown(f"- {f['message']}")

st.subheader("Chart")
signal = st.selectbox("Signal", signals)
record_labels = list(data.records)
chosen = st.multiselect("Records", record_labels, default=record_labels[:3]) if len(record_labels) > 1 else record_labels
if chosen:
    frame = pd.DataFrame({label: data.records[label][signal] for label in chosen if signal in data.records[label]})
    chart, note = chart_frame(frame)
    if not chart.empty:
        st.line_chart(chart)
    else:
        st.caption("This signal is not numeric; see the table.")
    unit = data.units.get(signal)
    st.caption((f"Unit: {unit}. " if unit else "No unit stated. ") + note)

st.subheader("Table")
table_record = st.selectbox("Record to show", record_labels) if len(record_labels) > 1 else record_labels[0]
st.dataframe(data.records[table_record], width="stretch")
st.download_button("Download all values as CSV (time, record, signal, value)", data.long().to_csv(index=False),
                   file_name=f"{info.dataset_id.replace('/', '_')}.csv", mime="text/csv")

st.page_link("pages/3_Discuss.py", label="Discuss this dataset", icon=":material/forum:")
