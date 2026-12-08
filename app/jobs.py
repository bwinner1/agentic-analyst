"""Imports that run in the background, so the page stays usable while a model writes a plan.

A dropped file becomes a Job. A thread runs the import loop (timenet_import.agent.run_import) and, when the
plan passes the check on the whole file, saves the dataset at once; the page only reads the Jobs. A Job
that is done is replaced in the list by its dataset. Jobs live in this module, not in the browser session,
so reloading the page does not lose them.
"""

from __future__ import annotations

import dataclasses
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from timenet_import import backends
from timenet_import.agent import ImportRun, Round, run_import
from timenet_import.catalog import free_dataset_id, save_import_record
from timenet_import.convert import to_dataset, write_dataset
from timenet_import.schema import ImportPlan


@dataclass
class Job:
    id: str
    file: Path
    cfg: dict                          # backend, model, base_url, privacy (see common.model_settings)
    intent: str | None = None
    answers: str | None = None         # the person's answers to the model's questions, for a re-import
    replace_id: str | None = None      # a re-import writes over this dataset
    status: str = "processing"         # processing | done | failed
    step: str = "Starting"
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None
    rounds: list[Round] = field(default_factory=list)
    run: ImportRun | None = None
    dataset_id: str | None = None
    error: str | None = None

    @property
    def seconds(self) -> float:
        return (self.finished or time.monotonic()) - self.started

    @property
    def name(self) -> str:
        return self.file.name


class Board:
    """The Jobs of one registry."""

    def __init__(self, registry: Path, logs: Path):
        self.registry, self.logs = registry, logs
        self.jobs: dict[str, Job] = {}
        self._save_lock = threading.Lock()      # two imports must not pick the same free dataset id

    def start(self, file: Path, cfg: dict, intent: str | None = None, answers: str | None = None,
              replace_id: str | None = None) -> Job:
        job = Job(uuid.uuid4().hex[:8], Path(file), dict(cfg), (intent or "").strip() or None, answers, replace_id)
        self.jobs[job.id] = job
        threading.Thread(target=self._work, args=(job,), daemon=True, name=f"import-{job.id}").start()
        return job

    def unfinished(self) -> list[Job]:
        """Jobs still running or failed, newest first; a Job that is done shows up as its dataset."""
        return sorted((j for j in self.jobs.values() if j.status != "done"), key=lambda j: -j.started)

    def busy(self) -> bool:
        return any(j.status == "processing" for j in self.jobs.values())

    def forget(self, job_id: str) -> None:
        self.jobs.pop(job_id, None)

    def wait(self, timeout: float = 30) -> None:
        """Until no Job is running (for tests)."""
        end = time.monotonic() + timeout
        while self.busy() and time.monotonic() < end:
            time.sleep(0.05)

    def _work(self, job: Job) -> None:
        try:
            cfg = job.cfg
            backend = backends.make_backend(cfg["backend"], model=cfg.get("model"), base_url=cfg.get("base_url"))
            job.step = "The model is writing an import plan"

            def on_round(rnd: Round) -> None:
                job.rounds.append(rnd)
                job.step = "The model is revising the plan"

            intent = " ".join(t for t in (job.intent, job.answers) if t) or None
            run = run_import(job.file, backend, intent=intent, privacy=cfg["privacy"], on_round=on_round)
            job.run = run
            self.logs.mkdir(parents=True, exist_ok=True)
            run.save_log(self.logs / f"{datetime.now():%Y%m%d-%H%M%S}_{job.file.stem}.json")
            if run.status == "nothing_to_import" and run.plan is not None:
                job.error = f"Not imported: {run.plan.outcome.replace('_', ' ')}. {run.plan.outcome_reason}"
            elif run.status != "ready":
                job.error = f"No usable import plan. {run.error or ''}".strip()
            if job.error:
                job.status = "failed"
                return
            job.step = "Writing the dataset"
            with self._save_lock:
                job.dataset_id = self._save(run, job.replace_id)
            job.status = "done"
        except backends.BackendError as exc:
            job.error, job.status = str(exc), "failed"
        except Exception as exc:          # shown on the page, not lost in the thread
            job.error, job.status = f"{type(exc).__name__}: {exc}", "failed"
        finally:
            job.finished = time.monotonic()

    def _save(self, run: ImportRun, replace_id: str | None) -> str:
        """Write the dataset under the model's id, or the next free one (or over `replace_id`)."""
        plan = run.plan
        assert plan is not None and run.report is not None
        dataset_id = replace_id or free_dataset_id(plan.dataset.dataset_id, self.registry)
        if dataset_id != plan.dataset.dataset_id:
            plan = ImportPlan.model_validate({**plan.model_dump(),
                                              "dataset": {**plan.dataset.model_dump(), "dataset_id": dataset_id}})
            run.plan = plan
        dataset = to_dataset(dataclasses.replace(run.report, plan=plan))
        version = write_dataset(dataset, self.registry, replace=replace_id is not None)
        save_import_record(run, version, self.registry)
        return dataset_id


_boards: dict[str, Board] = {}
_boards_lock = threading.Lock()


def board(registry: Path, logs: Path) -> Board:
    """The one Board of this registry, shared by every browser tab."""
    with _boards_lock:
        key = str(Path(registry).resolve())
        if key not in _boards:
            _boards[key] = Board(Path(registry), Path(logs))
        return _boards[key]
