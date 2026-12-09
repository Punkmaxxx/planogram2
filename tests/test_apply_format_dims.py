"""Tests for preset dimension filling."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import apply_format_dims as dims  # noqa: E402

PRESETS = {"bag7": {"width_mm": 190, "height_mm": 260, "depth_mm": 70, "weight_g": 230}}


def make_db(path: Path, rows: list[tuple]) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute(
        "create table product (code text primary key, upc text, format text,"
        " width_mm integer, height_mm integer, depth_mm integer, weight_g integer,"
        " verified integer default 0, measured_at text)"
    )
    conn.executemany(
        "insert into product (code, upc, format, width_mm, height_mm, depth_mm, weight_g)"
        " values (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return conn


def test_fills_blank_dims(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    db = tmp_path / "planogram.db"
    conn = make_db(db, [("A1", "1", "bag7", None, None, None, None)])
    changes = dims.plan(conn, PRESETS)
    assert changes == [{"code": "A1", "format": "bag7", "width_mm": "190",
                        "height_mm": "260", "depth_mm": "70", "weight_g": "230"}]
    assert dims.apply(conn, changes, db) == 1
    row = conn.execute("select width_mm, depth_mm, verified from product").fetchone()
    conn.close()
    assert row == (190, 70, 0)


def test_keeps_measured_dimensions(tmp_path: Path) -> None:
    db = tmp_path / "planogram.db"
    conn = make_db(db, [("A1", "1", "bag7", 999, None, None, None)])
    changes = dims.plan(conn, PRESETS)
    assert "width_mm" not in changes[0]
    assert changes[0]["depth_mm"] == "70"
    conn.close()


def test_unknown_format_skipped(tmp_path: Path) -> None:
    db = tmp_path / "planogram.db"
    conn = make_db(db, [("A1", "1", "nope", None, None, None, None)])
    assert dims.plan(conn, PRESETS) == []
    conn.close()


def test_missing_format_skipped(tmp_path: Path) -> None:
    db = tmp_path / "planogram.db"
    conn = make_db(db, [("A1", "1", "", None, None, None, None)])
    assert dims.plan(conn, PRESETS) == []
    conn.close()
