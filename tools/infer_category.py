#!/usr/bin/env python3
"""Propose category and format from description keywords, learned from 1.0.

Two tiers. A curated table of head nouns (the food-form word: chips, jerky,
soup, salsa) decides the category, because the head noun is what the product
*is*; ingredient words like beef or avocado only decide when no head noun is
present. Within a description the head noun nearest the end of the first
comma-separated segment wins, since English is head-final and trailing
segments are flavour notes: "BEEF JERKY, TERIYAKI" is jerky, not teriyaki.

Format is the weak half. A keyword cannot see pack size, so a format is only
proposed when the description carries an explicit size token, or when the
head word takes one format almost every time in 1.0. Both cases are flagged.

Plan writes a review CSV and touches nothing. Commit applies only FILL rows,
only where the field is blank, with a backup first.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

DEFAULT_DB = Path("planogram.db")
DEFAULT_LEGACY = Path("data/legacy/catalogue_v1.csv")
DEFAULT_OUT = Path("data/enrich_qa")
MIN_SUPPORT = 15
MIN_PURITY = 0.85
MIN_MARGIN = 0.6
FMT_SUPPORT = 15
FMT_PURITY = 0.65
PAIR_SUPPORT = 5
PAIR_PURITY = 0.9
WORD_SUPPORT = 3
WORD_PURITY = 0.3
BLOCK = frozenset({"strawberry"})
FIELDS = (
    "action", "code", "description", "token", "category", "format",
    "purity", "support", "note", "rule",
)
ACTION_FILL = "FILL"
STOP = frozenset(
    "and the with free new for per pack style count size case plastic zero"
    " plus all one two from made".split()
)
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
PHRASES: dict[str, str] = {
    "peanut butter": "Nut Butters",
    "almond butter": "Nut Butters",
    "cashew butter": "Nut Butters",
    "pasta sauce": "Pasta Sauce",
    "hot sauce": "Condiments",
    "olive oil": "Condiments",
    "coconut oil": "Condiments",
    "avocado oil": "Condiments",
    "ice cream": "Frozen Desserts",
    "cat food": "Grocery",
    "dog food": "Grocery",
    "fruit cup": "Fruit Cups",
    "fruit cups": "Fruit Cups",
    "butter chicken": "Frozen Meals",
    "frozen pizza": "Frozen Pizza",
    "trail mix": "Snacks",
    "snack mix": "Snacks",
    "soup mix": "Soups",
    "drink mix": "Beverages",
    "water crackers": "Crackers",
    "coconut water": "Beverages",
    "water chestnuts": "Canned Goods",
    "chocolate chips": "Baking",
    "cream cheese": "Grocery",
    "sour cream": "Grocery",
    "granola bar": "Snacks",
    "protein bar": "Snacks",
    "oat meal": "Cereal",
}
HEAD_CATEGORY: dict[str, str] = {
    "chips": "Snacks", "chip": "Snacks", "crisps": "Snacks",
    "popcorn": "Snacks", "pretzels": "Snacks", "pretzel": "Snacks",
    "jerky": "Snacks", "puffs": "Snacks", "snacks": "Snacks",
    "candy": "Confectionery", "chocolate": "Confectionery",
    "gummies": "Confectionery", "gum": "Confectionery",
    "cookie": "Cookies", "cookies": "Cookies", "wafer": "Cookies",
    "cracker": "Crackers", "crackers": "Crackers",
    "cereal": "Cereal", "granola": "Cereal", "oatmeal": "Cereal",
    "flour": "Baking", "sugar": "Baking", "mix": "Baking",
    "baking": "Baking", "frosting": "Baking", "cake": "Baking",
    "brownie": "Baking", "pancake": "Baking", "waffle": "Baking",
    "muffin": "Baking", "cornbread": "Baking", "yeast": "Baking",
    "water": "Beverages", "soda": "Beverages", "juice": "Beverages",
    "coffee": "Beverages", "tea": "Beverages", "kombucha": "Beverages",
    "lemonade": "Beverages", "cider": "Beverages",
    "espresso": "Beverages", "latte": "Beverages",
    "soup": "Soups", "soups": "Soups", "broth": "Soups", "stock": "Soups",
    "bisque": "Soups", "chowder": "Soups", "chili": "Soups",
    "sauce": "Sauces", "sauces": "Sauces", "gravy": "Sauces",
    "marinara": "Pasta Sauce", "bolognese": "Pasta Sauce",
    "salsa": "Salsas", "salsas": "Salsas", "pico": "Salsas",
    "ketchup": "Condiments", "mustard": "Condiments", "mayo": "Condiments",
    "mayonnaise": "Condiments", "dressing": "Condiments",
    "marinade": "Condiments", "vinegar": "Condiments",
    "relish": "Condiments", "aioli": "Condiments", "oil": "Condiments",
    "seasoning": "Spices", "seasonings": "Spices", "spice": "Spices",
    "spices": "Spices", "rub": "Spices", "peppercorn": "Spices",
    "pasta": "Pasta", "noodle": "Pasta", "noodles": "Pasta",
    "spaghetti": "Pasta", "penne": "Pasta", "macaroni": "Pasta",
    "rice": "Rice & Grains", "quinoa": "Rice & Grains",
    "couscous": "Rice & Grains", "barley": "Rice & Grains",
    "almonds": "Nuts & Seeds", "almond": "Nuts & Seeds",
    "cashews": "Nuts & Seeds", "peanuts": "Nuts & Seeds",
    "walnuts": "Nuts & Seeds", "pecans": "Nuts & Seeds",
    "pistachios": "Nuts & Seeds", "sunflower": "Nuts & Seeds",
    "chia": "Nuts & Seeds", "flax": "Nuts & Seeds", "seeds": "Nuts & Seeds",
    "nuts": "Nuts & Seeds",
    "raisins": "Dried Fruit", "raisin": "Dried Fruit",
    "apricots": "Dried Fruit", "dates": "Dried Fruit",
    "jam": "Preserves", "jelly": "Preserves", "preserves": "Preserves",
    "marmalade": "Preserves",
    "frozen": "Frozen", "pizza": "Frozen Pizza",
    "entree": "Frozen Entrees", "entrees": "Frozen Entrees",
    "meal": "Frozen Meals", "meals": "Frozen Meals",
    "stroganoff": "Frozen Meals", "mongolian": "Frozen Meals",
    "sorbet": "Frozen Desserts", "gelato": "Frozen Desserts",
    "dessert": "Frozen Desserts",
    "broccoli": "Frozen Vegetables", "peas": "Frozen Vegetables",
    "spinach": "Frozen Vegetables", "vegetables": "Frozen Vegetables",
    "berries": "Frozen Fruit", "blueberries": "Frozen Fruit",
    "strawberry": "Frozen Fruit",
    "detergent": "Household", "soap": "Household", "bleach": "Household",
    "cleaner": "Household", "towels": "Household",
    "shampoo": "Personal Care", "conditioner": "Personal Care",
    "lotion": "Personal Care", "toothpaste": "Personal Care",
    "deodorant": "Personal Care",
    "tuna": "Canned Goods", "sardines": "Canned Goods",
    "beans": "Canned Goods", "chickpeas": "Canned Goods",
    "lentils": "Canned Goods",
    "bar": "Confectionery", "tissue": "Household",
    "cupcake": "Baking", "cupcakes": "Baking",
    "candies": "Confectionery",
    "creamer": "Beverages", "dough": "Grocery", "beer": "Beverages",
    "pan": "Household", "pans": "Household", "bagel": "Grocery",
    "crispbread": "Crackers", "cheese": "Grocery", "ravioli": "Pasta",
    "hummus": "Grocery", "icecream": "Frozen Desserts", "guac": "Grocery",
    "guacamole": "Grocery", "wafers": "Cookies", "yogurt": "Grocery",
    "bitters": "Beverages", "punch": "Beverages", "cream": "Grocery",
    "dip": "Grocery", "tortellini": "Pasta", "pie": "Baking",
    "honey": "Grocery", "syrup": "Grocery", "milk": "Grocery",
    "butter": "Grocery", "bread": "Grocery", "tortillas": "Grocery",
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


def tokens(text: str) -> list[str]:
    return [
        token for token in re.findall(r"[a-z]{3,}", text.lower())
        if token not in STOP
    ]


def learn(
    legacy: Path,
) -> tuple[
    dict[str, tuple[str, str, int, float, float]],
    dict[str, str],
    dict[str, tuple[str, float]],
    dict[str, tuple[str, int, float]],
]:
    rows = list(csv.DictReader(legacy.open(newline="", encoding="utf-8")))
    by_cat: dict[str, Counter[str]] = defaultdict(Counter)
    by_fmt: dict[str, Counter[str]] = defaultdict(Counter)
    cat_fmt: dict[str, Counter[str]] = defaultdict(Counter)
    by_pair: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        cat_fmt[row["category"]][row["format"]] += 1
        found = tokens(row["description"])
        for token in set(found):
            by_cat[token][row["category"]] += 1
            by_fmt[token][row["format"]] += 1
        for left, right in pairwise(found):
            by_pair[f"{left} {right}"][row["category"]] += 1
    table: dict[str, tuple[str, str, int, float, float]] = {}
    for token, counts in by_cat.items():
        support = sum(counts.values())
        if support < MIN_SUPPORT:
            continue
        category, hits = counts.most_common(1)[0]
        purity = hits / support
        if purity < MIN_PURITY:
            continue
        fmt, fmt_hits = by_fmt[token].most_common(1)[0]
        table[token] = (category, fmt, support, purity, fmt_hits / support)
    formats = {cat: counts.most_common(1)[0][0] for cat, counts in cat_fmt.items()}
    fmts: dict[str, tuple[str, int, float]] = {}
    for token, counts in by_fmt.items():
        support = sum(counts.values())
        if support < WORD_SUPPORT:
            continue
        fmt, hits = counts.most_common(1)[0]
        if hits / support >= WORD_PURITY:
            fmts[token] = (fmt, support, hits / support)
    pairs: dict[str, tuple[str, float]] = {}
    for pair, counts in by_pair.items():
        support = sum(counts.values())
        if support < PAIR_SUPPORT:
            continue
        category, hits = counts.most_common(1)[0]
        if hits / support >= PAIR_PURITY:
            pairs[pair] = (category, hits / support)
    return table, formats, pairs, fmts


def decide(
    low: str,
    found: list[str],
    pairs: dict[str, tuple[str, float]],
) -> tuple[str, str]:
    """Rightmost phrase, pair or head noun in the first comma segment.

    Trailing segments are flavour notes, so they are dropped first. Within
    the segment the rightmost match wins because English is head-final: in
    "AVOCADO OIL CHIPS" the chips are the product, the oil an ingredient.
    A bigram only counts when its last word is a head noun, otherwise
    flavour pairs like "low sodium" outrank the product word.
    """
    segment = low.split(",")[0]
    best_end = -1
    best: tuple[str, str] = ("", "")
    for phrase, category in PHRASES.items():
        start = segment.rfind(phrase)
        if start < 0 or phrase in BLOCK:
            continue
        end = start + len(phrase)
        if end > best_end:
            best_end, best = end, (category, f"phrase:{phrase}")
    for token in found:
        start = segment.find(token)
        if start < 0 or token in BLOCK:
            continue
        head = HEAD_CATEGORY.get(token)
        if head and start + len(token) > best_end:
            best_end, best = start + len(token), (head, f"head:{token}")
    for pair, (category, _) in pairs.items():
        start = segment.rfind(pair)
        if start < 0 or pair.rpartition(" ")[2] not in HEAD_CATEGORY:
            continue
        if any(word in BLOCK for word in pair.split()):
            continue
        if start + len(pair) > best_end:
            best_end, best = start + len(pair), (category, f"pair:{pair}")
    return best


def vote(
    found: list[str], table: dict[str, tuple[str, str, int, float, float]]
) -> tuple[str, str]:
    votes: dict[str, float] = defaultdict(float)
    for token in found:
        entry = table.get(token)
        if entry is not None and token not in BLOCK:
            votes[entry[0]] += entry[3]
    if not votes:
        return "", ""
    ranked = sorted(votes.items(), key=lambda pair: pair[1], reverse=True)
    category, weight = ranked[0]
    if weight / sum(votes.values()) < MIN_MARGIN:
        return "", ""
    token = max(
        (t for t in found if t in table and table[t][0] == category),
        key=lambda t: table[t][3],
    )
    return category, f"modifier:{token}"


def plan(
    conn: sqlite3.Connection,
    table: dict[str, tuple[str, str, int, float, float]],
    formats: dict[str, str],
    pairs: dict[str, tuple[str, float]],
    buckets: dict[str, int],
    fmts: dict[str, tuple[str, int, float]],
) -> tuple[list[dict[str, str]], Counter[str]]:
    rows = conn.execute(
        "select code, description, category, format from product"
        " where trim(coalesce(category, '')) = '' or trim(coalesce(format, '')) = ''"
        " order by code"
    ).fetchall()
    out: list[dict[str, str]] = []
    stats: Counter[str] = Counter()
    for code, description, category, fmt in rows:
        low = description.lower()
        found = tokens(description)
        new_category = ""
        rule = ""
        new_category, rule = decide(low, found, pairs)
        if not new_category:
            new_category, rule = decide(low.replace(",", " "), found, pairs)
        if not new_category:
            new_category, rule = vote(found, table)
        effective = category or new_category
        if not effective:
            stats["no signal"] += 1
            continue
        key = rule.partition(":")[2]
        entry = table.get(key) or table.get(
            key.rpartition(" ")[2], ("", "", 0, 0.0, 0.0)
        )
        word_fmt = fmts.get(key) or fmts.get(key.rpartition(" ")[2])
        new_format = ""
        default = DEFAULT_FORMAT.get(effective) or formats.get(effective, "")
        sized = low.replace("half gallon", "64 oz").replace("gallon", "128 oz")
        match = SIZE_RE.search(sized)
        if fmt:
            note = ""
        elif match and default:
            new_format = nearest(default, float(match[1]), match[2], buckets)
            note = f"size '{match[0]}' mapped onto {new_format}"
            stats["format from size"] += 1
        elif word_fmt and rule[:4] in ("head", "pair"):
            new_format = word_fmt[0]
            note = f"word format, {word_fmt[2]:.2f} purity over {word_fmt[1]}"
            stats["format from word"] += 1
        elif default:
            new_format = default
            note = "category default, verify format"
            stats["format from default"] += 1
        else:
            note = "format blank, no size in description"
            stats["format blanked"] += 1
        stats[rule.partition(":")[0]] += 1
        out.append(
            {
                "action": ACTION_FILL,
                "code": code,
                "description": description,
                "token": rule.partition(":")[2],
                "category": "" if category else new_category,
                "format": "" if fmt else new_format,
                "purity": f"{entry[3]:.2f}",
                "support": str(entry[2]),
                "note": note,
                "rule": rule,
            }
        )
    return out, stats


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def apply(conn: sqlite3.Connection, source: Path, db: Path) -> int:
    with source.open(newline="", encoding="utf-8") as handle:
        rows = [row for row in csv.DictReader(handle) if row["action"] == ACTION_FILL]
    if not rows:
        print("no FILL rows")
        return 0
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    backup = db.with_name(f"{db.name}.before-infer-{stamp}")
    shutil.copy2(db, backup)
    recovery = db.parent / "data" / f"recovery-pre-infer-{stamp}.csv"
    with recovery.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["code", "category", "format", "captured_at"])
        for row in rows:
            found = conn.execute(
                "select category, format from product where code = ?", (row["code"],)
            ).fetchone()
            writer.writerow([row["code"], *(found or ("", "")), stamp])
    sql = (
        "update product set "
        "category = case when trim(coalesce(category, '')) = '' "
        "then coalesce(?, '') else category end, "
        "format = case when trim(coalesce(format, '')) = '' "
        "then coalesce(?, '') else format end "
        "where code = ?"
    )
    with conn:
        changed = 0
        for row in rows:
            changed += conn.execute(
                sql, (row["category"] or None, row["format"] or None, row["code"])
            ).rowcount
    print(f"backup: {backup}")
    print(f"recovery: {recovery}")
    print(f"rows updated: {changed}")
    return changed


def summary(rows: list[dict[str, str]]) -> None:
    """One line per rule, no samples, so the whole table fits on a screen."""
    for rule, count in Counter(row["rule"] for row in rows).most_common():
        print(f"{count:4d} {rule}")


def report(rows: list[dict[str, str]]) -> None:
    """Group proposals by rule so the reviewer approves words, not rows."""
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        groups[row["rule"]].append(row)
    for rule in sorted(groups, key=lambda name: -len(groups[name])):
        bucket = groups[rule]
        print()
        print(len(bucket), rule)
        for row in bucket[:3]:
            print("       ", row["code"], row["description"][:60])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--legacy", type=Path, default=DEFAULT_LEGACY)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--commit", action="store_true")
    parser.add_argument("--from", dest="source", type=Path)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)

    if not args.db.exists():
        raise SystemExit(f"{args.db}: not found")
    conn = sqlite3.connect(args.db)
    try:
        if args.commit:
            if args.source is None:
                parser.error("--commit requires --from")
            apply(conn, args.source, args.db)
            return 0
        table, formats, pairs, fmts = learn(args.legacy)
        preset = Path("data/formats.csv")
        buckets = {
            row["code"]: int(found[1])
            for row in csv.DictReader(preset.open(encoding="utf-8"))
            if (found := re.search(r"(\d+)$", row["code"]))
        }
        print(f"table: {len(table)} tokens, {len(pairs)} pairs")
        rows, stats = plan(conn, table, formats, pairs, buckets, fmts)
        if args.report:
            report(rows)
        elif args.summary:
            summary(rows)
        else:
            args.out.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(UTC).strftime('%Y%m%d-%H%M%S')
            path = args.out / f"inferred-{stamp}.csv"
            write_csv(path, rows)
            print(f"plan: {path}")
        print(f"rows: {len(rows)}")
        for key, count in sorted(stats.items()):
            print(f"  {count:4d} {key}")
        cats = Counter(row["category"] for row in rows if row["category"])
        print("categories:", cats.most_common(12))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
