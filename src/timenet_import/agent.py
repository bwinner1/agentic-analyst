"""The import loop: profile the file, ask the model for an Import plan, Dry run it, and send back what fails.

    profile ─► model writes a plan ─► Dry run ─┬─ errors ─────────► back to the model (at most max_fix_rounds)
                                               ├─ warnings (once) ─► back to the model for review
                                               ├─ clarifications ──► person importing ─► back to the model
                                               └─ passes ─────────► ready to convert, after approval

Everything sent to the model is rendered at the run's privacy level, the Dry run feedback included. A
later round that makes the plan fail again never replaces a plan that passed. `ImportRun.log()` holds
exactly what was sent and received, for privacy audits and the evaluation.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .backends.base import Backend, BackendError, add_usage
from .dry_run import DryRunReport, dry_run
from .privacy import Privacy
from .profile import FileProfile, profile_file
from .prompt import PROMPT_VERSION, answers_message, dry_run_message, first_message, system_prompt
from .schema import Clarification, ImportPlan

MAX_MODEL_CALLS = 8


@dataclass
class Round:
    number: int
    kind: str                          # propose | fix_errors | review_warnings | answers
    plan: ImportPlan | None
    error: str | None                  # why no valid plan came back, if none did
    format_attempts: int
    seconds: float
    usage: dict
    reasoning: str | None = None
    dry_run: str | None = None         # the full Dry run summary (stays local)
    n_errors: int = 0
    n_warnings: int = 0


@dataclass
class ImportRun:
    file: Path
    intent: str | None
    privacy: Privacy
    backend: dict
    profile_text: str = ""
    status: str = "running"            # ready | nothing_to_import | failed
    error: str | None = None
    plan: ImportPlan | None = None
    report: DryRunReport | None = None
    rounds: list[Round] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)
    seconds: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def usage(self) -> dict:
        total: dict = {}
        for r in self.rounds:
            total = add_usage(total, r.usage)
        return total

    def log(self) -> dict:
        """Everything about the run as JSON: what was sent, what came back, and what the Dry run said."""
        return {
            "file": self.file.name, "intent": self.intent, "privacy": self.privacy, "backend": self.backend,
            "prompt_version": PROMPT_VERSION, "status": self.status, "error": self.error, "notes": self.notes,
            "seconds": round(self.seconds, 1), "usage": self.usage,
            "plan": None if self.plan is None else json.loads(self.plan.model_dump_json()),
            "rounds": [{"number": r.number, "kind": r.kind, "valid_plan": r.plan is not None, "error": r.error,
                        "format_attempts": r.format_attempts, "seconds": round(r.seconds, 1), "usage": r.usage,
                        "n_errors": r.n_errors, "n_warnings": r.n_warnings, "dry_run": r.dry_run,
                        "reasoning": r.reasoning,
                        "plan": None if r.plan is None else json.loads(r.plan.model_dump_json())} for r in self.rounds],
            "sent": {"system": system_prompt(), "messages": _jsonable(self.messages)},
        }

    def save_log(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.log(), ensure_ascii=False, indent=1), encoding="utf-8")
        return path


def _jsonable(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


Answer = Callable[[list[Clarification]], dict[str, str]]


def run_import(path: str | Path, backend: Backend, *, intent: str | None = None, privacy: Privacy = "full",
               max_fix_rounds: int = 3, review_warnings: bool = True, answer: Answer | None = None,
               on_round: Callable[[Round], None] | None = None, profile: FileProfile | None = None) -> ImportRun:
    """Run the loop for one file. `answer` gets the plan's clarifications and returns the ones the person
    importing changed ({question: option}); without it the plan's assumed options stand. `profile` is the
    file's Profile if it was already built (the website shows it before the run)."""
    started = time.monotonic()
    path = Path(path)
    run = ImportRun(file=path, intent=intent, privacy=privacy, backend=backend.describe())
    run.profile_text = (profile or profile_file(path)).render(privacy)
    system = system_prompt()
    run.messages = [{"role": "user", "content": first_message(run.profile_text, intent)}]
    kind, fixes, reviewed, answered = "propose", 0, False, False
    passed: tuple[ImportPlan, DryRunReport] | None = None

    while True:
        if len(run.rounds) >= MAX_MODEL_CALLS:
            run.status, run.error = "failed", f"stopped after {MAX_MODEL_CALLS} rounds"
            break
        try:
            reply = backend.propose(system, run.messages)
        except BackendError as exc:
            run.status, run.error = "failed", str(exc)
            break
        run.messages += reply.messages
        run.backend = backend.describe()          # the mode may have stepped down on the first call
        rnd = Round(len(run.rounds) + 1, kind, reply.plan, reply.error, reply.format_attempts, reply.seconds,
                    reply.usage, reply.reasoning)
        run.rounds.append(rnd)
        if reply.plan is None:
            run.status, run.error = "failed", f"no valid plan after {reply.format_attempts} attempts: {reply.error}"
            _notify(on_round, rnd)
            break

        report = dry_run(reply.plan, path)
        run.plan, run.report = reply.plan, report
        rnd.dry_run, rnd.n_errors, rnd.n_warnings = report.summary(), len(report.errors), len(report.warnings)
        _notify(on_round, rnd)
        if reply.plan.outcome != "import":
            run.status = "nothing_to_import"
            break
        if report.errors:
            if fixes >= max_fix_rounds:
                run.status, run.error = "failed", f"the Dry run still fails after {max_fix_rounds} correction(s)"
                break
            fixes, kind = fixes + 1, "fix_errors"
            run.messages += backend.follow_up(reply.messages, dry_run_message(report.summary(privacy=privacy), len(report.errors)))
            continue
        passed = (reply.plan, report)
        if report.warnings and review_warnings and not reviewed:
            reviewed, kind = True, "review_warnings"
            run.messages += backend.follow_up(reply.messages, dry_run_message(report.summary(privacy=privacy), 0))
            continue
        if reply.plan.clarifications and answer is not None and not answered:
            answered = True
            changed = answer(reply.plan.clarifications)
            if changed:
                kind = "answers"
                run.messages += backend.follow_up(reply.messages, answers_message(changed))
                continue
        run.status = "ready"
        break

    if run.status == "failed" and passed is not None:
        run.notes.append(f"a later round failed ({run.error}); the last plan that passed the Dry run is kept")
        run.plan, run.report = passed
        run.status, run.error = "ready", None
    run.seconds = time.monotonic() - started
    return run


def _notify(on_round: Callable[[Round], None] | None, rnd: Round) -> None:
    if on_round is not None:
        on_round(rnd)
