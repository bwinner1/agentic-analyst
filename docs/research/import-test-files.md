# Test files for the agentic import

Downloaded and inspected on 1 Dec 2026. Each file was chosen because it has a different problem the import has to handle. Counts and quirks below come from reading the files, not from their documentation. The plan that uses them is [import-plan.md](../import-plan.md).

## Overview

| # | File | Split | Format | Size | Licence |
| --- | --- | --- | --- | --- | --- |
| 1 | ETTh1 (electricity transformer) | development | CSV | 17,420 rows | Not confirmed: GitHub detects none |
| 2 | Bike Sharing `hour.csv` (UCI) | development | CSV | 17,379 rows | CC BY 4.0, as listed by UCI |
| 3 | Basel hotel arrivals | development | CSV | 10,881 rows | CC BY 4.0 (dataset metadata, checked 1 Dec) |
| 4 | ONS CPIH annual rate | development | CSV | 642 data rows | Open Government Licence (not re-checked) |
| 5 | Time-MMD Economy | test | CSV | 447 rows | The repo has no licence file |
| 6 | Zurich Bahnhofstrasse pedestrians | test | CSV | 181,364 rows | CC BY (catalogue metadata, checked 1 Dec) |
| 7 | UCI Air Quality | test | CSV, and XLSX of the same data | 9,357 rows + 114 empty | CC BY 4.0, as listed by UCI |
| 8 | EIA WTI spot price | test | legacy XLS | 9,552 rows | US government work, public domain (not re-checked) |
| 9 | US Census retail sales (MRTS) | test | XLSX, 35 sheets | 124 rows in the 2026 sheet | US government work, public domain (not re-checked) |
| 10 | UCI Online Retail II | test | XLSX, 2 sheets, 45 MB | 1,067,371 rows | CC BY 4.0, as listed by UCI |
| 11 | Iris (UCI) | test | CSV, no header | 150 rows | CC BY 4.0, as listed by UCI |

UCI's API did not return a licence field on 1 Dec, so the UCI licences are as the UCI pages list them.

## What each file tests

The Intent is what the model is given. It is set only where the file cannot tell the model what is wanted. The Expected plans are in `evaluation/import/expected/`; `evaluation/import/cases.json` holds the Intents, the counts each plan must give, and the defensible alternatives (other accepted plans, signals that may be left out, other right units).

1. **ETTh1.** The easy case: one `date` column (`2016-07-01 00:00:00`), 7 numeric columns, hourly, no gaps. Expected: one Record, 7 Signals, regular hourly axis. Intent: none.
2. **Bike Sharing `hour.csv`.** Date (`dteday`) and hour (`hr`) are separate columns. 165 of 17,544 hours are absent and must stay absent. `season`, `yr`, `mnth`, `weekday`, `holiday`, `workingday` are calendar helpers, not Signals; `instant` is a row number. `cnt` equals `casual + registered` in every row. Intent: none.
3. **Basel hotel arrivals.** Long format: one row per month and origin country (77 origins, 142 months, 2015-01 to 2026-10). German column names (`datum`, `herkunftsland`, `anzankuenfte`, `anzlogiernaechte`), newest month first, a UTF-8 byte-order mark, and `jahr`/`monat` repeating `datum`. One origin ("Mittelamerika, Karibik") exists for only 89 of 142 months, because the category was renamed. Intent: "Monthly arrivals and overnight stays per origin country."
4. **ONS CPIH annual rate.** Eight metadata rows above the data (title, `Unit` `%`, release date). Then three frequencies stacked in one column: 37 yearly rows (`1989`), 151 quarterly (`1989 Q1`) and 454 monthly (`1989 JAN`). They must not be mixed into one Signal. Intent: "The monthly rate."
5. **Time-MMD Economy.** Years run newest first, months within a year oldest first (January 2024, February 2024, March 2024, January 2023, ...). Four columns describe the same date (`Month`, `start_date`, `date`, `end_date`). `OT` equals `Exports - Imports`. The file states no unit; the values look like millions of USD, which is not a pint unit anyway. Intent: none.
6. **Zurich Bahnhofstrasse pedestrians.** Four sensors in long format (`location_id` 329, 330, 331, 670), hourly, timestamps in UTC (`2021-09-28T22:00:00Z`). 38 columns, most of them breakdowns of `pedestrians_count` (direction, adults and children, zones). `weather_condition` is text, `temperature` a covariate. 16 rows are flagged `unverified`; `collection_type` is empty for 27,947 rows. The sensors are reported to cover overlapping parts of the street (not re-checked here), so they must not be added together. Intent: "Hourly pedestrian count per sensor, with temperature."
7. **UCI Air Quality.** Semicolon-separated, comma as decimal mark, date (`10/03/2004`) and time (`18.00.00`) in separate columns. `-200` means missing: from 366 cells (most columns) up to 8,443 of 9,357 (`NMHC(GT)`). In `CO(GT)`, 91 of the 1,683 markers are written `-200,0`, so a marker must match by value, not only as text. 114 empty rows and two empty columns at the end. The zip also holds an XLSX of the same data with real dates and times, so both formats should give the same dataset. Intent: none.
8. **EIA WTI spot price.** A `Contents` sheet before the data sheet `Data 1`, which has two title rows above the header. Dates are Excel serial numbers (`31414` is 2 Jan 1986). Prices exist on trading days only, so weekends and holidays are not missing data. Unit: dollars per barrel (not a pint unit). Intent: none.
9. **US Census retail sales (MRTS).** One sheet per year, newest first. Months run across the columns, kinds of business down the rows with NAICS codes; the rows form a hierarchy of totals and subtotals. Each sheet has a not-adjusted block and a seasonally adjusted block, footnotes, and `(S)` or `(NA)` in 81 cells of the 2026 sheet. Values in millions of USD. The publisher replaces the file every month. Intent: "Monthly sales by kind of business, not seasonally adjusted." Months across the columns may be beyond the first version of the schema (see the plan, step 2).
10. **UCI Online Retail II.** Transactions, not a series (`Invoice`, `StockCode`, `Description`, `Quantity`, `InvoiceDate`, `Price`, `Customer ID`, `Country`), so rows must be summed into a series. Traps: the sheets overlap from 1 Dec 2010 to 9 Dec 2010 20:01, and all 22,523 rows of the second sheet in that period repeat rows of the first (checked on 1 Dec; an earlier count of 23,221 came from a join that counts duplicate lines more than once); another 11,812 lines are identical to an earlier line in the same sheet, which may be real (the same item twice on an invoice), so only the copies across sheets should be dropped; about 19,500 cancellations (`Invoice` starting with `C`, negative quantity); about 6,200 rows with price 0 or below; about 243,000 rows without a customer; sales on only 604 days. Intent: "Daily revenue per country."
11. **Iris.** Not a time series: four measurements and a species, no header, no time column. Expected: `is_time_series = false`, no dataset written. Intent: none.

