"""Ask: questions over the datasets and documents ticked on this page, answered by the analyst agents.

Left, the sources (the Sensor Hero Case in one click, or your own files). Right, the conversation: each answer
with its verdict, the proof for every number, the evidence packs and what the run cost.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

APP = Path(__file__).resolve().parents[1]
for folder in (APP.parent, APP):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import streamlit as st  # noqa: E402
from streamlit.typing import UploadedFile  # noqa: E402

import common  # noqa: E402
from analyst_agents import config, exporter, orchestrator, replay  # noqa: E402
from analyst_agents.documents import DocumentStore  # noqa: E402
from analyst_agents.schemas import AnalystResponse, AuditRecord  # noqa: E402
from analyst_agents.workspace import Workspace  # noqa: E402
from benchmarks import generate_sensor_case  # noqa: E402
from timenet_import import agent, backends  # noqa: E402
from timenet_import.catalog import list_datasets, save_import_record  # noqa: E402
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402

DEPARTMENTS = ("Quality", "Production", "Facilities", "Maintenance", "Procurement", "Other")
HERO_QUESTIONS = (
    "Supplier says the sensor broke because it was too hot. True?",
    "What other evidence could explain why sensor S-402 failed?",
    "Did any sensor exceed the 85°C limit in September?",
)
INTRO = ("Tick the sources, then ask in plain words. The agents plan the work, write Python that runs offline on the "
         "files, and check every number in the answer against what the code computed or a quoted page.")
HERO_CASE = ("A sensor failed and its supplier blames the heat. Five departments hold the evidence: the claim letter, "
             "the sensor logs, the hall climate, the work orders and the datasheet.")
NO_SOURCES = "The analyst is not connected yet to any source: tick a source on the left or load the Sensor Hero Case."
MISSING_KEY = ("No OpenRouter key is set where this app runs, so the cloud model cannot be asked. Open the sidebar "
               "(top left) and choose a local model, or ask your IT team to set up the OpenRouter key.")
PUBLIC_NO_KEY = ("Live questions are switched off on this demo right now. The first suggested question still works: "
                 "it replays a recorded run while Demo replay in the sidebar is on.")
CLOUD_HELP = ("The cloud model sees what the privacy level allows, and the results the analyst computes. "
              "A local model keeps everything on your network.")
SOURCE_KEY = "analyst_source:"
REPLAY_STEP_PAUSE = 0.6     # seconds per recorded step: enough to read, quick enough for a demo
STATUS_LABELS = {
    "needs_analyst_review": "Needs analyst review",
    "needs_clarification": "One question first",
    "out_of_coverage": "Outside source coverage",
    "declined": "Question declined",
}
ALARMING = {"SPEC EXCEEDED", "CLAIM CONFIRMED"}       # the same colours as the evidence pack (exporter.py)


# --- the sidebar ------------------------------------------------------------------------------------

def model_overview(cfg: dict) -> None:
    """Which model answers; each agent's model and effort can be changed, except on the public demo."""
    defaults = None
    if cfg["backend"] != "claude":
        defaults = config.AnalystSettings.from_env(backend=cfg["backend"], model=common.analyst_model(cfg))
        st.caption(f"Questions are answered by {defaults.agent('planner').model}.")
    if common.public_demo():
        return
    efforts = ["low", "medium", "high"]
    with st.expander("Models per agent"):
        importer = config.AGENT_ROLES["importer"]
        st.markdown(f"**{importer['name']}**")
        st.caption(importer["why"])
        st.caption(f"Uses the model above: {cfg['model'] or 'server default'}")
        for role in config.ROLES:
            info = config.AGENT_ROLES[role]
            st.markdown(f"**{info['name']}**")
            st.caption(info["why"])
            st.text_input(f"{role.title()} model", placeholder=defaults.agent(role).model if defaults else None,
                          key=f"analyst_model_{role}", persist_state="session")
            st.selectbox(f"{role.title()} effort", efforts, index=efforts.index(config.DEFAULT_EFFORTS[role]),
                         key=f"analyst_effort_{role}", persist_state="session")


