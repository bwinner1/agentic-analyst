"""Score an Import plan by the dataset it produces, against the accepted plans of a test file.

Two plans that give the same dataset are equally right, however they are written ('iso' or an explicit
format, \\d or [0-9], location_id or location_name as the entity). So the score compares datasets:

- outcome:  import, not_time_series or unsupported_layout, as expected.
- times:    the same Records with the same times (Records are matched by content, not by name).
- signals:  every required expected signal is there, matched by what it reads (column, multiply_by,
            aggregate), with the same values in every Record. Signals listed as optional may be left out.
- dataset correct = outcome right, times right, every required signal there with the right values.
Units and kinds are scored separately; extra signals are reported, not counted as wrong data.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field

import numpy as np

from .dry_run import DryRunReport, PreparedRecord
from .schema import ImportPlan, SignalSpec

NAN_MARK = -9.87654321e300          # stands for a missing value when values are compared as bytes


@dataclass
class Score:
    case: str
    expected_outcome: str
    outcome: str | None
    outcome_correct: bool
    dataset_correct: bool = False
    matched_plan: str | None = None    # which accepted plan the dataset matched (or came closest to)
    times_correct: bool = False
    signals_required: int = 0
    signals_found: int = 0
    signals_correct: int = 0           # found and with the right values
    missing_signals: list[str] = field(default_factory=list)
    wrong_values: list[str] = field(default_factory=list)
    extra_signals: list[str] = field(default_factory=list)
    units_correct: int = 0
    units_checked: int = 0
    kinds_correct: int = 0
    kinds_checked: int = 0
    detail: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def signal_key(sig: SignalSpec) -> tuple:
    """What a signal reads: its columns (in any order) and how rows combine."""
    return (frozenset(c for c in (sig.column, sig.multiply_by) if c is not None), sig.aggregate)


def _label(sig: SignalSpec) -> str:
    return sig.column or "(row count)" if sig.multiply_by is None else f"{sig.column} x {sig.multiply_by}"


def _canon(values: np.ndarray) -> bytes:
    """Values as comparable bytes: numbers rounded to 6 decimals; codes such as '1' compare equal to 1.0."""
    if values.dtype == object:
        try:
            values = np.array([np.nan if v is None else float(v) for v in values], dtype="float64")
        except (TypeError, ValueError):
            return repr(tuple(values.tolist())).encode()
    rounded = np.round(values.astype("float64"), 6)
    return np.where(np.isnan(rounded), NAN_MARK, rounded).tobytes()


def _records(report: DryRunReport) -> list[PreparedRecord]:
    return report.records if report is not None and report.ok else []


def _signature(rec: PreparedRecord, index: dict[tuple, int], keys: list[tuple]) -> tuple:
    return (rec.times.tobytes(),) + tuple(_canon(rec.series[index[k]].values) for k in keys)


def _compare(case: dict, expected: ImportPlan, exp_report: DryRunReport, plan: ImportPlan,
             report: DryRunReport) -> Score:
    score = Score(case["id"], expected.outcome, plan.outcome, True)
    optional = set(case.get("optional_signals", []))
    exp_index = {signal_key(s): i for i, s in enumerate(expected.signals)}
    got_index = {}
    for i, s in enumerate(plan.signals):
        got_index.setdefault(signal_key(s), i)
    exp_recs, got_recs = _records(exp_report), _records(report)

    required = [k for k, i in exp_index.items() if expected.signals[i].column not in optional]
    found = [k for k in exp_index if k in got_index]
    score.signals_required = len(required)
    score.signals_found = len([k for k in required if k in got_index])
    score.missing_signals = [_label(expected.signals[exp_index[k]]) for k in required if k not in got_index]
    score.extra_signals = [_label(plan.signals[i]) for k, i in got_index.items() if k not in exp_index]
    score.times_correct = Counter(r.times.tobytes() for r in exp_recs) == Counter(r.times.tobytes() for r in got_recs)

    for k in found:
        same = (Counter(_signature(r, exp_index, [k]) for r in exp_recs)
                == Counter(_signature(r, got_index, [k]) for r in got_recs))
        if same:
            score.signals_correct += k in required
        else:
            score.wrong_values.append(_label(expected.signals[exp_index[k]]))
        exp_sig, got_sig = expected.signals[exp_index[k]], plan.signals[got_index[k]]
        accepted = case.get("accepted_units", {}).get(exp_sig.column, [exp_sig.unit])
        score.units_checked += 1
        score.units_correct += got_sig.unit in accepted or got_sig.unit == exp_sig.unit
        score.kinds_checked += 1
        score.kinds_correct += got_sig.kind == exp_sig.kind

    # all found signals together, so the values also line up Record by Record
    together = (Counter(_signature(r, exp_index, found) for r in exp_recs)
                == Counter(_signature(r, got_index, found) for r in got_recs))
    score.dataset_correct = (score.times_correct and not score.missing_signals and not score.wrong_values and together)
    problems = []
    if not score.times_correct:
        problems.append(f"times differ ({len(got_recs)} Records, {sum(len(r.times) for r in got_recs):,} times; "
                        f"expected {len(exp_recs)}, {sum(len(r.times) for r in exp_recs):,})")
    if score.missing_signals:
        problems.append(f"missing {score.missing_signals}")
    if score.wrong_values:
        problems.append(f"different values in {score.wrong_values}")
    score.detail = "; ".join(problems) or "dataset as expected"
    return score


def score_plan(case: dict, plan: ImportPlan | None, report: DryRunReport | None,
               accepted: list[tuple[str, ImportPlan, DryRunReport]]) -> Score:
    """Score one plan (and its Dry run) against the accepted plans of `case` (the canonical one first)."""
    expected_outcome = accepted[0][1].outcome
    if plan is None:
        return Score(case["id"], expected_outcome, None, False, detail="no valid plan")
    if plan.outcome != expected_outcome:
        return Score(case["id"], expected_outcome, plan.outcome, False,
                     detail=f"outcome {plan.outcome}, expected {expected_outcome}")
    if expected_outcome != "import":
        return Score(case["id"], expected_outcome, plan.outcome, True, dataset_correct=True, detail="outcome as expected")
    if report is None or not report.ok:
        n = len(report.errors) if report is not None else 0
        return Score(case["id"], expected_outcome, plan.outcome, True, detail=f"the plan fails the Dry run ({n} error(s))")
    best: Score | None = None
    for name, expected, exp_report in accepted:
        score = _compare(case, expected, exp_report, plan, report)
        score.matched_plan = name
        rank = (score.dataset_correct, score.times_correct, score.signals_correct)
        if best is None or rank > (best.dataset_correct, best.times_correct, best.signals_correct):
            best = score
    assert best is not None
    return best
