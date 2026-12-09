"""Ask questions over the files selected in this Streamlit session."""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from html import escape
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
from timenet_import.catalog import save_import_record  # noqa: E402
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402

DEPARTMENTS = ("Quality", "Production", "Facilities", "Maintenance", "Procurement", "Other")
HERO_QUESTIONS = (
    "Supplier says the sensor broke because it was too hot. True?",
    "What other evidence could explain why sensor S-402 failed?",
    "Did any sensor exceed the 85°C limit in September?",
)
NO_SOURCES = "The analyst is not connected yet to any source: tick a source on the left or load the Sensor Hero Case."
MISSING_KEY = ("Open the sidebar (top left) and choose Local model, or ask your IT team to set up the OpenRouter "
               "key for the cloud model.")
SOURCE_KEY = "analyst_source:"
REPLAY_STEP_PAUSE = 0.6     # seconds per recorded step: enough to read, quick enough for a demo
STATUS_LABELS = {
    "needs_analyst_review": "Needs analyst review",
    "needs_clarification": "One question first",
    "out_of_coverage": "Outside source coverage",
    "declined": "Question declined",
}


def advanced_settings(cfg: dict) -> None:
    defaults = None
    if cfg["backend"] != "claude":
        defaults = config.AnalystSettings.from_env(backend=cfg["backend"], model=common.analyst_model(cfg))
    efforts = ["low", "medium", "high"]
    if defaults:
        st.sidebar.caption(f"Questions are answered by {defaults.agent('planner').model}"
                           " (change it under Per-Agent Models).")
    with st.sidebar.expander("Per-Agent Models (Advanced)"):
        importer = config.AGENT_ROLES["importer"]
        st.markdown(f"**{importer['name']}**")
        st.caption(importer["why"])
        st.caption(f"Uses the sidebar model: {cfg['model'] or 'server default'}")
        for role in config.ROLES:
            info = config.AGENT_ROLES[role]
            st.markdown(f"**{info['name']}**")
            st.caption(info["why"])
            st.text_input(f"{role.title()} model", placeholder=defaults.agent(role).model if defaults else None,
                          key=f"analyst_model_{role}", persist_state="session")
            st.selectbox(f"{role.title()} effort", efforts, index=efforts.index(config.DEFAULT_EFFORTS[role]),
                         key=f"analyst_effort_{role}", persist_state="session")


def show_privacy(badge, last_run, settings: config.AnalystSettings | None, audit: AuditRecord | None,
                 replayed: bool = False) -> None:
    if settings is None:
        badge.badge("Choose an analyst model", color="orange")
    elif settings.is_local_inference:
        if audit and audit.is_local_inference and not replayed:        # a replay's calls are not this session's
            badge.badge(f"✓ Local · {audit.external_network_calls:,} external model calls", color="green")
        else:
            badge.badge("✓ Local · data stays in the company", color="green")
    else:
        badge.markdown(
            '<span style="display:inline-block;padding:.25rem .65rem;border:1px solid #8a5a12;'
            'border-radius:1rem;background:#fff4df;color:#6b4409;font-weight:600;">'
            f'Cloud dev mode · {escape(settings.privacy)} · data goes to the cloud model · '
            '✓ 1-click local ready</span>',
            unsafe_allow_html=True,
        )
    if audit:
        last_run.caption(f"Last run{' (replay)' if replayed else ''}: {audit.total_duration_sec:.1f} s")


def source_key(source_id: str, *, dataset: bool) -> str:
    kind = "dataset" if dataset else "document"
    return f"{SOURCE_KEY}{kind}:{source_id}"


def load_hero_case(registry: Path) -> None:
    try:
        with st.spinner("Loading the five departments…"):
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


def show_sources(registry: Path, cfg: dict) -> tuple[list[str], list[str]]:
    st.subheader("Sources")
    if st.button("⚡ Load Sensor Hero Case (5 departments)", type="primary", width="stretch", key="load_sensor_hero"):
        load_hero_case(registry)

    store = DocumentStore(config.docs_dir(registry))
    department = st.selectbox("Department", DEPARTMENTS, key="analyst_department")
    uploads = st.file_uploader("Add a file", accept_multiple_files=True,
                               type=["csv", "xlsx", "xls", "txt", "pdf", "md", "json"], key="analyst_uploads")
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

    cards = Workspace.everything(registry=registry, store=store).source_cards()
    active = st.empty()
    datasets, documents = [], []
    for card in cards:
        dataset = card.kind == "timenet"
        key = source_key(card.source_id, dataset=dataset)
        with st.container(gap="xxsmall"):
            if st.checkbox(f"{card.department or 'Other'} · {card.label}", key=key, persist_state="session"):
                (datasets if dataset else documents).append(card.source_id)
            detail = card.detail if card.detail != "json" else ""
            st.caption(f":gray-badge[{card.status}]" + (f" · {detail}" if detail else ""))
    active.markdown(f"**Active sources ({len(datasets) + len(documents)}/{len(cards)} selected)**")
    if not cards:
        st.info("Start by loading the Sensor Hero Case or adding a file.")
    return datasets, documents