def show_privacy(slot, settings: config.AnalystSettings | None, audit: AuditRecord | None,
                 replayed: bool = False) -> None:
    """Where the data goes, next to the title; after a run, how long it took."""
    with slot.container(horizontal=True, vertical_alignment="center", gap="small", width="content"):
        if settings is None:
            st.badge("Choose an analyst model", icon=":material/warning:", color="orange")
        elif settings.is_local_inference:
            if audit and audit.is_local_inference and not replayed:        # a replay's calls are not this session's
                st.badge(f"Local model · {audit.external_network_calls:,} external calls", icon=":material/lock:",
                         color="green")
            else:
                st.badge("Local model · data stays on your network", icon=":material/lock:", color="green")
        else:
            st.badge(f"Cloud model · privacy level {settings.privacy}", icon=":material/cloud:", color="orange",
                     help=CLOUD_HELP)
        if audit:
            st.caption(f"Last run{' (replay)' if replayed else ''}: {audit.total_duration_sec:.1f} s")


# --- the sources ------------------------------------------------------------------------------------

def source_key(source_id: str, *, dataset: bool) -> str:
    kind = "dataset" if dataset else "document"
    return f"{SOURCE_KEY}{kind}:{source_id}"


def load_hero_case(registry: Path) -> None:
    try:
        with st.spinner("Loading the five departments' files…"):
            folder = generate_sensor_case.HERO_DIR
            generate_sensor_case.generate(folder)
            sources = generate_sensor_case.load_into_registries(
                folder, registry=registry, docs_root=config.docs_dir(registry),
            )
    except Exception as exc:
        st.error("The Sensor Hero Case could not be loaded.")
        with st.expander("Technical details"):
            st.text(f"{type(exc).__name__}: {exc}")
        return

    for key in list(st.session_state):
        if key.startswith(SOURCE_KEY):
            st.session_state[key] = False
    for dataset_id in sources["datasets"]:
        st.session_state[source_key(dataset_id, dataset=True)] = True
    for doc_id in sources["documents"]:
        st.session_state[source_key(doc_id, dataset=False)] = True
    st.rerun()


def add_upload(upload: UploadedFile, department: str, cfg: dict, registry: Path, store: DocumentStore) -> None:
    path = common.save_upload(upload)
    if path.suffix.lower() in {".pdf", ".md", ".json"}:
        doc = store.add_file(path, department=department)
        st.session_state[source_key(doc.doc_id, dataset=False)] = True
        return

    try:
        backend = backends.make_backend(cfg["backend"], model=cfg["model"], base_url=cfg["base_url"])
        run = agent.run_import(path, backend, privacy=cfg["privacy"])
        if run.status == "ready" and run.report is not None:
            dataset = to_dataset(run.report)
            version = write_dataset(dataset, registry)
        else:
            dataset = None
    except Exception:
        dataset = None

    if dataset is None:
        doc = store.add_file(path, department=department)
        st.session_state[source_key(doc.doc_id, dataset=False)] = True
        st.info(f"Saved {upload.name} as an attachment so you can still ask about it.")
        return

    st.session_state[source_key(dataset.metadata.dataset_id, dataset=True)] = True
    try:
        record = save_import_record(run, version, registry)
        # The catalog reads department from the import record. Keep the other import details as written.
        details = json.loads(record.read_text(encoding="utf-8"))
        details["department"] = department
        with TemporaryDirectory(dir=record.parent) as directory:
            updated = Path(directory) / record.name
            updated.write_text(json.dumps(details, ensure_ascii=False, indent=1), encoding="utf-8")
            updated.replace(record)
    except (OSError, ValueError):
        st.warning(f"Saved {upload.name}, but its import details could not be updated.")


def add_files(registry: Path, cfg: dict, store: DocumentStore) -> None:
    with st.expander("Add your own files", icon=":material/upload_file:"):
        department = st.selectbox("Department", DEPARTMENTS, key="analyst_department")
        uploads = st.file_uploader("Tables or documents", accept_multiple_files=True,
                                   type=["csv", "xlsx", "xls", "txt", "pdf", "md", "json"], key="analyst_uploads")
        st.caption("A table goes through the import agent first, which takes a minute or two. PDF, Markdown and "
                   "JSON files are read as documents.")
        processed = st.session_state.setdefault("analyst_processed_files", set())
        for upload in uploads:
            if upload.file_id in processed:
                continue
            processed.add(upload.file_id)
            with st.spinner(f"Adding {upload.name}…"):
                try:
                    add_upload(upload, department, cfg, registry, store)
                except Exception as exc:
                    st.error(f"Could not add {upload.name}.")
                    with st.expander("Technical details"):
                        st.text(f"{type(exc).__name__}: {exc}")


