"""Agentic Analyst: drop a file, get a TimeNet dataset, then work with it.

Run with: .venv/bin/streamlit run app/Home.py

Left, the datasets, and "Add dataset" (drag and drop). A dropped file is imported in the background: a model
writes an import plan, code checks it on the whole file, and the dataset is saved as soon as the plan
passes. Meanwhile the list shows the import with a clock. Main: the selected dataset (chart, the
assumptions of the import, the discussion), or the progress of its import.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

import discuss  # noqa: E402
from common import PRIVACY_HELP, chart_frame, logs_dir, model_settings, page_setup, registry, save_upload  # noqa: E402
from common import analyst_settings, uploads_dir  # noqa: E402
from jobs import Job, board  # noqa: E402
from timenet_import.catalog import DatasetInfo, LoadedDataset, delete_dataset, list_datasets, load  # noqa: E402

FILE_TYPES = ["csv", "txt", "tsv", "data", "xlsx", "xlsm", "xls"]
CSS = """<style>
.st-key-dataset_list button {justify-content: flex-start; text-align: left; padding: 0.35rem 0.6rem;}
.st-key-dataset_list button div {justify-content: flex-start;}
.st-key-dataset_list button p {white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
</style>"""

page_setup()
st.html(CSS)
state = st.session_state
state.setdefault("selected", None)            # ("dataset", dataset id) or ("job", job id)
state.setdefault("upload_round", 0)           # a new key empties the drop zone after a drop
jobs = board(registry(), logs_dir())


@st.cache_data(show_spinner="Loading the dataset...", max_entries=8)
def cached_load(dataset_id: str, registry_path: str, stamp: float) -> LoadedDataset:
    return load(dataset_id, Path(registry_path))


def datasets() -> list[DatasetInfo]:
    """Newest import first."""
    return sorted(list_datasets(registry()), key=lambda i: (i.imported or {}).get("imported_at", ""), reverse=True)


def job_states() -> tuple:
    return tuple(sorted((j.id, j.status) for j in jobs.jobs.values()))


def settle(infos: list[DatasetInfo]) -> None:
    """A finished Job becomes its dataset; make sure something sensible is selected."""
    for job in list(jobs.jobs.values()):
        if job.status == "done":
            if state.selected == ("job", job.id):
                state.selected = ("dataset", job.dataset_id)
            st.toast(f"{job.name} is imported.", icon=":material/check_circle:")
            jobs.forget(job.id)
    ids = {i.dataset_id for i in infos}
    kind, key = state.selected or (None, None)
    if (kind == "job" and key not in jobs.jobs) or (kind == "dataset" and key not in ids) or kind is None:
        unfinished = jobs.unfinished()
        state.selected = (("job", unfinished[0].id) if unfinished else
                          ("dataset", infos[0].dataset_id) if infos else None)


def round_text(rnd) -> str:
    if rnd.plan is None:
        outcome = f"no valid plan ({rnd.error})"
    elif rnd.plan.outcome != "import":
        outcome = f"outcome: {rnd.plan.outcome.replace('_', ' ')}"
    else:
        outcome = f"check on the whole file: {rnd.n_errors} error(s), {rnd.n_warnings} warning(s)"
    return f"Round {rnd.number} ({rnd.kind.replace('_', ' ')}): {outcome}. {rnd.seconds:.0f} s."


def source_path(imported: dict) -> Path | None:
    """The uploaded file a dataset came from, for importing it again."""
    path = imported.get("source_path")
    if path and Path(path).is_file():
        return Path(path)
    name = imported.get("source_file")
    found = sorted(uploads_dir().glob(f"*/{name}")) if name else []
    return found[0] if found else None


# --- left: the datasets ----------------------------------------------------------------------------

def drop_zone(cfg: dict, place: str) -> None:
    """Drag and drop; every file dropped starts an import at once."""
    model = cfg["model"] or cfg["backend"]
    with st.expander("Options"):
        st.text_input("What do you want from the file? (optional)", key=f"intent_{place}",
                      placeholder="For example: Daily revenue per branch.")
        st.caption(f"The import uses {model} at privacy level '{cfg['privacy']}': {PRIVACY_HELP[cfg['privacy']]} "
                   "Change both under Settings, the gear at the top left.")
    files = st.file_uploader("Drag and drop CSV or Excel files here, or click Upload", type=FILE_TYPES,
                             accept_multiple_files=True, key=f"drop_{place}_{state.upload_round}")
    if files:
        intent = state.get(f"intent_{place}")
        started = [jobs.start(save_upload(f), cfg, intent=intent) for f in files]
        state.upload_round += 1
        state.selected = ("job", started[0].id)
        st.rerun()


@st.dialog("Add a dataset", width="large")
def add_dialog(cfg: dict) -> None:
    st.write("Drop CSV or Excel files with time series. Each one is imported in the background and appears "
             "on the left; you can keep working meanwhile.")
    drop_zone(cfg, "dialog")


def list_item(label: str, icon: str, target: tuple[str, str]) -> None:
    chosen = state.selected == target
    if st.button(label, icon=icon, key=f"item_{target[0]}_{target[1]}", type="secondary" if chosen else "tertiary",
                 width="stretch", help=label):
        state.selected = target
        st.rerun()


def dataset_list(infos: list[DatasetInfo]) -> None:
    if job_states() != state.get("job_states"):       # an import ended: draw the whole page again
        st.rerun()
    names = {i.dataset_id: i.name for i in infos}
    updating = set()
    with st.container(key="dataset_list", gap=None):
        for job in jobs.unfinished():
            name = names.get(job.replace_id, job.name)
            if job.status == "processing":
                updating.add(job.replace_id)
                list_item(f"{name} · {job.seconds:.0f} s", ":material/progress_activity:", ("job", job.id))
            else:
                list_item(f"{name} · failed", ":material/error:", ("job", job.id))
        for info in infos:
            if info.dataset_id not in updating:
                list_item(info.name, ":material/dataset:", ("dataset", info.dataset_id))
    if not infos and not jobs.jobs:
        st.caption("No dataset yet.")


live_dataset_list = st.fragment(run_every=1)(dataset_list)


# --- main: an import in progress, or one that failed -----------------------------------------------

@st.fragment(run_every=1)
def live_progress(job: Job) -> None:
    if job.status != "processing":
        st.rerun()
    model = job.cfg.get("model") or job.cfg["backend"]
    # Not `with st.status(...)`: leaving a with block marks the box complete, and this one is still running.
    box = st.status(f"{job.step}... {job.seconds:.0f} s", expanded=True, state="running")
    box.write(f"The file summary goes to {model} at privacy level '{job.cfg['privacy']}'. A round usually takes "
              "30 to 140 seconds; code then checks the plan on the whole file and saves the dataset when it "
              "passes. You can add more files meanwhile.")
    for rnd in list(job.rounds):
        box.write(round_text(rnd))


def job_view(job: Job, cfg: dict) -> None:
    st.title(job.name)
    if job.replace_id:
        st.caption(f"Imported again into {job.replace_id}. {job.answers or ''}")
    elif job.intent:
        st.caption(f"Intent: {job.intent}")
    if job.status == "processing":
        live_progress(job)
        return
    st.error(job.error or "The import failed.", icon=":material/error:")
    run = job.run
    if run is not None and run.plan is not None:
        with st.expander("The model's reasoning"):
            st.markdown(run.plan.reasoning)
    if run is not None and run.report is not None:
        with st.expander("The check on the whole file"):
            st.code(run.report.summary(max_records=10), language=None)
    with st.container(horizontal=True):
        if st.button("Try again", icon=":material/refresh:", type="primary",
                     help="With the model and privacy level now chosen under Settings."):
            new = jobs.start(job.file, cfg, intent=job.intent, answers=job.answers, replace_id=job.replace_id)
            jobs.forget(job.id)
            state.selected = ("job", new.id)
            st.rerun()
        if st.button("Remove from the list", icon=":material/close:"):
            jobs.forget(job.id)
            state.selected = None
            st.rerun()


def empty_view(cfg: dict) -> None:
    st.title("Add a dataset to get started")
    st.write("Drop a CSV or Excel file with time series. A model works out how to read it, code checks every "
             "value, and the dataset is saved in TimeNet, ready to explore and discuss.")
    drop_zone(cfg, "main")
    st.page_link("pages/3_Discuss.py", label="Or try the Sensor Hero Case: five departments' files, one question",
                 icon=":material/arrow_forward:")


# --- main: a dataset --------------------------------------------------------------------------------

@st.dialog("Delete this dataset?")
def confirm_delete(info: DatasetInfo) -> None:
    st.write(f"**{info.name}** ({info.dataset_id}) and the record of how it was imported are removed. "
             "The uploaded file is kept.")
    if st.button("Delete", type="primary", icon=":material/delete:"):
        delete_dataset(info.dataset_id, registry())
        state.selected = None
        st.rerun()


def facts(info: DatasetInfo, data: LoadedDataset) -> str:
    signals = {c for f in data.records.values() for c in f.columns}
    starts = [f.index.min() for f in data.records.values() if len(f)]
    ends = [f.index.max() for f in data.records.values() if len(f)]
    meta = next(iter(data.record_metadata.values()), {})
    parts = [f"{len(data.records)} record(s)", f"{len(signals)} signal(s)"]
    if meta.get("frequency"):
        parts.append(meta["frequency"].replace("_", " "))
    if starts:
        parts.append(f"{min(starts):%d %b %Y} to {max(ends):%d %b %Y}")
    if info.imported:
        parts.append(f"from {info.imported['source_file']}")
    return " · ".join(parts)


def chart(info: DatasetInfo, data: LoadedDataset) -> None:
    signals = list(dict.fromkeys(c for f in data.records.values() for c in f.columns))     # in the plan's order
    labels = list(data.records)
    if not signals:
        return
    # Open on the first signal that can be drawn: a text column first in the plan (a status flag) would show no chart.
    numeric = [s for s in signals
               if any(s in f and pd.api.types.is_numeric_dtype(f[s]) for f in data.records.values())]
    left, right = st.columns([1, 2])
    signal = left.selectbox("Signal", signals, index=signals.index(numeric[0]) if numeric else 0,
                            key=f"signal_{info.dataset_id}")
    chosen = (right.multiselect("Records", labels, default=labels[:5], key=f"records_{info.dataset_id}")
              if len(labels) > 1 else labels)
    frame = pd.DataFrame({label: data.records[label][signal] for label in chosen if signal in data.records[label]})
    shown, note = chart_frame(frame)
    if not shown.empty:
        st.line_chart(shown, height=320)
    elif chosen:
        st.caption("This signal is not numeric; see the data below.")
    unit = data.units.get(signal)
    st.caption((f"Unit: {unit}. " if unit else "No unit stated. ") + note)


def assumptions(info: DatasetInfo, cfg: dict) -> None:
    """The model's questions about the file, with the answer it assumed; changing one imports the file again."""
    imported = info.imported or {}
    questions = imported.get("clarifications") or []
    if not questions:
        return
    with st.form(f"answers_{info.dataset_id}", border=True):
        st.markdown("**The import assumed this.** Change an answer and the file is imported again with it.")
        for i, c in enumerate(questions):
            index = c["options"].index(c["assumed"]) if c["assumed"] in c["options"] else 0
            st.radio(c["question"], c["options"], index=index, key=f"answer_{info.dataset_id}_{i}")
        if not st.form_submit_button("Import again with my answers", icon=":material/refresh:"):
            return
    changed = {c["question"]: state[f"answer_{info.dataset_id}_{i}"] for i, c in enumerate(questions)
               if state[f"answer_{info.dataset_id}_{i}"] != c["assumed"]}
    path = source_path(imported)
    if not changed:
        st.info("No answer changed.")
    elif path is None:
        st.error("The uploaded file is no longer in uploads/. Add it again.")
    else:
        answers = "Decisions of the person importing: " + "; ".join(f"{q} -> {a}" for q, a in changed.items())
        new = jobs.start(path, {**cfg, "privacy": imported.get("privacy", cfg["privacy"])},
                         intent=imported.get("intent"), answers=answers, replace_id=info.dataset_id)
        state.selected = ("job", new.id)
        st.rerun()


def import_details(info: DatasetInfo) -> None:
    imported = info.imported
    if not imported:
        return
    with st.expander("How it was imported"):
        backend = imported.get("backend") or {}
        model = backend.get("model") or backend.get("backend", "a model")
        intent = f" Intent: *{imported['intent']}*" if imported.get("intent") else " No intent was given."
        st.markdown(f"From **{imported['source_file']}** on {imported['imported_at'][:10]}, by {model} at privacy "
                    f"level '{imported['privacy']}', in {imported['rounds']} round(s) and "
                    f"{imported.get('seconds', 0):.0f} s.{intent}")
        tabs = st.tabs(["Reasoning", "Findings", "Check on the whole file", "What the model was sent", "Plan"])
        tabs[0].markdown(imported["reasoning"])
        for f in imported["findings"]:
            tabs[1].markdown(f"- {f['message']}")
        if not imported["findings"]:
            tabs[1].caption("None.")
        tabs[2].code(imported.get("dry_run") or "Not recorded.", language=None)
        tabs[3].code(imported.get("profile") or "Not recorded for this import.", language=None)
        plan_json = json.dumps(imported["plan"], indent=1, ensure_ascii=False)
        tabs[4].download_button("Download the import plan", plan_json, icon=":material/download:",
                                file_name=f"{info.dataset_id.replace('/', '_')}_plan.json", mime="application/json")
        tabs[4].code(plan_json, language="json")


def data_table(info: DatasetInfo, data: LoadedDataset) -> None:
    with st.expander("Data"):
        labels = list(data.records)
        label = (st.selectbox("Record", labels, key=f"table_{info.dataset_id}") if len(labels) > 1 else labels[0])
        st.dataframe(data.records[label], width="stretch")


def show_message(message: dict) -> None:
    st.markdown(message["content"])
    chart_path = message.get("chart")
    if chart_path and Path(chart_path).is_file():
        st.image(chart_path)


def ask(data: LoadedDataset, question: str, earlier: list[dict], cfg: dict) -> dict:
    """Ask the analyst agents (app/discuss.py) and show the steps while they work; returns the reply message."""
    try:
        settings = analyst_settings(cfg)
    except ValueError as exc:                     # Claude: the analyst agents run on OpenRouter or a local model
        st.markdown(str(exc))
        return {"role": "assistant", "content": str(exc)}
    box = st.status("Working on it...", expanded=True)      # no with-block: it would show done at once

    def on_status(step: str, label: str, state: str, seconds: float | None) -> None:
        marker = {"complete": "✓ ", "error": "✗ "}.get(state, "")
        box.write(f"{marker}{label}" + (f" ({seconds:.0f} s)" if seconds is not None else ""))

    response = discuss.respond(data, question, earlier, settings=settings, on_status=on_status)
    box.update(label=f"Done in {response.audit.total_duration_sec:.0f} s", state="complete", expanded=False)
    # "clarification" goes back with the history: the agents ask at most one clarifying question per conversation
    message = {"role": "assistant", "content": discuss.reply_markdown(response),
               "chart": response.chart_path if response.status == "answered" else None,
               "clarification": response.status == "needs_clarification"}
    show_message(message)
    return message


def discussion(info: DatasetInfo, data: LoadedDataset, cfg: dict) -> None:
    st.subheader("Ask about the data")
    st.caption("Analyst agents answer by writing Python that runs offline on this dataset; every number in the "
               "reply is checked against what the code computed.")
    history = state.setdefault(f"chat_{info.dataset_id}", [])
    question = None
    with st.container(horizontal=True):
        for i, suggestion in enumerate(discuss.SUGGESTIONS):
            if st.button(suggestion, key=f"suggest_{info.dataset_id}_{i}", icon=":material/arrow_outward:"):
                question = suggestion
    log = st.container()
    for message in history:
        with log.chat_message(message["role"]):
            show_message(message)
    # In a container, the chat box stays under the messages. Pinned to the bottom of the page, it would make
    # Streamlit open every dataset scrolled down to the chat, past the chart.
    question = st.container().chat_input(f"Ask about {info.name}", key=f"ask_{info.dataset_id}") or question
    if question:
        earlier = list(history)
        history.append({"role": "user", "content": question})
        log.chat_message("user").markdown(question)
        with log.chat_message("assistant"):
            history.append(ask(data, question, earlier, cfg))


def dataset_view(info: DatasetInfo, cfg: dict) -> None:
    manifest = info.path / "manifest.json"
    data = cached_load(info.dataset_id, str(registry()), manifest.stat().st_mtime if manifest.exists() else 0.0)
    title, menu = st.columns([12, 1], vertical_alignment="center")
    title.title(info.name)
    with menu.popover("", icon=":material/more_vert:", help="Download or delete"):
        st.download_button("Download as CSV", lambda: data.long().to_csv(index=False), icon=":material/download:",
                           file_name=f"{info.dataset_id.replace('/', '_')}.csv", mime="text/csv",
                           help="One row per value: time, record, signal, value.")
        if st.button("Delete dataset", icon=":material/delete:"):
            confirm_delete(info)
    st.caption(facts(info, data))
    st.write(info.description)
    chart(info, data)
    assumptions(info, cfg)
    data_table(info, data)
    import_details(info)
    discussion(info, data, cfg)


# --- the page ---------------------------------------------------------------------------------------

infos = datasets()
settle(infos)
state.job_states = job_states()

with st.sidebar:
    head, gear = st.columns([4, 1], vertical_alignment="center")
    head.markdown("### Datasets")
    with gear.popover("", icon=":material/settings:", help="Model and privacy"):
        cfg = model_settings(st)
    if st.button("Add dataset", icon=":material/add:", width="stretch"):
        add_dialog(cfg)
    # The analyst workspace asks across several datasets and PDFs; the Sensor Hero Case loads there in one click.
    st.page_link("pages/3_Discuss.py", label="Ask across datasets and PDFs", icon=":material/forum:",
                 help="Several datasets and documents at once, with the proof for every number. "
                      "The Sensor Hero Case (five departments' files) loads there in one click.")
    (live_dataset_list if jobs.busy() else dataset_list)(infos)

kind, key = state.selected or (None, None)
if kind == "job":
    job_view(jobs.jobs[key], cfg)
elif kind == "dataset":
    dataset_view(next(i for i in infos if i.dataset_id == key), cfg)
else:
    empty_view(cfg)
