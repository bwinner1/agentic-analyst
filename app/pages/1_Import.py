"""Import: upload a file; a model writes an Import plan; code checks it on the whole file; approve and save."""

from __future__ import annotations

import dataclasses
import sys
import threading
import time
import typing
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from common import chart_frame, logs_dir, model_settings, page_setup, registry, save_upload  # noqa: E402
from timenet_import.agent import ImportRun, run_import  # noqa: E402
from timenet_import.backends import BackendError, make_backend  # noqa: E402
from timenet_import.catalog import save_import_record  # noqa: E402
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402
from timenet_import.profile import profile_file  # noqa: E402
from timenet_import.schema import DatasetCard, ImportPlan, LicenseName  # noqa: E402

STATUS = {"ready": ("success", "The plan passed the check on the whole file."),
          "nothing_to_import": ("info", "The model found nothing to import."),
          "failed": ("error", "No usable plan.")}
SEVERITY_ICON = {"info": ":material/info:", "warning": ":material/warning:"}

page_setup("Import")
st.session_state.setdefault("importing", False)
st.title("Import a file into TimeNet")
st.write("A model reads a summary of the file (what it may see depends on the privacy level on the left) and "
         "writes an import plan. Code applies the plan to the whole file and reports what fails, and the model "
         "corrects it. You see the result before anything is saved.")
cfg = model_settings()


@st.cache_resource(show_spinner="Reading the file...")
def cached_profile(path: str, mtime: float):
    return profile_file(path)


def round_text(rnd) -> str:
    if rnd.plan is None:
        outcome = f"no valid plan ({rnd.error})"
    elif rnd.plan.outcome != "import":
        outcome = f"outcome: {rnd.plan.outcome}"
    else:
        outcome = f"check on the whole file: {rnd.n_errors} error(s), {rnd.n_warnings} warning(s)"
    return f"Round {rnd.number} ({rnd.kind.replace('_', ' ')}): {outcome}. {rnd.seconds:.0f} s."


def request_import(extra: str | None = None) -> None:
    """Button callback: runs before the page is drawn again, so the button is disabled at once."""
    st.session_state.importing = True
    st.session_state.import_extra = extra


def start(path: Path, profile, intent: str, extra: str | None = None) -> None:
    """Run the import loop with live progress, keep the result in the session.

    The loop runs in a worker thread, so this page can keep the progress box alive meanwhile: a ticking
    clock in its label, and a line for every finished round. Streamlit calls stay in this thread."""
    with st.status("Connecting to the model...", expanded=True) as status:
        try:
            backend = make_backend(cfg["backend"], model=cfg["model"], base_url=cfg["base_url"])
        except BackendError as exc:
            status.update(label=f"Could not start: {exc}", state="error")
            return
        model = cfg["model"] or backend.name
        full_intent = " ".join(t for t in (intent.strip(), extra) if t) or None
        status.write(f"Sending the file summary (privacy level '{cfg['privacy']}') to {model}. "
                     "A round usually takes 30 to 140 seconds; the code then checks the plan on the whole file.")
        finished_rounds: list = []
        outcome: dict = {}

        def work() -> None:
            try:
                outcome["run"] = run_import(path, backend, intent=full_intent, privacy=cfg["privacy"], profile=profile,
                                            on_round=finished_rounds.append)
            except Exception as exc:            # shown in the box below, not lost in the thread
                outcome["error"] = exc

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        began, shown = time.monotonic(), 0
        while worker.is_alive() or shown < len(finished_rounds):
            while shown < len(finished_rounds):
                status.write(round_text(finished_rounds[shown]))
                shown += 1
            if worker.is_alive():
                working = "revising the plan" if finished_rounds else "writing an import plan"
                status.update(label=f"The model is {working}... {time.monotonic() - began:.0f} s")
                worker.join(timeout=1)
        if "error" in outcome:
            status.update(label=f"Stopped: {outcome['error']}", state="error")
            return
        run = outcome["run"]
        kind, text = STATUS[run.status]
        status.update(label=f"{text} ({run.seconds:.0f} s)", state="error" if run.status == "failed" else "complete",
                      expanded=False)
    logs_dir().mkdir(parents=True, exist_ok=True)
    run.save_log(logs_dir() / f"{datetime.now():%Y%m%d-%H%M%S}_{path.stem}.json")
    st.session_state.run = run


def record_frame(rec) -> pd.DataFrame:
    frame = pd.DataFrame({sv.spec.name: sv.values for sv in rec.series}, index=pd.to_datetime(rec.times))
    frame.index.name = "time"
    return frame