def show_sources(registry: Path, cfg: dict) -> tuple[list[str], list[str]]:
    store = DocumentStore(config.docs_dir(registry))
    st.subheader("Sources", anchor=False)
    first_visit = not list_datasets(registry) and not store.list()
    if st.button("Load the Sensor Hero Case", key="load_sensor_hero", icon=":material/factory:",
                 type="primary" if first_visit else "secondary", width="stretch"):
        load_hero_case(registry)
    st.caption(HERO_CASE)
    add_files(registry, cfg, store)

    cards = Workspace.everything(registry=registry, store=store).source_cards()
    count = st.empty()
    datasets, documents = [], []
    for card in cards:
        dataset = card.kind == "timenet"
        key = source_key(card.source_id, dataset=dataset)
        # A source this session has not seen yet starts ticked: on a shared site, another visitor may have loaded it.
        st.session_state.setdefault(key, True)
        with st.container(gap=None):
            if st.checkbox(f"{card.department or 'Other'} · {card.label}", key=key, persist_state="session"):
                (datasets if dataset else documents).append(card.source_id)
            detail = card.detail if card.detail != "json" else ""
            st.caption(f":gray-badge[{card.status}]" + (f" · {detail}" if detail else ""))
    if cards:
        count.markdown(f"**{len(datasets) + len(documents)} of {len(cards)} sources selected**")
    else:
        count.caption("No sources yet.")
    return datasets, documents


# --- an answer --------------------------------------------------------------------------------------

def plain_title(title: str) -> str:
    """The headline without markdown emphasis (**bold**, __bold__)."""
    return title.replace("**", "").replace("__", "")


def show_verdict(response: AnalystResponse, replayed: bool = False) -> None:
    if response.status == "answered":
        badge = response.verdict_badge or "ANSWERED"
        color = "red" if badge in ALARMING else "orange" if badge == "INCONCLUSIVE" else "green"
    else:
        badge, color = STATUS_LABELS.get(response.status, response.status), "orange"
    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        st.badge(badge.capitalize(), color=color)
        st.badge(f"{response.audit.total_duration_sec:.1f} s", icon=":material/timer:", color="gray")
        if replayed:
            st.badge("Replay", icon=":material/replay:", color="blue")
    st.subheader(plain_title(response.verdict_title), anchor=False)


def show_proof(response: AnalystResponse) -> None:
    audit = response.audit
    with st.expander(f"Proof: {audit.claims_passed} of {audit.claims_total} numbers verified",
                     icon=":material/fact_check:"):
        if response.claims:
            rows = [{
                "Check": "Passed" if claim.passed else "Failed",
                "What": claim.label,
                "Value shown": claim.shown_value,
                "Value computed": claim.computed_value,
                "Source file": claim.source_file,
                "Where": claim.reference,
                **({"Note": claim.note} if audit.claims_passed < audit.claims_total else {}),
            } for claim in response.claims]
            st.table(rows, alt="Each number in the answer, the value the code computed, and the file and line or "
                               "page it comes from")
        if response.extracted_facts:
            st.markdown("**Quotes from the documents**")
            for fact in response.extracted_facts:
                st.text(f"“{fact.verbatim_quote}” — {fact.source_file}, page {fact.page_number}")
        if response.generated_code:
            st.markdown("**The code that computed the numbers**")
            st.code(response.generated_code, language="python")
        if audit.stage_timings:
            st.markdown("**Time per step**")
            st.table([{
                "Step": orchestrator.STEP_LABELS.get(timing.stage, timing.stage),
                "Seconds": f"{timing.duration_sec:.1f}",
                "Model and effort": f"{timing.model_used}@{timing.reasoning_effort}",
                "Repairs": timing.retries,
            } for timing in audit.stage_timings], alt="How long each step of the analysis took, and with which model")
        for note in audit.model_notes:
            st.text(note)
        if audit.error:
            st.text(audit.error)
        for note in audit.gate_notes:
            st.text(note)


def evidence_data(response: AnalystResponse, question: str, extension: str) -> bytes | str:
    if response.run_dir:
        path = Path(response.run_dir) / f"evidence_pack.{extension}"
        try:
            return path.read_bytes()
        except OSError:
            pass
    if extension == "pdf":
        return exporter.evidence_pack_pdf(response, question)
    return exporter.evidence_pack_html(response, question)


