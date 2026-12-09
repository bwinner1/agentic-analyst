"""Contracts shared by every module of the analyst: what the agents return, what code checks, what is logged.

Two kinds of model live here:

- Model-facing (`Strict` subclasses): the JSON a model must return. They follow the rules every
  OpenAI-compatible server and local vLLM/Ollama/LM Studio accept in strict `json_schema` mode (ADR 0003):
  every field is required (a field that may be absent is `X | None`), choices are closed `Literal` lists,
  unknown keys are rejected, no type contains itself, no defaults, no length or range limits, no free-form
  dicts. Field descriptions are written for the model: they are part of the schema it sees.
- Internal (`Record` subclasses): built by code (sandbox, Check Gate, orchestrator), never parsed from a
  model, so they may have defaults and richer types.

Numbers shown to a person are never taken from a model: they come from the sandbox's
`computed_values.json` or from a document quote whose page was checked, and the Check Gate
(`agents/verifier.py`) proves it before anything is rendered (ADR 0001).
"""

from __future__ import annotations

import copy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Privacy = Literal["full", "masked", "schema"]
Status = Literal["answered", "needs_clarification", "out_of_coverage", "declined", "needs_analyst_review"]
VerdictType = Literal["binary_claim", "metric_lookup", "comparison", "root_cause", "out_of_coverage"]
SourceKind = Literal["timenet", "pdf", "text", "table", "json"]
VerdictBadge = Literal["CLAIM REJECTED", "CLAIM CONFIRMED", "SPEC EXCEEDED", "WITHIN SPEC", "ANSWERED",
                       "LIKELY CAUSE FOUND", "INCONCLUSIVE"]
AUDIT_CHECKS = ("entity", "units", "date_window", "data_loss", "verdict_logic")


class Strict(BaseModel):
    """Base of every model-facing schema: unknown keys are rejected (`additionalProperties: false`)."""

    model_config = ConfigDict(extra="forbid")


class Record(BaseModel):
    """Base of internal records: built by code, so defaults are fine; unknown keys still rejected."""

    model_config = ConfigDict(extra="forbid")


# --- Agent 1: Intake & Investigation Planner ------------------------------------------------------------

class DocExtractionTask(Strict):
    """One document Agent 2 must read, and what to pull out of it."""

    doc_id: str = Field(description="doc_id of a document listed in the catalog.")
    questions: list[str] = Field(description="Plain questions the document should answer, e.g. 'What is the maximum rated pressure?'.")
    target_keys: list[str] = Field(description="lower_snake_case keys for the facts wanted, e.g. 'rated_pressure_bar'.")


class InvestigationPlan(Strict):
    needs_clarification: bool = Field(description=(
        "true only if the question cannot be answered without asking the person one short question "
        "(e.g. which of two machines they mean). Never true when the catalog settles it."))
    clarification_question: str | None = Field(description="The one question to ask, when needs_clarification is true; else null.")
    selected_datasets: list[str] = Field(description="dataset_id of every time-series dataset needed (from the catalog).")
    selected_documents: list[str] = Field(description="doc_id of every document or attached file needed (from the catalog).")
    doc_tasks: list[DocExtractionTask] = Field(description=(
        "Documents (pdf or text) whose facts are needed, such as limits in a datasheet or amounts in a letter. "
        "Empty if no document facts are needed. Attached tables and JSON files are read by code, not here."))
    analysis_goal: str = Field(description="One sentence: what the code must compute to answer the question.")
    analysis_steps: list[str] = Field(description="Short ordered steps for the code (filter, join, aggregate, compare).")
    expected_verdict_type: VerdictType = Field(description=(
        "binary_claim: the question asks whether a statement is true. metric_lookup: one or a few numbers. "
        "comparison: compare entities or periods. root_cause: explain why something happened. "
        "out_of_coverage: the question asks about a period or thing the catalog does not hold."))
    question_period_start: str | None = Field(description=(
        "First day the question asks about, as YYYY-MM-DD, when it names a period (e.g. '2025-07-01' for "
        "'in July 2025'); null when it names none."))
    question_period_end: str | None = Field(description="Last day the question asks about, as YYYY-MM-DD; null when it names none.")