## Files made by code (added 4 Dec 2026)

`evaluation/import/derive.py` makes three more cases, deterministically, so `fetch.py` checks them against pinned checksums like the downloads.

| Case | Split | Made from | Why |
| --- | --- | --- | --- |
| `cafe_sales` | development | nothing: a synthetic log of 16,893 café receipt lines, three branches, 6 Jan to 29 Mar 2025 | The development files had no transactions to aggregate, so aggregation could only be judged on Online Retail, a test file. It has refunds (receipts `S...` with negative quantities), closed Sundays at two branches, a branch that opens on 3 Feb and closes for a week in March, and 746 identical lines that are real (the same item twice on one receipt). Intent: "Daily revenue per branch." |
| `air_quality_disguised` | test | Air Quality | The same file with a neutral name (`messreihe.csv`), German and numbered column names (`Datum`, `Zeit`, `kanal_01` ... `kanal_13`) and `-999` instead of `-200`. The model recognised the original by its name and columns and knew its `-200` code from memory; this copy measures the privacy levels without that. |
| `iris_disguised` | test | Iris | Neutral name (`proben.csv`) and class names (`Typ A`, `Typ B`, `Typ C`): is a file without a time column refused because of its structure, not because the model knows Iris? |

## Sources and checksums (1 Dec 2026)

Files marked *moving* are replaced by their publisher, so their checksum will change; the fetch script should keep the dated copy used for the evaluation.

| # | URL | sha256 |
| --- | --- | --- |
| 1 | https://raw.githubusercontent.com/zhouhaoyi/ETDataset/main/ETT-small/ETTh1.csv (branch, pin a commit) | `f18de3ad269cef59bb07b5438d79bb3042d3be49bdeecf01c1cd6d29695ee066` |
| 2 | https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip | `b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401` |
| 3 | https://data.bs.ch/api/explore/v2.1/catalog/datasets/100107/exports/csv?delimiter=%2C (moving) | `a5a91e172885b72933afbfc424f5742aa1866a6f4318e9fd14ec5ccf2e2bbec6` |
| 4 | https://www.ons.gov.uk/generator?format=csv&uri=/economy/inflationandpriceindices/timeseries/l55o/mm23 (moving) | `5be75a0500118a2446f2c7159c991364bda32c0ed0b627a8c2ab8714f1462bc6` |
| 5 | https://raw.githubusercontent.com/AdityaLab/Time-MMD/00281e2d86058286d5548b15a7670e8eda57ef62/numerical/Economy/Economy.csv | `b6a5d18fef4d0ef20425e7704a4831a93cce69e3ead766f47880e90e1ae693a5` |
| 6 | https://data.stadt-zuerich.ch/dataset/hystreet_fussgaengerfrequenzen/download/hystreet_fussgaengerfrequenzen_seit2021.csv (moving) | `a9993f8ca236cd4a53e675531c6391f172ebbc2173bcfe799b429a28efb4f681` |
| 7 | https://archive.ics.uci.edu/static/public/360/air+quality.zip | `d4a64013fb385288a8a48d9d193ca7079b2e1bbddf6f8d458feb8c08ab2b8a2a` |
| 8 | https://www.eia.gov/dnav/pet/hist_xls/RWTCd.xls (moving) | `14ad9c3f78c0c82e5e03d78e721e3ab41cce62e18f9ead745bfbdfbb598b9309` |
| 9 | https://www.census.gov/retail/mrts/www/mrtssales92-present.xlsx (moving) | `50dc85091a4b0e815acb08956d24fbdd3ba6ea139dd2ad4c8980bdaaa98793ae` |
| 10 | https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip | `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb` |
| 11 | https://archive.ics.uci.edu/static/public/53/iris.zip | `d11fe30213d36434a0879aab7cb00ce3c812eb7ba2495874438abff7b7b762e9` |

## What may go into the repo

Small files under an open licence could be committed as fixtures: Bike Sharing, Air Quality, Basel, Zurich (a cut-down copy; the full file is 36 MB), ONS, EIA, Iris. ETTh1 (licence not confirmed), Time-MMD (no licence file), Online Retail II (45 MB) and MRTS (moving) should only be downloaded by the fetch script.
