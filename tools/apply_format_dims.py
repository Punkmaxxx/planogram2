#!/usr/bin/env python3
"""Fill blank product dimensions from the formats.csv preset matching `format`.

Rule 8 permits preset dimensions; scrapers never write them. Presets are
estimates, so `verified` and `measured_at` stay untouched and the rows remain
in the pending-measurements queue.

Only rows whose `format` exists in formats.csv are touched, and each dimension
is written independently, so a partially measured row keeps its real values.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DB = Path("planogram.db")
DEFAULT_FORMATS = Path("data/formats.csv")
FIELDS = ("width_mm", "height_mm", "depth_mm", "weight_g")


def read_formats(path: Path) -> dict[str, dict[str, int]]:
    presets: dict[str, dict[str, int]] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            code = (row.get("code") or "").strip()
            if not code:
                continue
            try:
                presets[code] = {field: int(row[field]) for field in FIELDS}
            except (KeyError, TypeError, ValueError):
                continue
    return presets


def plan(conn: sqlite3.Connection, presets: dict[str, dict[str, int]]) -> list[dict[str, str]]:
    rows = conn.execute(
        "select code, format, width_mm, height_mm, depth_mm, weight_g from product"
        " where trim(coalesce(format, '')) != '' order by code"
    ).fetchall()
    changes: list[dict[str, str]] = []
    for code, fmt, width, height, depth, weight in rows:
        preset = presets.get((fmt or "").strip())
        if preset is None:
            continue
        current = {"width_mm": width, "height_mm": height, "depth_mm": depth, "weight_g": weight}
        fills = {field: str(preset[field]) for field in FIELDS if current[field] is None}
        if fills:
            changes.append({"code": code, "format": fmt or "", **fills})
    return changes


def apply(conn: sqlite3.Connection, changes: list[dict[str, str]], db: Path) -> int:
    if not changes:
        print("nothing to fill")
        return 0
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    backup = db.with_name(f"{db.name}.before-dims-{stamp}")
    shutil.copy2(db, backup)
    recovery = db.parent / "data" / f"recovery-pre-dims-{stamp}.csv"
    with recovery.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["code", "upc", *FIELDS, "captured_at"])
        for change in changes:
            found = conn.execute(
                "select upc, width_mm, height_mm, depth_mm, weight_g from product where code = ?",
                (change["code"],),
            ).fetchone()
            writer.writerow([change["code"], found[0], *found[1:], stamp])

    sql = (
        "update product set "
        + ", ".join(
            f"{field} = case when {field} is null then ? else {field} end" for field in FIELDS
        )
        + " where code = ?"
    )
    with conn:
        changed = 0
        for change in changes:
            ordered = [int(change[field]) if field in change else None for field in FIELDS]
            changed += conn.execute(sql, (*ordered, change["code"])).rowcount
    print(f"backup: {backup}")
    print(f"recovery: {recovery}")
    print(f"rows updated: {changed}")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--formats", type=Path, default=DEFAULT_FORMATS)
    parser.add_argument("--commit", action="store_true")
    args = parser.parse_args(argv)

    if not args.db.exists():
        raise SystemExit(f"{args.db}: not found")
    presets = read_formats(args.formats)
    conn = sqlite3.connect(args.db)
    try:
        changes = plan(conn, presets)
        for change in changes:
            fills = " ".join(f"{field}={change[field]}" for field in FIELDS if field in change)
            print(f"{change['code']} {change['format']}: {fills}")
        print(f"rows to fill: {len(changes)}")
        if args.commit:
            apply(conn, changes, args.db)
        else:
            print("dry run: nothing written")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
