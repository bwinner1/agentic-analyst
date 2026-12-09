"""Document fact sheets and the code writer's context: a document is read once for all its facts and the sheet is
cached by the file's content; quotes and short text documents reach the code writer; tables are profiled with
empty and distinct counts; hard questions get more careful code. Models are scripted; staging, the sandbox and the
Check Gate are real."""

import json
import threading
import time
from dataclasses import replace
from pathlib import Path

import httpx
import openai
import pandas as pd
import pytest
from timenet_import.privacy import shape

pytest.importorskip("timenet")
pytest.importorskip("pymupdf")

from analyst_agents.agents import doc_extractor  # noqa: E402
from analyst_agents.config import AgentModelConfig  # noqa: E402
from analyst_agents.documents import PROFILE_VERSION, DocumentStore, _table  # noqa: E402
from analyst_agents import orchestrator  # noqa: E402
from analyst_agents.orchestrator import run_question  # noqa: E402
from analyst_agents.schemas import DocumentRecord, ExtractedFact  # noqa: E402
from analyst_agents.workspace import Workspace  # noqa: E402
from analyst_fakes import (CLAIM, CLOUD_URL, CODE_Q01, DATASHEET, FACT_CLAIM, FACT_LIMIT, PLAN_Q01, Q01,  # noqa: E402
                           Script, extractor_q01, hero_workspace, settings, verifier_q01)

FACT_VIBRATION = {"key": "max_vibration_g_rms", "value": "5.0 G RMS", "numeric_value": 5.0, "unit": "G RMS",
                  "verbatim_quote": "Max Mechanical Vibration: 5.0 G RMS", "source_file": "x.pdf", "page_number": 1}
SHEET_ASK = "Return every fact these pages state"


def reader(request) -> dict:
    """The Document Reader: a whole sheet when indexing, else the facts a doc_task asks for."""
    prompt = request["messages"][-1]["content"]
    prompt = prompt if isinstance(prompt, str) else prompt[0]["text"]
    if SHEET_ASK in prompt:
        return {"facts": [FACT_LIMIT, FACT_VIBRATION] if "Operating Temperature" in prompt else [FACT_CLAIM]}
    return extractor_q01(request)


def q01_script(**overrides) -> Script:
    replies = dict(planner=[PLAN_Q01], extractor=reader, coder=[CODE_Q01], verifier=[verifier_q01()])
    return Script(**(replies | overrides))


@pytest.fixture
def hero(tmp_path):
    return hero_workspace(tmp_path / "case")


def test_a_document_is_read_once_and_its_sheet_serves_later_questions(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry, fact_sheets=True)
    first = q01_script()
    steps = []
    response = run_question(Q01, ws, settings=cfg, client_factory=first.factory,
                            on_status=lambda step, label, state, sec: steps.append((step, label, state)))
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    # every document is indexed before planning, so the planner already sees what each one holds
    prompts = first.servers["extractor"].prompts()
    assert len(prompts) == 2 and all(SHEET_ASK in p for p in prompts)    # both target keys are on the sheets
    assert "INDEXED DOCUMENT FACTS" in first.servers["planner"].prompts()[0]
    assert {r.get("reasoning_effort") for r in first.servers["extractor"].requests} == {"medium"}   # thorough, once
    # a question that is not hard gets the facts its plan names, not the whole sheet
    keys = [f.key for f in response.extracted_facts]
    assert sorted(keys) == ["claim_amount_chf", "max_operating_temp_c"]
    sheets = list((ws.store.root / "fact_sheets").glob("*.json"))
    assert len(sheets) == 2
    sheet = json.loads(next(p for p in sheets if "vibration" in p.read_text(encoding="utf-8")).read_text("utf-8"))
    assert sheet["sha256"] == ws.docs[DATASHEET].sha256 and len(sheet["facts"]) == 2
    assert ("documents", "2 facts from 2 indexed document(s)", "complete") in steps
    # the writer sees which facts the analysis used, the others apart
    shown = first.servers["verifier"].prompts()[0]
    assert (shown.index("DOCUMENT FACTS THE CODE USED") < shown.index("fact:max_operating_temp_c")
            < shown.index("OTHER DOCUMENT FACTS") < shown.index("fact:claim_amount_chf"))

    second = q01_script()
    again = run_question(Q01, ws, settings=cfg, client_factory=second.factory)
    assert again.status == "answered", (again.summary_markdown, again.audit.gate_notes)
    assert second.servers["extractor"].requests == []        # nothing is read again
    planner_prompt = second.servers["planner"].prompts()[0]
    assert "INDEXED DOCUMENT FACTS" in planner_prompt and "max_vibration_g_rms" in planner_prompt
    assert "5.0 G RMS" not in planner_prompt                 # keys only, no values
    assert sorted(f.key for f in again.extracted_facts) == sorted(keys)
    # the code writer sees what each document says, not only the value
    assert "Continuous Operating Temperature: -20.0 °C to +85.0 °C" in second.servers["coder"].prompts()[0]


