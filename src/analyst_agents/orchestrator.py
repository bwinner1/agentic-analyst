"""The deterministic orchestrator: a plain Python state machine (not a model) that runs the four agents.

    plan ─► documents (parallel) ─► analysis (code + sandbox, up to 3 repairs) ─► verify (Gate 2 audit + Gate 1
    Check Gate, up to 2 loops) ─► finalize (AuditRecord line, run trace, evidence pack)

Control flow, limits and every decision about what a person sees are in code: models only plan, read, write
code and phrase. Each stage is timed with time.perf_counter (the Time KPI), every run appends one AuditRecord to
the audit log whatever its outcome, and an answer is only 'answered' when both gates passed.
"""

from __future__ import annotations

import json
import os
import re
import stat
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import closing
from concurrent.futures import Future, ThreadPoolExecutor, as_completed, wait
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import sandbox
from .agents import code_analyst, doc_extractor, planner, verifier
from .config import AgentModelConfig, AnalystSettings
from .figures import date_tokens, number_tokens, same_written_date
from .llm import LLMClient, LLMError, UsageMeter
from .schemas import (AnalystResponse, AuditRecord, DocExtractionTask, ExtractedFact, InvestigationPlan,
                      SandboxResult, StageTiming, VerifiedClaim, VerifierOutput)
from .workspace import Workspace, manifest_text

_LOG_LOCK = threading.Lock()
StatusCallback = Callable[[str, str, str, "float | None"], None]   # (step, label, state, seconds)
ClientFactory = Callable[[AgentModelConfig, UsageMeter], LLMClient]

STEP_LABELS = {
    "plan": "Planning the investigation",
    "documents": "Reading documents",
    "analysis": "Computing the numbers offline",
    "verify": "Checking every number",
    "finalize": "Writing the answer",
}


class _Run:
    """The state of one question: timers, telemetry, trace."""

    def __init__(self, question: str, workspace: Workspace, settings: AnalystSettings,
                 on_status: StatusCallback | None, factory: ClientFactory):
        self.question, self.workspace, self.settings = question, workspace, settings
        self.on_status = on_status
        self.meter = UsageMeter()
        self.clients = {role: factory(cfg, self.meter) for role, cfg in settings.agents.items()}
        self.run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
        self.run_dir = settings.resolved_runs_dir() / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.started = time.perf_counter()
        self.timings: dict[str, StageTiming] = {}
        self.trace: dict = {"run_id": self.run_id, "question": question, "events": []}
        self.gate_notes: list[str] = []
        self.code_retries = 0
        self.verify_loops = 0
        self.background: list[Future] = []     # model calls left running (a spare code draft)

    # --- progress and timing -------------------------------------------------------------------------------

    def status(self, step: str, state: str, seconds: float | None = None, label: str | None = None) -> None:
        if self.on_status is not None:
            try:
                self.on_status(step, label or STEP_LABELS[step], state, seconds)
            except Exception:   # a broken progress display must not break the analysis
                pass

    def timed(self, stage: str, role: str | None, seconds: float, *, effort: str | None = None, retries: int = 0):
        cfg = self.settings.agents.get(role) if role else None
        timing = self.timings.get(stage)
        if timing is None:
            timing = StageTiming(stage=stage, duration_sec=0.0, model_used=cfg.model if cfg else "code",
                                 reasoning_effort=(effort or cfg.effort) if cfg else "-")
            self.timings[stage] = timing
        timing.duration_sec += seconds
        timing.retries += retries
        if effort and cfg and effort != timing.reasoning_effort and effort not in timing.reasoning_effort:
            timing.reasoning_effort += f"->{effort}"

    def event(self, kind: str, **data) -> None:
        self.trace["events"].append({"t": round(time.perf_counter() - self.started, 3), "kind": kind, **data})


def run_question(question: str, workspace: Workspace, *, settings: AnalystSettings | None = None,
                 history: list[dict] | None = None, on_status: StatusCallback | None = None,
                 question_id: str | None = None, allow_clarification: bool = True,
                 client_factory: ClientFactory | None = None) -> AnalystResponse:
    """Answer one question over the workspace's sources. Never raises for a model or data problem: the
    response's status says what happened, and the audit log gets one line either way."""
    settings = settings or AnalystSettings.from_env()
    run = _Run(question, workspace, settings, on_status, client_factory or (lambda cfg, meter: LLMClient(cfg, meter)))
    try:
        try:
            sandbox.isolation()
        except (OSError, ValueError) as exc:
            # No analysis could run, and the code writer cannot repair a setting: stop before any model is asked.
            response = _response(
                run, "needs_analyst_review", "The sandbox is not set up on this computer",
                f"The question was not answered because the analysis code could not run safely here: {exc}. "
                "An administrator has to fix this setting; no model was asked.", None,
                error=f"{type(exc).__name__}: {exc}")
        else:
            response = _pipeline(run, history, allow_clarification)
    except LLMError as exc:
        # LLMError covers an unreachable service, a refused request and a reply cut off or malformed
        response = _response(run, "needs_analyst_review", "The model gave no usable reply",
                             "The question was not answered because the model did not return a usable reply (the "
                             "service may be unreachable, or the reply was cut off or malformed). Please try again; "
                             "the details are in the proof section.", None, error=str(exc))
    except Exception as exc:   # an unexpected bug: say so honestly and keep the trace
        response = _response(run, "needs_analyst_review", "The analysis stopped with an error",
                             "The question was not answered because the analysis stopped with an internal error. "
                             "The run's trace has the details for an analyst.", None,
                             error=f"{type(exc).__name__}: {exc}")
    return _finalize(run, response, question_id)


