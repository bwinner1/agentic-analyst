"""Any server with an OpenAI-compatible chat API: OpenRouter, or a local model (Ollama, llama.cpp server,
vLLM, LM Studio), so client data can stay on the machine.

Four ways to get the plan back, best first:
- schema: `response_format` with the strict JSON schema; the server forces the reply to match it.
- json:   `response_format` JSON mode; valid JSON, but the schema is only in the prompt.
- tool:   the plan as the arguments of a tool call `submit_import_plan`.
- text:   no constraint; the schema is in the prompt and the JSON is taken from the text.
Pydantic validates the result in every mode (backends/base.py). With mode 'auto', OpenRouter's model list
says which modes a model supports; a local server starts with 'schema' and steps down if it rejects it.
"""

from __future__ import annotations

import json
import urllib.request

import openai

from ..prompt import schema_instructions
from ..schema import ImportPlan
from .base import Backend, BackendError, Call

OPENROUTER_URL = "https://openrouter.ai/api/v1"
MODES = ("schema", "json", "tool", "text")
TOOL_NAME = "submit_import_plan"


def openrouter_modes(model: str, timeout: float = 30) -> list[str]:
    """The modes OpenRouter lists for `model`, best first; all modes if the list cannot be read."""
    request = urllib.request.Request(f"{OPENROUTER_URL}/models", headers={"User-Agent": "timenet-import/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            models = json.load(response)["data"]
    except (OSError, ValueError, KeyError):
        return list(MODES)
    entry = next((m for m in models if m.get("id") == model), None)
    if entry is None:
        raise BackendError(f"OpenRouter has no model '{model}'")
    params = set(entry.get("supported_parameters") or [])
    modes = []
    if "structured_outputs" in params:
        modes.append("schema")
    if "response_format" in params:
        modes.append("json")
    if "tools" in params:
        modes.append("tool")
    return modes + ["text"]


class OpenAICompatibleBackend(Backend):
    def __init__(self, *, model: str, base_url: str, api_key: str | None = None, mode: str = "auto",
                 label: str = "openai-compatible", max_tokens: int | None = 16000, temperature: float | None = None,
                 timeout: float = 600, client=None, modes: list[str] | None = None):
        if mode != "auto" and mode not in MODES:
            raise ValueError(f"mode must be 'auto' or one of {MODES}")
        self.model, self.base_url, self.label = model, base_url.rstrip("/"), label
        self.max_tokens, self.temperature = max_tokens, temperature
        self.is_openrouter = self.base_url.startswith(OPENROUTER_URL)
        self.client = client or openai.OpenAI(base_url=self.base_url, api_key=api_key or "not-needed",
                                              timeout=timeout, max_retries=2)
        if mode != "auto":
            self.modes = [mode]
        elif modes is not None:
            self.modes = modes
        else:
            self.modes = openrouter_modes(model) if self.is_openrouter else list(MODES)
        self.mode = self.modes[0]
        self.mode_fixed = False
        self.downgrades: list[str] = []
        self.name = f"{label}:{model}"

    @property
    def needs_schema_in_prompt(self) -> bool:
        return self.mode in ("json", "text")

    def describe(self) -> dict:
        return {"backend": self.label, "model": self.model, "base_url": self.base_url, "mode": self.mode,
                "max_tokens": self.max_tokens, "temperature": self.temperature, "mode_downgrades": self.downgrades}

    def _request(self, system: str, messages: list[dict]) -> dict:
        kwargs: dict = {"model": self.model, "messages": [{"role": "system", "content": system}] + messages}
        if self.max_tokens:
            kwargs["max_tokens"] = self.max_tokens
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if self.mode == "schema":
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "import_plan", "strict": True, "schema": ImportPlan.model_json_schema()}}
        elif self.mode == "json":
            kwargs["response_format"] = {"type": "json_object"}
        elif self.mode == "tool":
            kwargs["tools"] = [{"type": "function", "function": {
                "name": TOOL_NAME, "description": "Submit the complete Import plan for the file.",
                "parameters": ImportPlan.model_json_schema()}}]
            kwargs["tool_choice"] = {"type": "function", "function": {"name": TOOL_NAME}}
        if self.is_openrouter and self.mode != "text":
            # route only to providers that support the parameter, instead of having it ignored
            kwargs["extra_body"] = {"provider": {"require_parameters": True}}
        return kwargs

    def _call(self, system: str, messages: list[dict]) -> Call:
        while True:
            prompt = system + (schema_instructions() if self.needs_schema_in_prompt else "")
            try:
                response = self.client.chat.completions.create(**self._request(prompt, messages))
                break
            except openai.BadRequestError as exc:
                # A server that does not support this mode: step down to the next one and ask again
                # (plug and play). Only before the first accepted request, so a conversation keeps one mode.
                if len(self.modes) > 1 and not self.mode_fixed:
                    self.downgrades.append(f"{self.mode} rejected: {str(exc)[:200]}")
                    self.modes = self.modes[1:]
                    self.mode = self.modes[0]
                    continue
                raise BackendError(f"the server rejected the request: {exc}") from exc
            except openai.APIError as exc:
                raise BackendError(f"the model could not be called: {exc}") from exc
        self.mode_fixed = True
        if not response.choices:
            raise BackendError("the server returned no reply")
        message = response.choices[0].message
        extra = getattr(message, "model_extra", None) or {}
        reasoning = extra.get("reasoning") or extra.get("reasoning_content")
        usage = {}
        if response.usage is not None:
            usage = {"input_tokens": response.usage.prompt_tokens or 0,
                     "output_tokens": response.usage.completion_tokens or 0}
        if self.mode == "tool" and message.tool_calls:
            call = message.tool_calls[0]
            assistant = {"role": "assistant", "content": message.content,
                         "tool_calls": [{"id": call.id, "type": "function",
                                         "function": {"name": call.function.name, "arguments": call.function.arguments}}]}
            return Call(call.function.arguments, assistant, usage, reasoning)
        return Call(message.content or "", {"role": "assistant", "content": message.content or ""}, usage, reasoning)

    def follow_up(self, reply_messages: list[dict], text: str) -> list[dict]:
        last = reply_messages[-1] if reply_messages else {}
        if last.get("tool_calls"):            # a tool call must be answered by a tool result
            return [{"role": "tool", "tool_call_id": last["tool_calls"][0]["id"], "content": text}]
        return [{"role": "user", "content": text}]
