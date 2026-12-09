"""Version 2: harder questions, each needing several steps over many values.

Version 1 asks for one value, one extreme or one total; a model reading the table gets most of them right.
These questions need what an analyst would do with code: totals over moving windows, runs of rises or of values
above a threshold, daily totals from hourly values, averages per hour of the day, a comparison of two records
over many periods, shares of a total, correlations, averages under a condition, gaps in the data, ratios of
two signals. They are asked about every dataset they fit, including the hourly ones (9,000 to 180,000 values).

The rules of version 1 hold: the answer is computed by pandas, never by a model; an instance whose answer
is unclear (two candidates within a small margin, a threshold right at a value) is skipped; `how` says how
the answer was computed. Every template returns dicts for `questions.Question`, with `version=2` and the span
the question is about (`start`, `end`), which the plain LLM is given instead of the whole history.
"""

from __future__ import annotations

import pandas as pd

from .questions import (MONTHS, _clear, _number_tolerance, _phrase, _rec, _records, _series, _stamp,
                        _threshold, _verb)

NUMBER_WORDS = {3: "three", 7: "seven"}
STEP = {"hour": pd.Timedelta(hours=1), "day": pd.Timedelta(days=1)}


# --- helpers --------------------------------------------------------------------------------------------

def _complete(s: pd.Series, code: str, step: str) -> list[pd.Period]:
    """Periods (M or Y) that the series covers from their first to their last time step."""
    if s.empty:
        return []
    first, last = s.index.min(), s.index.max()
    out = []
    for p in sorted(set(s.index.to_period(code))):
        end = p.end_time.to_period("M").start_time if step == "month" else p.end_time.floor(
            "h" if step == "hour" else "D")
        if p.start_time >= first and end <= last:
            out.append(p)
    return out


def _slice(s: pd.Series, period: pd.Period | None) -> pd.Series:
    if period is None:
        return s
    return s[(s.index >= period.start_time) & (s.index <= period.end_time)]


def _span(s: pd.Series) -> dict:
    return {"start": f"{s.index.min():%Y-%m-%d %H:%M}", "end": f"{s.index.max():%Y-%m-%d %H:%M}"}


def _name(period: pd.Period | None) -> str:
    if period is None:
        return ""
    if period.freqstr.startswith("M"):
        return f"{MONTHS[period.month - 1]} {period.year}"
    return str(period.year)


def _in(period: pd.Period | None) -> str:
    return f" in {_name(period)}" if period is not None else ""


def _maybe_period(s: pd.Series, spec, rng, code: str = "Y", chance: float = 0.7) -> pd.Period | None:
    periods = _complete(s, code, spec.step)
    return rng.choice(periods) if periods and rng.random() < chance else None


def _daily(s: pd.Series, additive: bool) -> pd.Series:
    """Calendar days: the total (additive) or the average of the values of each day; a day without any value is NaN."""
    groups = s.resample("D")
    return groups.sum(min_count=1) if additive else groups.mean()


def _additive(spec, signal: str) -> bool:
    return spec.signals[signal].additive


def _numeric_signals(spec, data) -> list[str]:
    first = next(iter(data.records.values()))
    return [s for s in spec.signals if s in first and pd.api.types.is_numeric_dtype(first[s])]


def _unit(spec, signal: str) -> str:
    unit = spec.signals[signal].unit
    return f" {unit}" if unit and unit != "%" else unit or ""


def _base(spec, s: pd.Series, signal: str) -> tuple[pd.Series, str, str]:
    """The series a question about steps works on, the word for one step and the words for what is compared.
    Hourly data: daily totals or averages ('day', 'daily total of')."""
    if spec.step == "hour":
        word = "daily total of" if _additive(spec, signal) else "daily average of"
        return _daily(s, _additive(spec, signal)), "day", word
    unit = "trading day" if spec.business_days else spec.step
    return s, unit, ""


def _runs(flags: pd.Series) -> int:
    """The longest run of True in a row."""
    best = current = 0
    for flag in flags:
        current = current + 1 if flag else 0
        best = max(best, current)
    return best