def show_downloads(response: AnalystResponse, question: str, turn: int) -> None:
    with st.container(horizontal=True, gap="small"):
        st.download_button("Evidence pack (PDF)", lambda: evidence_data(response, question, "pdf"),
                           file_name="evidence_pack.pdf", mime="application/pdf", on_click="ignore",
                           icon=":material/download:", key=f"analyst_pdf_{turn}")
        st.download_button("Evidence pack (HTML)", lambda: evidence_data(response, question, "html"),
                           file_name="evidence_pack.html", mime="text/html", on_click="ignore",
                           icon=":material/download:", key=f"analyst_html_{turn}")
        st.download_button("Audit record (JSON)", response.audit.model_dump_json(indent=1),
                           file_name="audit_record.json", mime="application/json", on_click="ignore",
                           icon=":material/download:", key=f"analyst_audit_{turn}")


def show_answer(response: AnalystResponse, question: str, turn: int, replayed: datetime | None = None) -> None:
    audit = response.audit
    if replayed is not None:
        where = "a local model" if audit.is_local_inference else "the cloud model"
        st.info(f"Recorded on {replayed:%d %b %Y at %H:%M} UTC with {where} at privacy level "
                f"'{audit.privacy_level}'. No model was asked just now; turn off Demo replay in the sidebar to run "
                "the question live.", title="Replay of a real, verified run", icon=":material/replay:")
    show_verdict(response, replayed is not None)
    if response.status == "needs_clarification" and response.clarification_question:
        st.markdown(response.clarification_question)
    else:
        st.markdown(response.summary_markdown)
    if response.recommended_action:
        st.markdown(f"**Next step:** {response.recommended_action}")
    if response.status == "answered" and response.chart_path and Path(response.chart_path).is_file():
        st.image(response.chart_path, alt=f"The evidence behind the finding: {plain_title(response.verdict_title)}")
    evidence = bool(response.claims or response.generated_code or response.extracted_facts)
    if evidence or audit.error or audit.gate_notes:
        show_proof(response)          # an early error's details are promised "in the proof section"
    if evidence:
        show_downloads(response, question, turn)

    if audit.is_local_inference:
        cost = f"est. CHF {audit.est_local_cost_chf:.2f} per answer (local)"
    elif audit.api_cost_usd is not None:
        cost = f"API cost USD {audit.api_cost_usd:.4f} (cloud)"
    else:
        cost = "API cost n/a (cloud)"
    recorded = "Recorded run · " if replayed is not None else ""
    st.caption(f"{recorded}{audit.claims_passed} of {audit.claims_total} numbers verified · "
               f"{audit.external_network_calls:,} external model calls · {cost}")


# --- a question -------------------------------------------------------------------------------------

def conversation_context(history: list[dict]) -> list[dict]:
    turns = []
    for message in history:
        turn = {"role": message["role"], "content": message["content"]}
        if message.get("response", {}).get("status") == "needs_clarification":
            turn["clarification"] = True
        turns.append(turn)
    return turns


def play_replay(saved: replay.Replay, history: list[dict], question: str) -> AnalystResponse:
    """Show a saved verified run as it happened: its steps with their recorded times, then its answer."""
    steps = common.StepLog("Replaying a verified run")
    for step in saved.steps:
        steps("replay", step.label, "running")
        time.sleep(REPLAY_STEP_PAUSE)
        repairs = f" ({step.retries} repair{'s' if step.retries != 1 else ''})" if step.retries else ""
        steps("replay", f"{step.label}{repairs}", "complete", step.seconds)
    steps.done(f"Replayed · the recorded run took {saved.response.audit.total_duration_sec:.1f} s")
    response = saved.response
    history.append({"role": "assistant", "content": response.summary_markdown,
                    "response": response.model_dump(mode="json"), "replay": saved.recorded_at.isoformat()})
    show_answer(response, question, len(history) - 1, replayed=saved.recorded_at)
    return response


