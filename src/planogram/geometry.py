"""Millimetre geometry. Pure, no I/O. Ported verbatim from 1.0."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Span:
    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start < 0 or self.end <= self.start:
            raise ValueError(f"bad span {self.start}..{self.end}")

    @property
    def width(self) -> int:
        return self.end - self.start

    def overlaps(self, other: Span) -> bool:
        return self.start < other.end and self.end > other.start


def is_clear(width: int, occupied: list[Span], x: int, w: int) -> bool:
    """True when [x, x+w) sits inside the fixture and touches nothing."""
    if x < 0 or x + w > width:
        return False
    probe = Span(x, x + w)
    return not any(probe.overlaps(span) for span in occupied)


def nearest_slot(width: int, occupied: list[Span], x: int, w: int) -> int | None:
    """Nearest 5mm x at which the placement fits, preferring the requested side."""
    for delta in range(0, width + 1, 5):
        for candidate in (x - delta, x + delta):
            if is_clear(width, occupied, candidate, w):
                return max(0, candidate)
    return None


def packed_left(occupied: list[Span]) -> int:
    return max((span.end for span in occupied), default=0)