def test_a_hard_question_gets_every_fact_of_its_documents(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry, fact_sheets=True)
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=lambda request: CODE_Q01)
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    assert sorted(f.key for f in response.extracted_facts) == ["claim_amount_chf", "max_operating_temp_c",
                                                                "max_vibration_g_rms"]
    assert "Max Mechanical Vibration: 5.0 G RMS" in script.servers["coder"].prompts()[0]
    # a selected document whose facts a plain plan names nowhere gives them all
    plain = json.loads(json.dumps(PLAN_Q01))
    plain["doc_tasks"] = plain["doc_tasks"][1:]                # no task for the datasheet, and no key named
    script = q01_script(planner=[plain])
    keys = [f.key for f in run_question(Q01, ws, settings=cfg, client_factory=script.factory).extracted_facts]
    assert sorted(keys) == ["claim_amount_chf", "max_operating_temp_c", "max_vibration_g_rms"]


def test_the_facts_a_script_reads_are_found_in_its_code():
    from analyst_agents.agents.verifier import facts_used
    assert facts_used('a = FACTS["limit_c"]["numeric_value"]\nb = FACTS.get( \'claim_no\' )') == {"limit_c", "claim_no"}
    assert facts_used("for key, fact in FACTS.items():\n    print(key)") is None
    assert facts_used("x = 1") == set()
    # a test reads nothing; a computed key, an alias or FACTS passed whole may read any fact
    assert facts_used('if "b" in FACTS and FACTS["a"]:\n    pass') == {"a"}
    for whole in ('v = [FACTS[k] for k in keys]', 'f = FACTS\nz = f["a"]', 'g(1, FACTS)', 'h(**FACTS)',
                  'v = FACTS.get(name)', 'n = len(FACTS)'):
        assert facts_used(whole) is None, whole


def test_a_doc_task_for_a_fact_the_sheet_lacks_is_still_read(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry, fact_sheets=True)
    assert run_question(Q01, ws, settings=cfg, client_factory=q01_script().factory).status == "answered"
    plan = json.loads(json.dumps(PLAN_Q01))
    plan["doc_tasks"][0]["target_keys"] = ["warranty_period_months"]       # not on the datasheet's sheet
    script = q01_script(planner=[plan])
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    prompts = script.servers["extractor"].prompts()
    assert len(prompts) == 1 and "TARGET KEYS: warranty_period_months" in prompts[0]
    # the reply restates the sheet's limit: one statement, listed once, under the plan's key
    keys = [f.key for f in response.extracted_facts]
    assert keys.count("max_operating_temp_c") == 1 and "max_operating_temp_c_2" not in keys


