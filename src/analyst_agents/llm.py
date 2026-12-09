"""One client per agent for any OpenAI-compatible server: OpenRouter in development, Ollama / vLLM /
LM Studio on the customer's machine. Same code, one base URL apart.

What it adds to `openai.OpenAI`:
- Structured replies: strict `json_schema` first; if the server rejects it, JSON mode with the schema in the
  prompt, then plain text with the schema in the prompt (the step-down sticks for the rest of the run). Every
  reply is validated by Pydantic; when it does not validate, the model is told what was wrong and asked again.
- Reasoning effort per call (OpenRouter `reasoning.effort`, local servers `reasoning_effort`).
- Page images as `image_url` blocks (vision models reading scanned PDF pages).
- Honest telemetry in a shared `UsageMeter`: calls, tokens, cost, and `external_network_calls`, counted per
  HTTP request (the OpenAI client's hidden retries are switched off and done here, so none goes uncounted).
  A request to a local or private-LAN URL is not external (config.is_local_url).
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from typing import TypeVar

import openai
from pydantic import BaseModel, ValidationError

from .config import AgentModelConfig, openrouter_routing, price_usd
from .schemas import strict_json_schema

T = TypeVar("T", bound=BaseModel)
MODES = ("schema", "json", "text")
THINK_TAGS = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
TRANSIENT = (openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError, openai.InternalServerError)


LOWER_EFFORT = {"high": "medium", "medium": "low"}


class LLMError(Exception):
    """The model could not be called, or never returned a valid reply. The message is meant for a person."""


def _served_by(response) -> str | None:
    provider = getattr(response, "provider", None) or (getattr(response, "model_extra", None) or {}).get("provider")
    return provider if isinstance(provider, str) else None


@dataclass
class CallRecord:
    role: str
    model: str
    effort: str
    seconds: float
    prompt_tokens: int
    completion_tokens: int
    external: bool
    mode: str
    usage_known: bool = True
    provider: str | None = None          # the OpenRouter provider that served the call, when reported


@dataclass
class UsageMeter:
    """Telemetry shared by every agent of one run (thread-safe: documents are read in parallel)."""

    llm_calls: int = 0
    http_requests: int = 0
    external_network_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float | None = 0.0
    calls: list[CallRecord] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def request(self, external: bool) -> None:
        with self._lock:
            self.http_requests += 1
            self.external_network_calls += int(external)

    def record(self, call: CallRecord) -> None:
        with self._lock:
            self.llm_calls += 1
            self.prompt_tokens += call.prompt_tokens
            self.completion_tokens += call.completion_tokens
            cost = price_usd(call.model, call.prompt_tokens, call.completion_tokens)
            if call.external:   # a cloud call whose tokens or price are unknown makes the run's cost unknown
                known = cost is not None and call.usage_known and self.cost_usd is not None
                self.cost_usd = self.cost_usd + cost if known else None
            self.calls.append(call)


def extract_json(text: str) -> str | None:
    """The JSON object in a reply, without reasoning tags, code fences or text around it."""
    text = THINK_TAGS.sub("", text or "").strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else None


def strip_thinking(text: str) -> str:
    return THINK_TAGS.sub("", text or "").strip()


def _validation_problems(exc: ValidationError) -> str:
    problems = [f"{'.'.join(str(p) for p in err['loc']) or 'reply'}: {err['msg']}" for err in exc.errors()[:12]]
    more = f" (and {exc.error_count() - 12} more)" if exc.error_count() > 12 else ""
    return "; ".join(problems) + more


def image_blocks(text: str, images_b64: list[str]) -> list[dict]:
    """A user message's content: the text, then one PNG per page image."""
    return [{"type": "text", "text": text}] + [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}} for b64 in images_b64]


