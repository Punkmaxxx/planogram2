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

import csv
from pathlib import Path

from sqlmodel import Session, select

from planogram import autofill, geometry, units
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
    x_mm = max(0, min(x_mm, max(0, fixture.width_mm - extent_mm)))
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


def read_stack_max(path: Path = Path("data/formats.csv")) -> dict[str, int]:
    """stack_max per format code; missing file or value means 1."""
    out: dict[str, int] = {}
    if not path.exists():
        return out
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            code = (row.get("code") or "").strip()
            if not code:
                continue
            try:
                out[code] = max(1, int(row.get("stack_max") or 1))
            except ValueError:
                continue
    return out


def candidates(session: Session, shelf_id: int) -> list[autofill.Candidate]:
    """Placeable products not already on this shelf."""
    stacks = read_stack_max()
    placed = {placement.product_id for placement, _ in shelf_placements(session, shelf_id)}
    out: list[autofill.Candidate] = []
    for product in session.exec(select(Product)).all():
        if product.id in placed:
            continue
        if not units.placeable(product.width_mm, product.height_mm, product.depth_mm):
            continue
        out.append(
            autofill.Candidate(
                id=product.id or 0,
                code=product.code,
                brand=product.brand,
                width_mm=product.width_mm or 0,
                height_mm=product.height_mm or 0,
                depth_mm=product.depth_mm or 0,
                weight_g=product.weight_g or 0,
                velocity=product.velocity if product.velocity is not None else 0.0,
                margin=product.margin if product.margin is not None else 0.0,
                stack_max=stacks.get(product.format, 1),
            )
        )
    return out


def band_mm(session: Session, shelf: Shelf, fixture: Fixture) -> int:
    """Vertical clearance above this shelf: to the next shelf, else the top."""
    above = session.exec(
        select(Shelf)
        .where(Shelf.fixture_id == shelf.fixture_id)
        .where(Shelf.elevation_mm > shelf.elevation_mm)
        .order_by("elevation_mm")
    ).first()
    ceiling = above.elevation_mm if above is not None else fixture.height_mm
    return max(1, ceiling - shelf.elevation_mm)


def brand_widths(session: Session, shelf_id: int) -> dict[str, int]:
    used: dict[str, int] = {}
    for placement, product in shelf_placements(session, shelf_id):
        extent_mm = units.extent(placement.orientation, product.width_mm, product.depth_mm)
        used[product.brand] = used.get(product.brand, 0) + extent_mm * placement.facings
    return used
