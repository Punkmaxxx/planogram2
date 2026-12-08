"""One-time backfill: create a VendorListing for every committed product
imported before the listings table existed (the first 1,902 rows).

Idempotent: existing listings are skipped, so it is safe to re-run.

    python tools/backfill_vendor_listings.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlmodel import Session, select

from planogram.main import create_engine_for
from planogram.models import Product, VendorListing


def main() -> int:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("planogram.db")
    engine = create_engine_for(db_path)  # also creates the vendorlisting table
    created = 0
    with Session(engine) as session:
        for product in session.exec(select(Product)).all():
            if not product.vendor:
                continue
            listing = session.exec(
                select(VendorListing).where(
                    VendorListing.product_id == product.id,
                    VendorListing.vendor == product.vendor,
                )
            ).first()
            if listing is not None:
                continue
            session.add(
                VendorListing(
                    product_id=product.id or 0,
                    vendor=product.vendor,
                    vendor_code=product.vendor_code,
                    location=None,
                    vendor_description=product.description,
                    vendor_brand=product.brand or None,
                )
            )
            created += 1
        session.commit()
    print(f"created {created} vendor listings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
