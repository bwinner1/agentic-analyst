"""The sources one question may use: selected TimeNet datasets plus selected DocumentStore files.

Two views of the same selection:
- `describe_catalog(privacy)`: the text Agent 1 and Agent 3 see (timenet_import.privacy levels):
    full    names, columns, units, periods, counts, record labels, sample rows, document titles and first lines.
    masked  as full, but sample values and categories only as shapes, file names only as their type, no
            document text, no dataset descriptions, no import intent. Record labels (sensor ids, halls) stay
            readable: they are what a manager names in a question, like column names (a documented trade-off).
            This is the catalog only: at 'masked' a cloud Agent 2 still reads the ticked documents' pages, and
            a cloud Agent 3 then gets short selected text documents in full (orchestrator; run locally or at
            'schema' to keep them in).
    schema  names, columns, units, periods and counts only: no values, shapes, record labels, file names,
            descriptions or document titles.
  Dataset ids are always sent: the agents refer to sources by them. A doc_id is built from the file's name, so
  below 'full' documents are sent as doc1, doc2, ... (`doc_alias`; `resolve_doc` maps a model's answer back).
- `stage(data_dir)`: read-only files the sandbox reads, so generated code never touches TimeNet internals:
  `tables/<slug>.parquet` per dataset (one wide table: time, record, one column per signal), `files/<name>`
  per attached table/json/text file, and `manifest.json`. The sandbox runs locally, so it reads real values.
"""

from __future__ import annotations

import json
import re
import shutil
import stat
from pathlib import Path

import pandas as pd

from timenet_import.catalog import DatasetInfo, LoadedDataset, default_registry, list_datasets, load
from timenet_import.privacy import file_label, shape

from .config import docs_dir
from .documents import DocumentStore
from .schemas import ColumnInfo, DataManifest, DocumentRecord, Privacy, SourceCard, StagedTable, TableInfo

SAMPLE_ROWS = 3
MAX_CATEGORIES = 12
SNIPPET_CHARS = 300


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "source"


def column_info(frame: pd.DataFrame, units: dict[str, str | None] | None = None) -> list[ColumnInfo]:
    out = []
    for name in frame.columns:
        series = frame[name]
        examples = []
        for value in series.dropna().unique()[:SAMPLE_ROWS]:
            examples.append(str(value)[:80])
        out.append(ColumnInfo(name=str(name), dtype=str(series.dtype), n_missing=int(series.isna().sum()),
                              examples=examples, unit=(units or {}).get(str(name))))
    return out


def _masked(values: list[str], privacy: Privacy) -> list[str]:
    """Values as they may be sent: as they are, as distinct shapes (at most 4), or not at all."""
    if privacy == "full":
        return values
    if privacy == "masked":
        return list(dict.fromkeys(shape(v) for v in values))[:4]
    return []


