"""Offline stand-ins for the analyst's models: a fake OpenAI-compatible server per agent, scripted replies,
and a private copy of the Sensor Hero Case (so tests never touch the developer's registry or the network).

The real `LLMClient` runs on top of the fake server, so mode handling, validation retries and the telemetry
(calls, tokens, external network calls) are exercised as they are in production."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from analyst_agents.config import AgentModelConfig, AnalystSettings
from analyst_agents.llm import LLMClient

LOCAL_URL = "http://127.0.0.1:11434/v1"
CLOUD_URL = "https://openrouter.ai/api/v1"
S402 = "hero/production-sensor-s402"
DATASHEET = "procurement/s402_sensor_datasheet"
CLAIM = "quality/supplier_claim_letter"


class FakeServer:
    """`client.chat.completions.create(**kwargs)`: replies from a list (in order) or a function of the request."""

    def __init__(self, replies):
        self.replies = replies
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append(kwargs)
        if callable(self.replies):
            content = self.replies(kwargs)
        else:
            if not self.replies:
                raise AssertionError("the fake model got more requests than scripted replies")
            content = self.replies.pop(0)
        if isinstance(content, Exception):
            raise content
        if not isinstance(content, str):
            content = json.dumps(content)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")],
                               usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20))

    def prompts(self) -> list[str]:
        """The text of the last user message of every request."""
        out = []
        for request in self.requests:
            content = request["messages"][-1]["content"]
            out.append(content if isinstance(content, str) else " ".join(b.get("text", "") for b in content))
        return out


class Script:
    """Replies per agent role; `factory` plugs fake servers into the orchestrator."""

    def __init__(self, **replies):
        self.servers = {role: FakeServer(r) for role, r in replies.items()}

    def factory(self, cfg: AgentModelConfig, meter) -> LLMClient:
        server = self.servers.setdefault(cfg.role, FakeServer([]))
        return LLMClient(cfg, meter, client=server)


def settings(tmp_path: Path, registry: Path, *, base_url: str = LOCAL_URL, privacy: str = "masked",
             fact_sheets: bool = False) -> AnalystSettings:
    """Fact sheets are off by default here: most tests script one Document Reader reply per doc_task;
    tests/test_analyst_fact_sheets.py turns them on."""
    efforts = {"planner": "low", "extractor": "low", "coder": "low", "verifier": "high"}
    agents = {role: AgentModelConfig(role=role, backend="local" if "127.0.0.1" in base_url else "openrouter",
                                     base_url=base_url, model="fake-model", effort=effort)
              for role, effort in efforts.items()}
    return AnalystSettings(privacy=privacy, agents=agents, registry=registry, runs_dir=tmp_path / "runs",
                           fact_sheets=fact_sheets,
                           audit_log=tmp_path / "logs" / "analysis_audit.jsonl")


def hero_workspace(root: Path):
    """The Sensor Hero Case generated and loaded into a private registry and document store under `root`."""
    from benchmarks.generate_sensor_case import generate, load_into_registries

    from analyst_agents.documents import DocumentStore
    from analyst_agents.workspace import Workspace

    files, registry, docs = root / "hero", root / "registry", root / "docs"
    generate(files)
    load_into_registries(files, registry=registry, docs_root=docs)
    return registry, Workspace.everything(registry=registry, store=DocumentStore(docs))


# --- the replies of a good Q01 run -----------------------------------------------------------------------

Q01 = "Supplier says the sensor broke because it was too hot. True?"

PLAN_Q01 = {
    "needs_clarification": False, "clarification_question": None,
    "selected_datasets": [S402], "selected_documents": [DATASHEET, CLAIM],
    "doc_tasks": [
        {"doc_id": DATASHEET, "questions": ["What is the maximum continuous operating temperature?"],
         "target_keys": ["max_operating_temp_c"]},
        {"doc_id": CLAIM, "questions": ["What amount is in dispute?"], "target_keys": ["claim_amount_chf"]},
    ],
    "analysis_goal": "Compare S-402's recorded temperatures with the datasheet limit.",
    "analysis_steps": ["filter record S-402", "peak temperature and time", "count readings above the limit"],
    "expected_verdict_type": "binary_claim", "question_period_start": None, "question_period_end": None,
}

FACT_LIMIT = {"key": "max_operating_temp_c", "value": "+85.0 °C", "numeric_value": 85.0, "unit": "°C",
              "verbatim_quote": "Continuous Operating Temperature: -20.0 °C to +85.0 °C",
              "source_file": "datasheet.pdf", "page_number": 1}       # wrong page and file on purpose: code fixes both
FACT_CLAIM = {"key": "claim_amount_chf", "value": "CHF 18,500", "numeric_value": 18500.0, "unit": "CHF",
              "verbatim_quote": "The amount in dispute is CHF 18,500.", "source_file": "supplier_claim_letter.pdf",
              "page_number": 1}


def extractor_q01(request) -> dict:
    prompt = request["messages"][-1]["content"]
    prompt = prompt if isinstance(prompt, str) else prompt[0]["text"]
    # by the keys asked for: below 'full' the prompt names the document by its alias, not its file name
    return {"facts": [FACT_CLAIM]} if "TARGET KEYS: claim_amount_chf" in prompt else {"facts": [FACT_LIMIT]}


CODE_Q01 = '''```python
import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_parquet(DATA_DIR / "tables/production_sensor_s402.parquet")
df = df[df["record"] == "S-402"]
print("rows", len(df))
limit = FACTS["max_operating_temp_c"]["numeric_value"]
peak = df.loc[df["temperature_c"].idxmax()]
above = int((df["temperature_c"] > limit).sum())
fig, ax = plt.subplots(figsize=(9, 4))
ax.plot(df["time"], df["temperature_c"])
ax.axhline(limit, linestyle="--", color="red")
save_chart(fig)
save_values({"peak_temp_c": float(peak["temperature_c"]), "peak_time": str(peak["time"]), "limit_c": limit,
             "readings_above_limit": above, "verdict": "REJECTED" if above == 0 else "CONFIRMED",
             "final_answer": "No" if above == 0 else "Yes",
             "_sources": ["tables/production_sensor_s402.parquet"], "_units": {"peak_temp_c": "°C"}})
```'''

CHECKS_PASSED = [{"name": n, "passed": True, "note": "ok"}
                 for n in ("entity", "units", "date_window", "data_loss", "verdict_logic")]


def verifier_q01(peak: str = "71.4 °C", extra_summary: str = "") -> dict:
    return {
        "checks": CHECKS_PASSED, "audit_passed": True, "critique": None, "verdict_badge": "CLAIM REJECTED",
        "verdict_title": "NO - Supplier Claim Rejected",
        "summary_markdown": (f"Sensor S-402 peaked at **{peak}** on 12 September 2026, below the datasheet limit of "
                             f"**85.0 °C**. **0** readings exceeded the limit.{extra_summary}"),
        "recommended_action": "Reject the claim of **CHF 18,500** and send the evidence pack to the supplier.",
        "claims": [
            {"label": "Peak temperature of S-402", "shown_value": peak, "source_key": "peak_temp_c"},
            {"label": "Day of the peak", "shown_value": "12 September 2026", "source_key": "peak_time"},
            {"label": "Datasheet limit", "shown_value": "85.0 °C", "source_key": "fact:max_operating_temp_c"},
            {"label": "Readings above the limit", "shown_value": "0", "source_key": "readings_above_limit"},
            {"label": "Amount in dispute", "shown_value": "CHF 18,500", "source_key": "fact:claim_amount_chf"},
        ],
    }