def _subject(spec, signal: str, record: str, word: str = "") -> str:
    """'the daily total of bike rentals', 'revenue at the Bahnhof branch'."""
    return f"{'the ' + word + ' ' if word else ''}{_phrase(spec, signal)}{_rec(spec, record)}"


def _named(spec, signal: str) -> str:
    """'the oil temperature (OT)' and 'the temperature' (signal temperature) as they are; 'the temperature' (signal t)
    becomes 'the temperature (t)'."""
    phrase = _phrase(spec, signal)
    return phrase if "(" in phrase or signal in phrase.split() else f"{phrase} ({signal})"


def _clock(spec) -> str:
    return "by the timestamps in the data" + (f", which are in {spec.time_note}" if spec.time_note else "")


def _be(spec, signal: str, word: str = "") -> str:
    return "was" if word else _verb(spec, signal, "was", "were")


# --- templates ------------------------------------------------------------------------------------------

def rolling_peak(spec, data, rng, n):
    """The k consecutive days (or months) with the highest total."""
    out = []
    additive = [s for s in spec.signals if _additive(spec, s)]
    if not additive or spec.business_days:
        return []
    for _ in range(n * 4):
        signal = rng.choice(additive)
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        if spec.step == "month":
            base, k, unit, gran = s.resample("MS").sum(min_count=1), 3, "months", "month"
        else:
            base, k, unit, gran = s.resample("D").sum(min_count=1), 7, "days", "day"
        period = _maybe_period(base, spec, rng)
        part = _slice(base, period)
        totals = part.rolling(k, min_periods=k).sum().dropna()
        if len(totals) < 5 or not _clear(list(totals), 0.005):
            continue
        t = totals.idxmax()
        note = f" Days run from 00:00 to 23:59, {_clock(spec)}." if spec.step == "hour" else ""
        out.append(dict(level="hard", answer_type="date", answer=_stamp(t, gran), granularity=gran, records=[record],
                        signals=[signal], **_span(_slice(s, period)),
                        text=f"Over which {NUMBER_WORDS[k]} consecutive {unit}{_in(period)} "
                             f"{_verb(spec, signal, 'was', 'were')} {_subject(spec, signal, record)} highest in total? "
                             f"Answer with the last of the {NUMBER_WORDS[k]} {unit}.{note}",
                        how=f"{k}-{unit[:-1]} rolling sum of {record}, {signal}{_in(period)}: max, last {unit[:-1]}"))
    return out


def rise_streak(spec, data, rng, n):
    """The longest run of step-to-step rises (or falls)."""
    out = []
    for _ in range(n * 4):
        signal = rng.choice(_numeric_signals(spec, data))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        base, unit, word = _base(spec, s, signal)
        period = _maybe_period(base, spec, rng, chance=0.8 if len(base) > 100 else 0.0)
        part = _slice(base, period).dropna()
        rising = rng.random() < 0.5
        changes = part.diff().iloc[1:]
        answer = _runs(changes > 0 if rising else changes < 0)
        if answer < 2:
            continue
        move = "rise" if rising else "fall"
        within = f" Count only changes between two {unit}s{_in(period)}." if period is not None else ""
        out.append(dict(level="hard", answer_type="number", answer=answer, tolerance={"abs": 0, "rel": 0},
                        records=[record], signals=[signal], **_span(_slice(s, period)),
                        text=f"How many times in a row at most did {_subject(spec, signal, record, word)} {move} from "
                             f"one {unit} to the next{_in(period)}? A {move} means a {'higher' if rising else 'lower'} "
                             f"value than on the {unit} before; an equal value ends the run. Three {move}s in a row "
                             f"count as 3.{within}",
                        how=f"longest run of diff {'> 0' if rising else '< 0'} of {word or 'the'} {record}, {signal}"
                            f"{_in(period)}"))
    return out


