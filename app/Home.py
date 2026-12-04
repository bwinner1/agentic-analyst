"""Start page of the website. Run with: .venv/bin/streamlit run app/Home.py"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

from common import PRIVACY_HELP, page_setup, registry  # noqa: E402
from timenet_import.catalog import list_datasets  # noqa: E402

page_setup("Home")
st.title("Agentic Analyst")
st.write("Turn time series that are lying around in CSV and Excel files into datasets you can question. "
         "A model works out how to read each file; code checks every value; nothing is saved until you approve it.")

steps = st.columns(3)
with steps[0]:
    st.subheader("1. Import")
    st.write("Upload a file. A model writes an import plan, code checks it on the whole file, and you approve it.")
    st.page_link("pages/1_Import.py", label="Import a file", icon=":material/upload_file:")
with steps[1]:
    st.subheader("2. Datasets")
    st.write("Browse what has been imported: every series as a chart and a table, and how it was imported.")
    st.page_link("pages/2_Datasets.py", label="Open the datasets", icon=":material/table_chart:")
with steps[2]:
    st.subheader("3. Discuss")
    st.write("Ask whether OpenTSLM or another model suits the data, and what the data shows.")
    st.page_link("pages/3_Discuss.py", label="Discuss the data", icon=":material/forum:")

count = len(list_datasets(registry()))
st.caption(f"Datasets are stored in a local TimeNet registry at `{registry()}`: {count} so far.")

with st.expander("What the model may see"):
    for level, text in PRIVACY_HELP.items():
        st.markdown(f"**{level}**: {text}")
    st.markdown("With a local model, nothing leaves this machine at any level.")
