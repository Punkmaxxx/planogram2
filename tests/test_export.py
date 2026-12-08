"""Export refuses data that would not reseed; the DB blocks duplicates.

The partial unique index makes duplicate barcodes impossible to insert, so
the reseed guard is tested as pure functions, and the index itself gets its
own test proving it blocks the insert.
"""

from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from planogram.main import create_engine_for
from planogram.models import Product
from planogram.reseed import reseed_problems


def test_reseed_problems_flags_duplicate_barcode() -> None:
    first = Product(code="KEH001", upc="036000291452", description="A")
    second = Product(code="KEH002", upc="036000291452", description="B")
    problems = reseed_problems([first, second])
    assert any("duplicate barcode" in problem for problem in problems)


def test_reseed_problems_flags_checksum_failure() -> None:
    bad = Product(code="KEH001", upc="036000291453", description="A")
    problems = reseed_problems([bad])
    assert any("checksum failure" in problem for problem in problems)


def test_reseed_problems_flags_blank_description() -> None:
    blank = Product(code="KEH001", description="")
    problems = reseed_problems([blank])
    assert any("blank description" in problem for problem in problems)


def test_reseed_problems_clean_catalogue_passes() -> None:
    ok = Product(code="KEH001", upc="036000291452", description="A")
    assert reseed_problems([ok]) == []


def test_index_blocks_duplicate_barcode(tmp_path: Path) -> None:
    engine = create_engine_for(tmp_path / "dup.db")
    with Session(engine) as session:
        session.add(Product(code="KEH001", upc="036000291452", description="A"))
        session.add(Product(code="KEH002", upc="036000291452", description="B"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_export_writes_clean_csv(tmp_path: Path) -> None:
    database = tmp_path / "ok.db"
    engine = create_engine_for(database)
    with Session(engine) as session:
        session.add(Product(code="KEH001", upc="036000291452", description="A"))
        session.commit()

    out = tmp_path / "catalogue.csv"
    script = Path(__file__).resolve().parents[1] / "tools" / "export_catalogue.py"
    result = subprocess.run(
        [sys.executable, str(script), "--db", str(database), "--out", str(out)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    with out.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["code"] == "KEH001"
    assert rows[0]["upc"] == "036000291452"
