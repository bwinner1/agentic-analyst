"""Benchmark scoring, reporting and runner tests with offline fixtures."""

import csv
import json

import pytest

from analyst_agents import orchestrator
from analyst_agents.schemas import AnalystResponse, AuditRecord, ExtractedFact, VerifiedClaim
from benchmarks import benchmark_common as common
from benchmarks import run_dabstep_eval as dabstep
from benchmarks import run_kpi_eval as kpi
from benchmarks import verify_local_privacy as privacy
from benchmarks.sensor_questions import QUESTIONS


def response(status="answered", *, title="Analysis complete", summary="", action=None, badge=None,
             values=None, final_answer=None, claims=(), facts=(), question_id="Q01", cost=None, seconds=12.5):
    return AnalystResponse(
        status=status, verdict_title=title, summary_markdown=summary, recommended_action=action,
        verdict_badge=badge, computed_values=values or {}, final_answer=final_answer,
        claims=list(claims), extracted_facts=list(facts),
        audit=AuditRecord(run_id=f"fake-{question_id}", timestamp_utc="2026-09-15T10:00:00+00:00", question="test",
                          question_id=question_id, backend="openrouter", is_local_inference=False,
                          privacy_level="full", status=status, verdict_badge=badge, total_duration_sec=seconds,
                          stage_timings=[], prompt_tokens=30, completion_tokens=10, code_retries=1, verifier_loops=2,
                          claims_total=len(claims), claims_passed=len(claims), traceability_rate=float(bool(claims)),
                          external_network_calls=4, llm_calls=4, api_cost_usd=cost, sources_used=[],
                          est_local_cost_chf=3.22),
    )


def claim(shown, computed):
    return VerifiedClaim(label="Measured value", shown_value=shown, computed_value=computed, passed=True,
                         source_file="readings.csv", reference="line 1", kind="code_computed")


def test_numeric_tolerance_and_candidate_sources():
    assert kpi.number_matches(0, [0.05])
    assert not kpi.number_matches(0, [0.051])
    assert kpi.number_matches(1000, [1001])
    assert not kpi.number_matches(1000, [1001.01])
    fact = ExtractedFact(key="amount", value="CHF 18,500", numeric_value=18500, unit="CHF",
                         verbatim_quote="CHF 18,500", source_file="claim.pdf", page_number=1)
    result = response(values={"max": 85, "peak": "Peak 71.44 °C", "enabled": True},
                      claims=[claim("0.01", "29.1")], facts=[fact], final_answer="Downtime 305 minutes")
    reference = {"status": "answered", "verdict": None, "strings": {},
                 "numbers": dict(enumerate([85, 71.4, 0, 29.1, 18500, 305, 1]))}
    score = kpi.score_response(QUESTIONS[0], reference, result, [])
    assert (score.nums_correct, score.nums_total) == (6, 7)


@pytest.mark.parametrize("written", ["2026-09-12", "12.09.2026", "September 12", "12 September", "Sep 12"])
def test_date_and_time_variants(written):
    assert kpi.string_matches("2026-09-12", written.upper())
    assert kpi.string_matches("2026-09-12 14:15", f"14:15 on {written}")
    assert not kpi.string_matches("2026-09-12 14:15", f"14:16 on {written}")


def test_strings_do_not_accept_another_date_or_timestamp():
    assert kpi.string_matches("WO-9041", "Work order wo-9041")
    assert not kpi.string_matches("2026-09-12", "12.09.2025")
    assert not kpi.string_matches("2026-09-12", "September 1")
    assert not kpi.string_matches("2026-09-12 14:15", "14:15")
    assert not kpi.string_matches("2026-09-12 14:15", "September 12 at 10:00, September 13 at 14:15")


