# Evaluation of the agentic import

This folder tests how well the agentic import (`src/timenet_import/`) turns real CSV and Excel files into TimeNet datasets. For each test file, a model reads a Profile of the file and writes an Import plan, and code runs that plan. The resulting dataset is then compared with the dataset of a hand-written Expected plan. The design is in [docs/import-plan.md](../../docs/import-plan.md), and the details of each file are in [docs/research/import-test-files.md](../../docs/research/import-test-files.md).

## Test cases

Fourteen cases: eleven real public files, two disguised copies of them, and one synthetic file. **Development** files may be used to improve the prompt; **test** files are only scored.

| Case | Split | Dataset | What it tests |
| --- | --- | --- | --- |
| `etth1` | development | ETTh1: hourly load and oil temperature of an electricity transformer, Jul 2016 to Jun 2018 (CSV) | The easy case: one ISO time column, seven numeric series, no gaps |
| `bike_hour` | development | UCI Bike Sharing: hourly bike rentals with weather, 2011 to 2012 (CSV) | Date and hour in separate columns; 165 missing hours stay gaps; calendar helper columns; `cnt` is the total of two other columns |
| `basel` | development | Basel-Stadt open data: monthly hotel arrivals and overnight stays by origin country, 2015 to 2026 (CSV) | Long format with 77 entities; newest month first; German column names; byte-order mark |
| `ons_cpih` | development | UK Office for National Statistics: CPIH annual inflation rate (CSV) | Metadata rows above the data; yearly, quarterly and monthly labels mixed in one column |
| `cafe_sales` | development | Synthetic receipts of three cafés, Jan to Mar 2025 (CSV, made by `derive.py`) | Transactions summed into daily revenue per branch; refunds; closed days mean zero revenue; identical lines that are real orders |
| `time_mmd_economy` | test | Time-MMD Economy: monthly US exports, imports and trade balance, 1987 to 2024 (CSV) | Rows out of time order; four columns describing the same month; one column is the difference of two others |
| `zurich_pedestrians` | test | City of Zurich open data: hourly pedestrian counts at four Bahnhofstrasse sensors, from Sep 2021 (CSV) | Long format with sensors; UTC timestamps; 38 columns, most of them breakdowns; the intent picks the columns |
| `air_quality` | test | UCI Air Quality: hourly gas sensor readings in an Italian city, Mar 2004 to Apr 2005 (CSV) | `;` separator and decimal comma; date and time in separate columns; `-200` (also `-200,0`) means missing |
| `air_quality_disguised` | test | The same data with a neutral file name, German and numbered columns, and `-999` (made by `derive.py`) | Finding the missing-value code from the Profile, not from the model's memory of the public dataset |
| `eia_wti` | test | US Energy Information Administration: daily WTI crude oil spot price since 1986 (legacy `.xls`) | Legacy Excel; a contents sheet before the data; title rows above the header; trading days only |
| `census_mrts` | test | US Census Bureau Monthly Retail Trade Survey workbook, one sheet per year (`.xlsx`) | Refusing a layout the plan cannot express (months across the columns, two blocks per sheet): expected outcome `unsupported_layout` |
| `online_retail` | test | UCI Online Retail II: 1.07 million transactions of a UK online retailer, Dec 2009 to Dec 2011, in two sheets (`.xlsx`) | Transactions summed into daily revenue per country; the two sheets overlap by 22,523 rows; cancellations; days without sales |
| `iris` | test | Iris flower measurements (CSV) | Refusing a file without a time column: expected outcome `not_time_series` |
| `iris_disguised` | test | The same data with a neutral file name and class names (made by `derive.py`) | Refusing because of the file's structure, not because the model knows Iris |

Six cases come with an intent, one sentence the model is given about what the person importing wants; the others have none:
- `basel`: "Monthly arrivals and overnight stays per origin country."
- `ons_cpih`: "The monthly rate."
- `cafe_sales`: "Daily revenue per branch."
- `zurich_pedestrians`: "Hourly pedestrian count per sensor, with temperature."
- `census_mrts`: "Monthly sales by kind of business, not seasonally adjusted."
- `online_retail`: "Daily revenue per country."

## Files

| Path | What it is |
| --- | --- |
| `cases.json` | Every case: source URL and pinned sha256, intent, Expected plan, the counts that plan must give (computed with plain pandas), and defensible alternatives (other accepted plans, signals that may be left out, other right units) |
| `expected/` | The Expected plans, as Import plan JSON |
| `fetch.py` | Downloads the files into `data/` (not committed) and checks every checksum; builds the derived and synthetic files with `derive.py` |
| `derive.py` | The disguised copies and the synthetic café file, made deterministically |
| `evaluate.py` | `run` imports the files with a model and writes one log per run to `runs/`; `score` scores every log and writes `results.md` and `results.json` |
| `runs/<model>/v<prompt version>/<privacy>/` | One log per run: everything the model was sent and returned, and every Dry run |
| `results.md`, `results.json` | The latest scores |

## How to run it

```
python evaluation/import/fetch.py                     # download and build the 14 files (about 130 MB)
.venv/bin/pytest tests/test_import_cases.py           # every Expected plan gives its counts on the real file
.venv/bin/python evaluation/import/evaluate.py run --backend openrouter --privacy full masked schema --runs 3
.venv/bin/python evaluation/import/evaluate.py score
```

`run` skips runs that already have a log, so it can be stopped and started again, for example at the daily request limit of free models. The model, prompt version and privacy level of each run are part of its path, so results of different versions are never pooled.

## How a plan is scored

A plan is right when it produces the right dataset: the right outcome (import, `not_time_series` or `unsupported_layout`), the same Records and times, and every required signal with the same values as one of the accepted plans. Two plans written differently but giving the same dataset are equally right (an ISO time or an explicit format, `location_id` or `location_name` as the entity). Units and kinds are counted separately, and extra signals are listed but not counted as wrong. Scoring code: `src/timenet_import/scoring.py`.

## Data and licences

No data file is committed. `fetch.py` downloads each file from its publisher, and the licence of each source is listed in the research note. The synthetic café file is generated by `derive.py` and contains no real data.
