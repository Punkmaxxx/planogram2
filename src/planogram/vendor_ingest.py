"""Vendor-list ingestion for Planogram 2.0.

Rows enter the catalogue only from real vendor files; nothing is inherited
from the legacy catalogue by default. This module parses vendor files into
staged rows and validates every barcode against docs/INGESTION.md:

* Only GTIN-8/12/13/14 codes with a valid GS1 check digit are stored.
  EAN-13 stays intact; EAN-8 is never zero-padded.
* An 11-digit cell is treated as a possible spreadsheet leading-zero loss
  and restored to 12 digits only if the restored form passes the check
  digit (reported as ZERO_RESTORED).
* Unknown-digit markers ("?739446010112") and sub-GTIN item numbers (bulk
  and PLU codes such as "424") never produce a stored barcode: the field
  stays blank, the raw value is preserved in vendor_code, and the row is
  queued for human resolution.
* Barcodes are unique in-file; catalogue overlaps merge as listings.
* velocity and margin are never written here.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from planogram.upc import GTIN_LENGTHS, gtin_is_valid, zero_restore

__all__ = [
    "IngestError",
    "IngestReport",
    "Issue",
    "Severity",
    "VendorRow",
    "assign_codes",
    "ingest_file",
    "resolve_barcode",
]

_UNKNOWN_DIGIT = "?"
_MAX_UNTRUNCATED_LEN = 35  # rainforest descriptions are clipped at 35 chars

_CASE_PACK_RE = re.compile(
    r"\(\s*(\d{1,3})\s*[x×]\s*\d+\b"
    r"|\b(\d{1,3})\s*[x×]\s*\d{1,3}\s*(?:oz|ml|g)\b",
    re.IGNORECASE,
)

_UPC_HEADERS = frozenset({"upc", "item code", "itemcode", "barcode"})
_DESCRIPTION_HEADERS = frozenset({"description", "desc", "name", "item description"})
_BRAND_HEADERS = frozenset({"brand", "brand name"})
_LOCATION_HEADERS = frozenset({"location", "aisle", "section"})
_VENDOR_HEADERS = frozenset({"vendor"})


class IngestError(RuntimeError):
    """Raised when a vendor file cannot be parsed at all."""


class Severity(StrEnum):
    INFO = "info"
    WARN = "warn"
    ERROR = "error"


@dataclass(frozen=True)
class Issue:
    code: str
    severity: Severity
    detail: str


@dataclass
class VendorRow:
    vendor: str
    source_row: int
    raw_code: str
    upc: str
    vendor_code: str
    description: str
    brand_hint: str
    location: str
    case_pack: int | None = None
    issues: list[Issue] = field(default_factory=list)

    @property
    def has_error(self) -> bool:
        return any(issue.severity is Severity.ERROR for issue in self.issues)

    @property
    def needs_barcode(self) -> bool:
        return self.upc == ""

    def issue_codes(self) -> list[str]:
        return [issue.code for issue in self.issues]


@dataclass
class IngestReport:
    vendor: str
    file: str
    rows: list[VendorRow]

    @property
    def stageable(self) -> list[VendorRow]:
        return [row for row in self.rows if not row.has_error]

    @property
    def queued(self) -> list[VendorRow]:
        return [row for row in self.rows if row.has_error]

    def count_by_issue(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in self.rows:
            for code in row.issue_codes():
                counts[code] = counts.get(code, 0) + 1
        return counts


def resolve_barcode(raw: str) -> tuple[str, str, list[Issue]]:
    """Resolve one raw spreadsheet cell to (upc, vendor_code, issues).

    The UPC is stored only when it is a fully valid GTIN. Otherwise the raw
    value is preserved as vendor_code and the UPC stays blank.
    """
    issues: list[Issue] = []
    token = raw.strip()
    if token == "":
        issues.append(Issue("MISSING_GTIN", Severity.WARN, "no barcode in source"))
        return "", "", issues

    uncertain = _UNKNOWN_DIGIT in token
    digits = "".join(character for character in token if character.isdigit())
    if digits != token and not uncertain:
        issues.append(
            Issue("NON_DIGIT_CHARS", Severity.WARN, f"stripped from {token!r}")
        )

    if uncertain:
        issues.append(
            Issue(
                "GTIN_UNCERTAIN_DIGIT",
                Severity.ERROR,
                f"unknown digit marker in {token!r}; barcode left blank",
            )
        )
        return "", token, issues

    if len(digits) == 11:
        restored = zero_restore(digits)
        if restored is not None:
            issues.append(
                Issue("ZERO_RESTORED", Severity.WARN, f"{token!r} -> {restored!r}")
            )
            return restored, "", issues
        issues.append(
            Issue(
                "GTIN_LENGTH",
                Severity.ERROR,
                f"11 digits and zero-restore fails check digit: {token!r}",
            )
        )
        return "", token, issues

    if len(digits) not in GTIN_LENGTHS:
        issues.append(
            Issue(
                "GTIN_LENGTH",
                Severity.ERROR,
                f"{len(digits)} digits is not a GTIN length: {token!r}",
            )
        )
        return "", token, issues

    if not gtin_is_valid(digits):
        issues.append(
            Issue("GTIN_CHECKSUM", Severity.ERROR, f"check digit failed: {token!r}")
        )
        return "", token, issues

    return digits, "", issues


def _read_grid(path: Path) -> list[list[str]]:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet = workbook.active
            return [
                ["" if cell is None else str(cell).strip() for cell in row]
                for row in sheet.iter_rows(values_only=True)
            ]
        finally:
            workbook.close()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return [[cell.strip() for cell in row] for row in csv.reader(handle)]
    raise IngestError(f"{path.name}: unsupported vendor file type {suffix!r}")


def _pick(columns: dict[str, int], aliases: frozenset[str], path: Path, what: str) -> int:
    for alias in aliases:
        if alias in columns:
            return columns[alias]
    raise IngestError(f"{path.name}: no {what} column found in header")


def ingest_file(
    path: Path,
    vendor: str,
    existing_upcs: Iterable[str] = (),
) -> IngestReport:
    """Parse and validate a vendor file. Pure: touches nothing but the file."""
    grid = _read_grid(path)
    if not grid:
        raise IngestError(f"{path.name}: file is empty")
    header = grid[0]
    columns = {cell.strip().lower(): index for index, cell in enumerate(header)}
    upc_index = _pick(columns, _UPC_HEADERS, path, "barcode")
    description_index = _pick(columns, _DESCRIPTION_HEADERS, path, "description")
    brand_index = columns.get("brand")
    location_index = next(
        (columns[alias] for alias in _LOCATION_HEADERS if alias in columns),
        None,
    )

    file_vendors = {
        grid[row][columns[alias]].strip().upper()
        for row in range(1, len(grid))
        for alias in _VENDOR_HEADERS
        if alias in columns and grid[row][columns[alias]].strip()
    }
    if file_vendors and vendor.strip().upper() not in file_vendors:
        raise IngestError(
            f"{path.name}: vendor column holds {sorted(file_vendors)}, "
            f"which does not include --vendor {vendor!r}"
        )

    existing = {upc for upc in existing_upcs if upc}
    rows: list[VendorRow] = []
    seen: dict[str, int] = {}

    for row_number, cells in enumerate(grid[1:], start=2):
        raw_code = cells[upc_index] if upc_index < len(cells) else ""
        description = (
            cells[description_index] if description_index < len(cells) else ""
        )
        brand = (
            cells[brand_index]
            if brand_index is not None and brand_index < len(cells)
            else ""
        )
        location = (
            cells[location_index]
            if location_index is not None and location_index < len(cells)
            else ""
        )

        upc, vendor_code, barcode_issues = resolve_barcode(raw_code)
        row = VendorRow(
            vendor=vendor,
            source_row=row_number,
            raw_code=raw_code,
            upc=upc,
            vendor_code=vendor_code,
            description=description,
            brand_hint=brand,
            location=location,
            issues=barcode_issues,
        )

        if description == "":
            row.issues.append(
                Issue("MISSING_DESCRIPTION", Severity.ERROR, "no description in source")
            )
        if brand == "":
            row.issues.append(
                Issue("BLANK_BRAND", Severity.WARN, "no brand in source; needs lookup")
            )
        case = _CASE_PACK_RE.search(description)
        if case:
            row.case_pack = int(case.group(1) or case.group(2))
            row.issues.append(
                Issue(
                    "CASE_PACK",
                    Severity.WARN,
                    "description reads as a wholesale case, review before shelving",
                )
            )
        if len(description) == _MAX_UNTRUNCATED_LEN:
            row.issues.append(
                Issue(
                    "TRUNCATED_DESCRIPTION",
                    Severity.WARN,
                    "description is exactly 35 chars: likely source-column clipping",
                )
            )

        if row.upc:
            first = seen.get(row.upc)
            if first is not None:
                row.issues.append(
                    Issue(
                        "DUPLICATE_IN_FILE",
                        Severity.ERROR,
                        f"same UPC already staged from row {first}",
                    )
                )
            else:
                seen[row.upc] = row_number
            if row.upc in existing:
                row.issues.append(
                    Issue(
                        "VENDOR_OVERLAP",
                        Severity.WARN,
                        "UPC already in the catalogue; merges as a vendor listing",
                    )
                )
        rows.append(row)

    return IngestReport(vendor=vendor, file=path.name, rows=rows)


def assign_codes(
    rows: list[VendorRow],
    prefix: str,
    taken: Iterable[str],
) -> dict[int, str]:
    """Assign stable PREFIX### codes, keyed by source_row.

    Codes are assigned once at commit time and never regenerated: sprite
    filenames depend on them. If a prefix runs out of 4-digit space the
    failure is loud, never silent.
    """
    if not re.fullmatch(r"[A-Z]{2,4}", prefix):
        raise IngestError(f"bad code prefix {prefix!r}")
    taken_set = set(taken)
    used = [
        int(code[len(prefix) :])
        for code in taken_set
        if code.startswith(prefix) and code[len(prefix) :].isdigit()
    ]
    number = max(used) + 1 if used else 1
    codes: dict[int, str] = {}
    for row in rows:
        if number > 9999:
            raise IngestError(
                f"prefix {prefix} exhausted at 9999: widen to four digits "
                "as a deliberate, documented change"
            )
        codes[row.source_row] = f"{prefix}{number:04d}"
        number += 1
    return codes
