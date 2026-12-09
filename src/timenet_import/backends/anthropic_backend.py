"""Claude, through the Anthropic SDK, with structured outputs.

The schema goes in `output_config.format`, so Claude's reply is forced to match it; the plan is still
validated with Pydantic (backends/base.py), which also checks the rules that span fields. Claude Opus 5.5
always thinks; `effort` sets how much, and is recorded with every result.

Anthropic's server-side fallback is on by default: if the model declines a request, another Claude model
answers in the same call. Evaluation runs turn it off (`fallback=False`), so a score always comes from
the model it names. The assistant turn is passed back exactly as returned, thinking blocks included.
"""

from __future__ import annotations

import anthropic

from ..schema import ImportPlan
from .base import Backend, BackendError, Call

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicBackend(Backend):
    def __init__(self, *, model: str = DEFAULT_MODEL, effort: str = "high", fallback: bool = True,
                 max_tokens: int = 16000, client=None):
        self.model, self.effort, self.fallback, self.max_tokens = model, effort, fallback, max_tokens
        self.client = client or anthropic.Anthropic()
        self.name = f"claude:{model}"

    def describe(self) -> dict:
        return {"backend": "claude", "model": self.model, "effort": self.effort, "fallback": self.fallback,
                "max_tokens": self.max_tokens, "mode": "schema"}

    def _call(self, system: str, messages: list[dict]) -> Call:
        kwargs = dict(
            model=self.model, max_tokens=self.max_tokens, system=system, messages=messages,
            output_config={"effort": self.effort,
                           "format": {"type": "json_schema", "schema": ImportPlan.model_json_schema()}},
        )
        try:
            if self.fallback:
                response = self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                response = self.client.messages.create(**kwargs)
        except anthropic.BadRequestError as exc:
            raise BackendError(f"Claude rejected the request: {exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise BackendError("Claude's rate limit was reached; try again later") from exc
        except anthropic.APIStatusError as exc:
            raise BackendError(f"Claude returned an error ({exc.status_code}): {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise BackendError(f"Claude could not be reached: {exc}") from exc

        if response.stop_reason == "refusal":
            category = getattr(response.stop_details, "category", None) if response.stop_details else None
            raise BackendError(f"Claude declined the request (category: {category})")
        text = "".join(block.text for block in response.content if block.type == "text")
        if response.stop_reason == "max_tokens":
            text = text or ""   # incomplete JSON: validation fails and the model is asked again
        usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
        reasoning = "".join(getattr(b, "thinking", "") or "" for b in response.content if b.type == "thinking") or None
        return Call(text, {"role": "assistant", "content": response.content}, usage, reasoning)
