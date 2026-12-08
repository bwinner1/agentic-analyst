from __future__ import annotations

import base64
import json
from pathlib import Path

import pandas as pd
import pymupdf
import pytest
from fpdf import FPDF

from analyst_agents.documents import DocumentStore
from analyst_agents.exporter import evidence_pack_html, evidence_pack_pdf, write_evidence_pack
from analyst_agents.schemas import AnalystResponse, AuditRecord, ExtractedFact, VerifiedClaim


def _make_pdf(path: Path, title: str | None = None) -> None:
    pdf = FPDF()
    if title:
        pdf.set_title(title)
    for text in ("Supplier specification", "Continuous limit: 85 degrees C."):
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.cell(text=text)
    pdf.output(path)


def test_pdf_storage_and_rendering(tmp_path: Path) -> None:
    source = tmp_path / "Spec 402.pdf"
    _make_pdf(source, "S-402 datasheet")
    store = DocumentStore(tmp_path / "store")
    record = store.add_file(source, department="Quality & Safety")
    assert record.doc_id == "quality_safety/spec_402"
    assert record.title == "S-402 datasheet"
    assert record.page_count == 2
    assert (store.root / "index" / "quality_safety__spec_402.json").is_file()
    assert store.path(record.doc_id) == store.root / "files" / record.sha256[:16] / source.name
    assert store.path(record.doc_id).read_bytes() == source.read_bytes()
    with pymupdf.open(source) as pdf:
        assert store.page_text(record.doc_id, 2) == pdf[1].get_text("text")
    assert store.render_page_png(record.doc_id, 1).startswith(b"\x89PNG")
    pages = store.render_pages_b64(record.doc_id, [0, 2, 3, 1], dpi=72, max_pages=1)
    assert len(pages) == 1
    assert base64.b64decode(pages[0]) == store.render_page_png(record.doc_id, 2, dpi=72)
    with pytest.raises(IndexError):
        store.page_text(record.doc_id, 0)
    with pytest.raises(IndexError):
        store.render_page_png(record.doc_id, 3)

    untitled = tmp_path / "Untitled.pdf"
    _make_pdf(untitled)
    assert store.add_file(untitled).title == "Supplier specification"


def test_markdown_pages_and_title_override(tmp_path: Path) -> None:
    source = tmp_path / "notes.md"
    sections = [f"## Section {number}\n\n" + ("A complete paragraph. " * 85).strip() + "\n\n" for number in range(5)]
    content = "".join(sections)
    source.write_text(content, encoding="utf-8")
    store = DocumentStore(tmp_path / "store")
    record = store.add_file(source, title="Shift notes")
    assert record.title == "Shift notes"
    assert record.page_count >= 3
    assert "".join(record.pages) == content
    assert all(len(page) <= 4000 and page.startswith("## Section") for page in record.pages)
    assert record.preview == content[:300]
    with pytest.raises(ValueError, match="not a PDF"):
        store.render_page_png(record.doc_id, 1)

    latin = tmp_path / "legacy.txt"
    latin.write_bytes("Café\n\n".encode("latin-1") + b"z" * 8000)
    legacy = store.add_file(latin)
    assert "".join(legacy.pages) == "Café\n\n" + "z" * 8000
    assert all(len(page) <= 4000 for page in legacy.pages)