class Workspace:
    def __init__(self, dataset_ids: list[str], doc_ids: list[str], *, registry: Path | None = None,
                 store: DocumentStore | None = None):
        self.registry = registry or default_registry()
        self.store = store or DocumentStore(docs_dir(self.registry))
        self.infos: dict[str, DatasetInfo] = {i.dataset_id: i for i in list_datasets(self.registry)}
        unknown = [d for d in dataset_ids if d not in self.infos]
        if unknown:
            raise KeyError(f"no dataset {unknown} in {self.registry}")
        self.dataset_ids = list(dataset_ids)
        self.docs: dict[str, DocumentRecord] = {d: self.store.get(d) for d in doc_ids}
        self.doc_ids = list(doc_ids)
        self._loaded: dict[str, LoadedDataset] = {}
        self._wide: dict[str, pd.DataFrame] = {}

    @classmethod
    def everything(cls, registry: Path | None = None, store: DocumentStore | None = None) -> Workspace:
        """Every dataset in the registry and every document in the store."""
        registry = registry or default_registry()
        store = store or DocumentStore(docs_dir(registry))
        return cls([i.dataset_id for i in list_datasets(registry)], [d.doc_id for d in store.list()],
                   registry=registry, store=store)

    # --- TimeNet datasets -----------------------------------------------------------------------------

    def dataset(self, dataset_id: str) -> LoadedDataset:
        if dataset_id not in self._loaded:
            self._loaded[dataset_id] = load(dataset_id, self.registry)
        return self._loaded[dataset_id]

    def wide_table(self, dataset_id: str) -> pd.DataFrame:
        """All records of a dataset in one table: time, record, then one column per signal (rows without any value dropped)."""
        if dataset_id not in self._wide:
            data = self.dataset(dataset_id)
            parts = []
            for label, frame in data.records.items():
                part = frame.reset_index()
                part.insert(1, "record", label)
                parts.append(part.dropna(how="all", subset=list(frame.columns)))
            wide = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["time", "record"])
            wide["time"] = pd.to_datetime(wide["time"])
            self._wide[dataset_id] = wide.sort_values(["record", "time"], kind="stable").reset_index(drop=True)
        return self._wide[dataset_id]

    def department(self, dataset_id: str) -> str | None:
        imported = self.infos[dataset_id].imported or {}
        return imported.get("department")

    def source_file(self, dataset_id: str) -> str:
        imported = self.infos[dataset_id].imported or {}
        return imported.get("source_path") or imported.get("source_file") or dataset_id

    def table_slug(self, dataset_id: str) -> str:
        """File name stem in DATA_DIR/tables: the dataset's name part, or the whole id if two names collide."""
        name = _slug(dataset_id.split("/")[-1])
        clashes = [d for d in self.dataset_ids if _slug(d.split("/")[-1]) == name]
        return name if len(clashes) <= 1 else _slug(dataset_id)

    def coverage(self, dataset_ids: list[str] | None = None) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        """First and last time with a value across the datasets (all selected ones by default)."""
        starts, ends = [], []
        for dataset_id in dataset_ids if dataset_ids is not None else self.dataset_ids:
            wide = self.wide_table(dataset_id)
            if len(wide):
                starts.append(wide["time"].min())
                ends.append(wide["time"].max())
        return (min(starts), max(ends)) if starts else None

    # --- what the agents see --------------------------------------------------------------------------

    def source_cards(self) -> list[SourceCard]:
        cards = []
        for dataset_id in self.dataset_ids:
            info = self.infos[dataset_id]
            wide = self.wide_table(dataset_id)
            cards.append(SourceCard(source_id=dataset_id, kind="timenet", label=Path(self.source_file(dataset_id)).name,
                                    department=self.department(dataset_id), status="TimeNet Ready",
                                    detail=f"{len(wide):,} pts" if info else ""))
        for doc_id, doc in self.docs.items():
            if doc.kind == "pdf":
                status, detail = "PDF Indexed", f"{doc.page_count} page{'s' if doc.page_count != 1 else ''}"
            elif doc.kind == "text":
                status, detail = "Text Indexed", f"{doc.page_count} page{'s' if doc.page_count != 1 else ''}"
            else:
                rows = sum(t.n_rows for t in doc.tables)
                status, detail = "Attached", f"{rows:,} rows" if doc.tables else doc.kind
            cards.append(SourceCard(source_id=doc_id, kind=doc.kind, label=doc.filename, department=doc.department,
                                    status=status, detail=detail))
        return cards

    def describe_catalog(self, privacy: Privacy, dataset_ids: list[str] | None = None,
                         doc_ids: list[str] | None = None) -> str:
        """The selected sources (or the given subset of them) as text for a model, at the privacy level."""
        dataset_ids = self.dataset_ids if dataset_ids is None else [d for d in self.dataset_ids if d in dataset_ids]
        doc_ids = self.doc_ids if doc_ids is None else [d for d in self.doc_ids if d in doc_ids]
        blocks = [f"SOURCES ({len(dataset_ids)} time-series dataset(s), {len(doc_ids)} document(s) or file(s)). "
                  f"Privacy level: {privacy}."]
        for dataset_id in dataset_ids:
            blocks.append(self._describe_dataset(dataset_id, privacy))
        for doc_id in doc_ids:
            blocks.append(self._describe_doc(self.docs[doc_id], privacy))
        return "\n\n".join(blocks)

    def _describe_dataset(self, dataset_id: str, privacy: Privacy) -> str:
        info = self.infos[dataset_id]
        data = self.dataset(dataset_id)
        wide = self.wide_table(dataset_id)
        imported = info.imported or {}
        plan_time = (imported.get("plan") or {}).get("time") or {}
        lines = [f"[time series] dataset_id: {dataset_id}",
                 f"  name: {info.name} | department: {self.department(dataset_id) or 'not stated'} | "
                 f"file: {file_label(Path(self.source_file(dataset_id)).name, privacy)}"]
        if info.description and privacy == "full":
            lines.append(f"  description: {info.description}")
        if imported.get("intent") and privacy == "full":
            lines.append(f"  intent at import: {imported['intent']}")
        # a column with one value for every row is left out of the series, but that value describes every row
        constant = [d for d in (imported.get("plan") or {}).get("dropped_columns") or []
                    if isinstance(d, dict) and d.get("reason") == "constant" and d.get("column")]
        if constant:
            shown = [f"{d['column']} ({' '.join(str(d['note']).split())})" if privacy == "full" and d.get("note")
                     else str(d["column"]) for d in constant]
            lines.append("  left out at import, one value in every row: " + "; ".join(shown))
        if privacy == "schema":
            lines.append(f"  records (column `record`): {len(data.records)} (labels not shown at privacy level schema)")
        else:
            lines.append(f"  records (column `record`): {', '.join(data.records)}")
        if len(wide):
            lines.append(f"  time: {wide['time'].min():%Y-%m-%d %H:%M} to {wide['time'].max():%Y-%m-%d %H:%M}"
                         f" ({plan_time.get('frequency', 'frequency not stated')}), {len(wide):,} rows")
        signals = []
        for col in [c for c in wide.columns if c not in ("time", "record")]:
            series = wide[col]
            unit = data.units.get(col)
            numeric = pd.api.types.is_numeric_dtype(series)
            text = f"{col} ({'numeric' if numeric else 'text'}"
            text += f", unit {unit}" if unit else ""
            text += f", {int(series.isna().sum())} missing"
            if not numeric:
                values = [str(v) for v in series.dropna().unique()]
                shown = _masked(values[:MAX_CATEGORIES], privacy)
                more = f" | ..." if privacy == "full" and len(values) > MAX_CATEGORIES else ""
                label = "shapes" if privacy == "masked" else "values"
                text += f", {len(values)} distinct" + (f", {label}: {' | '.join(shown)}{more}" if shown else "")
            signals.append(text + ")")
        lines.append("  signals: " + "; ".join(signals))
        lines.append(f"  sandbox file: tables/{self.table_slug(dataset_id)}.parquet "
                     f"(columns: {', '.join(map(str, wide.columns))})")
        lines += self._sample_lines(wide, privacy)
        return "\n".join(lines)

    def _describe_doc(self, doc: DocumentRecord, privacy: Privacy) -> str:
        head = {"pdf": "[pdf document]", "text": "[text document]", "table": "[attached table]", "json": "[attached json]"}[doc.kind]
        lines = [f"{head} doc_id: {self.doc_alias(doc.doc_id, privacy)}",
                 f"  file: {file_label(doc.filename, privacy)} | department: {doc.department or 'not stated'}"
                 + (f" | {doc.page_count} page(s)" if doc.kind in ("pdf", "text") else "")]
        if doc.kind in ("pdf", "text"):
            if privacy == "full":   # document text (a title may be its first line) only at 'full'
                if doc.title:
                    lines.append(f"  title: {doc.title}")
                if doc.preview:
                    lines.append(f"  starts: {' '.join(doc.preview[:SNIPPET_CHARS].split())}")
            if doc.kind == "text":
                lines.append(f"  sandbox file: files/{self._staged_name(doc, privacy)}")
            return "\n".join(lines)
        lines.append(f"  sandbox file: files/{self._staged_name(doc, privacy)}")
        if doc.json_summary:
            # keys of a JSON object can be data (customer names), so below 'full' only its first sentence
            summary = doc.json_summary if privacy == "full" else re.match(r"[^.]*\.?", doc.json_summary)[0]
            lines.append(f"  structure: {summary}")
        for table in doc.tables:
            where = f"sheet '{table.sheet}', " if table.sheet else ""
            lines.append(f"  table: {where}{table.n_rows:,} rows, {len(table.columns)} columns")
            for col in table.columns:
                counts = f"{col.n_missing} missing" + (f", {col.n_empty} empty" if col.n_empty else "")
                counts += f", {col.n_distinct} distinct" + (" items" if col.dtype == "list" else "") \
                    if col.n_distinct is not None else ""
                if col.values and privacy == "full":     # the complete set of values, not a sample
                    shown = f" values: {' | '.join(col.values)}"
                else:
                    examples = _masked(col.examples, privacy)
                    shown = f" e.g. {' | '.join(examples)}" if examples else ""
                lines.append(f"    - {col.name} ({col.dtype}, {counts}){shown}")
        return "\n".join(lines)

    @staticmethod
    def _sample_lines(wide: pd.DataFrame, privacy: Privacy) -> list[str]:
        if privacy == "schema" or wide.empty:
            return []
        picks = wide.iloc[[round(i * (len(wide) - 1) / max(1, SAMPLE_ROWS - 1)) for i in range(min(SAMPLE_ROWS, len(wide)))]]
        rows = []
        for _, row in picks.iterrows():
            cells = ["" if pd.isna(v) else (f"{v:%Y-%m-%d %H:%M}" if isinstance(v, pd.Timestamp) else str(v)) for v in row]
            rows.append(", ".join(shape(c) if privacy == "masked" else c for c in cells))
        return [f"  sample rows ({'shapes only' if privacy == 'masked' else 'values'}):"] + [f"    {r}" for r in rows]

    # --- staging for the sandbox ------------------------------------------------------------------------

    def doc_alias(self, doc_id: str, privacy: Privacy) -> str:
        """The id a model sees for a document: the doc_id at 'full', else doc1, doc2, ... in selection order."""
        return doc_id if privacy == "full" else f"doc{self.doc_ids.index(doc_id) + 1}"

    def doc_aliases(self, privacy: Privacy) -> dict[str, str]:
        return {doc_id: self.doc_alias(doc_id, privacy) for doc_id in self.doc_ids}

    def resolve_doc(self, name: str, privacy: Privacy) -> str:
        """A document id as a model wrote it back to the doc_id (an unknown name is returned unchanged)."""
        if privacy == "full":
            return name
        return {alias: doc_id for doc_id, alias in self.doc_aliases(privacy).items()}.get(name.strip(), name)

    def staged_path(self, doc_id: str, privacy: Privacy = "full") -> str:
        """The path an attached file or text document has in DATA_DIR (e.g. files/doc2.md below 'full')."""
        return f"files/{self._staged_name(self.docs[doc_id], privacy)}"

    def _staged_name(self, doc: DocumentRecord, privacy: Privacy = "full") -> str:
        if privacy != "full":      # the original name is not sent below 'full', and the code needs the path
            return self.doc_alias(doc.doc_id, privacy) + Path(doc.filename).suffix.lower()
        clashes = [d for d in self.docs.values() if d.filename == doc.filename]
        return doc.filename if len(clashes) <= 1 else f"{_slug(doc.doc_id)}__{doc.filename}"

    def stage(self, data_dir: Path, dataset_ids: list[str] | None = None, doc_ids: list[str] | None = None,
              privacy: Privacy = "full") -> DataManifest:
        """Write read-only copies of the sources into `data_dir` and return (and save) the manifest."""
        data_dir = Path(data_dir)
        (data_dir / "tables").mkdir(parents=True, exist_ok=True)
        (data_dir / "files").mkdir(parents=True, exist_ok=True)
        staged: list[StagedTable] = []
        for dataset_id in dataset_ids if dataset_ids is not None else self.dataset_ids:
            wide = self.wide_table(dataset_id)
            rel = f"tables/{self.table_slug(dataset_id)}.parquet"
            _write_read_only(data_dir / rel, lambda p: wide.to_parquet(p, index=False))
            data = self.dataset(dataset_id)
            staged.append(StagedTable(
                path=rel, source_id=dataset_id, kind="timenet",
                source_label=f"{self.department(dataset_id) or 'Data'} · {Path(self.source_file(dataset_id)).name}",
                description=self.infos[dataset_id].name,
                table=TableInfo(n_rows=len(wide), columns=column_info(wide, data.units)),
                record_labels=list(data.records),
                time_start=None if wide.empty else wide["time"].min().isoformat(),
                time_end=None if wide.empty else wide["time"].max().isoformat()))
        for doc_id in doc_ids if doc_ids is not None else self.doc_ids:
            doc = self.docs[doc_id]
            if doc.kind == "pdf":
                continue          # document facts reach the code through extracted_facts.json
            rel = f"files/{self._staged_name(doc, privacy)}"
            source = self.store.path(doc_id)
            _write_read_only(data_dir / rel, lambda p: shutil.copyfile(source, p))
            staged.append(StagedTable(path=rel, source_id=doc_id, kind=doc.kind,
                                      source_label=f"{doc.department or 'Docs'} · {doc.filename}",
                                      description=doc.json_summary or doc.preview[:200],
                                      table=doc.tables[0] if len(doc.tables) == 1 else None))
        manifest = DataManifest(data_dir=str(data_dir), tables=staged)
        # The script may read and print manifest.json, and what it prints reaches the verifier model: below 'full'
        # the saved copy says no more than the models are shown. The returned manifest keeps the real names.
        saved = manifest if privacy == "full" else _manifest_at(manifest, privacy, self.doc_aliases(privacy))
        _write_read_only(data_dir / "manifest.json",
                         lambda p: p.write_text(saved.model_dump_json(indent=1), encoding="utf-8"))
        return manifest


