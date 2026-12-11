"""Tests for the layout bridge."""

from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine

from planogram.errors import Problem
from planogram.layout import findings, place, spans, views
from planogram.models import Fixture, Placement, Product, RuleRow, Shelf


def build() -> tuple[Session, Fixture, Shelf, Product]:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    fixture = Fixture(name="F", width_mm=1000, height_mm=2000)
    session.add(fixture)
    session.commit()
    session.refresh(fixture)
    shelf = Shelf(fixture_id=fixture.id or 0, elevation_mm=1200, depth_mm=600, load_g=150_000)
    session.add(shelf)
    session.commit()
    session.refresh(shelf)
    product = Product(
        code="A1", upc="", brand="B", description="D", category="C",
        width_mm=100, height_mm=200, depth_mm=50, weight_g=500,
    )
    session.add(product)
    session.commit()
    session.refresh(product)
    return session, fixture, shelf, product


def test_place_rejects_dimless_product() -> None:
    session, _, shelf, _ = build()
    bare = Product(code="A2", upc="", brand="B", description="D")
    session.add(bare)
    session.commit()
    session.refresh(bare)
    with pytest.raises(Problem) as caught:
        place(session, shelf, bare, x_mm=0, facings=1, stack=1, orientation="front")
    assert caught.value.code == "INVALID_MEASUREMENT"
    session.close()


def test_place_rejects_overlap() -> None:
    session, _, shelf, product = build()
    session.add(Placement(shelf_id=shelf.id or 0, product_id=product.id or 0, x_mm=0))
    session.commit()
    with pytest.raises(Problem) as caught:
        place(session, shelf, product, x_mm=50, facings=1, stack=1, orientation="front")
    assert caught.value.code == "PLACEMENT_OVERLAP"
    session.close()


def test_place_accepts_clear_slot() -> None:
    session, _, shelf, product = build()
    placement = place(session, shelf, product, x_mm=0, facings=2, stack=1, orientation="front")
    session.commit()
    assert placement.facings == 2
    session.close()


def test_place_rejects_wider_than_fixture() -> None:
    session, fixture, shelf, product = build()
    product.width_mm = fixture.width_mm + 1
    session.add(product)
    session.commit()
    with pytest.raises(Problem) as caught:
        place(session, shelf, product, x_mm=0, facings=1, stack=1, orientation="front")
    assert caught.value.code == "INVALID_MEASUREMENT"
    session.close()


def test_spans_excludes_given_placement() -> None:
    session, _, shelf, product = build()
    kept = Placement(shelf_id=shelf.id or 0, product_id=product.id or 0, x_mm=0)
    session.add(kept)
    session.commit()
    session.refresh(kept)
    assert len(spans(session, shelf.id or 0)) == 1
    assert spans(session, shelf.id or 0, kept.id) == []
    session.close()


def test_views_coerces_blank_velocity_and_computes_load() -> None:
    session, _, shelf, product = build()
    session.add(Placement(shelf_id=shelf.id or 0, product_id=product.id or 0, x_mm=0, facings=2))
    session.commit()
    built, load_g = views(session, shelf)
    assert built[0].velocity == 0.0
    assert built[0].extent_mm == 100
    assert load_g == 500 * 2 * (600 // 50)
    session.close()


def test_findings_surface_hard_rule() -> None:
    session, _, shelf, product = build()
    session.add(RuleRow(kind="max_facings", severity="hard", param=1))
    session.add(Placement(shelf_id=shelf.id or 0, product_id=product.id or 0, x_mm=0, facings=3))
    session.commit()
    found = findings(session, shelf)
    assert [finding.rule_type for finding in found] == ["max_facings"]
    session.close()