def show_result(run: ImportRun, path: Path, profile, intent: str) -> None:
    kind, text = STATUS[run.status]
    getattr(st, kind)(text + (f" {run.error}" if run.error else "")
                      + f" {len(run.rounds)} round(s), {run.seconds:.0f} s.")
    for note in run.notes:
        st.caption(note)
    plan = run.plan
    if plan is None:
        return
    if plan.outcome != "import":
        st.write(f"**{plan.outcome.replace('_', ' ')}**: {plan.outcome_reason}")
        st.markdown(plan.reasoning)
        return

    left, right = st.columns([3, 2])
    with left:
        st.subheader("The model's reasoning")
        st.markdown(plan.reasoning)
    with right:
        st.subheader("Findings")
        for f in plan.findings:
            st.markdown(f"{SEVERITY_ICON[f.severity]} {f.message}")
        if not plan.findings:
            st.caption("None.")

    if plan.clarifications:
        st.subheader("Questions for you")
        st.caption("The plan uses the marked option. Change an answer and the model revises the plan.")
        with st.form("answers"):
            for i, c in enumerate(plan.clarifications):
                st.radio(c.question, c.options, index=c.options.index(c.assumed), key=f"answer_{i}")
            if st.form_submit_button("Apply my answers", disabled=st.session_state.importing):
                changed = {c.question: st.session_state[f"answer_{i}"] for i, c in enumerate(plan.clarifications)
                           if st.session_state[f"answer_{i}"] != c.assumed}
                if changed:
                    request_import("Decisions of the person importing: "
                                   + "; ".join(f"{q} -> {a}" for q, a in changed.items()))
                    st.rerun()
                else:
                    st.info("No answer changed.")

    report = run.report
    if report is not None:
        with st.expander("The check on the whole file (Dry run)"):
            st.code(report.summary(max_records=10), language=None)
    if report is not None and report.records:
        st.subheader("Preview")
        labels = [r.label for r in report.records]
        index = labels.index(st.selectbox("Record", labels)) if len(labels) > 1 else 0
        frame = record_frame(report.records[index])
        chart, note = chart_frame(frame)
        if not chart.empty:
            st.line_chart(chart)
        if note:
            st.caption(note)
        st.dataframe(frame.head(500), width="stretch")

    with st.expander("The import plan (JSON)"):
        st.code(plan.model_dump_json(indent=1), language="json")
        st.download_button("Download the plan", plan.model_dump_json(indent=1), file_name=f"{path.stem}_plan.json",
                           mime="application/json")

    if run.status == "ready":
        save_form(run)


def save_form(run: ImportRun) -> None:
    st.subheader("Save as a TimeNet dataset")
    card = run.plan.dataset
    licences = list(typing.get_args(LicenseName))
    with st.form("save"):
        dataset_id = st.text_input("Dataset id (org/name, lowercase)", card.dataset_id)
        name = st.text_input("Name", card.name)
        description = st.text_area("Description", card.description)
        licence = st.selectbox("Licence", licences, index=licences.index(card.license),
                               help="NONE if the data is private or the licence is unknown.")
        replace = st.checkbox("Replace the dataset if it already exists")
        if not st.form_submit_button("Write the dataset", type="primary"):
            return
    try:
        new_card = DatasetCard(**{**card.model_dump(), "dataset_id": dataset_id.strip(), "name": name.strip(),
                                  "description": description.strip(), "license": licence})
        plan = ImportPlan.model_validate({**run.plan.model_dump(), "dataset": new_card.model_dump()})
    except ValidationError as exc:
        st.error(f"Not saved: {exc.errors()[0]['msg']}")
        return
    try:
        with st.spinner("Writing the dataset to TimeNet..."):
            version = write_dataset(to_dataset(dataclasses.replace(run.report, plan=plan)), registry(), replace=replace)
    except FileExistsError:
        st.error(f"'{plan.dataset.dataset_id}' already exists. Tick 'Replace' or choose another id.")
        return
    run.plan = plan
    save_import_record(run, version, registry())
    st.success(f"Saved as {plan.dataset.dataset_id} (version {version.name}).")
    st.session_state.selected_dataset = plan.dataset.dataset_id
    st.page_link("pages/2_Datasets.py", label="Open it on the Datasets page", icon=":material/table_chart:")


uploaded = st.file_uploader("CSV or Excel file", type=["csv", "txt", "tsv", "data", "xlsx", "xlsm", "xls"])
intent = st.text_input("What do you want from this file? (optional)", placeholder="For example: Daily revenue per country.")
if uploaded is None:
    st.session_state.importing = False
    st.stop()
path = save_upload(uploaded)
if st.session_state.get("run_file") != str(path):        # a new file: forget the last result
    st.session_state.pop("run", None)
    st.session_state.run_file = str(path)
profile = cached_profile(str(path), path.stat().st_mtime)
with st.expander(f"What the model will see (privacy level '{cfg['privacy']}')"):
    st.code(profile.render(cfg["privacy"]), language=None)

# The button only sets a flag (request_import); the page then redraws with the button disabled and runs the
# import below it, so a second click is impossible and the progress box appears at once.
st.button("Write an import plan", type="primary", disabled=st.session_state.importing, on_click=request_import,
          help="Disabled while a plan is being written.")
if st.session_state.importing:
    st.session_state.pop("run", None)
    try:
        start(path, profile, intent, st.session_state.get("import_extra"))
    finally:
        st.session_state.importing = False
        st.session_state.import_extra = None
    st.rerun()
if "run" in st.session_state:
    show_result(st.session_state.run, path, profile, intent)
