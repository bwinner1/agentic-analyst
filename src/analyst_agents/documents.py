"""Store attached evidence and index its text and table structure locally."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
from bisect import bisect_right
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock

import pandas as pd
import pymupdf

from timenet_import.profile import detect_delimiter

from .config import docs_dir
from .schemas import ColumnInfo, DocumentRecord, SourceKind, TableInfo

_KINDS: dict[str, SourceKind] = {
    ".pdf": "pdf", ".txt": "text", ".md": "text", ".markdown": "text", ".rst": "text",
    ".csv": "table", ".tsv": "table", ".xlsx": "table", ".xlsm": "table", ".xls": "table",
    ".json": "json", ".jsonl": "json",
}
_PAGE_LIMIT = 4000
MAX_PROFILE_VALUES = 12       # a column with at most this many distinct values lists them all
PROFILE_VERSION = 1           # raise when _table changes: a table or JSON file added again is profiled anew
_BLANK_LINES = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)*")
_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)", re.MULTILINE)
_STORE_LOCK = RLock()
_RENDER_LOCK = RLock()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _text_pages(text: str) -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    headings = [match.start() for match in _HEADING.finditer(text)]
    boundaries = sorted({match.end() for match in _BLANK_LINES.finditer(text)} | set(headings))
    pages = []
    start = 0
    while len(text) - start > _PAGE_LIMIT:
        limit = start + _PAGE_LIMIT
        end = limit
        for positions in (headings, boundaries):
            index = bisect_right(positions, limit) - 1
            if index >= 0 and positions[index] > start:
                end = positions[index]
                break
        pages.append(text[start:end])
        start = end
    if start < len(text):
        pages.append(text[start:])
    return pages


def _table(frame: pd.DataFrame, sheet: str | None = None) -> TableInfo:
    columns = []
    for name, series in frame.items():
        dtype = str(series.dtype)
        values = series.dropna()
        is_list = dtype == "object" and any(isinstance(value, list) for value in values)
        if is_list:
            dtype = "list"
        try:
            examples = [str(value)[:80] for value in values.drop_duplicates().head(3)]
        except TypeError:
            unique = dict.fromkeys(str(value) for value in values)
            examples = [value[:80] for value in list(unique)[:3]]
        n_empty = sum(1 for value in values if (isinstance(value, (list, str)) and len(value) == 0))
        if is_list:
            items = (item for value in values for item in (value if isinstance(value, list) else [value]))
        else:
            try:
                items = iter(values.unique())       # hashing first: a large table is not turned into text cell by cell
            except TypeError:
                items = iter(values)
        # an empty text, like an empty list, is counted in n_empty and is not a value
        distinct = list(dict.fromkeys(str(item) for item in items if not (isinstance(item, str) and not item)))
        few = len(distinct) <= MAX_PROFILE_VALUES and all(len(value) <= 80 for value in distinct)
        columns.append(ColumnInfo(name=str(name), dtype=dtype, n_missing=len(series) - len(values),
                                  examples=examples, n_empty=n_empty, n_distinct=len(distinct),
                                  values=sorted(distinct) if few else []))
    return TableInfo(n_rows=len(frame), columns=columns, sheet=sheet)


def _read_tables(path: Path, suffix: str) -> tuple[list[TableInfo], str]:
    if suffix in {".csv", ".tsv"}:
        with path.open("rb") as stream:
            sample = stream.read(64 * 1024)
        delimiter = "\t" if suffix == ".tsv" else detect_delimiter(_decode(sample))[0]
        try:
            frame = pd.read_csv(path, sep=delimiter, encoding="utf-8-sig")
        except UnicodeDecodeError:
            frame = pd.read_csv(path, sep=delimiter, encoding="latin-1")
        except pd.errors.EmptyDataError:
            frame = pd.DataFrame()
        table = _table(frame)
        return [table], f"{suffix[1:].upper()} table · {table.n_rows:,} rows · {len(table.columns):,} columns"
    tables = [_table(frame, name) for name, frame in pd.read_excel(path, sheet_name=None, engine="calamine").items()]
    preview = f"Excel workbook · {len(tables):,} sheets · {sum(table.n_rows for table in tables):,} rows"
    return tables, preview


def _value_type(value: object) -> str:
    if isinstance(value, list) and value:
        types = dict.fromkeys(type(item).__name__ for item in value)
        return "list of " + " or ".join(types)
    return type(value).__name__


def _keys(objects: list[dict]) -> str:
    types_by_key: dict[str, dict[str, None]] = {}
    for obj in objects:
        for key, value in obj.items():
            types_by_key.setdefault(key, {})[_value_type(value)] = None
    parts = [f"{' '.join(key.split())} ({' or '.join(types)})" for key, types in types_by_key.items()]
    return " Keys: " + ", ".join(parts) + "." if parts else ""


def _read_json(path: Path, suffix: str) -> tuple[str, list[TableInfo]]:
    text = _decode(path.read_bytes())
    data = [json.loads(line) for line in text.split("\n") if line.strip()] if suffix == ".jsonl" else json.loads(text)
    if isinstance(data, list):
        if data and all(isinstance(value, dict) for value in data):
            return f"A list of {len(data):,} objects." + _keys(data), [_table(pd.DataFrame(data))]
        return f"A list of {len(data):,} items ({_value_type(data)}).", []
    if isinstance(data, dict):
        return f"An object with {len(data):,} keys." + _keys([data]), []
    if isinstance(data, str):
        return f"A string of {len(data):,} characters.", []
    return f"A JSON scalar ({_value_type(data)}).", []


class DocumentStore:
    def __init__(self, root: Path | None = None):
        self.root = (root if root is not None else docs_dir()).resolve()
        self._index = self.root / "index"

    def add_file(self, path: Path, *, department: str | None = None, title: str | None = None) -> DocumentRecord:
        path = Path(path)
        suffix = path.suffix.lower()
        if suffix not in _KINDS:
            raise ValueError(f"unsupported document suffix: {suffix or '(none)'}")
        kind = _KINDS[suffix]
        digest = _sha256(path)
        base_id = f"{_slug(department or 'docs')}/{_slug(path.stem)}"
        with _STORE_LOCK:
            doc_id = base_id
            number = 1
            while self._index_path(doc_id).exists():
                try:
                    existing = self.get(doc_id)
                except KeyError:
                    existing = None
                if existing is not None and existing.sha256 == digest:
                    if existing.kind not in ("table", "json") or existing.profile_version >= PROFILE_VERSION:
                        return existing
                    break       # the same file with an older profile: profile it again under the same id
                number += 1
                doc_id = f"{base_id}_{number}"

            pages: list[str] = []
            tables: list[TableInfo] = []
            summary = None
            if kind == "pdf":
                with _RENDER_LOCK, pymupdf.open(path) as pdf:     # after _STORE_LOCK: one order, no deadlock
                    pages = [page.get_text("text") for page in pdf]
                    if title is None:
                        metadata_title = ((pdf.metadata or {}).get("title") or "").strip()
                        title = metadata_title or next((line.strip() for page in pages for line in page.splitlines()
                                                        if line.strip()), None)
            elif kind == "text":
                pages = _text_pages(_decode(path.read_bytes()))
            if kind == "table":
                tables, preview = _read_tables(path, suffix)
            elif kind == "json":
                summary, tables = _read_json(path, suffix)
                preview = summary.splitlines()[0]
            else:
                preview = "\n".join(pages)[:300]

            stored_path = Path("files") / digest[:16] / path.name
            record = DocumentRecord(doc_id=doc_id, filename=path.name, department=department, kind=kind,
                                    title=title, page_count=len(pages), pages=pages, sha256=digest,
                                    size_bytes=path.stat().st_size, added_at=datetime.now(timezone.utc).isoformat(),
                                    stored_path=stored_path.as_posix(), preview=preview, tables=tables,
                                    json_summary=summary, profile_version=PROFILE_VERSION)
            self._store(path, record)
            return record

    def _store(self, path: Path, record: DocumentRecord) -> None:
        destination = self.root / record.stored_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        self._index.mkdir(parents=True, exist_ok=True)
        copied = False
        try:
            if not destination.exists():
                with TemporaryDirectory(dir=destination.parent) as directory:
                    temp_copy = Path(directory) / path.name
                    shutil.copyfile(path, temp_copy)
                    if _sha256(temp_copy) != record.sha256:
                        raise ValueError(f"document changed while it was being added: {path.name}")
                    temp_copy.replace(destination)
                    copied = True
            with TemporaryDirectory(dir=self._index) as directory:
                entry = Path(directory) / "entry.json"
                entry.write_text(record.model_dump_json(), encoding="utf-8")
                entry.replace(self._index_path(record.doc_id))
        except Exception:
            if copied:
                destination.unlink()
            raise

    def _index_path(self, doc_id: str) -> Path:
        name = doc_id.replace("/", "__")
        if re.fullmatch(r"[a-z0-9_]+", name) is None:
            raise KeyError(doc_id)
        return self._index / f"{name}.json"

    def _read_record(self, path: Path) -> DocumentRecord:
        try:
            record = DocumentRecord.model_validate_json(path.read_bytes())
            if self._index_path(record.doc_id) != path:
                raise ValueError("document ID does not match the index entry")
            relative = Path("files") / record.sha256[:16] / record.filename
            if (re.fullmatch(r"[0-9a-f]{64}", record.sha256) is None or Path(record.filename).name != record.filename
                    or Path(record.stored_path) != relative or (self.root / relative).resolve() != self.root / relative):
                raise ValueError("invalid document copy path")
            return record
        except (OSError, ValueError, KeyError) as exc:
            raise KeyError(path.stem) from exc

    def list(self) -> list[DocumentRecord]:
        records = []
        for path in self._index.glob("*.json"):
            try:
                records.append(self._read_record(path))
            except KeyError:
                continue
        return sorted(records, key=lambda record: record.doc_id)

    def get(self, doc_id: str) -> DocumentRecord:
        try:
            record = self._read_record(self._index_path(doc_id))
            if record.doc_id == doc_id:
                return record
        except KeyError:
            pass
        raise KeyError(doc_id)

    def path(self, doc_id: str) -> Path:
        return self.root / self.get(doc_id).stored_path

    def page_text(self, doc_id: str, page: int) -> str:
        pages = self.get(doc_id).pages
        if not 1 <= page <= len(pages):
            raise IndexError(f"page {page} is out of range")
        return pages[page - 1]

    def _pdf_path(self, doc_id: str) -> Path:
        record = self.get(doc_id)
        if record.kind != "pdf":
            raise ValueError(f"document {doc_id!r} is not a PDF")
        return self.root / record.stored_path

    # MuPDF is not thread-safe and documents are read in parallel: one rendering at a time (pages without a text
    # layer only, so this is rarely contended)
    def render_page_png(self, doc_id: str, page: int, dpi: int = 150) -> bytes:
        with _RENDER_LOCK, pymupdf.open(self._pdf_path(doc_id)) as pdf:
            if not 1 <= page <= len(pdf):
                raise IndexError(f"page {page} is out of range")
            return pdf[page - 1].get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72)).tobytes("png")

    def render_pages_b64(self, doc_id: str, pages: list[int], dpi: int = 150, max_pages: int = 4) -> list[str]:
        rendered = []
        with _RENDER_LOCK, pymupdf.open(self._pdf_path(doc_id)) as pdf:
            matrix = pymupdf.Matrix(dpi / 72, dpi / 72)
            for page in pages:
                if len(rendered) >= max_pages:
                    break
                if 1 <= page <= len(pdf):
                    png = pdf[page - 1].get_pixmap(matrix=matrix).tobytes("png")
                    rendered.append(base64.b64encode(png).decode("ascii"))
        return rendered

    def remove(self, doc_id: str) -> None:
        with _STORE_LOCK:
            stored = self.path(doc_id)
            self._index_path(doc_id).unlink()
            if not any(self.root / record.stored_path == stored for record in self.list()):
                stored.unlink(missing_ok=True)
                if stored.parent.exists() and not any(stored.parent.iterdir()):
                    stored.parent.rmdir()
                # the document's cached fact sheets (named by its content), unless another document has that content
                prefix, kept = stored.parent.name, {record.sha256 for record in self.list()}
                if re.fullmatch(r"[0-9a-f]{16}", prefix):
                    for sheet in (self.root / "fact_sheets").glob(f"{prefix}*.json"):
                        if sheet.name.split("_")[0] not in kept:
                            sheet.unlink(missing_ok=True)
