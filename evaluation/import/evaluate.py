"""Run the agentic import on the test files, and score the results.

    python evaluation/import/evaluate.py run --backend openrouter --privacy full masked schema --runs 3
    python evaluation/import/evaluate.py score

`run` writes one log per run to runs/<model>/v<prompt version>/<privacy>/<case>_r<k>.json and skips runs
that already have a log, so it can be stopped and started again (free models have rate limits). A new
prompt version (anything that changes what the model is sent) starts a new folder, so versions are
never mixed. A run that failed because
the model could not be called is not saved; after two in a row the run stops. Runs go round by round
(all files and privacy levels once, then again), so a stopped evaluation still covers every file.

`score` scores every log against cases.json with src/timenet_import/scoring.py and writes results.md and
results.json. Scoring compares the datasets plans produce, so it reruns the Dry run of every plan.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from timenet_import.agent import run_import
from timenet_import.backends import BackendError, make_backend
from timenet_import.dry_run import dry_run
from timenet_import.privacy import PRIVACY_LEVELS
from timenet_import.prompt import PROMPT_VERSION
from timenet_import.schema import ImportPlan
from timenet_import.scoring import score_plan

HERE = Path(__file__).resolve().parent
DATA, RUNS = HERE / "data", HERE / "runs"
# a failed call to the model, not a wrong answer: such runs are not saved
NOT_THE_MODELS_FAULT = ("the model could not be called", "the server rejected", "rate limit", "could not be reached",
                        "returned an error", "returned no reply")


def load_cases() -> list[dict]:
    return json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]


def model_label(describe: dict) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", f"{describe['backend']}_{describe.get('model', '')}").strip("_")


def cmd_run(args) -> int:
    from timenet_import.__main__ import load_env

    load_env()
    try:
        backend = make_backend(args.backend, model=args.model, base_url=args.base_url, mode=args.mode,
                               effort=args.effort, fallback=False)      # a score must come from the model it names
    except BackendError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    label = model_label(backend.describe())
    cases = [c for c in load_cases() if (not args.cases or c["id"] in args.cases)
             and (args.split == "all" or c["split"] == args.split)]
    print(f"{label}: {len(cases)} file(s) x {len(args.privacy)} privacy level(s) x {args.runs} run(s)", flush=True)
    failures_in_a_row = 0
    for k in range(1, args.runs + 1):
        for privacy in args.privacy:
            for case in cases:
                out = RUNS / label / f"v{PROMPT_VERSION}" / privacy / f"{case['id']}_r{k}.json"
                if out.exists():
                    continue
                run = run_import(DATA / case["file"], backend, intent=case["intent"], privacy=privacy)
                if run.status == "failed" and any(m in (run.error or "") for m in NOT_THE_MODELS_FAULT):
                    failures_in_a_row += 1
                    print(f"{case['id']:20s} {privacy:7s} r{k}: not saved, the model could not be called: "
                          f"{(run.error or '')[:160]}", flush=True)
                    if failures_in_a_row >= 2:
                        print("Stopping. Run the same command again later to continue where it stopped.", flush=True)
                        return 3
                    time.sleep(args.pause)
                    continue
                failures_in_a_row = 0
                run.save_log(out)
                print(f"{case['id']:20s} {privacy:7s} r{k}: {run.status:17s} {len(run.rounds)} round(s) "
                      f"{run.seconds:5.0f}s  in {run.usage.get('input_tokens', 0):6,} out {run.usage.get('output_tokens', 0):6,}",
                      flush=True)
    return 0


def cmd_score(args) -> int:
    cases = {c["id"]: c for c in load_cases()}
    accepted_cache: dict[str, list] = {}
    dry_cache: dict[tuple, object] = {}

    def report_for(case: dict, plan: ImportPlan):
        key = (case["id"], plan.model_dump_json())
        if key not in dry_cache:
            dry_cache[key] = dry_run(plan, DATA / case["file"]) if plan.outcome == "import" else None
        return dry_cache[key]

    def accepted(case: dict) -> list:
        if case["id"] not in accepted_cache:
            plans = [case["expected_plan"]] + case["also_accepted"]
            loaded = [(Path(p).stem, ImportPlan.model_validate_json((HERE / p).read_text(encoding="utf-8"))) for p in plans]
            accepted_cache[case["id"]] = [(name, plan, report_for(case, plan)) for name, plan in loaded]
        return accepted_cache[case["id"]]

    rows = []
    for path in sorted(RUNS.glob("*/v*/*/*_r*.json")):
        case_id, k = path.stem.rsplit("_r", 1)
        if case_id not in cases:
            continue
        case = cases[case_id]
        log = json.loads(path.read_text(encoding="utf-8"))
        plan = ImportPlan.model_validate(log["plan"]) if log.get("plan") else None
        score = score_plan(case, plan, report_for(case, plan) if plan else None, accepted(case))
        model = f"{path.parent.parent.parent.name} {path.parent.parent.name}"      # model and prompt version
        rows.append({"model": model, "privacy": path.parent.name, "case": case_id,
                     "split": case["split"], "run": int(k), "status": log["status"], "error": log["error"],
                     "rounds": len(log["rounds"]), "seconds": log["seconds"], "prompt_version": log["prompt_version"],
                     "input_tokens": log["usage"].get("input_tokens", 0), "output_tokens": log["usage"].get("output_tokens", 0),
                     "clarifications": len(plan.clarifications) if plan else 0, **score.as_dict()})
        print(f"{model.split()[-1]:3s} {rows[-1]['privacy']:7s} {case_id:22s} r{k}: "
              f"{'right' if score.dataset_correct else 'WRONG'}  {score.detail}", flush=True)
    (HERE / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (HERE / "results.md").write_text(render(rows), encoding="utf-8")
    print(f"\n{len(rows)} runs scored; wrote results.md and results.json")
    return 0


def _share(rows: list[dict], key: str) -> str:
    return f"{sum(bool(r[key]) for r in rows)}/{len(rows)}" if rows else "-"


def render(rows: list[dict]) -> str:
    out = [f"# Agentic import: evaluation results\n",
           f"Generated {datetime.now():%d %b %Y %H:%M} by `evaluation/import/evaluate.py score` from the run logs in "
           f"`evaluation/import/runs/`. Prompt version(s): {sorted({r['prompt_version'] for r in rows})}. Plans are "
           "scored by the dataset they produce (`src/timenet_import/scoring.py`): **dataset right** means the right "
           "outcome, the same Records and times, and every required signal with the same values as an accepted plan.\n"]
    out.append("## Summary\n")
    out.append("Model names end in the prompt version (v1, v2, ...): runs of different versions are never pooled.\n")
    out.append("| Model | Privacy | Split | Runs | Outcome right | Dataset right | Required signals right | Units right | "
               "Mean rounds | Median time | Mean tokens in / out |")
    out.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    groups = defaultdict(list)
    for r in rows:
        groups[(r["model"], r["privacy"], r["split"])].append(r)
    order = {p: i for i, p in enumerate(PRIVACY_LEVELS)}
    for (model, privacy, split), rs in sorted(groups.items(), key=lambda g: (g[0][0], order.get(g[0][1], 9), g[0][2])):
        req = sum(r["signals_required"] for r in rs)
        units = sum(r["units_checked"] for r in rs)
        out.append(f"| {model} | {privacy} | {split} | {len(rs)} | {_share(rs, 'outcome_correct')} | "
                   f"**{_share(rs, 'dataset_correct')}** | "
                   f"{sum(r['signals_correct'] for r in rs)}/{req} | {sum(r['units_correct'] for r in rs)}/{units} | "
                   f"{statistics.mean(r['rounds'] for r in rs):.1f} | {statistics.median(r['seconds'] for r in rs):.0f} s | "
                   f"{statistics.mean(r['input_tokens'] for r in rs):,.0f} / {statistics.mean(r['output_tokens'] for r in rs):,.0f} |")

    for model in sorted({r["model"] for r in rows}):
        mine = [r for r in rows if r["model"] == model]
        levels = [p for p in PRIVACY_LEVELS if any(r["privacy"] == p for r in mine)]
        out.append(f"\n## Per file: {model}\n")
        out.append("Dataset right, out of the runs at each privacy level.\n")
        out.append("| File | Split | " + " | ".join(levels) + " |")
        out.append("| --- | --- | " + " | ".join("---" for _ in levels) + " |")
        for case in dict.fromkeys(r["case"] for r in sorted(mine, key=lambda r: (r["split"] != "development", r["case"]))):
            cells = [_share([r for r in mine if r["case"] == case and r["privacy"] == p], "dataset_correct") for p in levels]
            split = next(r["split"] for r in mine if r["case"] == case)
            out.append(f"| {case} | {split} | " + " | ".join(cells) + " |")

    wrong = [r for r in rows if not r["dataset_correct"]]
    out.append("\n## Runs whose dataset was not right\n")
    if not wrong:
        out.append("None.")
    else:
        out.append("| Model | Privacy | File | Run | Status | What differs |")
        out.append("| --- | --- | --- | --- | --- | --- |")
        for r in sorted(wrong, key=lambda r: (r["model"], r["case"], order.get(r["privacy"], 9), r["run"])):
            detail = r["detail"] + (f" ({r['error']})" if r["error"] and r["error"] not in r["detail"] else "")
            out.append(f"| {r['model']} | {r['privacy']} | {r['case']} | {r['run']} | {r['status']} | {detail} |")
    extras = [r for r in rows if r["extra_signals"]]
    if extras:
        out.append("\n## Extra signals (not counted as wrong)\n")
        for r in extras:
            out.append(f"- {r['model']}, {r['privacy']}, {r['case']} run {r['run']}: {', '.join(r['extra_signals'])}")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--backend", choices=["openrouter", "local", "claude"], default="openrouter")
    run.add_argument("--model")
    run.add_argument("--base-url")
    run.add_argument("--mode", default="auto")
    run.add_argument("--effort", default="high")
    run.add_argument("--privacy", nargs="+", choices=PRIVACY_LEVELS, default=["full"])
    run.add_argument("--runs", type=int, default=1)
    run.add_argument("--split", choices=["development", "test", "all"], default="all")
    run.add_argument("--cases", nargs="*")
    run.add_argument("--pause", type=float, default=30, help="seconds to wait after a failed call")
    sub.add_parser("score")
    args = parser.parse_args(argv)
    return cmd_run(args) if args.command == "run" else cmd_score(args)


if __name__ == "__main__":
    raise SystemExit(main())
