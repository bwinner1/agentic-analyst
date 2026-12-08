"""The systems the benchmark compares, behind one interface: `answer(question, data) -> Reply`.

- agent:     the discussion agents of the website (app/discuss.py `answer`), given the whole dataset.
- llm:       a plain LLM given the part of the data the question is about as a CSV table in the prompt,
             the way someone would paste a table into a chat. Generous: it only sees the relevant columns.
- opentslm:  OpenTSLM, given the series as time series input. Needs a separate setup (see README).
- oracle:    answers with the ground truth; checks the pipeline, and is the 100% line.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from timenet_import.catalog import LoadedDataset

from .answers import prompt
from .questions import Question
from .specs import BY_KEY

APP = Path(__file__).resolve().parents[3] / "app"
LLM_SYSTEM = ("You answer questions about time series data. The data is given as a CSV table: one row per time, "
              "one column per series. Work the answer out from the data; do not guess.")


@dataclass
class Reply:
    text: str | None
    seconds: float
    usage: dict = field(default_factory=dict)
    error: str | None = None       # the system could not be asked (network, rate limit): not scored
    prompt_chars: int = 0


TIME_FORMATS = {"hour": "%Y-%m-%d %H:%M", "day": "%Y-%m-%d", "month": "%Y-%m"}


def data_table(data: LoadedDataset, q: Question) -> str:
    """The columns the question is about, as CSV with one row per time; only the question's span if it has one."""
    spec = BY_KEY[q.dataset]
    records = q.records or list(data.records)
    signals = q.signals or list(dict.fromkeys(c for f in data.records.values() for c in f.columns))
    columns = {}
    for record in records:
        for signal in signals:
            if signal not in data.records[record]:
                continue
            name = (record if len(signals) == 1 and spec.entity else
                    signal if len(records) == 1 or not spec.entity else f"{record} | {signal}")
            columns[name] = data.records[record][signal]
    frame = pd.DataFrame(columns).sort_index()
    if q.start or q.end:
        start, end = pd.Timestamp(q.start or frame.index.min()), pd.Timestamp(q.end or frame.index.max())
        frame = frame[(frame.index >= start) & (frame.index <= end)]
    frame.index = frame.index.strftime(TIME_FORMATS[spec.step])
    frame.index.name = "time"
    return frame.to_csv(float_format="%.10g")


def context(data: LoadedDataset, q: Question) -> str:
    spec = BY_KEY[q.dataset]
    units = {s: data.units.get(s) or (spec.signals[s].unit if s in spec.signals else None)
             for s in (q.signals or data.units)}
    stated = "; ".join(f"{s}: {u}" for s, u in units.items() if u) or "none stated"
    return (f"Dataset: {spec.title}. {data.info.description}\nUnits: {stated}. Empty cells are missing values.\n\n"
            f"<data>\n{data_table(data, q)}</data>")


class Oracle:
    name = "oracle"

    def describe(self) -> dict:
        return {"system": "oracle"}

    def answer(self, q: Question, data: LoadedDataset) -> Reply:
        return Reply(f"ANSWER: {q.answer}", 0.0)


