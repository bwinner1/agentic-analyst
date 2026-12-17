"""The catalog of imported datasets, and the website run by Streamlit's test harness without a model or network."""

import json
import time
from pathlib import Path

import pytest

pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")

from import_helpers import make_plan, signal, write_text  # noqa: E402
from timenet_import.agent import run_import  # noqa: E402
from timenet_import.backends.base import Backend, Call  # noqa: E402
from timenet_import.catalog import (delete_dataset, free_dataset_id, list_datasets, load,  # noqa: E402
                                    read_import_record, save_import_record)
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "app"
CSV = "datum,land,ankuenfte,wetter\n" + "".join(
    f"2024-{m:02d},{land},{m * 7},{'nass' if m % 2 else 'trocken'}\n" for m in range(1, 13) for land in ("Belgien", "Chile"))


QUESTION = {"question": "Is a month without arrivals zero?", "options": ["yes", "no"], "assumed": "yes"}


def _plan(**changes):
    return make_plan(time={"columns": ["datum"], "parse": "format", "format": "%Y-%m", "frequency": "monthly"},
                     entity_columns=["land"], signals=[signal("arrivals", "ankuenfte", unit_label="persons"),
                                                       signal("weather", "wetter", kind="categorical")],
                     dataset={"dataset_id": "local/arrivals", "name": "Arrivals", "description": "Test arrivals."},
                     **changes)


class OnePlan(Backend):
    """Always the same valid plan; `asked` keeps the last message it was sent."""

    name = "one-plan"

    def __init__(self, **changes):
        self.changes, self.asked = changes, None

    def _call(self, system, messages):
        self.asked = messages[-1]["content"]
        text = _plan(**self.changes).model_dump_json()
        return Call(text, {"role": "assistant", "content": text}, {"input_tokens": 10, "output_tokens": 5})


@pytest.fixture
def registry(tmp_path):
    """A registry with one imported dataset and its import record."""
    path = write_text(tmp_path, "arrivals.csv", CSV)
    run = run_import(path, OnePlan(), intent="Monthly arrivals per country.", privacy="masked")
    assert run.status == "ready", run.error
    reg = tmp_path / "registry"
    save_import_record(run, write_dataset(to_dataset(run.report), reg), reg)
    return reg


def test_list_and_load_an_imported_dataset(registry):
    infos = list_datasets(registry)
    assert [i.dataset_id for i in infos] == ["local/arrivals"]
    assert infos[0].imported["intent"] == "Monthly arrivals per country." and infos[0].imported["privacy"] == "masked"
    data = load("local/arrivals", registry)
    assert sorted(data.records) == ["Belgien", "Chile"]
    frame = data.records["Chile"]
    assert list(frame.columns) == ["arrivals", "weather"] and len(frame) == 12
    assert str(frame.index[0])[:10] == "2024-01-01" and frame["arrivals"].iloc[-1] == 84
    assert frame["weather"].iloc[0] == "nass"
    assert data.units == {"arrivals": "persons", "weather": None}
    assert len(data.long()) == 2 * 12 * 2


def test_load_a_dataset_with_a_fixed_step(tmp_path):
    """Daily data is written with a regular axis, which stores no times; load computes them."""
    path = write_text(tmp_path, "daily.csv", "tag,umsatz\n" + "".join(f"2025-01-{d:02d},{d * 1.5}\n" for d in range(1, 11)))
    plan = make_plan(time={"columns": ["tag"], "parse": "iso", "frequency": "daily"},
                     signals=[signal("revenue", "umsatz")],
                     dataset={"dataset_id": "local/daily", "name": "Daily", "description": "Test daily revenue."})
    from timenet_import.dry_run import dry_run

    report = dry_run(plan, path)
    assert not report.errors, report.errors
    assert report.records[0].step_seconds == 86_400                 # so the dataset gets a regular axis
    write_dataset(to_dataset(report), tmp_path / "registry")
    frame = next(iter(load("local/daily", tmp_path / "registry").records.values()))
    assert [str(t)[:10] for t in frame.index[[0, -1]]] == ["2025-01-01", "2025-01-10"]
    assert frame["revenue"].tolist() == [d * 1.5 for d in range(1, 11)]