def test_documents_too_long_to_index_before_planning_are_indexed_once_selected(hero, tmp_path, monkeypatch):
    from analyst_agents import orchestrator
    registry, ws = hero
    monkeypatch.setattr(orchestrator, "MAX_PREINDEX_PARTS", 1)
    script = q01_script()
    response = run_question(Q01, ws, settings=settings(tmp_path, registry, fact_sheets=True),
                            client_factory=script.factory)
    assert response.status == "answered"
    assert "INDEXED DOCUMENT FACTS" not in script.servers["planner"].prompts()[0]
    prompts = script.servers["extractor"].prompts()
    assert sum(SHEET_ASK in p for p in prompts) == 2 and len(prompts) == 4   # two sheets and two doc_tasks at once
    keys = [f.key for f in response.extracted_facts]
    assert keys.count("max_operating_temp_c") == 1 and "max_vibration_g_rms" not in keys   # not named by the plan


def test_at_schema_a_cloud_model_gets_neither_sheet_keys_nor_document_text(hero, tmp_path):
    registry, ws = hero
    local = settings(tmp_path, registry, fact_sheets=True)
    assert run_question(Q01, ws, settings=local, client_factory=q01_script().factory).status == "answered"
    cloud = settings(tmp_path, registry, base_url=CLOUD_URL, privacy="schema", fact_sheets=True)
    script = q01_script(coder=lambda request: CODE_Q01, verifier=lambda request: verifier_q01())
    run_question(Q01, ws, settings=cloud, client_factory=script.factory)
    assert script.servers["extractor"].requests == []
    assert "INDEXED DOCUMENT FACTS" not in script.servers["planner"].prompts()[0]


def test_short_text_documents_reach_the_code_writer_in_full(hero, tmp_path):
    registry, ws = hero
    note = tmp_path / "fee_rules.md"
    note.write_text("# Fee rules\n\nA field left empty or null applies to every value.\n", encoding="utf-8")
    doc = ws.store.add_file(note, department="Finance")
    ws = Workspace(ws.dataset_ids, ws.doc_ids + [doc.doc_id], registry=registry, store=ws.store)
    plan = PLAN_Q01 | {"selected_documents": PLAN_Q01["selected_documents"] + [doc.doc_id],
                       "expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=lambda request: CODE_Q01)
    cfg = settings(tmp_path, registry, fact_sheets=True)
    run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    coder_prompt = script.servers["coder"].prompts()[0]
    assert "DOCUMENT TEXT" in coder_prompt and "applies to every value" in coder_prompt
    assert f"=== {ws.staged_path(doc.doc_id, 'masked')} ===" in coder_prompt and "fee_rules" not in coder_prompt
    narrow = plan | {"expected_verdict_type": "binary_claim", "selected_documents": [DATASHEET, doc.doc_id],
                     "doc_tasks": PLAN_Q01["doc_tasks"][:1]}               # three sources: not hard
    plain = q01_script(planner=[narrow], verifier=lambda request: verifier_q01())
    run_question(Q01, ws, settings=cfg, client_factory=plain.factory)
    assert "applies to every value" in plain.servers["coder"].prompts()[0]   # rules reach a plain question too
    # a local document reader and a cloud code writer: the document stays on this computer, at every level
    cloud_coder = AgentModelConfig(role="coder", backend="openrouter", base_url=CLOUD_URL, model="fake-model",
                                   effort="low")
    hybrid = replace(cfg, agents=cfg.agents | {"coder": cloud_coder}, hard_drafts=1)
    mixed = q01_script(planner=[plan], coder=lambda request: CODE_Q01)
    run_question(Q01, ws, settings=hybrid, client_factory=mixed.factory)
    assert "DOCUMENT TEXT" not in mixed.servers["coder"].prompts()[0]

    cloud =settings(tmp_path, registry, base_url=CLOUD_URL, privacy="schema", fact_sheets=True)
    script = q01_script(planner=[plan], coder=lambda request: CODE_Q01, verifier=lambda request: verifier_q01())
    run_question(Q01, ws, settings=cloud, client_factory=script.factory)
    assert "applies to every value" not in script.servers["coder"].prompts()[0]


def test_a_root_cause_question_gets_two_more_careful_drafts(hero, tmp_path):
    registry, ws = hero
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=lambda request: CODE_Q01)
    response = run_question(Q01, ws, settings=replace(settings(tmp_path, registry), hard_drafts=2), client_factory=script.factory)
    assert response.status == "answered"
    assert [r.get("reasoning_effort") for r in script.servers["coder"].requests] == ["medium", "medium"]
    plain = q01_script()
    run_question(Q01, ws, settings=settings(tmp_path, registry), client_factory=plain.factory)
    assert [r.get("reasoning_effort") for r in plain.servers["coder"].requests] == ["low"]


