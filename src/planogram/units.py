"""Depth as capacity. The only place the depth divisor lives.

Ported from 1.0. Difference: dimensions are `int | None` because 2.0 leaves
them blank until a preset or a measurement fills them. Zero is the signal for
"no usable extent", so a dimless product yields `units_deep == 0` and cannot
be placed.
"""

from __future__ import annotations

from typing import Literal

Orientation = Literal["front", "side", "top_stack"]

EYE_LO_MM = 1100
EYE_HI_MM = 1450


def extent(orientation: str, width_mm: int | None, depth_mm: int | None) -> int:
    """Shelf width consumed by one unit. Zero when the needed dimension is blank."""
    if orientation == "side":
        return depth_mm or 0
    return width_mm or 0


def depth_used(orientation: str, width_mm: int | None, depth_mm: int | None) -> int:
    """Shelf depth consumed by one unit."""
    if orientation == "side":
        return width_mm or 0
    if orientation == "top_stack":
        return 0  # stacked above the shelf line: one deep by definition
    return depth_mm or 0


def units_deep(usable_depth_mm: int, depth_used_mm: int, orientation: str = "front") -> int:
    """Whole units front to back. Zero means too shallow, or depth unknown."""
    if orientation == "top_stack":
        return 1
    if depth_used_mm <= 0:
        return 0
    return usable_depth_mm // depth_used_mm


def total_units(facings: int, deep: int, stack: int) -> int:
    return facings * deep * stack


def placeable(width_mm: int | None, height_mm: int | None, depth_mm: int | None) -> bool:
    """A placement needs all three dimensions before it can occupy space."""
    return bool(width_mm) and bool(height_mm) and bool(depth_mm)


def in_eye_band(elevation_mm: int) -> bool:
    return EYE_LO_MM <= elevation_mm <= EYE_HI_MM


def inch(mm: int) -> str:
    """Display helper: millimetres as inches, one decimal."""
    return f"{mm / 25.4:.1f}in"


def mass(g: int) -> str:
    """Display helper: grams as ounces, pounds once past a pound."""
    if g >= 453.59237:
        return f"{g / 453.59237:.2f}lb"
    return f"{g / 28.349523125:.1f}oz"
