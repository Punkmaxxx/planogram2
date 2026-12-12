"""Apply a hand-filled residual sheet: category, format and dimensions by code."""

from __future__ import annotations

import argparse
import csv
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DB = Path("planogram.db")
TEXT_FIELDS = ("category", "format", "dim_source")
INT_FIELDS = ("width_mm", "height_mm", "depth_mm", "weight_g", "case_pack")
MEASURED = ("width_mm", "height_mm", "depth_mm", "weight_g")
FIELDS = (*TEXT_FIELDS, *INT_FIELDS)


def read_sheet(path: Path) -> list[dict[str, str]]:
    changes: list[dict[str, str]] = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            code = (row.get("code") or "").strip()
            if not code:
                continue
            fills = {f: (row.get(f) or "").strip() for f in TEXT_FIELDS}
            for field in INT_FIELDS:
                raw = (row.get(field) or "").strip()
                if raw:
                    fills[field] = str(int(float(raw)))
            fills = {f: v for f, v in fills.items() if v}
            if fills and "dim_source" not in fills and any(f in fills for f in MEASURED):
                fills["dim_source"] = "manual"
            if fills:
                changes.append({"code": code, **fills})
    return changes


def apply(conn: sqlite3.Connection, changes: list[dict[str, str]], db: Path) -> int:
    if not changes:
        print("nothing to fill")
        return 0
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    backup = db.with_name(f"{db.name}.before-manual-{stamp}")
    shutil.copy2(db, backup)
    recovery = db.parent / "data" / f"recovery-pre-manual-{stamp}.csv"
    with recovery.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["code", "upc", *FIELDS, "captured_at"])
        for change in changes:
            found = conn.execute(
                f"select upc, {', '.join(FIELDS)} from product where code = ?",
                (change["code"],),
            ).fetchone()
            writer.writerow([change["code"], found[0], *found[1:], stamp])
    with conn:
        changed = 0
        for change in changes:
            sets = ", ".join(f"{f} = ?" for f in change if f != "code")
            values = [change[f] for f in change if f != "code"]
            changed += conn.execute(
                f"update product set {sets} where code = ?", (*values, change["code"])
            ).rowcount
    print(f"backup: {backup}")
    print(f"recovery: {recovery}")
    print(f"rows updated: {changed}")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--sheet", type=Path, default=Path("data/residual.csv"))
    args = parser.parse_args()
    conn = sqlite3.connect(args.db)
    try:
        apply(conn, read_sheet(args.sheet), args.db)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
