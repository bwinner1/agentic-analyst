"""Ask the analyst one question from the command line (the live smoke test; the UI uses the same call).

    python -m analyst_agents "Supplier says the sensor broke because it was too hot. True?"
    python -m analyst_agents "..." --backend local --model gemma4:e2b --privacy masked
    python -m analyst_agents "..." --datasets hero/production-sensor-s402 --docs procurement/s402_sensor_datasheet

By default every dataset in the registry and every document in the store is a source.
"""

from __future__ import annotations

import argparse
import json
import sys

from timenet_import.__main__ import load_env

from .config import AnalystSettings
from .orchestrator import run_question
from .workspace import Workspace


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m analyst_agents", description=__doc__.splitlines()[0])
    parser.add_argument("question")
    parser.add_argument("--backend", choices=["openrouter", "local"])
    parser.add_argument("--model")
    parser.add_argument("--base-url")
    parser.add_argument("--privacy", choices=["full", "masked", "schema"])
    parser.add_argument("--datasets", nargs="*", help="dataset ids (default: all)")
    parser.add_argument("--docs", nargs="*", help="document ids (default: all)")
    parser.add_argument("--question-id")
    parser.add_argument("--json", action="store_true", help="print the whole response as JSON")
    args = parser.parse_args(argv)
    load_env()

    settings = AnalystSettings.from_env(backend=args.backend, model=args.model, base_url=args.base_url,
                                        privacy=args.privacy)
    everything = Workspace.everything(registry=settings.registry)
    ws = Workspace(args.datasets if args.datasets is not None else everything.dataset_ids,
                   args.docs if args.docs is not None else everything.doc_ids,
                   registry=settings.registry, store=everything.store)
    print(f"Sources: {len(ws.dataset_ids)} dataset(s), {len(ws.doc_ids)} document(s) · privacy {settings.privacy} · "
          + ", ".join(f"{r} {c.label}" for r, c in settings.agents.items()), file=sys.stderr)

    def status(step, label, state, seconds):
        took = f" ({seconds:.1f} s)" if seconds is not None else ""
        print(f"  [{state:>8}] {step:<9} {label}{took}", file=sys.stderr)

    response = run_question(args.question, ws, settings=settings, on_status=status, question_id=args.question_id)
    if args.json:
        print(response.model_dump_json(indent=1))
        return 0
    a = response.audit
    print(f"\n{response.verdict_badge or response.status.upper()}: {response.verdict_title}\n")
    print(response.summary_markdown)
    if response.recommended_action:
        print(f"\nNext step: {response.recommended_action}")
    if response.claims:
        print("\nFact check:")
        for c in response.claims:
            print(f"  {'PASS' if c.passed else 'FAIL'}  {c.label}: {c.shown_value} (computed {c.computed_value}; "
                  f"{c.source_file} {c.reference})")
    print(f"\nstatus {response.status} · {a.total_duration_sec:.1f} s · claims {a.claims_passed}/{a.claims_total} · "
          f"external calls {a.external_network_calls} · LLM calls {a.llm_calls} · tokens {a.prompt_tokens}+"
          f"{a.completion_tokens} · API cost {a.api_cost_usd if a.api_cost_usd is not None else 'n/a'} USD")
    print("stages: " + ", ".join(f"{t.stage} {t.duration_sec:.1f}s ({t.model_used}@{t.reasoning_effort}"
                                 f"{', ' + str(t.retries) + ' retries' if t.retries else ''})" for t in a.stage_timings))
    if a.gate_notes:
        print("notes: " + json.dumps(a.gate_notes, ensure_ascii=False))
    print(f"chart: {response.chart_path}\nrun: {response.run_dir}")
    return 0 if response.status in ("answered", "out_of_coverage", "needs_clarification") else 1


if __name__ == "__main__":
    raise SystemExit(main())
