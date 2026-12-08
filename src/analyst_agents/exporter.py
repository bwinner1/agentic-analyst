"""Write a self-contained record of the answer, its evidence, and the analysis run."""

from __future__ import annotations

import base64
import io
import re
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from fpdf import FPDF, FontFace

from .schemas import AnalystResponse

_TITLE = "Evidence Pack"
_CLAIM_HEADERS = ("Claim", "Shown value", "Computed value", "Check", "Source file", "Reference")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_LATIN1 = str.maketrans({
    "—": "-", "–": "-", "≤": "<=", "≥": ">=", "✓": "OK", "✗": "X", "×": "x",
    "“": '"', "”": '"', "‘": "'", "’": "'", "\u00a0": " ",
})
_BANNER = {"positive": (20, 91, 64), "negative": (148, 38, 46), "review": (119, 74, 13)}

_CSS = """
    :root { color-scheme: light; font: 16px/1.55 system-ui, sans-serif; color: #162538; background: #eef2f6; }
    body { margin: 0; }
    main { max-width: 1020px; margin: 2rem auto; padding: clamp(1.1rem, 4vw, 3rem); background: #fff; }
    h1, h2, p, figure { margin: 0; }
    h1 { font-size: 1.85rem; }
    h2 { margin-bottom: .55rem; font-size: 1.2rem; }
    section, footer { margin-top: 1.75rem; }
    .question { margin-top: .35rem; color: #3d5168; }
    .verdict { margin-top: 1.25rem; padding: 1.15rem 1.35rem; color: white; border-radius: .35rem; }
    .verdict.positive { background: #145b40; }
    .verdict.negative { background: #94262e; }
    .verdict.review { background: #774a0d; }
    .verdict h2 { margin: .2rem 0 0; font-size: 1.7rem; line-height: 1.25; }
    .badge, dt { font-weight: 700; font-size: .78rem; letter-spacing: .04em; }
    .text { white-space: pre-wrap; overflow-wrap: anywhere; }
    .chart { display: block; max-width: 100%; max-height: 540px; object-fit: contain; }
    .table { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: .88rem; }
    th, td { padding: .55rem .6rem; border-bottom: 1px solid #ccd7e3; text-align: left; vertical-align: top; }
    th { background: #edf2f8; }
    td { overflow-wrap: anywhere; }
    blockquote { margin: .75rem 0; border-left: 3px solid #829ab2; padding-left: .9rem; }
    figcaption { margin-top: .2rem; color: #3d5168; font-size: .88rem; }
    footer { border-top: 1px solid #ccd7e3; padding-top: 1rem; }
    dl { display: flex; flex-wrap: wrap; gap: .65rem 1.75rem; margin: 0; }
    dd { margin: 0; }
    pre { padding: 1rem; background: #edf2f8; white-space: pre-wrap; overflow-wrap: anywhere; }
    @media print { body, main { background: white; margin: 0; } main { max-width: none; padding: 0; }
      .verdict, th { print-color-adjust: exact; } tr, figure { break-inside: avoid; } }
"""


def _verdict(response: AnalystResponse) -> tuple[str, str]:
    badge = response.verdict_badge or response.status.replace("_", " ").upper()
    label = badge.strip().upper().replace("_", " ")
    if response.status != "answered" or label in {"INCONCLUSIVE", "OUT OF COVERAGE", "NEEDS ANALYST REVIEW"}:
        return badge, "review"
    if label in {"SPEC EXCEEDED", "CLAIM CONFIRMED"}:
        return badge, "negative"
    return badge, "positive"


def _summary(response: AnalystResponse) -> str:
    return response.summary_markdown or response.clarification_question or ""


def _chart(response: AnalystResponse) -> bytes | None:
    if response.status == "answered" and response.chart_path:
        path = Path(response.chart_path)
        if path.is_file():
            return path.read_bytes()
    return None


def _claims(response: AnalystResponse) -> list[tuple[str, ...]]:
    if response.status != "answered":
        return []
    return [tuple(_short(cell) for cell in (claim.label, claim.shown_value, claim.computed_value,
                                            "Pass" if claim.passed else "Fail", claim.source_file, claim.reference))
            for claim in response.claims]


def _short(text: str, limit: int = 160) -> str:
    """A table cell short enough for one PDF page row; the full value stays in trace.json."""
    text = str(text)
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def _quote_source(filename: str, page: int) -> str:
    return f"{filename}, page {page}"


def _kpis(response: AnalystResponse) -> list[tuple[str, str]]:
    audit = response.audit
    if audit.is_local_inference:
        cost_label, cost = "Est. cost", f"CHF {audit.est_local_cost_chf:,.2f} (local, business-plan estimate)"
    elif audit.api_cost_usd is not None:
        cost_label, cost = "API cost", f"USD {audit.api_cost_usd:,.4f} (cloud, tokens at list price)"
    else:
        cost_label, cost = "API cost", "n/a (cloud model without a known price)"
    return [
        ("Elapsed time", f"{audit.total_duration_sec:,.2f} s"),
        ("Claims verified", f"{audit.claims_passed:,} / {audit.claims_total:,}"),
        ("External calls", f"{audit.external_network_calls:,}"),
        ("Inference", "Local" if audit.is_local_inference else "Cloud"),
        (cost_label, cost),
    ]


