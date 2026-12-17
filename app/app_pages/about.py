"""How it works: the agents and the code around them, what was measured, and what the system cannot do.

The numbers are those of benchmarks/results/figures/figure_data.csv (the figures in the presentation), copied here
because the website's container holds only app/; tests/test_discuss_page.py checks that both still agree.
The diagram is docs/architecture/architecture.png, copied to app/assets/ for the same reason.
"""

from __future__ import annotations

import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import streamlit as st  # noqa: E402

import common  # noqa: E402

DIAGRAM = APP / "assets" / "architecture.png"
MEASURED_ON = "9 Dec 2026"
MODEL = "Qwen4 35B-A3B"
# (label, right, wrong, total, what was asked); figure_data.csv, figure 09_benchmarks
RESULTS = [
    ("Sensor Hero Case", 19, 0, 20, "10 questions, asked twice"),
    ("Our benchmark", 138, 1, 142, "142 questions on 9 datasets"),
    ("DABStep", 9, 3, 15, "15 public tasks on payment data"),
]
MEDIAN_SECONDS = 45.2          # figure 01: the median answer to the 10 Hero Case questions
COST_USD = 0.015               # figure 08: the OpenRouter bill per answer
STEPS = [
    ("Plan", "Agent", "Which files and which steps; at most one question back to you."),
    ("Read documents", "Agent", "Facts from the PDFs, each with its quote and page number."),
    ("Write the code", "Agent", "Python and DuckDB for this question; repairs its own errors."),
    ("Run it offline", "Code", "A sandbox without network; the data is read-only."),
    ("Audit and write", "Agent", "Checks entity, units, dates and lost rows, then writes the answer."),
    ("Check every number", "Code", "Each number shown must equal a computed value or a quoted page."),
]
LIMITS = [
    "Hard, many-step questions still go wrong: on DABStep's hard tasks it got 3 of 7 right.",
    "A check proves that a number was computed or quoted, not that the analysis asked the right question. "
    "The proof shows the code and the sources, so a person can judge that.",
    "A cloud model, as on the public demo, sees what the privacy level allows. With a local model the same agents "
    "run inside the company network, and nothing leaves it.",
    "Importing a new file takes a model a minute or two; asking about it afterwards does not repeat that work.",
]

common.page_setup("How it works")
st.title("How it works", anchor=False)
st.write("A manager asks in plain words. Language models plan the work, read the documents and write the analysis "
         "code; plain Python runs that code offline, checks every number and keeps the clock. An answer whose "
         "numbers cannot be proven says so instead of guessing.")

st.image(str(DIAGRAM), alt="A question passes four agents (plan, read documents, write the code, audit) and two "
                           "steps of plain code (run it offline, check every number) before the answer and its proof.")
with st.expander("The six steps in words"):
    st.table([{"Step": step, "Done by": who, "What happens": what} for step, who, what in STEPS],
             hide_index=True, alt="The six steps from question to answer, and whether an agent or plain code does each")

st.header("Measured", anchor=False)
st.caption(f"With {MODEL} through OpenRouter, on {MEASURED_ON}.")
with st.grid(5, gap="small"):
    for label, right, _, total, what in RESULTS:
        st.metric(f"{label}: answers right", f"{right} of {total}", help=what, border=True, height="stretch")
    st.metric("Median time per answer", f"{MEDIAN_SECONDS:.1f} s", help="The 10 Sensor Hero Case questions.",
              border=True, height="stretch")
    st.metric("Cloud API cost per answer", f"USD {COST_USD:.3f}", help="What OpenRouter billed for 49 answers.",
              border=True, height="stretch")
hero, ours, dabstep = RESULTS
st.caption(f"Wrong: {hero[2]} of {hero[3]} on the Sensor Hero Case, {ours[2]} of {ours[3]} on our benchmark, "
           f"{dabstep[2]} of {dabstep[3]} on DABStep. The others were withheld: the answer said it could not prove "
           "its numbers.")

st.header("What it cannot do yet", anchor=False)
st.markdown("\n".join(f"- {limit}" for limit in LIMITS))

st.header("Built on", anchor=False)
st.markdown("[TimeNet](https://timenet.ai) holds the imported datasets; an import agent turns a "
            "dropped CSV or Excel file into one, and code checks the whole file before it is saved. The answers use "
            "DuckDB and pandas in the sandbox, and the website is Streamlit.")
st.page_link("app_pages/ask.py", label="Try it on the Sensor Hero Case", icon=":material/arrow_forward:")
