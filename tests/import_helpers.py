"""Builders for Import plans in tests: a valid base plan, changed only where a test needs it."""

from __future__ import annotations

import copy
from pathlib import Path


def signal(name: str, column: str | None, kind: str = "numeric", unit: str | None = None,
           unit_label: str | None = None, aggregate: str | None = None, multiply_by: str | None = None) -> dict:
    return {"name": name, "column": column, "kind": kind, "unit": unit, "unit_label": unit_label,
            "aggregate": aggregate, "multiply_by": multiply_by}


BASE = {
    "reasoning": "Test plan.",
    "outcome": "import",
    "outcome_reason": None,
    "layout": {"sheets": [], "header_row": 1, "first_data_row": 2, "last_data_row": None, "delimiter": ",",
               "decimal_mark": ".", "thousands_separator": None, "encoding": "utf-8"},
    "time": {"columns": ["time"], "parse": "iso", "format": None, "timezone": None, "frequency": "hourly"},
    "row_filters": [],
    "missing_markers": [],
    "duplicate_rows": "keep",
    "entity_columns": [],
    "aggregate_rows": False,
    "empty_buckets": None,
    "signals": [signal("load", "load")],
    "dropped_columns": [],
    "findings": [],
    "clarifications": [],
    "dataset": {"dataset_id": "local/test", "name": "Test", "description": "A test dataset.", "license": "NONE",
                "license_url": None, "source_url": None},
}


def plan_dict(**changes) -> dict:
    """BASE with `changes` applied; a dict value updates the nested dict instead of replacing it."""
    plan = copy.deepcopy(BASE)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(plan.get(key), dict):
            plan[key].update(value)
        else:
            plan[key] = value
    return plan


def make_plan(**changes):
    from timenet_import.schema import ImportPlan

    return ImportPlan.model_validate(plan_dict(**changes))


def write_text(tmp_path: Path, name: str, text: str, encoding: str = "utf-8") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding=encoding)
    return path