def test_table_and_json_structure(tmp_path: Path) -> None:
    store = DocumentStore(tmp_path / "store")
    table = tmp_path / "readings.csv"
    table.write_text("identifier;temperature;state\n1;19.5;ok\n2;;ok\n3;25.0;alert\n", encoding="utf-8")
    record = store.add_file(table)
    sheet, = record.tables
    assert (sheet.sheet, sheet.n_rows) == (None, 3)
    assert record.preview == "CSV table · 3 rows · 3 columns"
    assert [column.name for column in sheet.columns] == ["identifier", "temperature", "state"]
    assert sheet.columns[0].dtype == "int64"
    assert sheet.columns[1].n_missing == 1
    assert sheet.columns[2].examples == ["ok", "alert"]

    data = tmp_path / "accounts.json"
    data.write_text(json.dumps([{"ID": 1, "account_type": ["credit"]}, {"ID": 2, "account_type": ["debit"]}]),
                    encoding="utf-8")
    record = store.add_file(data)
    assert record.preview == record.json_summary
    assert "A list of 2 objects" in record.json_summary
    assert "ID (int)" in record.json_summary and "account_type (list of str)" in record.json_summary
    sheet, = record.tables
    assert sheet.n_rows == 2 and sheet.columns[1].dtype == "list"
    assert sheet.columns[1].examples == ["['credit']", "['debit']"]

    jsonl = tmp_path / "events.jsonl"
    jsonl.write_text('{"event": "start"}\n\n{"event": "end"}\n', encoding="utf-8")
    assert store.add_file(jsonl).tables[0].n_rows == 2
    data.write_text('{"first": {"ID": 1}, "second": {"ID": 2}}', encoding="utf-8")
    assert "first (dict), second (dict)" in store.add_file(data).json_summary


def test_excel_sheets_and_tsv(tmp_path: Path) -> None:
    store = DocumentStore(tmp_path / "store")
    workbook = tmp_path / "work_orders.xlsx"
    with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
        pd.DataFrame({"order": [1, 2]}).to_excel(writer, index=False, sheet_name="Active")
        pd.DataFrame({"order": [3]}).to_excel(writer, index=False, sheet_name="Closed")
    tables = store.add_file(workbook).tables
    assert [(table.sheet, table.n_rows) for table in tables] == [("Active", 2), ("Closed", 1)]
    tsv = tmp_path / "measurements.tsv"
    tsv.write_text("x\ty\n1\t2\n", encoding="utf-8")
    assert [column.name for column in store.add_file(tsv).tables[0].columns] == ["x", "y"]


def test_deduplication_and_removal(tmp_path: Path) -> None:
    store = DocumentStore(tmp_path / "store")
    source = tmp_path / "limit.txt"
    source.write_text("Original", encoding="utf-8")
    record = store.add_file(source)
    original_path = store.path(record.doc_id)
    original_mtime = original_path.stat().st_mtime_ns
    assert store.add_file(source, title="Another title") == record
    assert store.path(record.doc_id).stat().st_mtime_ns == original_mtime
    assert store.list() == [record]
    shared = store.add_file(source, department="Quality")
    assert store.path(shared.doc_id) == original_path

    source.write_text("Amended", encoding="utf-8")
    amended = store.add_file(source)
    assert amended.doc_id == "docs/limit_2"
    assert store.add_file(source) == amended
    (store.root / "index" / "broken.json").write_text("{", encoding="utf-8")
    assert store.list() == [record, amended, shared]
    assert DocumentStore(store.root).get(amended.doc_id) == amended
    store.remove(record.doc_id)
    with pytest.raises(KeyError):
        store.get(record.doc_id)
    assert original_path.is_file()
    store.remove(shared.doc_id)
    assert not original_path.parent.exists()
    assert store.list() == [amended]