def above_streak(spec, data, rng, n):
    """The longest run of time steps above (or below) a threshold."""
    out = []
    for _ in range(n * 4):
        signal = rng.choice(_numeric_signals(spec, data))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        period = _maybe_period(s, spec, rng, chance=0.6)
        part = _slice(s, period)
        above = rng.random() < 0.6
        threshold = _threshold(part.dropna(), part.quantile(rng.uniform(0.6, 0.9) if above else rng.uniform(0.1, 0.4)))
        if threshold is None:
            continue
        flags = (part > threshold) if above else (part < threshold)     # NaN compares False: a gap ends a run
        answer = _runs(flags)
        if answer < 2:
            continue
        unit = "trading day" if spec.business_days else spec.step
        gap = f" {unit.capitalize()}s without a value end a run." if part.isna().any() else ""
        out.append(dict(level="hard", answer_type="number", answer=answer, tolerance={"abs": 0, "rel": 0},
                        records=[record], signals=[signal], **_span(part),
                        text=f"What is the largest number of {unit}s in a row{_in(period)} in which "
                             f"{_subject(spec, signal, record)} {_verb(spec, signal, 'was', 'were')} "
                             f"{'above' if above else 'below'} {threshold:g}{_unit(spec, signal)}?{gap}",
                        how=f"longest run of {record}, {signal} {'>' if above else '<'} {threshold:g}{_in(period)}"))
    return out


def daily_extreme(spec, data, rng, n):
    """Hourly data: the day with the highest (or lowest) daily total or average."""
    if spec.step != "hour":
        return []
    out = []
    for _ in range(n * 4):
        signal = rng.choice(_numeric_signals(spec, data))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        days, _, word = _base(spec, s, signal)
        period = _maybe_period(days, spec, rng, chance=0.8)
        part = _slice(days, period).dropna()
        highest = rng.random() < 0.6
        if len(part) < 20 or not _clear(list(part if highest else -part), 0.01):
            continue
        t = part.idxmax() if highest else part.idxmin()
        out.append(dict(level="hard", answer_type="date", answer=_stamp(t, "day"), granularity="day",
                        records=[record], signals=[signal], **_span(_slice(s, period)),
                        text=f"On which day{_in(period)} was {_subject(spec, signal, record, word)} "
                             f"{'highest' if highest else 'lowest'}? Days run from 00:00 to 23:59, {_clock(spec)}.",
                        how=f"{word} {record}, {signal} per calendar day{_in(period)}: {'max' if highest else 'min'}"))
    return out


def hour_profile(spec, data, rng, n):
    """Hourly data: the hour of the day with the highest (or lowest) average, on all days, weekdays or weekends."""
    if spec.step != "hour":
        return []
    out = []
    for _ in range(n * 4):
        signal = rng.choice(_numeric_signals(spec, data))
        record = rng.choice(_records(data, signal))
        s = _series(data, record, signal)
        period = _maybe_period(s, spec, rng, chance=0.7)
        part = _slice(s, period).dropna()
        days = rng.choice(["all", "weekdays", "weekends"])
        if days == "weekdays":
            part, which = part[part.index.day_of_week < 5], " on weekdays (Monday to Friday)"
        elif days == "weekends":
            part, which = part[part.index.day_of_week >= 5], " on Saturdays and Sundays"
        else:
            which = ""
        profile = part.groupby(part.index.hour).mean()
        highest = rng.random() < 0.6
        if len(profile) < 24 or not _clear(list(profile if highest else -profile), 0.03):
            continue
        hour = int(profile.idxmax() if highest else profile.idxmin())
        out.append(dict(level="hard", answer_type="number", answer=hour, tolerance={"abs": 0, "rel": 0},
                        records=[record], signals=[signal], **_span(_slice(s, period)),
                        text=f"On average{_in(period)}, at which hour of the day "
                             f"{_verb(spec, signal, 'was', 'were')} {_subject(spec, signal, record)} "
                             f"{'highest' if highest else 'lowest'}{which}? Answer with the hour as a number from 0 to "
                             f"23, {_clock(spec)}; 17 means the hour from 17:00 to 17:59.",
                        how=f"mean of {record}, {signal} per hour of day{which}{_in(period)}: "
                            f"{'max' if highest else 'min'}"))
    return out


