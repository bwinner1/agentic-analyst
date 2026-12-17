"""Which model each agent uses, what may leave the machine, where runs are kept, and what an answer costs.

Every agent has its own (backend, model, reasoning effort), so a fast cheap model can plan and read PDFs
while a stronger setting writes and audits code. One switch moves all of them between OpenRouter (cloud
development) and a local OpenAI-compatible server (Ollama, vLLM, LM Studio) where nothing leaves the machine:

    ANALYST_BACKEND=openrouter | local
    ANALYST_MODEL=qwen/qwen4-35b-a3b            (local: LOCAL_LLM_MODEL, e.g. qwen4:35b-a3b)
    AGENT_<ROLE>_MODEL / _EFFORT / _BACKEND     ROLE = PLANNER | EXTRACTOR | CODER | VERIFIER

`is_local_url` decides whether a request counts as an external network call (AuditRecord).
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from timenet_import.backends import PUBLIC_DEMO_LOCKED, public_demo
from timenet_import.catalog import REPO, default_registry

Backend = Literal["openrouter", "local"]
Effort = Literal["low", "medium", "high"]
Role = Literal["planner", "extractor", "coder", "verifier"]
ROLES: tuple[Role, ...] = ("planner", "extractor", "coder", "verifier")

OPENROUTER_URL = "https://openrouter.ai/api/v1"
LOCAL_DEFAULT_URL = "http://127.0.0.1:11434/v1"
DEFAULT_MODELS: dict[str, str] = {"openrouter": "qwen/qwen4-35b-a3b", "local": "qwen4:35b-a3b"}
DEFAULT_EFFORTS: dict[Role, Effort] = {"planner": "low", "extractor": "low", "coder": "low", "verifier": "high"}

# USD per token (prompt, completion), from OpenRouter's model list; unknown models are not priced.
MODEL_PRICES_USD: dict[str, tuple[float, float]] = {
    "qwen/qwen4-35b-a3b": (0.06e-6, 0.36e-6),
    "qwen/qwen4-35b-a3b:tee": (0.039e-6, 0.29e-6),
}
# Business plan (Tier 2, local GPU amortized): estimated cost per answered question.
EST_LOCAL_COST_CHF = float(os.environ.get("ANALYST_COST_PER_ANSWER_CHF", "3.22"))
# Business plan baseline: an analyst answers one ad-hoc question in about 2 hours (CHF 200 at CHF 100/h).
MANUAL_BASELINE_SEC = 2 * 3600

# Why each agent exists, what it may use, and how it is configured by default (shown in the UI and docs).
AGENT_ROLES: dict[str, dict[str, str]] = {
    "importer": {
        "name": "Agent 0 · TimeNet Import",
        "why": "Removes days of manual file cleaning per department: reads messy CSV, Excel and TXT logs into one format.",
        "tools": "profile, dry run, convert (timenet_import)",
    },
    "planner": {
        "name": "Agent 1 · Intake & Planner",
        "why": "Removes the 1-4 week analyst queue: turns a manager's plain question into a plan over the right sources.",
        "tools": "source catalog (schemas only, never raw rows)",
    },
    "extractor": {
        "name": "Agent 2 · Document Reader",
        "why": "Joins PDFs (claim letters, datasheets) to sensor data: pulls limits and amounts with page citations.",
        "tools": "PDF text per page, page images (vision) for scanned pages",
    },
    "coder": {
        "name": "Agent 3 · Code Analyst",
        "why": "Replaces mental math and error-prone spreadsheets: writes Python that computes every number offline.",
        "tools": "offline sandbox (pandas, numpy, duckdb, matplotlib); self-repairs up to 3 times",
    },
    "verifier": {
        "name": "Agent 4 · Verifier & Writer",
        "why": "Earns the manager's trust: code checks every number, a careful audit checks the logic, then it writes plain English.",
        "tools": "deterministic Check Gate + audit of entity, units, dates, data loss and verdict logic",
    },
}

_PRIVATE_V4 = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")]


def is_local_url(base_url: str | None) -> bool:
    """True iff the URL's host is this machine (localhost, 127.x, ::1) or the private LAN (10.*, 172.16-31.*, 192.168.*)."""
    if not base_url:
        return False
    host = (urlparse(base_url if "://" in base_url else f"http://{base_url}").hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if ip.version == 6:
        return ip.is_loopback
    return any(ip in net for net in _PRIVATE_V4)


@dataclass(frozen=True)
class AgentModelConfig:
    """One agent's model: where it runs, which model, how hard it thinks."""

    role: str
    backend: Backend
    base_url: str
    model: str
    effort: Effort
    api_key: str | None = field(default=None, repr=False)
    max_tokens: int = 16000
    vision: Literal["auto", "always", "never"] = "auto"   # extractor: send page images (auto = only pages without text)
    timeout_sec: float = 180.0

    @property
    def is_local(self) -> bool:
        return is_local_url(self.base_url)

    @property
    def label(self) -> str:
        return f"{self.backend}:{self.model}@{self.effort}"

    def with_effort(self, effort: Effort) -> AgentModelConfig:
        return replace(self, effort=effort)


@dataclass
class AnalystSettings:
    """Everything a run needs to know besides the question and the sources."""

    privacy: Literal["full", "masked", "schema"]
    agents: dict[str, AgentModelConfig]
    max_code_retries: int = 3           # sandbox failures fed back to Agent 3, per run (hard cap)
    max_verify_loops: int = 2           # Check Gate failures fed back to Agent 3, per run (hard cap)
    sandbox_timeout_sec: float = 30.0
    max_doc_workers: int = 4
    fact_sheets: bool = True            # read each pdf/text document once for all its facts, cached by content
    sheet_effort: str = "medium"        # effort of that one-time reading (it is cached, so thoroughness is cheap)
    max_text_doc_chars: int = 30_000    # selected text documents up to this size (in all) go to the coder verbatim
                                        # (to a cloud coder only with a cloud extractor, not at schema)
    hard_drafts: int | None = None      # scripts written at once for a hard question; None: 2 with a cloud coder, 1
                                        # with a local one (one GPU may serve them one after the other)
    est_cost_chf: float = EST_LOCAL_COST_CHF
    registry: Path = field(default_factory=default_registry)
    runs_dir: Path | None = None        # default: analysis_runs/ in the repository
    audit_log: Path | None = None       # default: <logs>/analysis_audit.jsonl

    @property
    def backend(self) -> str:
        backends = sorted({a.backend for a in self.agents.values()})
        return backends[0] if len(backends) == 1 else "+".join(backends)

    @property
    def is_local_inference(self) -> bool:
        return all(a.is_local for a in self.agents.values())

    def agent(self, role: str) -> AgentModelConfig:
        return self.agents[role]

    def resolved_runs_dir(self) -> Path:
        return self.runs_dir or runs_dir()

    def resolved_audit_log(self) -> Path:
        return self.audit_log or audit_log_path()

    @classmethod
    def from_env(cls, *, backend: str | None = None, model: str | None = None, base_url: str | None = None,
                 privacy: str | None = None, efforts: dict[str, str] | None = None,
                 models: dict[str, str] | None = None) -> AnalystSettings:
        """Settings from arguments, then environment variables (.env is loaded by the caller), then defaults.

        `models` / `efforts` override single agents ({"coder": "qwen/...", "verifier": "high"}).
        On a public demo (ANALYST_PUBLIC_DEMO=1) only the environment chooses backends, models and servers."""
        if public_demo() and ((backend or "openrouter") != "openrouter" or base_url or model
                              or any((models or {}).values())):
            raise ValueError(PUBLIC_DEMO_LOCKED)
        backend = backend or os.environ.get("ANALYST_BACKEND", "openrouter")
        if backend not in ("openrouter", "local"):
            raise ValueError(f"the analyst agents run on 'openrouter' or 'local', not '{backend}'")
        agents = {}
        for role in ROLES:
            env = f"AGENT_{'CODER' if role == 'coder' else role.upper()}"
            role_backend = os.environ.get(f"{env}_BACKEND") or backend
            role_model = ((models or {}).get(role) or os.environ.get(f"{env}_MODEL")
                          or model or _default_model(role_backend))
            role_effort = (efforts or {}).get(role) or os.environ.get(f"{env}_EFFORT") or DEFAULT_EFFORTS[role]
            agents[role] = AgentModelConfig(
                role=role, backend=role_backend,   # type: ignore[arg-type]
                base_url=_base_url(role_backend, base_url if role_backend == backend else None),
                model=role_model, effort=role_effort,   # type: ignore[arg-type]
                api_key=_api_key(role_backend),
                vision=os.environ.get("ANALYST_VISION", "auto") if role == "extractor" else "never",   # type: ignore[arg-type]
            )
        drafts = os.environ.get("ANALYST_HARD_DRAFTS", "").strip()
        return cls(privacy=privacy or os.environ.get("ANALYST_PRIVACY", "masked"), agents=agents,   # type: ignore[arg-type]
                   fact_sheets=os.environ.get("ANALYST_FACT_SHEETS", "1").strip() != "0",
                   hard_drafts=max(1, int(drafts)) if drafts.isdigit() else None)


def _default_model(backend: str) -> str:
    if backend == "local":
        return os.environ.get("LOCAL_LLM_MODEL") or DEFAULT_MODELS["local"]
    return os.environ.get("ANALYST_MODEL") or DEFAULT_MODELS["openrouter"]


def _base_url(backend: str, explicit: str | None) -> str:
    if explicit:
        return explicit.rstrip("/")
    if backend == "local":
        return (os.environ.get("LOCAL_LLM_BASE_URL") or LOCAL_DEFAULT_URL).rstrip("/")
    return (os.environ.get("ANALYST_BASE_URL") or OPENROUTER_URL).rstrip("/")


def _api_key(backend: str) -> str | None:
    return os.environ.get("LOCAL_LLM_API_KEY") if backend == "local" else os.environ.get("OPENROUTER_API_KEY")


def logs_dir() -> Path:
    return Path(os.environ.get("TIMENET_IMPORT_LOGS", REPO / "import_logs"))


def audit_log_path() -> Path:
    return logs_dir() / "analysis_audit.jsonl"


def runs_dir() -> Path:
    return Path(os.environ.get("ANALYST_RUNS_DIR", REPO / "analysis_runs"))


def docs_dir(registry: Path | None = None) -> Path:
    """The DocumentStore root: ANALYST_DOCS_DIR, else `<registry>_docs` next to the TimeNet registry."""
    if os.environ.get("ANALYST_DOCS_DIR"):
        return Path(os.environ["ANALYST_DOCS_DIR"])
    registry = registry or default_registry()
    return registry.parent / f"{registry.name}_docs"


def price_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    price = MODEL_PRICES_USD.get(model)
    if price is None:
        return None
    return prompt_tokens * price[0] + completion_tokens * price[1]


def openrouter_routing() -> dict:
    """OpenRouter provider preferences for every analyst call. OpenRouter serves one model through several providers
    that differ in speed and precision; by default it balances by price. The Time KPI is mandatory, so calls go to
    the fastest provider, and 4-bit (fp4/int4) providers are left out. Override with OPENROUTER_PROVIDER_SORT
    (throughput, latency, price, or "default" for OpenRouter's own balancing) and OPENROUTER_QUANTIZATIONS
    (comma list; empty for any)."""
    sort = os.environ.get("OPENROUTER_PROVIDER_SORT", "throughput").strip().lower()
    quantizations = os.environ.get("OPENROUTER_QUANTIZATIONS", "fp8,fp16,bf16,fp32,unknown")
    routing: dict = {}
    if sort and sort != "default":
        routing["sort"] = sort
    allowed = [item.strip().lower() for item in quantizations.split(",") if item.strip()]
    if allowed:
        routing["quantizations"] = allowed
    return routing
