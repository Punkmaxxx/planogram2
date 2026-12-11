"""Tests for the unknown-digit barcode solver."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import solve_unknown_digits as solver  # noqa: E402

BASE = "036000291452"
LEADING = "?036000291452"


def test_leading_qmark_resolves_and_normalises() -> None:
    resolution = solver.resolve_code(LEADING)
    assert resolution.valid_digits == ["0"]
    assert resolution.resolved == BASE
    assert resolution.resolved_ean13 == "0" + BASE


def test_interior_qmark_resolves() -> None:
    resolution = solver.resolve_code("036?00291452")
    assert resolution.resolved == BASE
    assert resolution.resolved_ean13 == BASE


def test_two_qmarks_unsolved() -> None:
    resolution = solver.resolve_code("0?6?00291452")
    assert resolution.valid_digits == []
    assert resolution.resolved is None


def test_non_gtin_length_unsolved() -> None:
    assert solver.resolve_code("?6000291452").resolved is None


def test_collision_becomes_review(tmp_path: Path) -> None:
    queue = tmp_path / "queue.csv"
    with queue.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["vendor", "source_row", "vendor_code"])
        writer.writeheader()
        writer.writerow({"vendor": "RAINFOR", "source_row": "416", "vendor_code": LEADING})
    proposals = solver.build_proposals(queue, {BASE})
    assert len(proposals) == 1
    assert proposals[0]["action"] == solver.ACTION_REVIEW
    assert "already in database" in proposals[0]["note"]


def proposal_row(source_row: str) -> dict[str, str]:
    return {
        "action": solver.ACTION_RESOLVE,
        "vendor": "RAINFOR",
        "source_row": source_row,
        "raw_code": LEADING,
        "resolved": BASE,
        "resolved_ean13": "0" + BASE,
        "valid_digits": "0",
        "confidence": "unique",
        "note": "",
    }


def write_proposal(path: Path, source_row: str) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=solver.PROPOSAL_FIELDS)
        writer.writeheader()
        writer.writerow(proposal_row(source_row))


def test_apply_writes_workbook_cell(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.cell(row=1, column=1, value="UPC")
    sheet.cell(row=2, column=1, value=LEADING)
    xlsx = tmp_path / "vendor.xlsx"
    workbook.save(xlsx)

    source = tmp_path / "proposals.csv"
    write_proposal(source, "2")

    assert solver.apply_proposals(source, xlsx) == 1
    assert load_workbook(xlsx).active.cell(row=2, column=1).value == BASE


def test_apply_rejects_row_drift(tmp_path: Path) -> None:
    workbook = Workbook()
    workbook.active.cell(row=2, column=1, value="999999999999")
    xlsx = tmp_path / "vendor.xlsx"
    workbook.save(xlsx)

    source = tmp_path / "proposals.csv"
    write_proposal(source, "2")

    try:
        solver.apply_proposals(source, xlsx)
    except SystemExit as exc:
        assert "expected" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_apply_unwraps_formula_cells(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.cell(row=1, column=1, value='="UPC"')
    sheet.cell(row=2, column=1, value='="?036000291452"')
    xlsx = tmp_path / "vendor.xlsx"
    workbook.save(xlsx)

    source = tmp_path / "proposals.csv"
    write_proposal(source, "2")
    solver.apply_proposals(source, xlsx)

    reopened = load_workbook(xlsx)
    assert reopened.active.cell(row=1, column=1).value == "UPC"
    assert reopened.active.cell(row=2, column=1).value == BASE
    check = load_workbook(xlsx, data_only=True)
    assert check.active.cell(row=2, column=1).value == BASE


def test_apply_unwraps_formula_cells(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.cell(row=1, column=1, value='="UPC"')
    sheet.cell(row=2, column=1, value='="?036000291452"')
    xlsx = tmp_path / "vendor.xlsx"
    workbook.save(xlsx)

    source = tmp_path / "proposals.csv"
    write_proposal(source, "2")
    solver.apply_proposals(source, xlsx)

    reopened = load_workbook(xlsx)
    assert reopened.active.cell(row=1, column=1).value == "UPC"
    assert reopened.active.cell(row=2, column=1).value == BASE
    check = load_workbook(xlsx, data_only=True)
    assert check.active.cell(row=2, column=1).value == BASE
