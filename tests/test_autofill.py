"""Tests for proposal-only auto-fill."""

from __future__ import annotations

from planogram.autofill import Candidate, propose
from planogram.rules import Rule

LIMITS: dict[str, int] = {
    "shelf_width_mm": 1200,
    "shelf_depth_mm": 400,
    "band_mm": 350,
    "load_headroom_g": 19_000,
}


def cand(
    identifier: int,
    brand: str = "Field Day",
    w: int = 75,
    h: int = 110,
    d: int = 75,
    wt: int = 430,
    vel: float = 30.0,
) -> Candidate:
    return Candidate(identifier, f"P{identifier}", brand, w, h, d, wt, vel, 0.2)


def test_respects_max_facings() -> None:
    out = propose(
        existing=[], candidates=[cand(1)], rules=[Rule("max_facings", "hard", 2)], **LIMITS
    )
    assert out.items[0].facings == 2


def test_rejects_too_tall() -> None:
    out = propose(existing=[], candidates=[cand(1, h=400)], rules=[], **LIMITS)
    assert out.rejected[0].reason == "too tall"


def test_rejects_too_deep() -> None:
    out = propose(existing=[], candidates=[cand(1, d=500)], rules=[], **LIMITS)
    assert out.rejected[0].reason == "too deep"


def test_brand_block_orders_brands_together() -> None:
    out = propose(
        existing=[],
        candidates=[cand(1, "A", vel=5), cand(2, "B", vel=40), cand(3, "A", vel=4)],
        rules=[],
        **LIMITS,
    )
    assert [item.product_id for item in out.items] == [2, 1, 3]


def test_load_headroom_stops_placement() -> None:
    out = propose(
        existing=[],
        candidates=[cand(1, wt=5000)],
        rules=[],
        **{**LIMITS, "load_headroom_g": 1000},
    )
    assert out.items == []
    assert "load" in out.rejected[0].reason


def test_share_cap_rejects_second_item_of_brand() -> None:
    out = propose(
        existing=[],
        candidates=[cand(1, w=600), cand(2, w=600), cand(3, "Other")],
        rules=[Rule("brand_share_cap", "soft", 60)],
        **{**LIMITS, "shelf_width_mm": 3000},
    )
    assert [item.product_id for item in out.items] == [1, 3]
    assert "cap" in next(r.reason for r in out.rejected if r.product_id == 2)


def test_share_cap_skipped_for_single_brand_run() -> None:
    out = propose(
        existing=[],
        candidates=[cand(1, w=600), cand(2, w=600)],
        rules=[Rule("brand_share_cap", "soft", 60)],
        **{**LIMITS, "shelf_width_mm": 3000},
    )
    assert [item.product_id for item in out.items] == [1, 2]
    assert out.rejected == []