def plain_title(title: str) -> str:
    """The headline without markdown emphasis (**bold**, __bold__), which the banner would show literally."""
    return title.replace("**", "").replace("__", "")


def show_verdict(response: AnalystResponse, replayed: bool = False) -> None:
    if response.status == "answered":
        badge = response.verdict_badge or "ANSWERED"
        if badge in {"SPEC EXCEEDED", "CLAIM CONFIRMED"}:
            background = "#94262e"
        elif badge == "INCONCLUSIVE":
            background = "#774a0d"
        else:
            background = "#145b40"
    else:
        badge = STATUS_LABELS[response.status]
        background = "#774a0d"
    pill_style = "padding:.2rem .65rem;border:1px solid #fff;border-radius:1rem;font-size:.9rem;"
    st.markdown(
        f'<div style="background:{background};color:white;padding:1.15rem 1.35rem;border-radius:.75rem;">'
        '<div style="display:flex;flex-wrap:wrap;gap:.5rem;font-weight:600;">'
        f'<span style="{pill_style}">{escape(badge)}</span>'
        f'<span style="{pill_style}">⏱ {response.audit.total_duration_sec:.1f} s</span>'
        + (f'<span style="{pill_style}">⏯ REPLAY</span>' if replayed else '') + '</div>'
        f'<div style="font-size:clamp(1.55rem,3vw,2.15rem);line-height:1.2;font-weight:750;'
        f'margin-top:.65rem;overflow-wrap:anywhere;">{escape(plain_title(response.verdict_title))}</div></div>',
        unsafe_allow_html=True,
    )


def show_proof(response: AnalystResponse) -> None:
    audit = response.audit
    with st.expander(f"Proof & fact-check ({audit.claims_passed}/{audit.claims_total} verified · click to inspect)"):
        if response.claims:
            rows = [{
                "Check": "✓ Passed" if claim.passed else "✗ Failed",
                "What": claim.label,
                "Value shown": claim.shown_value,
                "Value computed": claim.computed_value,
                "Source file": claim.source_file,
                "Where": claim.reference,
                **({"Note": claim.note} if audit.claims_passed < audit.claims_total else {}),
            } for claim in response.claims]
            st.table(rows, alt="Checked values with the file and location of each result")
        if response.extracted_facts:
            st.markdown("**Document quotes**")
            for fact in response.extracted_facts:
                st.text(f"“{fact.verbatim_quote}” — {fact.source_file}, page {fact.page_number}")
        if response.generated_code:
            st.code(response.generated_code, language="python")
        if audit.stage_timings:
            st.markdown("**Stage timings**")
            st.table([{
                "Stage": timing.stage,
                "Seconds": f"{timing.duration_sec:.1f}",
                "Model @ effort": f"{timing.model_used}@{timing.reasoning_effort}",
                "Retries": timing.retries,
            } for timing in audit.stage_timings], alt="Time spent in each stage of the analysis")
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
        st.download_button("⬇ Evidence Pack (PDF)", lambda: evidence_data(response, question, "pdf"),
                           file_name="evidence_pack.pdf", mime="application/pdf", on_click="ignore",
                           key=f"analyst_pdf_{turn}")
        st.download_button("⬇ Evidence Pack (HTML)", lambda: evidence_data(response, question, "html"),
                           file_name="evidence_pack.html", mime="text/html", on_click="ignore",
                           key=f"analyst_html_{turn}")
        st.download_button("⬇ Audit record (JSON)", response.audit.model_dump_json(indent=1),
                           file_name="audit_record.json", mime="application/json", on_click="ignore",
                           key=f"analyst_audit_{turn}")


