"""The datasets of the benchmark, and the words the questions use for them.

Each one is an import test file (evaluation/import/cases.json), converted with its hand-checked Expected
plan, so no model is involved in the data. The words matter: a question says "hotel arrivals from
Deutschland", not "arrivals for record Deutschland".

Version 1 has five daily and monthly datasets. Version 2 adds four hourly ones (9,000 to 180,000 values), and
facts the harder questions need: which records add up to a whole, which signals to correlate, what a
category code means.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SignalWords:
    phrase: str                   # "hotel arrivals", "the WTI spot price"
    additive: bool                # a total over a period makes sense (counts, revenue); else an average
    unit: str = ""                # said in the question where it helps ("dollars per barrel")
    plural: bool = False          # "hotel arrivals were", not "was"


@dataclass(frozen=True)
class BenchDataset:
    key: str                      # short name used in question ids
    case: str                     # id in evaluation/import/cases.json
    dataset_id: str               # id the Expected plan writes
    title: str
    step: str                     # "hour", "day" or "month": the time step of the series
    signals: dict[str, SignalWords]
    entity: str | None = None     # "branch"; None for a dataset with one record
    entity_plural: str | None = None
    record_phrase: str = ""       # how a question names a record: " at the {} branch", " from {}"
    business_days: bool = False   # daily data without weekends
    planted: dict = field(default_factory=dict)   # facts built into synthetic data, for the README
    version: int = 1              # the benchmark version that added the dataset
    parts_add_up: bool = False    # the records are parts of one whole (branches), so a share of the total makes sense
    correlate: dict[str, list[str]] = field(default_factory=dict)   # target signal -> candidates to rank by correlation
    categories: dict[str, dict[str, str]] = field(default_factory=dict)   # categorical signal -> code -> meaning
    conditions: list[tuple[str, str]] = field(default_factory=list)  # (signal to average, signal that sets the condition)
    ratios: list[tuple[str, str, str]] = field(default_factory=list)  # (numerator, denominator, phrase)
    time_note: str = ""           # said with hour-of-day questions: the time zone of the timestamps, if known


DATASETS: list[BenchDataset] = [
    BenchDataset(
        key="cafe", case="cafe_sales", dataset_id="local/cafe-revenue", title="Café sales (synthetic)", step="day",
        signals={"revenue": SignalWords("revenue", additive=True)},
        entity="branch", entity_plural="branches", record_phrase=" at the {} branch", parts_add_up=True,
        planted={"Campus": "opens on 3 Feb 2025 and is closed 3 to 8 Mar 2025",
                 "Altstadt, Campus": "closed on Sundays"}),
    BenchDataset(
        key="basel", case="basel", dataset_id="local/basel-hotel-arrivals", title="Hotel arrivals in Basel",
        step="month",
        signals={"arrivals": SignalWords("hotel arrivals", additive=True, plural=True),
                 "overnight_stays": SignalWords("overnight stays", additive=True, plural=True)},
        entity="country or region of origin", entity_plural="countries and regions of origin",
        record_phrase=" from {}"),
    BenchDataset(
        key="cpih", case="ons_cpih", dataset_id="local/ons-cpih-annual-rate", title="UK CPIH annual rate",
        step="month", signals={"cpih_annual_rate": SignalWords("the CPIH annual inflation rate", additive=False,
                                                                unit="percent")}),
    BenchDataset(
        key="wti", case="eia_wti", dataset_id="local/wti-spot-price", title="WTI crude oil spot price", step="day",
        signals={"wti_spot_price": SignalWords("the WTI spot price", additive=False, unit="dollars per barrel")},
        business_days=True),
    BenchDataset(
        key="trade", case="time_mmd_economy", dataset_id="local/us-trade-balance", title="US trade", step="month",
        signals={"exports": SignalWords("US exports", additive=True, plural=True),
                 "imports": SignalWords("US imports", additive=True, plural=True),
                 "trade_balance": SignalWords("the US trade balance", additive=True)},
        ratios=[("exports", "imports", "the ratio of US exports to US imports")]),
    # --- version 2: hourly ---
    BenchDataset(
        key="bike", case="bike_hour", dataset_id="local/bike-sharing-hourly", title="Bike sharing, Washington D.C.",
        step="hour", version=2,
        signals={"cnt": SignalWords("bike rentals", additive=True, plural=True),
                 "casual": SignalWords("rentals by casual users", additive=True, plural=True),
                 "registered": SignalWords("rentals by registered users", additive=True, plural=True),
                 "temp": SignalWords("the normalised temperature", additive=False),
                 "hum": SignalWords("the normalised humidity", additive=False),
                 "windspeed": SignalWords("the normalised wind speed", additive=False)},
        correlate={"cnt": ["temp", "hum", "windspeed"], "casual": ["temp", "hum", "windspeed"]},
        categories={"weathersit": {"1": "clear or partly cloudy", "2": "mist or cloudy",
                                   "3": "light snow or light rain"}},
        conditions=[("cnt", "weathersit"), ("casual", "weathersit")],
        ratios=[("casual", "cnt", "the share of rentals by casual users")],
        time_note="local time"),
    BenchDataset(
        key="ett", case="etth1", dataset_id="local/etth1", title="Electricity transformer (ETTh1)", step="hour",
        version=2,
        signals={"ot": SignalWords("the oil temperature (OT)", additive=False),
                 "hufl": SignalWords("the high useful load (HUFL)", additive=False),
                 "hull": SignalWords("the high useless load (HULL)", additive=False),
                 "mufl": SignalWords("the middle useful load (MUFL)", additive=False),
                 "mull": SignalWords("the middle useless load (MULL)", additive=False),
                 "lufl": SignalWords("the low useful load (LUFL)", additive=False),
                 "lull": SignalWords("the low useless load (LULL)", additive=False)},
        correlate={"ot": ["hufl", "hull", "mufl", "mull", "lufl", "lull"],
                   "hufl": ["hull", "mufl", "mull", "lufl", "lull"]},
        conditions=[("ot", "hufl"), ("ot", "lufl")]),
    BenchDataset(
        key="air", case="air_quality", dataset_id="local/air-quality-italy", title="Air quality in an Italian city",
        step="hour", version=2,
        signals={"co_gt": SignalWords("the CO concentration", additive=False, unit="mg/m³"),
                 "no2_gt": SignalWords("the NO2 concentration", additive=False, unit="µg/m³"),
                 "nox_gt": SignalWords("the NOx concentration", additive=False, unit="ppb"),
                 "c6h6_gt": SignalWords("the benzene concentration", additive=False, unit="µg/m³"),
                 "t": SignalWords("the temperature", additive=False, unit="°C"),
                 "rh": SignalWords("the relative humidity", additive=False, unit="%")},
        correlate={"no2_gt": ["co_gt", "nox_gt", "c6h6_gt", "t", "rh"], "t": ["co_gt", "no2_gt", "nox_gt", "rh"]},
        conditions=[("no2_gt", "t"), ("co_gt", "rh")]),
    BenchDataset(
        key="zurich", case="zurich_pedestrians", dataset_id="local/zurich-bahnhofstrasse-pedestrians",
        title="Pedestrians on Zurich's Bahnhofstrasse", step="hour", version=2,
        signals={"pedestrians": SignalWords("the number of pedestrians", additive=True),
                 "temperature": SignalWords("the temperature", additive=False, unit="°C")},
        entity="counting location", entity_plural="counting locations", record_phrase=" at {}", parts_add_up=True,
        conditions=[("pedestrians", "temperature")], time_note="UTC"),
]

BY_KEY = {d.key: d for d in DATASETS}
