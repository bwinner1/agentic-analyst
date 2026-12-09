"""Command line.

    python -m timenet_import import FILE [--backend openrouter|local|claude] [--model M] [--intent TEXT]
                                         [--privacy full|masked|schema] [--interactive] [--write --registry DIR]
    python -m timenet_import profile FILE [--privacy full|masked|schema]
    python -m timenet_import dry-run PLAN.json FILE
    python -m timenet_import convert PLAN.json FILE --registry DIR [--replace]

`import` runs the whole loop with a model. Keys come from the environment or a `.env` file in the current
or the repository folder: OPENROUTER_API_KEY, ANTHROPIC_API_KEY, and for a local server LOCAL_LLM_BASE_URL,
LOCAL_LLM_MODEL. A local model runs on this machine, so the file never leaves it; for example with Ollama:
`--backend local --model <name> --base-url http://localhost:11434/v1`.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from .dry_run import dry_run
from .privacy import PRIVACY_LEVELS
from .schema import Clarification, ImportPlan

REPO = Path(__file__).resolve().parents[2]


def load_env() -> None:
    """Set variables from `.env` (current folder, then the repository) that are not set already.
    Empty values are skipped: an empty ANTHROPIC_API_KEY would hide a login made with `ant auth login`."""
    for folder in (Path.cwd(), REPO):
        env = folder / ".env"
        if not env.is_file():
            continue
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.removeprefix("export ").split("=", 1)
            value = value.strip().strip('"').strip("'")
            if value:
                os.environ.setdefault(key.strip(), value)


def _load_plan(path: Path) -> ImportPlan:
    try:
        return ImportPlan.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        sys.exit(f"{path} is not a valid Import plan:\n{exc}")


def _ask(clarifications: list[Clarification]) -> dict[str, str]:
    changed = {}
    for c in clarifications:
        print(f"\n{c.question}")
        for i, option in enumerate(c.options, start=1):
            print(f"  {i}. {option}{'  (assumed)' if option == c.assumed else ''}")
        choice = input("Number, or Enter to keep the assumed option: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(c.options) and c.options[int(choice) - 1] != c.assumed:
            changed[c.question] = c.options[int(choice) - 1]
    return changed


def _print_round(rnd) -> None:
    tokens = rnd.usage.get("input_tokens", 0), rnd.usage.get("output_tokens", 0)
    if rnd.plan is None:
        outcome = f"no valid plan ({rnd.error})"
    elif rnd.plan.outcome != "import":
        outcome = f"outcome {rnd.plan.outcome}"
    else:
        outcome = f"Dry run: {rnd.n_errors} error(s), {rnd.n_warnings} warning(s)"
    print(f"round {rnd.number} ({rnd.kind}): {outcome}; {rnd.seconds:.0f}s, "
          f"{tokens[0]:,} tokens in, {tokens[1]:,} out", file=sys.stderr)


def _cmd_import(args) -> int:
    from .agent import run_import
    from .backends import BackendError, make_backend

    load_env()
    try:
        backend = make_backend(args.backend, model=args.model, base_url=args.base_url, mode=args.mode,
                               effort=args.effort, fallback=not args.no_fallback, max_tokens=args.max_tokens)
    except BackendError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Importing {args.file.name} with {backend.name} at privacy level '{args.privacy}'...", file=sys.stderr)
    run = run_import(args.file, backend, intent=args.intent, privacy=args.privacy, max_fix_rounds=args.max_fix_rounds,
                     review_warnings=not args.no_review, answer=_ask if args.interactive else None,
                     on_round=_print_round)

    log = args.log or REPO / "import_logs" / f"{datetime.now():%Y%m%d-%H%M%S}_{args.file.stem}.json"
    run.save_log(log)
    print(f"\nStatus: {run.status}" + (f" ({run.error})" if run.error else "")
          + f"; {len(run.rounds)} round(s), {run.seconds:.0f}s. Log: {log}")
    for note in run.notes:
        print(f"Note: {note}")
    if run.plan is None:
        return 1
    print(f"\nReasoning:\n{run.plan.reasoning}")
    for f in run.plan.findings:
        print(f"Finding ({f.severity}): {f.message}")
    for c in run.plan.clarifications:
        print(f"Clarification: {c.question} Assumed: {c.assumed} (options: {', '.join(c.options)})")
    if run.report is not None:
        print(f"\n{run.report.summary()}")
    if args.save_plan:
        args.save_plan.write_text(run.plan.model_dump_json(indent=1), encoding="utf-8")
        print(f"Plan saved: {args.save_plan}")
    if run.status != "ready" or not args.write:
        return 0 if run.status in ("ready", "nothing_to_import") else 1
    if args.interactive and input(f"\nWrite the dataset to {args.registry}? [y/N] ").strip().lower() != "y":
        print("Not written.")
        return 0
    from .convert import to_dataset, write_dataset

    print(f"Written: {write_dataset(to_dataset(run.report), args.registry, replace=args.replace)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m timenet_import", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    imp = sub.add_parser("import", help="import a file with a model")
    imp.add_argument("file", type=Path)
    imp.add_argument("--backend", choices=["openrouter", "local", "claude"], default="openrouter")
    imp.add_argument("--model", help="model name; defaults: openrouter nvidia/nemotron-3.5-super-vl:free, "
                                     "claude claude-opus-5-5; local needs one")
    imp.add_argument("--base-url", help="server URL for openrouter or local (default for local: Ollama)")
    imp.add_argument("--mode", choices=["auto", "schema", "json", "tool", "text"], default="auto",
                     help="how the plan comes back from an OpenAI-compatible server")
    imp.add_argument("--privacy", choices=PRIVACY_LEVELS, default="full")
    imp.add_argument("--intent", help="one sentence on what the person importing wants")
    imp.add_argument("--max-fix-rounds", type=int, default=3)
    imp.add_argument("--no-review", action="store_true", help="do not send Dry run warnings back for review")
    imp.add_argument("--interactive", action="store_true", help="ask clarifications and approval in the terminal")
    imp.add_argument("--effort", default="high", help="Claude only: low, medium, high, xhigh or max")
    imp.add_argument("--no-fallback", action="store_true", help="Claude only: no server-side fallback model")
    imp.add_argument("--max-tokens", type=int)
    imp.add_argument("--log", type=Path, help="where to write the run log (default: import_logs/)")
    imp.add_argument("--save-plan", type=Path)
    imp.add_argument("--write", action="store_true", help="write the dataset if the plan passes")
    imp.add_argument("--registry", type=Path, default=REPO / "local_registry")
    imp.add_argument("--replace", action="store_true")

    prof = sub.add_parser("profile", help="print what the model would be sent")
    prof.add_argument("file", type=Path)
    prof.add_argument("--privacy", choices=PRIVACY_LEVELS, default="full")
    for name in ("dry-run", "convert"):
        p = sub.add_parser(name, help=f"{name} an Import plan without a model")
        p.add_argument("plan", type=Path)
        p.add_argument("file", type=Path)
        if name == "convert":
            p.add_argument("--registry", type=Path, required=True, help="local TimeNet registry directory")
            p.add_argument("--replace", action="store_true", help="replace the version if it exists")
    args = parser.parse_args(argv)

    if args.command == "import":
        return _cmd_import(args)
    if args.command == "profile":
        from .profile import profile_file

        print(profile_file(args.file).render(args.privacy))
        return 0
    report = dry_run(_load_plan(args.plan), args.file)
    print(report.summary())
    if args.command == "dry-run" or not report.ok:
        return 0 if report.ok else 1
    from .convert import to_dataset, write_dataset   # needs timenet; dry-run alone does not write

    path = write_dataset(to_dataset(report), args.registry, replace=args.replace)
    print(f"Written: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
