"""OpenAnalyst, the website: the navigation between its three pages.

Run with: .venv/bin/streamlit run app/Home.py

  Ask           app_pages/ask.py       questions over several datasets and documents, with the proof for every number
  Datasets      app_pages/datasets.py  drop a file, get a TimeNet dataset; its chart, its import and a chat about it
  How it works  app_pages/about.py     the agents, the measured results and the limits
"""

from __future__ import annotations

import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
for folder in (APP.parent, APP):            # the repository (benchmarks/) and app/ (common, discuss, jobs)
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import streamlit as st  # noqa: E402

PAGES = APP / "app_pages"

page = st.navigation([
    st.Page(PAGES / "ask.py", title="Ask", icon=":material/forum:", default=True,
            help="Ask across several departments' files at once. Every number in the answer is checked against "
                 "the code that computed it or a quoted page, and the proof is one click away."),
    st.Page(PAGES / "datasets.py", title="Datasets", icon=":material/database:", url_path="datasets",
            help="Drop a CSV or Excel file and an import agent turns it into a clean TimeNet dataset. Explore its "
                 "chart, see how it was imported and ask about it."),
    st.Page(PAGES / "about.py", title="How it works", icon=":material/account_tree:", url_path="how-it-works",
            help="The four agents and the code around them, the measured results and what the system cannot do."),
], position="top")
page.run()