def test_an_empty_or_missing_registry(tmp_path):
    assert list_datasets(tmp_path / "nothing") == []


def test_free_id_and_delete(registry):
    assert free_dataset_id("local/arrivals", registry) == "local/arrivals-2"
    assert free_dataset_id("local/other", registry) == "local/other"
    assert read_import_record("local/arrivals", registry)["source_path"].endswith("arrivals.csv")
    delete_dataset("local/arrivals", registry)
    assert list_datasets(registry) == [] and read_import_record("local/arrivals", registry) is None
    with pytest.raises(ValueError):
        delete_dataset("../outside", registry)


# --- the website, run by Streamlit's test harness ----------------------------------------------------

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


@pytest.fixture
def site(tmp_path, monkeypatch):
    """Start the site on its own registry, upload folder and log folder; returns a function that opens it."""
    def open_site(registry: Path):
        monkeypatch.setenv("TIMENET_IMPORT_REGISTRY", str(registry))
        monkeypatch.setenv("TIMENET_IMPORT_UPLOADS", str(tmp_path / "uploads"))
        monkeypatch.setenv("TIMENET_IMPORT_LOGS", str(tmp_path / "logs"))
        at = AppTest.from_file(str(APP / "Home.py"), default_timeout=60)
        at.run()                                        # opens on Ask, the default page
        at.switch_page("app_pages/datasets.py").run()
        assert not at.exception, at.exception
        return at
    return open_site


def _model(monkeypatch, backend):
    import timenet_import.backends as backends

    monkeypatch.setattr(backends, "make_backend", lambda *a, **k: backend)


def _until(at, condition, timeout: float = 30):
    """Run the page again until `condition(at)` holds; the import runs in a background thread."""
    end = time.monotonic() + timeout
    while True:
        at.run()
        assert not at.exception, at.exception
        if condition(at):
            return at
        assert time.monotonic() < end, f"timed out; titles: {[t.value for t in at.title]}"
        # The page itself refreshes once a second. Rerunning it every 50 ms starved the import thread on Windows
        # (it never finished writing the dataset within 30 s); a quarter second lets it finish in about 2 s.
        time.sleep(0.25)


def _items(at) -> list[str]:
    """The dataset list in the left column; the selected item is in bold."""
    return [b.label.strip("*") for b in at.get_by_key("dataset_list").button]


def test_an_empty_registry_shows_the_drop_zone(site, tmp_path):
    at = site(tmp_path / "registry")
    assert at.title[0].value == "Add a dataset to get started"
    assert _items(at) == [] and any(b.label == "Add dataset" for b in at.button)
    assert at.file_uploader[0].label.startswith("Drag and drop")


def test_a_dropped_file_is_imported_in_the_background_and_saved(site, tmp_path, monkeypatch):
    """Drop a file, see it processing, then the dataset; a second drop of the same file gets a free id."""
    _model(monkeypatch, OnePlan())
    reg = tmp_path / "registry"
    at = site(reg)
    at.file_uploader[0].upload("arrivals.csv", CSV.encode(), "text/csv").run()
    assert not at.exception, at.exception
    _until(at, lambda a: a.title[0].value == "Arrivals")
    assert "2 record(s) · 2 signal(s) · monthly · 01 Jan 2024 to 01 Dec 2024 · from arrivals.csv" in \
        [c.value for c in at.caption]
    assert _items(at) == ["Arrivals"]
    assert [i.dataset_id for i in list_datasets(reg)] == ["local/arrivals"]
    assert list((tmp_path / "logs").glob("*_arrivals.json"))

    next(b for b in at.button if b.label == "Add dataset").click().run()   # the dialog with the drop zone
    at.file_uploader[0].upload("arrivals.csv", CSV.encode(), "text/csv").run()
    _until(at, lambda a: len(_items(a)) == 2 and a.title[0].value == "Arrivals")
    assert sorted(i.dataset_id for i in list_datasets(reg)) == ["local/arrivals", "local/arrivals-2"]


