"""The discussion of a dataset: the chat under each dataset asks the analyst agents (src/analyst_agents).

Per question the agents plan, write Python that runs in an offline sandbox on the dataset, check every number in
the reply against what the code computed, and say so when they cannot answer (see docs/analyst-agents.md).
`respond()` returns the whole AnalystResponse, `answer()` only the reply as Markdown.

What else the agents could use, from timenet_import.catalog:
  list_datasets()            every imported dataset (id, name, description, licence, import record)
  load(dataset_id)           LoadedDataset: .records {label: DataFrame time x signal}, .long(), .units,
                             .record_metadata, .info.imported (intent, plan, findings, reasoning, privacy)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from timenet_import.catalog import LoadedDataset

if TYPE_CHECKING:
    from analyst_agents.config import AnalystSettings
    from analyst_agents.orchestrator import StatusCallback
    from analyst_agents.schemas import AnalystResponse

# Shown as buttons above the chat; a click asks the question.
SUGGESTIONS = ["What stands out in this data?", "Which period had the highest values?",
               "How did the values change over the last year?"]
NOT_ANSWERED = {
    "needs_analyst_review": "Needs analyst review",
    "needs_clarification": "One question first",
    "out_of_coverage": "Outside the data",
    "declined": "Question declined",
}


def respond(data: LoadedDataset, question: str, history: list[dict], *, settings: AnalystSettings | None = None,
            on_status: StatusCallback | None = None) -> AnalystResponse:
    """Ask the analyst agents about this dataset. `history` holds the earlier messages as
    {"role": "user" | "assistant", "content": text, "clarification": True if the agents asked a question back};
    the last six go along. Never raises for a model problem: the response's status says what happened."""
    from analyst_agents import orchestrator
    from analyst_agents.config import AnalystSettings
    from analyst_agents.workspace import Workspace

    registry = data.info.path.parents[2]          # <registry>/<org>/<name>/<version>
    workspace = Workspace([data.info.dataset_id], [], registry=registry)
    turns = []
    for m in history[-6:]:
        turns.append({"role": m["role"], "content": m["content"]})
        if m.get("clarification"):
            turns[-1]["clarification"] = True
    # At most one clarifying question per conversation, even when it was asked before the last six messages.
    asked_before = any(m.get("clarification") for m in history[:-6])
    return orchestrator.run_question(question, workspace, settings=settings or AnalystSettings.from_env(),
                                     history=turns, on_status=on_status, allow_clarification=not asked_before)


def reply_markdown(response: AnalystResponse) -> str:
    """The reply as the chat shows it: headline, summary, next step, and how many numbers were checked."""
    audit = response.audit
    headline = response.verdict_title.replace("**", "")
    if response.status != "answered":
        headline = f"{NOT_ANSWERED.get(response.status, response.status)}: {headline}"
    body = response.summary_markdown
    if response.status == "needs_clarification" and response.clarification_question:
        body = response.clarification_question
    parts = [f"**{headline}**", body]
    if response.recommended_action:
        parts.append(f"**Next step:** {response.recommended_action}")
    if response.status == "answered":
        parts.append(f"_{audit.total_duration_sec:.0f} s · {audit.claims_passed}/{audit.claims_total} numbers "
                     f"checked against the computed values_")
    else:                       # nothing shown to check: "0/0 numbers checked" would read like a result
        parts.append(f"_{audit.total_duration_sec:.0f} s_")
    return "\n\n".join(parts)


def answer(data: LoadedDataset, question: str, history: list[dict], *,
           settings: AnalystSettings | None = None) -> str:
    """The reply as Markdown (what the benchmark in evaluation/discuss scores)."""
    return reply_markdown(respond(data, question, history, settings=settings))


def signal_table(data: LoadedDataset) -> pd.DataFrame:
    """Per signal: how many records hold it, the period, how many values and how many are missing."""
    rows = []
    for signal in sorted({c for f in data.records.values() for c in f.columns}):
        frames = [f[signal] for f in data.records.values() if signal in f]
        values = pd.concat(frames)
        rows.append({"signal": signal, "unit": data.units.get(signal), "records": len(frames),
                     "from": values.index.min(), "to": values.index.max(), "values": int(values.notna().sum()),
                     "missing": int(values.isna().sum())})
    return pd.DataFrame(rows)
