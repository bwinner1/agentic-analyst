"""What every backend does: send the conversation, get an Import plan back, and make sure it validates.

A backend returns either an ImportPlan that passed Pydantic validation or an error; nothing unvalidated
reaches the Dry run. When a reply does not validate, the backend tells the model what was wrong and
asks again, up to `max_format_attempts` times. Each backend also says how a follow-up message is
attached to its own reply (a user message, or a tool result after a tool call).
"""

from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from pydantic import ValidationError

from ..prompt import format_retry_message
from ..schema import ImportPlan

THINK_TAGS = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
# Seen with Nemotron: the reasoning field goes on with a stray tag and then the whole plan as JSON again.
PLAN_COPY = re.compile(r"</?text>|\{\s*\"reasoning\"\s*:", re.IGNORECASE)


class BackendError(Exception):
    """The model could not be called, or declined. The message is meant for the person importing."""


@dataclass
class Call:
    """One raw call to the model."""

    text: str                          # the reply as text (the plan JSON, if all went well)
    assistant_message: dict            # the reply as it must be appended to the conversation
    usage: dict = field(default_factory=dict)
    reasoning: str | None = None       # the model's own reasoning text, if the API returns it


@dataclass
class Reply:
    """The outcome of one `propose`: a validated plan, or the last error."""

    plan: ImportPlan | None
    text: str
    error: str | None
    messages: list[dict]               # the messages this proposal added to the conversation
    usage: dict
    seconds: float
    format_attempts: int
    reasoning: str | None = None


def extract_json(text: str) -> str | None:
    """The JSON object in a reply: without reasoning tags, code fences or text around it."""
    text = THINK_TAGS.sub("", text or "").strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else None


def parse_plan(text: str) -> tuple[ImportPlan | None, str | None]:
    """A validated plan, or a short description of what is wrong (sent back to the model)."""
    candidate = extract_json(text)
    if candidate is None:
        return None, "the reply holds no JSON object"
    try:
        plan = ImportPlan.model_validate_json(candidate)
    except ValidationError as exc:
        problems = []
        for err in exc.errors()[:12]:
            where = ".".join(str(p) for p in err["loc"]) or "plan"
            problems.append(f"{where}: {err['msg']}")
        more = f" (and {exc.error_count() - 12} more)" if exc.error_count() > 12 else ""
        return None, "; ".join(problems) + more
    except json.JSONDecodeError as exc:   # pragma: no cover - pydantic wraps this, kept as a guard
        return None, f"invalid JSON: {exc}"
    return without_plan_copy(plan)


def without_plan_copy(plan: ImportPlan) -> tuple[ImportPlan | None, str | None]:
    """The plan with its reasoning cut where a copy of the plan begins. The reasoning is shown to the
    person importing, so a pasted copy of the JSON is noise; if nothing but the copy is left, the model
    is asked again."""
    match = PLAN_COPY.search(plan.reasoning)
    if match is None:
        return plan, None
    kept = plan.reasoning[:match.start()].rstrip()
    if not kept:
        return None, "reasoning: holds a copy of the JSON plan instead of the reasoning; write it as plain text"
    return plan.model_copy(update={"reasoning": kept}), None


def add_usage(total: dict, more: dict) -> dict:
    out = dict(total)
    for key, value in more.items():
        if isinstance(value, (int, float)):
            out[key] = out.get(key, 0) + value
    return out


class Backend(ABC):
    """A model that writes Import plans. Subclasses implement `_call` and `follow_up`."""

    name: str = "backend"
    max_format_attempts: int = 3

    @property
    def needs_schema_in_prompt(self) -> bool:
        """True when the backend cannot enforce the schema, so the system prompt must carry it."""
        return False

    def describe(self) -> dict:
        """What is recorded with every result: which model, how it was asked."""
        return {"backend": self.name}

    @abstractmethod
    def _call(self, system: str, messages: list[dict]) -> Call:
        """One request with the whole conversation so far."""

    def follow_up(self, reply_messages: list[dict], text: str) -> list[dict]:
        """The message(s) that carry `text` after the model's last reply."""
        return [{"role": "user", "content": text}]

    def propose(self, system: str, messages: list[dict]) -> Reply:
        """Ask for a plan; if the reply does not validate, say why and ask again."""
        started = time.monotonic()
        added: list[dict] = []
        usage: dict = {}
        text, error, reasoning = "", "no reply", None
        for attempt in range(1, self.max_format_attempts + 1):
            call = self._call(system, messages + added)
            usage = add_usage(usage, call.usage)
            text, reasoning = call.text, call.reasoning
            added.append(call.assistant_message)
            plan, error = parse_plan(text)
            if plan is not None:
                return Reply(plan, text, None, added, usage, time.monotonic() - started, attempt, reasoning)
            if attempt < self.max_format_attempts:
                added += self.follow_up([call.assistant_message], format_retry_message(error or ""))
        return Reply(None, text, error, added, usage, time.monotonic() - started, self.max_format_attempts, reasoning)
