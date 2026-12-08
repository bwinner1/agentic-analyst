"""The datasets of the benchmark, and the words the questions use for them.

Each one is an import test file (evaluation/import/cases.json), converted with its hand-checked Expected
plan, so no model is involved in the data. The words matter: a question says "hotel arrivals from
Deutschland", not "arrivals for record Deutschland".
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
    step: str                     # "day" or "month": the time step of the series
    signals: dict[str, SignalWords]
    entity: str | None = None     # "branch"; None for a dataset with one record
    entity_plural: str | None = None
    record_phrase: str = ""       # how a question names a record: " at the {} branch", " from {}"
    business_days: bool = False   # daily data without weekends
    planted: dict = field(default_factory=dict)   # facts built into synthetic data, for the README


DATASETS: list[BenchDataset] = [
    BenchDataset(
        key="cafe", case="cafe_sales", dataset_id="local/cafe-revenue", title="Café sales (synthetic)", step="day",
        signals={"revenue": SignalWords("revenue", additive=True)},
        entity="branch", entity_plural="branches", record_phrase=" at the {} branch",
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
                 "trade_balance": SignalWords("the US trade balance", additive=True)}),
]

BY_KEY = {d.key: d for d in DATASETS}