def _drafts_arriving(first, second):
    """A coder whose first call returns `first` at once and whose second returns `second` a moment later, so the
    first draft arrives (and runs) first. An exception is raised instead of returned."""
    lock, calls = threading.Lock(), []

    def reply(request):
        with lock:
            calls.append(request)
            n = len(calls)
        if n == 2:
            time.sleep(1.5)
        content = first if n == 1 else second
        if isinstance(content, Exception):
            raise content
        return content
    return reply


def _sandbox_events(response):
    trace = json.loads((Path(response.run_dir) / "trace.json").read_text(encoding="utf-8"))
    return [e for e in trace["events"] if e.get("kind") == "sandbox"]


def test_when_one_draft_crashes_the_other_is_used_without_a_repair_round(hero, tmp_path):
    registry, ws = hero
    crash = "```python\nraise ValueError('a slip in a long script')\n```"
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=_drafts_arriving(crash, CODE_Q01))
    response = run_question(Q01, ws, settings=replace(settings(tmp_path, registry), hard_drafts=2), client_factory=script.factory)
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    assert response.audit.code_retries == 0 and len(script.servers["coder"].requests) == 2
    assert [(e["draft"], e["success"]) for e in _sandbox_events(response)] == [(1, False), (2, True)]
    assert response.computed_values["peak_temp_c"] == pytest.approx(71.4)


def test_when_one_drafts_model_call_fails_the_other_draft_is_used(hero, tmp_path):
    registry, ws = hero
    request = httpx.Request("POST", CLOUD_URL)
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=_drafts_arriving(openai.AuthenticationError(
        "refused", response=httpx.Response(401, request=request), body=None), CODE_Q01))
    response = run_question(Q01, ws, settings=replace(settings(tmp_path, registry), hard_drafts=2), client_factory=script.factory)
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    assert [(e["draft"], e["success"]) for e in _sandbox_events(response)] == [(1, True)]


def test_a_local_coder_writes_one_draft_even_for_a_hard_question(hero, tmp_path):
    registry, ws = hero
    cfg = settings(tmp_path, registry)
    assert cfg.agents["coder"].is_local          # the fakes run as a local server
    cfg = replace(cfg, hard_drafts=None)
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=lambda request: CODE_Q01)
    run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert [r.get("reasoning_effort") for r in script.servers["coder"].requests] == ["medium"]


def _cloud_coder(cfg, **changes):
    coder = AgentModelConfig(role="coder", backend="openrouter", base_url=CLOUD_URL, model="fake-model", effort="low")
    return replace(cfg, agents=cfg.agents | {"coder": coder}, **changes)


def _spare_after(seconds, spare):
    """A coder whose first call returns the Q01 script at once and whose second (the spare) returns or raises
    `spare` after `seconds`."""
    lock, calls = threading.Lock(), []

    def reply(request):
        with lock:
            calls.append(request)
            n = len(calls)
        if n == 1:
            return CODE_Q01
        time.sleep(seconds)
        if isinstance(spare, Exception):
            raise spare
        return spare
    return reply


def test_a_spare_draft_is_not_retried_once_the_other_has_run(hero, tmp_path):
    registry, ws = hero
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    lost = openai.APIConnectionError(request=httpx.Request("POST", CLOUD_URL))
    script = q01_script(planner=[plan], coder=_spare_after(5.0, lost))
    cfg = _cloud_coder(settings(tmp_path, registry))
    response = run_question(Q01, ws, settings=cfg, client_factory=script.factory)
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    assert len(script.servers["coder"].requests) == 2       # the spare's lost connection was not retried
    assert orchestrator.SPARE_NOTE not in response.audit.model_notes