def evidence_pack_html(response: AnalystResponse, question: str) -> str:
    badge, tone = _verdict(response)
    parts = [
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{_TITLE}</title>'
        f'<style>{_CSS}</style></head><body><main><header><h1>{_TITLE}</h1>'
        f'<p class="question text">{escape(question)}</p></header>',
        f'<section class="verdict {tone}"><p class="badge">{escape(badge)}</p>'
        f'<h2>{escape(response.verdict_title)}</h2></section>',
    ]
    if summary := _summary(response):
        formatted = _BOLD.sub(r"<strong>\1</strong>", escape(summary))
        parts.append(f'<section><h2>Summary</h2><p class="text">{formatted}</p></section>')
    if response.recommended_action:
        parts.append(f'<section><h2>Recommended action</h2>'
                     f'<p class="text">{escape(response.recommended_action)}</p></section>')
    if chart := _chart(response):
        payload = base64.b64encode(chart).decode("ascii")
        parts.append(f'<section><h2>Chart</h2><img class="chart" alt="Analysis results" '
                     f'src="data:image/png;base64,{payload}"></section>')
    if claims := _claims(response):
        headings = "".join(f'<th scope="col">{heading}</th>' for heading in _CLAIM_HEADERS)
        rows = ["<tr>" + "".join(f"<td>{escape(value)}</td>" for value in row) + "</tr>" for row in claims]
        parts.append(f'<section><h2>Fact check</h2><div class="table"><table><thead><tr>{headings}</tr></thead>'
                     f'<tbody>{"".join(rows)}</tbody></table></div></section>')
    if response.extracted_facts:
        parts.append("<section><h2>Document quotes</h2>")
        for fact in response.extracted_facts:
            source = escape(_quote_source(fact.source_file, fact.page_number))
            parts.append(f'<figure><blockquote class="text">{escape(fact.verbatim_quote)}</blockquote>'
                         f'<figcaption>{source}</figcaption></figure>')
        parts.append("</section>")
    metrics = "".join(f"<div><dt>{label}</dt><dd>{escape(value)}</dd></div>" for label, value in _kpis(response))
    parts.append(f"<footer><dl>{metrics}</dl></footer>")
    if response.generated_code:
        parts.append(f"<section><h2>Appendix · Python analysis</h2>"
                     f"<pre><code>{escape(response.generated_code)}</code></pre></section>")
    parts.append("</main></body></html>")
    return "\n".join(parts)


def _pdf_text(text: str) -> str:
    text = text.translate(_LATIN1).replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    return "".join(char if char == "\n" or char.isprintable() else "?" for char in text).encode(
        "latin-1", errors="replace").decode("latin-1")


def _creation_date(timestamp: str) -> datetime:
    try:
        date = datetime.fromisoformat(timestamp.removesuffix("Z") + ("+00:00" if timestamp.endswith("Z") else ""))
    except ValueError:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    return date.astimezone(timezone.utc) if date.tzinfo else date.replace(tzinfo=timezone.utc)


def evidence_pack_pdf(response: AnalystResponse, question: str) -> bytes:
    badge, tone = _verdict(response)
    pdf = FPDF()
    pdf.set_title(_TITLE)
    pdf.set_creation_date(_creation_date(response.audit.timestamp_utc))
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    pdf.set_text_color(22, 37, 56)

    def block(text: str, *, size: float = 10, style: str = "", font: str = "Helvetica", indent: int = 0,
              fill: bool = False) -> None:
        pdf.set_font(font, style=style, size=size)
        pdf.set_x(pdf.l_margin + indent)
        pdf.multi_cell(pdf.epw - indent, h=size * .46, text=_pdf_text(text), fill=fill,
                       new_x="LMARGIN", new_y="NEXT")

    def section(heading: str) -> None:
        if pdf.will_page_break(14):
            pdf.add_page()
        else:
            pdf.ln(5)
        block(heading, size=12, style="B")

    block(_TITLE, size=21, style="B")
    block(question, size=11)
    pdf.ln(5)
    pdf.set_fill_color(*_BANNER[tone])
    pdf.set_text_color(255, 255, 255)
    block(badge, size=10, style="B", fill=True)
    block(response.verdict_title, size=18, style="B", fill=True)
    pdf.set_fill_color(255, 255, 255)
    pdf.set_text_color(22, 37, 56)

    if summary := _summary(response):
        section("Summary")
        block(_BOLD.sub(r"\1", summary))
    if response.recommended_action:
        section("Recommended action")
        block(response.recommended_action)
    if chart := _chart(response):
        if pdf.will_page_break(83):
            pdf.add_page()
        section("Chart")
        pdf.image(io.BytesIO(chart), w=pdf.epw, h=70, keep_aspect_ratio=True)
    if claims := _claims(response):
        section("Fact check")
        pdf.set_font("Helvetica", size=8)
        header = FontFace(emphasis="BOLD", fill_color=(237, 242, 248))
        with pdf.table(col_widths=(26, 13, 14, 9, 23, 15), line_height=4, padding=1,
                       borders_layout="HORIZONTAL_LINES", headings_style=header) as table:
            table.row(_CLAIM_HEADERS)
            for row in claims:
                table.row([_pdf_text(value) for value in row])
    if response.extracted_facts:
        section("Document quotes")
        for fact in response.extracted_facts:
            block(fact.verbatim_quote, indent=3)
            block(_quote_source(fact.source_file, fact.page_number), size=8, style="I", indent=3)
            pdf.ln(2)
    pdf.ln(5)
    block("  |  ".join(f"{label}: {value}" for label, value in _kpis(response)), size=8, style="B")
    if response.generated_code:
        section("Appendix - Python analysis")
        block(response.generated_code, size=7, font="Courier")
    return bytes(pdf.output())


def write_evidence_pack(response: AnalystResponse, question: str, out_dir: Path) -> tuple[Path, Path]:
    html = evidence_pack_html(response, question)
    pdf = evidence_pack_pdf(response, question)
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path, pdf_path = out_dir / "evidence_pack.html", out_dir / "evidence_pack.pdf"
    html_path.write_text(html, encoding="utf-8")
    pdf_path.write_bytes(pdf)
    return html_path, pdf_path