# --- the pipeline ------------------------------------------------------------------------------------------

def _pipeline(run: _Run, history: list[dict] | None, allow_clarification: bool) -> AnalystResponse:
    ws, settings = run.workspace, run.settings
    if not ws.dataset_ids and not ws.doc_ids:
        return _response(run, "declined", "No sources selected",
                         "The analyst is not connected to any source yet: tick a source on the left, or load the "
                         "Sensor Hero Case.", None)
    catalog = ws.describe_catalog(settings.privacy)
    _index_documents(run)

    # 1 plan
    run.status("plan", "running")
    t0 = time.perf_counter()
    if any(t.get("role") == "assistant" and t.get("clarification") for t in (history or [])):
        allow_clarification = False     # at most one clarifying question per conversation
    catalog += _indexed_facts_text(run)
    plan = planner.run(run.clients["planner"], run.question, catalog, history=history,
                       allow_clarification=allow_clarification, today=datetime.now().strftime("%Y-%m-%d"))
    plan = _clean_plan(plan, ws, run)
    run.timed("plan", "planner", time.perf_counter() - t0)
    run.trace["plan"] = plan.model_dump()
    run.status("plan", "complete", time.perf_counter() - t0)

    if plan.needs_clarification and plan.clarification_question:
        asked = _checked_clarification(run.question, plan.clarification_question, catalog)
        return _response(run, "needs_clarification", "One question first", asked, None, plan=plan,
                         clarification_question=asked)
    coverage_reply = _coverage_check(plan, ws, run)
    if coverage_reply is not None:
        return coverage_reply
    if not plan.selected_datasets and not plan.selected_documents:
        return _response(run, "declined", "No source answers this",
                         "None of the selected sources holds data for this question. Add the file that does, or "
                         "rephrase the question.", None, plan=plan)

    # 2 documents (parallel)
    data_dir = run.run_dir / "data"
    manifest = ws.stage(data_dir, plan.selected_datasets, plan.selected_documents, privacy=settings.privacy)
    hard = _is_hard(plan)
    facts = _read_documents(run, plan, hard=hard)
    # What the models see of the facts: below 'full' a document is named by its alias, not its file name. The real
    # name stays on `facts`, which only the local Check Gate and the manager's answer use.
    model_facts = _facts_for_models(facts, ws, plan, settings.privacy)
    _write_facts(data_dir, model_facts)
    files = manifest_text(manifest, settings.privacy, ws.doc_aliases(settings.privacy))
    # Agent 3 and the auditor see exactly the staged sources: a file that is not staged cannot be read.
    catalog = ws.describe_catalog(settings.privacy, plan.selected_datasets, plan.selected_documents)
    entities = verifier.entity_phrases(run.question, *(f.verbatim_quote for f in facts), *(f.value for f in facts),
                                       labels=[r for t in manifest.tables for r in t.record_labels])
    # the names a manager knows: staged table paths and document ids (quality/claim.pdf) -> the file's label
    source_labels = {t.path: t.source_label for t in manifest.tables}
    for d in plan.selected_documents:      # scripts name a document by its id, with or without the file's suffix
        if d in ws.docs:
            name = ws.docs[d].filename
            for key in dict.fromkeys((d, ws.doc_alias(d, settings.privacy))):    # below 'full' it knows doc1
                source_labels |= {key: name, key + Path(name).suffix.lower(): name, key + Path(name).suffix: name}

    documents = _text_documents(run, plan)     # rules and definitions: every question that selects them
    run.event("difficulty", hard=hard, verdict_type=plan.expected_verdict_type,
              sources=len(plan.selected_datasets) + len(plan.selected_documents), text_documents=list(documents))

    # 3 analysis, 4 verify
    attempt = 0
    critique: str | None = None
    result: SandboxResult | None = None
    code: str | None = None
    writer_notes: list[str] | None = None
    output: VerifierOutput | None = None
    gate: verifier.GateResult | None = None
    while True:
        if result is None or critique:
            code, result, attempt = _analysis(run, plan, catalog, files, model_facts, data_dir, code, critique,
                                              attempt, documents=documents, hard=hard)
            critique = None
            if not result.success:
                return _response(run, "needs_analyst_review", "The numbers could not be computed",
                                 "The analysis code still failed after "
                                 f"{settings.max_code_retries} repairs, so no number is shown. The last error is "
                                 "in the proof section for an analyst.", None, plan=plan, facts=facts, code=code,
                                 result=result, error=result.error)
        run.status("verify", "running")
        t0 = time.perf_counter()
        output = verifier.synthesize(run.clients["verifier"], question=run.question, plan=plan, facts=model_facts,
                                     code=code, computed_values=result.computed_values, stdout=result.stdout,
                                     notes=writer_notes)
        audit_ok, audit_critique = verifier.audit_result(output)
        gate = verifier.check_claims(output, computed_values=result.computed_values, facts=facts, code=code,
                                     question=run.question,
                                     source_labels=source_labels,
                                     entities=entities)
        seconds = time.perf_counter() - t0
        run.timed("verify", "verifier", seconds)
        run.event("verify", loop=run.verify_loops, audit_passed=audit_ok, critique=audit_critique,
                  checks=[c.model_dump() for c in output.checks], gate_passed=gate.passed, gate_notes=gate.notes,
                  output=output.model_dump())
        if audit_ok and gate.passed:
            run.status("verify", "complete", seconds)
            break
        run.gate_notes += ([f"audit: {audit_critique or 'incomplete audit'}"] if not audit_ok else []) + \
                          [f"check gate: {n}" for n in gate.notes]
        if run.verify_loops >= settings.max_verify_loops:
            run.status("verify", "error", seconds)
            return _review_response(run, plan, facts, code, result, output, gate, audit_ok, audit_critique)
        run.verify_loops += 1
        run.timings["verify"].retries += 1
        run.status("verify", "running", seconds, label=f"Fixing what the check found (loop {run.verify_loops})")
        unsaved = verifier.unsaved_numbers(gate, result.computed_values, facts=facts, stdout=result.stdout,
                                           mask=sorted(entities))
        if (not audit_ok and audit_critique) or unsaved:
            # the code is wrong, or it did not save a number the answer needs: fix it, run it, write again
            critique = "\n\n".join(([audit_critique] if not audit_ok and audit_critique else [])
                                   + ([UNSAVED_CRITIQUE + "; ".join(unsaved)] if unsaved else []))
            writer_notes = None
        else:
            writer_notes = gate.notes or ["the audit was incomplete: give all five checks"]

    # 5 answered
    claims = gate.claims
    return _response(run, "answered", output.verdict_title, output.summary_markdown, output.recommended_action,
                     badge=output.verdict_badge, plan=plan, facts=facts, code=code, result=result, claims=claims)


