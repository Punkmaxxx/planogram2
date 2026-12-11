"""Rule table and evaluator. Rules are data; evaluation is pure.

Ported from 1.0 unchanged in behaviour. Callers build `PlacementView` with the
`extent_mm` they already computed, so the evaluator never does geometry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from planogram.units import in_eye_band, inch, mass

Severity = Literal["hard", "soft"]
RuleType = Literal[
    "max_facings",
    "min_facings",
    "stack_limit",
    "brand_share_cap",
    "category_share_cap",
    "eye_level",
    "brand_block",
]

RULE_TYPES: tuple[RuleType, ...] = (
    "max_facings",
    "min_facings",
    "stack_limit",
    "brand_share_cap",
    "category_share_cap",
    "eye_level",
    "brand_block",
)

DEFAULTS: dict[RuleType, int] = {
    "max_facings": 6,
    "min_facings": 1,
    "stack_limit": 2,
    "brand_share_cap": 60,
    "category_share_cap": 45,
    "eye_level": 20,
    "brand_block": 0,
}

HINTS: dict[RuleType, str] = {
    "max_facings": "cap facings per SKU",
    "min_facings": "floor facings per SKU",
    "stack_limit": "units stacked vertically",
    "brand_share_cap": "% of shelf linear",
    "category_share_cap": "% of shelf linear per category",
    "eye_level": "velocity/wk that must sit at eye level",
    "brand_block": "one contiguous run per brand",
}

DEFAULT_SEVERITY: dict[RuleType, Severity] = {
    "max_facings": "hard",
    "min_facings": "hard",
    "stack_limit": "hard",
    "brand_share_cap": "soft",
    "category_share_cap": "soft",
    "eye_level": "soft",
    "brand_block": "soft",
}


@dataclass(frozen=True, slots=True)
class Rule:
    type: RuleType
    severity: Severity = "soft"
    param: int = 0
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class Finding:
    rule_type: str
    severity: Severity
    message: str
    placement_ids: tuple[int, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class PlacementView:
    id: int
    brand: str
    velocity: float
    facings: int
    stack: int
    x_mm: int
    extent_mm: int
    category: str = ""


def _on(rules: list[Rule], kind: RuleType) -> Rule | None:
    return next((rule for rule in rules if rule.enabled and rule.type == kind), None)


def evaluate(
    *,
    shelf_elevation_mm: int,
    shelf_width_mm: int,
    shelf_load_g: int,
    current_load_g: int,
    placements: list[PlacementView],
    rules: list[Rule],
) -> list[Finding]:
    out: list[Finding] = []

    if current_load_g > shelf_load_g:
        out.append(
            Finding(
                "shelf_overload",
                "hard",
                f"shelf at {inch(shelf_elevation_mm)} overloaded: "
                f"{mass(current_load_g)} over {mass(shelf_load_g)} rating",
            )
        )

    for placement in placements:
        if (rule := _on(rules, "max_facings")) and placement.facings > rule.param:
            out.append(
                Finding(
                    "max_facings",
                    rule.severity,
                    f"{placement.brand} at {placement.facings} facings, cap {rule.param}",
                    (placement.id,),
                )
            )
        if (rule := _on(rules, "min_facings")) and placement.facings < rule.param:
            out.append(
                Finding(
                    "min_facings",
                    rule.severity,
                    f"{placement.brand} at {placement.facings} facings, floor {rule.param}",
                    (placement.id,),
                )
            )
        if (rule := _on(rules, "stack_limit")) and placement.stack > rule.param:
            out.append(
                Finding(
                    "stack_limit",
                    rule.severity,
                    f"{placement.brand} stacked {placement.stack}, cap {rule.param}",
                    (placement.id,),
                )
            )
        if (
            (rule := _on(rules, "eye_level"))
            and placement.velocity >= rule.param
            and not in_eye_band(shelf_elevation_mm)
        ):
            out.append(
                Finding(
                    "eye_level",
                    rule.severity,
                    f"{placement.brand} ({placement.velocity}/wk) at "
                    f"{inch(shelf_elevation_mm)}",
                    (placement.id,),
                )
            )

    if (rule := _on(rules, "brand_block")) and len(placements) > 1:
        runs: dict[str, int] = {}
        last: str | None = None
        for placement in sorted(placements, key=lambda p: p.x_mm):
            if placement.brand != last:
                runs[placement.brand] = runs.get(placement.brand, 0) + 1
            last = placement.brand
        for brand, count in runs.items():
            if count > 1:
                out.append(
                    Finding("brand_block", rule.severity, f"{brand} appears in {count} runs")
                )

    if (rule := _on(rules, "brand_share_cap")) and placements and shelf_width_mm:
        used: dict[str, int] = {}
        for placement in placements:
            used[placement.brand] = used.get(placement.brand, 0) + placement.extent_mm
        for brand, millimetres in used.items():
            pct = millimetres / shelf_width_mm * 100
            if pct > rule.param:
                out.append(
                    Finding(
                        "brand_share_cap",
                        rule.severity,
                        f"{brand} at {pct:.0f}% of shelf, cap {rule.param}%",
                    )
                )

    if (rule := _on(rules, "category_share_cap")) and placements and shelf_width_mm:
        used_category: dict[str, int] = {}
        for placement in placements:
            used_category[placement.category] = (
                used_category.get(placement.category, 0) + placement.extent_mm
            )
        for category, millimetres in used_category.items():
            pct = millimetres / shelf_width_mm * 100
            if pct > rule.param:
                out.append(
                    Finding(
                        "category_share_cap",
                        rule.severity,
                        f"{category} at {pct:.0f}% of shelf, cap {rule.param}%",
                    )
                )

    return out


def has_hard(findings: list[Finding]) -> bool:
    return any(finding.severity == "hard" for finding in findings)


def default_rules() -> list[Rule]:
    return [Rule(kind, DEFAULT_SEVERITY[kind], DEFAULTS[kind], True) for kind in RULE_TYPES]
