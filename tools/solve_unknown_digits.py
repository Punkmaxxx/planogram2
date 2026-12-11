#!/usr/bin/env python3
"""Resolve one unknown digit in a queued barcode from its GS1 check digit.

A GTIN check digit is a weighted sum modulo 10. The weights are 1 and 3, both
invertible mod 10, so when exactly one digit is unknown the checksum pins it to
exactly one value. This tool reads queued rows (`?` in `vendor_code`),
substitutes 0-9, and keeps rows with exactly one valid result.

Leading-zero normalisation: the vendor prints some UPC-A codes as a
13-character cell with the leading zero replaced by `?`. When the single valid
substitution starts with `0` and the remaining 12 digits are themselves valid,
the 12-digit form is proposed, matching the existing 12-digit rows. The
13-digit form is retained in the proposal for the audit trail.

Phase 1 (--plan) writes proposals and touches nothing. Phase 2
(--apply --from <csv> --xlsx <file>) writes confirmed codes back into the
vendor workbook by source_row, because import_vendor regenerates the staging
CSVs from that workbook and would clobber a staging-only fix.
"""

from __future__ import annotations

import argparse
import csv
import re
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from planogram.upc import gtin_is_valid

DEFAULT_QUEUE = Path("data/vendor_staging/rainfor-queue.csv")
DEFAULT_DB = Path("planogram.db")
DEFAULT_OUT = Path("data/enrich_qa")
DIGITS = "0123456789"
ACTION_RESOLVE = "RESOLVE"
ACTION_REVIEW = "REVIEW"

PROPOSAL_FIELDS = (
    "action",
    "vendor",
    "source_row",
    "raw_code",
    "resolved",
    "resolved_ean13",
    "valid_digits",
    "confidence",
    "note",
)


@dataclass(slots=True)
class Resolution:
    valid_digits: list[str]
    resolved: str | None
    resolved_ean13: str | None


def resolve_code(code: str) -> Resolution:
    """Return the checksum solution for a single-`?` code, normalised to 12 digits."""
    code = code.strip()
    if code.count("?") != 1:
        return Resolution([], None, None)
    index = code.index("?")
    good = [
        digit for digit in DIGITS if gtin_is_valid(code[:index] + digit + code[index + 1 :])
    ]
    if len(good) != 1:
        return Resolution(good, None, None)
    candidate = code[:index] + good[0] + code[index + 1 :]
    if len(candidate) == 13 and candidate[0] == "0" and gtin_is_valid(candidate[1:]):
        return Resolution(good, candidate[1:], candidate)
    return Resolution(good, candidate, candidate)


def read_existing_upcs(db: Path) -> set[str]:
    if not db.exists():
        return set()
    with sqlite3.connect(db) as conn:
        return {row[0].strip() for row in conn.execute("select upc from product") if row[0]}


def build_proposals(queue: Path, existing: set[str]) -> list[dict[str, str]]:
    with queue.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    proposals: list[dict[str, str]] = []
    for row in rows:
        raw = (row.get("vendor_code") or "").strip()
        if "?" not in raw:
            continue
        resolution = resolve_code(raw)
        if resolution.resolved is None:
            action = ACTION_REVIEW
            confidence = "none" if not resolution.valid_digits else "multiple"
            note = f"{len(resolution.valid_digits)} valid digits"
        elif resolution.resolved in existing:
            action = ACTION_REVIEW
            confidence = "unique"
            note = "resolved code already in database"
        else:
            action = ACTION_RESOLVE
            confidence = "unique"
            note = "unique checksum solution"
        proposals.append(
            {
                "action": action,
                "vendor": row.get("vendor", ""),
                "source_row": row.get("source_row", ""),
                "raw_code": raw,
                "resolved": resolution.resolved or "",
                "resolved_ean13": resolution.resolved_ean13 or "",
                "valid_digits": "".join(resolution.valid_digits),
                "confidence": confidence,
                "note": note,
            }
        )
    return proposals


def write_proposals(proposals: list[dict[str, str]], out_dir: Path, stamp: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"digit-proposals-{stamp}.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PROPOSAL_FIELDS)
        writer.writeheader()
        writer.writerows(proposals)
    return path


def unwrap_column_a(sheet: Worksheet) -> int:
    """Turn every ="..." formula in column A into plain text.

    openpyxl drops cached formula results on save, so a workbook whose codes are
    stored as formulas stops reading back under data_only=True and ingestion
    fails to find the barcode column.
    """
    unwrapped = 0
    for (cell,) in sheet.iter_rows(min_col=1, max_col=1):
        if isinstance(cell.value, str):
            match = re.fullmatch(r'="(.*)"', cell.value)
            if match:
                cell.value = match.group(1)
                unwrapped += 1
    return unwrapped


def apply_proposals(source: Path, xlsx: Path) -> int:
    with source.open(newline="", encoding="utf-8") as handle:
        rows = [row for row in csv.DictReader(handle) if row["action"] == ACTION_RESOLVE]
    if not rows:
        print("no RESOLVE rows; nothing written")
        return 0

    workbook = load_workbook(xlsx)
    sheet = workbook.active
    for row in rows:
        source_row = int(row["source_row"])
        current = sheet.cell(row=source_row, column=1).value
        if row["raw_code"] not in str(current):
            raise SystemExit(
                f"row {source_row}: expected {row['raw_code']!r} in cell A, found {current!r}"
            )
        sheet.cell(row=source_row, column=1, value=row["resolved"])
    unwrapped = unwrap_column_a(sheet)
    workbook.save(xlsx)

    print(f"patched {len(rows)} cells in {xlsx}")
    for row in rows:
        print(f"  row {row['source_row']}: {row['raw_code']} -> {row['resolved']}")
    print(f"note: unwrapped {unwrapped} =\"...\" formulas in column A")
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--from", dest="source", type=Path)
    parser.add_argument("--xlsx", type=Path)
    args = parser.parse_args(argv)

    if args.apply:
        if args.source is None or args.xlsx is None:
            parser.error("--apply requires --from and --xlsx")
        apply_proposals(args.source, args.xlsx)
        return 0

    if not args.queue.exists():
        raise SystemExit(f"{args.queue}: not found")
    proposals = build_proposals(args.queue, read_existing_upcs(args.db))
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    path = write_proposals(proposals, args.out, stamp)
    print(f"proposals: {path}")
    print(f"rows: {len(proposals)}")
    for proposal in proposals:
        print(
            f"  {proposal['action']:<8} row {proposal['source_row']}: "
            f"{proposal['raw_code']} -> {proposal['resolved'] or '-'} ({proposal['note']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
