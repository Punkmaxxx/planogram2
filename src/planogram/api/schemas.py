"""Request and response models for the editor surface.

Bounds are carried from 1.0: facings and stack 1-6, shelf depth 80-900mm,
load 5-200kg, and rule params validated against the per-kind table.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

Orientation = Literal["front", "side", "top_stack"]
RULE_KIND = Literal[
    "max_facings",
    "min_facings",
    "stack_limit",
    "brand_share_cap",
    "category_share_cap",
    "eye_level",
    "brand_block",
]

PARAM_BOUNDS: dict[str, tuple[int, int]] = {
    "max_facings": (0, 6),
    "min_facings": (0, 6),
    "stack_limit": (0, 6),
    "brand_share_cap": (0, 100),
    "category_share_cap": (0, 100),
    "eye_level": (0, 100_000),
    "brand_block": (0, 1),
}


class FixtureIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    width_mm: int = Field(ge=400, le=3000)
    height_mm: int = Field(ge=900, le=2600)


class FixtureOut(BaseModel):
    id: int
    name: str
    width_mm: int
    height_mm: int
    status: str


class ShelfIn(BaseModel):
    elevation_mm: int = Field(ge=0)
    depth_mm: int = Field(default=600, ge=80, le=900)
    load_g: int = Field(default=150_000, ge=5_000, le=200_000)


class ShelfPatch(BaseModel):
    elevation_mm: int | None = Field(default=None, ge=0)
    depth_mm: int | None = Field(default=None, ge=80, le=900)
    load_g: int | None = Field(default=None, ge=5_000, le=200_000)


class PlacementIn(BaseModel):
    product_code: str = ""
    product_id: int | None = None
    x_mm: int = Field(default=0, ge=0)
    facings: int = Field(default=1, ge=1, le=6)
    stack: int = Field(default=1, ge=1, le=6)
    orientation: Orientation = "front"


class PlacementPatch(BaseModel):
    x_mm: int | None = Field(default=None, ge=0)
    facings: int | None = Field(default=None, ge=1, le=6)
    stack: int | None = Field(default=None, ge=1, le=6)
    orientation: Orientation | None = None
    locked: bool | None = None


class RuleIn(BaseModel):
    kind: RULE_KIND
    severity: Literal["hard", "soft"] = "soft"
    param: int = Field(default=0, ge=0)
    enabled: bool = True

    @model_validator(mode="after")
    def _param_fits_kind(self) -> RuleIn:
        low, high = PARAM_BOUNDS[self.kind]
        if not low <= self.param <= high:
            raise ValueError(f"{self.kind} param must be {low}..{high}, got {self.param}")
        return self


class RuleOut(RuleIn):
    id: int


class RulePatch(BaseModel):
    severity: Literal["hard", "soft"] | None = None
    param: int | None = Field(default=None, ge=0)
    enabled: bool | None = None


class FindingOut(BaseModel):
    rule_type: str
    severity: str
    message: str
    placement_ids: list[int]


class PlacementOut(BaseModel):
    id: int
    product_id: int
    product_code: str = ""
    x_mm: int
    facings: int
    stack: int
    orientation: str
    locked: bool
    extent_mm: int
    units_deep: int
    total_units: int


class ShelfOut(BaseModel):
    id: int
    elevation_mm: int
    depth_mm: int
    load_g: int
    used_mm: int
    load_used_g: int
    placements: list[PlacementOut]
    findings: list[FindingOut]


class LayoutOut(BaseModel):
    fixture: FixtureOut
    shelves: list[ShelfOut]


class ProductOut(BaseModel):
    code: str
    upc: str
    brand: str
    description: str
    category: str
    format: str
    width_mm: int | None
    height_mm: int | None
    depth_mm: int | None
    weight_g: int | None
    velocity: float | None
    verified: bool
    dim_source: str | None = None


class AutofillIn(BaseModel):
    randomness: float = Field(default=0.0, ge=0.0, le=1.0)
    seed: int | None = None


class ProposalItemOut(BaseModel):
    product_id: int
    code: str
    x_mm: int
    facings: int
    stack: int
    reason: str


class RejectionOut(BaseModel):
    product_id: int
    code: str
    reason: str


class ProposalOut(BaseModel):
    proposal_id: int
    shelf_id: int
    items: list[ProposalItemOut]
    rejected: list[RejectionOut]


class ApplyIn(BaseModel):
    accept: list[str] | None = None


class SkipOut(BaseModel):
    code: str
    reason: str


class ApplyOut(BaseModel):
    applied: int
    skipped: list[SkipOut]
    shelf: ShelfOut


class CatalogueItem(BaseModel):
    id: int
    code: str
    brand: str
    category: str
    description: str
    width_mm: int | None
    height_mm: int | None
    depth_mm: int | None
    weight_g: int | None
    velocity: float | None
    placeable: bool


class CataloguePage(BaseModel):
    total: int
    items: list[CatalogueItem]


class Facets(BaseModel):
    brands: list[str]
    categories: list[str]


class MoveIn(BaseModel):
    before_id: int | None = None
    delta: int | None = None


class SwapIn(BaseModel):
    other_id: int


class MeasurementIn(BaseModel):
    width_mm: int = Field(ge=1, le=10_000)
    height_mm: int = Field(ge=1, le=10_000)
    depth_mm: int = Field(ge=1, le=10_000)
    weight_g: int = Field(ge=1, le=1_000_000)
