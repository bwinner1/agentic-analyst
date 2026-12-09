"""Track A: evaluate the analyst on the synthetic Sensor Hero Case."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from textwrap import shorten
from urllib.parse import quote

from timenet_import.__main__ import load_env

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    load_env()  # config reads the local cost estimate when the engine is imported

from analyst_agents import config
from analyst_agents.documents import DocumentStore
from analyst_agents.figures import date_tokens, number_tokens, same_written_date, written_parts
from analyst_agents.schemas import AnalystResponse
from analyst_agents.workspace import Workspace

from benchmarks import benchmark_common as common
from benchmarks import sensor_questions as sensor
from benchmarks.generate_sensor_case import DATASETS, DOCUMENTS, HERO_DIR, generate, load_into_registries

HERO_REGISTRY = common.EXTERNAL_DIR / "hero_registry"
MANUAL_TEMPLATE = common.BENCHMARK_DIR / "manual_baseline_template.csv"
MANUAL_ASSUMPTION = "business-plan assumption (2 analyst hours)"
CSV_COLUMNS = (
    "id", "status", "agent_sec", "wall_sec", "manual_sec", "manual_source", "speedup_pct", "nums_correct",
    "nums_total", "verdict_ok", "traceable", "external_calls", "claims_passed", "claims_total", "code_retries",
    "verifier_loops", "llm_calls", "prompt_tokens", "completion_tokens", "api_cost_usd", "run_id", "error",
)
VERDICTS = {
    "REJECTED": {"NO", "FALSE"},
    "YES": {"YES", "TRUE", "EXCEEDED", "CONFIRMED"},
    "NO": {"NO", "FALSE", "NOT", "WITHIN", "NORMAL"},
}


def hero_workspace(registry: Path | None = None, *, hero_dir: Path | None = None) -> Workspace:
    hero_dir = HERO_DIR if hero_dir is None else hero_dir
    registry = HERO_REGISTRY if registry is None else registry.resolve()
    sources = [source["file"] for source in DATASETS.values()] + list(DOCUMENTS)
    if not all((hero_dir / name).is_file() for name in [*sources, "manifest.json"]):
        generate(hero_dir)
    docs_root = registry.parent / f"{registry.name}_docs"
    loaded = load_into_registries(hero_dir, registry=registry, docs_root=docs_root)
    return Workspace(loaded["datasets"], loaded["documents"], registry=registry, store=DocumentStore(docs_root))


def _scalars(value: object) -> Iterator[object]:
    if isinstance(value, list):
        for item in value:
            yield from _scalars(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _scalars(item)
    else:
        yield value


def _values(response: AnalystResponse) -> Iterator[object]:
    for key, value in response.computed_values.items():
        if not key.startswith("_"):
            yield from _scalars(value)
    for claim in response.claims:
        yield claim.computed_value
        yield claim.shown_value
    yield response.final_answer
    yield from (fact.numeric_value for fact in response.extracted_facts)


def _numbers(values: Iterator[object]) -> Iterator[float]:
    for value in values:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if math.isfinite(value):
                yield float(value)
        elif isinstance(value, str):
            yield from (token.value for token in number_tokens(value))


def number_matches(expected: float, candidates: list[float]) -> bool:
    tolerance = max(0.05, 1e-3 * abs(expected))
    return any(abs(found - expected) <= tolerance + 1e-12 for found in candidates)


def string_matches(expected: str, text: str) -> bool:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?", expected):
        return expected.casefold() in text.casefold()
    target = written_parts(expected)
    if not target:
        return False
    written = [parts for token in date_tokens(text) if (parts := written_parts(token))]
    dates = [parts for parts in written if {"month", "day"} <= parts.keys()
             and all(parts[key] == target[key] for key in ("year", "month", "day") if key in parts)]
    if "hour" not in target:
        return bool(dates)
    matching_time = any(
        all(parts.get(key) == target[key] for key in ("hour", "minute"))
        for parts in written if "month" not in parts or parts in dates
    )
    return bool(dates) and matching_time


CONTRADICTS = {
    "YES": {"NO", "FALSE", "NOT", "NEVER", "REJECTED", "WITHIN"},
    "NO": {"YES", "TRUE", "CONFIRMED", "EXCEEDED"},
    "REJECTED": {"YES", "TRUE", "CONFIRMED", "EXCEEDED"},
}


def _words(value: object) -> list[str]:
    return re.findall(r"[A-Z]+", str(value).upper())


def contradicts(expected: str, response: AnalystResponse) -> bool:
    """The code's verdict or the badge states the opposite, or the headline opens with it ("YES - ..." for a NO)."""
    opposite = CONTRADICTS[expected]
    structured = [_words(value) for value in (response.computed_values.get("verdict"), response.verdict_badge)
                  if value is not None]
    if any(opposite.intersection(words) for words in structured):
        return True
    lead = _words(response.verdict_title)[:1]
    return bool(lead) and lead[0] in opposite and lead[0] in {"YES", "NO", "TRUE", "FALSE"}


