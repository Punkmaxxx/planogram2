"""Tests for the legacy enrichment planner and committer."""

from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import enrich_legacy as en  # noqa: E402

PRODUCT_SQL = (
    "CREATE TABLE product (code TEXT PRIMARY KEY, upc TEXT, brand TEXT,"
    " description TEXT, category TEXT, format TEXT, verified INTEGER DEFAULT 0,"
    " measured_at TEXT)"
)


def make_db(path: Path, rows: list[tuple[str, str, str, str, str, str]]) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute(PRODUCT_SQL)
    conn.executemany(
        "INSERT INTO product (code, upc, brand, description, category, format)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return conn


def write_plan(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=en.PLAN_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def plan_row(**overrides: str) -> dict[str, str]:
    row = dict.fromkeys(en.PLAN_FIELDS, "")
    row["action"] = en.ACTION_FILL
    row.update(overrides)
    return row


def test_gtin_key_pads_and_strips() -> None:
    assert en.gtin_key("0-81989-80107-45") == "819898010745".zfill(14)
    assert en.gtin_key("000819898010745") == "819898010745".zfill(14)


def test_gtin_key_blank() -> None:
    assert en.gtin_key("") == ""
    assert en.gtin_key("abc") == ""


def test_normalise_collapses() -> None:
    assert en.normalise("  Chocolate   CHUNK cookies! ") == "chocolate chunk cookies"


def test_build_candidates_prefers_upc() -> None:
    products = [
        en.Product("A1", "819898010745", "Back to Nature", "CHOCOLATE CHUNK COOKIES", "", "")
    ]
    legacy = [
        {
            "code": "B1",
            "upc": "819898010745",
            "brand": "Back to Nature",
            "description": "Chocolate chunk cookies",
            "category": "Crackers",
            "format": "boxCookie",
        }
    ]
    candidates = en.build_candidates(products, legacy, {"boxCookie"})
    assert len(candidates) == 1
    assert candidates[0].match_key == "upc"
    assert candidates[0].action == en.ACTION_FILL


def test_build_candidates_marks_ambiguous_review() -> None:
    products = [en.Product("A1", "111", "Cadia", "Granola Honey Oat", "", "")]
    legacy = [
        {
            "code": "B1",
            "upc": "",
            "brand": "Bob's",
            "description": "Granola Honey Oat",
            "category": "Baking",
            "format": "bagChip8",
        },
        {
            "code": "B2",
            "upc": "",
            "brand": "Field Day",
            "description": "Granola Honey Oat",
            "category": "Canned Goods",
            "format": "bagChip8",
        },
    ]
    candidates = en.build_candidates(products, legacy, {"bagChip8"})
    assert len(candidates) == 2
    assert {candidate.action for candidate in candidates} == {en.ACTION_REVIEW}


def test_commit_fills_only_blank_fields(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    db = tmp_path / "planogram.db"
    conn = make_db(db, [("A1", "819898010745", "Keep Me", "CHOCOLATE CHIP", "", "")])
    plan = write_plan(
        tmp_path / "plan.csv",
        [
            plan_row(
                product_code="A1",
                fill_category="Cookies",
                fill_format="boxCookie",
                fill_brand="Replaced",
            )
        ],
    )
    updated = en.commit(conn, plan, db, {"boxCookie"})
    row = conn.execute("SELECT brand, category, format FROM product WHERE code = 'A1'").fetchone()
    conn.close()
    assert updated == 1
    assert row == ("Keep Me", "Cookies", "boxCookie")


def test_commit_skips_format_outside_presets(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    db = tmp_path / "planogram.db"
    conn = make_db(db, [("A1", "", "B", "D", "", "")])
    plan = write_plan(
        tmp_path / "plan.csv",
        [plan_row(product_code="A1", fill_category="Soups", fill_format="notAFormat")],
    )
    updated = en.commit(conn, plan, db, {"cartonSoup"})
    row = conn.execute("SELECT category, format FROM product WHERE code = 'A1'").fetchone()
    conn.close()
    assert updated == 1
    assert row == ("Soups", "")