def test_an_answer_does_not_wait_long_for_a_spare_draft(hero, tmp_path, monkeypatch):
    registry, ws = hero
    monkeypatch.setattr(orchestrator, "SPARE_WAIT_SEC", 0.5)
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=_spare_after(4.0, CODE_Q01))
    started = time.perf_counter()
    response = run_question(Q01, ws, settings=_cloud_coder(settings(tmp_path, registry)),
                            client_factory=script.factory)
    assert response.status == "answered"
    assert orchestrator.SPARE_NOTE in response.audit.model_notes       # its tokens are not in the record: said so
    assert time.perf_counter() - started < 60


def test_zero_drafts_means_one(hero, tmp_path):
    registry, ws = hero
    plan = PLAN_Q01 | {"expected_verdict_type": "root_cause"}
    script = q01_script(planner=[plan], coder=lambda request: CODE_Q01)
    run_question(Q01, ws, settings=_cloud_coder(settings(tmp_path, registry), hard_drafts=0),
                 client_factory=script.factory)
    assert len(script.servers["coder"].requests) == 1           # a cloud coder would otherwise write two


def test_a_number_saved_only_in_a_text_is_found_as_written_there():
    from analyst_agents.agents.verifier import GateResult, unsaved_numbers
    from analyst_agents.schemas import VerifiedClaim

    def gate(shown):
        return GateResult(passed=False, claims=[VerifiedClaim(
            label="Rate", shown_value=shown, computed_value="", passed=False, source_file="", reference="",
            kind="code_computed", source_key="rate_pct")])

    # the code wrote the rate more precisely than the answer (written exactly, the gate would accept the text key)
    values = {"summary": "rate: 0.504%, share 0.1253"}
    assert unsaved_numbers(gate("0.5%"), values) == ["Rate (inside summary)"]
    assert unsaved_numbers(gate("50%"), values) == []          # 100 times the written rate: the writer's mistake
    assert unsaved_numbers(gate("12.5%"), values) == ["Rate (inside summary)"]   # the fraction 0.1253
    assert unsaved_numbers(gate("7.5%"), values) == []          # found nowhere: back to the writer


def test_saving_a_sheet_waits_for_a_reader_on_windows_and_keeps_a_sheet_another_run_wrote(tmp_path, monkeypatch):
    doc = DocumentRecord(doc_id="d/x", filename="x.pdf", kind="pdf", page_count=1, pages=["p"], size_bytes=1,
                         added_at="2026-12-09T00:00:00+00:00", sha256="a" * 64,
                         stored_path="files/aaaaaaaaaaaaaaaa/x.pdf")
    path = doc_extractor.sheet_path(tmp_path, doc, "m", "auto", "medium")
    fact = ExtractedFact.model_validate(FACT_VIBRATION)
    real, refusals = doc_extractor.os.replace, []

    def busy_twice(src, dst):
        if len(refusals) < 2:
            refusals.append(dst)
            raise PermissionError("in use")
        real(src, dst)

    monkeypatch.setattr(doc_extractor.time, "sleep", lambda s: None)
    monkeypatch.setattr(doc_extractor.os, "replace", busy_twice)
    doc_extractor.save_sheet(path, doc, [fact], [])
    assert len(refusals) == 2 and doc_extractor.cached_sheet(path, doc)

    def always_busy(src, dst):
        raise PermissionError("in use")

    monkeypatch.setattr(doc_extractor.os, "replace", always_busy)
    doc_extractor.save_sheet(path, doc, [], [])            # another run's valid sheet is there: it is kept
    assert len(doc_extractor.cached_sheet(path, doc)) == 1
    other = doc_extractor.sheet_path(tmp_path, doc, "another", "auto", "medium")
    with pytest.raises(PermissionError):
        doc_extractor.save_sheet(other, doc, [], [])
    assert not list(tmp_path.glob("*.tmp"))                # no temporary file is left behind


