"""Layout assembly: the one bridge from rows to the pure geometry/rules layer.

Three jobs live here rather than in the routes:

* coercion - `PlacementView.velocity` is a non-optional float while 1,876
  products have none, so a blank velocity becomes 0.0 in exactly one place.
* geometry - extents, spans and shelf load derive from product dimensions
  here, so `rules.evaluate` stays free of arithmetic.
* gating - a product without all three dimensions cannot be placed, and a
  placement may not overlap an existing span or exceed the fixture.
"""

from __future__ import annotations

from sqlmodel import Session, select

from planogram import geometry, units
from planogram.errors import Problem
from planogram.models import Fixture, Placement, Product, RuleRow, Shelf
from planogram.rules import Finding, PlacementView, Rule, evaluate


def shelf_placements(session: Session, shelf_id: int) -> list[tuple[Placement, Product]]:
    rows = session.exec(
        select(Placement, Product)
        .where(Placement.shelf_id == shelf_id)
        .where(Placement.product_id == Product.id)
        .order_by("x_mm")
    ).all()
    return [(placement, product) for placement, product in rows]


def spans(
    session: Session, shelf_id: int, exclude_id: int | None = None
) -> list[geometry.Span]:
    out: list[geometry.Span] = []
    for placement, product in shelf_placements(session, shelf_id):
        if exclude_id is not None and placement.id == exclude_id:
            continue
        extent_mm = units.extent(placement.orientation, product.width_mm, product.depth_mm)
        if extent_mm <= 0:
            continue
        out.append(geometry.Span(placement.x_mm, placement.x_mm + extent_mm))
    return out


def views(session: Session, shelf: Shelf) -> tuple[list[PlacementView], int]:
    """Views plus current shelf load in grams."""
    built: list[PlacementView] = []
    load_g = 0
    for placement, product in shelf_placements(session, shelf.id or 0):
        extent_mm = units.extent(placement.orientation, product.width_mm, product.depth_mm)
        deep = units.units_deep(
            shelf.depth_mm,
            units.depth_used(placement.orientation, product.width_mm, product.depth_mm),
            placement.orientation,
        )
        load_g += (product.weight_g or 0) * units.total_units(
            placement.facings, deep, placement.stack
        )
        built.append(
            PlacementView(
                id=placement.id or 0,
                brand=product.brand,
                velocity=product.velocity if product.velocity is not None else 0.0,
                facings=placement.facings,
                stack=placement.stack,
                x_mm=placement.x_mm,
                extent_mm=extent_mm,
                category=product.category,
            )
        )
    return built, load_g


def rule_set(session: Session) -> list[Rule]:
    rows = session.exec(select(RuleRow)).all()
    return [
        Rule(row.kind, row.severity, row.param, row.enabled)  # type: ignore[arg-type]
        for row in rows
    ]


def findings(session: Session, shelf: Shelf) -> list[Finding]:
    built, load_g = views(session, shelf)
    fixture = session.get(Fixture, shelf.fixture_id)
    return evaluate(
        shelf_elevation_mm=shelf.elevation_mm,
        shelf_width_mm=fixture.width_mm if fixture is not None else 0,
        shelf_load_g=shelf.load_g,
        current_load_g=load_g,
        placements=built,
        rules=rule_set(session),
    )


def place(
    session: Session,
    shelf: Shelf,
    product: Product,
    *,
    x_mm: int,
    facings: int,
    stack: int,
    orientation: str,
    exclude_id: int | None = None,
) -> Placement:
    if not units.placeable(product.width_mm, product.height_mm, product.depth_mm):
        raise Problem(
            422,
            "INVALID_MEASUREMENT",
            f"{product.code} has no dimensions; measure it before placing it",
        )
    fixture = session.get(Fixture, shelf.fixture_id)
    if fixture is None:
        raise Problem(404, "NOT_FOUND", f"no fixture with id {shelf.fixture_id}")
    extent_mm = units.extent(orientation, product.width_mm, product.depth_mm)
    if extent_mm > fixture.width_mm:
        raise Problem(
            422,
            "INVALID_MEASUREMENT",
            f"{product.code} needs {extent_mm}mm, fixture is {fixture.width_mm}mm",
        )
    occupied = spans(session, shelf.id or 0, exclude_id)
    if not geometry.is_clear(fixture.width_mm, occupied, x_mm, extent_mm):
        raise Problem(
            409,
            "PLACEMENT_OVERLAP",
            f"no clear space for {extent_mm}mm at x={x_mm}",
        )
    placement = Placement(
        shelf_id=shelf.id or 0,
        product_id=product.id or 0,
        x_mm=x_mm,
        facings=facings,
        stack=stack,
        orientation=orientation,
    )
    session.add(placement)
    return placement