@pytest.mark.parametrize(("expected", "value", "badge", "title"), [
    ("REJECTED", None, "CLAIM REJECTED", "Assessment"),
    ("REJECTED", False, None, "Assessment"),
    ("REJECTED", "no", None, "Assessment"),
    ("YES", True, None, "Assessment"),
    ("YES", None, "SPEC EXCEEDED", "Assessment"),
    ("YES", "Confirmed", None, "Assessment"),
    ("NO", None, "WITHIN SPEC", "Assessment"),
    ("NO", "normal", None, "Assessment"),
    ("NO", None, None, "Limit not exceeded"),
])
def test_verdict_mapping(expected, value, badge, title):
    assert kpi.verdict_matches(expected, response(values={"verdict": value}, badge=badge, title=title))


def test_verdict_mapping_does_not_credit_unrelated_or_negated_terms():
    assert not kpi.verdict_matches("NO", response(title="Unknown"))
    assert not kpi.verdict_matches("YES", response(title="Limit not exceeded"))
    assert not kpi.verdict_matches("REJECTED", response("out_of_coverage", title="No data for that period"))


def test_q10_allows_actual_dates_and_rejects_hallucinated_numbers():
    question = QUESTIONS[-1]
    dates = ["2026-09-01", "2026-09-14"]
    reference = {"status": "out_of_coverage", "verdict": None, "strings": {"data_end": dates[-1]}, "numbers": {}}
    good = response("out_of_coverage", summary="No data for October 2026. Coverage is 1 September to 14.09.2026.")
    assert kpi.score_response(question, reference, good, dates).verdict_ok
    for summary in ("Data ends 14 September 2025.", "5 readings in October 2026.", "Data ends at 06:00."):
        assert not kpi.score_response(question, reference, good.model_copy(update={"summary_markdown": summary}),
                                      dates).verdict_ok
    assert not kpi.score_response(question, reference, good.model_copy(update={"computed_values": {"peak": 71.4}}),
                                  dates).verdict_ok
    assert not kpi.score_response(question, reference, response(), dates).verdict_ok


def test_summary_replace_preserves_header_other_sections_and_spacing(tmp_path):
    path = tmp_path / common.SUMMARY_NAME
    common.write_summary_section(path, "TRACK-B", "Original public results")
    original = path.read_text(encoding="utf-8")
    assert original.startswith("# KPI Summary — Agentic Analyst\n")
    assert "<!-- TRACK-A:START -->\n<!-- TRACK-A:END -->" in original
    original = original.replace("Sensor Hero Case and public benchmark results.", "Custom report header.  ")
    path.write_text(original, encoding="utf-8")
    common.write_summary_section(path, "PRIVACY", "MOCK results")
    common.write_summary_section(path, "TRACK-A", "Original KPI results")
    before = path.read_text(encoding="utf-8")
    common.write_summary_section(path, "TRACK-A", "Updated KPI results")
    assert path.read_text(encoding="utf-8") == before.replace("Original KPI results", "Updated KPI results")


def test_timing_stats():
    assert common.timing_stats([]) == (None, None)
    assert common.timing_stats([4]) == (4, 4)
    assert common.timing_stats([30, 10, 20]) == (20, 28)


def _vote(task, submission, answer, score=True):
    return {"task_id": task, "submission_id": submission, "agent_answer": answer, "score": score}


def test_verified_reference_requires_distinct_submissions_and_chooses_most_frequent():
    votes = [_vote("1", "same", "repeat")] * 5 + [_vote("1", "second", "repeat", False)]
    votes += [_vote("2", sid, "most") for sid in ("a", "b", "c")]
    votes += [_vote("2", sid, "also valid") for sid in ("a", "b")]
    votes += [_vote("3", sid, "") for sid in ("a", "b")]
    votes += [_vote("4", sid, "ignored", "true") for sid in ("a", "b")]
    assert dabstep.verified_answers(reversed(votes)) == {
        "2": [dabstep.VerifiedAnswer("most", 3), dabstep.VerifiedAnswer("also valid", 2)],
        "3": [dabstep.VerifiedAnswer("", 2)],
    }


def _task(task_id, level="easy", answer=""):
    return {"task_id": task_id, "level": level, "question": f"Question {task_id}?",
            "guidelines": "Number only.", "answer": answer}