def _answer() -> AnalystResponse:
    audit = AuditRecord(run_id="run-1", timestamp_utc="2026-09-14T06:00:00Z", question="Was S-402 overloaded?",
                        backend="local", is_local_inference=True, privacy_level="full", status="answered",
                        verdict_badge="CLAIM REJECTED", total_duration_sec=12.34, stage_timings=[], prompt_tokens=20,
                        completion_tokens=10, code_retries=0, verifier_loops=1, claims_total=1, claims_passed=1,
                        traceability_rate=1, external_network_calls=0, sources_used=["supplier.pdf"],
                        est_local_cost_chf=3.22)
    claim = VerifiedClaim(label="Recorded peak <S-402>", shown_value="71.4 °C", computed_value="71.4", passed=True,
                          source_file="sensor.parquet", reference="analysis.py:L3", kind="code_computed")
    fact = ExtractedFact(key="limit", value="85 °C", numeric_value=85, unit="°C",
                         verbatim_quote="“Continuous duty ≤ 85 °C” — ISO ✓", source_file="supplier.pdf", page_number=2)
    return AnalystResponse(status="answered", verdict_badge="CLAIM REJECTED", verdict_title="Supplier claim rejected",
                           summary_markdown="Peak **71.4 °C** < 85 °C. 正常.", recommended_action="Close the claim.",
                           claims=[claim], extracted_facts=[fact], generated_code="save_values({'peak': 71.4})",
                           audit=audit)


def test_evidence_pack_standalone_and_deterministic(tmp_path: Path) -> None:
    chart = tmp_path / "chart.png"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=480, height=180)
        page.insert_text((42, 20), "Recorded temperature (degrees C)")
        page.draw_polyline([(42, 32), (42, 150), (450, 150)], color=(.2, .3, .4))
        page.draw_polyline([(42, 131), (170, 106), (300, 110), (450, 60)], color=(.1, .4, .6), width=2)
        chart.write_bytes(page.get_pixmap().tobytes("png"))
    response = _answer().model_copy(update={"chart_path": str(chart)})
    question = "Was S-402 overloaded? <script>alert(1)</script>"
    html = evidence_pack_html(response, question)
    assert "CLAIM REJECTED" in html and 'class="verdict positive"' in html
    assert "<strong>71.4 °C</strong> &lt; 85 °C" in html
    assert "Recorded peak &lt;S-402&gt;" in html and "sensor.parquet" in html
    assert "Continuous duty ≤ 85 °C" in html and "supplier.pdf, page 2" in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "https://" not in html and "http://" not in html
    assert f'data:image/png;base64,{base64.b64encode(chart.read_bytes()).decode("ascii")}' in html

    payload = evidence_pack_pdf(response, question)
    assert payload.startswith(b"%PDF")
    assert payload == evidence_pack_pdf(response, question)
    with pymupdf.open(stream=payload, filetype="pdf") as pdf:
        text = "\n".join(page.get_text() for page in pdf)
        assert "CLAIM REJECTED" in text and "71.4 °C" in text
        assert '"Continuous duty <= 85 °C" - ISO OK' in text
        assert "supplier.pdf, page 2" in text and "12.34 s" in text
        assert "save_values({'peak': 71.4})" in text
        assert any(page.get_images() for page in pdf)
        assert pdf.metadata["creationDate"].startswith("D:20260914060000")

    written_html, written_pdf = write_evidence_pack(response, question, tmp_path / "pack")
    assert written_html.read_text(encoding="utf-8") == html
    assert written_pdf.read_bytes() == payload


@pytest.mark.parametrize("status", ["needs_analyst_review", "out_of_coverage", "declined", "needs_clarification"])
def test_evidence_pack_without_answer(status: str, tmp_path: Path) -> None:
    response = _answer().model_copy(update={"status": status, "verdict_badge": None, "summary_markdown": "",
                                            "recommended_action": None, "chart_path": str(tmp_path / "missing.png"),
                                            "clarification_question": "Which sensor?"})
    html = evidence_pack_html(response, "Question")
    assert 'class="verdict review"' in html
    assert status.replace("_", " ").upper() in html
    assert "Which sensor?" in html and "Fact check" not in html and "data:image" not in html
    with pymupdf.open(stream=evidence_pack_pdf(response, "Question"), filetype="pdf") as pdf:
        assert "Which sensor?" in pdf[0].get_text()


def test_a_long_computed_value_does_not_break_the_evidence_pack(tmp_path):
    from analyst_agents.exporter import _short
    assert len(_short("x" * 5000)) == 160 and _short("71.4") == "71.4"
