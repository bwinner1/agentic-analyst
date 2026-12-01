"""Command line for the import, before the model is wired in.

    python -m timenet_import profile FILE [--privacy full|masked|schema]
    python -m timenet_import dry-run PLAN.json FILE
    python -m timenet_import convert PLAN.json FILE --registry DIR [--replace]

PLAN.json is an Import plan, for example an Expected plan from evaluation/import/expected/.
`profile` prints what the model would be shown at that privacy level.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError

from .dry_run import dry_run
from .schema import ImportPlan


def _load_plan(path: Path) -> ImportPlan:
    try:
        return ImportPlan.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        sys.exit(f"{path} is not a valid Import plan:\n{exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m timenet_import")
    sub = parser.add_subparsers(dest="command", required=True)
    prof = sub.add_parser("profile")
    prof.add_argument("file", type=Path)
    prof.add_argument("--privacy", choices=["full", "masked", "schema"], default="full")
    for name in ("dry-run", "convert"):
        p = sub.add_parser(name)
        p.add_argument("plan", type=Path)
        p.add_argument("file", type=Path)
        if name == "convert":
            p.add_argument("--registry", type=Path, required=True, help="local TimeNet registry directory")
            p.add_argument("--replace", action="store_true", help="replace the version if it exists")
    args = parser.parse_args(argv)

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