# --- Agent 2: Multimodal Document Extractor -------------------------------------------------------------

class ExtractedFact(Strict):
    key: str = Field(description="lower_snake_case name of the fact, e.g. 'rated_pressure_bar'.")
    value: str = Field(description="The value as the document writes it, e.g. '60.0' or 'EUR 4,200'.")
    numeric_value: float | None = Field(description="The number in the value, e.g. 60.0 or 4200; null if the fact is not a number.")
    unit: str | None = Field(description="Unit as written, e.g. '°C', 'bar', 'EUR', 'months'; null if none.")
    verbatim_quote: str = Field(description="The exact sentence or table row from the page that states the fact, copied character for character.")
    source_file: str = Field(description="The document's filename as given in the task, e.g. 'P100_pump_manual.pdf'.")
    page_number: int = Field(description="1-indexed page the quote is on.")


class DocExtractionResult(Strict):
    facts: list[ExtractedFact] = Field(description="Every fact asked for that the document states. Leave out what it does not state; never guess.")


# --- Agent 4: Dual Verifier & Synthesizer (model part) --------------------------------------------------

class AuditCheck(Strict):
    name: Literal["entity", "units", "date_window", "data_loss", "verdict_logic"] = Field(description=(
        "entity: the right sensor/machine/merchant was filtered. units: units are consistent (°C vs °F, "
        "minutes vs hours, cents vs whole currency units). date_window: the period computed matches the question. data_loss: no "
        "silent empty join or filter. verdict_logic: the conclusion follows from the computed numbers."))
    passed: bool
    note: str = Field(description="One short sentence: what was checked and found.")


class ClaimDraft(Strict):
    label: str = Field(description="What the number is, in plain words, e.g. 'Highest recorded pressure of pump P-100'.")
    shown_value: str = Field(description="The value as written in the summary, e.g. '42.5 bar'.")
    source_key: str = Field(description=(
        "Where the value comes from: a key of computed_values (e.g. 'peak_pressure_bar'), or 'fact:' plus the key "
        "of an extracted fact (e.g. 'fact:rated_pressure_bar')."))


class VerifierOutput(Strict):
    checks: list[AuditCheck] = Field(description="Exactly one entry for each of: entity, units, date_window, data_loss, verdict_logic.")
    audit_passed: bool = Field(description="true only if every check passed.")
    critique: str | None = Field(description="When a check failed: what the code must fix, precisely. Null when all passed.")
    verdict_badge: VerdictBadge = Field(description=(
        "Banner: CLAIM REJECTED / CLAIM CONFIRMED when the question tests a statement, SPEC EXCEEDED / WITHIN "
        "SPEC when it compares to a limit, LIKELY CAUSE FOUND for a root cause, ANSWERED for a number, "
        "INCONCLUSIVE when the data cannot settle it."))
    verdict_title: str = Field(description="3-8 word plain-English headline, e.g. 'YES - Rated Pressure Exceeded' or 'NO - Carrier Claim Rejected'.")
    summary_markdown: str = Field(description=(
        "3-4 short sentences for a non-technical manager. Bold every number (**42.5 bar**). Use only numbers "
        "from computed_values or extracted facts, rounded as shown there. No jargon (no DataFrame, SQL, join, code)."))
    recommended_action: str | None = Field(description="One concrete business next step, or null.")
    claims: list[ClaimDraft] = Field(description="One entry for every number in verdict_title, summary_markdown and recommended_action.")

    @field_validator("checks")
    @classmethod
    def _all_five_checks(cls, checks: list[AuditCheck]) -> list[AuditCheck]:
        """An audit without all five checks is a malformed reply: the client asks again in the same call, instead
        of the run spending a verify loop on it."""
        missing = [name for name in AUDIT_CHECKS if name not in {c.name for c in checks}]
        if missing:
            raise ValueError(f"checks must hold one entry for each of {', '.join(AUDIT_CHECKS)}; missing: "
                             f"{', '.join(missing)}")
        return checks


# --- Check Gate output and telemetry --------------------------------------------------------------------

