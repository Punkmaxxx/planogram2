"""Tests for the store-only velocity applier."""

from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import apply_velocity as velocity  # noqa: E402

KEY = "00851856008043"


def test_velocity_rounds_to_three_places() -> None:
    assert velocity.velocity_for(67) == 1.288
    assert velocity.velocity_for(0) == 0.0


def test_key_for_strips_and_pads() -> None:
    assert velocity.key_for("08-51856-00804-3") == KEY
    assert velocity.key_for("") == ""


def test_build_writes_only_missing_velocity() -> None:
    products = [
        ("A1", "0851856008043", "B", "D", None),
        ("A2", "0851856008043", "B", "D", 9.9),
        ("A3", "0851856008043", "B", "D", None),
    ]
    rows, _ = velocity.build(products, {KEY: 52.0}, set())
    assert [r["product_code"] for r in rows] == ["A1", "A3"]
    assert rows[0]["velocity"] == "1.000"


def test_build_marks_prune_conflict() -> None:
    products = [
        ("A1", "0851856008043", "B", "D", None),
        ("A2", "0851856008043", "B", "D", None),
    ]
    units = {KEY: 8.0}
    rows, prune = velocity.build(products, units, {KEY})
    assert [r["product_code"] for r in rows] == ["A1", "A2"]
    assert prune[0]["conflict"] == "yes"
    assert prune[0]["units_52"] == "8"


def test_apply_never_overwrites(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    db = tmp_path / "planogram.db"
    conn = sqlite3.connect(db)
    conn.execute("create table product (code text primary key, upc text, velocity real)")
    conn.execute("insert into product values ('A1', '0851856008043', null)")
    conn.execute("insert into product values ('A2', '0851856008043', 9.9)")
    conn.commit()

    plan = tmp_path / "plan.csv"
    with plan.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=velocity.VELOCITY_FIELDS)
        writer.writeheader()
        writer.writerow({"action": "WRITE", "product_code": "A1", "velocity": "0.058"})
        writer.writerow({"action": "WRITE", "product_code": "A2", "velocity": "5.000"})

    assert velocity.apply(conn, plan, db) == 1
    got = dict(conn.execute("select code, velocity from product"))
    conn.close()
    assert got["A1"] == 0.058
    assert got["A2"] == 9.9
