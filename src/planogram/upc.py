"""GS1 GTIN validation. The only barcode authority in Planogram 2.0.

Integrity rules implemented here:

* A barcode is stored only when it is a valid GTIN-8/12/13/14.
* EAN-13 codes are kept intact — never truncated (the old OFF-import bug).
* EAN-8 is never zero-padded into a longer code.
* A lost leading zero is restored ONLY for 11-digit strings whose
  zero-padded form passes the check digit, and the caller reports it.
* Sub-GTIN item numbers (bulk/PLU codes) are never barcodes.
"""

from __future__ import annotations

GTIN_LENGTHS = frozenset({8, 12, 13, 14})


def gtin_check_digit(body: str) -> int:
    """GS1 check digit for a GTIN body (all digits except the final one)."""
    total = 0
    for position, character in enumerate(reversed(body)):
        weight = 3 if position % 2 == 0 else 1
        total += int(character) * weight
    return (10 - total % 10) % 10


def gtin_is_valid(digits: str) -> bool:
    """True when *digits* is a length-valid GTIN with a correct check digit."""
    if len(digits) not in GTIN_LENGTHS:
        return False
    return gtin_check_digit(digits[:-1]) == int(digits[-1])


def zero_restore(digits: str) -> str | None:
    """One controlled leading-zero restore for an 11-digit spreadsheet cell.

    Returns the restored 12-digit form when it passes the check digit,
    otherwise None. Never lengthens anything else.
    """
    if len(digits) != 11:
        return None
    restored = "0" + digits
    return restored if gtin_is_valid(restored) else None