class VerifiedClaim(Record):
    label: str                          # e.g. "Recorded peak temperature"
    shown_value: str                    # e.g. "71.4 °C"
    computed_value: str                 # e.g. "71.4" (what code computed or the page states)
    passed: bool
    source_file: str                    # e.g. "Production/sensor_S402_logs.txt" or a TimeNet dataset_id
    reference: str                      # e.g. "analysis.py:L18" or "page 2"
    kind: Literal["code_computed", "document_citation"]
    source_key: str = ""                # the computed_values key, or "fact:<key>"
    note: str = ""                      # why it failed, when it did


class StageTiming(Record):
    stage: str                          # plan | documents | analysis | verify | finalize
    duration_sec: float
    model_used: str
    reasoning_effort: str
    retries: int = 0


class AuditRecord(Record):
    run_id: str
    timestamp_utc: str
    question: str
    question_id: str | None = None
    backend: str
    is_local_inference: bool
    privacy_level: Privacy
    status: Status
    verdict_badge: str | None           # e.g. "CLAIM REJECTED", "SPEC EXCEEDED", "ANSWERED"
    total_duration_sec: float           # MANDATORY TIME KPI (time.perf_counter, whole run)
    stage_timings: list[StageTiming]
    prompt_tokens: int
    completion_tokens: int
    code_retries: int
    verifier_loops: int
    claims_total: int
    claims_passed: int
    traceability_rate: float            # claims with source_file and reference / max(1, claims_total)
    external_network_calls: int         # HTTP requests to a non-local host; 0 when every model is local
    sources_used: list[str]
    est_local_cost_chf: float           # business-plan estimate per answer (Tier 2, amortized)
    llm_calls: int = 0
    api_cost_usd: float | None = None   # token cost at the configured price, when the price is known
    models: dict[str, str] = Field(default_factory=dict)   # agent role -> "backend:model@effort"
    fact_sheets: bool | None = None    # documents read once for all their facts (None: a record from before them)
    gate_notes: list[str] = Field(default_factory=list)    # why a gate failed, per loop
    model_notes: list[str] = Field(default_factory=list)   # what a model server made the run change (format or
                                                           # effort stepped down, a reply cut off and retried)
    error: str | None = None


class AnalystResponse(Record):
    status: Status
    verdict_title: str                  # plain-English headline for the manager
    summary_markdown: str               # 3-5 sentences; every number in it passed the Check Gate
    recommended_action: str | None
    verdict_badge: str | None = None
    final_answer: str | None = None     # computed_values["final_answer"]: the direct answer, code-computed
    clarification_question: str | None = None
    claims: list[VerifiedClaim] = Field(default_factory=list)
    extracted_facts: list[ExtractedFact] = Field(default_factory=list)
    computed_values: dict[str, object] = Field(default_factory=dict)
    generated_code: str = ""
    chart_path: str | None = None
    plan: InvestigationPlan | None = None
    run_dir: str | None = None
    audit: AuditRecord


# --- Sources: documents, attached files, the staged data the sandbox reads ------------------------------

class ColumnInfo(Record):
    name: str
    dtype: str                          # "float64", "int64", "datetime64[ns]", "string", "bool", ...
    n_missing: int = 0
    examples: list[str] = Field(default_factory=list)   # up to 3 distinct values as text (privacy applied later)
    n_empty: int = 0                    # empty lists and empty strings (not missing: they may mean "any" or "none")
    n_distinct: int | None = None       # distinct values (for a list column: distinct items across its lists)
    values: list[str] = Field(default_factory=list)     # every distinct value when there are few (privacy applied later)
    unit: str | None = None


class TableInfo(Record):
    """Shape of a table: an attached CSV/Excel sheet, or a TimeNet dataset staged for the sandbox."""

    n_rows: int
    columns: list[ColumnInfo]
    sheet: str | None = None


