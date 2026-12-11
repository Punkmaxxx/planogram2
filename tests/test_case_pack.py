"""Pin case-pack flagging against the real staging data."""

from __future__ import annotations

import csv
import re
from pathlib import Path

STAGING = Path(__file__).resolve().parents[1] / "data" / "vendor_staging"
CASE = re.compile(r"\d+\s*x\s*[\d.]+", re.IGNORECASE)


def load(name: str) -> list[dict[str, str]]:
    with (STAGING / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_rainforest_case_count_is_pinned() -> None:
    flagged = [r for r in load("rainfor.csv") if "CASE_PACK" in r["issues"]]
    assert len(flagged) == 67


def test_every_case_flag_has_a_quantity_pattern() -> None:
    for row in load("rainfor.csv"):
        if "CASE_PACK" in row["issues"]:
            assert CASE.search(row["description"]), row["description"]


def test_other_vendors_have_no_case_flags() -> None:
    for name in ("kehe.csv", "lipari.csv"):
        assert not [r for r in load(name) if "CASE_PACK" in r["issues"]]


def test_truncated_case_rows_are_co_flagged() -> None:
    flagged = [r for r in load("rainfor.csv") if "CASE_PACK" in r["issues"]]
    for row in flagged:
        if not row["description"].rstrip().endswith(")"):
            assert "TRUNCATED_DESCRIPTION" in row["issues"], row["description"]
