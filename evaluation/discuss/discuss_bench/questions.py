"""Questions about a dataset whose answers code computes from the data.

Every question comes from a template with parameters chosen at random (with a fixed seed) and has one
right answer: a number (with a tolerance), a date (a day, month or year), a name from a known list, or yes
or no. An instance whose answer would be unclear is skipped, not asked: a tie for the highest value, two
candidates within a few percent of each other, a value right at a threshold. So a wrong answer is wrong,
not a matter of reading the question differently.

The ground truth never comes from a model: `how` says, for people checking a question, how it was computed.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from timenet_import.catalog import LoadedDataset

from .specs import BenchDataset

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
ORDINAL = {1: "highest", 2: "second highest", 3: "third highest"}
MAX_RECORDS = 10          # questions about one record pick among the ten largest (Basel has 77, many tiny)


@dataclass
class Question:
    id: str
    dataset: str                     # key in specs.DATASETS
    dataset_id: str
    template: str
    level: str                       # easy | medium | hard
    text: str                        # the question; the answer format is added by answers.instruction()
    answer_type: str                 # number | date | label | yes_no
    answer: str | float
    granularity: str | None = None   # dates: day | month | year
    tolerance: dict | None = None    # numbers: {"abs": a, "rel": r}; right if within either
    options: list[str] | None = None # labels: the allowed answers
    records: list[str] | None = None # the records the question is about (None: all)
    signals: list[str] | None = None # the signals it is about
    how: str = ""
    version: int = 1                 # 1: basic questions; 2: harder ones (discuss_bench/harder.py)
    start: str | None = None         # the span the question is about ("2012-01-01 00:00"), if not the whole history;
    end: str | None = None           # the plain LLM gets the table of this span only

    def to_json(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None and (k, v) != ("version", 1)}

    @classmethod
    def from_json(cls, row: dict) -> "Question":
        return cls(**row)


# --- helpers --------------------------------------------------------------------------------------------

def _series(data: LoadedDataset, record: str, signal: str) -> pd.Series:
    frame = data.records[record]
    return pd.to_numeric(frame[signal], errors="coerce").dropna() if signal in frame else pd.Series(dtype=float)


def _records(data: LoadedDataset, signal: str) -> list[str]:
    """The largest records by the signal's total (all of them when there are few)."""
    totals = {r: _series(data, r, signal).abs().sum() for r in data.records}
    ranked = sorted((r for r in totals if totals[r] > 0), key=lambda r: -totals[r])
    return ranked[:MAX_RECORDS]


def _rec(spec: BenchDataset, record: str) -> str:
    return spec.record_phrase.format(record) if spec.entity else ""


def _when(t: pd.Timestamp, granularity: str) -> str:
    if granularity == "day":
        return f"on {t.day} {MONTHS[t.month - 1]} {t.year}"
    if granularity == "month":
        return f"in {MONTHS[t.month - 1]} {t.year}"
    return f"in {t.year}"


def _stamp(t: pd.Timestamp, granularity: str) -> str:
    return {"day": f"{t:%Y-%m-%d}", "month": f"{t:%Y-%m}", "year": f"{t:%Y}"}[granularity]


def _periods(s: pd.Series, code: str) -> list[pd.Period]:
    """Periods (M or Y) that lie wholly inside the series, so each one is complete."""
    if s.empty:
        return []
    first, last = s.index.min(), s.index.max()
    periods = sorted(set(s.index.to_period(code)))
    return [p for p in periods if p.start_time > first and p.end_time < last]


def _in(s: pd.Series, period: pd.Period) -> pd.Series:
    return s[(s.index >= period.start_time) & (s.index <= period.end_time)]


def _period_text(period: pd.Period) -> str:
    return _when(period.start_time, "month" if period.freqstr.startswith("M") else "year")


def _stat(spec: BenchDataset, signal: str) -> tuple[str, str]:
    """('total', 'sum') for counts and money, ('average', 'mean') for prices and rates."""
    return ("total", "sum") if spec.signals[signal].additive else ("average", "mean")


def _agg(s: pd.Series, how: str) -> float:
    return float(s.sum() if how == "sum" else s.mean())


def _number_tolerance(value: float) -> dict:
    return {"rel": 0.005, "abs": 0.01 if abs(value) < 100 else 0.5}


def _clear(values: list[float], margin: float) -> bool:
    """The best value beats the second by more than `margin` (relative)."""
    if len(values) < 2:
        return False
    best, second = sorted(values, reverse=True)[:2]
    return best - second > margin * max(abs(best), 1e-9)


