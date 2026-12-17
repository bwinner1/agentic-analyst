"""Shared by every page: page setup, the model settings in the sidebar, and file and chart helpers."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
import streamlit as st

from timenet_import.__main__ import load_env
from timenet_import.backends import DEFAULT_MODELS, LOCAL_DEFAULT_URL, public_demo
from timenet_import.catalog import REPO, default_registry
from timenet_import.privacy import PRIVACY_LEVELS

if TYPE_CHECKING:
    from analyst_agents.config import AnalystSettings

MAX_CHART_POINTS = 4000


def uploads_dir() -> Path:
    return Path(os.environ.get("TIMENET_IMPORT_UPLOADS", REPO / "uploads"))


def logs_dir() -> Path:
    return Path(os.environ.get("TIMENET_IMPORT_LOGS", REPO / "import_logs"))


PRIVACY_HELP = {
    "full": "The model sees sample rows and values. Best results; use with a local model or public data.",
    "masked": "Table values are sent only as shapes (10/03/2004 becomes dd/dd/dddd); column names and "
              "missing-value codes stay readable. When you ask a question, the documents you tick are still read "
              "by the model.",
    "schema": "For tables, only column names, counts and formats are sent; missing-value codes such as -999 cannot "
              "be found. Documents are not sent to a cloud model.",
}
CLOUD_RESULTS_NOTE = ("At every level, the results the analyst computes and its printed output are sent to the "
                      "model that writes the answer. "
                      "Only a local model keeps everything on this machine or your company network.")
KEYS = {"openrouter": "OPENROUTER_API_KEY", "claude": "ANTHROPIC_API_KEY"}
PUBLIC_DEMO_NOTE = ("Public demo: every visitor sees the same datasets and documents, and they are erased when the "
                    "server restarts. Please do not upload confidential files.")


APP_NAME = "OpenAnalyst"
PUBLIC_MODELS_NOTE = ("OpenRouter (cloud). This public demo runs only its default models; run the app yourself to "
                      "choose another model or a local one.")


def page_setup(title: str, sidebar: str = "expanded") -> None:
    """Tab title, layout and .env for one page (the navigation in Home.py runs every page through here)."""
    st.set_page_config(page_title=f"{title} · {APP_NAME}", page_icon=":material/query_stats:", layout="wide",
                       initial_sidebar_state=sidebar)
    load_env()
    if public_demo():
        st.caption(PUBLIC_DEMO_NOTE)


def model_settings(side=st) -> dict:
    """Which model writes the plan and what it may see, drawn where `side` writes (st, st.sidebar or a
    container). Kept in session state."""
    state = st.session_state
    state.setdefault("cfg_backend", "openrouter")
    state.setdefault("cfg_privacy", "masked")
    side.markdown("**Model**")
    base_url = None
    if public_demo():
        # Visitors spend the operator's key, so they get the default cloud models only (backends.public_demo):
        # no backend, model or server address to choose, nothing the lock would refuse later.
        state.cfg_backend = backend = "openrouter"
        model = DEFAULT_MODELS[backend]
        side.caption(PUBLIC_MODELS_NOTE)
    else:
        kinds = ["openrouter", "local", "claude"]
        labels = {"openrouter": "OpenRouter (cloud)", "local": "Local model (this machine or company network)",
                  "claude": "Claude (Anthropic)"}
        state.cfg_backend = side.radio("Backend", kinds, index=kinds.index(state.cfg_backend), format_func=labels.get)
        backend = state.cfg_backend
        default_model = DEFAULT_MODELS.get(backend, os.environ.get("LOCAL_LLM_MODEL", ""))
        state.setdefault(f"cfg_model_{backend}", default_model)
        state[f"cfg_model_{backend}"] = side.text_input("Model", value=state[f"cfg_model_{backend}"],
                                                        help="The model's name as the server knows it.")
        model = state[f"cfg_model_{backend}"] or None
        if backend == "local":
            state.setdefault("cfg_base_url", os.environ.get("LOCAL_LLM_BASE_URL", LOCAL_DEFAULT_URL))
            state.cfg_base_url = side.text_input("Server URL", value=state.cfg_base_url,
                                                 help="An OpenAI-compatible server such as Ollama on this machine or "
                                                      "your company network; nothing is sent to an outside service.")
            base_url = state.cfg_base_url
        else:
            key = KEYS[backend]
            side.caption(f"{key}: {'set' if os.environ.get(key) else 'not set (add it to .env)'}")
    side.markdown("**Privacy**")
    state.cfg_privacy = side.radio("What the model may see", list(PRIVACY_LEVELS),
                                   index=list(PRIVACY_LEVELS).index(state.cfg_privacy))
    side.caption(PRIVACY_HELP[state.cfg_privacy])
    if backend != "local":
        side.caption(CLOUD_RESULTS_NOTE)
    return {"backend": backend, "model": model, "base_url": base_url, "privacy": state.cfg_privacy}


class StepLog:
    """The analyst's steps while it works, as a chat app shows thinking: a compact status whose label names the
    running step, with one line per finished step and its time. Call it as the orchestrator's on_status."""

    MARKS = {"complete": ":green[:material/check:]", "error": ":orange[:material/error:]"}

    def __init__(self, label: str):
        # No with-block: leaving one marks the box complete while the work is still running.
        self.box = st.status(f":shimmer[{label}]", type="compact", expanded=True)

    def __call__(self, step: str, label: str, state: str, seconds: float | None = None) -> None:
        if state == "running":
            self.box.update(label=f":shimmer[{label}]")
            return
        took = f" · {seconds:.1f} s" if seconds is not None else ""
        self.box.markdown(f"{self.MARKS.get(state, '')} {label}{took}")

    def done(self, label: str, state: str = "complete") -> None:
        self.box.update(label=label, state=state, expanded=False)


