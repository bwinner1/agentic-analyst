"""Shared by every page: page setup, the model settings in the sidebar, and file and chart helpers."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import pandas as pd
import streamlit as st

from timenet_import.__main__ import load_env
from timenet_import.backends import DEFAULT_MODELS, LOCAL_DEFAULT_URL
from timenet_import.catalog import REPO, default_registry
from timenet_import.privacy import PRIVACY_LEVELS

MAX_CHART_POINTS = 4000


def uploads_dir() -> Path:
    return Path(os.environ.get("TIMENET_IMPORT_UPLOADS", REPO / "uploads"))


def logs_dir() -> Path:
    return Path(os.environ.get("TIMENET_IMPORT_LOGS", REPO / "import_logs"))


PRIVACY_HELP = {
    "full": "The model sees sample rows and values. Best results; use with a local model or public data.",
    "masked": "Values are sent only as shapes (10/03/2004 becomes dd/dd/dddd); no file name. "
              "Column names and missing-value codes stay readable.",
    "schema": "Only column names, counts and formats; no rows, values or file name. "
              "Missing-value codes such as -999 cannot be found.",
}
KEYS = {"openrouter": "OPENROUTER_API_KEY", "claude": "ANTHROPIC_API_KEY"}


def page_setup(title: str = "Agentic Analyst") -> None:
    st.set_page_config(page_title=title, page_icon=":material/monitoring:", layout="wide",
                       initial_sidebar_state="expanded")
    load_env()


def model_settings(side=st) -> dict:
    """Which model writes the plan and what it may see, drawn where `side` writes (st, st.sidebar or a
    container). Kept in session state."""
    state = st.session_state
    state.setdefault("cfg_backend", "openrouter")
    state.setdefault("cfg_privacy", "masked")
    side.markdown("**Model**")
    kinds = ["openrouter", "local", "claude"]
    labels = {"openrouter": "OpenRouter (cloud)", "local": "Local model (this machine)", "claude": "Claude (Anthropic)"}
    state.cfg_backend = side.radio("Backend", kinds, index=kinds.index(state.cfg_backend), format_func=labels.get)
    backend = state.cfg_backend
    default_model = DEFAULT_MODELS.get(backend, os.environ.get("LOCAL_LLM_MODEL", ""))
    state.setdefault(f"cfg_model_{backend}", default_model)
    state[f"cfg_model_{backend}"] = side.text_input("Model", value=state[f"cfg_model_{backend}"],
                                                    help="The model's name as the server knows it.")
    base_url = None
    if backend == "local":
        state.setdefault("cfg_base_url", os.environ.get("LOCAL_LLM_BASE_URL", LOCAL_DEFAULT_URL))
        state.cfg_base_url = side.text_input("Server URL", value=state.cfg_base_url,
                                             help="An OpenAI-compatible server such as Ollama; the file never leaves this machine.")
        base_url = state.cfg_base_url
    else:
        key = KEYS[backend]
        side.caption(f"{key}: {'set' if os.environ.get(key) else 'not set (add it to .env)'}")
    side.markdown("**Privacy**")
    state.cfg_privacy = side.radio("What the model may see", list(PRIVACY_LEVELS),
                                   index=list(PRIVACY_LEVELS).index(state.cfg_privacy))
    side.caption(PRIVACY_HELP[state.cfg_privacy])
    return {"backend": backend, "model": state[f"cfg_model_{backend}"] or None, "base_url": base_url,
            "privacy": state.cfg_privacy}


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
