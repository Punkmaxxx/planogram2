"""Proposal-only auto-fill. Ranks candidates, lays them left to right, never mutates.

Ported from 1.0. The rejection vocabulary is part of the contract and is
carried unchanged. 2.0 additions: every candidate and rejection carries the
product `code` so the API can address them, and the caller supplies
`stack_max` from formats.csv and filters out dimension-less products.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from planogram.geometry import Span, is_clear
from planogram.rules import Rule
from planogram.units import depth_used, units_deep


@dataclass(frozen=True, slots=True)
class Candidate:
    id: int
    code: str
    brand: str
    width_mm: int
    height_mm: int
    depth_mm: int
    weight_g: int
    velocity: float
    margin: float
    stack_max: int = 1


@dataclass(frozen=True, slots=True)
class ProposedItem:
    product_id: int
    code: str
    x_mm: int
    facings: int
    stack: int
    reason: str


@dataclass(frozen=True, slots=True)
class Rejection:
    product_id: int
    code: str
    reason: str


@dataclass(frozen=True, slots=True)
class Proposal:
    items: list[ProposedItem]
    rejected: list[Rejection]


def _param(rules: list[Rule], kind: str, default: int) -> int:
    for rule in rules:
        if rule.enabled and rule.type == kind:
            return rule.param
    return default


def _wanted_facings(velocity: float) -> int:
    if velocity >= 25:
        return 3
    if velocity >= 15:
        return 2
    return 1


def _min_need(candidate: Candidate, shelf_depth_mm: int) -> int:
    """Grams for one facing, one deep, one high - the smallest useful placement."""
    used = depth_used("front", candidate.width_mm, candidate.depth_mm)
    return candidate.weight_g * max(1, units_deep(shelf_depth_mm, used, "front"))


def _first_fit(occupied: list[Span], shelf_width_mm: int, width: int) -> int | None:
    """Leftmost x where width fits clear of everything, or None."""
    if width > shelf_width_mm:
        return None
    x = 0
    while x + width <= shelf_width_mm:
        if is_clear(shelf_width_mm, occupied, x, width):
            return x
        x += 5
    return None


def _order(
    groups: dict[str, list[Candidate]], randomness: float, rng: random.Random
) -> list[Candidate]:
    """Brands strongest first, then each brand's own block. Jitter shuffles neighbours."""
    best = {brand: max(c.velocity for c in group) for brand, group in groups.items()}

    def jitter() -> float:
        return rng.uniform(-1.0, 1.0) * randomness * 5.0

    def brand_key(brand: str) -> float:
        return -(best[brand] + jitter())

    def candidate_key(candidate: Candidate) -> tuple[float, float, int]:
        return (-(candidate.velocity + jitter()), -candidate.margin, -candidate.weight_g)

    ordered: list[Candidate] = []
    for brand in sorted(groups, key=brand_key):
        ordered += sorted(groups[brand], key=candidate_key)
    return ordered


def propose(
    *,
    shelf_width_mm: int,
    shelf_depth_mm: int,
    band_mm: int,
    load_headroom_g: int,
    existing: list[Span],
    candidates: list[Candidate],
    rules: list[Rule],
    brand_widths: dict[str, int] | None = None,
    randomness: float = 0.0,
    seed: int | None = None,
) -> Proposal:
    randomness = max(0.0, min(1.0, randomness))
    rng = random.Random(seed)

    max_f = _param(rules, "max_facings", 6)
    min_f = _param(rules, "min_facings", 1)
    stack_cap = _param(rules, "stack_limit", 2)
    share_cap = _param(rules, "brand_share_cap", 100)

    groups: dict[str, list[Candidate]] = {}
    for candidate in candidates:
        groups.setdefault(candidate.brand, []).append(candidate)
    ordered = _order(groups, randomness, rng)

    items: list[ProposedItem] = []
    rejected: list[Rejection] = []
    occupied = list(existing)
    remaining = load_headroom_g
    # a part-full shelf counts toward the cap: seed with existing widths
    brand_used: dict[str, int] = dict(brand_widths or {})

    for index, candidate in enumerate(ordered):
        if candidate.height_mm > band_mm:
            rejected.append(Rejection(candidate.id, candidate.code, "too tall"))
            continue
        if candidate.depth_mm > shelf_depth_mm:
            rejected.append(Rejection(candidate.id, candidate.code, "too deep"))
            continue

        used_pct = (
            brand_used.get(candidate.brand, 0) / shelf_width_mm * 100 if shelf_width_mm else 0
        )
        if len(groups) > 1 and used_pct >= share_cap:
            rejected.append(
                Rejection(candidate.id, candidate.code, f"{candidate.brand} at {share_cap}% cap")
            )
            continue

        if randomness and rng.random() < randomness * 0.15:
            rejected.append(Rejection(candidate.id, candidate.code, "skipped"))
            continue

        per_unit = _min_need(candidate, shelf_depth_mm)
        stack = min(stack_cap, max(1, candidate.stack_max), max(1, band_mm // candidate.height_mm))

        facings = min(_wanted_facings(candidate.velocity), max_f)
        if randomness and rng.random() < randomness * 0.6:
            facings = min(max_f, max(min_f, facings + rng.choice((-1, 1))))

        # keep one facing's worth of load free for every viable SKU still to come,
        # so an early fast mover cannot consume the shelf and starve the rest.
        reserve = 0
        for other in ordered[index + 1 :]:
            if other.height_mm <= band_mm and other.depth_mm <= shelf_depth_mm:
                reserve += _min_need(other, shelf_depth_mm)
        # a shelf holds a fraction of the catalogue; reserving for every SKU
        # still to come drives the budget negative and nothing gets placed.
        reserve = min(reserve, int(load_headroom_g * 0.6))
        budget = remaining - reserve

        # breadth beats depth: shed stack before facings
        x: int | None = None
        for stack_try in range(stack, 0, -1):
            for facings_try in range(facings, min_f - 1, -1):
                spot = _first_fit(occupied, shelf_width_mm, candidate.width_mm * facings_try)
                if spot is not None and per_unit * facings_try * stack_try <= budget:
                    x, facings, stack = spot, facings_try, stack_try
                    break
            if x is not None:
                break

        if x is None:
            rejected.append(Rejection(candidate.id, candidate.code, "no width or load headroom"))
            continue

        width = candidate.width_mm * facings
        items.append(
            ProposedItem(
                candidate.id,
                candidate.code,
                x,
                facings,
                stack,
                f"{candidate.velocity:.0f}/wk · {facings}f × {stack} high",
            )
        )
        occupied.append(Span(x, x + width))
        brand_used[candidate.brand] = brand_used.get(candidate.brand, 0) + width
        remaining -= per_unit * facings * stack

    return Proposal(items, rejected)