def test_a_column_left_out_for_having_one_value_still_describes_every_row(hero):
    _, ws = hero
    full = ws.describe_catalog("full")
    assert full.count("left out at import, one value in every row: line (All readings are on Line 3.)") == 3
    masked = ws.describe_catalog("masked")
    assert masked.count("left out at import, one value in every row: line\n") == 3
    assert "All readings are on Line 3" not in masked


def test_sheet_parts_keep_each_call_small():
    doc = DocumentRecord(doc_id="d/x", filename="x.md", kind="text", page_count=4,
                         pages=["a" * 5000, "b" * 2000, "c" * 1500, "d" * 9000], sha256="0" * 64, size_bytes=1,
                         added_at="2026-12-09T00:00:00+00:00", stored_path="files/0000000000000000/x.md")
    assert doc_extractor.sheet_parts(doc) == [[1, 2], [3], [4]]
    huge = doc.model_copy(update={"pages": ["a" * 100, "b" * (doc_extractor.MAX_DOC_CHARS + 1), "c" * 100]})
    assert doc_extractor.sheet_parts(huge) == [[1, 3]]       # a page the question-time reader leaves out


def test_a_document_that_cannot_be_indexed_does_not_stop_a_question_that_does_not_need_it(hero, tmp_path):
    registry, ws = hero
    note = tmp_path / "shift_notes.md"
    note.write_text("# Shift notes\n\nNothing unusual on the night shift.\n", encoding="utf-8")
    extra = ws.store.add_file(note, department="Operations")
    ws = Workspace(ws.dataset_ids, ws.doc_ids + [extra.doc_id], registry=registry, store=ws.store)
    request = httpx.Request("POST", CLOUD_URL)

    def flaky(request_):
        prompt = request_["messages"][-1]["content"]
        prompt = prompt if isinstance(prompt, str) else prompt[0]["text"]
        if "night shift" in prompt:
            raise openai.AuthenticationError("refused", response=httpx.Response(401, request=request), body=None)
        return reader(request_)

    script = q01_script(extractor=flaky)
    response = run_question(Q01, ws, settings=settings(tmp_path, registry, fact_sheets=True),
                            client_factory=script.factory)
    assert response.status == "answered", (response.summary_markdown, response.audit.gate_notes)
    trace = json.loads((Path(response.run_dir) / "trace.json").read_text(encoding="utf-8"))
    failed = [e for e in trace["events"] if e.get("kind") == "fact_sheet" and e.get("error")]
    assert [e["doc_id"] for e in failed] == [extra.doc_id]


def test_removing_a_document_removes_its_cached_sheets_unless_a_copy_remains(tmp_path):
    store = DocumentStore(tmp_path / "docs")
    one, two = tmp_path / "a.md", tmp_path / "b.md"
    one.write_text("# Rules\n\nSame text.\n", encoding="utf-8")
    two.write_text("# Rules\n\nSame text.\n", encoding="utf-8")
    first, second = store.add_file(one, department="Ops"), store.add_file(two, department="Ops")
    sheet = doc_extractor.sheet_path(store.root / "fact_sheets", first, "m", "auto", "medium")
    doc_extractor.save_sheet(sheet, first, [], [])
    store.remove(first.doc_id)
    assert sheet.exists()                   # the copy under another name still has this content
    store.remove(second.doc_id)
    assert not sheet.exists()