def growth_rank(spec, data, rng, n):
    """Records: the one with the largest increase (or decrease) of its total from one period to the next."""
    if not spec.entity or len(data.records) < 3:
        return []
    out = []
    code = "M" if spec.step == "day" else "Y"
    additive = [s for s in spec.signals if _additive(spec, s)]
    for _ in range(n * 4):
        if not additive:
            break
        signal = rng.choice(additive)
        joined = pd.concat([_series(data, r, signal) for r in data.records])
        periods = _complete(joined.sort_index(), code, spec.step)
        if len(periods) < 2:
            continue
        i = rng.randrange(len(periods) - 1)
        p1, p2 = periods[i], periods[i + 1]
        change = {r: float(_slice(_series(data, r, signal), p2).sum() - _slice(_series(data, r, signal), p1).sum())
                  for r in data.records}
        increase = rng.random() < 0.6
        values = list(change.values()) if increase else [-v for v in change.values()]
        if max(values) <= 0 or not _clear(values, 0.03):
            continue
        best = max(change, key=change.get) if increase else min(change, key=change.get)
        out.append(dict(level="hard", answer_type="label", answer=best, options=sorted(data.records),
                        records=None, signals=[signal], start=f"{p1.start_time:%Y-%m-%d %H:%M}",
                        end=f"{p2.end_time:%Y-%m-%d %H:%M}",
                        text=f"Which {spec.entity} had the largest {'increase' if increase else 'decrease'} in total "
                             f"{_phrase(spec, signal).removeprefix('the ')} from {_name(p1)} to {_name(p2)}, in "
                             f"absolute numbers?",
                        how=f"per record: sum in {p2} - sum in {p1}; {'max' if increase else 'min'}"))
    return out


def beats_count(spec, data, rng, n):
    """Records: in how many periods one record was higher than another."""
    if not spec.entity or len(data.records) < 2:
        return []
    out = []
    for _ in range(n * 4):
        signal = rng.choice(_numeric_signals(spec, data))
        candidates = _records(data, signal)[:5]
        if len(candidates) < 2:
            continue
        a, b = rng.sample(candidates, 2)
        sa, sb = _series(data, a, signal), _series(data, b, signal)
        if spec.step == "hour":
            sa, sb = _daily(sa, _additive(spec, signal)), _daily(sb, _additive(spec, signal))
            unit, word = "day", ("daily total of" if _additive(spec, signal) else "daily average of")
        else:
            unit, word = ("trading day" if spec.business_days else spec.step), ""
        code = "Y" if spec.step in ("month", "hour") else "M"
        periods = _complete(sa.sort_index(), code, "day" if spec.step == "hour" else spec.step)
        if not periods:
            continue
        period = rng.choice(periods)
        both = pd.concat([_slice(sa, period), _slice(sb, period)], axis=1, keys=["a", "b"]).dropna()
        if len(both) < 5:
            continue
        answer = int((both["a"] > both["b"]).sum())
        if answer in (0, len(both)):
            continue
        other = spec.record_phrase.format(b).strip()
        out.append(dict(level="hard", answer_type="number", answer=answer, tolerance={"abs": 0, "rel": 0},
                        records=[a, b], signals=[signal], start=f"{period.start_time:%Y-%m-%d %H:%M}",
                        end=f"{period.end_time:%Y-%m-%d %H:%M}",
                        text=f"{'On' if unit != 'month' else 'In'} how many {unit}s in {_name(period)} "
                             f"{_be(spec, signal, word)} {_subject(spec, signal, a, word)} higher than {other}?",
                        how=f"count of {unit}s in {period} with {a} > {b} ({word or 'values of'} {signal})"))
    return out


