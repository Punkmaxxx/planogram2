"""Tests for the manual residual applier."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from apply_manual import read_sheet  # noqa: E402

HEADER = [
    "code", "upc", "brand", "description", "case_pack",
    "category", "format", "width_mm", "height_mm", "depth_mm", "weight_g", "dim_source",
]


def write(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_dims_are_stamped_manual(tmp_path: Path) -> None:
    sheet = write(tmp_path / "r.csv", [{"code": "A1", "width_mm": "90", "height_mm": "210"}])
    assert read_sheet(sheet) == [
        {"code": "A1", "width_mm": "90", "height_mm": "210", "dim_source": "manual"}
    ]


def test_category_alone_is_not_stamped(tmp_path: Path) -> None:
    sheet = write(tmp_path / "r.csv", [{"code": "A2", "category": "Tea"}])
    assert read_sheet(sheet) == [{"code": "A2", "category": "Tea"}]


def test_blank_cells_are_skipped(tmp_path: Path) -> None:
    sheet = write(tmp_path / "r.csv", [{"code": "A3", "category": "Tea", "width_mm": "90"}])
    assert read_sheet(sheet) == [
        {"code": "A3", "category": "Tea", "width_mm": "90", "dim_source": "manual"}
    ]


def test_explicit_source_wins(tmp_path: Path) -> None:
    sheet = write(tmp_path / "r.csv", [{"code": "A4", "width_mm": "90", "dim_source": "measured"}])
    assert read_sheet(sheet) == [{"code": "A4", "width_mm": "90", "dim_source": "measured"}]
