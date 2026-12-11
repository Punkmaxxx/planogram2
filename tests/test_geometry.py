"""Tests for the pure millimetre geometry."""

from __future__ import annotations

import pytest

from planogram.geometry import Span, is_clear, nearest_slot, packed_left


def test_span_width() -> None:
    assert Span(10, 30).width == 20


def test_span_rejects_empty_and_negative() -> None:
    with pytest.raises(ValueError):
        Span(10, 10)
    with pytest.raises(ValueError):
        Span(-1, 10)


def test_overlap() -> None:
    assert Span(0, 10).overlaps(Span(5, 15))
    assert not Span(0, 10).overlaps(Span(10, 20))


def test_is_clear_inside_and_outside() -> None:
    assert is_clear(100, [], 0, 10)
    assert is_clear(100, [Span(20, 30)], 0, 10)
    assert not is_clear(100, [Span(5, 15)], 0, 10)
    assert not is_clear(100, [], 95, 10)
    assert not is_clear(100, [], -5, 10)


def test_is_clear_touching_is_clear() -> None:
    assert is_clear(100, [Span(10, 20)], 0, 10)


def test_nearest_slot_prefers_requested_side() -> None:
    assert nearest_slot(100, [Span(0, 10)], 10, 10) == 10


def test_nearest_slot_finds_earliest_gap() -> None:
    assert nearest_slot(100, [Span(10, 20)], 10, 10) == 0


def test_nearest_slot_none_when_full() -> None:
    assert nearest_slot(20, [Span(0, 20)], 0, 10) is None


def test_packed_left() -> None:
    assert packed_left([]) == 0
    assert packed_left([Span(0, 10), Span(10, 25)]) == 25
