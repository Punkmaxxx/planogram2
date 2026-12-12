#!/usr/bin/env python3
"""Search Open Food Facts by description for products with no barcode hit.

Fuzzy by nature, so every row is a proposal with the matched name and brand
shown beside it. Only results carrying a pack size are kept, since a match
without a size adds nothing.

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
import urllib.parse
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from planogram.pack import DEFAULT_FORMAT, nearest

DEFAULT_DB = Path("planogram.db")
DEFAULT_CACHE = Path("data/off_search")
DEFAULT_OUT = Path("data/enrich_qa")
SEARCH = "https://world.openfoodfacts.org/cgi/search.pl"
UA = "planogram2/0.1 (internal shelving project)"
FIELDS = ("action", "code", "description", "match_name", "match_brand",
          "quantity", "category", "format", "note")
ACTION_FILL = "FILL"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lookup_upc as lu  # noqa: E402


def query(text: str, cache: Path) -> dict[str, Any] | None:
    key = cache / (urllib.parse.quote(text, safe="")[:60] + ".json")
    if key.exists():
        cached: dict[str, Any] = json.loads(key.read_text(encoding="utf-8"))
        return cached
    params = urllib.parse.urlencode({
        "search_terms": text, "search_simple": 1, "action": "process",
        "json": 1, "page_size": 5,
        "fields": "code,product_name,brands,quantity,product_quantity,"
                  "product_quantity_unit,categories_tags",
    })
    request = urllib.request.Request(f"{SEARCH}?{params}", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            body: dict[str, Any] = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"  {text}: {error}", file=sys.stderr)
        body = {"products": []}
        cache.mkdir(parents=True, exist_ok=True)
        key.write_text(json.dumps(body), encoding="utf-8")
        return body
    cache.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(body), encoding="utf-8")
    return body


def plan(conn: sqlite3.Connection, cache: Path, buckets: dict[str, int],
         limit: int, offset: int,
         delay: float) -> tuple[list[dict[str, str]], Counter[str]]:
    rows = conn.execute(
        "select code, description, category, format from product"
        " where trim(coalesce(category, '')) = ''"
        " and trim(coalesce(description, '')) != ''"
        " order by code"
    ).fetchall()
    out: list[dict[str, str]] = []
    stats: Counter[str] = Counter()
    for index, (code, description, category, fmt) in enumerate(rows[offset : offset + limit]):
        body = query(description, cache)
        if index + 1 < limit:
            time.sleep(delay)
        hits = [p for p in (body or {}).get("products", [])
                if p.get("product_quantity")]
        if not hits:
            stats["no sized hit"] += 1
            continue
        best = hits[0]
        new_category = lu.category_for(best.get("categories_tags") or []) or "Grocery"
        new_format = ""
        note = "search match, verify"
        size = lu.size_of(best)
        if size and not fmt:
            new_format = nearest(
                DEFAULT_FORMAT.get(new_category, ""), size[0] * lu.OZ_PER[size[1]],
                "oz", buckets,
            )
            note = f"search match on size {size[0]:g}{size[1]}"
            stats["format from size"] += 1
        stats["matched"] += 1
        out.append({
            "action": ACTION_FILL, "code": code, "description": description,
            "match_name": (best.get("product_name") or "")[:60],
            "match_brand": (best.get("brands") or "")[:40],
            "quantity": best.get("quantity") or "",
            "category": "" if category else new_category,
            "format": "" if fmt else new_format, "note": note,
        })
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
    shutil.copy2(db, db.with_name(f"{db.name}.before-search-{stamp}"))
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
        path = args.out / f"search-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{args.offset}.csv"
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


