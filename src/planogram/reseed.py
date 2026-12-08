"""The reseed guard: would this data restore into an identical table?

Shared by tools/export_catalogue.py and the tests. Pure functions over
Product lists — no database access, fully testable.
"""

from __future__ import annotations

from planogram.models import Product
from planogram.upc import gtin_is_valid


def reseed_problems(products: list[Product]) -> list[str]:
    """Every reason this data would not restore an identical table."""
    problems: list[str] = []
    seen_upc: dict[str, str] = {}
    for product in products:
        if not product.code:
            problems.append(f"row {product.id}: blank code")
        if not product.description:
            problems.append(f"{product.code or product.id}: blank description")
        if product.upc:
            if product.upc in seen_upc:
                problems.append(
                    f"duplicate barcode {product.upc}: "
                    f"{seen_upc[product.upc]} and {product.code}"
                )
            else:
                seen_upc[product.upc] = product.code
            if not gtin_is_valid(product.upc):
                problems.append(f"{product.code}: checksum failure {product.upc!r}")
    return problems
