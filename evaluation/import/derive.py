"""Test files made by code: disguised copies of public test files, and a synthetic development file.

- Disguised copies keep a public file's structure but change what a model could recognise from memory
  (file name, column names, class names, the missing-value code). They measure the privacy levels
  without the model's knowledge of the original dataset.
- cafe_sales is a synthetic log of café receipts, the development file for transactions to aggregate,
  so that behaviour can be tuned without looking at Online Retail (a test file).

Everything is deterministic (fixed seed, standard library only), so fetch.py can check the output
against a pinned sha256. Called by fetch.py; the files land in data/<case id>/.
"""

from __future__ import annotations

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path


def air_quality_disguised(source: Path, out: Path) -> None:
    """UCI Air Quality with a neutral name, German and numbered column names, and -999 for 'no value'."""
    with source.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh, delimiter=";"))
    header = rows[0]
    renamed = ["Datum", "Zeit"] + [f"kanal_{i:02d}" for i in range(1, 14)] + header[15:]
    swap = {"-200": "-999", "-200,0": "-999,0"}
    body = [[swap.get(cell, cell) if 2 <= i < 15 else cell for i, cell in enumerate(row)] for row in rows[1:]]
    with out.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, delimiter=";", lineterminator="\r\n").writerows([renamed] + body)


def iris_disguised(source: Path, out: Path) -> None:
    """Iris with neutral class names ('Typ A' for 'Iris-setosa', ...)."""
    names = {"Iris-setosa": "Typ A", "Iris-versicolor": "Typ B", "Iris-virginica": "Typ C"}
    lines = source.read_text(encoding="utf-8").splitlines()
    out.write_text("\n".join(",".join(names.get(c, c) for c in line.split(",")) for line in lines) + "\n",
                   encoding="utf-8")


PRODUCTS = [("Kaffee", "4,50"), ("Gipfeli", "2,20"), ("Sandwich", "8,90"), ("Tee", "3,80"), ("Kuchen", "5,50")]
BRANCHES = {"Bahnhof": {"from": date(2025, 1, 6), "sundays": True, "closed": []},
            "Altstadt": {"from": date(2025, 1, 6), "sundays": False, "closed": []},
            "Campus": {"from": date(2025, 2, 3), "sundays": False,
                       "closed": [date(2025, 3, 3) + timedelta(days=d) for d in range(6)]}}   # semester break


def cafe_sales(out: Path, seed: int = 20251) -> None:
    """Synthetic receipts of three cafés, 6 Jan to 29 Mar 2025: ';' separated, decimal comma, refunds as
    receipts 'S...' with negative quantities. Altstadt and Campus are closed on Sundays, Campus opens on
    3 Feb and closes for a week in March, so a day without rows means no sales."""
    rng = random.Random(seed)
    rows = [["Bon", "Zeitpunkt", "Filiale", "Artikel", "Menge", "Preis"]]
    receipt = 100000
    day = date(2025, 1, 6)
    while day <= date(2025, 3, 29):
        for branch, rule in BRANCHES.items():
            if day < rule["from"] or (day.weekday() == 6 and not rule["sundays"]) or day in rule["closed"]:
                continue
            for _ in range(rng.randint(25, 60)):
                receipt += 1
                moment = datetime.combine(day, datetime.min.time()) + timedelta(minutes=rng.randint(6 * 60, 19 * 60))
                refund = rng.random() < 0.01
                for _ in range(rng.randint(1, 3)):
                    product, price = rng.choice(PRODUCTS)
                    quantity = rng.randint(1, 3) * (-1 if refund else 1)
                    rows.append([f"{'S' if refund else 'B'}{receipt}", moment.strftime("%d.%m.%Y %H:%M"), branch,
                                 product, str(quantity), price])
        day += timedelta(days=1)
    with out.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, delimiter=";", lineterminator="\n").writerows(rows)


MAKERS = {"air_quality_disguised": air_quality_disguised, "iris_disguised": iris_disguised, "cafe_sales": cafe_sales}
