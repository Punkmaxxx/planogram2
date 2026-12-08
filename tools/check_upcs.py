"""Barcode audit. Works on a DB (default) or any CSV with a `upc` column.

    python tools/check_upcs.py --db planogram.db
    python tools/check_upcs.py --csv data/legacy/catalogue_v1.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from sqlmodel import Session, select

from planogram.main import create_engine_for
from planogram.models import Product
from planogram.upc import gtin_is_valid


def audit(values: list[str], label: str) -> int:
    blanks = [v for v in values if not v]
    seen: dict[str, int] = {}
    for value in values:
        if value:
            seen[value] = seen.get(value, 0) + 1
    duplicates = {k: n for k, n in seen.items() if n > 1}
    invalid = [v for v in seen if not gtin_is_valid(v)]
    print(f"-- {label}")
    print(f"   blank barcodes:     {len(blanks)}")
    print(f"   duplicate barcodes: {len(duplicates)}")
    for barcode in sorted(duplicates)[:10]:
        print(f"     {barcode} x{duplicates[barcode]}")
    print(f"   checksum failures:  {len(invalid)}")
    for barcode in sorted(invalid)[:10]:
        print(f"     {barcode}")
    return 1 if duplicates or invalid else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path)
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args(argv)
    if args.csv:
        with args.csv.open(newline="", encoding="utf-8") as handle:
            values = [row.get("upc", "") for row in csv.DictReader(handle)]
        return audit(values, str(args.csv))
    if args.db:
        engine = create_engine_for(args.db)  # creates schema on a fresh DB
        with Session(engine) as session:
            values = list(session.exec(select(Product.upc)).all())
        return audit(values, str(args.db))
    parser.error("choose --db or --csv")
    return 2


if __name__ == "__main__":
    sys.exit(main())
