"""Benchmark integrity: nothing the models are sent by the engine itself may carry a benchmark answer.

The prompts and the JSON-schema descriptions (sent with every structured call) use neutral examples from another
domain; the Sensor Hero Case's ids, files, numbers and dates, and DABStep's names, must not appear in them.
"""

from __future__ import annotations

import json
import re

from analyst_agents import orchestrator
from analyst_agents.agents import code_analyst, doc_extractor, planner, verifier
from analyst_agents.schemas import DocExtractionResult, InvestigationPlan, VerifierOutput

HERO_AND_DABSTEP = [
    r"S-?40[0-9]", r"WO-?90\d\d", r"wo_90\d\d", r"\b71\.4\b", r"\b85(?:\.0)?\s*°", r"18[,']?500", r"\b13\.6\b",
    r"\b305\b", r"\b1[,']?240\b", r"\b2026\b", r"[Ss]upplier", r"Hall[ _]?3", r"Line 3", r"S402", r"s402",
    r"WC-2026", r"max_operating_temp", r"G RMS", r"g_rms", r"[Mm]artinis", r"[Cc]rossfit", r"[Bb]elles",
    r"[Gg]lobal[Cc]ard", r"[Nn]ex[Pp]ay", r"[Ss]wift[Cc]harge", r"[Tt]ransact[Pp]lus", r"Adyen", r"DABStep",
    r"AlpenSens", r"TempPro", r"\b89\.2\b", r"\b69\.8\b", r"\b28\.2\b", r"\bCHF\b", r"continuous operating",
    r"payments\.csv", r"fees\.json", r"merchant_data", r"manual\.md", r"acquirer_countries", r"merchant_category",
]


def _model_facing_text() -> str:
    # Every module-level string constant of the agents and the orchestrator, so a new prompt is covered without
    # being listed here (the engine's own model-facing text is all in such constants).
    modules = (planner, doc_extractor, code_analyst, verifier, orchestrator)
    prompts = [value for module in modules for name, value in vars(module).items()
               if name.isupper() and isinstance(value, str)]
    schemas = [json.dumps(model.model_json_schema(), ensure_ascii=False)
               for model in (InvestigationPlan, DocExtractionResult, VerifierOutput)]
    return "\n".join(prompts + schemas)


def test_prompts_and_schema_descriptions_carry_no_benchmark_answers():
    text = _model_facing_text()
    found = sorted({match.group(0) for pattern in HERO_AND_DABSTEP for match in re.finditer(pattern, text)})
    assert not found, f"benchmark-specific text in model-facing prompts or schemas: {found}"
