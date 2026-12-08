"""The catalog of imported datasets, and the website's pages rendered without a model or network."""

import json
from pathlib import Path

import pytest

pytest.importorskip("pandas")
pytest.importorskip("pydantic")
pytest.importorskip("timenet")

from import_helpers import make_plan, signal, write_text  # noqa: E402
from timenet_import.agent import run_import  # noqa: E402
from timenet_import.backends.base import Backend, Call  # noqa: E402
from timenet_import.catalog import list_datasets, load, save_import_record  # noqa: E402
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "app"
CSV = "datum,land,ankuenfte,wetter\n" + "".join(
    f"2024-{m:02d},{land},{m * 7},{'nass' if m % 2 else 'trocken'}\n" for m in range(1, 13) for land in ("Belgien", "Chile"))


def _plan():
    return make_plan(time={"columns": ["datum"], "parse": "format", "format": "%Y-%m", "frequency": "monthly"},
                     entity_columns=["land"], signals=[signal("arrivals", "ankuenfte", unit_label="persons"),
                                                       signal("weather", "wetter", kind="categorical")],
                     dataset={"dataset_id": "local/arrivals", "name": "Arrivals", "description": "Test arrivals."})


class OnePlan(Backend):
    name = "one-plan"

    def _call(self, system, messages):
        text = _plan().model_dump_json()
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


# --- the pages, run by Streamlit's test harness -------------------------------------------------------

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


def _page(name: str, registry: Path, monkeypatch):
    """Start the app at Home.py, as `streamlit run` does, then open the page (links resolve from Home.py)."""
    monkeypatch.setenv("TIMENET_IMPORT_REGISTRY", str(registry))
    at = AppTest.from_file(str(APP / "Home.py"), default_timeout=60)
    at.run()
    if name != "Home.py":
        at.switch_page(name).run()
    assert not at.exception, at.exception
    return at


def test_home_page(registry, monkeypatch):
    at = _page("Home.py", registry, monkeypatch)
    assert at.title[0].value == "Agentic Analyst" and "1 so far" in at.caption[0].value


def test_import_page_end_to_end_with_a_scripted_model(tmp_path, monkeypatch):
    """Upload, click once, see the result, save: the whole page, with a scripted model instead of a real one."""
    import timenet_import.backends as backends

    monkeypatch.setattr(backends, "make_backend", lambda *a, **k: OnePlan())
    monkeypatch.setenv("TIMENET_IMPORT_UPLOADS", str(tmp_path / "uploads"))
    monkeypatch.setenv("TIMENET_IMPORT_LOGS", str(tmp_path / "logs"))
    reg = tmp_path / "registry"
    at = _page("pages/1_Import.py", reg, monkeypatch)
    at.file_uploader[0].upload("arrivals.csv", CSV.encode(), "text/csv").run()
    button = next(b for b in at.button if b.label == "Write an import plan")
    assert not button.disabled
    button.click().run()
    assert not at.exception, at.exception
    assert any("passed the check" in s.value for s in at.success)
    assert next(b for b in at.button if b.label == "Write an import plan").disabled is False   # enabled again
    assert list((tmp_path / "logs").glob("*_arrivals.json"))
    next(b for b in at.button if b.label == "Write the dataset").click().run()
    assert not at.exception, at.exception
    assert any("Saved as local/arrivals" in s.value for s in at.success)
    assert [i.dataset_id for i in list_datasets(reg)] == ["local/arrivals"]


def test_import_page_waits_for_a_file(registry, monkeypatch):
    at = _page("pages/1_Import.py", registry, monkeypatch)
    assert at.title[0].value == "Import a file into TimeNet"
    assert [r.label for r in at.sidebar.radio] == ["Backend", "What the model may see"]


def test_datasets_page_shows_the_dataset(registry, monkeypatch):
    at = _page("pages/2_Datasets.py", registry, monkeypatch)
    assert at.selectbox[0].value == "Arrivals (local/arrivals)"
    assert [m.value for m in at.metric][:2] == ["2", "2"]


def test_datasets_page_without_datasets(tmp_path, monkeypatch):
    at = _page("pages/2_Datasets.py", tmp_path / "empty", monkeypatch)
    assert "No dataset" in at.info[0].value


def test_discuss_page_answers_with_the_placeholder(registry, monkeypatch):
    at = _page("pages/3_Discuss.py", registry, monkeypatch)
    at.chat_input[0].set_value("Is OpenTSLM a good fit?").run()
    assert not at.exception, at.exception
    assert "not connected yet" in at.chat_message[-1].markdown[0].value
