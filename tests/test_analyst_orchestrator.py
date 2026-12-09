"""The orchestrator end to end on the Sensor Hero Case, offline: real staging, real sandbox, real Check Gate;
only the models are scripted. Proves the control flow the business case rests on: a wrong number is caught,
an out-of-coverage question is declined, code repairs itself within its bounds, and every run is timed and
logged with an honest count of external network calls."""

import json

import pytest

pytest.importorskip("timenet")
pytest.importorskip("pymupdf")

from analyst_agents.orchestrator import run_question  # noqa: E402
from analyst_fakes import (CLAIM, CLOUD_URL, CODE_Q01, DATASHEET, PLAN_Q01, Q01, S402, Script,  # noqa: E402
                           extractor_q01, hero_workspace, settings, verifier_q01)


@pytest.fixture(scope="module")
def hero(tmp_path_factory):
    return hero_workspace(tmp_path_factory.mktemp("hero"))


def log_lines(cfg):
    return [json.loads(line) for line in cfg.resolved_audit_log().read_text(encoding="utf-8").splitlines()]


def test_q01_is_answered_with_every_number_verified(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    steps = []
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory, question_id="Q01",
                            on_status=lambda step, label, state, sec: steps.append((step, state)))
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    assert response.verdict_badge == "CLAIM REJECTED"
    assert response.computed_values["peak_temp_c"] == pytest.approx(71.4)
    assert response.computed_values["readings_above_limit"] == 0
    assert all(c.passed for c in response.claims) and len(response.claims) == 5
    limit = next(f for f in response.extracted_facts if f.key == "max_operating_temp_c")
    assert limit.page_number == 2 and limit.source_file == "S402_sensor_datasheet.pdf"   # corrected by code
    assert response.chart_path and response.final_answer == "No"
    # Time KPI and telemetry
    audit = response.audit
    assert audit.total_duration_sec > 0 and {t.stage for t in audit.stage_timings} >= {"plan", "documents", "analysis", "verify", "finalize"}
    assert audit.claims_passed == audit.claims_total == 5 and audit.traceability_rate == 1.0
    assert audit.is_local_inference and audit.external_network_calls == 0 and audit.llm_calls == 5
    assert audit.sources_used == [S402, DATASHEET, CLAIM]
    (line,) = log_lines(cfg)
    assert line["question_id"] == "Q01" and line["status"] == "answered" and line["total_duration_sec"] > 0
    assert ("plan", "complete") in steps and ("finalize", "complete") in steps
    # what the planner saw: the catalog at 'masked', no raw values
    planner_prompt = script.servers["planner"].prompts()[0]
    assert "hero/production-sensor-s402" in planner_prompt and "71.4" not in planner_prompt
    # the run folder holds the trace and the evidence pack
    run_dir = response.run_dir
    assert json.loads(open(f"{run_dir}/trace.json", encoding="utf-8").read())["status"] == "answered"


def test_every_request_to_a_cloud_model_is_counted(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry, base_url=CLOUD_URL)
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    requests = sum(len(s.requests) for s in script.servers.values())
    assert response.status == "answered"
    assert not response.audit.is_local_inference
    assert response.audit.external_network_calls == requests == 5
    assert response.audit.api_cost_usd is None    # the fake model has no known price, so none is claimed


def test_a_wrong_number_is_never_shown(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    wrong = verifier_q01(peak="72.4 °C")
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01], verifier=[wrong, wrong, wrong])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "needs_analyst_review"
    assert response.audit.verifier_loops == 2                       # bounded: 1 answer + 2 rewrites
    assert "72.4" not in response.verdict_title + response.summary_markdown
    assert response.final_answer is None
    assert any("72.4" in n for n in response.audit.gate_notes)
    # the writer was told exactly what failed
    assert "72.4" in script.servers["verifier"].prompts()[1]