def _manifest_at(manifest: DataManifest, privacy: Privacy, aliases: dict[str, str]) -> DataManifest:
    tables = []
    for t in manifest.tables:
        department, _, filename = t.source_label.partition(" · ")
        table = t.table
        if table is not None:
            table = table.model_copy(update={"columns": [c.model_copy(update={"examples": _masked(c.examples, privacy),
                                                                              "values": _masked(c.values, privacy)})
                                                         for c in table.columns]})
        tables.append(t.model_copy(update={
            "source_id": aliases.get(t.source_id, t.source_id),
            "source_label": f"{department} · {file_label(filename, privacy)}" if filename else t.source_label,
            "description": "", "table": table,
            "record_labels": [] if privacy == "schema" else t.record_labels}))
    return manifest.model_copy(update={"tables": tables})


def _write_read_only(path: Path, write) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.chmod(stat.S_IWRITE | stat.S_IREAD)
        path.unlink()
    write(path)
    path.chmod(stat.S_IREAD)


def manifest_text(manifest: DataManifest, privacy: Privacy = "full", aliases: dict[str, str] | None = None) -> str:
    """The staged files as Agent 3 sees them: exact paths under DATA_DIR and their columns (the code needs the
    paths; below 'full' the original file names are shown only as their type, and at 'schema' no record labels).
    `aliases`: source id -> the id the model knows it by (Workspace.doc_aliases)."""
    lines = ["Files in DATA_DIR (read-only):"]
    for t in manifest.tables:
        department, _, filename = t.source_label.partition(" · ")
        label = f"{department} · {file_label(filename, privacy)}" if filename else t.source_label
        source_id = (aliases or {}).get(t.source_id, t.source_id)
        line = f"- DATA_DIR / {json.dumps(t.path)}  [{t.kind}] {label} (source id {source_id})"
        if t.record_labels and privacy != "schema":
            line += f"; records in column 'record': {', '.join(t.record_labels)}"
        if t.time_start:
            line += f"; time {t.time_start[:16]} to {(t.time_end or '')[:16]}"
        lines.append(line)
        if t.table is not None:
            cols = ", ".join(f"{c.name}:{c.dtype}" + (f" [{c.unit}]" if c.unit else "") for c in t.table.columns)
            lines.append(f"    {t.table.n_rows:,} rows; columns {cols}")
    lines.append(f"- DATA_DIR / {json.dumps(manifest.facts_file)}  document facts (also in the FACTS global)")
    return "\n".join(lines)
