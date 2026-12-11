"""Tests for the pure rule evaluator."""

from __future__ import annotations

from planogram.rules import (
    DEFAULT_SEVERITY,
    DEFAULTS,
    RULE_TYPES,
    PlacementView,
    Rule,
    default_rules,
    evaluate,
    has_hard,
)

SHELF: dict[str, int] = {
    "shelf_elevation_mm": 1200,
    "shelf_width_mm": 1000,
    "shelf_load_g": 150_000,
    "current_load_g": 1_000,
}


def view(identifier: int = 1, **overrides: object) -> PlacementView:
    base: dict[str, object] = {
        "id": identifier,
        "brand": "B",
        "velocity": 0.0,
        "facings": 1,
        "stack": 1,
        "x_mm": 0,
        "extent_mm": 100,
        "category": "C",
    }
    base.update(overrides)
    return PlacementView(**base)  # type: ignore[arg-type]


def test_shelf_overload_is_hard() -> None:
    findings = evaluate(**{**SHELF, "current_load_g": 200_000}, placements=[], rules=[])
    assert [finding.rule_type for finding in findings] == ["shelf_overload"]
    assert has_hard(findings)


def test_max_facings_carries_placement_id() -> None:
    rules = [Rule("max_facings", "hard", 2, True)]
    findings = evaluate(**SHELF, placements=[view(7, facings=4)], rules=rules)
    assert [finding.rule_type for finding in findings] == ["max_facings"]
    assert findings[0].placement_ids == (7,)
    assert has_hard(findings)


def test_min_facings() -> None:
    rules = [Rule("min_facings", "hard", 3, True)]
    findings = evaluate(**SHELF, placements=[view(facings=1)], rules=rules)
    assert [finding.rule_type for finding in findings] == ["min_facings"]


def test_stack_limit() -> None:
    rules = [Rule("stack_limit", "hard", 2, True)]
    findings = evaluate(**SHELF, placements=[view(stack=3)], rules=rules)
    assert [finding.rule_type for finding in findings] == ["stack_limit"]


def test_eye_level_out_of_band() -> None:
    rules = [Rule("eye_level", "soft", 20, True)]
    findings = evaluate(
        **{**SHELF, "shelf_elevation_mm": 900},
        placements=[view(velocity=30.0)],
        rules=rules,
    )
    assert [finding.rule_type for finding in findings] == ["eye_level"]
    assert not has_hard(findings)


def test_eye_level_in_band_passes() -> None:
    rules = [Rule("eye_level", "soft", 20, True)]
    findings = evaluate(**SHELF, placements=[view(velocity=30.0)], rules=rules)
    assert findings == []


def test_eye_level_ignores_slow_movers() -> None:
    rules = [Rule("eye_level", "soft", 20, True)]
    findings = evaluate(
        **{**SHELF, "shelf_elevation_mm": 900},
        placements=[view(velocity=1.0)],
        rules=rules,
    )
    assert findings == []


def test_brand_block_counts_runs() -> None:
    rules = [Rule("brand_block", "soft", 0, True)]
    placements = [
        view(1, brand="A", x_mm=0),
        view(2, brand="B", x_mm=100),
        view(3, brand="A", x_mm=200),
    ]
    findings = evaluate(**SHELF, placements=placements, rules=rules)
    assert [finding.rule_type for finding in findings] == ["brand_block"]
    assert "A appears in 2 runs" in findings[0].message


def test_brand_share_cap() -> None:
    rules = [Rule("brand_share_cap", "soft", 60, True)]
    placements = [view(1, x_mm=0, extent_mm=400), view(2, x_mm=400, extent_mm=400)]
    findings = evaluate(**SHELF, placements=placements, rules=rules)
    assert [finding.rule_type for finding in findings] == ["brand_share_cap"]
    assert "80% of shelf" in findings[0].message


def test_category_share_cap() -> None:
    rules = [Rule("category_share_cap", "soft", 45, True)]
    placements = [view(1, x_mm=0, extent_mm=400), view(2, x_mm=400, extent_mm=400)]
    findings = evaluate(**SHELF, placements=placements, rules=rules)
    assert [finding.rule_type for finding in findings] == ["category_share_cap"]


def test_disabled_rule_ignored() -> None:
    rules = [Rule("max_facings", "hard", 1, False)]
    findings = evaluate(**SHELF, placements=[view(facings=5)], rules=rules)
    assert findings == []


def test_default_rules_are_complete_and_severitied() -> None:
    rules = default_rules()
    assert [rule.type for rule in rules] == list(RULE_TYPES)
    assert all(rule.enabled for rule in rules)
    assert all(rule.severity == DEFAULT_SEVERITY[rule.type] for rule in rules)
    assert all(rule.param == DEFAULTS[rule.type] for rule in rules)