def test_changed_answers_import_the_file_again_into_the_same_dataset(site, tmp_path, monkeypatch):
    model = OnePlan(clarifications=[QUESTION])
    _model(monkeypatch, model)
    reg = tmp_path / "registry"
    at = site(reg)
    at.file_uploader[0].upload("arrivals.csv", CSV.encode(), "text/csv").run()
    _until(at, lambda a: a.title[0].value == "Arrivals")
    assert at.radio(key="answer_local/arrivals_0").value == "yes"
    at.radio(key="answer_local/arrivals_0").set_value("no")
    next(b for b in at.button if b.label == "Import again with my answers").click().run()
    _until(at, lambda a: a.title[0].value == "Arrivals")
    assert [i.dataset_id for i in list_datasets(reg)] == ["local/arrivals"]          # replaced, not added
    assert "Is a month without arrivals zero? -> no" in model.asked
    assert "Is a month without arrivals zero? -> no" in read_import_record("local/arrivals", reg)["intent"]


def test_a_failed_import_says_why_and_can_be_removed(site, tmp_path, monkeypatch):
    import timenet_import.backends as backends

    def no_key(*args, **kwargs):
        raise backends.BackendError("OPENROUTER_API_KEY is not set")

    monkeypatch.setattr(backends, "make_backend", no_key)
    at = site(tmp_path / "registry")
    at.file_uploader[0].upload("arrivals.csv", CSV.encode(), "text/csv").run()
    _until(at, lambda a: len(a.error) > 0)
    assert "OPENROUTER_API_KEY is not set" in at.error[0].value
    assert _items(at) == ["arrivals.csv · failed"]
    next(b for b in at.button if b.label == "Remove from the list").click().run()
    assert at.title[0].value == "Add a dataset to get started" and _items(at) == []


def _fake_agents(monkeypatch) -> list:
    """The analyst agents replaced by a stand-in that records what it was asked."""
    import sys
    from types import SimpleNamespace

    sys.path.insert(0, str(APP))
    import discuss

    asked = []

    def respond(data, question, history, *, settings=None, on_status=None):
        asked.append((data.info.dataset_id, question, [m["content"] for m in history], settings.privacy))
        on_status("analyse", "Computing the answer", "complete", 1.0)
        audit = SimpleNamespace(total_duration_sec=3.0, claims_passed=1, claims_total=1)
        return SimpleNamespace(status="answered", verdict_title="**Chile peaked in December**",
                               summary_markdown="Arrivals peaked at **84** in December.", clarification_question=None,
                               recommended_action=None, chart_path=None, audit=audit)

    monkeypatch.setattr(discuss, "respond", respond)
    return asked


def test_a_dataset_with_its_chart_and_the_discussion(site, registry, monkeypatch):
    asked = _fake_agents(monkeypatch)
    at = site(registry)
    assert at.title[0].value == "Arrivals" and _items(at) == ["Arrivals"]
    assert at.selectbox(key="signal_local/arrivals").value == "arrivals"
    at.chat_input[0].set_value("When did Chile peak?").run()
    assert not at.exception, at.exception
    reply = at.chat_message[-1].markdown[-1].value          # after the steps of the status box
    assert "**Chile peaked in December**" in reply and "1/1 numbers checked" in reply
    next(b for b in at.button if b.label == "What stands out in this data?").click().run()
    assert [m.markdown[0].value for m in at.chat_message][-2] == "What stands out in this data?"
    assert asked == [("local/arrivals", "When did Chile peak?", [], "masked"),
                     ("local/arrivals", "What stands out in this data?", ["When did Chile peak?", reply], "masked")]