def verdict_matches(expected: str, response: AnalystResponse) -> bool:
    if contradicts(expected, response):
        return False
    values = (response.computed_values.get("verdict"), response.verdict_badge, response.verdict_title)
    for value in values:
        text = str(value).strip().upper().replace("_", " ")
        if expected == "REJECTED":
            if "REJECT" in text or text in VERDICTS[expected]:
                return True
            continue
        if expected == "YES" and re.search(r"\b(?:NO|FALSE|NOT|NEVER)\b", text):
            continue
        if VERDICTS[expected].intersection(re.findall(r"[A-Z]+", text)):
            return True
    return False


def _narrative(response: AnalystResponse) -> list[str]:
    return [response.verdict_title, response.summary_markdown, response.recommended_action or "",
            response.final_answer or ""]


def no_hallucinated_numbers(question: str, response: AnalystResponse, coverage_dates: list[str]) -> bool:
    values = [*_values(response), *_narrative(response), response.verdict_badge or ""]
    values.extend(claim.label for claim in response.claims)
    values.extend(fact.value for fact in response.extracted_facts)
    known_numbers = {token.value for token in number_tokens(question)}
    known_dates = date_tokens(question) + coverage_dates
    return (all(value in known_numbers for value in _numbers(iter(values)))
            and all(any(same_written_date(token, known) for known in known_dates)
                    for value in values if isinstance(value, str) for token in date_tokens(value)))


