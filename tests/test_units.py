"""Tests for the depth-as-capacity arithmetic."""

from __future__ import annotations

from planogram.units import (
    depth_used,
    extent,
    in_eye_band,
    inch,
    mass,
    placeable,
    total_units,
    units_deep,
)


def test_front_extent_is_width() -> None:
    assert extent("front", 100, 60) == 100


def test_side_extent_is_depth() -> None:
    assert extent("side", 100, 60) == 60


def test_front_depth_used_is_depth() -> None:
    assert depth_used("front", 100, 60) == 60


def test_side_depth_used_is_width() -> None:
    assert depth_used("side", 100, 60) == 100


def test_top_stack_uses_no_depth() -> None:
    assert depth_used("top_stack", 100, 60) == 0
    assert units_deep(600, 0, "top_stack") == 1


def test_units_deep_floors() -> None:
    assert units_deep(600, 60) == 10
    assert units_deep(59, 60) == 0


def test_units_deep_zero_depth_is_zero() -> None:
    assert units_deep(600, 0) == 0


def test_blank_dimensions_yield_zero() -> None:
    assert extent("front", None, 60) == 0
    assert depth_used("front", 100, None) == 0
    assert units_deep(600, depth_used("front", 100, None)) == 0


def test_placeable_needs_all_three() -> None:
    assert placeable(1, 1, 1)
    assert not placeable(None, 1, 1)
    assert not placeable(1, 1, None)


def test_total_units() -> None:
    assert total_units(3, 4, 2) == 24


def test_eye_band_edges() -> None:
    assert in_eye_band(1100)
    assert in_eye_band(1450)
    assert not in_eye_band(1099)


def test_display_helpers() -> None:
    assert inch(25) == "1.0in"
    assert mass(100) == "3.5oz"
    assert mass(500) == "1.10lb"
