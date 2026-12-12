#!/usr/bin/env python3
"""Propose category and pack size from Open Food Facts, keyed on GTIN.

Only blank-category rows with a 12-14 digit GTIN are looked up. Category
comes from OFF taxonomy tags, size from product_quantity, format from that
size via planogram.pack.nearest. Responses cache per GTIN.

Plan writes a review CSV. Commit applies only FILL rows, only where blank.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from planogram.pack import DEFAULT_FORMAT, SIZE_RE, nearest

DEFAULT_DB = Path("planogram.db")
DEFAULT_CACHE = Path("data/upc_cache")
DEFAULT_OUT = Path("data/enrich_qa")
API = "https://world.openfoodfacts.org/api/v2/product/{}.json"
UA = "planogram2/0.1 (internal shelving project)"
FIELDS = ("action", "code", "upc", "description", "off_name", "off_tags",
          "category", "quantity", "format", "note")
ACTION_FILL = "FILL"
TAGS: dict[str, str] = {
    "waters": "Beverages", "sodas": "Beverages", "juices": "Beverages",
    "coffees": "Beverages", "teas": "Beverages", "kombuchas": "Beverages",
    "snacks": "Snacks", "crisps": "Snacks", "popcorns": "Snacks",
    "jerky": "Snacks", "biscuits": "Cookies", "cookies": "Cookies",
    "crackers": "Crackers", "chocolates": "Confectionery",
    "confectioneries": "Confectionery", "candies": "Confectionery",
    "cheeses": "Grocery", "milks": "Grocery", "yogurts": "Grocery",
    "breads": "Grocery", "peanut-butters": "Nut Butters",
    "oils": "Condiments", "vinegars": "Condiments", "sauces": "Sauces",
    "salsas": "Salsas", "soups": "Soups", "broths": "Soups",
    "pastas": "Pasta", "noodles": "Pasta", "rices": "Rice & Grains",
    "cereals": "Cereal", "granolas": "Cereal", "flours": "Baking",
    "sugars": "Baking", "nuts": "Nuts & Seeds", "seeds": "Nuts & Seeds",
    "dried-fruits": "Dried Fruit", "jams": "Preserves",
    "preserves": "Preserves", "honeys": "Preserves",
    "frozen-meals": "Frozen Meals", "prepared-meals": "Frozen Meals",
    "pizzas": "Frozen Pizza", "frozen-foods": "Frozen",
    "spices": "Spices", "seasonings": "Spices", "household": "Household",
    "personal-care": "Personal Care", "canned": "Canned Goods",
    "biscuits-and-cakes": "Cookies",
    "biscuits-and-crackers": "Crackers",
    "sweet-snacks": "Confectionery",
    "crisps-and-fries": "Snacks",
    "salty-snacks": "Snacks",
    "cakes": "Baking",
    "beverages-and-beverages-preparations": "Beverages",
    "beverages": "Beverages",
    "non-alcoholic-beverages": "Beverages",
    "plant-based-beverages": "Beverages",
    "carbonated-drinks": "Beverages",
    "soft-drinks": "Beverages",
    "fruit-soft-drinks": "Beverages",
    "sweetened-beverages": "Beverages",
    "fruit-based-beverages": "Beverages",
    "carbonated-fruit-soft-drink": "Beverages",
    "meals": "Frozen Meals",
    "meals-with-meat": "Frozen Meals",
    "poultry-meals": "Frozen Meals",
    "meals-with-chicken": "Frozen Meals",
    "meats-and-their-products": "Grocery",
    "prepared-meats": "Grocery",
    "meats": "Grocery",
    "seafood": "Grocery",
    "eggs-and-their-products": "Grocery",
    "eggs": "Grocery",
    "dietary-supplements": "Grocery",
    "bodybuilding-supplements": "Grocery",
    "vitamin-supplements": "Grocery",
    "vegetables-based-foods": "Grocery",
    "vegetables": "Grocery",
    "dried-products": "Grocery",
    "seaweed-products": "Grocery",
    "salts": "Spices",
    "condiments": "Condiments",
    "beverages-and-beverages-preparations": "Beverages",
    "beverages": "Beverages",
    "non-alcoholic-beverages": "Beverages",
    "plant-based-beverages": "Beverages",
    "carbonated-drinks": "Beverages",
    "soft-drinks": "Beverages",
    "fruit-soft-drinks": "Beverages",
    "sweetened-beverages": "Beverages",
    "fruit-based-beverages": "Beverages",
    "carbonated-fruit-soft-drink": "Beverages",
    "meals": "Frozen Meals",
    "meals-with-meat": "Frozen Meals",
    "poultry-meals": "Frozen Meals",
    "meals-with-chicken": "Frozen Meals",
    "meats-and-their-products": "Grocery",
    "prepared-meats": "Grocery",
    "meats": "Grocery",
    "seafood": "Grocery",
    "eggs-and-their-products": "Grocery",
    "eggs": "Grocery",
    "dietary-supplements": "Grocery",
    "bodybuilding-supplements": "Grocery",
    "vitamin-supplements": "Grocery",
    "vegetables-based-foods": "Grocery",
    "vegetables": "Grocery",
    "dried-products": "Grocery",
    "seaweed-products": "Grocery",
    "salts": "Spices",
    "condiments": "Condiments",
    "plant-based-foods-and-beverages": "Grocery",
    "plant-based-foods": "Grocery",
    "fruits-and-vegetables-based-foods": "Grocery",
    "vegetable-based-foods-and-beverages": "Grocery",
    "fruit-based-foods-and-beverages": "Grocery",
    "farming-products": "Grocery",
    "baby-foods": "Grocery",
    "dried-products-to-be-rehydrated": "Grocery",
    "seaweeds-and-their-products": "Grocery",
    "non-alcoholic-cocktail": "Beverages",
    "plant-based-foods-and-beverages": "Grocery",
    "plant-based-foods": "Grocery",
    "fruits-and-vegetables-based-foods": "Grocery",
    "vegetable-based-foods-and-beverages": "Grocery",
    "fruit-based-foods-and-beverages": "Grocery",
    "farming-products": "Grocery",
    "baby-foods": "Grocery",
    "dried-products-to-be-rehydrated": "Grocery",
    "seaweeds-and-their-products": "Grocery",
    "non-alcoholic-cocktail": "Beverages",
}
OZ_PER = {"g": 1 / 28.3495, "kg": 35.274, "ml": 1 / 29.5735, "l": 33.814,
          "oz": 1.0, "lb": 16.0}


def category_for(tags: list[str]) -> str:
    """Most specific mapping wins; OFF lists general tags first."""
    best_score = 0
    best = ""
    for tag in tags:
        name = tag.partition(":")[2]
        if name in TAGS:
            if 100 + len(name) > best_score:
                best_score, best = 100 + len(name), TAGS[name]
            continue
        for part in name.split("-"):
            if part in TAGS and len(part) > best_score:
                best_score, best = len(part), TAGS[part]
    return best

def fetch(upc: str, cache: Path) -> dict[str, Any] | None:
    path = cache / f"{upc}.json"
    if path.exists():
        cached: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return cached
    request = urllib.request.Request(API.format(upc), headers={"User-Agent": UA})
    body: dict[str, Any] | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                body = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as error:
            if error.code == 404:
                cache.mkdir(parents=True, exist_ok=True)
                path.write_text('{"status": 0}', encoding="utf-8")
                return {"status": 0}
            if error.code != 429:
                print(f"  {upc}: {error}", file=sys.stderr)
                return None
            wait = error.headers.get("Retry-After")
            delay = float(wait) if wait and wait.isdigit() else 5 * (attempt + 1)
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError) as error:
            print(f"  {upc}: {error}", file=sys.stderr)
            return None
    if body is None:
        print(f"  {upc}: still rate limited", file=sys.stderr)
        return None
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body), encoding="utf-8")
    return body


def size_of(product: dict[str, Any]) -> tuple[float, str] | None:
    raw = product.get("product_quantity")
    unit = (product.get("product_quantity_unit") or "").lower()
    if raw and unit in OZ_PER:
        try:
            return float(raw), unit
        except (TypeError, ValueError):
            pass
    match = SIZE_RE.search((product.get("quantity") or "").lower())
    if match:
        return float(match[1]), match[2]
    return None


def plan(
    conn: sqlite3.Connection,
    cache: Path,
    buckets: dict[str, int],
    limit: int,
    offset: int,
    delay: float,
) -> tuple[list[dict[str, str]], Counter[str]]:
    rows = conn.execute(
        "select code, upc, description, category, format from product"
        " where trim(coalesce(category, '')) = ''"
        " and length(trim(coalesce(upc, ''))) between 12 and 14"
        " order by code"
    ).fetchall()
    out: list[dict[str, str]] = []
    stats: Counter[str] = Counter()
    for index, (code, upc, description, category, fmt) in enumerate(rows[offset : offset + limit]):
        hit = (cache / f"{upc.strip()}.json").exists()
        body = fetch(upc.strip(), cache)
        if not hit and index + 1 < limit:
            time.sleep(delay)
        if not body or body.get("status") != 1:
            stats["not found"] += 1
            continue
        product = body.get("product") or {}
        new_category = category_for(product.get("categories_tags") or [])
        if not new_category:
            new_category = "Grocery"
            stats["grocery fallback"] += 1
        effective = category or new_category
        new_format = ""
        note = ""
        size = size_of(product)
        if size and not fmt:
            oz = size[0] * OZ_PER[size[1]]
            new_format = nearest(DEFAULT_FORMAT.get(effective, ""), oz, "oz", buckets)
            note = f"OFF size {size[0]:g}{size[1]}"
            stats["format from size"] += 1
        else:
            stats["no size"] += 1
        stats["matched"] += 1
        out.append(
            {
                "action": ACTION_FILL, "code": code, "upc": upc.strip(),
                "description": description,
                "off_name": product.get("product_name") or "",
                "off_tags": "|".join((product.get("categories_tags") or [])[:4]),
                "category": "" if category else new_category,
                "quantity": product.get("quantity") or "",
                "format": "" if fmt else new_format, "note": note,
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
        rows = [r for r in csv.DictReader(handle) if r["action"] == ACTION_FILL]
    if not rows:
        print("no FILL rows")
        return 0
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    shutil.copy2(db, db.with_name(f"{db.name}.before-upc-{stamp}"))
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
    print(f"rows updated: {changed}")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--commit", action="store_true")
    parser.add_argument("--from", dest="source", type=Path)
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
        preset = Path("data/formats.csv")
        buckets = {
            row["code"]: int(found[1])
            for row in csv.DictReader(preset.open(encoding="utf-8"))
            if (found := re.search(r"(\d+)$", row["code"]))
        }
        rows, stats = plan(conn, args.cache, buckets, args.limit, args.offset, args.delay)
        args.out.mkdir(parents=True, exist_ok=True)
        path = args.out / f"upc-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{args.offset}.csv"
        write_csv(path, rows)
        print(f"plan: {path}")
        print(f"rows: {len(rows)}")
        for key, count in sorted(stats.items()):
            print(f"  {count:4d} {key}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
