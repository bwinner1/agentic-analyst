"""The Demo Replay Cache keeps only verified runs, without local paths, and plays back what was recorded."""

import json

import pytest

from analyst_agents import replay
from analyst_agents.orchestrator import run_question
from analyst_fakes import CODE_Q01, PLAN_Q01, Q01, Script, extractor_q01, hero_workspace, settings, verifier_q01


def test_a_verified_run_is_saved_and_loaded_with_its_files(tmp_path):
    registry, ws = hero_workspace(tmp_path / "hero")
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    response = run_question(Q01, ws, settings=settings(tmp_path / "run", registry), client_factory=script.factory,
                            question_id="Q01")
    assert response.status == "answered"

    folder = replay.save(response.run_dir, tmp_path / "replay")
    record = (folder / "replay.json").read_text(encoding="utf-8")
    assert str(tmp_path) not in record and str(tmp_path).replace("\\", "\\\\") not in record   # no local paths
    assert {p.name for p in folder.iterdir()} == {"replay.json", "chart.png", "evidence_pack.pdf",
                                                  "evidence_pack.html"}

    saved = replay.load(folder)
    assert saved.question == Q01 and saved.matches(Q01.upper() + " ") and not saved.matches("Was it too cold?")
    assert saved.response.verdict_title == response.verdict_title
    assert saved.response.claims == response.claims
    assert saved.response.chart_path == str(folder / "chart.png") and saved.response.run_dir == str(folder)
    assert [s.label for s in saved.steps][:2] == ["Planning the investigation", "Reading documents"]


def test_only_answered_runs_with_every_number_verified_are_saved(tmp_path):
    registry, ws = hero_workspace(tmp_path / "hero")
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    response = run_question(Q01, ws, settings=settings(tmp_path / "run", registry), client_factory=script.factory,
                            question_id="Q01")
    trace_path = tmp_path / "run" / "runs" / response.audit.run_id / "trace.json"
    trace_path = trace_path if trace_path.exists() else next((tmp_path / "run").rglob("trace.json"))
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    trace["audit"]["claims_passed"] -= 1
    trace_path.write_text(json.dumps(trace), encoding="utf-8")
    with pytest.raises(ValueError, match="every number was verified"):
        replay.save(trace_path.parent, tmp_path / "replay")
    assert not (tmp_path / "replay").exists()


def test_the_committed_demo_replay_is_the_verified_hero_answer():
    saved = replay.load()
    assert saved is not None
    audit = saved.response.audit
    assert saved.response.status == "answered" and saved.response.verdict_badge == "CLAIM REJECTED"
    assert audit.claims_total > 0 and audit.claims_passed == audit.claims_total
    assert (saved.folder / "chart.png").is_file() and (saved.folder / "evidence_pack.pdf").is_file()
    text = (saved.folder / "replay.json").read_text(encoding="utf-8")
    assert ":\\\\" not in text and "Users" not in text            # no local paths in the shared file


def test_no_replay_is_no_replay(tmp_path):
    assert replay.load(tmp_path) is None
