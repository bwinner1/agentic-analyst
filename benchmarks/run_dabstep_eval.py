"""Track B: score the analyst on a reference-backed subset of the public DABStep benchmark."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from urllib.request import Request, urlopen

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analyst_agents.config import AnalystSettings
from analyst_agents.documents import DocumentStore
from analyst_agents.workspace import Workspace
from timenet_import.__main__ import load_env

from benchmarks import benchmark_common as common
from benchmarks.dabstep_scorer import question_scorer

DABSTEP_DIR = common.EXTERNAL_DIR / "dabstep"
DATASET_URL = "https://huggingface.co/datasets/adyen/DABstep"
SCORE_TREE_URL = "https://huggingface.co/api/datasets/adyen/DABstep/tree/main/data/task_scores"
USER_AGENT = "agentic-analyst-benchmark/1.0"
N_SCORE_FILES = 25
CONTEXT_FILES = ("payments.csv", "fees.json", "merchant_data.json", "manual.md", "payments-readme.md",
                 "acquirer_countries.csv", "merchant_category_codes.csv")
CSV_COLUMNS = ("task_id", "difficulty", "reference_source", "agent_sec", "wall_sec", "passed", "expected", "got",
               "status", "traceable", "external_calls", "code_retries", "verifier_loops", "run_id", "error")


def _request(url: str):
    return urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30)


def download(remote: str, destination: Path) -> Path:
    if destination.is_file() and destination.stat().st_size:
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    url = f"{DATASET_URL}/resolve/main/{quote(remote, safe='/')}"
    with _request(url) as response, NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            shutil.copyfileobj(response, stream)
            length = response.headers.get("Content-Length")
            if length is not None and stream.tell() != int(length):
                raise OSError(f"incomplete DABStep download: {remote}")
            stream.close()
            temporary.replace(destination)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)
    return destination


def _score_tree() -> list[dict]:
    entries = []
    url = SCORE_TREE_URL
    while url:
        with _request(url) as response:
            entries.extend(json.load(response))
            link = re.search(r'<([^>]+)>;\s*rel="next"', response.headers.get("Link", ""))
            url = link.group(1) if link else None
    return sorted((item for item in entries if item["type"] == "file" and item["path"].endswith(".jsonl")),
                  key=lambda item: (-item["size"], item["path"]))[:N_SCORE_FILES]


def prepare_files(root: Path) -> list[Path]:
    for name in CONTEXT_FILES:
        download(f"data/context/{name}", root / "context" / name)
    for name in ("dev.jsonl", "all.jsonl"):
        download(f"data/tasks/{name}", root / "tasks" / name)
    score_dir = root / "task_scores"
    try:
        entries = _score_tree()
    except OSError as exc:
        cached = [path for path in score_dir.glob("*.jsonl") if path.stat().st_size]
        if len(cached) < N_SCORE_FILES:
            raise
        print(f"Live DABStep score listing unavailable ({exc}). Using the {N_SCORE_FILES} largest cached score files.",
              flush=True)
        return sorted(cached, key=lambda path: (-path.stat().st_size, path.name))[:N_SCORE_FILES]
    return [download(item["path"], score_dir / Path(item["path"]).name) for item in entries]


def read_jsonl(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


@dataclass(frozen=True)
class VerifiedAnswer:
    answer: str
    submissions: int


def verified_answers(rows: Iterable[dict]) -> dict[str, list[VerifiedAnswer]]:
    """Return each eligible answer ranked by distinct submissions, then by answer text."""
    votes: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for row in rows:
        answer = row.get("agent_answer")
        if row.get("score") is True and row.get("submission_id") and isinstance(answer, str):
            votes[str(row["task_id"])][answer.strip()].add(str(row["submission_id"]))
    verified = {}
    for task_id, answers in votes.items():
        ranked = [VerifiedAnswer(answer, len(submissions)) for answer, submissions in answers.items()
                  if len(submissions) >= 2]
        if ranked:
            verified[task_id] = sorted(ranked, key=lambda answer: (-answer.submissions, answer.answer))
    return verified


@dataclass(frozen=True)
class Task:
    task_id: str
    question: str
    guidelines: str
    difficulty: str
    reference: str
    reference_source: str

    @property
    def prompt(self) -> str:
        return f"{self.question}\n\nAnswer format: {self.guidelines}"


def select_tasks(dev: list[dict], all_tasks: Iterable[dict], verified: dict[str, list[VerifiedAnswer]],
                 limit: int | None = 15, only: set[str] | None = None) -> list[Task]:
    dev_ids = {str(task["task_id"]) for task in dev}
    selected = []
    eligible = sorted((task for task in all_tasks if task["level"] == "easy"
                       and str(task["task_id"]) in verified and str(task["task_id"]) not in dev_ids),
                      key=lambda task: int(task["task_id"]))
    for task in [*dev, *eligible]:
        task_id = str(task["task_id"])
        if only is not None and task_id not in only:
            continue
        if task_id in dev_ids:
            reference, source = task["answer"], "dev_gold"
        else:
            candidate = verified[task_id][0]
            reference, source = candidate.answer, f"leaderboard_verified ({candidate.submissions} submissions)"
        selected.append(Task(task_id, task["question"], task["guidelines"], task["level"], reference, source))
    return selected[:limit]


def dev_agreement(dev: list[dict], verified: dict[str, list[VerifiedAnswer]]) -> tuple[int, int, list[str]]:
    compared = agreed = 0
    disagreements = set()
    for task in dev:
        task_id = str(task["task_id"])
        for candidate in verified.get(task_id, []):
            compared += 1
            if question_scorer(candidate.answer, task["answer"]):
                agreed += 1
            else:
                disagreements.add(task_id)
    return agreed, compared, sorted(disagreements, key=int)


def dabstep_workspace(root: Path) -> Workspace:
    registry = root / "registry"
    registry.mkdir(parents=True, exist_ok=True)
    store = DocumentStore(root / "store")
    doc_ids = [store.add_file(root / "context" / name, department="DABStep").doc_id for name in CONTEXT_FILES]
    return Workspace([], doc_ids, registry=registry, store=store)


def _accuracy(rows: list[dict]) -> str:
    passed = sum(row["passed"] for row in rows)
    return f"{passed}/{len(rows)} ({common.percentage(passed, len(rows))})"


def _summary(rows: list[dict], settings: AnalystSettings, started: str, selected: int, score_files: int,
             sanity: str) -> str:
    sources = Counter(row["reference_source"].split()[0] for row in rows)
    median, p90 = common.timing_stats(row["agent_sec"] for row in rows if row["agent_sec"] is not None)
    unknown_calls = sum(row["external_calls"] is None for row in rows)
    external = str(sum(row["external_calls"] or 0 for row in rows)) if unknown_calls < len(rows) else "n/a"
    if unknown_calls:
        external += f" ({unknown_calls} missing audit records)"
    lines = ["## Public Benchmark Validation (DABStep)", "",
             "DABStep is a benchmark from Adyen and Hugging Face that uses a payments CSV, JSON fee rules, "
             f"a manual and supporting files. [DABStep dataset]({DATASET_URL})", "",
             "This small sample uses the official scorer. It is an independent evaluation of selected tasks.", "",
             f"Run date (UTC) — {started}", "", common.settings_lines(settings), "",
             f"Completed {len(rows)}/{selected} selected tasks. References used — {sources['dev_gold']} published dev "
             f"gold and {sources['leaderboard_verified']} leaderboard-verified. For each non-dev task, we used the "
             "most frequent exact answer marked correct in at least two distinct submissions from the "
             f"{score_files} largest available score files.", "", sanity, "",
             f"- Accuracy overall — {_accuracy(rows)}.",
             f"- Accuracy easy — {_accuracy([row for row in rows if row['difficulty'] == 'easy'])}.",
             f"- Accuracy hard — {_accuracy([row for row in rows if row['difficulty'] == 'hard'])}.",
             f"- Agent time — median {common.display(median, ' s')}, p90 {common.display(p90, ' s')}.",
             f"- Traceability — {common.percentage(sum(row['traceable'] for row in rows), len(rows))} of evaluated tasks.",
             f"- External model calls — {external}.", "",
             "| Task | Difficulty | Reference | Status | Agent s | Passed | Traceable | External calls |",
             "| --- | --- | --- | --- | ---: | --- | --- | ---: |"]
    for row in rows:
        calls = row["external_calls"] if row["external_calls"] is not None else "n/a"
        lines.append(f"| {row['task_id']} | {row['difficulty']} | {row['reference_source']} | {row['status']} | "
                     f"{common.display(row['agent_sec'])} | {row['passed']} | {row['traceable']} | {calls} |")
    return "\n".join(lines)


def _finished_rows(out: Path) -> list[dict]:
    """Rows of an earlier run that finished (any status but "error"), with the CSV text turned back into values."""
    path = out / "dabstep_results.csv"
    if not path.is_file():
        return []
    rows = []
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("status") in (None, "", "error"):
                continue
            for key in ("agent_sec", "wall_sec"):
                row[key] = float(row[key]) if row.get(key) else None
            for key in ("external_calls", "code_retries", "verifier_loops"):
                row[key] = int(row[key]) if row.get(key) else None
            for key in ("passed", "traceable"):
                row[key] = row.get(key) == "True"
            row["error"] = row.get("error") or None
            rows.append(row)
    return rows


def _finished_answers(out: Path, task_ids: set[str]) -> dict[str, str]:
    path = out / "dabstep_submission.jsonl"
    if not path.is_file():
        return {}
    return {str(item["task_id"]): item["agent_answer"] for item in read_jsonl(path) if str(item["task_id"]) in task_ids}


def main(argv: list[str] | None = None) -> int:
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    common.add_common_args(parser, limit=15)
    parser.add_argument("--resume", action="store_true",
                        help="keep the tasks already finished in dabstep_results.csv and run only the others")
    parser.add_argument("--batch", type=int, default=None,
                        help="run at most this many new tasks in this invocation (use with --resume)")
    args = parser.parse_args(argv)
    settings = common.settings_from_args(args)
    try:
        score_files = prepare_files(DABSTEP_DIR)
    except OSError as exc:
        parser.exit(1, f"Could not prepare DABStep files: {exc}\n")
    dev = list(read_jsonl(DABSTEP_DIR / "tasks" / "dev.jsonl"))
    all_tasks = list(read_jsonl(DABSTEP_DIR / "tasks" / "all.jsonl"))
    verified = verified_answers(row for path in score_files for row in read_jsonl(path))
    agreed, compared, disagreements = dev_agreement(dev, verified)
    sanity = f"Dev sanity check — {agreed}/{compared} distinct leaderboard-verified dev answers agree with dev gold."
    if disagreements:
        sanity += f" Disagreements on tasks {', '.join(disagreements)}. Dev tasks use their published gold."
    print(sanity, flush=True)
    tasks = select_tasks(dev, all_tasks, verified, args.limit, common.only_ids(args.only))
    if not tasks:
        parser.error("no reference-backed DABStep tasks selected")
    workspace = dabstep_workspace(DABSTEP_DIR)
    settings.registry = workspace.registry
    gold_count = sum(task.reference_source == "dev_gold" for task in tasks)
    print(f"DABStep references | {len(dev)} published dev gold | {len(verified)} tasks with leaderboard-verified "
          f"answers across {len(score_files)} score files | selected {gold_count} dev gold and "
          f"{len(tasks) - gold_count} leaderboard-verified", flush=True)
    if args.dry_run:
        print(f"Track B dry run | {len(workspace.dataset_ids)} datasets, {len(workspace.doc_ids)} documents | "
              f"{len(tasks)} tasks")
        for task in tasks:
            print(f"{task.task_id} [{task.difficulty}, {task.reference_source}] {task.prompt}")
        return 0

    folder = common.result_folder(args.out, "track_b")
    started = common.utc_now()
    selected_ids = {task.task_id for task in tasks}
    kept = [row for row in _finished_rows(args.out) if row["task_id"] in selected_ids] if args.resume else []
    meta_path = args.out / "dabstep_run.json"
    meta = {"settings": common.settings_lines(settings), "started": started}
    if kept:
        try:
            earlier = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            earlier = None
        if not earlier or earlier.get("settings") != meta["settings"]:
            print("Cannot --resume: the finished rows were run with other or unknown settings "
                  f"({meta_path.name}); start a fresh run instead.", file=sys.stderr)
            return 2
        meta["started"] = earlier["started"]
    common.atomic_write(meta_path, json.dumps(meta, indent=1) + "\n")
    started = meta["started"] if not kept else f"{meta['started']} to {common.utc_now()}"
    done = {row["task_id"] for row in kept}
    todo = [task for task in tasks if task.task_id not in done]
    if args.batch is not None:
        todo = todo[:max(0, args.batch)]
    answers = _finished_answers(args.out, done)
    rows = list(kept)
    with ((args.out / "dabstep_results.csv").open("w", encoding="utf-8", newline="") as stream,
          (args.out / "dabstep_submission.jsonl").open("w", encoding="utf-8", newline="\n") as submission):
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in kept:              # tasks finished by an earlier invocation (--resume)
            writer.writerow(row)
            submission.write(json.dumps({"task_id": row["task_id"], "agent_answer": answers.get(row["task_id"],
                                                                                              row["got"])},
                                        ensure_ascii=False) + "\n")
        stream.flush()
        submission.flush()
        for task in todo:
            timed = common.ask(task.prompt, workspace, settings, task.task_id)
            response = timed.response
            audit = response.audit if response else None
            answer = (response.final_answer or "") if response else ""
            passed = response is not None and question_scorer(answer, task.reference)
            row = {"task_id": task.task_id, "difficulty": task.difficulty, "reference_source": task.reference_source,
                   "agent_sec": audit.total_duration_sec if audit else None, "wall_sec": timed.wall_sec,
                   "passed": passed, "expected": task.reference, "got": answer,
                   "status": response.status if response else "error",
                   "traceable": response is not None and common.traceable(response, decline_expected=passed),
                   "external_calls": audit.external_network_calls if audit else None,
                   "code_retries": audit.code_retries if audit else None, "verifier_loops": audit.verifier_loops if audit else None,
                   "run_id": audit.run_id if audit else None, "error": timed.error}
            common.save_response(folder / f"{task.task_id}.json", timed, settings)
            writer.writerow(row)
            stream.flush()
            submission.write(json.dumps({"task_id": task.task_id, "agent_answer": answer}, ensure_ascii=False) + "\n")
            submission.flush()
            rows.append(row)
            common.write_summary_section(args.out / common.SUMMARY_NAME, "TRACK-B",
                                         _summary(rows, settings, started, len(tasks), len(score_files), sanity))
            common.progress(task.task_id, row["status"], row["agent_sec"], timed.wall_sec, f"passed {passed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