def save_upload(uploaded) -> Path:
    """Store an uploaded file under uploads/<content hash>/<name>; the same file is stored once."""
    data = uploaded.getvalue()
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(uploaded.name).name) or "upload.csv"
    folder = uploads_dir() / hashlib.sha256(data).hexdigest()[:16]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if not path.exists():
        path.write_bytes(data)
    return path


def chart_frame(frame: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Numeric columns, thinned to at most MAX_CHART_POINTS rows so the chart stays fast."""
    numeric = frame.apply(pd.to_numeric, errors="coerce").dropna(axis=1, how="all")
    if len(numeric) <= MAX_CHART_POINTS:
        return numeric, ""
    step = -(-len(numeric) // MAX_CHART_POINTS)
    return numeric.iloc[::step], f"Every {step}th point of {len(numeric):,} is drawn."


def registry() -> Path:
    return default_registry()


def analyst_model(cfg: dict) -> str | None:
    """The model the analyst agents share. On a local server it is the sidebar's model (the one the server runs).
    In the cloud the sidebar's default is the import agent's model, so the analyst keeps its own tested default
    unless the manager typed another model; single agents can still be changed under Per-Agent Models."""
    if cfg["backend"] == "local" or (cfg["model"] and cfg["model"] != DEFAULT_MODELS.get(cfg["backend"])):
        return cfg["model"]
    return None


def analyst_settings(cfg: dict) -> AnalystSettings:
    """Apply the Discuss page's per-agent overrides to the shared model settings."""
    from analyst_agents.config import ROLES, AnalystSettings

    if cfg["backend"] == "claude":
        raise ValueError("The analyst agents run on OpenRouter or a local model; pick one of those on the left.")
    return AnalystSettings.from_env(
        backend=cfg["backend"], model=analyst_model(cfg), base_url=cfg["base_url"], privacy=cfg["privacy"],
        models={role: st.session_state.get(f"analyst_model_{role}", "").strip() for role in ROLES},
        efforts={role: st.session_state[f"analyst_effort_{role}"] for role in ROLES
                 if f"analyst_effort_{role}" in st.session_state},
    )
