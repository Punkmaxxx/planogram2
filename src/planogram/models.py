"""The product table — the only table that matters in the skeleton.

Field-by-field contract (carried over from repo 1.0, unchanged meaning):

* code          stable PREFIX###, assigned at import commit, never regenerated
                (sprite filenames depend on it)
* upc           "" when unknown; unique among non-blank values (partial index)
* velocity      never written by any tool; blank until real sales data
* margin        never written by any tool; blank until real cost data
* dimensions    come from data/formats.csv presets or the measurement
                endpoint — nothing else
* verified      False until the measurement endpoint sets it True
* measured_at   stamped only by the measurement endpoint
* vendor/vendor_code/needs_barcode   import provenance (vendor_code holds the
                raw source value when it is not a valid GTIN)
"""

from __future__ import annotations

from datetime import datetime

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
    velocity: float | None = None
    margin: float | None = None
    verified: bool = False
    measured_at: datetime | None = None
    vendor: str | None = Field(default=None, max_length=32)
    vendor_code: str | None = Field(default=None, max_length=64)
    needs_barcode: bool = False