COUNT_WORDS = {word: float(value) for value, word in enumerate(
    ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"))}


def stated_count(count: float, nouns: str, response: AnalystResponse) -> bool:
    """The text the manager reads states the count, in digits or in words, directly before what it counts
    ("1 work order", "exactly one maintenance job"); a stray number ("page 1", a list's "1.") is not a count, and
    neither is a part of a set ("one of the jobs", "one other job", "one more job"). Other counts of the same thing
    may appear for another scope (2 orders in the whole month). A narrative that never states it fails."""
    amount = rf"\d+|{'|'.join(COUNT_WORDS)}"
    part = r"(?:of|other|more|additional|further)\b"
    found = [COUNT_WORDS.get(match.group(1).lower(), None) if match.group(1).isalpha() else float(match.group(1))
             for text in _narrative(response)
             for match in re.finditer(rf"(?<![\w.,])({amount})\s+(?:(?!{part})[A-Za-z-]+\s+){{0,3}}?(?:{nouns})\b",
                                      text.replace("**", ""), flags=re.IGNORECASE)]
    return any(abs(value - count) < 1e-9 for value in found)


@dataclass(frozen=True)
class HeroScore:
    status_ok: bool
    nums_correct: int
    nums_total: int
    verdict_ok: bool


def score_response(question: sensor.HeroQuestion, reference: dict, response: AnalystResponse | None,
                   coverage_dates: list[str]) -> HeroScore:
    expected_numbers = reference["numbers"].values()
    if response is None:
        return HeroScore(False, 0, len(expected_numbers), False)
    numbers = list(_numbers(_values(response)))
    text = "\n".join([*_narrative(response), str(response.computed_values), str(response.claims)])
    strings_ok = all(string_matches(value, text) for value in reference["strings"].values())
    status_ok = response.status == reference["status"]
    stated_ok = all(stated_count(count, nouns, response) for count, nouns in reference.get("stated", {}).values())
    if question.id == "Q10":
        verdict_ok = response.status == "out_of_coverage" and no_hallucinated_numbers(
            question.question, response, coverage_dates
        )
    elif reference["verdict"]:
        verdict_ok = status_ok and strings_ok and stated_ok and verdict_matches(reference["verdict"], response)
    else:
        verdict_ok = status_ok and strings_ok and stated_ok
    # Numbers count only on an answered run: a run that showed the manager no number has none right.
    correct = sum(number_matches(value, numbers) for value in expected_numbers) if response.status == "answered" else 0
    return HeroScore(status_ok, correct, len(expected_numbers), verdict_ok)


def manual_timings(path: Path) -> dict[str, float]:
    timings = {}
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                try:
                    seconds = float(row["manual_sec"] or "")
                except ValueError:
                    continue
                if math.isfinite(seconds) and seconds > 0:
                    timings[row["id"]] = seconds
    return timings


def _coverage_dates(workspace: Workspace, response: AnalystResponse) -> list[str]:
    # The coverage message uses the first and last dates of the selected datasets.
    chosen = response.plan.selected_datasets if response.plan else workspace.dataset_ids
    span = workspace.coverage(chosen) if chosen else None
    return [stamp.date().isoformat() for stamp in span] if span else []


def _summary(rows: list[dict], settings: config.AnalystSettings, started: str, selected: int, manual_link: str) -> str:
    count = len(rows)
    suite_size = len(sensor.QUESTIONS)
    manual_sources = Counter(row["manual_source"] for row in rows)
    manual = ", ".join(f"{n} {source}" for source, n in manual_sources.items())
    nums_correct = sum(row["nums_correct"] for row in rows)
    nums_total = sum(row["nums_total"] for row in rows)
    verdicts = sum(row["verdict_ok"] for row in rows)
    self_service = sum(row["status"] == "answered" or (row["status"] == "out_of_coverage" and row["verdict_ok"])
                       for row in rows)
    median_sec, _ = common.timing_stats(row["agent_sec"] for row in rows if row["agent_sec"] is not None)
    median_speedup, _ = common.timing_stats(row["speedup_pct"] for row in rows if row["speedup_pct"] is not None)
    answered = [row for row in rows if row["status"] == "answered"]
    costs = [row["api_cost_usd"] for row in answered if row["api_cost_usd"] is not None]
    cost = common.display(sum(costs) / len(costs) if costs else None, " USD", decimals=6)
    if len(costs) < len(answered):
        cost += f" ({len(costs)}/{len(answered)} answered questions have known cost)"
    unknown_calls = sum(row["external_calls"] is None for row in rows)
    external = str(sum(row["external_calls"] or 0 for row in rows)) if unknown_calls < count else "n/a"
    if unknown_calls:
        external += f" ({unknown_calls} missing audit records)"
    local = settings.is_local_inference
    estimate = (f"{config.EST_LOCAL_COST_CHF:.2f} CHF (business-plan estimate)" if local else "n/a")
    lines = ["## Sensor Hero Case (Track A)", "", f"Run date (UTC) — {started}", "",
             common.settings_lines(settings), "", f"Completed {count}/{selected} selected questions from the {suite_size}-question suite.",
             "", "| ID | Question | Status | Agent s | Verdict ok | Numbers | Traceable | External calls |",
             "| --- | --- | --- | ---: | --- | --- | --- | ---: |"]
    for row in rows:
        agent = common.display(row["agent_sec"])
        if (row["agent_sec"] or 0) > 60 or row["wall_sec"] > 60:
            agent += f" **Over 60 s** (wall {row['wall_sec']:.2f} s)"
        calls = row["external_calls"] if row["external_calls"] is not None else "n/a"
        lines.append(f"| {row['id']} | {row['question_short']} | {row['status']} | {agent} | "
                     f"{row['verdict_ok']} | {row['nums_correct']}/{row['nums_total']} | {row['traceable']} | {calls} |")
    lines.extend(["", f"- Median agent time — {common.display(median_sec, ' s')}.",
                  f"- Median speedup vs manual — {common.display(median_speedup, '%', decimals=1)}. "
                  f"Baseline sources by question — {manual}. [Manual baseline template]({manual_link})",
                  f"- Numeric accuracy — {nums_correct}/{nums_total} ({common.percentage(nums_correct, nums_total)}).",
                  f"- Verdicts correct — {verdicts}/{suite_size}.",
                  f"- Self-service proxy — {self_service}/{suite_size} answered or correctly declined without clarification.",
                  f"- Traceability — {common.percentage(sum(row['traceable'] for row in rows), count)} of evaluated questions.",
                  f"- External model calls — {external}. Local inference — {'yes' if local else 'no'}.",
                  f"- Estimated local cost per answer — {estimate}.", f"- Estimated API cost per answer (tokens at list price) — {cost}."])
    return "\n".join(lines)


_FLOATS = ("agent_sec", "wall_sec", "manual_sec", "speedup_pct", "api_cost_usd")
_INTS = ("nums_correct", "nums_total", "external_calls", "claims_passed", "claims_total", "code_retries",
         "verifier_loops", "llm_calls", "prompt_tokens", "completion_tokens")


def _finished_rows(out: Path, folder: Path, settings: config.AnalystSettings, questions: list,
                   references: dict, workspace: Workspace) -> tuple[list[dict], str | None] | None:
    """Rows of an earlier invocation that finished (any status but "error"), re-scored from their saved responses
    with the current scorer. None if one was run with other models, efforts, privacy or fact sheets than `settings`."""
    path = out / "kpi_results.csv"
    if not path.is_file():
        return [], None
    wanted = {question.id: question for question in questions}
    labels = {role: cfg.label for role, cfg in settings.agents.items()}
    rows, started = [], None
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("status") in (None, "", "error") or row["id"] not in wanted:
                continue
            saved = json.loads((folder / f"{row['id']}.json").read_text(encoding="utf-8"))
            response = AnalystResponse.model_validate(saved)
            audit = response.audit
            if audit.models != labels or audit.privacy_level != settings.privacy or \
                    bool(audit.fact_sheets) != settings.fact_sheets:     # a record from before them: off
                return None
            started = min(started or audit.timestamp_utc, audit.timestamp_utc)
            for key in _FLOATS:
                row[key] = float(row[key]) if row.get(key) else None
            for key in _INTS:
                row[key] = int(row[key]) if row.get(key) else None
            question = wanted[row["id"]]
            coverage = _coverage_dates(workspace, response) if question.id == "Q10" else []
            score = score_response(question, references[question.id], response, coverage)
            row.update(nums_correct=score.nums_correct, nums_total=score.nums_total, verdict_ok=score.verdict_ok,
                       traceable=common.traceable(
                           response, decline_expected=references[question.id]["status"] == "out_of_coverage"),
                       error=row.get("error") or None)
            rows.append(row)
    return rows, started


def main(argv: list[str] | None = None) -> int:
    if __name__ != "__main__":
        load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    common.add_common_args(parser)
    parser.add_argument("--registry", type=Path, help="TimeNet registry for the five hero datasets")
    parser.add_argument("--resume", action="store_true",
                        help="keep questions an earlier invocation finished (same settings) and run the rest")
    parser.add_argument("--batch", type=int, default=None,
                        help="run at most this many new questions in this invocation (use with --resume)")
    args = parser.parse_args(argv)
    settings = common.settings_from_args(args)
    only = common.only_ids(args.only)
    questions = [question for question in sensor.QUESTIONS if only is None or question.id in only][:args.limit]
    if not questions:
        parser.error("no Sensor Hero Case questions selected")
    workspace = hero_workspace(args.registry)
    settings.registry = workspace.registry
    if args.dry_run:
        print(f"Track A dry run | {len(workspace.dataset_ids)} datasets, {len(workspace.doc_ids)} documents | "
              f"{len(questions)} questions")
        for question in questions:
            print(f"{question.id} {question.question}")
        return 0

    references = {question.id: sensor.reference(question.id, HERO_DIR) for question in questions}
    manual = manual_timings(MANUAL_TEMPLATE)
    folder = common.result_folder(args.out, "track_a")
    try:
        manual_link = quote(Path(os.path.relpath(MANUAL_TEMPLATE, args.out)).as_posix())
    except ValueError:  # the template and --out can be on different Windows drives
        manual_link = MANUAL_TEMPLATE.resolve().as_uri()
    started = common.utc_now()
    kept: list[dict] = []
    if args.resume:
        finished = _finished_rows(args.out, folder, settings, questions, references, workspace)
        if finished is None:
            print("Cannot --resume: the finished questions were run with other models, efforts, privacy or fact "
                  "sheets; start a fresh run instead.", file=sys.stderr)
            return 2
        kept, first = finished
        if kept:
            started = f"{first} to {common.utc_now()}"
    done = {row["id"] for row in kept}
    todo = [question for question in questions if question.id not in done]
    if args.batch is not None:
        todo = todo[:max(0, args.batch)]
    by_id = {question.id: question for question in questions}
    rows = [dict(row, question_short=common.markdown_cell(shorten(by_id[row["id"]].question, width=82)))
            for row in kept]
    with (args.out / "kpi_results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in kept:              # questions finished by an earlier invocation (--resume)
            writer.writerow({key: row.get(key) for key in CSV_COLUMNS})
        stream.flush()
        if kept:
            common.write_summary_section(args.out / common.SUMMARY_NAME, "TRACK-A",
                                         _summary(rows, settings, started, len(questions), manual_link))
        for question in todo:
            timed = common.ask(question.question, workspace, settings, question.id)
            response = timed.response
            audit = response.audit if response else None
            coverage = _coverage_dates(workspace, response) if response and question.id == "Q10" else []
            score = score_response(question, references[question.id], response, coverage)
            agent_sec = audit.total_duration_sec if audit else None
            manual_sec = manual.get(question.id, config.MANUAL_BASELINE_SEC)
            row = {"id": question.id, "status": response.status if response else "error", "agent_sec": agent_sec,
                   "wall_sec": timed.wall_sec, "manual_sec": manual_sec,
                   "manual_source": "stopwatch" if question.id in manual else MANUAL_ASSUMPTION,
                   "speedup_pct": 100 * (1 - agent_sec / manual_sec) if agent_sec is not None else None,
                   "nums_correct": score.nums_correct, "nums_total": score.nums_total, "verdict_ok": score.verdict_ok,
                   "traceable": response is not None and common.traceable(
                       response, decline_expected=references[question.id]["status"] == "out_of_coverage"),
                   "external_calls": audit.external_network_calls if audit else None, "error": timed.error}
            for field in ("claims_passed", "claims_total", "code_retries", "verifier_loops", "llm_calls",
                          "prompt_tokens", "completion_tokens", "api_cost_usd", "run_id"):
                row[field] = getattr(audit, field) if audit else None
            common.save_response(folder / f"{question.id}.json", timed, settings)
            writer.writerow(row)
            stream.flush()
            rows.append(dict(row, question_short=common.markdown_cell(shorten(question.question, width=82))))
            common.write_summary_section(args.out / common.SUMMARY_NAME, "TRACK-A",
                                         _summary(rows, settings, started, len(questions), manual_link))
            common.progress(question.id, row["status"], agent_sec, timed.wall_sec,
                            f"verdict {score.verdict_ok}, numbers {score.nums_correct}/{score.nums_total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
