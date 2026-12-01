"""Turn a passed Dry run into a TimeNet dataset and write it to a local registry.

One Record per entity, one Signal per series, all in one Source. Fixed-rate data gets a RegularAxis,
with gaps as nulls; calendar frequencies and trading days get an IrregularAxis with one stored time per
value. A spec declares MissingValues only when the series has a missing value; TimeNet refuses to write
a null into a spec without it, so a gap can never be filled silently.
"""

from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import numpy as np
import pyarrow as pa

from timenet.dataset import Record, Signal, Source, TimeFDataset
from timenet.dataset.axis import RegularAxis
from timenet.types import DatasetMetadata, MissingValues, TimeOrigin, TimeSeriesSpec
from timenet.types.licenses import License
from timenet.types.specs import MissingReason
from timenet.writer import TimeFWriter

from .dry_run import DryRunReport, PreparedRecord, SeriesValues, _missing_mask
from .schema import SignalSpec

DATASET_VERSION = "0.1.0"


class ConvertError(Exception):
    """The Dry run did not pass, or the plan has nothing to import."""


def _origin(t: np.datetime64) -> TimeOrigin:
    micros = int(t.astype("datetime64[us]").astype(np.int64))
    return TimeOrigin(datetime.fromtimestamp(micros / 1e6, timezone.utc))


def _specs(report: DryRunReport) -> dict[str, TimeSeriesSpec]:
    """One spec per signal, shared by all Records (categories and MissingValues across all of them)."""
    specs = {}
    for i, sig in enumerate(report.plan.signals):
        columns = [rec.series[i] for rec in report.records]
        has_missing = any(sv.n_missing for sv in columns)
        missing = MissingValues(
            reason=MissingReason.NOT_RECORDED,
            description="No row in the source file for this time, or the cell was blank or a missing-value marker.",
        ) if has_missing else None
        if sig.kind == "categorical":
            categories = sorted({v for sv in columns for v in sv.values if v is not None})
            specs[sig.name] = TimeSeriesSpec(spec_type=sig.name, name=sig.name, unit_value=None, dtype="enum",
                                             categories=tuple(categories), missing=missing)
        else:
            specs[sig.name] = TimeSeriesSpec(spec_type=sig.name, name=sig.name, unit_value=sig.unit,
                                             dtype="float64", missing=missing)
    return specs


def _arrow(sv: SeriesValues) -> pa.Array:
    if sv.spec.kind == "categorical":
        return pa.array(list(sv.values), type=pa.string()).dictionary_encode()
    return pa.array(sv.values, type=pa.float64(), mask=_missing_mask(sv.values))


def _signal(rec: PreparedRecord, sv: SeriesValues, spec: TimeSeriesSpec) -> Signal:
    values = _arrow(sv)
    if rec.step_seconds is not None:
        axis = RegularAxis.from_rate_hz(Fraction(1, rec.step_seconds))
        return Signal.from_values(values, spec=spec, name=sv.spec.name, time_axis=axis)
    offsets = (rec.times - rec.times[0]).astype("timedelta64[us]").astype(np.int64)
    return Signal.from_irregular(values, time_offsets_us=offsets, spec=spec, name=sv.spec.name)


def _record_metadata(report: DryRunReport, rec: PreparedRecord, signals: list[SignalSpec]) -> dict:
    plan = report.plan
    assert plan.time is not None
    meta: dict = {
        "source_file": report.file.name,
        "frequency": plan.time.frequency,
        "time_zone": plan.time.timezone or "not stated",
        "time_basis": report.time_basis,
    }
    if rec.entity:
        meta["entity"] = rec.entity
    labels = {s.name: s.unit_label for s in signals if s.unit_label}
    if labels:
        meta["unit_labels"] = labels
    return meta


def to_dataset(report: DryRunReport) -> TimeFDataset:
    """The TimeNet dataset for a Dry run that passed."""
    plan = report.plan
    if plan.outcome != "import":
        raise ConvertError(f"nothing to import: outcome '{plan.outcome}' ({plan.outcome_reason})")
    if not report.ok or not report.records:
        raise ConvertError("the Dry run did not pass:\n" + report.summary())
    card = plan.dataset
    assert card is not None
    dataset = TimeFDataset(metadata=DatasetMetadata(
        dataset_id=card.dataset_id, dataset_version=DATASET_VERSION, name=card.name,
        description=card.description, license=License[card.license], license_url=card.license_url,
        source_url=card.source_url, tags=("imported",),
    ))
    specs = _specs(report)
    for rec in report.records:
        signals = tuple(_signal(rec, sv, specs[sv.spec.name]) for sv in rec.series)
        source_name = rec.label if rec.entity else card.name
        dataset.add_record(record=Record(
            start_time=_origin(rec.times[0]),
            sources=(Source(name=source_name, signals=signals),),
            metadata=_record_metadata(report, rec, plan.signals),
        ))
    return dataset


def write_dataset(dataset: TimeFDataset, registry: str | Path, *, replace: bool = False) -> Path:
    """Write the dataset as one version into `registry`; return the version directory."""
    root = Path(registry)
    root.mkdir(parents=True, exist_ok=True)
    if dataset.schema is None:
        dataset.derive_schema()
    with TimeFWriter(root, dataset, values_backend="parquet", replace=replace) as writer:
        writer.write()
    return root / dataset.metadata.dataset_id / str(dataset.metadata.dataset_version)