def _clean_plan(plan: InvestigationPlan, ws: Workspace, run: _Run) -> InvestigationPlan:
    """Keep only sources that exist in the workspace; a document task implies its document is selected.
    Below 'full' the planner saw documents as doc1, doc2, ...: map those back to their doc_ids first."""
    privacy = run.settings.privacy
    plan = plan.model_copy(update={
        "selected_documents": [ws.resolve_doc(d, privacy) for d in plan.selected_documents],
        "doc_tasks": [t.model_copy(update={"doc_id": ws.resolve_doc(t.doc_id, privacy)}) for t in plan.doc_tasks]})
    datasets = [d for d in dict.fromkeys(plan.selected_datasets) if d in ws.dataset_ids]
    tasks = [t for t in plan.doc_tasks if t.doc_id in ws.doc_ids and ws.docs[t.doc_id].kind in ("pdf", "text")]
    documents = [d for d in dict.fromkeys(plan.selected_documents + [t.doc_id for t in tasks]) if d in ws.doc_ids]
    dropped = (set(plan.selected_datasets) - set(datasets)) | (set(plan.selected_documents) - set(documents))
    if dropped:
        run.event("plan_cleaned", dropped=sorted(dropped))
    if not datasets and not documents and not plan.needs_clarification and plan.expected_verdict_type != "out_of_coverage":
        datasets, documents = list(ws.dataset_ids), list(ws.doc_ids)     # the planner chose nothing usable: use all
        run.event("plan_fallback", note="planner selected no known source; using every selected source")
    return plan.model_copy(update={"selected_datasets": datasets, "selected_documents": documents, "doc_tasks": tasks})


def _coverage_check(plan: InvestigationPlan, ws: Workspace, run: _Run) -> AnalystResponse | None:
    """Out of coverage is decided by code: the period asked about overlaps no selected dataset's time range."""
    start, end = _period(plan.question_period_start), _period(plan.question_period_end, end=True)
    ranges = {d: ws.coverage([d]) for d in plan.selected_datasets}
    ranges = {d: (_naive(r[0]), _naive(r[1])) for d, r in ranges.items() if r is not None}
    if (start or end) and ranges:
        lo, hi = start or pd.Timestamp.min, end or pd.Timestamp.max
        if not any(r[0] <= hi and r[1] >= lo for r in ranges.values()):
            first = min(r[0] for r in ranges.values())
            last = max(r[1] for r in ranges.values())
            run.event("out_of_coverage", asked=[str(start), str(end)], covered=[str(first), str(last)])
            return _response(run, "out_of_coverage", "No data for that period",
                             f"No data for that period. The selected sources cover {first:%d %B %Y} to "
                             f"{last:%d %B %Y}, so I cannot answer for the period you asked about.", None, plan=plan)
        return None
    if plan.expected_verdict_type == "out_of_coverage" and not plan.selected_datasets and not plan.selected_documents:
        # The planner's label alone counts only when it also found nothing to read: a plan that selects sources
        # (and asks questions of them) goes on to the analysis, which shows what the sources do hold.
        return _response(run, "out_of_coverage", "Not in the selected sources",
                         "The selected sources do not hold data for what the question asks about.", None, plan=plan)
    return None


