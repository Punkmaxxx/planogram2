#!/usr/bin/env python3
"""Populate velocity from real Lovettsville movement, store-only.

Source: the SPINS movement workbook, column L (Lovettsville units, 52 weeks
ending 2026-10-05). Only rows with that column populated carry store data; the
other 97.8% are Mid-Atlantic regional totals and are deliberately not written,
because Product.velocity cannot record which kind a value is.

velocity = units / 52, rounded to 3dp. Zero is a real measurement and is
written; NULL still means unknown.

The not-sold workbook yields a prune list, emitted as a review artifact rather
than applied: 7 of its 23 overlaps also carry non-zero Lovettsville units, so
the two files disagree and the measured units go into the list for a human.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from openpyxl import load_workbook

from planogram.upc import gtin_check_digit

DEFAULT_DB = Path("planogram.db")
DEFAULT_MOVEMENT = Path.home() / "Documents" / "Lovettsville Item Movement Through 100526.xlsx"
DEFAULT_NOTSOLD = Path.home() / "Documents" / "Lovettsville SPINS Items Not Sold 52 weeks.xlsx"
DEFAULT_OUT = Path("data/enrich_qa")
WEEKS = 52
ACTION_WRITE = "WRITE"
VELOCITY_FIELDS = (
    "action", "product_code", "upc", "brand", "description", "units_52", "velocity", "note",
)
PRUNE_FIELDS = (
    "product_code", "upc", "brand", "description", "units_52", "conflict", "note",
)


def key_for(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    return digits.lstrip("0").zfill(14) if digits else ""


def velocity_for(units: float) -> float:
    return round(units / WEEKS, 3)


def load_movement(path: Path) -> dict[str, float]:
    workbook = load_workbook(path, read_only=True)
    sheet = workbook.active
    units: dict[str, float] = {}
    for row in sheet.iter_rows(min_row=4, values_only=True):
        if not row[2] or row[11] in (None, "-", ""):
            continue
        key = key_for(str(row[2]))
        if not key:
            continue
        try:
            units[key] = float(row[11])
        except (TypeError, ValueError):
            continue
    workbook.close()
    return units


def load_notsold(path: Path) -> set[str]:
    workbook = load_workbook(path, read_only=True)
    sheet = workbook.active
    keys: set[str] = set()
    for row in sheet.iter_rows(min_row=3, values_only=True):
        if not row[4]:
            continue
        digits = re.sub(r"\D", "", str(row[4]))
        if len(digits) == 12:
            digits += str(gtin_check_digit(digits))
        key = digits.lstrip("0").zfill(14)
        if key:
            keys.add(key)
    workbook.close()
    return keys


def read_products(conn: sqlite3.Connection) -> list[tuple[str, str, str, str, float | None]]:
    rows = conn.execute(
        "select code, upc, brand, description, velocity from product order by code"
    ).fetchall()
    return [(r[0], r[1] or "", r[2] or "", r[3] or "", r[4]) for r in rows]


def build(
    products: list[tuple[str, str, str, str, float | None]],
    units: dict[str, float],
    notsold: set[str],
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    velocity_rows: list[dict[str, str]] = []
    prune_rows: list[dict[str, str]] = []
    for code, upc, brand, description, existing in products:
        key = key_for(upc)
        measured = units.get(key)
        if key in notsold:
            conflict = measured is not None and measured > 0
            prune_rows.append(
                {
                    "product_code": code,
                    "upc": upc,
                    "brand": brand,
                    "description": description,
                    "units_52": "" if measured is None else f"{measured:g}",
                    "conflict": "yes" if conflict else "no",
                    "note": "sold but listed not-sold" if conflict else "no store sales",
                }
            )
        if measured is None or existing is not None:
            continue
        velocity_rows.append(
            {
                "action": ACTION_WRITE,
                "product_code": code,
                "upc": upc,
                "brand": brand,
                "description": description,
                "units_52": f"{measured:g}",
                "velocity": f"{velocity_for(measured):.3f}",
                "note": "zero sales measured" if measured == 0 else "",
            }
        )
    return velocity_rows, prune_rows


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_plan(
    velocity_rows: list[dict[str, str]],
    prune_rows: list[dict[str, str]],
    products: int,
    out_dir: Path,
    stamp: str,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    plan = out_dir / f"velocity-{stamp}.csv"
    write_csv(plan, VELOCITY_FIELDS, velocity_rows)
    write_csv(out_dir / f"prune-candidates-{stamp}.csv", PRUNE_FIELDS, prune_rows)
    conflicts = [r for r in prune_rows if r["conflict"] == "yes"]
    report = [
        f"plan generated {stamp}",
        f"products: {products}",
        f"velocity rows: {len(velocity_rows)} ({len(velocity_rows) / max(products, 1):.2%})",
        f"prune candidates: {len(prune_rows)}",
        f"prune conflicts (sold but listed not-sold): {len(conflicts)}",
        "velocity is store-only; regional-only items stay NULL",
    ]
    (out_dir / f"velocity-report-{stamp}.txt").write_text(
        "\n".join(report) + "\n", encoding="utf-8"
    )
    return plan


def apply(conn: sqlite3.Connection, source: Path, db: Path) -> int:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    with source.open(newline="", encoding="utf-8") as handle:
        rows = [r for r in csv.DictReader(handle) if r["action"] == ACTION_WRITE]
    if not rows:
        print("no WRITE rows")
        return 0
    backup = db.with_name(f"{db.name}.before-velocity-{stamp}")
    shutil.copy2(db, backup)
    recovery = db.parent / "data" / f"recovery-pre-velocity-{stamp}.csv"
    with recovery.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["code", "upc", "velocity", "captured_at"])
        for row in rows:
            found = conn.execute(
                "select upc, velocity from product where code = ?", (row["product_code"],)
            ).fetchone()
            writer.writerow([row["product_code"], found[0] if found else "",
                             found[1] if found and found[1] is not None else "", stamp])
    with conn:
        changed = 0
        for row in rows:
            cursor = conn.execute(
                "update product set velocity = ? where code = ? and velocity is null",
                (float(row["velocity"]), row["product_code"]),
            )
            changed += cursor.rowcount
    print(f"backup: {backup}")
    print(f"recovery: {recovery}")
    print(f"rows updated: {changed}")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--movement", type=Path, default=DEFAULT_MOVEMENT)
    parser.add_argument("--notsold", type=Path, default=DEFAULT_NOTSOLD)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--commit", action="store_true")
    parser.add_argument("--from", dest="source", type=Path)
    args = parser.parse_args(argv)

    if args.commit and args.source is None:
        parser.error("--commit requires --from")
    if not args.plan and not args.commit:
        parser.error("choose --plan or --commit")
    if not args.db.exists():
        raise SystemExit(f"{args.db}: not found")

    conn = sqlite3.connect(args.db)
    try:
        if args.plan:
            products = read_products(conn)
            velocity_rows, prune_rows = build(
                products, load_movement(args.movement), load_notsold(args.notsold)
            )
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            plan = write_plan(velocity_rows, prune_rows, len(products), args.out, stamp)
            print(f"plan: {plan}")
            print(f"velocity rows: {len(velocity_rows)}  prune candidates: {len(prune_rows)}")
        if args.commit and args.source is not None:
            apply(conn, args.source, args.db)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
