"""Planogram 2.0 — minimal API surface.

Deliberately small: health, catalogue reads, and the measurement endpoint.
The measurement endpoint is the ONLY write path that sets verified=True and
stamps measured_at. No importer, sync tool, or scraper can do that, because
they have no code path here.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select

from planogram.api import editor
from planogram.errors import Problem, problem_handler
from planogram.models import Product, RuleRow
from planogram.rules import default_rules

UPC_INDEX_SQL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_product_upc "
    "ON product (upc) WHERE upc != '';"
)
RULE_INDEX_SQL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_rulerow_kind ON rulerow (kind);"
)


class MeasurementIn(BaseModel):
    width_mm: int = Field(ge=1, le=10_000)
    height_mm: int = Field(ge=1, le=10_000)
    depth_mm: int = Field(ge=1, le=10_000)
    weight_g: int = Field(ge=1, le=1_000_000)


def create_engine_for(db_path: Path) -> Engine:
    engine = create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
    )
    SQLModel.metadata.create_all(engine)
    with engine.connect() as conn:
        conn.exec_driver_sql(UPC_INDEX_SQL)
        conn.exec_driver_sql(RULE_INDEX_SQL)
        conn.commit()
    return engine


def seed_default_rules(engine: Engine) -> None:
    """Insert the default rule set once, when the table is empty."""
    with Session(engine) as session:
        if session.exec(select(RuleRow)).first() is not None:
            return
        for rule in default_rules():
            session.add(
                RuleRow(kind=rule.type, severity=rule.severity, param=rule.param)
            )
        session.commit()


def create_app(db_path: Path | None = None) -> FastAPI:
    from planogram.config import get_settings

    engine = create_engine_for(db_path or get_settings().db_path)

    def get_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    seed_default_rules(engine)

    app = FastAPI(title="Planogram 2.0")
    app.include_router(editor.build(get_session))
    SessionDep = Annotated[Session, Depends(get_session)]

    @app.exception_handler(Problem)
    async def _handle_problem(request: Request, exc: Problem) -> JSONResponse:
        return await problem_handler(request, exc)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/catalogue")
    def catalogue(
        session: SessionDep, limit: int = 100, offset: int = 0
    ) -> dict[str, object]:
        rows = session.exec(select(Product)).all()
        total = len(rows)
        page = rows[offset : offset + limit]
        return {"total": total, "items": [p.model_dump() for p in page]}

    @app.get("/api/v1/products/{code}")
    def get_product(code: str, session: SessionDep) -> Product:
        product = session.exec(select(Product).where(Product.code == code)).first()
        if product is None:
            raise Problem(404, "NOT_FOUND", f"no product with code {code!r}")
        return product

    @app.patch("/api/v1/products/{code}/measurements")
    def set_measurements(
        code: str, payload: MeasurementIn, session: SessionDep
    ) -> Product:
        product = session.exec(select(Product).where(Product.code == code)).first()
        if product is None:
            raise Problem(404, "NOT_FOUND", f"no product with code {code!r}")
        product.width_mm = payload.width_mm
        product.height_mm = payload.height_mm
        product.depth_mm = payload.depth_mm
        product.weight_g = payload.weight_g
        product.verified = True
        product.measured_at = datetime.now(UTC)
        try:
            session.add(product)
            session.commit()
            session.refresh(product)
        except IntegrityError as exc:  # partial unique index backstop
            session.rollback()
            raise Problem(409, "DUPLICATE_BARCODE", "unique UPC violated") from exc
        return product

    web = Path("web")
    if web.is_dir():
        app.mount("/static", StaticFiles(directory=str(web)), name="static")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(web / "index.html")

    return app


app = create_app()