def show_answer(response: AnalystResponse, question: str, turn: int, replayed: datetime | None = None) -> None:
    if replayed is not None:
        where = "a local model" if response.audit.is_local_inference else "the cloud model"
        st.info(f"Replay of a real, verified run recorded on {replayed:%d %b %Y at %H:%M} UTC with {where} at "
                f"privacy level '{response.audit.privacy_level}'. No model was asked just now. Turn off Demo "
                "replay in the sidebar to run it live.", icon="⏯")
    show_verdict(response, replayed is not None)
    if response.status == "needs_clarification" and response.clarification_question:
        st.markdown(response.clarification_question)
    else:
        st.markdown(response.summary_markdown)
    if response.recommended_action:
        st.markdown(f"**Next step:** {response.recommended_action}")
    if response.status == "answered" and response.chart_path and Path(response.chart_path).is_file():
        st.image(response.chart_path, alt=f"Evidence for the finding: {response.verdict_title}")
    evidence = bool(response.claims or response.generated_code or response.extracted_facts)
    if evidence or response.audit.error or response.audit.gate_notes:
        show_proof(response)          # an early error's details are promised "in the proof section"
    if evidence:
        show_downloads(response, question, turn)

    audit = response.audit
    if audit.is_local_inference:
        cost = f"est. CHF {audit.est_local_cost_chf:.2f} per answer (local)"
    elif audit.api_cost_usd is not None:
        cost = f"API cost USD {audit.api_cost_usd:.4f} (cloud)"
    else:
        cost = "API cost n/a (cloud)"
    recorded = "Recorded run · " if replayed is not None else ""
    st.caption(f"{recorded}⏱ {audit.total_duration_sec:.1f} s · ✓ {audit.claims_passed}/{audit.claims_total} numbers "
               f"verified · 🔒 {audit.external_network_calls:,} external calls · {cost}")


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
    with st.status("Replaying a verified run…", expanded=True) as status:
        for step in saved.steps:
            time.sleep(REPLAY_STEP_PAUSE)
            repairs = f", {step.retries} repair{'s' if step.retries != 1 else ''}" if step.retries else ""
            status.text(f"✓ {step.label} ({step.seconds:.1f} s{repairs})")
        status.update(state="complete", expanded=False,
                      label=f"Replayed · the recorded run took {saved.response.audit.total_duration_sec:.1f} s")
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
        if not dataset_ids and not doc_ids:
            reply = NO_SOURCES
        else:
            reply = settings_error
        if reply:
            history.append({"role": "assistant", "content": reply})
            st.markdown(reply)
            return None

        with st.status("Working on it…", expanded=True) as status:
            def on_status(step: str, label: str, state: str, seconds: float | None) -> None:
                marker = {"complete": "✓ ", "error": "✗ ", "running": ""}[state]
                duration = f" ({seconds:.1f} s)" if seconds is not None else ""
                status.text(f"{marker}{label}{duration}")

            try:
                workspace = Workspace(dataset_ids, doc_ids, registry=registry)
                options = {"allow_clarification": False} if any(
                    turn.get("clarification") for turn in context[:-6]
                ) else {}
                response = orchestrator.run_question(
                    question, workspace, settings=settings, history=context[-6:], on_status=on_status, **options,
                )
            except Exception as exc:
                reply = "Something went wrong while checking your sources. Please try again."
                history.append({"role": "assistant", "content": reply})
                status.update(state="error", label="The analysis stopped", expanded=False)
                st.error(reply)
                with st.expander("Technical details"):
                    st.text(f"{type(exc).__name__}: {exc}")
                return None
            status.update(state="complete", label=f"Done in {response.audit.total_duration_sec:.1f} s", expanded=False)

        reply = response.summary_markdown
        if response.status == "needs_clarification" and response.clarification_question:
            reply = response.clarification_question
        history.append({"role": "assistant", "content": reply, "response": response.model_dump(mode="json")})
        show_answer(response, question, len(history) - 1)
    return response


common.page_setup("Discuss", sidebar="collapsed")
cfg = common.model_settings(st.sidebar)
advanced_settings(cfg)
saved_replay = replay.load()
if saved_replay is not None:
    replay_on = st.sidebar.toggle(
        "Demo replay (offline)", key="demo_replay",
        help=f"Answers “{saved_replay.question}” from a real verified run recorded on "
             f"{saved_replay.recorded_at:%d %b %Y}, without a network. Every other question runs live.")
    if not replay_on:
        saved_replay = None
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
            settings_error = MISSING_KEY

with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
    st.title("Ask your data")
    with st.container(horizontal=True, vertical_alignment="center", width="content"):
        privacy_badge = st.empty()
        last_run = st.empty()
last_turn = next((turn for turn in reversed(history) if "response" in turn), None)
show_privacy(privacy_badge, last_run, settings,
             AuditRecord.model_validate(last_turn["response"]["audit"]) if last_turn else None,
             replayed=bool(last_turn and last_turn.get("replay")))

registry = common.registry()
left, right = st.columns([1, 2], gap="large")
with left:
    dataset_ids, doc_ids = show_sources(registry, cfg)
with right:
    st.subheader("Ask")
    quick_question = None
    with st.container(horizontal=True, gap="small"):
        for sample in HERO_QUESTIONS:
            if st.button(sample, type="secondary"):
                quick_question = sample

    previous_question = ""
    for turn, message in enumerate(history):
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                previous_question = message["content"]
            if "response" in message:
                replayed = datetime.fromisoformat(message["replay"]) if message.get("replay") else None
                show_answer(AnalystResponse.model_validate(message["response"]), previous_question, turn, replayed)
            else:
                st.markdown(message["content"])

    typed_question = st.chat_input("Ask a question about your selected sources…", key="analyst_question",
                                   submit_mode="disable")
    question = (typed_question or quick_question or "").strip()
    if question:
        result = ask(question, history, dataset_ids, doc_ids, registry, settings, settings_error, saved_replay)
        if result:
            show_privacy(privacy_badge, last_run, settings, result.audit, replayed=bool(history[-1].get("replay")))
