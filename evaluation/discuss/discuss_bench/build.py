"""Write the benchmark's datasets into their own TimeNet registry, from the import test files.

Needs the files of evaluation/import (python evaluation/import/fetch.py). Each file is converted with its
Expected plan, which code checked against counts computed with plain pandas; no model takes part.
"""

from __future__ import annotations

import json
from pathlib import Path

from timenet_import.catalog import list_datasets
from timenet_import.convert import to_dataset, write_dataset
from timenet_import.dry_run import dry_run
from timenet_import.schema import ImportPlan

from .specs import DATASETS, BenchDataset

IMPORT_EVAL = Path(__file__).resolve().parents[2] / "import"


def import_case(case_id: str) -> dict:
    cases = json.loads((IMPORT_EVAL / "cases.json").read_text(encoding="utf-8"))["cases"]
    return next(c for c in cases if c["id"] == case_id)


def build_one(spec: BenchDataset, registry: Path) -> Path:
    case = import_case(spec.case)
    source = IMPORT_EVAL / "data" / case["file"]
    if not source.is_file():
        raise FileNotFoundError(f"{source} is missing: run python evaluation/import/fetch.py")
    plan = ImportPlan.model_validate_json((IMPORT_EVAL / case["expected_plan"]).read_text(encoding="utf-8"))
    if plan.dataset.dataset_id != spec.dataset_id:
        raise ValueError(f"{spec.case}: the Expected plan writes {plan.dataset.dataset_id}, not {spec.dataset_id}")
    report = dry_run(plan, source)
    if not report.ok:
        raise ValueError(f"{spec.case}: the Expected plan does not run: {report.errors[0].message}")
    return write_dataset(to_dataset(report), registry, replace=True)


def build(registry: Path, only: list[str] | None = None) -> list[str]:
    """Write every benchmark dataset (or those in `only`, by key); return their ids."""
    for spec in DATASETS:
        if only is None or spec.key in only:
            build_one(spec, registry)
    return [i.dataset_id for i in list_datasets(registry)]
