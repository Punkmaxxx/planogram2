"""Pack-size tables shared by the format inference tools.

Format codes carry their size as a numeric suffix in ounces, except flour
and bulk codes which are pounds. `nearest` maps a parsed size onto the
closest bucket in a code's family so "24 oz" resolves to a real format
instead of a category default.
"""

from __future__ import annotations

import re

SIZE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(fl\.?\s*oz|oz|ml|kg|lbs|lb|g|l|ct|pk|pack"
    r"|count|gal|qt|pt)\b"
)
UNIT_OZ = {
    "oz": 1.0, "fl oz": 1.0, "fl. oz": 1.0, "ml": 1 / 29.5735,
    "l": 33.814, "gal": 128.0, "qt": 32.0, "pt": 16.0,
}
UNIT_LB = {"lb": 1.0, "lbs": 1.0, "g": 1 / 453.6, "kg": 2.2046}
DEFAULT_FORMAT: dict[str, str] = {
    "Grocery": "box12", "Beverages": "bottle17", "Snacks": "bagChip5",
    "Confectionery": "bag7", "Baking": "box14", "Condiments": "bottle8",
    "Pasta": "box12", "Cookies": "boxCookie", "Soups": "cartonSoup",
    "Sauces": "jar16", "Frozen Desserts": "tub12",
    "Nuts & Seeds": "pouch8", "Canned Goods": "can15", "Frozen": "fbag12",
    "Frozen Meals": "fbox10", "Frozen Entrees": "fbox12",
    "Frozen Vegetables": "fveg12", "Frozen Fruit": "fbag12",
    "Frozen Pizza": "fbox10", "Cereal": "cereal12",
    "Crackers": "boxCracker", "Dried Fruit": "pouch6",
    "Preserves": "jar8", "Rice & Grains": "bag7", "Spices": "spice",
    "Household": "box12", "Personal Care": "bottle8", "Salsas": "jar16",
    "Nut Butters": "jar12", "Fruit Cups": "cup4", "Pasta Sauce": "jar24",
    "Grills": "box16", "Spacer": "gap1",
}


def nearest(
    default: str, qty: float, unit: str, buckets: dict[str, int]
) -> str:
    """Closest size bucket in the default code's family, by unit."""
    family = re.sub(r"\d+$", "", default)
    cands = [
        (code, size) for code, size in buckets.items()
        if re.sub(r"\d+$", "", code) == family
    ]
    if not cands:
        return default
    scale = UNIT_LB if family.startswith(("flour", "bagBulk")) else UNIT_OZ
    factor = scale.get(unit)
    if factor is None:
        return default
    target = qty * factor
    return min(cands, key=lambda pair: abs(pair[1] - target))[0]