def _period(text: str | None, end: bool = False) -> pd.Timestamp | None:
    if not text:
        return None
    try:
        stamp = _naive(pd.Timestamp(text))
    except (ValueError, TypeError):
        return None
    return stamp + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1) if end and stamp == stamp.normalize() else stamp


def _naive(stamp: pd.Timestamp) -> pd.Timestamp:
    """Compare times as naive UTC: a dataset or a plan may carry a time zone, the other not."""
    stamp = pd.Timestamp(stamp)
    return stamp.tz_convert("UTC").tz_localize(None) if stamp.tzinfo is not None else stamp


def _checked_clarification(question: str, asked_back: str, catalog: str) -> str:
    """The planner's clarifying question, if every number in it is written in the person's question or the
    catalog and every date in it names a date written there (part by part); otherwise a plain question without
    numbers (a clarification states no unchecked figures either)."""
    source = question + "\n" + catalog
    known = {t.value for t in number_tokens(source)}
    known_dates = date_tokens(source)
    numbers_ok = all(t.value in known for t in number_tokens(asked_back))
    dates_ok = all(any(same_written_date(d, k) for k in known_dates) for d in date_tokens(asked_back))
    if numbers_ok and dates_ok:
        return asked_back
    return ("Which sensor, machine or period do you mean? Please name it as it appears in your sources, "
            "so I analyse the right data.")


def _sheet_effort(run: _Run) -> str:
    return "high" if run.settings.agents["extractor"].effort == "high" else run.settings.sheet_effort


def _sheet_file(run: _Run, doc_id: str) -> Path:
    cfg = run.settings.agents["extractor"]
    return doc_extractor.sheet_path(run.workspace.store.root / "fact_sheets", run.workspace.docs[doc_id],
                                    cfg.model, cfg.vision, _sheet_effort(run))


def _indexed_facts_text(run: _Run) -> str:
    """For the planner: the keys of every document's cached fact sheet, so it plans with what is already known.
    Keys only (no values), and none at 'schema' unless the planner runs locally."""
    ws, settings = run.workspace, run.settings
    if not settings.fact_sheets or (settings.privacy == "schema" and not settings.agents["planner"].is_local):
        return ""
    lines = []
    for doc_id in ws.doc_ids:
        doc = ws.docs[doc_id]
        if doc.kind not in ("pdf", "text"):
            continue
        sheet = doc_extractor.cached_sheet(_sheet_file(run, doc_id), doc)
        if sheet:
            keys = list(dict.fromkeys(f.key for f in sheet))
            lines.append(f"- {ws.doc_alias(doc_id, settings.privacy)}: " + ", ".join(keys[:80])
                         + (f", ... ({len(keys)} in all)" if len(keys) > 80 else ""))
    if not lines:
        return ""
    return ("\n\nINDEXED DOCUMENT FACTS (read earlier; the keys the plan writes reach the code):\n"
            + "\n".join(lines))


MAX_PREINDEX_PARTS = 16      # new documents are indexed before planning when that takes at most this many model calls


def _sheets_allowed(run: _Run) -> bool:
    settings = run.settings
    return settings.fact_sheets and not (settings.privacy == "schema" and not settings.agents["extractor"].is_local)


def _submit_sheet_parts(run: _Run, pool: ThreadPoolExecutor, doc_ids: list[str]) -> list[tuple[str, Future]]:
    ws, settings = run.workspace, run.settings
    cfg = settings.agents["extractor"]
    effort = _sheet_effort(run)
    return [(doc_id, pool.submit(doc_extractor.read_sheet_part, run.clients["extractor"], ws.docs[doc_id], part,
                                 ws.store, vision=cfg.vision, effort=effort,
                                 shown_name=_shown_doc_name(ws, doc_id, settings.privacy)))
            for doc_id in doc_ids for part in doc_extractor.sheet_parts(ws.docs[doc_id])]


def _save_sheets(run: _Run, doc_ids: list[str], futures: list[tuple[str, Future]], *,
                 skip_failed: bool = False) -> dict[str, list[ExtractedFact]]:
    """Collect the parts of each document's sheet, in page order, and cache the sheet. With skip_failed, a
    document a model call failed on gets no sheet (it is read again when a plan selects it); else the error stops
    the run, as a failed document reading always has."""
    results, failed = [], set()
    for doc_id, future in futures:
        try:
            results.append((doc_id, future.result()))
        except LLMError as exc:
            if not skip_failed:
                raise
            if doc_id not in failed:
                run.event("fact_sheet", doc_id=doc_id, built=False, error=str(exc)[:300])
            failed.add(doc_id)
    sheets = {}
    for doc_id in doc_ids:
        if doc_id in failed:
            continue
        parts = [result for d, result in results if d == doc_id]
        sheet = doc_extractor.unique_keys([f for doc_facts, _ in parts for f in doc_facts])
        dropped = [n for _, notes in parts for n in notes]
        doc_extractor.save_sheet(_sheet_file(run, doc_id), run.workspace.docs[doc_id], sheet, dropped)
        sheets[doc_id] = sheet
        run.event("fact_sheet", doc_id=doc_id, built=True, facts=len(sheet), dropped=dropped)
    return sheets


