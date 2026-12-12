"""Export the catalogue to data/catalogue.csv — the committed backup.

Refuses to export anything that would not reseed. A committed
data/catalogue.csv must be able to restore an identical product table with
`python -m planogram.seed`; if a row could not come back cleanly, the export
fails loudly instead of writing a half-true backup.

    python tools/export_catalogue.py
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from sqlmodel import Session, select

from planogram.config import get_settings
from planogram.main import create_engine_for
from planogram.models import Product
from planogram.reseed import reseed_problems

EXPORT_COLUMNS = (
    "code", "upc", "brand", "description", "category", "format", "source_url",
    "width_mm", "height_mm", "depth_mm", "weight_g", "case_pack", "dim_source",
    "velocity", "margin",
    "verified", "measured_at", "vendor", "vendor_code", "needs_barcode",
)


def export(db_path: Path, out_path: Path) -> int:
    engine = create_engine_for(db_path)  # creates schema on a fresh DB
    with Session(engine) as session:
        products = list(session.exec(select(Product)).all())

    if not products:
        print("export refused: no products", file=sys.stderr)
        return 1

    problems = reseed_problems(products)
    if problems:
        print("export refused: this data would not reseed", file=sys.stderr)
        for reason in problems:
            print(f"  {reason}", file=sys.stderr)
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(EXPORT_COLUMNS)
        for product in products:
            writer.writerow(
                [
                    product.code,
                    product.upc,
                    product.brand,
                    product.description,
                    product.category,
                    product.format,
                    product.source_url,
                    "" if product.width_mm is None else product.width_mm,
                    "" if product.height_mm is None else product.height_mm,
                    "" if product.depth_mm is None else product.depth_mm,
                    "" if product.weight_g is None else product.weight_g,
                    "" if product.case_pack is None else product.case_pack,
                    "" if product.dim_source is None else product.dim_source,
                    "" if product.velocity is None else product.velocity,
                    "" if product.margin is None else product.margin,
                    int(product.verified),
                    product.measured_at.isoformat() if product.measured_at else "",
                    product.vendor or "",
                    product.vendor_code or "",
                    int(product.needs_barcode),
                ]
            )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("planogram.db"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    out = args.out or (get_settings().data_dir / "catalogue.csv")
    return export(args.db, out)


if __name__ == "__main__":
    sys.exit(main())
