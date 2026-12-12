"""The product and vendor-listing tables.

Field-by-field contract (carried over from repo 1.0, unchanged meaning):

* code          stable PREFIX####, assigned at import commit, never
                regenerated (sprite filenames depend on it)
* upc           "" when unknown; unique among non-blank values (partial
                index) — one row per physical product, ever
* vendor        the vendor whose list first introduced the product
* velocity      never written by any tool; blank until real sales data
* margin        never written by any tool; blank until real cost data
* dimensions    come from data/formats.csv presets or the measurement
                endpoint — nothing else
* verified      False until the measurement endpoint sets it True
* measured_at   stamped only by the measurement endpoint

VendorListing: the same physical product may be carried by several vendors.
Canonical fields stay on Product; each vendor's item code, location and
their own wording of brand/description live here. One listing per vendor
per product — a second vendor's listing merges, it never duplicates the
product row.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class Product(SQLModel, table=True):
    __tablename__ = "product"

    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(max_length=16, unique=True, index=True)
    upc: str = Field(default="", max_length=14)
    brand: str = Field(default="", max_length=64)
    description: str = Field(default="", max_length=256)
    category: str = Field(default="", max_length=64)
    format: str = Field(default="", max_length=64)
    source_url: str = Field(default="", max_length=512)
    width_mm: int | None = None
    height_mm: int | None = None
    depth_mm: int | None = None
    weight_g: int | None = None
    case_pack: int | None = None
    dim_source: str | None = Field(default=None, max_length=16)
    velocity: float | None = None
    margin: float | None = None
    verified: bool = False
    measured_at: datetime | None = None
    vendor: str | None = Field(default=None, max_length=32)
    vendor_code: str | None = Field(default=None, max_length=64)
    needs_barcode: bool = False



class VendorListing(SQLModel, table=True):
    __tablename__ = "vendorlisting"
    __table_args__ = (UniqueConstraint("product_id", "vendor"),)

    id: int | None = Field(default=None, primary_key=True)
    product_id: int = Field(foreign_key="product.id", index=True)
    vendor: str = Field(max_length=32)
    vendor_code: str | None = Field(default=None, max_length=64)
    location: str | None = Field(default=None, max_length=64)
    vendor_description: str | None = Field(default=None, max_length=256)
    vendor_brand: str | None = Field(default=None, max_length=64)


class Fixture(SQLModel, table=True):
    __tablename__ = "fixture"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    width_mm: int
    height_mm: int
    status: str = Field(default="draft", max_length=16)


class Shelf(SQLModel, table=True):
    __tablename__ = "shelf"

    id: int | None = Field(default=None, primary_key=True)
    fixture_id: int = Field(foreign_key="fixture.id", index=True)
    elevation_mm: int
    depth_mm: int = 600
    load_g: int = 150_000


class Placement(SQLModel, table=True):
    __tablename__ = "placement"

    id: int | None = Field(default=None, primary_key=True)
    shelf_id: int = Field(foreign_key="shelf.id", index=True)
    product_id: int = Field(foreign_key="product.id", index=True)
    x_mm: int = 0
    facings: int = 1
    stack: int = 1
    orientation: str = Field(default="front", max_length=16)
    locked: bool = False


class RuleRow(SQLModel, table=True):
    __tablename__ = "rulerow"

    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(max_length=32)
    severity: str = Field(default="soft", max_length=8)
    param: int = 0
    enabled: bool = True


class ProposalRow(SQLModel, table=True):
    __tablename__ = "proposalrow"

    id: int | None = Field(default=None, primary_key=True)
    shelf_id: int = Field(foreign_key="shelf.id", index=True)
    payload: str
    created_at: datetime
    applied_at: datetime | None = None
