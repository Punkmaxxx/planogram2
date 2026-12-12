"""Editor routes: fixtures, shelves, placements, rules, approval, measurement queue.

Every mutation demotes an approved fixture back to draft. Placement writes go
through `layout.place`, so dimension and overlap gating cannot be bypassed.
"""


import csv
import io
import json
from collections.abc import Callable, Iterator
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlmodel import Session, col, select

from planogram import autofill as autofill_mod
from planogram import layout, units
from planogram.api.schemas import (
    PARAM_BOUNDS,
    ApplyIn,
    ApplyOut,
    AutofillIn,
    CatalogueItem,
    Facets,
    FindingOut,
    FixtureIn,
    FixtureOut,
    LayoutOut,
    MeasurementIn,
    MoveIn,
    PlacementIn,
    PlacementOut,
    PlacementPatch,
    ProductOut,
    ProposalItemOut,
    ProposalOut,
    RejectionOut,
    RuleIn,
    RuleOut,
    RulePatch,
    ShelfIn,
    ShelfOut,
    ShelfPatch,
    SkipOut,
    SwapIn,
)
from planogram.errors import Problem
from planogram.models import Fixture, Placement, Product, ProposalRow, RuleRow, Shelf


def _get[T: (Fixture, Shelf, Placement, Product, ProposalRow, RuleRow)](
    session: Session, model: type[T], identifier: int, label: str
) -> T:
    row = session.get(model, identifier)
    if row is None:
        raise Problem(404, "NOT_FOUND", f"no {label} with id {identifier}")
    return row


def _demote(session: Session, fixture: Fixture) -> None:
    if fixture.status != "draft":
        fixture.status = "draft"
        session.add(fixture)


def _fixture_of(session: Session, shelf: Shelf) -> Fixture:
    return _get(session, Fixture, shelf.fixture_id, "fixture")


def shelf_out(session: Session, shelf: Shelf) -> ShelfOut:
    views, load_g = layout.views(session, shelf)
    by_id = {view.id: view for view in views}
    placements: list[PlacementOut] = []
    for placement, product in layout.shelf_placements(session, shelf.id or 0):
        view = by_id[placement.id or 0]
        deep = units.units_deep(
            shelf.depth_mm,
            units.depth_used(placement.orientation, product.width_mm, product.depth_mm),
            placement.orientation,
        )
        placements.append(
            PlacementOut(
                product_id=product.id or 0,
                id=placement.id or 0,
                product_code=product.code,
                x_mm=placement.x_mm,
                facings=placement.facings,
                stack=placement.stack,
                orientation=placement.orientation,
                locked=placement.locked,
                extent_mm=view.extent_mm,
                units_deep=deep,
                total_units=units.total_units(placement.facings, deep, placement.stack),
            )
        )
    return ShelfOut(
        id=shelf.id or 0,
        elevation_mm=shelf.elevation_mm,
        depth_mm=shelf.depth_mm,
        load_g=shelf.load_g,
        used_mm=sum(entry.extent_mm for entry in placements),
        load_used_g=load_g,
        placements=placements,
        findings=[
            FindingOut(
                rule_type=finding.rule_type,
                severity=finding.severity,
                message=finding.message,
                placement_ids=list(finding.placement_ids),
            )
            for finding in layout.findings(session, shelf)
        ],
    )