class Agent:
    """The website's discussion agents: app/discuss.py `respond`, which asks the analyst agents
    (src/analyst_agents) about the question's dataset. The reply is what the chat shows, ending with the
    agents' code-computed final answer as the ANSWER line (the field Dmitry's DABStep runner scores too)."""

    name = "agent"

    def __init__(self, kind: str | None = None, model: str | None = None, base_url: str | None = None,
                 privacy: str | None = None):
        sys.path.insert(0, str(APP))
        import discuss                   # noqa: PLC0415 - the app folder is not a package
        from analyst_agents.config import AnalystSettings

        self.discuss = discuss
        self.settings = AnalystSettings.from_env(backend=kind, model=model, base_url=base_url, privacy=privacy)

    def describe(self) -> dict:
        agents = self.settings.agents.values()
        return {"system": "agent", "module": "app/discuss.py", "backend": self.settings.backend,
                "model": "+".join(sorted({a.model for a in agents})),
                "efforts": {a.role: a.effort for a in agents}, "privacy": self.settings.privacy}

    def answer(self, q: Question, data: LoadedDataset) -> Reply:
        start = time.monotonic()
        try:
            response = self.discuss.respond(data, prompt(q), [], settings=self.settings)
        except Exception as exc:          # a crash of the agent is its own failure, scored as a wrong answer
            return Reply(f"(the agent raised {type(exc).__name__}: {exc})", time.monotonic() - start)
        audit = response.audit
        text = self.discuss.reply_markdown(response)
        if response.final_answer:
            text += f"\n\nANSWER: {response.final_answer}"
        usage = {"status": response.status, "final_answer": response.final_answer,
                 "prompt_tokens": audit.prompt_tokens, "completion_tokens": audit.completion_tokens,
                 "cost_usd": audit.api_cost_usd, "model_calls": audit.llm_calls,
                 "code_retries": audit.code_retries, "verifier_loops": audit.verifier_loops,
                 "run_dir": response.run_dir}
        error = None
        if audit.error and ("could not be reached" in audit.error or "API key was refused" in audit.error):
            error = audit.error           # the model was not asked (network, rate limit): not scored, asked again later
        return Reply(text, time.monotonic() - start, usage, error)


class PlainLLM:
    """A model through timenet_import.backends (OpenRouter, a local server or Claude), asked once per question."""

    name = "llm"

    def __init__(self, kind: str = "openrouter", model: str | None = None, base_url: str | None = None,
                 max_tokens: int = 16000):
        from timenet_import.backends import make_backend

        self.backend = make_backend(kind, model=model, base_url=base_url, mode="text", max_tokens=max_tokens)
        self.kind, self.max_tokens = kind, max_tokens

    def describe(self) -> dict:
        return {"system": "llm", "backend": self.kind, "model": self.backend.model, "max_tokens": self.max_tokens}

    def answer(self, q: Question, data: LoadedDataset) -> Reply:
        user = f"{context(data, q)}\n\nQuestion: {prompt(q)}"
        start = time.monotonic()
        try:
            if self.kind == "claude":
                response = self.backend.client.messages.create(
                    model=self.backend.model, max_tokens=self.max_tokens, system=LLM_SYSTEM,
                    messages=[{"role": "user", "content": user}])
                text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
                usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                         "finish_reason": "length" if response.stop_reason == "max_tokens" else response.stop_reason}
            else:
                response = self.backend.client.chat.completions.create(
                    model=self.backend.model, max_tokens=self.max_tokens,
                    messages=[{"role": "system", "content": LLM_SYSTEM}, {"role": "user", "content": user}])
                if not response.choices:
                    raise RuntimeError("the server returned no choices")
                text = response.choices[0].message.content
                usage = {"input_tokens": response.usage.prompt_tokens, "output_tokens": response.usage.completion_tokens,
                         "finish_reason": response.choices[0].finish_reason}
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"[:300]
            if getattr(exc, "status_code", None) in (400, 413):
                # the request itself was refused, usually because the table is longer than the model takes: the
                # system cannot answer this question, which is scored as no answer (not asked again)
                return Reply(f"(not answered: {message})", time.monotonic() - start, {"refused": message},
                             prompt_chars=len(user))
            return Reply(None, time.monotonic() - start, error=message, prompt_chars=len(user))
        return Reply(text, time.monotonic() - start, usage, prompt_chars=len(user))


class OpenTSLM:
    """Not connected yet: needs torch, the OpenTSLM code and a Hugging Face token with Llama 3.2 access."""

    name = "opentslm"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("OpenTSLM is not set up yet: it needs a Hugging Face token with Llama 3.2 access "
                           "(HF_TOKEN in .env), torch and the OpenTSLM code; see evaluation/discuss/README.md")


SYSTEMS = {"oracle": Oracle, "agent": Agent, "llm": PlainLLM, "opentslm": OpenTSLM}