def test_a_cached_sheet_is_used_only_for_the_same_content(tmp_path):
    base = dict(doc_id="d/x", filename="x.pdf", kind="pdf", page_count=1, pages=["p"], size_bytes=1,
                added_at="2026-12-09T00:00:00+00:00")
    doc = DocumentRecord(**base, sha256="a" * 64, stored_path="files/aaaaaaaaaaaaaaaa/x.pdf")
    path = doc_extractor.sheet_path(tmp_path, doc, "qwen/qwen4-35b-a3b", "auto", "medium")
    fact = ExtractedFact.model_validate(FACT_VIBRATION | {"source_file": "x.pdf"})
    doc_extractor.save_sheet(path, doc, [fact], [])
    renamed = doc.model_copy(update={"filename": "renamed.pdf"})
    assert [f.source_file for f in doc_extractor.cached_sheet(path, renamed)] == ["renamed.pdf"]
    changed = DocumentRecord(**base, sha256="b" * 64, stored_path="files/bbbbbbbbbbbbbbbb/x.pdf")
    assert doc_extractor.sheet_path(tmp_path, changed, "qwen/qwen4-35b-a3b", "auto", "medium") != path
    assert doc_extractor.cached_sheet(path, changed) is None
    assert doc_extractor.sheet_path(tmp_path, doc, "another-model", "auto", "medium") != path
    assert doc_extractor.sheet_path(tmp_path, doc, "qwen/qwen4-35b-a3b", "auto", "high") != path
    long = "x" * 70
    assert doc_extractor.sheet_path(tmp_path, doc, long, "auto", "medium") !=         doc_extractor.sheet_path(tmp_path, doc, long, "always", "medium")      # a long model name keeps vision apart
    path.write_text("{not json", encoding="utf-8")
    assert doc_extractor.cached_sheet(path, doc) is None


def test_tables_are_profiled_with_empty_and_distinct_counts(tmp_path):
    table = _table(pd.DataFrame({"aci": [[], ["A", "B"], None, ["B"]], "rate": [1, 2, 2, 3],
                                 "id": [f"ID-{n:04d}" for n in range(4)]}))
    aci, rate, ident = table.columns
    assert (aci.dtype, aci.n_missing, aci.n_empty, aci.n_distinct, aci.values) == ("list", 1, 1, 2, ["A", "B"])
    assert (rate.n_distinct, rate.values) == (3, ["1", "2", "3"])
    assert ident.n_distinct == 4

    rules = [{"id": n, "aci": aci, "is_credit": credit} for n, (aci, credit) in
             enumerate([([], None), (["A", "B"], True), (["C"], False)] * 5)]
    path = tmp_path / "fees.json"
    path.write_text(json.dumps(rules), encoding="utf-8")
    store = DocumentStore(tmp_path / "docs")
    doc = store.add_file(path, department="Finance")
    (tmp_path / "registry").mkdir()
    ws = Workspace([], [doc.doc_id], registry=tmp_path / "registry", store=store)
    full = ws.describe_catalog("full")
    assert "aci (list, 0 missing, 5 empty, 3 distinct items) values: A | B | C" in full
    masked = ws.describe_catalog("masked")
    assert "5 empty" in masked and "values:" not in masked
    manifest = ws.stage(tmp_path / "run", None, [doc.doc_id], privacy="masked")
    aci_col = next(c for t in manifest.tables if t.table for c in t.table.columns if c.name == "aci")
    saved = json.loads((tmp_path / "run" / "manifest.json").read_text(encoding="utf-8"))
    saved_aci = next(c for t in saved["tables"] if t["table"] for c in t["table"]["columns"] if c["name"] == "aci")
    assert aci_col.values == ["A", "B", "C"]
    assert saved_aci["values"] == list(dict.fromkeys(shape(v) for v in "ABC"))[:4]      # shapes only below 'full'


def test_a_file_profiled_by_an_older_version_is_profiled_again(tmp_path):
    path = tmp_path / "rates.csv"
    path.write_text("tier,rate\ngold,1\nsilver,2\n", encoding="utf-8")
    store = DocumentStore(tmp_path / "docs")
    doc = store.add_file(path, department="Finance")
    old = doc.model_copy(update={"profile_version": 0, "tables": [t.model_copy(update={"columns": [
        c.model_copy(update={"n_distinct": None, "values": []}) for c in t.columns]}) for t in doc.tables]})
    store._index_path(doc.doc_id).write_text(old.model_dump_json(), encoding="utf-8")
    again = store.add_file(path, department="Finance")
    assert again.doc_id == doc.doc_id and again.profile_version == PROFILE_VERSION
    assert again.tables[0].columns[0].values == ["gold", "silver"]
    assert [d.doc_id for d in store.list()] == [doc.doc_id]
