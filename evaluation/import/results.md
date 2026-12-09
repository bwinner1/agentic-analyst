# Agentic import: evaluation results

Generated 04 Dec 2026 13:39 by `evaluation/import/evaluate.py score` from the run logs in `evaluation/import/runs/`. Prompt version(s): ['1', '2', '3']. Plans are scored by the dataset they produce (`src/timenet_import/scoring.py`): **dataset right** means the right outcome, the same Records and times, and every required signal with the same values as an accepted plan.

## Summary

Model names end in the prompt version (v1, v2, ...): runs of different versions are never pooled.

| Model | Privacy | Split | Runs | Outcome right | Dataset right | Required signals right | Units right | Mean rounds | Median time | Mean tokens in / out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | full | development | 8 | 8/8 | **8/8** | 36/36 | 36/36 | 1.0 | 46 s | 4,671 / 6,290 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | full | test | 14 | 14/14 | **12/14** | 34/36 | 40/40 | 1.3 | 85 s | 9,972 / 9,826 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | masked | development | 7 | 7/7 | **7/7** | 35/35 | 35/35 | 1.1 | 50 s | 4,714 / 7,501 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | masked | test | 7 | 6/7 | **6/7** | 17/17 | 19/19 | 1.0 | 64 s | 5,613 / 8,450 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | schema | development | 4 | 4/4 | **4/4** | 18/18 | 17/18 | 1.8 | 43 s | 5,482 / 7,425 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | schema | test | 7 | 6/7 | **6/7** | 17/17 | 19/19 | 1.1 | 151 s | 5,451 / 12,545 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v2 | full | development | 1 | 1/1 | **0/1** | 0/1 | 1/1 | 1.0 | 122 s | 14,009 / 14,085 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v2 | masked | development | 1 | 1/1 | **0/1** | 0/1 | 1/1 | 1.0 | 108 s | 7,573 / 10,370 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v2 | schema | development | 1 | 1/1 | **0/1** | 0/1 | 1/1 | 1.0 | 106 s | 6,291 / 11,524 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | full | development | 5 | 5/5 | **5/5** | 19/19 | 19/19 | 1.0 | 50 s | 8,131 / 8,943 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | full | test | 9 | 9/9 | **8/9** | 29/30 | 33/33 | 1.3 | 68 s | 6,817 / 7,939 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | masked | development | 1 | 1/1 | **1/1** | 1/1 | 1/1 | 1.0 | 41 s | 8,115 / 5,971 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | masked | test | 3 | 3/3 | **3/3** | 13/13 | 14/14 | 1.3 | 91 s | 7,923 / 6,839 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | schema | development | 1 | 1/1 | **1/1** | 1/1 | 1/1 | 1.0 | 71 s | 7,159 / 6,619 |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | schema | test | 3 | 3/3 | **2/3** | 1/13 | 14/14 | 1.0 | 55 s | 3,076 / 6,153 |

## Per file: openrouter_nvidia_nemotron-3.5-super-vl_free v1

Dataset right, out of the runs at each privacy level.

| File | Split | full | masked | schema |
| --- | --- | --- | --- | --- |
| basel | development | 2/2 | 2/2 | 1/1 |
| bike_hour | development | 2/2 | 2/2 | 1/1 |
| etth1 | development | 2/2 | 2/2 | 1/1 |
| ons_cpih | development | 2/2 | 1/1 | 1/1 |
| air_quality | test | 2/2 | 1/1 | 1/1 |
| census_mrts | test | 2/2 | 1/1 | 1/1 |
| eia_wti | test | 2/2 | 1/1 | 1/1 |
| iris | test | 2/2 | 1/1 | 1/1 |
| online_retail | test | 0/2 | 0/1 | 0/1 |
| time_mmd_economy | test | 2/2 | 1/1 | 1/1 |
| zurich_pedestrians | test | 2/2 | 1/1 | 1/1 |

## Per file: openrouter_nvidia_nemotron-3.5-super-vl_free v2

Dataset right, out of the runs at each privacy level.

| File | Split | full | masked | schema |
| --- | --- | --- | --- | --- |
| cafe_sales | development | 0/1 | 0/1 | 0/1 |

## Per file: openrouter_nvidia_nemotron-3.5-super-vl_free v3

Dataset right, out of the runs at each privacy level.

| File | Split | full | masked | schema |
| --- | --- | --- | --- | --- |
| basel | development | 1/1 | - | - |
| bike_hour | development | 1/1 | - | - |
| cafe_sales | development | 1/1 | 1/1 | 1/1 |
| etth1 | development | 1/1 | - | - |
| ons_cpih | development | 1/1 | - | - |
| air_quality | test | 1/1 | - | - |
| air_quality_disguised | test | 1/1 | 1/1 | 0/1 |
| census_mrts | test | 1/1 | - | - |
| eia_wti | test | 0/1 | - | - |
| iris | test | 1/1 | - | - |
| iris_disguised | test | 1/1 | 1/1 | 1/1 |
| online_retail | test | 1/1 | 1/1 | 1/1 |
| time_mmd_economy | test | 1/1 | - | - |
| zurich_pedestrians | test | 1/1 | - | - |

## Runs whose dataset was not right

| Model | Privacy | File | Run | Status | What differs |
| --- | --- | --- | --- | --- | --- |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | full | online_retail | 1 | ready | different values in ['Quantity x Price'] |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | full | online_retail | 2 | ready | different values in ['Quantity x Price'] |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | masked | online_retail | 1 | failed | no valid plan (no valid plan after 3 attempts: plan: Value error, empty_buckets is required when aggregate_rows is true and must be null otherwise) |
| openrouter_nvidia_nemotron-3.5-super-vl_free v1 | schema | online_retail | 1 | failed | no valid plan (no valid plan after 3 attempts: plan: Value error, empty_buckets is required when aggregate_rows is true and must be null otherwise) |
| openrouter_nvidia_nemotron-3.5-super-vl_free v2 | full | cafe_sales | 1 | ready | different values in ['Menge x Preis'] |
| openrouter_nvidia_nemotron-3.5-super-vl_free v2 | masked | cafe_sales | 1 | ready | different values in ['Menge x Preis'] |
| openrouter_nvidia_nemotron-3.5-super-vl_free v2 | schema | cafe_sales | 1 | ready | different values in ['Menge x Preis'] |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | schema | air_quality_disguised | 1 | ready | different values in ['kanal_01', 'kanal_02', 'kanal_03', 'kanal_04', 'kanal_05', 'kanal_06', 'kanal_07', 'kanal_08', 'kanal_09', 'kanal_10', 'kanal_11', 'kanal_12', 'kanal_13'] |
| openrouter_nvidia_nemotron-3.5-super-vl_free v3 | full | eia_wti | 1 | ready | times differ (1 Records, 14,937 times; expected 1, 9,552); different values in ['Cushing, OK WTI Spot Price FOB (Dollars per Barrel)'] |

## Extra signals (not counted as wrong)

- openrouter_nvidia_nemotron-3.5-super-vl_free v1, full, bike_hour run 1: season, holiday, workingday
- openrouter_nvidia_nemotron-3.5-super-vl_free v1, masked, bike_hour run 1: season, holiday, workingday