class DocumentRecord(Record):
    """One source in the DocumentStore (`local_registry_docs/`): a PDF, a text note, or an attached file."""

    doc_id: str                         # "<department slug>/<file stem slug>", e.g. "quality/supplier_claim_letter"
    filename: str                       # original name, e.g. "supplier_claim_letter.pdf"
    department: str | None = None       # e.g. "Quality"
    kind: SourceKind                    # pdf | text (txt/md notes) | table (csv/xlsx) | json
    title: str | None = None
    page_count: int = 0                 # pdf pages; text docs are split into pages of at most ~4000 chars
    pages: list[str] = Field(default_factory=list)   # extracted text per page (1-indexed page = pages[i-1])
    sha256: str
    size_bytes: int
    added_at: str                       # ISO 8601 UTC
    stored_path: str                    # path of the stored copy, relative to the store root
    preview: str = ""                   # first ~300 chars of text, or a one-line table/json summary
    tables: list[TableInfo] = Field(default_factory=list)   # kind "table": one per sheet; kind "json": flattened if a list of objects
    json_summary: str | None = None     # kind "json": structure in one paragraph (top-level type, keys, lengths)
    profile_version: int = 0            # how `tables` was profiled; an older profile is rebuilt when the file is added again


class StagedTable(Record):
    """One file in the sandbox's DATA_DIR, as listed in DATA_DIR/manifest.json and shown to Agent 3."""

    path: str                           # relative to DATA_DIR, e.g. "tables/production_sensor_s402.parquet"
    source_id: str                      # TimeNet dataset_id or DocumentStore doc_id
    source_label: str                   # e.g. "Production · sensor_S402_logs.txt"
    kind: SourceKind
    description: str = ""
    table: TableInfo | None = None      # None for json/text files
    record_labels: list[str] = Field(default_factory=list)   # TimeNet records (e.g. sensor ids) in column "record"
    time_start: str | None = None       # ISO, TimeNet only
    time_end: str | None = None


class DataManifest(Record):
    data_dir: str
    tables: list[StagedTable]
    facts_file: str = "extracted_facts.json"


class SourceCard(Record):
    """A source as the UI's left pane lists it."""

    source_id: str
    kind: SourceKind
    label: str                          # e.g. "Supplier claim letter.pdf"
    department: str | None = None
    status: str                         # e.g. "TimeNet Ready", "PDF Indexed", "Attached"
    detail: str = ""                    # e.g. "1,273 pts" or "2 pages"


class SandboxResult(Record):
    success: bool
    computed_values: dict[str, object] = Field(default_factory=dict)
    stdout: str = ""
    stderr: str = ""
    chart_path: str | None = None
    duration_sec: float = 0.0
    code: str = ""
    error: str | None = None            # short reason when success is false: validation / timeout / exit code / missing output
    output_dir: str | None = None


# --- The schema a model is given ------------------------------------------------------------------------

_DROPPED_KEYWORDS = ("title", "default", "examples")
_UNSUPPORTED_KEYWORDS = ("pattern", "format", "minLength", "maxLength", "minimum", "maximum", "minItems",
                         "maxItems", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "uniqueItems",
                         "patternProperties", "allOf", "oneOf", "not", "if", "then", "else")


def strict_json_schema(model: type[Strict]) -> dict[str, Any]:
    """The JSON schema sent as `response_format`, in the flat form every strict decoder accepts:
    no `$defs`/`$ref` (nested models inlined), no titles or defaults, `["T", "null"]` instead of
    `anyOf` for optional values, every property required, `additionalProperties: false` everywhere.
    Raises ValueError if the model uses a keyword strict mode does not support."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = copy.deepcopy(defs[node["$ref"].rsplit("/", 1)[-1]])
            node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
        out = {key: ({name: walk(sub) for name, sub in value.items()} if key == "properties" else walk(value))
               for key, value in node.items() if key not in _DROPPED_KEYWORDS}
        options = out.get("anyOf")
        if options and len(options) == 2 and {"type": "null"} in options:
            other = next(option for option in options if option != {"type": "null"})
            if set(other) <= {"type", "enum"} and isinstance(other.get("type"), str):
                del out["anyOf"]
                out["type"] = [other["type"], "null"]
                if "enum" in other:
                    out["enum"] = [*other["enum"], None]
        bad = [key for key in _UNSUPPORTED_KEYWORDS if key in out]
        if bad:
            raise ValueError(f"{model.__name__}: strict mode does not support {bad}")
        if out.get("type") == "object" or "properties" in out:
            out["additionalProperties"] = False
            out["required"] = list(out.get("properties", {}))
        return out

    return walk(raw)