def share_of_total(spec, data, rng, n):
    """Records that add up to a whole: one record's share of the total over a period, in percent."""
    if not spec.parts_add_up or len(data.records) < 2:
        return []
    out = []
    additive = [s for s in spec.signals if _additive(spec, s)]
    for _ in range(n * 4):
        signal = rng.choice(additive)
        joined = pd.concat([_series(data, r, signal) for r in data.records]).sort_index()
        code = "M" if spec.step == "day" else rng.choice(["M", "Y"])
        periods = _complete(joined, code, spec.step)
        if not periods:
            continue
        period = rng.choice(periods)
        totals = {r: float(_slice(_series(data, r, signal), period).sum()) for r in data.records}
        record = rng.choice(sorted(data.records))
        if sum(totals.values()) <= 0:
            continue
        share = totals[record] / sum(totals.values()) * 100
        out.append(dict(level="hard", answer_type="number", answer=round(share, 4), tolerance={"abs": 0.3, "rel": 0.01},
                        records=None, signals=[signal], start=f"{period.start_time:%Y-%m-%d %H:%M}",
                        end=f"{period.end_time:%Y-%m-%d %H:%M}",
                        text=f"Of the total {_phrase(spec, signal).removeprefix('the ')} across all "
                             f"{len(data.records)} {spec.entity_plural} in {_name(period)}, what percentage was"
                             f"{_rec(spec, record)}?",
                        how=f"sum of {record} / sum of all records, {signal}, {period}, x 100"))
    return out


def correlation_rank(spec, data, rng, n):
    """Which of several signals correlates most strongly with a target signal."""
    out = []
    targets = list(spec.correlate)
    used: list[str] = []
    for _ in range(n * 4):
        if not targets:
            break
        fresh = [t for t in targets if t not in used]
        target = rng.choice(fresh or targets)
        candidates = spec.correlate[target]
        record = rng.choice(_records(data, target))
        frame = data.records[record][[target, *candidates]].apply(pd.to_numeric, errors="coerce")
        period = _maybe_period(frame[target].dropna(), spec, rng, chance=0.6)
        part = frame if period is None else frame[(frame.index >= period.start_time) & (frame.index <= period.end_time)]
        r = part.corr()[target].drop(target).abs()
        if not _clear(list(r), 0.05) or r.max() - sorted(r)[-2] < 0.03:
            continue
        used.append(target)
        names = ", ".join(candidates[:-1]) + f" and {candidates[-1]}"
        out.append(dict(level="hard", answer_type="label", answer=r.idxmax(), options=list(candidates),
                        records=[record], signals=[target, *candidates], **_span(part),
                        text=f"Which of the signals {names} is most strongly correlated with {_named(spec, target)} "
                             f"over the hourly values{_in(period)}? Use the Pearson correlation over the "
                             f"hours where both have a value; the strongest is the largest in absolute value. Answer "
                             f"with the signal's name as in the data.",
                        how=f"|Pearson r| of {target} with each of {candidates}{_in(period)}: max"))
    return out


def conditional_mean(spec, data, rng, n):
    """The average of a signal over the time steps where another signal is in a category or above a threshold."""
    out = []
    for _ in range(n * 4):
        if not spec.conditions:
            break
        target, condition = rng.choice(spec.conditions)
        record = rng.choice(_records(data, target))
        frame = data.records[record]
        s = pd.to_numeric(frame[target], errors="coerce")
        period = _maybe_period(s.dropna(), spec, rng, chance=0.6)
        part = frame if period is None else frame[(frame.index >= period.start_time) & (frame.index <= period.end_time)]
        values = pd.to_numeric(part[target], errors="coerce")
        if condition in spec.categories:
            code = rng.choice(list(spec.categories[condition]))
            mask = part[condition].astype("string") == code
            when = f"whose {condition} was {code} ({spec.categories[condition][code]})"
            rule = f"{condition} == {code}"
        else:
            cond = pd.to_numeric(part[condition], errors="coerce")
            above = rng.random() < 0.5
            threshold = _threshold(cond.dropna(), cond.quantile(rng.uniform(0.7, 0.9) if above else rng.uniform(0.1, 0.3)))
            if threshold is None:
                continue
            mask = cond > threshold if above else cond < threshold
            when = (f"in which {_named(spec, condition)} was {'above' if above else 'below'} "
                    f"{threshold:g}{_unit(spec, condition)}")
            rule = f"{condition} {'>' if above else '<'} {threshold:g}"
        chosen = values[mask.fillna(False)].dropna()
        if len(chosen) < 20:
            continue
        value = float(chosen.mean())
        out.append(dict(level="hard", answer_type="number", answer=round(value, 6),
                        tolerance={"rel": 0.005, "abs": max(_number_tolerance(value)["abs"], 0.005)},
                        records=[record], signals=[target, condition], **_span(part),
                        text=f"What was the average {spec.step}ly value of {_phrase(spec, target)}{_rec(spec, record)}"
                             f"{_in(period)} over the {spec.step}s {when}? Leave out {spec.step}s without a value of "
                             f"{target}.",
                        how=f"mean of {record}, {target} where {rule}{_in(period)} ({len(chosen)} values)"))
    return out


