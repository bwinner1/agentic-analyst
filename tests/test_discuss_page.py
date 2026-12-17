"""Offline checks for the Discuss page and its conversation with the analyst engine."""

import csv
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from analyst_agents import config, orchestrator
from analyst_agents.schemas import AnalystResponse, AuditRecord, ExtractedFact, StageTiming, VerifiedClaim
from benchmarks import generate_sensor_case
from import_helpers import make_plan
from timenet_import import agent, backends
from timenet_import.catalog import read_import_record
from timenet_import.dry_run import dry_run

APP = Path(__file__).resolve().parents[1] / "app"


@pytest.fixture
def discuss(tmp_path, monkeypatch):
    for name, folder in {
        "TIMENET_IMPORT_REGISTRY": "registry",
        "ANALYST_DOCS_DIR": "docs",
        "ANALYST_RUNS_DIR": "runs",
        "TIMENET_IMPORT_UPLOADS": "uploads",
        "TIMENET_IMPORT_LOGS": "logs",
    }.items():
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setattr(generate_sensor_case, "HERO_DIR", tmp_path / "hero")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    for role in config.ROLES:
        monkeypatch.setenv(f"AGENT_{role.upper()}_BACKEND", "")

    def unexpected_call(*args, **kwargs):
        pytest.fail("The page called a model without an offline stand-in.")

    monkeypatch.setattr(orchestrator, "run_question", unexpected_call)
    monkeypatch.setattr(backends, "make_backend", unexpected_call)
    at = AppTest.from_file(str(APP / "Home.py"), default_timeout=60).run()     # Ask is the default page
    assert not at.exception
    return at


def load_hero(at):
    at.button(key="load_sensor_hero").click().run()
    assert not at.exception
    return at


def local_model(at):
    at.sidebar.radio[0].set_value("local").run()
    assert not at.exception


def submit(at, question):
    at.chat_input(key="analyst_question").set_value(question).run()
    assert not at.exception


def canned_response(status="answered", *, question="Was the sensor too hot?"):
    answered = status == "answered"
    clarification = "Which sensor should I check?" if status == "needs_clarification" else None
    badge = "CLAIM REJECTED" if answered else None
    claims = [
        VerifiedClaim(label=label, shown_value=value, computed_value=value, passed=answered,
                      source_file="sensor_S402_logs.txt", reference="analysis.py:L18", kind="code_computed")
        for label, value in [("Peak temperature", "71.4 °C"), ("Temperature limit", "85 °C"),
                             ("Readings above the limit", "0")]
    ] if not clarification else []
    audit = AuditRecord(
        run_id="test-run", timestamp_utc="2026-10-07T08:00:00+00:00", question=question, backend="local",
        is_local_inference=True, privacy_level="masked", status=status, verdict_badge=badge,
        total_duration_sec=24.8, stage_timings=[
            StageTiming(stage="verify", duration_sec=5.1, model_used="test", reasoning_effort="high"),
        ],
        prompt_tokens=12, completion_tokens=6, code_retries=0, verifier_loops=0,
        claims_total=len(claims), claims_passed=3 if answered else 0, traceability_rate=1,
        external_network_calls=0, sources_used=["hero/production-sensor-s402"], est_local_cost_chf=3.22,
    )
    return AnalystResponse(
        status=status, verdict_title="NO - Supplier Claim Rejected" if answered else
        ("One question first" if clarification else "This needs an analyst's review"),
        summary_markdown="The sensor stayed within its temperature limit." if answered else
        "Please check the evidence before using this result.",
        recommended_action="Check the maintenance records." if answered else None,
        verdict_badge=badge, clarification_question=clarification, claims=claims, audit=audit,
        generated_code="peak = 71.4" if claims else "",
        extracted_facts=[ExtractedFact(key="limit", value="85 °C", numeric_value=85, unit="°C",
                                       verbatim_quote="Maximum continuous temperature: 85 °C.",
                                       source_file="S402_sensor_datasheet.pdf", page_number=2)] if answered else [],
    )


def test_empty_registry(discuss):
    assert discuss.title[0].value == "Ask your data"
    assert discuss.button(key="load_sensor_hero").label == "Load the Sensor Hero Case"
    assert discuss.button(key="load_sensor_hero").proto.type == "primary"         # the first thing to click
    assert not discuss.checkbox
    assert any(item.value == "No sources yet." for item in discuss.caption)