def test_the_discussion_says_when_the_backend_cannot_run_the_agents(site, registry, monkeypatch):
    asked = _fake_agents(monkeypatch)
    at = site(registry)
    at.session_state["cfg_backend"] = "claude"
    at.chat_input[0].set_value("When did Chile peak?").run()
    assert not at.exception, at.exception
    assert "OpenRouter or a local model" in at.chat_message[-1].markdown[-1].value and asked == []


def test_delete_a_dataset_from_its_menu(site, registry):
    at = site(registry)
    next(b for b in at.button if b.label == "Delete dataset").click().run()       # opens the confirmation
    next(b for b in at.button if b.label == "Delete").click().run()
    assert not at.exception, at.exception
    assert list_datasets(registry) == [] and at.title[0].value == "Add a dataset to get started"


def test_the_chart_opens_on_the_first_numeric_signal(site, tmp_path):
    """Sensor S-402's import plan lists the text column `status` first; the chart opens on temperature instead."""
    from benchmarks import generate_sensor_case

    reg = tmp_path / "registry"
    generate_sensor_case.generate(tmp_path / "hero")
    sources = generate_sensor_case.load_into_registries(tmp_path / "hero", registry=reg, load_documents=False)
    s402 = next(d for d in sources["datasets"] if "s402" in d)
    at = site(reg)
    next(b for b in at.get_by_key("dataset_list").button if "S-402" in b.label).click().run()
    signal = at.selectbox(key=f"signal_{s402}")
    assert signal.options[0] == "status" and signal.value != "status"
    assert "not numeric" not in " ".join(c.value for c in at.caption)


def test_the_chat_keeps_the_agents_to_one_clarifying_question(monkeypatch, tmp_path):
    """The chat sends back which reply was a clarifying question, and says when one was asked before the last six
    messages, so the agents never ask a second one in a conversation."""
    import sys
    from types import SimpleNamespace

    sys.path.insert(0, str(APP))
    import discuss
    from analyst_agents import orchestrator, workspace

    calls = []
    monkeypatch.setattr(workspace, "Workspace", lambda *a, **k: "workspace")
    monkeypatch.setattr(orchestrator, "run_question",
                        lambda question, ws, **kw: calls.append((kw["history"], kw["allow_clarification"])))
    data = SimpleNamespace(info=SimpleNamespace(path=tmp_path / "org" / "name" / "1", dataset_id="local/x"))
    asked = [{"role": "user", "content": "Peak?"},
             {"role": "assistant", "content": "Which sensor?", "clarification": True, "chart": None}]
    later = [{"role": "user", "content": f"q{i}"} if i % 2 == 0 else {"role": "assistant", "content": f"a{i}"}
             for i in range(6)]
    discuss.respond(data, "S-402", asked, settings="settings")
    discuss.respond(data, "And S-403?", asked + later, settings="settings")
    assert calls[0] == ([{"role": "user", "content": "Peak?"},
                         {"role": "assistant", "content": "Which sensor?", "clarification": True}], True)
    assert calls[1] == (later, False)


def test_a_reply_without_an_answer_shows_no_count_of_checked_numbers():
    import sys
    from types import SimpleNamespace

    sys.path.insert(0, str(APP))
    import discuss

    audit = SimpleNamespace(total_duration_sec=0.4, claims_passed=0, claims_total=0)
    reply = discuss.reply_markdown(SimpleNamespace(
        status="needs_analyst_review", verdict_title="The sandbox is not set up on this computer",
        summary_markdown="Set ANALYST_SANDBOX_ISOLATION=external.", clarification_question=None,
        recommended_action=None, audit=audit))
    assert reply.startswith("**Needs analyst review: The sandbox is not set up") and "numbers checked" not in reply
    assert reply.endswith("_0 s_")


def test_an_empty_datasets_page_links_to_the_ask_page(site, tmp_path):
    """With no dataset yet, the page points to the Ask page, where the Sensor Hero Case loads in one click."""
    at = site(tmp_path / "empty_registry")
    links = {link.proto.label: link.proto.page for link in at.get("page_link")}
    assert links == {"Or try the Sensor Hero Case: five departments' files, one question": ""}   # Ask is at /