def _index_documents(run: _Run) -> None:
    """Before planning: index every pdf and text document of the workspace that has no fact sheet yet, so the
    planner sees what each document holds when it chooses sources. Skipped when that needs more than
    MAX_PREINDEX_PARTS model calls: the selected documents are then indexed after planning."""
    if not _sheets_allowed(run):
        return
    ws = run.workspace
    missing = [d for d in ws.doc_ids if ws.docs[d].kind in ("pdf", "text")
               and doc_extractor.cached_sheet(_sheet_file(run, d), ws.docs[d]) is None]
    if not missing:
        return
    parts = sum(len(doc_extractor.sheet_parts(ws.docs[d])) for d in missing)
    if parts > MAX_PREINDEX_PARTS:
        run.event("index_deferred", documents=len(missing), calls=parts)
        return
    run.status("plan", "running", label=f"Reading {len(missing)} new document(s) once, for all their facts")
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, run.settings.max_doc_workers)) as pool:
        _save_sheets(run, missing, _submit_sheet_parts(run, pool, missing), skip_failed=True)
    run.timed("documents", "extractor", time.perf_counter() - t0, effort=_sheet_effort(run))


def _sheet_facts(plan: InvestigationPlan, doc_id: str, sheet: list[ExtractedFact], hard: bool) -> list[ExtractedFact]:
    """What a document's sheet adds to the analysis. A hard question gets every fact; any other the facts its plan
    names (a doc_task's target key, or a key written in the goal or steps), so a narrow question stays narrow. A
    selected document whose facts the plan names nowhere gives them all: it was chosen for a reason."""
    if hard:
        return sheet
    named = {k for t in plan.doc_tasks for k in t.target_keys}
    named |= set(re.findall(r"[a-z][a-z0-9_]+", " ".join([plan.analysis_goal, *plan.analysis_steps]).lower()))
    picked = [f for f in sheet if f.key in named]
    has_task = any(t.doc_id == doc_id for t in plan.doc_tasks)
    return picked if picked or has_task else sheet


def _read_documents(run: _Run, plan: InvestigationPlan, *, hard: bool = False) -> list[ExtractedFact]:
    """The facts of the selected documents: from each pdf or text document's fact sheet (cached by its content;
    built now when missing) all facts for a hard question, else those the plan names; plus what the plan's
    doc_tasks ask for that a cached sheet does not already hold. All model calls run in parallel."""
    ws, settings = run.workspace, run.settings
    tasks = _merge_tasks(plan.doc_tasks)
    readable = [d for d in plan.selected_documents if d in ws.docs and ws.docs[d].kind in ("pdf", "text")] \
        if settings.fact_sheets else []
    if not tasks and not readable:
        return []
    cfg = settings.agents["extractor"]
    if settings.privacy == "schema" and not cfg.is_local:
        note = "privacy level 'schema': document text is not sent to a cloud model, so no document was read"
        run.gate_notes.append(note)
        run.event("documents_skipped", note=note)
        run.status("documents", "complete", 0.0, label="Documents not read (privacy level 'schema')")
        return []
    sheets: dict[str, list[ExtractedFact]] = {}
    for doc_id in readable:
        cached = doc_extractor.cached_sheet(_sheet_file(run, doc_id), ws.docs[doc_id])
        if cached is not None:
            sheets[doc_id] = cached
            run.event("fact_sheet", doc_id=doc_id, built=False, facts=len(cached))
    to_index = [d for d in readable if d not in sheets]
    # a task whose keys are all on its document's cached sheet asks for nothing new
    tasks = [t for t in tasks if not (t.doc_id in sheets and t.target_keys
                                      and set(t.target_keys) <= {f.key for f in sheets[t.doc_id]})]
    reading = list(dict.fromkeys([t.doc_id for t in tasks] + to_index))
    t0 = time.perf_counter()
    if reading:
        run.status("documents", "running", label=f"Reading {len(reading)} document(s) in parallel")
    with ThreadPoolExecutor(max_workers=max(1, settings.max_doc_workers)) as pool:
        task_futures = [pool.submit(doc_extractor.run, run.clients["extractor"], task, ws.store, vision=cfg.vision,
                                    shown_name=_shown_doc_name(ws, task.doc_id, settings.privacy)) for task in tasks]
        part_futures = _submit_sheet_parts(run, pool, to_index)
        task_results = [future.result() for future in task_futures]
        sheets |= _save_sheets(run, to_index, part_futures)
    targeted: list[ExtractedFact] = []
    for task, (doc_facts, notes) in zip(tasks, task_results):
        targeted += doc_facts
        if notes:
            run.gate_notes += [f"document {task.doc_id}: {n}" for n in notes]
        run.event("document", doc_id=task.doc_id, facts=[f.model_dump() for f in doc_facts], dropped=notes)
    # the plan's own keys first (its steps name them); a sheet fact that states the same thing is not repeated
    from_sheets = [f for doc_id in readable for f in _sheet_facts(plan, doc_id, sheets[doc_id], hard)]
    facts = doc_extractor.unique_keys(targeted + [f for f in from_sheets
                                                  if not any(doc_extractor.same_fact(f, t) for t in targeted)])
    seconds = time.perf_counter() - t0
    run.timed("documents", "extractor", seconds, effort=_sheet_effort(run) if to_index else None)
    shown = len(set(readable) | {t.doc_id for t in tasks})
    label = (f"Read {len(reading)} document(s): {len(facts)} facts" if reading
             else f"{len(facts)} facts from {shown} indexed document(s)")
    run.status("documents", "complete", seconds, label=label)
    return facts


