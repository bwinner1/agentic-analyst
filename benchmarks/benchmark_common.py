"""CLI, reporting and run measurements shared by the analyst benchmarks."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from analyst_agents import orchestrator
from analyst_agents.config import ROLES, AnalystSettings
from analyst_agents.schemas import AnalystResponse
from analyst_agents.workspace import Workspace

BENCHMARK_DIR = Path(__file__).resolve().parent
EXTERNAL_DIR = BENCHMARK_DIR / "external"
RESULTS_DIR = BENCHMARK_DIR / "results"
SUMMARY_NAME = "kpi_summary.md"
SUMMARY_HEADER = "# KPI Summary — Agentic Analyst\n\nSensor Hero Case and public benchmark results.\n"


def _role_setting(value: str) -> tuple[str, str]:
    role, _, setting = value.partition("=")
    if role not in ROLES or not setting.strip():
        raise argparse.ArgumentTypeError(f"expected ROLE=VALUE, with ROLE one of {', '.join(ROLES)}")
    return role, setting.strip()


def _effort(value: str) -> tuple[str, str]:
    role, level = _role_setting(value)
    if level not in {"low", "medium", "high"}:
        raise argparse.ArgumentTypeError("effort must be low, medium or high")
    return role, level


def _positive_limit(value: str) -> int:
    limit = int(value)
    if limit < 1:
        raise argparse.ArgumentTypeError("limit must be positive")
    return limit


def add_common_args(parser: argparse.ArgumentParser, *, limit: int | None = None) -> None:
    parser.add_argument("--backend", choices=("openrouter", "local"))
    parser.add_argument("--model")
    parser.add_argument("--base-url")
    parser.add_argument("--privacy", choices=("full", "masked", "schema"), default="full")
    parser.add_argument("--limit", type=_positive_limit, default=limit)
    parser.add_argument("--only", help="comma-separated question IDs")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    parser.add_argument("--dry-run", action="store_true", help="build the workspace and list questions")
    parser.add_argument("--effort", action="append", type=_effort, default=[], metavar="ROLE=LEVEL")
    parser.add_argument("--agent-model", action="append", type=_role_setting, default=[], metavar="ROLE=MODEL")


def settings_from_args(args: argparse.Namespace) -> AnalystSettings:
    return AnalystSettings.from_env(backend=args.backend, model=args.model, base_url=args.base_url,
                                    privacy=args.privacy, efforts=dict(args.effort), models=dict(args.agent_model))


def only_ids(value: str | None) -> set[str] | None:
    return None if value is None else {part.strip() for part in value.split(",") if part.strip()}


def result_folder(out: Path, track: str) -> Path:
    folder = out / track
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def settings_lines(settings: AnalystSettings) -> str:
    agents = ", ".join(f"{role} `{cfg.label}`" for role, cfg in settings.agents.items())
    sheets = "on (each document read once for all its facts, cached)" if settings.fact_sheets else "off"
    return (f"Backend and model@effort by agent — {agents}\n\nPrivacy level — `{settings.privacy}`\n\n"
            f"Document fact sheets — {sheets}")


def atomic_write(path: Path, content: str) -> None:
    """Publish a complete report or response with a same-directory replace."""
    stream = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", newline="\n", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def _summary_lock(path: Path) -> Iterator[None]:
    """Serialize updates when multiple tracks finish questions at the same time."""
    with path.with_name(f".{path.name}.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        yield  # closing the file also releases the lock on both platforms


def write_summary_section(path: Path, section: str, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _summary_lock(path):
        if path.exists():
            with path.open(encoding="utf-8", newline="") as stream:
                summary = stream.read()
        else:
            summary = SUMMARY_HEADER + "\n<!-- TRACK-A:START -->\n<!-- TRACK-A:END -->\n\n"
            summary += "<!-- TRACK-B:START -->\n<!-- TRACK-B:END -->\n"
        start, end = f"<!-- {section}:START -->", f"<!-- {section}:END -->"
        lines = summary.splitlines(keepends=True)
        starts = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == start]
        ends = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == end]
        if not starts and not ends:
            separator = "\n" if summary.endswith("\n") else "\n\n"
            summary += f"{separator}{start}\n{content.strip()}\n{end}\n"
        elif len(starts) == len(ends) == 1 and starts[0] < ends[0]:
            summary = "".join(lines[:starts[0] + 1]) + content.strip() + "\n" + "".join(lines[ends[0]:])
        else:
            raise ValueError(f"invalid {section} markers in {path}")
        atomic_write(path, summary)


def timing_stats(values: Iterable[float]) -> tuple[float | None, float | None]:
    """Median and linearly interpolated p90 (with no extrapolation)."""
    ordered = sorted(values)
    if not ordered:
        return None, None
    index = 0.9 * (len(ordered) - 1)
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    p90 = ordered[lower] + (index - lower) * (ordered[upper] - ordered[lower])
    return statistics.median(ordered), p90


def display(value: float | None, suffix: str = "", *, decimals: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{decimals}f}{suffix}"


def percentage(numerator: int, denominator: int) -> str:
    return display(100 * numerator / denominator if denominator else None, "%", decimals=1)


def markdown_cell(value: object) -> str:
    return " ".join(str(value).split()).replace("|", r"\|")


def traceable(response: AnalystResponse, *, decline_expected: bool = True) -> bool:
    """Every shown number traced to its source; a decline counts only where declining was the right answer."""
    audit = response.audit
    return (response.status == "out_of_coverage" and decline_expected) or (
        response.status == "answered" and audit.traceability_rate == 1.0 and audit.claims_total > 0
    )


@dataclass(frozen=True)
class TimedResponse:
    response: AnalystResponse | None
    wall_sec: float
    error: str | None


def ask(question: str, workspace: Workspace, settings: AnalystSettings, question_id: str) -> TimedResponse:
    started = time.perf_counter()
    try:
        response = orchestrator.run_question(question, workspace, settings=settings, question_id=question_id,
                                             allow_clarification=False)
    except Exception as exc:
        return TimedResponse(None, time.perf_counter() - started, f"{type(exc).__name__}: {exc}")
    return TimedResponse(response, time.perf_counter() - started, response.audit.error)


def save_response(path: Path, timed: TimedResponse, settings: AnalystSettings) -> None:
    if timed.response is not None:
        content = timed.response.model_dump_json(indent=2)
    else:
        content = json.dumps({"status": "error", "error": timed.error, "wall_sec": timed.wall_sec,
                              "privacy_level": settings.privacy,
                              "models": {role: cfg.label for role, cfg in settings.agents.items()}}, indent=2)
    atomic_write(path, content + "\n")


def progress(question_id: str, status: str, agent_sec: float | None, wall_sec: float, score: str) -> None:
    print(f"{question_id} {status} | agent {display(agent_sec, ' s')} | wall {wall_sec:.2f} s | {score}", flush=True)
