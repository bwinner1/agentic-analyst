"""The Workspace: what the agents see of the selected sources at each privacy level, and the read-only files
staged for the sandbox."""

import json
import os
import stat

import pytest

pytest.importorskip("timenet")
pytest.importorskip("pymupdf")

import pandas as pd  # noqa: E402

from analyst_agents.documents import DocumentStore  # noqa: E402
from analyst_agents.workspace import Workspace, manifest_text  # noqa: E402
from import_helpers import make_plan, signal, write_text  # noqa: E402
from timenet_import.convert import to_dataset, write_dataset  # noqa: E402
from timenet_import.dry_run import dry_run  # noqa: E402

LOG = "timestamp;sensor_id;temperature_c\n" + "".join(
    f"2026-09-01 {h:02d}:00:00;{s};{v:.1f}\n" for h in range(6) for s, v in (("S-401", 50 + h), ("S-402", 60 + h)))


@pytest.fixture
def ws(tmp_path):
    path = write_text(tmp_path, "sensor_logs.txt", LOG)
    plan = make_plan(layout={"delimiter": ";"}, entity_columns=["sensor_id"],
                     time={"columns": ["timestamp"], "frequency": "hourly"},
                     signals=[signal("temperature_c", "temperature_c", unit="degC")],
                     dataset={"dataset_id": "test/sensor-logs", "name": "Sensor logs", "description": "Two sensors."})
    report = dry_run(plan, path)
    assert report.ok, report.summary()
    registry = tmp_path / "registry"
    write_dataset(to_dataset(report), registry)
    store = DocumentStore(tmp_path / "docs")
    note = store.add_file(write_text(tmp_path, "shift_note.txt", "Shift note: secret customer Zeta Corp 4711 visited."),
                          department="Quality")
    table = store.add_file(write_text(tmp_path, "orders.csv", "order,cost\nA-1,10.5\nB-2,20.0\n"), department="Maintenance")
    return Workspace(["test/sensor-logs"], [note.doc_id, table.doc_id], registry=registry, store=store)


def test_wide_table_and_coverage(ws):
    wide = ws.wide_table("test/sensor-logs")
    assert list(wide.columns) == ["time", "record", "temperature_c"] and len(wide) == 12
    assert sorted(wide["record"].unique()) == ["S-401", "S-402"]
    start, end = ws.coverage()
    assert start == pd.Timestamp("2026-09-01 00:00") and end == pd.Timestamp("2026-09-01 05:00")


def test_catalog_respects_the_privacy_level(ws):
    full, masked, schema = (ws.describe_catalog(p) for p in ("full", "masked", "schema"))
    for text in (full, masked, schema):
        assert "test/sensor-logs" in text and "temperature_c" in text and "tables/sensor_logs.parquet" in text
    # document ids are built from file names: below 'full' they and the staged files go out as doc1, doc2
    assert "files/orders.csv" in full and f"doc_id: {ws.doc_ids[1]}" in full and "Two sensors." in full
    for text in (masked, schema):
        assert "files/doc2.csv" in text and "doc_id: doc1" in text and "doc_id: doc2" in text
        assert "orders" not in text and "shift_note" not in text and "Two sensors." not in text
    assert "60.0" in full and "Zeta Corp" in full and "A-1" in full and "S-402" in full
    # masked: values as shapes, record labels kept, no document text, file names only as their type
    assert "60.0" not in masked and "dd.d" in masked and "A-d" in masked and "A-1" not in masked
    assert "S-402" in masked and "Zeta Corp" not in masked and "file: a .txt file" in masked
    # schema: no values, shapes, record labels or document text
    assert "Zeta Corp" not in schema and "sample rows" not in schema and "A-1" not in schema
    assert "S-402" not in schema and "dd.d" not in schema and "2 (labels not shown" in schema


def test_stage_writes_read_only_files_and_a_manifest(ws, tmp_path):
    data_dir = tmp_path / "run" / "data"
    manifest = ws.stage(data_dir)
    parquet = data_dir / "tables" / "sensor_logs.parquet"
    assert pd.read_parquet(parquet)["temperature_c"].max() == 65.0
    assert (data_dir / "files" / "orders.csv").read_text() == "order,cost\nA-1,10.5\nB-2,20.0\n"
    assert not os.stat(parquet).st_mode & stat.S_IWRITE
    saved = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    assert [t["path"] for t in saved["tables"]] == [t.path for t in manifest.tables]
    assert manifest.tables[0].record_labels == ["S-401", "S-402"]
    text = manifest_text(manifest)
    assert 'DATA_DIR / "tables/sensor_logs.parquet"' in text and "temperature_c:float64" in text
    ws.stage(data_dir)   # staging again over read-only files works


def test_documents_are_staged_and_listed_under_aliases_below_full(ws, tmp_path):
    note, table = ws.doc_ids
    assert ws.doc_alias(table, "full") == table and ws.doc_aliases("masked") == {note: "doc1", table: "doc2"}
    assert ws.resolve_doc(" doc2 ", "schema") == table and ws.resolve_doc(table, "masked") == table
    assert ws.resolve_doc("doc2", "full") == "doc2"          # at 'full' the model sees and returns real ids
    data_dir = tmp_path / "data"
    manifest = ws.stage(data_dir, privacy="schema")
    assert (data_dir / "files" / "doc2.csv").read_text() == "order,cost\nA-1,10.5\nB-2,20.0\n"
    text = manifest_text(manifest, "schema", ws.doc_aliases("schema"))
    assert 'DATA_DIR / "files/doc2.csv"' in text and "(source id doc2)" in text and "Maintenance · a .csv file" in text
    assert "orders" not in text and table not in text
    # the script can print manifest.json, so the saved copy says no more than the models see
    saved = (data_dir / "manifest.json").read_text(encoding="utf-8")
    assert "orders" not in saved and table not in saved and "Zeta Corp" not in saved and "A-1" not in saved
    assert '"source_id": "doc2"' in saved.replace('":"', '": "') and "S-402" not in saved
    full = ws.stage(tmp_path / "full", privacy="full")
    assert "orders.csv" in (tmp_path / "full" / "manifest.json").read_text(encoding="utf-8")
    assert full.tables[-1].source_label == "Maintenance · orders.csv"      # the returned manifest keeps the names


def test_source_cards(ws):
    cards = {c.source_id: c for c in ws.source_cards()}
    assert cards["test/sensor-logs"].status == "TimeNet Ready" and cards["test/sensor-logs"].detail == "12 pts"
    assert {c.kind for c in cards.values()} == {"timenet", "text", "table"}


def test_strict_json_schema_is_flat_and_closed():
    import json

    from pydantic import Field

    from analyst_agents.schemas import DocExtractionResult, InvestigationPlan, Strict, VerifierOutput, strict_json_schema

    class Titled(Strict):
        title: str | None = Field(description="a field literally named title")

    assert strict_json_schema(Titled)["properties"]["title"]["type"] == ["string", "null"]
    for model in (InvestigationPlan, DocExtractionResult, VerifierOutput):
        schema = strict_json_schema(model)
        text = json.dumps(schema)
        assert "$ref" not in text and "$defs" not in text and "anyOf" not in text

        def objects(node):
            if isinstance(node, dict):
                if node.get("type") == "object":
                    yield node
                for value in node.values():
                    yield from objects(value)
            elif isinstance(node, list):
                for value in node:
                    yield from objects(value)

        for obj in objects(schema):
            assert obj["additionalProperties"] is False and obj["required"] == list(obj["properties"])
    badge = strict_json_schema(VerifierOutput)["properties"]["verdict_badge"]
    assert "CLAIM REJECTED" in badge["enum"]
