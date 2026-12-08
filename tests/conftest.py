"""Shared fixtures: a temporary engine with the partial UPC index applied."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlmodel import Session

from planogram.main import create_engine_for
from planogram.models import Product


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[object]:
    engine = create_engine_for(tmp_path / "test.db")
    with engine.begin():
        pass
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: object) -> Iterator[Session]:
    with Session(engine) as session:  # type: ignore[arg-type]
        yield session


def make_product(code: str = "KEH001", upc: str = "036000291452") -> Product:
    return Product(code=code, upc=upc, description="Test item")
