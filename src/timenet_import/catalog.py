"""Imported datasets: list them, load them as tables, and read how each one was imported.

The website's pages, and anything else that works with imported data (such as the discussion agents),
use this module rather than TimeNet's reader directly:

    from timenet_import.catalog import list_datasets, load
    for info in list_datasets():
        print(info.dataset_id, info.name, info.imported["intent"] if info.imported else None)
    data = load("local/basel-hotel-arrivals")
    data.records["Aegypten"]          # DataFrame: one row per time, one column per signal
    data.long()                        # DataFrame: time, record, signal, value
    data.units                         # {signal: unit or unit label}

A dataset lives in a local TimeNet registry (`local_registry/` in the repository, or the folder in
TIMENET_IMPORT_REGISTRY). How it was imported (file, intent, model, privacy level, plan, findings,
reasoning) is kept next to the registry in `<registry>_imports/<org>/<name>.json`, because TimeNet's own
folders hold only TimeNet's files.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]


def default_registry() -> Path:
    return Path(os.environ.get("TIMENET_IMPORT_REGISTRY", REPO / "local_registry"))


def imports_dir(registry: Path) -> Path:
    return registry.parent / f"{registry.name}_imports"


@dataclass
class DatasetInfo:
    dataset_id: str
    version: str
    name: str
    description: str
    license: str
    path: Path                         # the version folder in the registry
    imported: dict | None = None       # the import record, if the dataset was imported by this tool


@dataclass
class LoadedDataset:
    info: DatasetInfo
    records: dict[str, pd.DataFrame] = field(default_factory=dict)        # label -> time x signal
    record_metadata: dict[str, dict] = field(default_factory=dict)
    units: dict[str, str | None] = field(default_factory=dict)            # signal -> unit or unit label

    def long(self) -> pd.DataFrame:
        """All values in one table: time, record, signal, value."""
        parts = []
        for label, frame in self.records.items():
            stacked = frame.reset_index().melt(id_vars="time", var_name="signal", value_name="value")
            parts.append(stacked.assign(record=label))
        if not parts:
            return pd.DataFrame(columns=["time", "record", "signal", "value"])
        return pd.concat(parts, ignore_index=True)[["time", "record", "signal", "value"]]


def _record_path(registry: Path, dataset_id: str) -> Path:
    return imports_dir(registry) / f"{dataset_id}.json"


def read_import_record(dataset_id: str, registry: Path | None = None) -> dict | None:
    path = _record_path(registry or default_registry(), dataset_id)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def list_datasets(registry: Path | None = None) -> list[DatasetInfo]:
    """The latest version of every dataset in the registry, sorted by id."""
    from timenet.registry import open_registry

    registry = registry or default_registry()
    if not registry.is_dir():
        return []
    out = []
    for meta in open_registry(str(registry)).list_datasets():
        version = str(meta.dataset_version)
        out.append(DatasetInfo(meta.dataset_id, version, meta.name, meta.description, str(meta.license),
                               registry / meta.dataset_id / version, read_import_record(meta.dataset_id, registry)))
    return sorted(out, key=lambda i: i.dataset_id)


def load(dataset_id: str, registry: Path | None = None) -> LoadedDataset:
    """One dataset with every value loaded: a table per Record, indexed by time."""
    from timenet.reader import TimeFReader

    registry = registry or default_registry()
    info = next((i for i in list_datasets(registry) if i.dataset_id == dataset_id), None)
    if info is None:
        raise KeyError(f"no dataset '{dataset_id}' in {registry}")
    loaded = LoadedDataset(info)
    unit_labels = {}
    with TimeFReader.open(info.path) as reader:
        dataset = reader.read()
        for n, record in enumerate(dataset.records, start=1):
            meta = dict(record.metadata or {})
            entity = meta.get("entity") or {}
            label = ", ".join(str(v) for v in entity.values()) if entity else (
                record.sources[0].name if record.sources else f"record {n}")
            origin = record.start_time.timestamp or 0
            columns = {}
            for signal in record.walk_signals():
                values = signal.to_arrow().to_pylist()
                times = pd.to_datetime(origin + _offsets_us(signal, len(values)), unit="us")
                columns[signal.name] = pd.Series(values, index=times)
                unit = signal.spec.unit_value
                loaded.units.setdefault(signal.name, None if unit is None else str(unit))
            frame = pd.DataFrame(columns)
            frame.index.name = "time"
            loaded.records[label] = frame
            loaded.record_metadata[label] = meta
            unit_labels.update(meta.get("unit_labels") or {})
    for name, text in unit_labels.items():
        if loaded.units.get(name) is None:
            loaded.units[name] = text
    return loaded


def _offsets_us(signal, n_values: int) -> np.ndarray:
    """Each value's time in microseconds from the record's start. A regular series (fixed step, such as
    daily or hourly data) stores only its step, so its times are computed; an irregular one stores them."""
    from timenet.dataset.axis import RegularAxis

    axis = signal.time_axis
    if isinstance(axis, RegularAxis):
        return np.array([axis.time_offset_us(i) for i in range(n_values)], dtype=np.int64)
    return signal.time_offsets_us()


def save_import_record(run, version_path: Path, registry: Path | None = None) -> Path:
    """Keep how a dataset was imported, from an agent run (agent.ImportRun) whose plan was written."""
    registry = registry or default_registry()
    plan = run.plan
    record = {
        "dataset_id": plan.dataset.dataset_id, "version": version_path.name,
        "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_file": run.file.name, "source_path": str(run.file),
        "intent": run.intent, "privacy": run.privacy, "backend": run.backend,
        "rounds": len(run.rounds), "seconds": round(run.seconds, 1), "usage": run.usage,
        "reasoning": plan.reasoning,
        "findings": [f.model_dump() for f in plan.findings],
        "clarifications": [c.model_dump() for c in plan.clarifications],
        "dry_run": run.report.summary() if run.report is not None else None,
        "profile": run.profile_text,                       # what the model was sent, at the run's privacy level
        "plan": json.loads(plan.model_dump_json()),
    }
    path = _record_path(registry, plan.dataset.dataset_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written next to it, then swapped in: the website reads records while a background import writes one.
    partial = path.with_name(f".{path.name}.partial")
    partial.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(partial, path)
    return path


def free_dataset_id(dataset_id: str, registry: Path | None = None) -> str:
    """`dataset_id` if no dataset has it yet, else the first free `dataset_id-2`, `-3`, ..."""
    taken = {i.dataset_id for i in list_datasets(registry or default_registry())}
    candidate, n = dataset_id, 1
    while candidate in taken:
        n += 1
        candidate = f"{dataset_id}-{n}"
    return candidate


def delete_dataset(dataset_id: str, registry: Path | None = None) -> None:
    """Remove every version of a dataset and its import record."""
    registry = (registry or default_registry()).resolve()
    folder = (registry / dataset_id).resolve()
    if registry not in folder.parents:
        raise ValueError(f"'{dataset_id}' is not a dataset id")
    if folder.is_dir():
        shutil.rmtree(folder)
    _record_path(registry, dataset_id).unlink(missing_ok=True)
    for parent in (folder.parent, _record_path(registry, dataset_id).parent):   # an org folder left empty
        if parent.is_dir() and parent != registry and not any(parent.iterdir()):
            parent.rmdir()
