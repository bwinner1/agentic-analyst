"""The discussion benchmark: questions about imported datasets whose answers code computes.

    python evaluation/discuss/benchmark.py build                 # datasets + questions.jsonl
    python evaluation/discuss/benchmark.py run --system llm      # a plain LLM (OpenRouter Nemotron by default)
    python evaluation/discuss/benchmark.py run --system agent    # the website's discussion agents
    python evaluation/discuss/benchmark.py score                 # results.md, results.json

`build` needs the import test files (python evaluation/import/fetch.py). `run` writes one line per question
to runs/<system>_<model>/answers.jsonl and skips questions already answered, so it can be stopped and
started again. A question the system could not be asked (network, rate limit) is not written and is tried
again next time. See README.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from discuss_bench.answers import score  # noqa: E402
from discuss_bench.build import build  # noqa: E402
from discuss_bench.questions import Question, make_questions  # noqa: E402
from discuss_bench.specs import DATASETS, BY_KEY  # noqa: E402
from discuss_bench.systems import SYSTEMS  # noqa: E402
from timenet_import.catalog import load  # noqa: E402

REGISTRY, RUNS, QUESTIONS = HERE / "data" / "registry", HERE / "runs", HERE / "questions.jsonl"
MAX_ERRORS_IN_A_ROW = 3


def read_questions(path: Path = QUESTIONS) -> list[Question]:
    return [Question.from_json(json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line]


def write_questions(registry: Path = REGISTRY, path: Path = QUESTIONS, per_template: int = 2) -> list[Question]:
    questions = [q for spec in DATASETS for q in make_questions(spec, load(spec.dataset_id, registry), per_template)]
    path.write_text("".join(json.dumps(q.to_json(), ensure_ascii=False) + "\n" for q in questions), encoding="utf-8")
    return questions


def run_label(describe: dict) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", "_".join(str(v) for k, v in describe.items() if k in ("system", "model")))


def run(system, questions: list[Question], registry: Path, out: Path, workers: int = 1, log=print) -> dict:
    """Ask every question not yet answered in `out`; return counts."""
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["id"] for line in out.read_text(encoding="utf-8").splitlines() if line} if out.exists() else set()
    todo = [q for q in questions if q.id not in done]
    cache, lock, counts = {}, threading.Lock(), {"answered": 0, "errors": 0, "skipped": len(questions) - len(todo)}
    errors_in_a_row = 0

    def data_of(q: Question):
        with lock:
            if q.dataset_id not in cache:
                cache[q.dataset_id] = load(q.dataset_id, registry)
            return cache[q.dataset_id]

    def ask(q: Question):
        return q, system.answer(q, data_of(q))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(ask, q) for q in todo]
        for future in as_completed(futures):
            q, reply = future.result()
            if reply.error:
                counts["errors"] += 1
                errors_in_a_row += 1
                log(f"{q.id}: not asked ({reply.error})")
                if errors_in_a_row >= MAX_ERRORS_IN_A_ROW:
                    log(f"stopping after {errors_in_a_row} errors in a row; run again to continue")
                    for f in futures:
                        f.cancel()
                    break
                continue
            errors_in_a_row = 0
            result = score(q, reply.text)
            row = {"id": q.id, "reply": reply.text, "seconds": round(reply.seconds, 1), "usage": reply.usage,
                   "prompt_chars": reply.prompt_chars, "at": datetime.now().isoformat(timespec="seconds"),
                   "system": system.describe()}
            with lock, out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            counts["answered"] += 1
            log(f"{q.id}: {'right' if result.correct else 'wrong'} ({result.parsed} vs {q.answer}), {reply.seconds:.0f} s")
    return counts


def cut_off(row: dict) -> bool:
    """The reply stopped at the token budget: the system ran out of room before it could answer."""
    usage, budget = row.get("usage") or {}, (row.get("system") or {}).get("max_tokens", 16000)
    return usage.get("finish_reason") == "length" or usage.get("output_tokens", 0) >= budget


def score_runs(questions: list[Question], runs: Path = RUNS) -> dict:
    """Score every run folder against the questions; per system: totals, per level, dataset and template."""
    by_id = {q.id: q for q in questions}
    results = {}
    for answers in sorted(runs.glob("*/answers.jsonl")):
        rows = [json.loads(line) for line in answers.read_text(encoding="utf-8").splitlines() if line]
        latest = {r["id"]: r for r in rows if r["id"] in by_id}           # the last answer to each question
        detail, groups = [], defaultdict(lambda: [0, 0])
        for qid, row in latest.items():
            q = by_id[qid]
            s = score(q, row["reply"])
            detail.append({"id": qid, "correct": s.correct, "parsed": s.parsed, "truth": q.answer,
                           "format_ok": s.format_ok, "cut_off": not s.format_ok and cut_off(row),
                           "seconds": row.get("seconds")})
            for key in ("all", f"version:{q.version}", f"level:{q.level}", f"dataset:{q.dataset}",
                        f"template:{q.template}"):
                groups[key][0] += s.correct
                groups[key][1] += 1
        if not detail:
            continue
        results[answers.parent.name] = {
            "system": rows[-1].get("system", {}), "answered": len(detail), "of": len(questions),
            "format_failures": sum(not d["format_ok"] for d in detail),
            "cut_off": sum(d["cut_off"] for d in detail),
            "groups": {k: {"correct": c, "total": t} for k, (c, t) in sorted(groups.items())}, "questions": detail}
    return results


def results_markdown(results: dict, questions: list[Question]) -> str:
    def pct(g):
        return f"{g['correct']}/{g['total']} ({g['correct'] / g['total']:.0%})" if g and g["total"] else "-"

    names = list(results)
    lines = ["# Discussion benchmark: results", "",
             f"{len(questions)} questions over {len({q.dataset for q in questions})} datasets "
             "(evaluation/discuss/questions.jsonl). A run answers each question once.", "",
             "No answer: the reply has no readable `ANSWER:` line; in brackets, how many of those stopped at the "
             "token budget before answering.", "",
             "Version 1 asks for one value, extreme or total; version 2 (harder) needs several steps over many values, "
             "and adds four hourly datasets.", "",
             "| Run | Answered | Right | No answer | Version 1 | Version 2 | Easy | Medium | Hard |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name in names:
        r, g = results[name], results[name]["groups"]
        missing = f"{r['format_failures']}" + (f" ({r['cut_off']} cut off)" if r.get("cut_off") else "")
        lines.append(f"| {name} | {r['answered']}/{r['of']} | {pct(g.get('all'))} | {missing} | "
                     f"{pct(g.get('version:1'))} | {pct(g.get('version:2'))} | "
                     f"{pct(g.get('level:easy'))} | {pct(g.get('level:medium'))} | {pct(g.get('level:hard'))} |")
    for kind, title in (("dataset", "Per dataset"), ("template", "Per kind of question")):
        keys = sorted({k for r in results.values() for k in r["groups"] if k.startswith(kind + ":")})
        lines += ["", f"## {title}", "", "| | " + " | ".join(names) + " |", "| --- |" + " --- |" * len(names)]
        for key in keys:
            lines.append(f"| {key.split(':', 1)[1]} | " + " | ".join(pct(results[n]["groups"].get(key)) for n in names) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="write the datasets and questions.jsonl")
    b.add_argument("--per-template", type=int, default=2)
    r = sub.add_parser("run", help="ask a system every question")
    r.add_argument("--system", choices=list(SYSTEMS), required=True)
    r.add_argument("--backend", default="openrouter", help="openrouter or local (llm also: claude)")
    r.add_argument("--model")
    r.add_argument("--base-url")
    r.add_argument("--privacy", help="for --system agent: full, masked or schema (default: ANALYST_PRIVACY or masked)")
    r.add_argument("--only", nargs="*", help="dataset keys: " + " ".join(BY_KEY))
    r.add_argument("--version", type=int, choices=[1, 2], help="ask only the questions of this version")
    r.add_argument("--limit", type=int, help="ask at most this many questions")
    r.add_argument("--workers", type=int, default=4)
    sub.add_parser("score", help="score every run, write results.md and results.json")
    args = parser.parse_args(argv)

    if args.command == "build":
        print("datasets:", ", ".join(build(REGISTRY)))
        questions = write_questions(per_template=args.per_template)
        print(f"{len(questions)} questions written to {QUESTIONS.relative_to(HERE.parents[1])}")
        return 0
    questions = read_questions()
    if args.command == "run":
        from timenet_import.__main__ import load_env

        load_env()
        if args.system == "llm":
            system = SYSTEMS["llm"](args.backend, model=args.model, base_url=args.base_url)
        elif args.system == "agent":
            system = SYSTEMS["agent"](args.backend, model=args.model, base_url=args.base_url, privacy=args.privacy)
        else:
            system = SYSTEMS[args.system]()
        chosen = [q for q in questions if (not args.only or q.dataset in args.only)
                  and (not args.version or q.version == args.version)][: args.limit]
        out = RUNS / run_label(system.describe()) / "answers.jsonl"
        print(f"{len(chosen)} questions, answers in {out.relative_to(HERE.parents[1])}")
        counts = run(system, chosen, REGISTRY, out, workers=args.workers if args.system in ("llm", "agent") else 1)
        print(counts)
        return 0
    results = score_runs(questions)
    (HERE / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    (HERE / "results.md").write_text(results_markdown(results, questions), encoding="utf-8")
    print(results_markdown(results, questions))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
