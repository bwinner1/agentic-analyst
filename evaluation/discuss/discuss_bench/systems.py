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


def data_table(data: LoadedDataset, q: Question) -> str:
    """The columns the question is about, as CSV with one row per time."""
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
    frame.index = frame.index.strftime("%Y-%m-%d" if spec.step == "day" else "%Y-%m")
    frame.index.name = "time"
    return frame.to_csv(float_format="%.10g")


def context(data: LoadedDataset, q: Question) -> str:
    spec = BY_KEY[q.dataset]
    units = {s: data.units.get(s) for s in (q.signals or data.units)}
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
    """The website's discussion agents: whatever app/discuss.py `answer` does now."""

    name = "agent"

    def __init__(self):
        sys.path.insert(0, str(APP))
        from discuss import answer       # noqa: PLC0415 - the app folder is not a package

        self._answer = answer

    def describe(self) -> dict:
        return {"system": "agent", "module": "app/discuss.py"}

    def answer(self, q: Question, data: LoadedDataset) -> Reply:
        start = time.monotonic()
        try:
            text = self._answer(data, prompt(q), [])
        except Exception as exc:          # a crash of the agent is its own failure, scored as a wrong answer
            text = f"(the agent raised {type(exc).__name__}: {exc})"
        return Reply(text, time.monotonic() - start)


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
            return Reply(None, time.monotonic() - start, error=f"{type(exc).__name__}: {exc}"[:300], prompt_chars=len(user))
        return Reply(text, time.monotonic() - start, usage, prompt_chars=len(user))


class OpenTSLM:
    """Not connected yet: needs torch, the OpenTSLM code and a Hugging Face token with Llama 3.2 access."""

    name = "opentslm"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("OpenTSLM is not set up yet: it needs a Hugging Face token with Llama 3.2 access "
                           "(HF_TOKEN in .env), torch and the OpenTSLM code; see evaluation/discuss/README.md")


SYSTEMS = {"oracle": Oracle, "agent": Agent, "llm": PlainLLM, "opentslm": OpenTSLM}