def _phrase(spec: BenchDataset, signal: str) -> str:
    return spec.signals[signal].phrase


def _verb(spec: BenchDataset, signal: str, singular: str, plural: str) -> str:
    return plural if spec.signals[signal].plural else singular


def _complete_years(s: pd.Series) -> pd.Series:
    """Only the years with all twelve months, so no month counts one year more than another."""
    full = [y for y, n in s.groupby(s.index.year).size().items() if n == 12]
    return s[s.index.year.isin(full)]


# --- templates ------------------------------------------------------------------------------------------
# Each takes the dataset's spec, its data, a random generator and the number of instances wanted, and
# returns at most that many questions (fewer when the data offers no clear instance).

def lookup(spec, data, rng, n):
    out = []
    for _ in range(n * 3):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        t = s.index[rng.randrange(len(s))]
        value = float(s[t])
        out.append(dict(level="easy", answer_type="number", answer=round(value, 6), tolerance=_number_tolerance(value),
                        records=[record], signals=[signal],
                        text=f"What was the value of {_phrase(spec, signal)}{_rec(spec, record)} {_when(t, spec.step)}?",
                        how=f"{record}, {signal} at {t:%Y-%m-%d}"))
    return out


def extreme_time(spec, data, rng, n):
    out = []
    for _ in range(n * 4):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        highest = rng.random() < 0.6
        years = _periods(s, "Y")
        within = rng.choice(years) if years and rng.random() < 0.6 else None
        part = _in(s, within) if within is not None else s
        values = list(part if highest else -part)
        if not _clear(values, 0.005):
            continue
        t = part.idxmax() if highest else part.idxmin()
        unit = "day" if spec.step == "day" else "month"
        where = f" in {within.year}" if within is not None else ""
        ask = "On which day" if unit == "day" else "In which month"
        out.append(dict(level="medium", answer_type="date", answer=_stamp(t, unit), granularity=unit,
                        records=[record], signals=[signal],
                        text=f"{ask}{where} {_verb(spec, signal, 'was', 'were')} {_phrase(spec, signal)}"
                             f"{_rec(spec, record)} at {_verb(spec, signal, 'its', 'their')} "
                             f"{'highest' if highest else 'lowest'}?",
                        how=f"{'max' if highest else 'min'} of {record}, {signal}{where}"))
    return out


def period_stat(spec, data, rng, n):
    out = []
    code = "M" if spec.step == "day" else "Y"
    for _ in range(n * 3):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        periods = _periods(s, code)
        if not periods:
            continue
        period = rng.choice(periods)
        word, how = _stat(spec, signal)
        value = _agg(_in(s, period), how)
        out.append(dict(level="medium", answer_type="number", answer=round(value, 6), tolerance=_number_tolerance(value),
                        records=[record], signals=[signal],
                        text=f"What was the {word} of {_phrase(spec, signal)}{_rec(spec, record)} {_period_text(period)}?",
                        how=f"{how} of {record}, {signal} in {period}"))
    return out


def pct_change(spec, data, rng, n):
    out = []
    code = "M" if spec.step == "day" else "Y"
    for _ in range(n * 4):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        periods = _periods(s, code)
        if len(periods) < 2:
            continue
        i = rng.randrange(len(periods) - 1)
        p1, p2 = periods[i], periods[i + 1]
        word, how = _stat(spec, signal)
        a, b = _agg(_in(s, p1), how), _agg(_in(s, p2), how)
        if a <= 0 or b <= 0 or spec.signals[signal].unit == "percent":
            continue                  # across zero, of a negative balance, or of a rate (percent or points?): unclear
        change = (b - a) / a * 100
        out.append(dict(level="medium", answer_type="number", answer=round(change, 4),
                        tolerance={"abs": 0.5, "rel": 0.01}, records=[record], signals=[signal],
                        text=f"By how many percent did the {word} of {_phrase(spec, signal)}{_rec(spec, record)} change "
                             f"from {_period_text(p1)[3:]} to {_period_text(p2)[3:]}? A fall is a negative number.",
                        how=f"({how} in {p2} - {how} in {p1}) / {how} in {p1} x 100"))
    return out