def _merge_tasks(tasks: list[DocExtractionTask]) -> list[DocExtractionTask]:
    merged: dict[str, DocExtractionTask] = {}
    for t in tasks:
        if t.doc_id in merged:
            m = merged[t.doc_id]
            merged[t.doc_id] = DocExtractionTask(doc_id=t.doc_id, questions=m.questions + t.questions,
                                                 target_keys=list(dict.fromkeys(m.target_keys + t.target_keys)))
        else:
            merged[t.doc_id] = t
    return list(merged.values())


def _shown_doc_name(ws: Workspace, doc_id: str, privacy: str) -> str | None:
    """The name a model is told for a document: None (its file name) at 'full', else its alias with the suffix."""
    if privacy == "full":
        return None
    return ws.doc_alias(doc_id, privacy) + Path(ws.docs[doc_id].filename).suffix.lower()


def _facts_for_models(facts: list[ExtractedFact], ws: Workspace, plan: InvestigationPlan,
                      privacy: str) -> list[ExtractedFact]:
    if privacy == "full":
        return facts
    names: dict[str, str] = {}
    for doc_id in plan.selected_documents:
        if doc_id in ws.docs:
            names.setdefault(ws.docs[doc_id].filename, _shown_doc_name(ws, doc_id, privacy))
    return [f.model_copy(update={"source_file": names.get(f.source_file, "a document")}) for f in facts]


