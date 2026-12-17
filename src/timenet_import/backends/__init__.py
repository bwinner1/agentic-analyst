"""Models that write Import plans: Claude, and any OpenAI-compatible server (OpenRouter or a local model).

`make_backend` builds one from a short name, so the command line, the evaluation and the website can
switch models with one setting:

    claude      Claude through the Anthropic SDK          ANTHROPIC_API_KEY (or `ant auth login`)
    openrouter  a model on OpenRouter                     OPENROUTER_API_KEY
    local       a model on this machine, e.g. Ollama at   LOCAL_LLM_BASE_URL (default http://localhost:11434/v1),
                http://localhost:11434/v1                 LOCAL_LLM_MODEL, LOCAL_LLM_API_KEY (if the server wants one)
"""

from __future__ import annotations

import os

from .base import Backend, BackendError, Reply

DEFAULT_MODELS = {"claude": "claude-opus-5-5", "openrouter": "nvidia/nemotron-3.5-super-vl:free"}
LOCAL_DEFAULT_URL = "http://localhost:11434/v1"
PUBLIC_DEMO_LOCKED = ("This public demo runs only its default cloud model: under the gear, choose OpenRouter (cloud) "
                      "and keep the default model.")


def public_demo() -> bool:
    """ANALYST_PUBLIC_DEMO=1: the site is open to anyone, so visitors may use only the operator's default cloud
    models. No other model runs on the operator's key, and no other server address is called."""
    return os.environ.get("ANALYST_PUBLIC_DEMO", "").strip().lower() in ("1", "true", "yes")


def make_backend(kind: str, *, model: str | None = None, base_url: str | None = None, mode: str = "auto",
                 effort: str = "high", fallback: bool = True, max_tokens: int | None = None) -> Backend:
    if public_demo() and (kind != "openrouter" or base_url or model not in (None, "", DEFAULT_MODELS["openrouter"])):
        raise BackendError(PUBLIC_DEMO_LOCKED)
    if kind == "claude":
        from .anthropic_backend import AnthropicBackend

        return AnthropicBackend(model=model or DEFAULT_MODELS["claude"], effort=effort, fallback=fallback,
                                max_tokens=max_tokens or 16000)
    from .openai_compatible import OPENROUTER_URL, OpenAICompatibleBackend

    if kind == "openrouter":
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise BackendError("OPENROUTER_API_KEY is not set (put it in .env or the environment)")
        return OpenAICompatibleBackend(model=model or DEFAULT_MODELS["openrouter"], base_url=base_url or OPENROUTER_URL,
                                       api_key=key, mode=mode, label="openrouter", max_tokens=max_tokens or 16000)
    if kind == "local":
        model = model or os.environ.get("LOCAL_LLM_MODEL")
        if not model:
            raise BackendError("a local model needs --model or LOCAL_LLM_MODEL (the name the server knows it by)")
        return OpenAICompatibleBackend(model=model, base_url=base_url or os.environ.get("LOCAL_LLM_BASE_URL", LOCAL_DEFAULT_URL),
                                       api_key=os.environ.get("LOCAL_LLM_API_KEY"), mode=mode, label="local",
                                       max_tokens=max_tokens or 16000)
    raise BackendError(f"unknown backend '{kind}': use claude, openrouter or local")


__all__ = ["Backend", "BackendError", "Reply", "make_backend", "DEFAULT_MODELS", "PUBLIC_DEMO_LOCKED", "public_demo"]