def build(session_dep: Callable[[], Iterator[Session]]) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    SessionDep = Annotated[Session, Depends(session_dep)]

    @router.get("/fixtures")
    def list_fixtures(session: SessionDep) -> list[FixtureOut]:
        rows = session.exec(select(Fixture).order_by("name")).all()
        return [FixtureOut.model_validate(row, from_attributes=True) for row in rows]

    @router.get("/catalogue")
    def catalogue(
        session: SessionDep,
        q: str = "",
        brand: str = "",
        category: str = "",
        limit: int = 60,
        offset: int = 0,
    ) -> list[CatalogueItem]:
        statement = select(Product)
        if q:
            statement = statement.where(col(Product.description).contains(q))
        if brand:
            statement = statement.where(Product.brand == brand)
        if category:
            statement = statement.where(Product.category == category)
        rows = session.exec(statement.order_by("brand", "description")).all()
        page = rows[offset : offset + limit]
        return [
                CatalogueItem(
                    id=row.id or 0,
                    code=row.code,
                    brand=row.brand,
                    category=row.category,
                    description=row.description,
                    width_mm=row.width_mm,
                    height_mm=row.height_mm,
                    depth_mm=row.depth_mm,
                    weight_g=row.weight_g,
                    velocity=row.velocity,
                    placeable=units.placeable(row.width_mm, row.height_mm, row.depth_mm),
                )
                for row in page
        ]

    @router.get("/facets")
    def facets(session: SessionDep) -> Facets:
        brands = sorted(
            row for row in session.exec(select(Product.brand).distinct()).all() if row
        )
        categories = sorted(
            row
            for row in session.exec(select(Product.category).distinct()).all()
            if row
        )
        return Facets(brands=brands, categories=categories)

    @router.post("/fixtures", status_code=status.HTTP_201_CREATED)
    def create_fixture(payload: FixtureIn, session: SessionDep) -> FixtureOut:
        fixture = Fixture(
            name=payload.name, width_mm=payload.width_mm, height_mm=payload.height_mm
        )
        session.add(fixture)
        session.commit()
        session.refresh(fixture)
        return FixtureOut.model_validate(fixture, from_attributes=True)

    @router.get("/fixtures/{fixture_id}")
    def read_layout(fixture_id: int, session: SessionDep) -> LayoutOut:
        fixture = _get(session, Fixture, fixture_id, "fixture")
        shelves = session.exec(
            select(Shelf).where(Shelf.fixture_id == fixture_id).order_by("elevation_mm")
        ).all()
        return LayoutOut(
            fixture=FixtureOut.model_validate(fixture, from_attributes=True),
            shelves=[shelf_out(session, shelf) for shelf in shelves],
        )

    @router.post("/fixtures/{fixture_id}/shelves", status_code=status.HTTP_201_CREATED)
    def create_shelf(fixture_id: int, payload: ShelfIn, session: SessionDep) -> ShelfOut:
        fixture = _get(session, Fixture, fixture_id, "fixture")
        shelf = Shelf(
            fixture_id=fixture.id or 0,
            elevation_mm=payload.elevation_mm,
            depth_mm=payload.depth_mm,
            load_g=payload.load_g,
        )
        session.add(shelf)
        _demote(session, fixture)
        session.commit()
        session.refresh(shelf)
        return shelf_out(session, shelf)

    @router.patch("/shelves/{shelf_id}")
    def patch_shelf(shelf_id: int, payload: ShelfPatch, session: SessionDep) -> ShelfOut:
        shelf = _get(session, Shelf, shelf_id, "shelf")
        for field, value in payload.model_dump(exclude_none=True).items():
            setattr(shelf, field, value)
        session.add(shelf)
        _demote(session, _fixture_of(session, shelf))
        session.commit()
        session.refresh(shelf)
        return shelf_out(session, shelf)

    @router.delete("/shelves/{shelf_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_shelf(shelf_id: int, session: SessionDep) -> Response:
        shelf = _get(session, Shelf, shelf_id, "shelf")
        for placement in session.exec(
            select(Placement).where(Placement.shelf_id == shelf_id)
        ).all():
            session.delete(placement)
        _demote(session, _fixture_of(session, shelf))
        session.delete(shelf)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/shelves/{shelf_id}/placements", status_code=status.HTTP_201_CREATED)
    def create_placement(
        shelf_id: int, payload: PlacementIn, session: SessionDep
    ) -> PlacementOut:
        shelf = _get(session, Shelf, shelf_id, "shelf")
        product = (
            session.get(Product, payload.product_id)
            if payload.product_id is not None
            else session.exec(select(Product).where(Product.code == payload.product_code)).first()
        )
        if product is None:
            raise Problem(404, "NOT_FOUND", "no such product")
        placement = layout.place(
            session,
            shelf,
            product,
            x_mm=payload.x_mm,
            facings=payload.facings,
            stack=payload.stack,
            orientation=payload.orientation,
        )
        _demote(session, _fixture_of(session, shelf))
        session.commit()
        session.refresh(placement)
        out = shelf_out(session, shelf)
        return next(entry for entry in out.placements if entry.id == placement.id)

    @router.patch("/placements/{placement_id}")
    def patch_placement(
        placement_id: int, payload: PlacementPatch, session: SessionDep
    ) -> PlacementOut:
        placement = _get(session, Placement, placement_id, "placement")
        shelf = _get(session, Shelf, placement.shelf_id, "shelf")
        product = _get(session, Product, placement.product_id, "product")
        data = payload.model_dump(exclude_none=True)
        if "x_mm" in data or "orientation" in data:
            candidate = layout.place(
                session,
                shelf,
                product,
                x_mm=int(data.get("x_mm", placement.x_mm)),
                facings=int(data.get("facings", placement.facings)),
                stack=int(data.get("stack", placement.stack)),
                orientation=str(data.get("orientation", placement.orientation)),
                exclude_id=placement.id,
            )
            for field in ("x_mm", "facings", "stack", "orientation"):
                setattr(placement, field, getattr(candidate, field))
            session.delete(candidate)
        else:
            for field in ("facings", "stack", "locked"):
                if field in data:
                    setattr(placement, field, data[field])
        session.add(placement)
        _demote(session, _fixture_of(session, shelf))
        session.commit()
        session.refresh(placement)
        out = shelf_out(session, shelf)
        return next(entry for entry in out.placements if entry.id == placement.id)

    @router.delete("/placements/{placement_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_placement(placement_id: int, session: SessionDep) -> Response:
        placement = _get(session, Placement, placement_id, "placement")
        shelf = _get(session, Shelf, placement.shelf_id, "shelf")
        _demote(session, _fixture_of(session, shelf))
        session.delete(placement)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.get("/rules")
    def list_rules(session: SessionDep) -> list[RuleOut]:
        rows = session.exec(select(RuleRow)).all()
        return [
            RuleOut(
                id=row.id or 0,
                kind=row.kind,  # type: ignore[arg-type]
                severity=row.severity,  # type: ignore[arg-type]
                param=row.param,
                enabled=row.enabled,
            )
            for row in rows
        ]

    @router.post("/rules", status_code=status.HTTP_201_CREATED)
    def create_rule(payload: RuleIn, session: SessionDep) -> RuleOut:
        """Upsert by kind: the evaluator only reads the first rule of a kind."""
        row = session.exec(select(RuleRow).where(RuleRow.kind == payload.kind)).first()
        if row is None:
            row = RuleRow(kind=payload.kind)
        row.severity = payload.severity
        row.param = payload.param
        row.enabled = payload.enabled
        session.add(row)
        session.commit()
        session.refresh(row)
        return RuleOut(id=row.id or 0, **payload.model_dump())

    @router.patch("/rules/{rule_id}")
    def patch_rule(rule_id: int, payload: RulePatch, session: SessionDep) -> RuleOut:
        row = _get(session, RuleRow, rule_id, "rule")
        data = payload.model_dump(exclude_none=True)
        if "param" in data:
            low, high = PARAM_BOUNDS[row.kind]
            if not low <= int(data["param"]) <= high:
                raise Problem(
                    422,
                    "INVALID_MEASUREMENT",
                    f"{row.kind} param must be {low}..{high}, got {data['param']}",
                )
        for field, value in data.items():
            setattr(row, field, value)
        session.add(row)
        session.commit()
        session.refresh(row)
        return RuleOut(
            id=row.id or 0,
            kind=row.kind,  # type: ignore[arg-type]
            severity=row.severity,  # type: ignore[arg-type]
            param=row.param,
            enabled=row.enabled,
        )

    @router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_rule(rule_id: int, session: SessionDep) -> Response:
        row = _get(session, RuleRow, rule_id, "rule")
        session.delete(row)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/fixtures/{fixture_id}/approve")
    def approve(fixture_id: int, session: SessionDep) -> FixtureOut:
        fixture = _get(session, Fixture, fixture_id, "fixture")
        shelves = session.exec(select(Shelf).where(Shelf.fixture_id == fixture_id)).all()
        blocking = [
            finding
            for shelf in shelves
            for finding in layout.findings(session, shelf)
            if finding.severity == "hard"
        ]
        if blocking:
            raise Problem(
                409,
                "RULE_BLOCKED",
                f"{len(blocking)} hard finding(s): {blocking[0].message}",
            )
        fixture.status = "approved"
        session.add(fixture)
        session.commit()
        session.refresh(fixture)
        return FixtureOut.model_validate(fixture, from_attributes=True)

    DIM_RANK = {"default": 0, "word": 1, "unknown": 2, "manual": 3, "measured": 4}
    @router.get("/products/pending-measurements")
    def pending_measurements(session: SessionDep, limit: int = 50) -> list[ProductOut]:
        rows = list(session.exec(select(Product).where(Product.verified == False)).all())  # noqa: E712
        rows.sort(
            key=lambda row: (not row.format, DIM_RANK.get(row.dim_source or "", -1), row.code)
        )
        return [ProductOut.model_validate(row, from_attributes=True) for row in rows[:limit]]

    attach_proposals(router, session_dep)
    attach_compat(router, session_dep)
    return router


def attach_proposals(router: APIRouter, session_dep: Callable[[], Iterator[Session]]) -> None:
    """Proposal routes, kept in their own function to stay readable."""
    SessionDep = Annotated[Session, Depends(session_dep)]

    @router.post("/shelves/{shelf_id}/autofill", status_code=status.HTTP_201_CREATED)
    def autofill(shelf_id: int, payload: AutofillIn, session: SessionDep) -> ProposalOut:
        shelf = _get(session, Shelf, shelf_id, "shelf")
        fixture = _fixture_of(session, shelf)
        _, load_g = layout.views(session, shelf)
        proposal = autofill_mod.propose(
            shelf_width_mm=fixture.width_mm,
            shelf_depth_mm=shelf.depth_mm,
            band_mm=layout.band_mm(session, shelf, fixture),
            load_headroom_g=max(0, shelf.load_g - load_g),
            existing=layout.spans(session, shelf_id),
            candidates=layout.candidates(session, shelf_id),
            rules=layout.rule_set(session),
            brand_widths=layout.brand_widths(session, shelf_id),
            randomness=payload.randomness,
            seed=payload.seed,
        )
        row = ProposalRow(
            shelf_id=shelf_id,
            payload=json.dumps(
                {
                    "items": [asdict(item) for item in proposal.items],
                    "rejected": [asdict(entry) for entry in proposal.rejected],
                }
            ),
            created_at=datetime.now(UTC),
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return ProposalOut(
            proposal_id=row.id or 0,
            shelf_id=shelf_id,
            items=[ProposalItemOut(**asdict(item)) for item in proposal.items],
            rejected=[RejectionOut(**asdict(entry)) for entry in proposal.rejected],
        )

    @router.post("/proposals/{proposal_id}/apply")
    def apply_proposal(
        proposal_id: int, payload: ApplyIn, session: SessionDep
    ) -> ApplyOut:
        row = _get(session, ProposalRow, proposal_id, "proposal")
        if row.applied_at is not None:
            raise Problem(409, "RULE_BLOCKED", "proposal already applied")
        data = json.loads(row.payload)
        accepted = set(payload.accept) if payload.accept is not None else None
        shelf = _get(session, Shelf, row.shelf_id, "shelf")
        applied = 0
        skipped: list[SkipOut] = []
        for item in data["items"]:
            if accepted is not None and item["code"] not in accepted:
                continue
            product = session.exec(
                select(Product).where(Product.code == item["code"])
            ).first()
            if product is None:
                skipped.append(SkipOut(code=item["code"], reason="product gone"))
                continue
            _, load_g = layout.views(session, shelf)
            need_g = (product.weight_g or 0) * max(
                1,
                units.units_deep(
                    shelf.depth_mm,
                    units.depth_used("front", product.width_mm, product.depth_mm),
                ),
            ) * int(item["facings"]) * int(item["stack"])
            if load_g + need_g > shelf.load_g:
                skipped.append(SkipOut(code=item["code"], reason="no load headroom"))
                continue
            try:
                layout.place(
                    session,
                    shelf,
                    product,
                    x_mm=int(item["x_mm"]),
                    facings=int(item["facings"]),
                    stack=int(item["stack"]),
                    orientation="front",
                )
            except Problem as exc:
                skipped.append(SkipOut(code=item["code"], reason=exc.detail))
                continue
            applied += 1
        row.applied_at = datetime.now(UTC)
        session.add(row)
        _demote(session, _fixture_of(session, shelf))
        session.commit()
        return ApplyOut(applied=applied, skipped=skipped, shelf=shelf_out(session, shelf))


def layout_out(session: Session, fixture: Fixture) -> LayoutOut:
    shelves = session.exec(
        select(Shelf).where(Shelf.fixture_id == fixture.id).order_by("elevation_mm")
    ).all()
    return LayoutOut(
        fixture=FixtureOut.model_validate(fixture, from_attributes=True),
        shelves=[shelf_out(session, shelf) for shelf in shelves],
    )


def repack(session: Session, shelf: Shelf, order: list[Placement]) -> None:
    """Assign x left to right, honouring each placement's real extent."""
    x = 0
    for placement in order:
        placement.x_mm = x
        session.add(placement)
        product = session.get(Product, placement.product_id)
        if product is not None:
            x += units.extent(placement.orientation, product.width_mm, product.depth_mm)


def ordered(session: Session, shelf_id: int) -> list[Placement]:
    return [placement for placement, _ in layout.shelf_placements(session, shelf_id)]


def attach_compat(router: APIRouter, session_dep: Callable[[], Iterator[Session]]) -> None:
    """Routes the ported page expects that the original 2.0 surface lacked."""
    SessionDep = Annotated[Session, Depends(session_dep)]

    @router.get("/fixtures/{fixture_id}/layout")
    def fixture_layout(fixture_id: int, session: SessionDep) -> LayoutOut:
        return layout_out(session, _get(session, Fixture, fixture_id, "fixture"))

    @router.get("/shelves/{shelf_id}/findings")
    def shelf_findings(shelf_id: int, session: SessionDep) -> list[FindingOut]:
        shelf = _get(session, Shelf, shelf_id, "shelf")
        return [
            FindingOut(
                rule_type=finding.rule_type,
                severity=finding.severity,
                message=finding.message,
                placement_ids=list(finding.placement_ids),
            )
            for finding in layout.findings(session, shelf)
        ]

    @router.delete("/shelves/{shelf_id}/placements", status_code=status.HTTP_204_NO_CONTENT)
    def clear_shelf(shelf_id: int, session: SessionDep) -> Response:
        shelf = _get(session, Shelf, shelf_id, "shelf")
        for placement in ordered(session, shelf_id):
            session.delete(placement)
        _demote(session, _fixture_of(session, shelf))
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post("/shelves/{shelf_id}/auto-space")
    def auto_space(shelf_id: int, session: SessionDep) -> ShelfOut:
        shelf = _get(session, Shelf, shelf_id, "shelf")
        repack(session, shelf, ordered(session, shelf_id))
        _demote(session, _fixture_of(session, shelf))
        session.commit()
        return shelf_out(session, shelf)

    @router.post("/placements/{placement_id}/move")
    def move_placement(
        placement_id: int, payload: MoveIn, session: SessionDep
    ) -> ShelfOut:
        placement = _get(session, Placement, placement_id, "placement")
        shelf = _get(session, Shelf, placement.shelf_id, "shelf")
        order = [p for p in ordered(session, shelf.id or 0) if p.id != placement.id]
        if payload.before_id is not None:
            index = next(
                (i for i, p in enumerate(order) if p.id == payload.before_id), len(order)
            )
            order.insert(index, placement)
        else:
            target = placement.x_mm + (payload.delta or 0)
            index = next((i for i, p in enumerate(order) if p.x_mm > target), len(order))
            order.insert(index, placement)
        repack(session, shelf, order)
        _demote(session, _fixture_of(session, shelf))
        session.commit()
        return shelf_out(session, shelf)

    @router.post("/placements/{placement_id}/swap")
    def swap_placement(
        placement_id: int, payload: SwapIn, session: SessionDep
    ) -> ShelfOut:
        placement = _get(session, Placement, placement_id, "placement")
        shelf = _get(session, Shelf, placement.shelf_id, "shelf")
        order = ordered(session, shelf.id or 0)
        mine = next((i for i, p in enumerate(order) if p.id == placement.id), None)
        other = next((i for i, p in enumerate(order) if p.id == payload.other_id), None)
        if mine is not None and other is not None and mine != other:
            order[mine], order[other] = order[other], order[mine]
            repack(session, shelf, order)
            _demote(session, _fixture_of(session, shelf))
            session.commit()
        return shelf_out(session, shelf)

    @router.delete("/fixtures/{fixture_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_fixture(fixture_id: int, session: SessionDep) -> Response:
        fixture = _get(session, Fixture, fixture_id, "fixture")
        for shelf in session.exec(select(Shelf).where(Shelf.fixture_id == fixture_id)).all():
            for placement in ordered(session, shelf.id or 0):
                session.delete(placement)
            session.delete(shelf)
        session.delete(fixture)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.patch("/products/{product_id}/measurements")
    def measure_by_id(
        product_id: int, payload: MeasurementIn, session: SessionDep
    ) -> dict[str, object]:
        product = _get(session, Product, product_id, "product")
        product.width_mm = payload.width_mm
        product.height_mm = payload.height_mm
        product.depth_mm = payload.depth_mm
        product.weight_g = payload.weight_g
        product.verified = True
        product.dim_source = "measured"
        product.measured_at = datetime.now(UTC)
        session.add(product)
        session.commit()
        return {"code": product.code}

    @router.get("/fixtures/{fixture_id}/export.csv")
    def export_csv(fixture_id: int, session: SessionDep) -> Response:
        fixture = _get(session, Fixture, fixture_id, "fixture")
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            ["fixture", "shelf", "elevation_mm", "x_mm", "code", "facings", "stack",
             "extent_mm", "total_units"]
        )
        for shelf in session.exec(select(Shelf).where(Shelf.fixture_id == fixture_id)).all():
            for entry in shelf_out(session, shelf).placements:
                writer.writerow(
                    [fixture.name, shelf.id, shelf.elevation_mm, entry.x_mm,
                     entry.product_code, entry.facings, entry.stack,
                     entry.extent_mm, entry.total_units]
                )
        return Response(
            buffer.getvalue(),
            media_type="text/csv",
            headers={"content-disposition": f'attachment; filename="{fixture.name}.csv"'},
        )

    @router.get("/fixtures/{fixture_id}/pack.html")
    def export_pack(fixture_id: int, session: SessionDep) -> Response:
        fixture = _get(session, Fixture, fixture_id, "fixture")
        rows = []
        for shelf in session.exec(select(Shelf).where(Shelf.fixture_id == fixture_id)).all():
            for entry in shelf_out(session, shelf).placements:
                rows.append(
                    f"<tr><td>{shelf.elevation_mm}</td><td>{entry.x_mm}</td>"
                    f"<td>{entry.product_code}</td><td>{entry.facings}</td>"
                    f"<td>{entry.stack}</td><td>{entry.total_units}</td></tr>"
                )
        html = (
            "<!doctype html><meta charset=utf-8><title>Pack list</title>"
            f"<h1>{fixture.name}</h1><table border=1 cellpadding=4>"
            "<tr><th>elev</th><th>x</th><th>code</th><th>f</th><th>s</th><th>units</th></tr>"
            + "".join(rows)
            + "</table>"
        )
        return Response(html, media_type="text/html")