class LLMClient:
    """The model of one agent. `structured()` returns a validated Pydantic object; `text()` free text."""

    max_format_attempts = 3
    max_transient_retries = 2

    def __init__(self, cfg: AgentModelConfig, meter: UsageMeter | None = None, *, client=None):
        self.cfg = cfg
        self.meter = meter or UsageMeter()
        self.is_openrouter = "openrouter.ai" in cfg.base_url
        self.routing = openrouter_routing() if self.is_openrouter else {}
        self.client = client or openai.OpenAI(base_url=cfg.base_url, api_key=cfg.api_key or "not-needed",
                                              timeout=cfg.timeout_sec, max_retries=0)
        self.modes = list(MODES)
        self.mode_fixed = False
        self.send_effort = True
        self.downgrades: list[str] = []
        self._state = threading.Lock()   # documents are read in parallel through one client

    @property
    def mode(self) -> str:
        return self.modes[0]

    def _kwargs(self, messages: list[dict], effort: str, schema_model: type[BaseModel] | None, mode: str,
                send_effort: bool) -> dict:
        kwargs: dict = {"model": self.cfg.model, "messages": messages, "max_tokens": self.cfg.max_tokens}
        extra: dict = {}
        if schema_model is not None and mode == "schema":
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {
                "name": schema_model.__name__, "strict": True, "schema": strict_json_schema(schema_model)}}
        elif schema_model is not None and mode == "json":
            kwargs["response_format"] = {"type": "json_object"}
        if send_effort:
            if self.is_openrouter:
                extra["reasoning"] = {"effort": effort}
            else:
                kwargs["reasoning_effort"] = effort
        provider = dict(self.routing)
        if self.is_openrouter and schema_model is not None and mode != "text":
            # route only to providers that honour the format, instead of having it silently ignored
            provider["require_parameters"] = True
        if provider:
            extra["provider"] = provider
        if extra:
            kwargs["extra_body"] = extra
        return kwargs

    @staticmethod
    def _system(system: str, schema_model: type[BaseModel] | None, mode: str) -> str:
        if schema_model is not None and mode in ("json", "text"):
            return system + ("\n\nReply with one JSON object only (no text around it) that matches this JSON "
                             "schema:\n" + json.dumps(strict_json_schema(schema_model), ensure_ascii=False))
        return system

    def _create(self, system: str, messages: list[dict], effort: str, schema_model: type[BaseModel] | None,
                cancel: threading.Event | None = None):
        """One completion, stepping down a mode or dropping reasoning_effort when the server rejects it. The
        step-down is decided under a lock against the settings the request was sent with, so two parallel requests
        that are both rejected step down once, not twice. Returns (response, mode used)."""
        transient = 0
        while True:
            with self._state:
                mode, send_effort = self.mode, self.send_effort
            full = [{"role": "system", "content": self._system(system, schema_model, mode)}] + messages
            self.meter.request(not self.cfg.is_local)
            try:
                response = self.client.chat.completions.create(**self._kwargs(full, effort, schema_model, mode,
                                                                              send_effort))
            except openai.BadRequestError as exc:
                text = str(exc)
                with self._state:
                    if (self.mode, self.send_effort) != (mode, send_effort):
                        continue                     # another request already stepped down: retry with that
                    if send_effort and "reason" in text.lower() and not self.mode_fixed:
                        self.send_effort = False
                        self.downgrades.append(f"reasoning effort rejected: {text[:160]}")
                        continue
                    if schema_model is not None and len(self.modes) > 1 and not self.mode_fixed:
                        self.downgrades.append(f"{self.mode} rejected: {text[:160]}")
                        self.modes = self.modes[1:]
                        continue
                raise LLMError(f"{self.cfg.label}: the server rejected the request: {text[:300]}") from exc
            except openai.AuthenticationError as exc:
                raise LLMError(f"{self.cfg.label}: the API key was refused ({exc.status_code}). "
                               "Set OPENROUTER_API_KEY, or switch to a local model.") from exc
            except TRANSIENT as exc:
                transient += 1
                if transient > self.max_transient_retries or (cancel is not None and cancel.is_set()):
                    raise LLMError(f"{self.cfg.label}: the model could not be reached: {exc}") from exc
                time.sleep(2.0 * transient)
                continue
            except openai.APIError as exc:
                raise LLMError(f"{self.cfg.label}: the model call failed: {exc}") from exc
            with self._state:
                if self.mode == mode:
                    self.mode_fixed = True           # the server accepted this mode: keep it for the run
            return response, mode

    def _complete(self, system: str, messages: list[dict], effort: str,
                  schema_model: type[BaseModel] | None, cancel: threading.Event | None = None) -> tuple[str, dict]:
        """`cancel`: set when the reply is no longer needed (a spare draft): no retry is made after that."""
        started = time.perf_counter()
        response, mode = self._create(system, messages, effort, schema_model, cancel)
        usage = response.usage
        call = CallRecord(role=self.cfg.role, model=self.cfg.model, effort=effort,
                          seconds=time.perf_counter() - started,
                          prompt_tokens=(usage.prompt_tokens or 0) if usage else 0,
                          completion_tokens=(usage.completion_tokens or 0) if usage else 0,
                          external=not self.cfg.is_local, mode=mode if schema_model else "text",
                          usage_known=usage is not None, provider=_served_by(response))
        self.meter.record(call)
        if not response.choices:
            raise LLMError(f"{self.cfg.label}: the server returned no reply")
        choice = response.choices[0]
        content = choice.message.content or ""
        if getattr(choice, "finish_reason", None) == "length":
            lower = LOWER_EFFORT.get(effort)
            if lower is not None and self.send_effort and not (cancel is not None and cancel.is_set()):
                # The reasoning used up the token budget before the answer was complete: ask again with less
                # reasoning, which leaves room for the answer (the gates still check whatever comes back).
                with self._state:
                    self.downgrades.append(f"{self.cfg.role}: reply cut off at {self.cfg.max_tokens} tokens at "
                                           f"effort {effort}; asked again at effort {lower}")
                return self._complete(system, messages, lower, schema_model, cancel)
            if not content.strip():
                raise LLMError(f"{self.cfg.label}: the reply was cut off at {self.cfg.max_tokens} tokens")
        return content, {"role": "assistant", "content": content}

    def structured(self, system: str, messages: list[dict], schema_model: type[T], *,
                   effort: str | None = None) -> T:
        """A reply that validates against `schema_model`; if it does not, say why and ask again (3 tries)."""
        effort = effort or self.cfg.effort
        added: list[dict] = []
        problem = "no reply"
        for attempt in range(1, self.max_format_attempts + 1):
            text, assistant = self._complete(system, messages + added, effort, schema_model)
            candidate = extract_json(text)
            if candidate is None:
                problem = "the reply holds no JSON object"
            else:
                try:
                    return schema_model.model_validate_json(candidate)
                except ValidationError as exc:
                    problem = _validation_problems(exc)
            if attempt < self.max_format_attempts:
                added += [assistant, {"role": "user", "content": (
                    f"Your reply did not match the required JSON format: {problem}. "
                    "Reply again with the complete corrected JSON object only.")}]
        raise LLMError(f"{self.cfg.label}: no valid {schema_model.__name__} after "
                       f"{self.max_format_attempts} tries ({problem})")

    def text(self, system: str, messages: list[dict], *, effort: str | None = None,
             cancel: threading.Event | None = None) -> str:
        content, _ = self._complete(system, messages, effort or self.cfg.effort, None, cancel)
        return strip_thinking(content)
