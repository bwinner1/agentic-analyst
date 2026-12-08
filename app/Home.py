"""Start page of the website. Run with: .venv/bin/streamlit run app/Home.py"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

from common import CLOUD_RESULTS_NOTE, PRIVACY_HELP, page_setup, registry  # noqa: E402
from timenet_import.catalog import list_datasets  # noqa: E402

page_setup("Home")
st.title("Agentic Analyst")
count = len(list_datasets(registry()))
st.caption(f"Saved datasets on this machine · {count} so far.")

with st.container(border=True):
    st.write("Bring your files together and ask a question in plain English.")
    st.page_link("pages/3_Discuss.py", label="Ask your data",
                 icon=":material/forum:", width="stretch")

steps = st.columns(3, gap="large")
with steps[0]:
    st.subheader("1. Add your files")
    st.write("Upload your own files or load the Sensor Hero Case with sample files from five departments.")
    st.page_link("pages/1_Import.py", label="Import a file", icon=":material/upload_file:")
with steps[1]:
    st.subheader("2. Ask in plain English")
    st.write("Tick the sources you want to use, then type your question or pick a sample question.")
    st.page_link("pages/3_Discuss.py", label="Ask a question", icon=":material/forum:")
with steps[2]:
    st.subheader("3. Get a checked answer")
    st.write("See the verdict, inspect the proof, and check how long it took and whether any calls left your company network.")

with st.expander("What the model may see"):
    for level, text in PRIVACY_HELP.items():
        st.markdown(f"**{level}**: {text}")
    st.markdown(CLOUD_RESULTS_NOTE)