def missing_count(spec, data, rng, n):
    """Data quality: how many time steps of a period have no value of a signal."""
    if spec.step != "hour":
        return []
    out = []
    for _ in range(n * 4):
        signal = rng.choice(_numeric_signals(spec, data))
        record = rng.choice(_records(data, signal))
        raw = pd.to_numeric(data.records[record][signal], errors="coerce")
        if not raw.isna().any():
            continue
        code = rng.choice(["M", "Y"])
        periods = [p for p in _complete(raw, code, "hour") if raw[_slice(raw, p).index].isna().any()]
        if not periods:
            continue
        period = rng.choice(periods)
        hours = len(pd.date_range(period.start_time, period.end_time.floor("h"), freq="h"))
        answer = hours - int(_slice(raw, period).notna().sum())
        out.append(dict(level="medium", answer_type="number", answer=answer, tolerance={"abs": 0, "rel": 0},
                        records=[record], signals=[signal], start=f"{period.start_time:%Y-%m-%d %H:%M}",
                        end=f"{period.end_time:%Y-%m-%d %H:%M}",
                        text=f"In how many hours of {_name(period)} is there no value of {_phrase(spec, signal)}"
                             f"{_rec(spec, record)} in the data? Count every hour of the {'month' if code == 'M' else 'year'}, "
                             f"also hours that have no row at all.",
                        how=f"hours in {period} ({hours}) - values of {record}, {signal} in it"))
    return out


def ratio_extreme(spec, data, rng, n):
    """The month in which the ratio of two signals' monthly totals was highest (or lowest)."""
    out = []
    for _ in range(n * 4):
        if not spec.ratios:
            break
        num, den, phrase = rng.choice(spec.ratios)
        record = rng.choice(_records(data, den))
        a, b = _series(data, record, num), _series(data, record, den)
        monthly = pd.concat([a.resample("MS").sum(min_count=1), b.resample("MS").sum(min_count=1)], axis=1,
                            keys=["num", "den"]).dropna()
        months = _complete(a, "M", spec.step)
        monthly = monthly[monthly.index.isin([p.start_time for p in months])]
        ratio = (monthly["num"] / monthly["den"]).dropna()
        period = _maybe_period(a, spec, rng, chance=0.5 if spec.step == "month" else 0.0)
        part = _slice(ratio, period)
        highest = rng.random() < 0.5
        if len(part) < 6 or not _clear(list(part if highest else -part), 0.01):
            continue
        t = part.idxmax() if highest else part.idxmin()
        out.append(dict(level="hard", answer_type="date", answer=_stamp(t, "month"), granularity="month",
                        records=[record], signals=[num, den], **_span(_slice(a, period)),
                        text=f"In which month{_in(period)} was {phrase}{_rec(spec, record)} "
                             f"{'highest' if highest else 'lowest'}? Compute it from the monthly totals of {num} and "
                             f"{den}" + (", using only months the data covers completely." if spec.step != "month" else "."),
                        how=f"monthly sum of {num} / monthly sum of {den}{_in(period)}: {'max' if highest else 'min'}"))
    return out


TEMPLATES = {"rolling_peak": rolling_peak, "rise_streak": rise_streak, "above_streak": above_streak,
             "daily_extreme": daily_extreme, "hour_profile": hour_profile, "growth_rank": growth_rank,
             "beats_count": beats_count, "share_of_total": share_of_total, "correlation_rank": correlation_rank,
             "conditional_mean": conditional_mean, "missing_count": missing_count, "ratio_extreme": ratio_extreme}