def compare(spec, data, rng, n):
    out = []
    code = "M" if spec.step == "day" else "Y"
    for _ in range(n * 4):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        periods = _periods(s, code)
        if len(periods) < 2:
            continue
        p1, p2 = rng.sample(periods, 2)
        word, how = _stat(spec, signal)
        a, b = _agg(_in(s, p1), how), _agg(_in(s, p2), how)
        if abs(a - b) < 0.02 * max(abs(a), abs(b), 1e-9):
            continue
        out.append(dict(level="easy", answer_type="yes_no", answer="yes" if a > b else "no", records=[record],
                        signals=[signal],
                        text=f"Was the {word} of {_phrase(spec, signal)}{_rec(spec, record)} higher {_period_text(p1)} "
                             f"than {_period_text(p2)}?",
                        how=f"{how} in {p1} = {a:.4g}, in {p2} = {b:.4g}"))
    return out


def rank_record(spec, data, rng, n):
    if not spec.entity or len(data.records) < 2:
        return []
    out = []
    code = "M" if spec.step == "day" else "Y"
    for _ in range(n * 4):
        signal = rng.choice(list(spec.signals))
        word, how = _stat(spec, signal)
        spans = [_series(data, r, signal) for r in data.records]
        joined = pd.concat([x for x in spans if not x.empty])
        periods = _periods(joined, code)
        if not periods:
            continue
        period = rng.choice(periods)
        values = {r: _agg(_in(_series(data, r, signal), period), how) for r in data.records}
        ranked = sorted(values.items(), key=lambda kv: -kv[1])
        k = rng.choice([k for k in ORDINAL if k < len(ranked)])
        neighbours = [ranked[k - 2][1]] if k > 1 else []
        neighbours.append(ranked[k][1])
        own = ranked[k - 1][1]
        if any(abs(own - v) < 0.02 * max(abs(own), 1e-9) for v in neighbours):
            continue
        out.append(dict(level="hard", answer_type="label", answer=ranked[k - 1][0], options=sorted(data.records),
                        records=None, signals=[signal],
                        text=f"Which {spec.entity} had the {ORDINAL[k]} {word} of {_phrase(spec, signal)} "
                             f"{_period_text(period)}?",
                        how=f"rank {k} of {how} per record in {period}"))
    return out


def _threshold(part: pd.Series, q: float) -> float | None:
    """A round number near q that no value of the series is close to: two significant digits, or halfway."""
    if not q:
        return None
    unit = 10.0 ** (int(np.floor(np.log10(abs(q)))) - 1)
    for candidate in (round(q / unit) * unit, (np.floor(q / unit) + 0.5) * unit):
        candidate = float(np.round(candidate, 10))
        if not (abs(part - candidate) < 0.005 * abs(candidate)).any():
            return candidate
    return None


def count_threshold(spec, data, rng, n):
    out = []
    for _ in range(n * 4):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        unit = "trading day" if spec.business_days else spec.step
        if spec.step == "day":
            periods = _periods(s, "M" if not spec.business_days else "Y")
            if not periods:
                continue
            period = rng.choice(periods)
            part, where = _in(s, period), f" {_period_text(period)}"
        else:
            part, where = s, ""
        zeros = int((part == 0).sum())
        ask = f"{'On' if spec.step == 'day' else 'In'} how many {unit}s{where} {_verb(spec, signal, 'was', 'were')}"
        if spec.signals[signal].additive and zeros and rng.random() < 0.7:
            out.append(dict(level="medium", answer_type="number", answer=zeros, tolerance={"abs": 0, "rel": 0},
                            records=[record], signals=[signal],
                            text=f"{ask} {_phrase(spec, signal)}{_rec(spec, record)} zero?",
                            how=f"count of {record}, {signal} == 0{where}"))
            continue
        above = rng.random() < 0.5
        threshold = _threshold(part, part.quantile(rng.uniform(0.2, 0.8)))
        if threshold is None:
            continue                  # every nearby round number is a value of the series: rounding would decide
        count = int((part > threshold).sum() if above else (part < threshold).sum())
        unit_words = f" {spec.signals[signal].unit}" if spec.signals[signal].unit else ""
        out.append(dict(level="medium", answer_type="number", answer=count, tolerance={"abs": 0, "rel": 0},
                        records=[record], signals=[signal],
                        text=f"{ask} {_phrase(spec, signal)}{_rec(spec, record)} "
                             f"{'above' if above else 'below'} {threshold:g}{unit_words}?",
                        how=f"count of {record}, {signal} {'>' if above else '<'} {threshold:g}{where}"))
    return out