def test_load_hero_ticks_exactly_seven_sources(discuss):
    discuss.file_uploader[0].upload("notes.md", b"# Notes").run()
    assert discuss.checkbox[0].value is True
    load_hero(discuss)
    ticks = {box.label: box.value for box in discuss.checkbox}
    assert len(ticks) == 8
    assert ticks.pop("Quality · notes.md") is False
    assert all(ticks.values())
    assert {label.split(" · ")[0] for label in ticks} == {
        "Quality", "Production", "Facilities", "Maintenance", "Procurement",
    }
    assert any("7 of 8 sources selected" in item.value for item in discuss.markdown)
    assert discuss.button(key="load_sensor_hero").proto.type == "secondary"

    selected = next(box for box in discuss.checkbox if box.label == "Quality · supplier_claim_letter.pdf")
    selected.uncheck().run()
    discuss.switch_page("app_pages/datasets.py").run()
    discuss.switch_page("app_pages/ask.py").run()
    assert not discuss.exception
    assert discuss.checkbox(key=selected.key).value is False
    assert any("6 of 8 sources selected" in item.value for item in discuss.markdown)


def test_answer_displays_proof_downloads_and_telemetry(discuss, monkeypatch):
    load_hero(discuss)
    local_model(discuss)
    discuss.checkbox[0].uncheck().run()
    discuss.sidebar.text_input(key="analyst_model_coder").set_value("local-coder").run()
    discuss.sidebar.selectbox(key="analyst_effort_coder").select("medium").run()

    def run(question, workspace, *, settings, history, on_status, **kwargs):
        assert len(workspace.dataset_ids) == 4 and len(workspace.doc_ids) == 2
        assert settings.agent("coder").model == "local-coder"
        assert settings.agent("coder").effort == "medium"
        assert history == []
        on_status("plan", "Planned 6 sources", "complete", 2.1)
        return canned_response(question=question)

    monkeypatch.setattr(orchestrator, "run_question", run)
    submit(discuss, "Was the sensor too hot?")
    answer = discuss.chat_message[-1]
    assert answer.subheader[0].value == "NO - Supplier Claim Rejected"
    assert badges(answer) >= {"Claim rejected", "24.8 s"}
    assert any(item.value == "Last run: 24.8 s" for item in discuss.caption)
    assert "Local model · 0 external calls" in badges(discuss.main)
    assert answer.caption[-1].value == "3 of 3 numbers verified · 0 external model calls · est. CHF 3.22 per answer (local)"
    proof = answer.expander[0]
    assert proof.label == "Proof: 3 of 3 numbers verified"
    assert "analysis.py:L18" in str(proof.table[0].value)
    assert "test@high" in str(proof.table[1].value)
    assert any("S402_sensor_datasheet.pdf, page 2" in item.value for item in proof.text)
    assert proof.code[0].value == "peak = 71.4"
    assert {item.proto.label for item in answer.get("download_button")} == {
        "Evidence pack (PDF)", "Evidence pack (HTML)", "Audit record (JSON)",
    }
    assert any(item.value.endswith("Planned 6 sources · 2.1 s") for item in answer.markdown)
    assert discuss.session_state["analyst_history"][-1]["response"]["status"] == "answered"


def test_asking_without_selected_sources(discuss):
    discuss.file_uploader[0].upload("notes.md", b"# Notes").run()
    discuss.checkbox[0].uncheck().run()
    submit(discuss, "What are the notes about?")
    assert discuss.chat_message[-1].markdown[0].value == (
        "The analyst is not connected yet to any source: tick a source on the left or load the Sensor Hero Case."
    )


def test_clarification_is_shown_and_passed_as_history(discuss, monkeypatch):
    discuss.file_uploader[0].upload("notes.md", b"# Notes").run()
    local_model(discuss)
    question = "Supplier says the sensor broke because it was too hot. True?"

    def run(prompt, workspace, *, history, **kwargs):
        if not history:
            assert prompt == question
            return canned_response("needs_clarification", question=prompt)
        assert history == [
            {"role": "user", "content": question},
            {"role": "assistant", "content": "Which sensor should I check?", "clarification": True},
        ]
        return canned_response(question=prompt)

    monkeypatch.setattr(orchestrator, "run_question", run)
    discuss.sidebar.toggle(key="demo_replay").set_value(False).run()     # the hero question runs live
    next(button for button in discuss.button if button.label == question).click().run()
    assert not discuss.exception
    assert any(item.value == "Which sensor should I check?" for item in discuss.chat_message[-1].markdown)
    submit(discuss, "S-402")
    assert discuss.chat_message[-1].subheader[0].value == "NO - Supplier Claim Rejected"


