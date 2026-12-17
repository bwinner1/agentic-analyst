"""ANALYST_PUBLIC_DEMO=1: visitors of the public site use only the operator's default cloud models."""

import pytest

from analyst_agents.config import AnalystSettings
from timenet_import import backends


@pytest.fixture
def public(monkeypatch):
    monkeypatch.setenv("ANALYST_PUBLIC_DEMO", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    for name in ("ANALYST_BACKEND", "ANALYST_MODEL", "ANALYST_BASE_URL"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("override", [
    {"backend": "local"},
    {"model": "anthropic/claude-opus-5.5"},
    {"base_url": "http://169.254.169.254/v1"},
    {"models": {"coder": "openai/gpt-6"}},
])
def test_the_analyst_refuses_any_other_model_or_server(public, override):
    with pytest.raises(ValueError, match="public demo"):
        AnalystSettings.from_env(**override)


def test_the_analyst_keeps_its_default_models_and_efforts(public):
    settings = AnalystSettings.from_env(efforts={"verifier": "low"}, models={"coder": ""})
    assert {agent.backend for agent in settings.agents.values()} == {"openrouter"}
    assert settings.agents["verifier"].effort == "low"


@pytest.mark.parametrize("kind, model, base_url", [
    ("local", "qwen4:35b-a3b", None),
    ("claude", None, None),
    ("openrouter", "openai/gpt-6", None),
    ("openrouter", None, "http://attacker.example/v1"),
])
def test_imports_refuse_any_other_model_or_server(public, kind, model, base_url):
    with pytest.raises(backends.BackendError, match="public demo"):
        backends.make_backend(kind, model=model, base_url=base_url)


def test_imports_run_on_the_default_cloud_model(public):
    assert backends.make_backend("openrouter").model == backends.DEFAULT_MODELS["openrouter"]
    assert backends.make_backend("openrouter", model=backends.DEFAULT_MODELS["openrouter"])


def test_without_the_setting_nothing_is_locked(monkeypatch):
    monkeypatch.delenv("ANALYST_PUBLIC_DEMO", raising=False)
    assert AnalystSettings.from_env(backend="local", model="qwen4:35b-a3b").agents["coder"].backend == "local"
