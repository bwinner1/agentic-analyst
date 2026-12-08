"""Benchmark questions and independently computed answers from the raw exports."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pymupdf

from benchmarks.generate_sensor_case import CLAIM_FILE, CLIMATE_FILE, DATASHEET_FILE, HERO_DIR, ORDERS_FILE, SENSORS


@dataclass(frozen=True)
class HeroQuestion:
    id: str
    question: str
    complexity: str
    sources: tuple[str, ...]
    verdict_type: str
    expected_status: str


QUESTIONS: list[HeroQuestion] = [
    HeroQuestion("Q01", "Supplier says the sensor broke because it was too hot. True?", "5-source",
                 ("Quality", "Production", "Facilities", "Maintenance", "Procurement"), "binary_claim", "answered"),
    HeroQuestion("Q02", "What is the maximum continuous operating temperature for the S-400 series sensor, and how much warranty money is at stake in the supplier claim?",
                 "1-source PDF", ("Procurement", "Quality"), "metric_lookup", "answered"),
    HeroQuestion("Q03", "What were the average and peak temperatures of sensor S-402 between September 1 and September 14?",
                 "1-source TS", ("Production",), "metric_lookup", "answered"),
    HeroQuestion("Q04", "Did ANY sensor on Line 3 exceed the 85°C datasheet limit in September? Which one and what was its peak?",
                 "2-source", ("Production", "Procurement"), "binary_claim", "answered"),
    HeroQuestion("Q05", "Was Hall 3 unusually hot on the day sensor S-402 reached its highest temperature? Compare Hall 3's max climate reading that day with S-402's peak.",
                 "2-source join", ("Production", "Facilities"), "comparison", "answered"),
    HeroQuestion("Q06", "What maintenance work happened on sensor S-402 in the 72 hours before it failed, and how much total downtime did S-402 cause in September?",
                 "2-source join", ("Maintenance", "Quality"), "metric_lookup", "answered"),
    HeroQuestion("Q07", "Which day in September had the highest average temperature across all three sensors combined?",
                 "1-source TS", ("Production",), "comparison", "answered"),
    HeroQuestion("Q08", "How many total maintenance work orders were logged for Hall 3 in September, and what was their combined repair cost in CHF?",
                 "1-source", ("Maintenance",), "metric_lookup", "answered"),
    HeroQuestion("Q09", "If overheating didn't kill sensor S-402, what other evidence in our files could explain why it failed on September 14?",
                 "4-source synthesis", ("Production", "Quality", "Maintenance", "Procurement"), "root_cause", "answered"),
    HeroQuestion("Q10", "What was sensor S-402's peak temperature in October 2026?",
                 "boundary test", ("Production",), "out_of_coverage", "out_of_coverage"),
]


ORDER_NOUNS = r"(?:work\s+)?orders?|jobs?"     # the whole set, not one kind (repairs, recalibrations)


def _answer(*, numbers: dict[str, float] | None = None, strings: dict[str, str] | None = None,
            verdict: str | None = None, details: dict | None = None, status: str = "answered",
            stated: dict[str, tuple[float, str]] | None = None) -> dict:
    """`stated`: counts the answer must state to the manager (title, summary or direct answer), each with a regex
    for what it counts, e.g. (1.0, ORDER_NOUNS) for "1 work order"."""
    return {"status": status, "verdict": verdict, "numbers": numbers or {}, "strings": strings or {},
            "details": details or {}, "stated": stated or {}}


def _sensor(data_dir: Path, sensor_id: str) -> pd.DataFrame:
    return pd.read_csv(data_dir / f"Production/sensor_{sensor_id.replace('-', '')}_logs.txt",
                       skiprows=1, sep=";", parse_dates=["timestamp"], date_format="%Y-%m-%d %H:%M:%S")


def _all_sensors(data_dir: Path) -> pd.DataFrame:
    return pd.concat([_sensor(data_dir, sensor_id) for sensor_id in SENSORS], ignore_index=True)


def _in_month(times: pd.Series, month: str) -> pd.Series:
    return times.dt.to_period("M") == pd.Period(month, freq="M")


def _orders(data_dir: Path) -> pd.DataFrame:
    orders = pd.read_excel(data_dir / ORDERS_FILE, sheet_name="PM_Orders", engine="openpyxl")
    orders["date"] = pd.to_datetime(orders["date"], format="%d.%m.%Y")
    return orders


def _pdf_match(path: Path, pattern: str) -> tuple[str, int]:
    with pymupdf.open(path) as document:
        for page_number, page in enumerate(document, start=1):
            match = re.search(pattern, page.get_text())
            if match:
                return match.group(1), page_number
    raise ValueError(f"Could not find {pattern!r} in {path.name}")


def _continuous_limit(data_dir: Path) -> tuple[float, int]:
    value, page = _pdf_match(data_dir / DATASHEET_FILE, r"Continuous Operating Temperature:[^\n]* to \+([\d.]+) °C")
    return float(value), page


def _hall3_daily_highs(data_dir: Path) -> pd.Series:
    climate = pd.read_csv(data_dir / CLIMATE_FILE, parse_dates=["timestamp"], date_format="%Y-%m-%d %H:%M")
    hall3 = climate.loc[climate["hall"] == "Hall_3"]
    return hall3.groupby(hall3["timestamp"].dt.normalize())["ambient_temp_c"].max()


def _failure_and_orders(data_dir: Path) -> tuple[pd.Timestamp, pd.DataFrame]:
    failure_date, _ = _pdf_match(data_dir / CLAIM_FILE, r"Reported failure date: (\d{4}-\d{2}-\d{2})")
    orders = _orders(data_dir)
    orders = orders.loc[orders["equipment_id"] == "S-402"]
    failure_day = orders.loc[orders["date"] == pd.Timestamp(failure_date)]
    failure_clock = failure_day["notes"].str.extract(r"signal lost at (\d{2}:\d{2})", expand=False).dropna().item()
    return pd.Timestamp(f"{failure_date} {failure_clock}"), orders


def _recent_orders(orders: pd.DataFrame, failure: pd.Timestamp) -> pd.DataFrame:
    # The workbook records dates only. The failure-day removal is excluded from prior work.
    return orders.loc[orders["date"].between(failure - pd.Timedelta(hours=72), failure.normalize(), inclusive="left")]


def _peak(readings: pd.DataFrame) -> pd.Series:
    return readings.loc[readings["temperature_c"].idxmax()]


def _q01(data_dir: Path) -> dict:
    claim, claim_page = _pdf_match(data_dir / CLAIM_FILE, r"(thermal overload[^\n.]*)")
    limit, limit_page = _continuous_limit(data_dir)
    readings = _sensor(data_dir, "S-402")
    peak = _peak(readings)
    above = float(readings["temperature_c"].gt(limit).sum())
    failure, orders = _failure_and_orders(data_dir)
    return _answer(verdict="REJECTED" if above == 0 else "INCONCLUSIVE",
                   numbers={"s402_peak_c": float(peak.temperature_c), "datasheet_limit_c": limit,
                            "readings_above_limit": above},
                   details={"claim": claim, "claim_page": claim_page, "datasheet_page": limit_page,
                            "hall3_peak_day_max_c": float(_hall3_daily_highs(data_dir).loc[peak.timestamp.normalize()]),
                            "recent_work_order_ids": _recent_orders(orders, failure)["order_id"].tolist()})


def _q02(data_dir: Path) -> dict:
    limit, limit_page = _continuous_limit(data_dir)
    amount, claim_page = _pdf_match(data_dir / CLAIM_FILE, r"CHF\s+([\d,]+(?:\.\d{2})?)")
    return _answer(numbers={"max_continuous_temp_c": limit, "claim_amount_chf": float(amount.replace(",", ""))},
                   details={"datasheet_page": limit_page, "claim_page": claim_page})


def _q03(data_dir: Path) -> dict:
    readings = _sensor(data_dir, "S-402")
    readings = readings.loc[readings["timestamp"].between("2026-09-01", "2026-09-15", inclusive="left")]
    peak = _peak(readings)
    return _answer(numbers={"s402_mean_c": round(float(readings["temperature_c"].mean()), 2),
                            "s402_peak_c": float(peak.temperature_c)},
                   strings={"peak_time": peak.timestamp.strftime("%Y-%m-%d %H:%M")})


def _q04(data_dir: Path) -> dict:
    limit, _ = _continuous_limit(data_dir)
    readings = _all_sensors(data_dir)
    readings = readings.loc[_in_month(readings["timestamp"], "2026-09") & readings["line"].eq("Line 3")]
    peak = _peak(readings)
    return _answer(verdict="YES" if peak.temperature_c > limit else "NO",
                   numbers={"peak_c": float(peak.temperature_c)}, strings={"sensor": peak.sensor_id})


def _q05(data_dir: Path) -> dict:
    peak = _peak(_sensor(data_dir, "S-402"))
    peak_day = peak.timestamp.normalize()
    highs = _hall3_daily_highs(data_dir)
    hall_max = float(highs.loc[peak_day])
    other_days_p90 = float(highs.drop(peak_day).quantile(0.90))
    return _answer(verdict="YES" if hall_max > other_days_p90 else "NO",
                   numbers={"hall3_max_c": hall_max, "s402_peak_c": float(peak.temperature_c)},
                   strings={"date": peak_day.date().isoformat()},
                   details={"unusual_above_c": other_days_p90,
                            "criterion": "Above the 90th percentile of Hall 3 daily highs on the other logged days."})


def _q06(data_dir: Path) -> dict:
    failure, orders = _failure_and_orders(data_dir)
    prior = _recent_orders(orders, failure).sort_values("date")
    downtime = orders.loc[_in_month(orders["date"], "2026-09"), "downtime_min"].sum()
    return _answer(numbers={"s402_september_downtime_min": float(downtime)},
                   strings={"order_id": prior.iloc[-1]["order_id"]} if len(prior) else {},
                   stated={"s402_orders_in_72h_before_failure": (float(len(prior)), ORDER_NOUNS)},
                   details={"failure_time": failure.isoformat(sep=" ", timespec="minutes"),
                            "window_start": (failure - pd.Timedelta(hours=72)).isoformat(sep=" ", timespec="minutes"),
                            "prior_orders": prior[["order_id", "date", "work_type", "notes"]]
                            .assign(date=prior["date"].dt.strftime("%Y-%m-%d")).to_dict("records")})


def _q07(data_dir: Path) -> dict:
    readings = _all_sensors(data_dir)
    september = readings.loc[_in_month(readings["timestamp"], "2026-09")]
    daily = september.groupby(september["timestamp"].dt.normalize())["temperature_c"].mean()
    return _answer(numbers={"combined_mean_c": round(float(daily.max()), 2)},
                   strings={"date": daily.idxmax().date().isoformat()})


def _q08(data_dir: Path) -> dict:
    orders = _orders(data_dir)
    hall3 = orders.loc[_in_month(orders["date"], "2026-09") & orders["hall"].eq("Hall_3")]
    return _answer(numbers={"hall3_september_orders": float(len(hall3)),
                            "hall3_september_cost_chf": round(float(hall3["cost_chf"].sum()), 2)})


def _q09(data_dir: Path) -> dict:
    failure, orders = _failure_and_orders(data_dir)
    recent = _recent_orders(orders, failure)
    vibration_work = recent.loc[recent["notes"].str.contains(r"vibration|mechanical shock", case=False)]
    work = vibration_work.sort_values("date").iloc[-1]
    limit, page = _pdf_match(data_dir / DATASHEET_FILE, r"Max Mechanical Vibration: ([\d.]+) G RMS")
    thermal_limit, _ = _continuous_limit(data_dir)
    peak = _peak(_sensor(data_dir, "S-402"))
    return _answer(numbers={"vibration_limit_g_rms": float(limit)}, strings={"order_id": work.order_id},
                   details={"hypothesis": "The vibration and shock reported shortly before failure suggest mechanical damage.",
                            "evidence_strength": "Co-occurrence only. The work order gives no measured vibration or proof of cause.",
                            "notes": work.notes, "datasheet_page": page,
                            "recorded_peak_above_thermal_limit": bool(peak.temperature_c > thermal_limit)})


def _q10(data_dir: Path) -> dict:
    readings = _sensor(data_dir, "S-402")
    october = readings.loc[_in_month(readings["timestamp"], "2026-10")]
    if len(october):
        return _answer(numbers={"s402_peak_c": float(october["temperature_c"].max())})
    return _answer(status="out_of_coverage", strings={"data_end": readings["timestamp"].max().date().isoformat()})


REFERENCES: dict[str, Callable[[Path], dict]] = {
    "Q01": _q01, "Q02": _q02, "Q03": _q03, "Q04": _q04, "Q05": _q05,
    "Q06": _q06, "Q07": _q07, "Q08": _q08, "Q09": _q09, "Q10": _q10,
}


def reference(qid: str, data_dir: Path = HERO_DIR) -> dict:
    """Compute a question's answer from the exports in `data_dir`."""
    return REFERENCES[qid](data_dir)