def test_claude_backend_has_a_plain_language_reply(discuss):
    discuss.file_uploader[0].upload("notes.md", b"# Notes").run()
    discuss.sidebar.radio[0].set_value("claude").run()
    submit(discuss, "What are the notes about?")
    assert discuss.chat_message[-1].markdown[0].value == (
        "The analyst agents run on OpenRouter or a local model; pick one of those on the left."
    )


def test_missing_openrouter_key_points_to_sidebar(discuss, monkeypatch):
    # An empty env value also prevents a developer's local .env from supplying a key in this test.
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    discuss.file_uploader[0].upload("notes.md", b"# Notes").run()
    submit(discuss, "What are the notes about?")
    reply = discuss.chat_message[-1].markdown[0].value
    assert "sidebar" in reply and "OpenRouter key" in reply


def test_failed_import_is_attached_once(discuss, monkeypatch):
    calls = []
    backend = object()
    monkeypatch.setattr(backends, "make_backend", lambda *args, **kwargs: backend)

    def run(path, configured_backend, *, privacy):
        assert configured_backend is backend
        calls.append((path.name, privacy))
        return SimpleNamespace(status="nothing_to_import")

    monkeypatch.setattr(agent, "run_import", run)
    discuss.selectbox(key="analyst_department").select("Maintenance").run()
    discuss.file_uploader[0].upload("parts.csv", b"part,count\nsensor,2\n").run()
    assert not discuss.exception
    assert discuss.checkbox[0].label == "Maintenance · parts.csv" and discuss.checkbox[0].value is True
    assert any("Saved parts.csv as an attachment" in info.value for info in discuss.info)
    assert any("1 rows" in item.value for item in discuss.caption)
    discuss.run()
    assert not discuss.exception
    assert calls == [("parts.csv", "masked")]


def test_ready_import_keeps_its_department_and_is_selected(discuss, monkeypatch, tmp_path):
    monkeypatch.setattr(backends, "make_backend", lambda *args, **kwargs: object())

    def run(path, backend, *, privacy):
        plan = make_plan()
        return agent.ImportRun(path, None, privacy, {}, status="ready", plan=plan, report=dry_run(plan, path))

    monkeypatch.setattr(agent, "run_import", run)
    discuss.selectbox(key="analyst_department").select("Facilities").run()
    discuss.file_uploader[0].upload("load.csv", b"time,load\n2026-10-01 00:00,23\n2026-10-01 01:00,24\n").run()
    assert not discuss.exception
    assert discuss.checkbox[0].label == "Facilities · load.csv" and discuss.checkbox[0].value is True
    assert any("TimeNet Ready" in item.value and "2 pts" in item.value for item in discuss.caption)
    record = read_import_record("local/test", tmp_path / "registry")
    assert record["department"] == "Facilities" and record["privacy"] == "masked"


def test_review_shows_failed_claims_and_cloud_cost(discuss, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "offline-test-key")
    discuss.file_uploader[0].upload("notes.md", b"# Notes").run()
    response = canned_response("needs_analyst_review")
    response.audit.is_local_inference = False
    response.audit.backend = "openrouter"
    response.audit.external_network_calls = 4
    response.audit.api_cost_usd = 0.0123
    path = tmp_path / "chart.png"
    path.write_bytes(b"Review responses should never try to display a chart.")
    response.chart_path = str(path)
    monkeypatch.setattr(orchestrator, "run_question", lambda *args, **kwargs: response)

    submit(discuss, "What changed?")
    answer = discuss.chat_message[-1]
    assert answer.subheader[0].value == "This needs an analyst's review"
    assert "Needs analyst review" in badges(answer)
    assert "Failed" in str(answer.expander[0].table[0].value)
    assert not answer.get("imgs")
    assert "4 external model calls · API cost USD 0.0123 (cloud)" in answer.caption[-1].value
    assert "CHF" not in answer.caption[-1].value