def test_selection_prioritizes_published_dev_then_easy_in_numeric_order():
    dev = [_task("33", "hard", "42"), _task("20", answer="7")]
    all_tasks = [_task("10"), _task("1"), _task("2"), _task("3", "hard"), _task("4"), _task("20")]
    verified = {qid: [dabstep.VerifiedAnswer("7", 2)] for qid in ("10", "2", "3", "4", "20")}
    assert [task.task_id for task in dabstep.select_tasks(dev, all_tasks, verified, 5)] == ["33", "20", "2", "4", "10"]
    selected = dabstep.select_tasks(dev, all_tasks, verified, 2, {"10", "33", "2"})
    assert [(task.task_id, task.reference, task.reference_source) for task in selected] == [
        ("33", "42", "dev_gold"), ("2", "7", "leaderboard_verified (2 submissions)"),
    ]
    assert selected[1].prompt == "Question 2?\n\nAnswer format: Number only."
    verified["20"].append(dabstep.VerifiedAnswer("8", 2))
    assert dabstep.dev_agreement(dev, verified) == (1, 2, ["20"])


def test_kpi_runner_writes_results_for_two_questions(tmp_path, monkeypatch, capsys):
    out = tmp_path / "results"
    registry = tmp_path / "registry"
    baseline = tmp_path / "manual.csv"
    baseline.write_text("id,manual_sec\nQ01,100\nQ02,\n", encoding="utf-8")
    monkeypatch.setattr(kpi, "HERO_DIR", tmp_path / "hero")
    monkeypatch.setattr(kpi, "MANUAL_TEMPLATE", baseline)
    monkeypatch.setattr(kpi, "load_env", lambda: None)
    for role in ("PLANNER", "EXTRACTOR", "CODER", "VERIFIER"):
        monkeypatch.delenv(f"AGENT_{role}_BACKEND", raising=False)
    calls = []

    def run(question, workspace, *, settings, question_id, allow_clarification):
        if calls:
            assert (out / "track_a/Q01.json").is_file()
            assert "Q01,answered" in (out / "kpi_results.csv").read_text()
        calls.append((question_id, question))
        assert len(workspace.dataset_ids) == 5
        assert len(workspace.doc_ids) == 2
        assert workspace.registry == settings.registry == registry
        assert settings.privacy == "full"
        assert settings.agents["coder"].label == "openrouter:chosen-model@high"
        assert allow_clarification is False
        canned = {
            "Q01": response(badge="CLAIM REJECTED", summary="Peak was on 12 September at 14:15.",
                            values={"peak": 71.4, "limit": 85, "above": 0, "claim": 18500}, final_answer="No",
                            claims=[claim("71.4 °C", "71.4")], seconds=65),
            "Q02": response(question_id="Q02", values={"limit": 85, "claim": "CHF 18,500"}, cost=0.000001),
        }[question_id]
        canned.audit.models = {role: cfg.label for role, cfg in settings.agents.items()}
        canned.audit.fact_sheets = settings.fact_sheets      # as run_question records it
        return canned

    monkeypatch.setattr(orchestrator, "run_question", run)
    assert kpi.main(["--only", "Q02,Q01", "--registry", str(registry), "--out", str(out), "--backend", "openrouter",
                     "--agent-model", "coder=chosen-model", "--effort", "coder=high"]) == 0
    assert calls == [(question.id, question.question) for question in QUESTIONS[:2]]
    with (out / "kpi_results.csv").open(newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == (
            "id status agent_sec wall_sec manual_sec manual_source speedup_pct nums_correct nums_total verdict_ok "
            "traceable external_calls claims_passed claims_total code_retries verifier_loops llm_calls prompt_tokens "
            "completion_tokens api_cost_usd run_id error"
        ).split()
        first, second = list(reader)
    assert {key: first[key] for key in ("id", "status", "agent_sec", "manual_sec", "manual_source", "speedup_pct",
                                       "verdict_ok", "traceable", "external_calls", "api_cost_usd", "run_id")} == {
        "id": "Q01", "status": "answered", "agent_sec": "65.0", "manual_sec": "100.0", "manual_source": "stopwatch",
        "speedup_pct": "35.0", "verdict_ok": "True", "traceable": "True", "external_calls": "4",
        "api_cost_usd": "", "run_id": "fake-Q01",
    }
    assert float(first["wall_sec"]) > 0
    assert second["nums_correct"] == second["nums_total"] == "2"
    assert second["manual_source"] == "business-plan assumption (2 analyst hours)"
    assert second["api_cost_usd"] == "1e-06"
    saved = json.loads((out / "track_a/Q01.json").read_text())
    assert saved["audit"]["models"]["coder"] == "openrouter:chosen-model@high"
    report = (out / common.SUMMARY_NAME).read_text(encoding="utf-8")
    assert "<!-- TRACK-A:START -->" in report and "<!-- TRACK-B:START -->" in report
    assert "Over 60 s" in report and "Estimated local cost per answer — n/a" in report
    assert "1/2 answered questions have known cost" in report
    assert "Q01 answered" in capsys.readouterr().out

    # --resume keeps finished questions (re-scored from their saved responses) and refuses other settings
    calls.clear()
    base = ["--only", "Q02,Q01", "--registry", str(registry), "--out", str(out), "--backend", "openrouter",
            "--agent-model", "coder=chosen-model", "--resume"]
    assert kpi.main(base + ["--effort", "coder=low"]) == 2 and calls == []
    assert kpi.main(base + ["--effort", "coder=high"]) == 0 and calls == []
    with (out / "kpi_results.csv").open(newline="") as stream:
        assert [row["id"] for row in csv.DictReader(stream)] == ["Q01", "Q02"]
    assert " to 20" in (out / common.SUMMARY_NAME).read_text(encoding="utf-8")      # run date range


def test_dabstep_runner_records_error_and_continues(tmp_path, monkeypatch):
    root = tmp_path / "data"
    tasks = root / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "dev.jsonl").write_text("\n".join(json.dumps(_task(qid, answer="7")) for qid in ("1", "2")))
    (tasks / "all.jsonl").touch()
    out = tmp_path / "out"
    monkeypatch.setattr(dabstep, "DABSTEP_DIR", root)
    monkeypatch.setattr(dabstep, "load_env", lambda: None)
    monkeypatch.setattr(dabstep, "prepare_files", lambda root: [])
    monkeypatch.setattr(dabstep, "dabstep_workspace", lambda root: dabstep.Workspace([], [], registry=root / "registry"))

    def run(question, workspace, *, settings, question_id, allow_clarification):
        assert not allow_clarification
        assert question == f"Question {question_id}?\n\nAnswer format: Number only."
        if question_id == "1":
            raise RuntimeError("broken question")
        return response(question_id=question_id, final_answer="7")

    monkeypatch.setattr(orchestrator, "run_question", run)
    assert dabstep.main(["--out", str(out)]) == 0
    with (out / "dabstep_results.csv").open(newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == (
            "task_id difficulty reference_source agent_sec wall_sec passed expected got status traceable external_calls "
            "code_retries verifier_loops run_id error"
        ).split()
        error, answered = list(reader)
    assert error["status"] == "error" and error["error"] == "RuntimeError: broken question"
    assert not error["agent_sec"] and float(error["wall_sec"]) > 0
    assert json.loads((out / "track_b/1.json").read_text())["error"] == error["error"]
    assert answered["status"] == "answered" and answered["passed"] == "True"
    assert list(dabstep.read_jsonl(out / "dabstep_submission.jsonl")) == [
        {"task_id": "1", "agent_answer": ""}, {"task_id": "2", "agent_answer": "7"},
    ]
    assert "Accuracy overall — 1/2 (50.0%)" in (out / common.SUMMARY_NAME).read_text(encoding="utf-8")

    # --resume reruns only the errored task, and refuses rows made with other settings
    assert dabstep.main(["--out", str(out), "--resume", "--effort", "verifier=low"]) == 2
    assert dabstep.main(["--out", str(out), "--resume"]) == 0
    summary = (out / common.SUMMARY_NAME).read_text(encoding="utf-8")
    assert "Accuracy overall — 1/2 (50.0%)" in summary and " to 20" in summary   # run date range


def test_privacy_local_mock_exercises_all_agents(tmp_path, monkeypatch, capsys):
    out = tmp_path / "results"
    monkeypatch.setattr(common, "RESULTS_DIR", out)
    monkeypatch.setattr(privacy, "load_env", lambda: None)
    monkeypatch.delenv("LOCAL_LLM_MODEL", raising=False)
    monkeypatch.setenv("AGENT_CODER_BACKEND", "openrouter")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("ANALYST_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("TIMENET_IMPORT_LOGS", str(tmp_path / "logs"))
    monkeypatch.setattr(privacy, "hero_workspace",
                        lambda: kpi.hero_workspace(tmp_path / "registry", hero_dir=tmp_path / "hero"))
    assert privacy.main(["--mock"]) == 0
    report = json.loads((out / "privacy_check.json").read_text())
    assert report["socket_connections_observed"] > 0 and report["non_local_connections"] == []
    assert report["mode"] == "mock" and report["status"] == "answered"
    # Document Reader once per hero document (its one-time fact sheet, before planning), planner, Document Reader
    # for the plan's question (the mock's keys are not on the sheets), coder, verifier
    assert report["is_local_url"] and report["external_network_calls"] == 0 and report["llm_calls"] == 6
    assert report["model"] == privacy.MOCK_MODEL
    assert "MOCK privacy check" in capsys.readouterr().out
    assert "<!-- PRIVACY:START -->\n## Local Privacy Check (MOCK)" in (out / common.SUMMARY_NAME).read_text()


def test_track_b_resume_keeps_finished_rows(tmp_path):
    import csv as _csv
    import json as _json

    from benchmarks import run_dabstep_eval as dab

    out = tmp_path
    with (out / "dabstep_results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = _csv.DictWriter(stream, fieldnames=dab.CSV_COLUMNS)
        writer.writeheader()
        base = {c: "" for c in dab.CSV_COLUMNS}
        writer.writerow({**base, "task_id": "1", "difficulty": "easy", "reference_source": "dev_gold",
                         "agent_sec": "12.5", "wall_sec": "12.6", "passed": "True", "status": "answered",
                         "traceable": "True", "external_calls": "5", "got": "138236"})
        writer.writerow({**base, "task_id": "2", "status": "error", "error": "boom"})
    (out / "dabstep_submission.jsonl").write_text(_json.dumps({"task_id": "1", "agent_answer": "138236"}) + "\n",
                                                  encoding="utf-8")
    rows = dab._finished_rows(out)
    assert [r["task_id"] for r in rows] == ["1"]          # an errored task is run again
    assert rows[0]["agent_sec"] == 12.5 and rows[0]["passed"] is True and rows[0]["external_calls"] == 5
    assert dab._finished_answers(out, {"1"}) == {"1": "138236"}



def test_privacy_address_classification():
    assert privacy.is_local_address("127.0.0.1") and privacy.is_local_address("::1")
    assert privacy.is_local_address("192.168.1.20") and privacy.is_local_address("localhost")
    assert not privacy.is_local_address("104.18.2.115") and not privacy.is_local_address("openrouter.ai")
    assert not privacy.is_local_address("169.254.169.254")          # link-local (cloud metadata), not the LAN


def test_a_verdict_is_wrong_when_any_structured_field_or_the_headline_says_the_opposite():
    rejected = {"status": "answered", "verdict": "REJECTED", "numbers": {}, "strings": {}}
    ok = response(title="NO - Claim Rejected", badge="CLAIM REJECTED", values={"verdict": "REJECTED"})
    assert kpi.score_response(QUESTIONS[0], rejected, ok, []).verdict_ok
    for wrong in (response(title="NO - Claim Rejected", badge="CLAIM CONFIRMED", values={"verdict": "REJECTED"}),
                  response(title="YES - the claim holds, not rejected", badge="CLAIM REJECTED"),
                  response(title="NO - Claim Rejected", values={"verdict": "CONFIRMED"})):
        assert not kpi.verdict_matches("REJECTED", wrong)
    no = {"status": "answered", "verdict": "NO", "numbers": {}, "strings": {}}
    assert kpi.verdict_matches("NO", response(title="Normal Conditions Confirmed In Hall", values={"verdict": "NO"}))
    assert not kpi.verdict_matches("NO", response(title="NO - within range", badge="SPEC EXCEEDED"))
    assert not kpi.verdict_matches("YES", response(title="YES - exceeded", badge="WITHIN SPEC"))
    review = response("needs_analyst_review", title="NO - Claim Rejected", values={"verdict": "REJECTED"})
    assert not kpi.score_response(QUESTIONS[0], rejected, review, []).verdict_ok      # the status counts too
    assert not kpi.score_response(QUESTIONS[4], {**no, "strings": {"day": "2026-09-12"}},
                                  response(title="NO - normal", values={"verdict": "NO"}), []).verdict_ok


def test_a_stated_count_must_reach_the_manager_as_a_count():
    from benchmarks.sensor_questions import ORDER_NOUNS

    reference = {"status": "answered", "verdict": None, "numbers": {}, "strings": {"order": "WO-9041"},
                 "stated": {"orders_before_failure": (1.0, ORDER_NOUNS)}}
    right = [response(title="1 Recalibration Before Failure", final_answer="1 work order before the failure: WO-9041"),
             response(title="Only **1** maintenance job before failure",
                      summary="WO-9041 before the failure; 305 minutes from 2 orders in the whole month."),
             response(title="Mount Recalibration Before Failure",                       # the count in words
                      summary="Exactly one job was logged: WO-9041. Counting every job in September, 2 work orders.")]
    wrong = [response(title="2 Jobs Before Failure", final_answer="2 orders: WO-9041; WO-9048",
                      values={"by_record": ["PUMP-L3: 1 orders"]}),                  # a computed value is not stated
             response(title="2 Jobs Before Failure", summary="See page 1. 1. WO-9041 2. WO-9048"),  # stray 1s
             response(title="2 Jobs Before Failure", summary="1 recalibration and 1 removal"),      # one kind only
             response(title="WO-9041 and WO-9048 before failure"),                                   # no count
             response(title="Two Jobs Before Failure", summary="One of the jobs was WO-9041."),       # part of a set
             response(title="Two Jobs Before Failure", summary="WO-9041, and one other job: WO-9048.")]
    assert all(kpi.score_response(QUESTIONS[5], reference, item, []).verdict_ok for item in right)
    assert not any(kpi.score_response(QUESTIONS[5], reference, item, []).verdict_ok for item in wrong)


def test_numbers_count_only_when_the_manager_was_shown_an_answer():
    fact = ExtractedFact(key="vibration", value="5.0 G RMS", numeric_value=5.0, unit="G RMS",
                         verbatim_quote="5.0 G RMS", source_file="note.txt", page_number=1)
    reference = {"status": "answered", "verdict": None, "numbers": {"vibration": 5.0}, "strings": {}}
    review = response("needs_analyst_review", facts=[fact])
    assert kpi.score_response(QUESTIONS[8], reference, review, []).nums_correct == 0
    assert kpi.score_response(QUESTIONS[8], reference, response(facts=[fact]), []).nums_correct == 1


def test_a_decline_is_traceable_only_where_declining_was_right():
    declined = response("out_of_coverage")
    assert common.traceable(declined, decline_expected=True)
    assert not common.traceable(declined, decline_expected=False)