def test_the_writer_fixes_a_wrong_number_after_the_check_gate_says_so(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01],
                    verifier=[verifier_q01(peak="72.4 °C"), verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered" and response.audit.verifier_loops == 1
    assert len(script.servers["coder"].requests) == 1               # the code was right: not rewritten


def test_a_number_the_code_saved_only_inside_a_text_goes_back_to_the_code(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    hidden = CODE_Q01.replace('save_values({"peak_temp_c": float(peak["temperature_c"]), ',
                              'save_values({"per_sensor": "S-402: max=" + str(float(peak["temperature_c"])) + "C", ')
    assert hidden != CODE_Q01
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[hidden, CODE_Q01],
                    verifier=[verifier_q01(), verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered" and response.audit.verifier_loops == 1
    # the writer could not cite the peak: the code was asked to save it under its own key, told where it is, and
    # not handed the number to type in
    repair = script.servers["coder"].prompts()[1]
    assert "saved only inside a text or list" in repair and "(inside per_sensor)" in repair
    assert "71.4 °C" not in repair.split("saved only inside a text or list")[1].split("```")[0]


def test_a_number_the_writer_got_wrong_goes_back_to_the_writer_not_the_code(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    wrong = verifier_q01()
    peak = next(c for c in wrong["claims"] if c["source_key"] == "peak_temp_c")
    wrong["claims"] = [c for c in wrong["claims"] if c is not peak] + [
        {**peak, "shown_value": "74.9 °C", "source_key": "peak_temperature_c"}]    # a key that does not exist
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01],
                    verifier=[wrong, verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered" and response.audit.verifier_loops == 1
    assert len(script.servers["coder"].requests) == 1         # the code was not asked to save the writer's number
    assert "74.9" in script.servers["verifier"].prompts()[1]  # the writer was told what failed


def test_an_audit_failure_sends_the_critique_back_to_the_code(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    failed = verifier_q01()
    failed["checks"] = failed["checks"][:4] + [{"name": "verdict_logic", "passed": False, "note": "x"}]
    failed["critique"] = "Count readings above the surge limit too."
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01, CODE_Q01],
                    verifier=[failed, verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered"
    assert "surge limit" in script.servers["coder"].prompts()[1]
    assert response.audit.verifier_loops == 1


def test_failing_code_repairs_itself_and_escalates_effort(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    broken = "```python\nimport pandas as pd\ndf = pd.read_parquet(DATA_DIR / 'tables/nope.parquet')\n```"
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[broken, broken, CODE_Q01],
                    verifier=[verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered" and response.audit.code_retries == 2
    efforts = [r["reasoning_effort"] for r in script.servers["coder"].requests]
    assert efforts == ["low", "low", "high"]
    assert "nope.parquet" in script.servers["coder"].prompts()[1]   # the error went back to the model


def test_code_that_never_runs_stops_after_three_repairs(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    broken = "```python\nimport os\n```"
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[broken] * 4)
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "needs_analyst_review" and response.audit.code_retries == 3
    assert len(script.servers["coder"].requests) == 4
    assert not script.servers["verifier"].requests


def test_a_period_outside_the_data_is_declined_by_code(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    plan = {**PLAN_Q01, "selected_documents": [], "doc_tasks": [], "expected_verdict_type": "metric_lookup",
            "question_period_start": "2026-10-01", "question_period_end": "2026-10-31"}
    script = Script(planner=[plan])
    response = run_question("What was sensor S-402's peak temperature in October 2026?", ws, settings=cfg,
                            client_factory=script.factory, question_id="Q10")
    assert response.status == "out_of_coverage"
    assert "September 2026" in response.summary_markdown and response.final_answer is None
    assert set(script.servers) == {"planner", "extractor", "coder", "verifier"}
    assert not any(script.servers[r].requests for r in ("extractor", "coder", "verifier"))
    assert log_lines(cfg)[-1]["status"] == "out_of_coverage"


def test_a_clarifying_question_is_asked_at_most_once(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    ask = {**PLAN_Q01, "needs_clarification": True, "clarification_question": "Which sensor do you mean?"}
    response = run_question("Was the sensor too hot?", ws, settings=cfg,
                            client_factory=Script(planner=[ask]).factory)
    assert response.status == "needs_clarification" and response.clarification_question == "Which sensor do you mean?"
    history = [{"role": "user", "content": "Was the sensor too hot?"},
               {"role": "assistant", "content": "Which sensor do you mean?", "clarification": True},
               {"role": "user", "content": "S-402"}]
    script = Script(planner=[ask], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    response = run_question("S-402", ws, settings=cfg, client_factory=script.factory, history=history)
    assert response.status == "answered"
    assert "always false" in script.servers["planner"].requests[0]["messages"][0]["content"]


def test_schema_privacy_keeps_documents_away_from_a_cloud_model(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry, base_url=CLOUD_URL, privacy="schema")
    script = Script(planner=[PLAN_Q01], coder=["```python\nsave_values({'final_answer': 'x', 'n': 1})\n```"],
                    verifier=[{**verifier_q01(), "summary_markdown": "No answer.", "recommended_action": None,
                               "verdict_title": "Inconclusive", "verdict_badge": "INCONCLUSIVE", "claims": []}])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert not script.servers["extractor"].requests
    assert any("privacy level 'schema'" in n for n in response.audit.gate_notes)
    catalog = script.servers["planner"].prompts()[0].split("QUESTION:")[0]
    assert "records (column `record`): S-402" not in catalog and "labels not shown" in catalog


def test_below_full_documents_go_out_as_aliases_and_come_back_as_their_ids(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry, privacy="masked")
    alias = ws.doc_aliases("masked")
    plan = {**PLAN_Q01, "selected_documents": [alias[d] for d in PLAN_Q01["selected_documents"]],
            "doc_tasks": [{**task, "doc_id": alias[task["doc_id"]]} for task in PLAN_Q01["doc_tasks"]]}
    script = Script(planner=[plan], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    assert response.audit.sources_used == [S402, DATASHEET, CLAIM]
    assert len(script.servers["extractor"].requests) == 2       # both documents were read under their real ids
    catalog = script.servers["planner"].prompts()[0].split("QUESTION:")[0]
    assert f"doc_id: {alias[DATASHEET]}" in catalog and DATASHEET not in catalog and "S402_sensor_datasheet" not in catalog
    # no agent is told a document's file name: the extractor, the code writer and the verifier see the alias
    for agent in ("extractor", "coder", "verifier"):
        for prompt in script.servers[agent].prompts():
            assert "S402_sensor_datasheet" not in prompt and "supplier_claim_letter" not in prompt, agent
    assert any(f"DOCUMENT: {alias[DATASHEET]}.pdf" in p for p in script.servers["extractor"].prompts())
    # the manager's answer still names the real files
    limit = next(f for f in response.extracted_facts if f.key == "max_operating_temp_c")
    assert limit.source_file == "S402_sensor_datasheet.pdf"


def test_a_model_failure_is_reported_not_raised(hero, tmp_path):
    from analyst_agents.llm import LLMError

    registry, ws = hero
    cfg = settings(tmp_path, registry)
    script = Script(planner=[LLMError("local:fake-model@low: the model could not be reached")])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "needs_analyst_review" and "usable reply" in response.summary_markdown
    assert "could not be reached" in response.audit.error and "could not be reached" not in response.summary_markdown
    assert log_lines(cfg)[-1]["error"]



def test_a_sandbox_without_an_os_boundary_stops_before_any_model_call(hero, tmp_path, monkeypatch):
    """A setting the code writer cannot repair (here an unknown isolation; on Linux, a missing 'external') must not
    cost four model calls that all fail to start; the reply names the setting."""
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    monkeypatch.setenv("ANALYST_SANDBOX_ISOLATION", "bogus")
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "needs_analyst_review" and "ANALYST_SANDBOX_ISOLATION" in response.summary_markdown
    assert not any(s.requests for s in script.servers.values())
    assert log_lines(cfg)[-1]["error"]

def test_no_sources_means_no_model_call(tmp_path):
    from analyst_agents.workspace import Workspace

    registry = tmp_path / "empty_registry"
    registry.mkdir()
    ws = Workspace([], [], registry=registry)
    script = Script()
    response = run_question("Anything?", ws, settings=settings(tmp_path, registry), client_factory=script.factory)
    assert response.status == "declined" and "not connected" in response.summary_markdown
    assert not any(s.requests for s in script.servers.values())


def test_a_failed_run_shows_no_chart(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    wrong = verifier_q01(peak="72.4 °C")
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01, coder=[CODE_Q01], verifier=[wrong] * 3)
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "needs_analyst_review" and response.chart_path is None


def test_the_code_repair_budget_is_per_run_not_per_audit_loop(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    broken = "```python\nimport pandas as pd\npd.read_parquet(DATA_DIR / 'tables/nope.parquet')\n```"
    failed = verifier_q01()
    failed["checks"] = failed["checks"][:4] + [{"name": "verdict_logic", "passed": False, "note": "x"}]
    failed["critique"] = "Recount."
    # 2 repairs, then an audit failure; the fix fails twice more: only 1 repair is left in the budget of 3
    script = Script(planner=[PLAN_Q01], extractor=extractor_q01,
                    coder=[broken, broken, CODE_Q01, broken, broken, CODE_Q01], verifier=[failed, verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.audit.code_retries == 3
    assert response.status == "needs_analyst_review" and len(script.servers["coder"].requests) == 5
    efforts = [r["reasoning_effort"] for r in script.servers["coder"].requests]
    assert efforts == ["low", "low", "high", "high", "high"]


def test_a_clarifying_question_with_unknown_numbers_is_replaced(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    ask = {**PLAN_Q01, "needs_clarification": True,
           "clarification_question": "Do you mean the 17 sensors installed in 2019?"}
    response = run_question("Was the sensor too hot?", ws, settings=cfg, client_factory=Script(planner=[ask]).factory)
    assert response.status == "needs_clarification"
    assert "17" not in response.clarification_question and "2019" not in response.clarification_question


def test_a_clarifying_question_with_an_invented_date_is_replaced(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    ask = {**PLAN_Q01, "needs_clarification": True,
           "clarification_question": "Do you mean February 2026 or 2026-01-09?"}
    response = run_question("Was the sensor too hot?", ws, settings=cfg, client_factory=Script(planner=[ask]).factory)
    assert "February" not in response.clarification_question and "2026-01-09" not in response.clarification_question


def test_an_out_of_coverage_label_does_not_override_the_sources_the_plan_chose(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    contradictory = {**PLAN_Q01, "expected_verdict_type": "out_of_coverage",
                     "question_period_start": None, "question_period_end": None}
    script = Script(planner=[contradictory], extractor=extractor_q01, coder=[CODE_Q01], verifier=[verifier_q01()])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered"


def test_an_out_of_coverage_label_with_nothing_to_read_is_kept(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    nothing = {**PLAN_Q01, "expected_verdict_type": "out_of_coverage", "selected_datasets": [],
               "selected_documents": [], "doc_tasks": [], "question_period_start": None, "question_period_end": None}
    response = run_question("What was the pressure in the paint shop?", ws, settings=cfg,
                            client_factory=Script(planner=[nothing]).factory)
    assert response.status == "out_of_coverage"