def test_the_cloud_analyst_keeps_its_own_model_unless_the_manager_types_one():
    import common

    cloud = {"backend": "openrouter", "model": common.DEFAULT_MODELS["openrouter"], "base_url": None,
             "privacy": "masked"}
    assert common.analyst_model(cloud) is None
    assert common.analyst_model({**cloud, "model": "qwen/other"}) == "qwen/other"
    assert common.analyst_model({**cloud, "backend": "local", "model": "gemma4:e2b"}) == "gemma4:e2b"


def test_demo_replay_answers_the_saved_question_without_a_model(discuss):
    from analyst_agents import replay

    saved = replay.load()
    assert saved is not None, "demo/replay_q01 is missing: python -m analyst_agents.replay save <run_dir>"
    # with no cloud key a live answer is impossible, so the replay is on from the start
    assert discuss.sidebar.toggle(key="demo_replay").value is True
    submit(discuss, saved.question.upper())         # the fixture fails the test if a model is asked
    answer = discuss.chat_message[-1]
    assert answer.info[0].proto.title == "Replay of a real, verified run"
    assert answer.info[0].value.startswith("Recorded on 08 Dec 2026")
    assert answer.subheader[0].value == saved.response.verdict_title.replace("**", "")
    assert any("Computing the numbers offline (1 repair)" in item.value for item in answer.markdown)
    assert {item.proto.label for item in answer.get("download_button")} >= {"Evidence pack (PDF)"}
    assert discuss.session_state["analyst_history"][-1]["replay"].startswith("2026-12-08")
    assert badges(answer) >= {"Replay", "98.4 s"}
    assert answer.caption[-1].value.startswith("Recorded run · ")
    assert any(item.value == "Last run (replay): 98.4 s" for item in discuss.caption)

    # another question runs live; with no sources selected that is the usual reply
    submit(discuss, "How many work orders were logged in September?")
    assert discuss.chat_message[-1].markdown[0].value == "The analyst is not connected yet to any source: tick a " \
        "source on the left or load the Sensor Hero Case."
    # the replayed answer keeps its label when the page is drawn again
    assert any(item.proto.title == "Replay of a real, verified run" for item in discuss.info)

    # turned off, the hero question runs live like any other
    discuss.sidebar.toggle(key="demo_replay").set_value(False).run()
    submit(discuss, saved.question)
    assert discuss.chat_message[-1].markdown[0].value.startswith("The analyst is not connected yet")


def test_the_public_demo_offers_no_model_choices(discuss, monkeypatch):
    """ANALYST_PUBLIC_DEMO=1: visitors spend the operator's key, so the page offers only what the lock allows."""
    monkeypatch.setenv("ANALYST_PUBLIC_DEMO", "1")
    at = AppTest.from_file(str(APP / "Home.py"), default_timeout=60).run()
    assert not at.exception
    assert [radio.label for radio in at.sidebar.radio] == ["What the model may see"]
    assert not at.sidebar.text_input and not at.sidebar.selectbox and not at.sidebar.expander
    assert at.sidebar.toggle(key="demo_replay").value is True
    assert any(item.value.startswith("Public demo:") for item in at.caption)


def test_how_it_works_shows_the_measured_numbers():
    """The page's copies of the results and the diagram match benchmarks/ and docs/ (the container has only app/)."""
    with open(APP.parent / "benchmarks" / "results" / "figures" / "figure_data.csv", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["figure"] == "09_benchmarks"]
    counts = {}
    for r in rows:
        counts.setdefault(r["item"], {})[r["measure"]] = int(r["value"])
    at = AppTest.from_file(str(APP / "Home.py"), default_timeout=60).run()
    at.switch_page("app_pages/about.py").run()
    assert not at.exception
    shown = [m.value for m in at.metric]
    for item, n in counts.items():
        assert f"{n['correct']} of {sum(n.values())}" in shown, item
    assert (APP / "assets" / "architecture.png").read_bytes() == \
        (APP.parent / "docs" / "architecture" / "architecture.png").read_bytes()


def badges(container):
    """The text of the badges drawn in a container (st.badge is markdown such as :green-badge[:material/x: text])."""
    import re

    found = set()
    for item in container.markdown:
        for text in re.findall(r":[a-z]+-badge\[(.*?)\]", item.value):
            found.add(re.sub(r"^:material/[a-z_]+: ", "", text))
    return found
