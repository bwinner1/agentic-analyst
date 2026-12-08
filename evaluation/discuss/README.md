# Discussion benchmark

Questions about imported datasets, with answers computed by code. It measures how well a system answers
questions about time series data, and compares:

| System | What it gets | Status |
| --- | --- | --- |
| `agent` | The website's discussion agents (`app/discuss.py`, `answer()`), with the whole dataset | Placeholder: scores 0 until the agents are built |
| `llm` | A plain LLM, with the columns the question is about as a CSV table in the prompt | Works: OpenRouter (default Nemotron), a local server or Claude |
| `opentslm` | OpenTSLM, with the series as time series input | Not set up: needs a Hugging Face token with Llama 3.2 access |
| `oracle` | The ground truth | Checks the pipeline; the 100% line |

## Where the ground truth comes from

No model writes it. Each question comes from a template, with parameters picked at random from a fixed
seed, and pandas computes the answer from the data. Every question in `questions.jsonl` has a `how` field
that says how its answer was computed.

A question is only asked if its answer is clear. Instances are skipped when:
- two values tie for the highest;
- the best candidate is within a few percent of the second;
- a value sits right at a threshold;
- it would be a percent change across zero or of a rate (percent or percentage points?).

So a wrong answer is wrong, not a different reading of the question.

## Datasets

All five are import test files (`evaluation/import/cases.json`), converted with their hand-checked
Expected plans, so no model touches the data.

| Key | Dataset | Shape |
| --- | --- | --- |
| `cafe` | Café sales (synthetic) | Daily revenue of 3 branches, Jan to Mar 2025. Planted: Campus opens on 3 Feb and is closed 3 to 8 Mar; Altstadt and Campus are closed on Sundays |
| `basel` | Hotel arrivals in Basel | Monthly arrivals and overnight stays from 77 countries and regions, 2015 to 2026 |
| `cpih` | UK CPIH annual rate | Monthly inflation rate, 1989 to 2026 |
| `wti` | WTI crude oil spot price | Trading days, 1986 to 2026 (including the negative price of 20 Apr 2020) |
| `trade` | US trade | Monthly exports, imports and trade balance, 1987 to 2024 |

## Kinds of question

| Template | Level | Example | Answer |
| --- | --- | --- | --- |
| `lookup` | easy | What was the value of hotel arrivals from Frankreich in July 2023? | number |
| `compare` | easy | Was the total of US exports higher in 2009 than in 1998? | yes/no |
| `count_records` | easy | How many branches are in the data? | number |
| `extreme_time` | medium | On which day was the WTI spot price at its lowest? | date |
| `period_stat` | medium | What was the total of revenue at the Altstadt branch in February 2025? | number |
| `pct_change` | medium | By how many percent did the total of US exports change from 2007 to 2008? | number |
| `count_threshold` | medium | On how many trading days in 1999 was the WTI spot price below 19 dollars per barrel? | number |
| `first_activity` | medium | On which day does revenue at the Campus branch first appear in the data? | date |
| `rank_record` | hard | Which country or region of origin had the third highest total of overnight stays in 2016? | name |
| `seasonal` | hard | On average, on which day of the week is revenue at the Altstadt branch lowest? | name |
| `biggest_change` | hard | Between which two consecutive months did US exports change the most? | date |

At most two per template and dataset, 71 questions in all (`questions.jsonl`, regenerate with `build`).

## Answers and scoring

Every system gets the question plus one instruction: end the reply with a line `ANSWER: <answer>` in a
stated form (a number without units, `YYYY-MM-DD`, `YYYY-MM`, one of a list, yes or no). Only that line is
scored, so a system may reason as long as it likes.
- **Numbers** are right within 0.5% (and an absolute margin for small values); counts must be exact; percent changes within 0.5 percentage points (or 1% of the value, if that is more).
- **Dates** must match at the question's granularity: a month question accepts any day in that month.
- **Names** must match one of the options, ignoring case. "Deutschland (Germany)" counts, "Deutschland or Frankreich" does not.

A reply without an `ANSWER:` line, or one that cannot be read, counts as wrong and as a format failure.
A call that failed (network, rate limit) is not saved and is asked again on the next run.

## Run it

```
.venv/bin/python evaluation/import/fetch.py                       # the source files, once
.venv/bin/python evaluation/discuss/benchmark.py build             # datasets into data/registry, questions.jsonl
.venv/bin/python evaluation/discuss/benchmark.py run --system llm  # OpenRouter Nemotron; --backend claude|local, --model
.venv/bin/python evaluation/discuss/benchmark.py run --system agent
.venv/bin/python evaluation/discuss/benchmark.py score             # results.md, results.json
```

`run` writes `runs/<system>_<model>/answers.jsonl` and skips questions already answered. `--only cafe basel`
and `--limit N` ask fewer questions. Tests: `.venv/bin/pytest tests/test_discuss_benchmark.py`.

## For the discussion agents

`benchmark.py run --system agent` calls `answer(data, question, [])` from `app/discuss.py`, exactly as the
website does. `data` is the whole dataset (`timenet_import.catalog.LoadedDataset`). The question ends with
the answer-format instruction, so the agents' reply must end with the `ANSWER:` line to be scored.

## Not covered yet

- **OpenTSLM.** Planned: give the question's series as time series input (normalised, as OpenTSLM is trained) and the question as text, using the code of `opentslm-cik/demo/app.py`. Needs `HF_TOKEN` with Llama 3.2 access, torch and the OpenTSLM code, in a separate environment as in `opentslm-cik/demo/demo.sh setup`.
- **Open questions** ("what stands out?"). Planned: score them by recomputing every number and date in the answer, and by how many facts the answer finds out of those code finds (biggest change, peak, trend) or planted (the café's closed week).
- **One run per question.** The same question asked twice can get a different answer; repeated runs would show how much.
