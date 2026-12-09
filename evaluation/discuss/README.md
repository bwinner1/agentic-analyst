# Discussion benchmark

Questions about imported datasets, with answers computed by code. It measures how well a system answers
questions about time series data, and compares:

| System | What it gets | Status |
| --- | --- | --- |
| `agent` | The website's discussion agents: Dmitry's analyst agents through `app/discuss.py` `respond()`, with the whole dataset | Works: OpenRouter or a local server; default model `qwen/qwen4-35b-a3b` (paid), `--model` for another |
| `llm` | A plain LLM, with the columns and the span the question is about as a CSV table in the prompt | Works: OpenRouter (default Nemotron), a local server or Claude |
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

So a wrong answer is wrong, not a different reading of the question. Where a question could be read in two
ways, it says which: what counts as a rise, that a gap ends a run, which days count as weekdays, which clock
the hours are on.

## Two versions

- **Version 1** (71 questions, `discuss_bench/questions.py`): one value, one extreme, one total over a period.
  Nemotron reading the table got 67 of 71 right, so it barely tells systems apart.
- **Version 2** (71 questions, `discuss_bench/harder.py`): questions that need several steps over many values,
  as an analyst would answer them with code: totals over moving windows, runs of rises or of values above a
  threshold, daily totals from hourly values, averages per hour of the day, two records compared over many
  periods, shares of a total, correlations, averages under a condition, gaps in the data, ratios of two signals.
  It adds four hourly datasets with 9,000 to 180,000 values, and asks one question of each kind about each
  version 1 dataset it fits. The plain LLM still gets the table, cut to the question's span: a median of
  190,000 characters, at most 970,000.

`run --version 1` or `--version 2` asks one version; `results.md` shows both.

## Datasets

All nine are import test files (`evaluation/import/cases.json`), converted with their hand-checked
Expected plans, so no model touches the data. The last four came with version 2.

| Key | Dataset | Shape |
| --- | --- | --- |
| `cafe` | Café sales (synthetic) | Daily revenue of 3 branches, Jan to Mar 2025. Planted: Campus opens on 3 Feb and is closed 3 to 8 Mar; Altstadt and Campus are closed on Sundays |
| `basel` | Hotel arrivals in Basel | Monthly arrivals and overnight stays from 77 countries and regions, 2015 to 2026 |
| `cpih` | UK CPIH annual rate | Monthly inflation rate, 1989 to 2026 |
| `wti` | WTI crude oil spot price | Trading days, 1986 to 2026 (including the negative price of 20 Apr 2020) |
| `trade` | US trade | Monthly exports, imports and trade balance, 1987 to 2024 |
| `bike` | Bike sharing, Washington D.C. | Hourly rentals (casual, registered, total) and weather, 2011 to 2012; 165 hours without values |
| `ett` | Electricity transformer (ETTh1) | Hourly oil temperature and six loads, Jul 2016 to Jun 2018 |
| `air` | Air quality in an Italian city | Hourly gas concentrations, temperature and humidity, Mar 2004 to Apr 2005; many values missing |
| `zurich` | Pedestrians on Zurich's Bahnhofstrasse | Hourly pedestrian counts and temperature at 4 locations, Sep 2021 to Dec 2026 (UTC) |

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

At most two per template and dataset, 71 questions in all.

Version 2:

| Template | Level | Example | Answer |
| --- | --- | --- | --- |
| `rolling_peak` | hard | Over which seven consecutive days in 2011 were rentals by casual users highest in total? | date |
| `rise_streak` | hard | How many times in a row at most did the WTI spot price fall from one trading day to the next in 2011? | number |
| `above_streak` | hard | What is the largest number of hours in a row in 2017 in which the low useful load (LUFL) was below 2.3? | number |
| `daily_extreme` | hard | On which day in 2017 was the daily average of the oil temperature (OT) highest? | date |
| `hour_profile` | hard | On average in 2024, at which hour of the day was the number of pedestrians at Lintheschergasse highest on Saturdays and Sundays? | number |
| `growth_rank` | hard | Which counting location had the largest decrease in total number of pedestrians from 2024 to 2025? | name |
| `beats_count` | hard | In how many months in 2019 were hotel arrivals from Vereinigte Staaten von Amerika higher than from Frankreich? | number |
| `share_of_total` | hard | Of the total revenue across all 3 branches in February 2025, what percentage was at the Bahnhof branch? | number |
| `correlation_rank` | hard | Which of the signals co_gt, nox_gt, c6h6_gt, t and rh is most strongly correlated with the NO2 concentration? | name |
| `conditional_mean` | hard | What was the average hourly value of bike rentals in 2012 over the hours whose weathersit was 3 (light snow or light rain)? | number |
| `missing_count` | medium | In how many hours of June 2004 is there no value of the benzene concentration in the data? | number |
| `ratio_extreme` | hard | In which month in 2011 was the ratio of US exports to US imports highest? | date |

