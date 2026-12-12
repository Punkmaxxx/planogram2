"""Load data/catalogue.csv into a fresh database. 2.0 ships an empty one.

python -m planogram.seed

Refuses to run against a non-empty database — the CSV is a backup-restorer,
not an importer. Real ingestion goes through tools/import_vendor.py.
"""

from __future__ import annotations

import csv
import sys
from datetime import datetime

from sqlmodel import Session, select

from planogram.config import get_settings
from planogram.main import create_engine_for
from planogram.models import Product


def _row_to_product(row: dict[str, str]) -> Product:
    def _str(key: str) -> str:
        return row.get(key, "")

    def _opt_str(key: str) -> str | None:
        raw = row.get(key, "")
        return raw or None

    def _int(key: str) -> int | None:
        raw = row.get(key, "")
        return int(raw) if raw else None

    def _float(key: str) -> float | None:
        raw = row.get(key, "")
        return float(raw) if raw else None

    def _datetime(key: str) -> datetime | None:
        raw = row.get(key, "")
        return datetime.fromisoformat(raw) if raw else None

    return Product(
        code=_str("code"),
        upc=_str("upc"),
        brand=_str("brand"),
        description=_str("description"),
        category=_str("category"),
        format=_str("format"),
        source_url=_str("source_url"),
        width_mm=_int("width_mm"),
        height_mm=_int("height_mm"),
        depth_mm=_int("depth_mm"),
        weight_g=_int("weight_g"),
        case_pack=_int("case_pack"),
        dim_source=_opt_str("dim_source"),
        margin=_float("margin"),
        verified=row.get("verified", "") in {"1", "true"},
        measured_at=_datetime("measured_at"),
        vendor=_opt_str("vendor"),
        vendor_code=_opt_str("vendor_code"),
        needs_barcode=row.get("needs_barcode", "") in {"1", "true"},
    )


def main() -> int:
    settings = get_settings()
    engine = create_engine_for(settings.db_path)
    catalogue = settings.data_dir / "catalogue.csv"

    with Session(engine) as session:
        products = session.exec(select(Product)).all()
        if products:
            print("refusing to seed: database is not empty", file=sys.stderr)
            return 1
        if not catalogue.exists():
            print(f"no catalogue at {catalogue}; created empty database", file=sys.stderr)
            return 0
        with catalogue.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                session.add(_row_to_product(row))
        session.commit()
    print(f"seeded from {catalogue}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
