"""Case-pack flagging against real staging data, plus ingest extraction."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from planogram.vendor_ingest import ingest_file

STAGING = Path(__file__).resolve().parents[1] / "data" / "vendor_staging"
CASE = re.compile(r"\d+\s*x\s*[\d.]+", re.IGNORECASE)


def load(name: str) -> list[dict[str, str]]:
    with (STAGING / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _ingest(tmp_path: Path, description: str):
    path = tmp_path / "list.csv"
    path.write_text(
        f'UPC,Description,Brand\n012345678905,"{description}",Acme\n',
        encoding="utf-8",
    )
    return ingest_file(path, "KEHE", set()).rows[0]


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


def test_cut_case_rows_are_co_flagged() -> None:
    for row in load("rainfor.csv"):
        if "CASE_PACK" not in row["issues"]:
            continue
        description = row["description"]
        if description.rstrip().endswith(")"):
            continue
        if len(description) == 35:
            assert "TRUNCATED_DESCRIPTION" in row["issues"], description


def test_case_rows_short_of_the_cut_are_known() -> None:
    short = sorted(
        r["upc"]
        for r in load("rainfor.csv")
        if "CASE_PACK" in r["issues"]
        and len(r["description"]) < 35
        and not r["description"].rstrip().endswith(")")
    )
    assert short == ["374322000391", "850005208976"]


def test_bracketed_case_pack_is_parsed(tmp_path: Path) -> None:
    assert _ingest(tmp_path, "Eggnog, Plastic (12 x 12oz)").case_pack == 12


def test_bare_case_pack_is_parsed(tmp_path: Path) -> None:
    assert _ingest(tmp_path, "Pangoa, Peru 6 x 12oz").case_pack == 6


def test_single_item_has_no_case_pack(tmp_path: Path) -> None:
    assert _ingest(tmp_path, "Plain Sourdough Bread").case_pack is None


def test_case_pack_still_raises_the_issue(tmp_path: Path) -> None:
    assert "CASE_PACK" in _ingest(tmp_path, "Eggnog (12 x 12oz)").issue_codes()