def seasonal(spec, data, rng, n):
    out = []
    for _ in range(n * 4):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        highest = rng.random() < 0.6
        if spec.step == "day":
            names, groups, what = WEEKDAYS, s.groupby(s.index.day_of_week).mean(), "day of the week"
        else:
            full = _complete_years(s)
            if full.index.year.nunique() < 4:
                continue
            names, groups, what = MONTHS, full.groupby(full.index.month - 1).mean(), "calendar month"
        values = list(groups if highest else -groups)
        if not _clear(values, 0.03):
            continue
        best = int(groups.idxmax() if highest else groups.idxmin())
        out.append(dict(level="hard", answer_type="label", answer=names[best], options=[names[i] for i in groups.index],
                        records=[record], signals=[signal],
                        text=f"On average, {'on' if spec.step == 'day' else 'in'} which {what} "
                             f"{_verb(spec, signal, 'is', 'are')} {_phrase(spec, signal)}{_rec(spec, record)} "
                             f"{'highest' if highest else 'lowest'}?" + ("" if spec.step == "day" else
                                                                         " Count only years with all twelve months."),
                        how=f"mean of {record}, {signal} per {what}, {'max' if highest else 'min'}"))
    return out


def biggest_change(spec, data, rng, n):
    out = []
    for _ in range(n * 4):
        signal = rng.choice(list(spec.signals))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        steps = s.diff().dropna().abs()
        if not _clear(list(steps), 0.1):
            continue
        t = steps.idxmax()
        unit = {"day": "trading days" if spec.business_days else "days", "month": "months"}[spec.step]
        out.append(dict(level="hard", answer_type="date", answer=_stamp(t, spec.step), granularity=spec.step,
                        records=[record], signals=[signal],
                        text=f"Between which two consecutive {unit} did {_phrase(spec, signal)}{_rec(spec, record)} "
                             f"change the most, up or down? Answer with the later of the two.",
                        how=f"max |difference| between consecutive values of {record}, {signal}"))
    return out


def first_activity(spec, data, rng, n):
    """When a record's first non-zero value comes after the dataset's start (a branch that opened later)."""
    out = []
    start = min(f.index.min() for f in data.records.values() if len(f))
    for record in sorted(data.records):
        for signal in spec.signals:
            s = _series(data, record, signal)
            active = s[s != 0]
            if active.empty or active.index[0] <= start:
                continue
            t = active.index[0]
            out.append(dict(level="medium", answer_type="date", answer=_stamp(t, spec.step), granularity=spec.step,
                            records=None, signals=[signal],
                            text=f"On which {spec.step} {_verb(spec, signal, 'does', 'do')} {_phrase(spec, signal)}"
                                 f"{_rec(spec, record)} first appear in the data?", how=f"first time with a non-zero value of {record}, {signal}"))
    return out[:n]


def count_records(spec, data, rng, n):
    if not spec.entity:
        return []
    return [dict(level="easy", answer_type="number", answer=len(data.records), tolerance={"abs": 0, "rel": 0},
                 records=None, signals=None, text=f"How many {spec.entity_plural} are in the data?",
                 how="number of records")]


TEMPLATES = {"lookup": lookup, "extreme_time": extreme_time, "period_stat": period_stat, "pct_change": pct_change,
             "compare": compare, "rank_record": rank_record, "count_threshold": count_threshold,
             "seasonal": seasonal, "biggest_change": biggest_change, "first_activity": first_activity,
             "count_records": count_records}


def make_questions(spec: BenchDataset, data: LoadedDataset, per_template: int = 2, seed: int = 20261208) -> list[Question]:
    """Questions for one dataset, without duplicates: version 1 (daily and monthly datasets), at most
    `per_template` of each template; version 2 (harder), at most `per_template` of each template on the hourly
    datasets and one on the others."""
    from .harder import TEMPLATES as HARDER

    out: list[Question] = []
    plan = [] if spec.step == "hour" else [(name, t, per_template, 1) for name, t in TEMPLATES.items()]
    plan += [(name, t, per_template if spec.version == 2 else 1, 2) for name, t in HARDER.items()]
    for name, template, wanted, version in plan:
        rng = random.Random(f"{seed}/{spec.key}/{name}")
        seen, kept = set(), []
        for q in template(spec, data, rng, wanted):
            if q["text"] in seen:
                continue
            seen.add(q["text"])
            kept.append(q)
            if len(kept) == wanted:
                break
        for i, q in enumerate(kept, start=1):
            if version == 2:
                q = {"version": 2, **q}
            out.append(Question(id=f"{spec.key}-{name}-{i}", dataset=spec.key, dataset_id=spec.dataset_id,
                                template=name, **q))
    return out
