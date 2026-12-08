"""Agentic Analyst v2: a question in plain English, an answer whose every number was computed by code.

    planner (Agent 1) -> doc_extractor (Agent 2, parallel per document) -> code_analyst (Agent 3)
        -> offline sandbox -> verifier (Agent 4: deterministic Gate 1 + model audit Gate 2) -> answer

The control plane is plain Python (`orchestrator.py`), not a model: it owns retries, timers, the audit log
and the Check Gate that every answer must pass. Contracts shared by all modules live in `schemas.py`;
models, privacy and cost settings in `config.py`.
"""