def ask(question: str, history: list[dict], dataset_ids: list[str], doc_ids: list[str], registry: Path,
        settings: config.AnalystSettings | None, settings_error: str | None,
        saved_replay: replay.Replay | None = None) -> AnalystResponse | None:
    context = conversation_context(history)
    history.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        if saved_replay is not None and saved_replay.matches(question):
            return play_replay(saved_replay, history, question)
        reply = NO_SOURCES if not dataset_ids and not doc_ids else settings_error
        if reply:
            history.append({"role": "assistant", "content": reply})
            st.markdown(reply)
            return None

        steps = common.StepLog("Working on it")
        try:
            workspace = Workspace(dataset_ids, doc_ids, registry=registry)
            options = {"allow_clarification": False} if any(
                turn.get("clarification") for turn in context[:-6]
            ) else {}
            response = orchestrator.run_question(
                question, workspace, settings=settings, history=context[-6:], on_status=steps, **options,
            )
        except Exception as exc:
            reply = "Something went wrong while checking your sources. Please try again."
            history.append({"role": "assistant", "content": reply})
            steps.done("The analysis stopped", state="error")
            st.error(reply)
            with st.expander("Technical details"):
                st.text(f"{type(exc).__name__}: {exc}")
            return None
        steps.done(f"Worked for {response.audit.total_duration_sec:.1f} s")

        reply = response.summary_markdown
        if response.status == "needs_clarification" and response.clarification_question:
            reply = response.clarification_question
        history.append({"role": "assistant", "content": reply, "response": response.model_dump(mode="json")})
        show_answer(response, question, len(history) - 1)
    return response


# --- the page ---------------------------------------------------------------------------------------

common.page_setup("Ask", sidebar="collapsed")
registry = common.registry()
saved_replay = replay.load()
with st.sidebar:
    if saved_replay is not None:
        # On by default where no live answer is possible or wanted: on the public demo, and without a cloud key.
        st.session_state.setdefault("demo_replay",
                                    common.public_demo() or not os.environ.get("OPENROUTER_API_KEY"))
        replay_on = st.toggle(
            "Demo replay (offline)", key="demo_replay", persist_state="session",
            help=f"Answers “{saved_replay.question}” from a real verified run recorded on "
                 f"{saved_replay.recorded_at:%d %b %Y}, without asking a model. Every other question runs live.")
        if not replay_on:
            saved_replay = None
        st.divider()
    cfg = common.model_settings(st)
    model_overview(cfg)

history = st.session_state.setdefault("analyst_history", [])
settings, settings_error = None, None
try:
    settings = common.analyst_settings(cfg)
except ValueError as exc:
    settings_error = str(exc)
else:
    try:
        cloud_agents = [a for a in settings.agents.values() if not a.is_local]
    except ValueError:
        settings = None
        settings_error = "Check the server address in the sidebar and try again."
    else:
        if any(a.backend == "openrouter" and not a.api_key for a in cloud_agents):
            settings_error = PUBLIC_NO_KEY if common.public_demo() else MISSING_KEY

with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
    st.title("Ask your data", anchor=False)
    privacy_slot = st.empty()
st.caption(INTRO)
last_turn = next((turn for turn in reversed(history) if "response" in turn), None)
show_privacy(privacy_slot, settings, AuditRecord.model_validate(last_turn["response"]["audit"]) if last_turn else None,
             replayed=bool(last_turn and last_turn.get("replay")))

left, right = st.columns([1, 2], gap="large")
with left, st.container(border=True):
    dataset_ids, doc_ids = show_sources(registry, cfg)
with right:
    quick_question = None
    st.markdown("**Questions to try**")
    with st.container(horizontal=True, gap="small"):
        for i, sample in enumerate(HERO_QUESTIONS):
            if st.button(sample, key=f"hero_question_{i}"):
                quick_question = sample

    conversation = st.container()       # above the input box, also for the question asked in this run
    previous_question = ""
    for turn, message in enumerate(history):
        with conversation.chat_message(message["role"]):
            if message["role"] == "user":
                previous_question = message["content"]
            if "response" in message:
                replayed = datetime.fromisoformat(message["replay"]) if message.get("replay") else None
                show_answer(AnalystResponse.model_validate(message["response"]), previous_question, turn, replayed)
            else:
                st.markdown(message["content"])
    hint = conversation.empty()
    if not history:
        hint.caption("Load the Sensor Hero Case, then pick a question above or type your own below.")

    typed_question = st.chat_input("Ask a question about the selected sources", key="analyst_question",
                                   submit_mode="disable")
    question = (typed_question or quick_question or "").strip()
    if question:
        hint.empty()
        with conversation:
            result = ask(question, history, dataset_ids, doc_ids, registry, settings, settings_error, saved_replay)
        if result:
            show_privacy(privacy_slot, settings, result.audit, replayed=bool(history[-1].get("replay")))
