"""Export products lacking a category or dimensions, for manual completion."""

from __future__ import annotations

import argparse
import csv
import sqlite3
from pathlib import Path

DEFAULT_DB = Path("planogram.db")
COLUMNS = [
    "code",
    "upc",
    "brand",
    "description",
    "case_pack",
    "category",
    "format",
    "width_mm",
    "height_mm",
    "depth_mm",
    "weight_g",
]


def export(db: Path, out: Path) -> int:
    conn = sqlite3.connect(db)
    try:
        rows = conn.execute(
            f"""
            SELECT {", ".join(COLUMNS)}
            FROM product
            WHERE trim(coalesce(category, '')) = ''
               OR width_mm IS NULL
               OR height_mm IS NULL
            ORDER BY (upc = ''), brand, description
            """
        ).fetchall()
    finally:
        conn.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=Path("data/residual.csv"))
    args = parser.parse_args()
    print(f"wrote {export(args.db, args.out)} rows to {args.out}")


if __name__ == "__main__":
    main()