def _write_facts(data_dir: Path, facts: list[ExtractedFact]) -> None:
    path = data_dir / "extracted_facts.json"
    if path.exists():
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    path.write_text(json.dumps([f.model_dump() for f in facts], ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(path, stat.S_IREAD)


UNSAVED_CRITIQUE = ("The answer needs these values, which the script computed but saved only inside a text or list, "
                    "or only printed, so they cannot be checked. Save the variable each one is computed in under its "
                    "own lower_snake_case key in save_values (a number, or a date as text); never type a number in. "
                    "Keep the rest of the script as it is: ")
HARD_SOURCES = 4     # a question that needs this many sources joins several files: the code gets more thought
HARD_DRAFTS = 2       # scripts written at once for a hard question; the first that runs is kept
SPARE_WAIT_SEC = 20.0  # how long a finished answer waits for a spare draft still being written
SPARE_NOTE = ("coder: a spare code draft was still being written when the answer was given; its tokens "
              "are not counted in this record")


def _is_hard(plan: InvestigationPlan) -> bool:
    """A question needs more careful code when it asks why something happened or draws on many sources. Decided
    from the plan's structure, not from the words of the question."""
    return (plan.expected_verdict_type == "root_cause"
            or len(plan.selected_datasets) + len(plan.selected_documents) >= HARD_SOURCES)


def _text_documents(run: _Run, plan: InvestigationPlan) -> dict[str, str]:
    """The selected text documents (staged path -> full text) when together they are short enough to read in
    full. A cloud code writer gets them only where the pages already go to a cloud document reader (a cloud reader,
    not at 'schema'): a document a local reader keeps on this computer stays there."""
    ws, settings = run.workspace, run.settings
    pages_leave = settings.privacy != "schema" and not settings.agents["extractor"].is_local
    if not settings.agents["coder"].is_local and not pages_leave:
        return {}
    docs = [d for d in plan.selected_documents if d in ws.docs and ws.docs[d].kind == "text"]
    texts = {ws.staged_path(d, settings.privacy): "".join(ws.docs[d].pages) for d in docs}
    return texts if 0 < sum(len(t) for t in texts.values()) <= settings.max_text_doc_chars else {}


def _drafts(run: _Run, coder: LLMClient, ask: dict, n: int) -> Iterator[str]:
    """The scripts of one round, in the order they arrive. n > 1 are written at once: a draft whose model call
    fails is skipped while another may still arrive (the first error is raised if none does), and one still being
    written when an earlier draft has run is left to finish in the background (the run waits for it before it
    records its cost, in _finalize)."""
    if n == 1:
        yield code_analyst.generate(coder, **ask)
        return
    cancel = threading.Event()      # set once the caller stops asking: a draft still being written is not retried
    pool = ThreadPoolExecutor(max_workers=n)
    futures = [pool.submit(code_analyst.generate, coder, **ask, cancel=cancel) for _ in range(n)]
    pool.shutdown(wait=False)
    run.background.extend(futures)
    error: LLMError | None = None
    arrived = 0
    try:
        for future in as_completed(futures):
            try:
                script = future.result()
            except LLMError as exc:
                error = error or exc
                run.event("draft_failed", error=str(exc)[:300])
                continue
            arrived += 1
            yield script
    finally:
        cancel.set()
    if not arrived and error is not None:
        raise error


def _analysis(run: _Run, plan: InvestigationPlan, catalog: str, files: str, facts: list[ExtractedFact],
              data_dir: Path, previous_code: str | None, critique: str | None,
              attempt: int, *, documents: dict[str, str] | None = None,
              hard: bool = False) -> tuple[str, SandboxResult, int]:
    """Write (or fix) the script and run it; on failure feed the error back. max_code_retries caps the repairs of
    the whole run (audit loops do not reset it); effort escalates to 'high' from the run's second repair on. A hard
    question starts at 'medium' instead of 'low', and with a cloud coder each round writes two scripts at once (see
    _drafts): the first that runs is kept, so one slip in a long script does not cost a repair round."""
    settings = run.settings
    coder = run.clients["coder"]
    base_effort = settings.agents["coder"].effort
    if hard and base_effort in ("minimal", "low"):
        base_effort = "medium"
    drafts = 1
    if hard:
        drafts = max(1, settings.hard_drafts) if settings.hard_drafts is not None else \
            (1 if settings.agents["coder"].is_local else HARD_DRAFTS)
    code, error = previous_code, None
    result: SandboxResult | None = None
    run.status("analysis", "running", label="Writing and running the analysis code" if critique is None
               else "Fixing the analysis after the audit")
    t_stage = time.perf_counter()
    while True:
        effort = "high" if run.code_retries >= 2 else base_effort
        t0 = time.perf_counter()
        ask = dict(question=run.question, plan=plan, catalog=catalog, files=files, facts=facts,
                   previous_code=code if (error or critique) else None, error=error, critique=critique,
                   effort=effort, documents=documents)
        failed: tuple[str, SandboxResult] | None = None
        mark = t0       # the model time of a draft is the wait for it after the previous one ran
        # closing: once a draft has run, the spare is told to stop (no retry), see _drafts
        with closing(_drafts(run, coder, ask, drafts)) as arriving:
            for draft, script in enumerate(arriving, start=1):
                llm_seconds = time.perf_counter() - mark
                attempt += 1
                out_dir = run.run_dir / f"attempt_{attempt:02d}"
                result = sandbox.execute(script, data_dir, out_dir, timeout_sec=settings.sandbox_timeout_sec,
                                         cache_dir=run.run_dir / ".mpl")
                run.timed("analysis", "coder", llm_seconds + result.duration_sec, effort=effort)
                run.event("sandbox", attempt=attempt, draft=draft, effort=effort, success=result.success,
                          error=result.error, seconds=round(result.duration_sec, 3), stdout=result.stdout[-2000:],
                          stderr=result.stderr[-2000:])
                if not (out_dir / "analysis.py").exists():      # refused before it ran: keep the script for the trace
                    out_dir.mkdir(parents=True, exist_ok=True)
                    (out_dir / "analysis.py").write_text(script, encoding="utf-8")
                code = script
                mark = time.perf_counter()
                if result.success:
                    break
                failed = failed or (script, result)     # the first draft's failure is the one fed back
        if result.success:
            break
        if run.code_retries >= settings.max_code_retries:
            break
        run.code_retries += 1
        run.timings["analysis"].retries += 1
        critique = None
        code, result = failed
        error = code_analyst.sandbox_error(result)
        run.status("analysis", "running", label=f"Self-repair {run.code_retries} of {settings.max_code_retries}: {result.error}"[:120])
    seconds = time.perf_counter() - t_stage
    run.status("analysis", "complete" if result.success else "error", seconds)
    return code, result, attempt


# --- responses ---------------------------------------------------------------------------------------------

def _review_response(run: _Run, plan, facts, code, result, output: VerifierOutput, gate: verifier.GateResult,
                     audit_ok: bool, audit_critique: str | None) -> AnalystResponse:
    # Plain words only: the notes themselves quote the model's unverified numbers, so they stay in the audit record.
    problems = []
    if not audit_ok:
        failed = [c.name.replace("_", " ") for c in output.checks if not c.passed]
        problems.append("the audit found a problem with " + ", ".join(failed) if failed else "the audit was incomplete")
    mismatched = sum(not c.passed for c in gate.claims)
    unbacked = sum("not backed" in n for n in gate.notes)
    if mismatched:
        problems.append(f"{mismatched} number(s) in the draft did not match what the code computed")
    if unbacked:
        problems.append(f"{unbacked} number(s) or date(s) in the draft had no verified source")
    if any("badge" in n for n in gate.notes):
        problems.append("the verdict contradicted the computed result")
    summary = ("I could not verify this answer, so I am not showing it. An analyst should review the run "
               "(the fact-check and the run's trace show the details). What failed: "
               + "; ".join(problems or ["the checks did not pass"]) + ".")
    return _response(run, "needs_analyst_review", "Needs analyst review", summary, None, badge="INCONCLUSIVE",
                     plan=plan, facts=facts, code=code, result=result, claims=gate.claims)


def _response(run: _Run, status: str, title: str, summary: str, action: str | None, *, badge: str | None = None,
              plan: InvestigationPlan | None = None, facts: list[ExtractedFact] | None = None, code: str | None = None,
              result: SandboxResult | None = None, claims: list[VerifiedClaim] | None = None,
              clarification_question: str | None = None, error: str | None = None) -> dict:
    """The fields of the AnalystResponse (the audit record is added in _finalize), plus the error if any."""
    values = result.computed_values if result is not None and result.success else {}
    final = values.get("final_answer")
    return {"status": status, "verdict_title": title, "summary_markdown": summary, "recommended_action": action,
            "verdict_badge": badge, "final_answer": None if final is None or status != "answered" else str(final),
            "clarification_question": clarification_question, "claims": claims or [], "extracted_facts": facts or [],
            "computed_values": values, "generated_code": code or "",
            # a chart is evidence only for an answer that passed both gates; analysts find others in the run folder
            "chart_path": result.chart_path if result is not None and status == "answered" else None, "plan": plan,
            "run_dir": str(run.run_dir), "_error": error}


def _finalize(run: _Run, draft: dict, question_id: str | None) -> AnalystResponse:
    # a spare draft still being written: its cost belongs to this run, but the answer does not wait long for it
    pending = wait(run.background, timeout=SPARE_WAIT_SEC).not_done
    t0 = time.perf_counter()
    run.status("finalize", "running")
    settings, meter = run.settings, run.meter
    error = draft.pop("_error", None)
    claims: list[VerifiedClaim] = draft["claims"]
    plan: InvestigationPlan | None = draft["plan"]
    passed = sum(c.passed for c in claims)
    traced = sum(bool(c.source_file and c.reference) for c in claims)
    sources = list(dict.fromkeys(plan.selected_datasets + plan.selected_documents)) if plan else []
    record = AuditRecord(
        run_id=run.run_id, timestamp_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        question=run.question, question_id=question_id, backend=settings.backend,
        is_local_inference=settings.is_local_inference, privacy_level=settings.privacy, status=draft["status"],
        verdict_badge=draft["verdict_badge"], total_duration_sec=0.0, stage_timings=[],
        prompt_tokens=meter.prompt_tokens, completion_tokens=meter.completion_tokens, code_retries=run.code_retries,
        verifier_loops=run.verify_loops, claims_total=len(claims), claims_passed=passed,
        traceability_rate=traced / max(1, len(claims)), external_network_calls=meter.external_network_calls,
        sources_used=sources, est_local_cost_chf=settings.est_cost_chf, llm_calls=meter.llm_calls,
        api_cost_usd=round(meter.cost_usd, 6) if meter.cost_usd is not None else None,
        models={role: cfg.label for role, cfg in settings.agents.items()},
        fact_sheets=settings.fact_sheets,
        gate_notes=list(dict.fromkeys(run.gate_notes)),
        model_notes=list(dict.fromkeys([note for client in run.clients.values()
                                        for note in getattr(client, "downgrades", [])]
                                       + ([SPARE_NOTE] if pending else []))),
        error=error)
    response = AnalystResponse(**draft, audit=record)
    # MANDATORY TIME KPI: the whole run, question in to answer out (time.perf_counter); the export below is extra.
    run.timed("finalize", None, time.perf_counter() - t0)
    record.stage_timings = list(run.timings.values())
    record.total_duration_sec = time.perf_counter() - run.started
    if response.status == "answered":
        try:
            from .exporter import write_evidence_pack
            write_evidence_pack(response, run.question, run.run_dir)
        except Exception as exc:   # the pack is a convenience; the answer stands without it
            record.gate_notes.append(f"evidence pack not written: {exc}")
    response.audit = record
    run.trace.update(status=response.status, audit=record.model_dump(),
                     llm_calls=[{k: v for k, v in c.__dict__.items()} for c in meter.calls],
                     response=response.model_dump(exclude={"audit"}))
    (run.run_dir / "trace.json").write_text(json.dumps(run.trace, ensure_ascii=False, indent=1, default=str),
                                            encoding="utf-8")
    log = settings.resolved_audit_log()
    log.parent.mkdir(parents=True, exist_ok=True)
    with _LOG_LOCK, log.open("a", encoding="utf-8") as f:
        f.write(record.model_dump_json() + "\n")
    run.status("finalize", "complete", time.perf_counter() - t0)
    return response