At most two per template on the hourly datasets and one on the others: 71 questions. Both versions are in
`questions.jsonl`; regenerate it with `build`. Adding version 2 left the version 1 questions unchanged.

## Answers and scoring

Every system gets the question plus one instruction: end the reply with a line `ANSWER: <answer>` in a
stated form (a number without units, `YYYY-MM-DD`, `YYYY-MM`, one of a list, yes or no). Only that line is
scored, so a system may reason as long as it likes.
- **Numbers** are right within 0.5% (and an absolute margin for small values); counts must be exact; percent changes within 0.5 percentage points (or 1% of the value, if that is more).
- **Dates** must match at the question's granularity: a month question accepts any day in that month.
- **Names** must match one of the options, ignoring case. "Deutschland (Germany)" counts, "Deutschland or Frankreich" does not.

A reply without an `ANSWER:` line, or one that cannot be read, counts as wrong and as a format failure.
A call that failed (network, rate limit) is not saved and is asked again on the next run. A request the
model refuses outright, usually because the table is longer than it takes, counts as no answer.

## Run it

```
.venv/bin/python evaluation/import/fetch.py                       # the source files, once
.venv/bin/python evaluation/discuss/benchmark.py build             # datasets into data/registry, questions.jsonl
.venv/bin/python evaluation/discuss/benchmark.py run --system llm  # OpenRouter Nemotron; --backend claude|local, --model
.venv/bin/python evaluation/discuss/benchmark.py run --system agent --model nvidia/nemotron-3.5-super-vl:free
.venv/bin/python evaluation/discuss/benchmark.py score             # results.md, results.json
```

`run` writes `runs/<system>_<model>/answers.jsonl` and skips questions already answered. `--only cafe basel`
and `--limit N` ask fewer questions. Tests: `.venv/bin/pytest tests/test_discuss_benchmark.py`.

## The agent system

`benchmark.py run --system agent` calls `respond(data, question, [])` from `app/discuss.py`, as the website's
chat does: the analyst agents in `src/analyst_agents` plan, run Python on the dataset in an offline sandbox and
check every number. `data` is the whole dataset. The question ends with the answer-format instruction; the
reply that is scored is the chat's reply followed by `ANSWER: <final_answer>`, the answer the agents' code
computed (the field Dmitry's DABStep runner scores too). A reply the verifier did not pass has no
`final_answer` and counts as no answer. `answers.jsonl` keeps per question the status, the tokens, the number of
model calls and the run folder under `analysis_runs/` with the code and its trace.

Options: `--backend openrouter|local`, `--model`, `--base-url`, `--privacy full|masked|schema` (default
`masked`), `--workers` (default 4; each question takes a few minutes on a free model).

## Not covered yet

- **OpenTSLM.** Planned: give the question's series as time series input (normalised, as OpenTSLM is trained) and the question as text, using the code of `opentslm-cik/demo/app.py`. Needs `HF_TOKEN` with Llama 3.2 access, torch and the OpenTSLM code, in a separate environment as in `opentslm-cik/demo/demo.sh setup`.
- **Open questions** ("what stands out?"). Planned: score them by recomputing every number and date in the answer, and by how many facts the answer finds out of those code finds (biggest change, peak, trend) or planted (the café's closed week).
- **One run per question.** The same question asked twice can get a different answer; repeated runs would show how much.
