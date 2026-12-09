"""Agent 1 · Intake & Planner: a manager's plain question -> which sources, which document facts, which steps.

It sees the source catalog only (names, columns, units, periods, counts; values only as the privacy level
allows), never raw rows. It may ask one short clarifying question, when the catalog cannot settle it.
"""

from __future__ import annotations

from ..llm import LLMClient
from ..schemas import InvestigationPlan

SYSTEM = """You are Agent 1, the Intake & Investigation Planner of an offline data analyst for an industrial company.
A manager with no data training asks a question in plain words. You decide which of the company's sources answer it,
which facts must be read from documents, and the steps a Python script must follow. You never see raw data rows and
you never compute numbers: later agents compute every number with code and check it.

Rules:
- Use only dataset_id and doc_id values that appear in the catalog. Select every source the question needs and no other.
- A question that tests a claim (for example "the carrier says the shipment was late because of the storm - true?")
  needs the measurements, the limit, specification or promise from the relevant document, and the claim document itself. When it asks why something
  happened or tests a cause, also select the other evidence that could explain it (maintenance work, environment),
  and ask each selected specification document for all rated limits and operating conditions it states, not only
  the one the question names, so each possible cause can be compared with its limit.
- doc_tasks: one entry per pdf or text document whose facts are needed (limits, amounts, dates, claim numbers). Ask plain
  questions and give lower_snake_case target_keys that end in the unit when there is one (_c, _bar, _eur, _min, _days).
  Attached tables and JSON files are read by the code, so they get no doc_task, but select them in selected_documents.
- When the catalog lists INDEXED DOCUMENT FACTS, every fact of a selected document reaches the code: give that
  document a doc_task only for a fact its list does not hold. In analysis_steps name only the listed keys the
  question needs (the code sees all of them anyway).
- Keep the plan focused on what the question needs: at most 8 analysis_steps and at most 4 questions per document.
- analysis_steps: short, ordered, concrete steps that name the files' columns (from the catalog), the filters
  (entity, period), joins and aggregates. Include saving every number the answer needs and drawing one chart when the
  question is about measurements over time.
- Period: when the question names a period (a month, a date range, "in March"), set question_period_start and
  question_period_end as YYYY-MM-DD; take the year from the catalog's coverage when the question gives none. Else null,
  and the steps use all the data: no window of your own (a window around an event may be an extra view, not the
  basis of the answer).
- expected_verdict_type "out_of_coverage" only when the question asks about a period that none of the relevant
  datasets covers, or about a thing no source holds. Still fill the period and select the datasets it would need.
- needs_clarification: {clarification_rule}
"""

CLARIFY_ALLOWED = ("true only when the question is ambiguous in a way the catalog cannot settle (for example it "
                   "names a machine that matches two records). Then ask one short question. Never ask when one "
                   "reading is clearly the most sensible one: plan for it.")
CLARIFY_FORBIDDEN = ("always false: the person has already answered a question from you, so plan with the most "
                     "sensible reading.")


def history_messages(history: list[dict] | None, limit: int = 6, chars: int = 1500) -> list[dict]:
    """The last turns of the conversation, as chat messages (role user/assistant, text only)."""
    out = []
    for turn in (history or [])[-limit:]:
        role = turn.get("role")
        content = str(turn.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            out.append({"role": role, "content": content[:chars]})
    return out


def run(client: LLMClient, question: str, catalog: str, *, history: list[dict] | None = None,
        allow_clarification: bool = True, today: str | None = None) -> InvestigationPlan:
    system = SYSTEM.replace("{clarification_rule}", CLARIFY_ALLOWED if allow_clarification else CLARIFY_FORBIDDEN)
    prompt = (f"{catalog}\n\n" + (f"Today is {today}.\n" if today else "")
              + f"QUESTION: {question}\n\nReturn the investigation plan.")
    plan = client.structured(system, history_messages(history) + [{"role": "user", "content": prompt}],
                             InvestigationPlan)
    if not allow_clarification and plan.needs_clarification:
        plan = plan.model_copy(update={"needs_clarification": False, "clarification_question": None})
    return plan
