#!/usr/bin/env python3
"""Enrich the catalogue from the 1.0 legacy CSV, in two phases.

Phase 1 (--plan) matches legacy rows to products by GTIN, falling back to a
unique 35-character description prefix, and writes a reviewable candidate CSV.
The database is only read.

Phase 2 (--commit --from <csv>) applies only the rows a reviewer left marked
FILL. category, format and brand are written only where currently blank;
verified, measured_at, dimensions and weight are never touched.

A wrong format is worse than a blank one because formats resolve to dimension
presets, so every plan row carries format_in_presets and the reviewer is
expected to clear bad formats before committing.

source_url is not filled: the legacy CSV has no such column.

Measured on 2026-12-08: 2 GTIN matches and 18 description matches exist, and
brand agrees on only 3 of 22 candidates, so legacy brand is advisory.
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from planogram.upc import gtin_is_valid

DEFAULT_DB = Path("planogram.db")
DEFAULT_LEGACY = Path("data/legacy/catalogue_v1.csv")
DEFAULT_FORMATS = Path("data/formats.csv")
DEFAULT_OUT = Path("data/enrich_qa")

DESC_KEY_LEN = 35
ACTION_FILL = "FILL"
ACTION_REVIEW = "REVIEW"

PLAN_FIELDS = (
    "action",
    "product_code",
    "product_upc",
    "db_brand",
    "db_description",
    "legacy_code",
    "legacy_upc",
    "legacy_brand",
    "legacy_description",
    "match_key",
    "brand_agree",
    "fill_category",
    "fill_format",
    "fill_brand",
    "format_in_presets",
    "note",
)
RECOVERY_FIELDS = ("code", "upc", "brand", "category", "format", "captured_at")


@dataclass(slots=True)
class Product:
    code: str
    upc: str
    brand: str
    description: str
    category: str
    format: str


@dataclass(slots=True)
class Candidate:
    action: str
    product: Product
    legacy: dict[str, str]
    match_key: str
    fill_category: str
    fill_format: str
    format_in_presets: bool
    note: str

    @property
    def brand_agrees(self) -> bool:
        mine = self.product.brand.strip().casefold()
        theirs = self.legacy.get("brand", "").strip().casefold()
        return bool(mine) and mine == theirs


def normalise(text: str) -> str:
    """Collapse to lowercase alphanumerics for fuzzy comparison."""
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def gtin_key(raw: str) -> str:
    """Return a zero-padded 14-digit comparison key, or "" when digitless."""
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return ""
    return digits.lstrip("0").zfill(14)


def read_legacy(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        needed = {"upc", "description", "brand", "category", "format"}
        needed = {"upc", "description", "brand", "category", "format"}
        missing = needed - set(reader.fieldnames or [])
        missing = needed - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"{path}: missing columns {sorted(missing)}")
        return [{key: (value or "") for key, value in row.items()} for row in reader]


def read_formats(path: Path) -> set[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        return {row["code"].strip() for row in csv.DictReader(handle) if row.get("code")}


def read_products(conn: sqlite3.Connection) -> list[Product]:
    rows = conn.execute(
        "SELECT code, upc, brand, description, category, format FROM product ORDER BY code"
    ).fetchall()
    return [
        Product(
            code=row[0] or "",
            upc=row[1] or "",
            brand=row[2] or "",
            description=row[3] or "",
            category=row[4] or "",
            format=row[5] or "",
        )
        for row in rows
    ]


def build_candidates(
    products: list[Product],
    legacy: list[dict[str, str]],
    formats: set[str],
) -> list[Candidate]:
    by_gtin: dict[str, list[dict[str, str]]] = {}
    by_desc: dict[str, list[dict[str, str]]] = {}
    for row in legacy:
        key = gtin_key(row["upc"])
        if key:
            by_gtin.setdefault(key, []).append(row)
        desc = normalise(row["description"])[:DESC_KEY_LEN]
        if desc:
            by_desc.setdefault(desc, []).append(row)

    candidates: list[Candidate] = []
    for product in products:
        key = gtin_key(product.upc)
        gtin_hits = by_gtin.get(key, []) if key else []
        desc_hits = by_desc.get(normalise(product.description)[:DESC_KEY_LEN], [])

        if gtin_hits:
            match_key, hits = "upc", gtin_hits
        elif len(desc_hits) == 1:
            match_key, hits = "desc35", desc_hits
        elif len(desc_hits) > 1:
            match_key, hits = "desc35-ambiguous", desc_hits
        else:
            continue

        for hit in hits:
            fmt = hit["format"].strip()
            note = ""
            if not gtin_is_valid(hit["upc"].strip()):
                note = "legacy upc invalid"
            elif not fmt:
                note = "legacy format blank"
            candidates.append(
                Candidate(
                    action=ACTION_REVIEW if match_key.endswith("ambiguous") else ACTION_FILL,
                    product=product,
                    legacy=hit,
                    match_key=match_key,
                    fill_category=hit["category"].strip(),
                    fill_format=fmt,
                    format_in_presets=fmt in formats,
                    note=note,
                )
            )
    return candidates


def plan_row(candidate: Candidate) -> dict[str, str]:
    return {
        "action": candidate.action,
        "product_code": candidate.product.code,
        "product_upc": candidate.product.upc,
        "db_brand": candidate.product.brand,
        "db_description": candidate.product.description,
        "legacy_code": candidate.legacy.get("code", ""),
        "legacy_upc": candidate.legacy.get("upc", ""),
        "legacy_brand": candidate.legacy.get("brand", ""),
        "legacy_description": candidate.legacy.get("description", ""),
        "match_key": candidate.match_key,
        "brand_agree": "yes" if candidate.brand_agrees else "no",
        "fill_category": candidate.fill_category,
        "fill_format": candidate.fill_format,
        "fill_brand": (
            "" if candidate.product.brand.strip() else candidate.legacy.get("brand", "")
        ),
        "format_in_presets": "yes" if candidate.format_in_presets else "no",
        "note": candidate.note,
    }


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_plan(
    candidates: list[Candidate],
    products: list[Product],
    out_dir: Path,
    stamp: str,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [plan_row(candidate) for candidate in candidates]
    plan_path = out_dir / f"candidates-{stamp}.csv"
    write_csv(plan_path, PLAN_FIELDS, rows)

    disagreements = [row for row in rows if row["brand_agree"] == "no"]
    write_csv(out_dir / f"brand-disagreement-{stamp}.csv", PLAN_FIELDS, disagreements)

    # Every format is only a hint, so list every row that would write one.
    bad_format = [row for row in rows if row["fill_format"]]
    write_csv(out_dir / f"format-issues-{stamp}.csv", PLAN_FIELDS, bad_format)

    matched = {row["product_code"] for row in rows}
    by_key: dict[str, int] = {}
    for row in rows:
        by_key[row["match_key"]] = by_key.get(row["match_key"], 0) + 1

    report = [
        f"plan generated {stamp}",
        f"products in db: {len(products)}",
        f"candidate rows: {len(rows)}",
        f"products matched: {len(matched)} ({len(matched) / max(len(products), 1):.2%})",
        f"rows by match key: {by_key}",
        f"brand disagreements: {len(disagreements)}",
        f"format rows to confirm: {len(bad_format)}",
        "source_url: not available in legacy CSV",
        "",
        "Review the candidates CSV: delete rows, clear bad fill_format values,",
        "resolve REVIEW rows, then commit with --commit --from <that file>.",
    ]
    (out_dir / f"report-{stamp}.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    return plan_path


def read_plan(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = set(reader.fieldnames or ())
        required = {"action", "product_code"}
        if not required.issubset(header):
            raise SystemExit(f"{path}: missing columns {sorted(required - header)}")
        return [{field: row.get(field, "") for field in PLAN_FIELDS} for row in reader]


def backup(db: Path, stamp: str) -> Path:
    target = db.with_name(f"{db.name}.before-enrich-{stamp}")
    shutil.copy2(db, target)
    return target


def write_recovery(conn: sqlite3.Connection, codes: list[str], path: Path, stamp: str) -> None:
    rows: list[dict[str, str]] = []
    for code in codes:
        found = conn.execute(
            "SELECT code, upc, brand, category, format FROM product WHERE code = ?", (code,)
        ).fetchone()
        if found is None:
            continue
        rows.append(
            {
                "code": found[0] or "",
                "upc": found[1] or "",
                "brand": found[2] or "",
                "category": found[3] or "",
                "format": found[4] or "",
                "captured_at": stamp,
            }
        )
    write_csv(path, RECOVERY_FIELDS, rows)


def commit(conn: sqlite3.Connection, plan_path: Path, db: Path, formats: set[str]) -> int:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    rows = read_plan(plan_path)
    existing = {row[0] for row in conn.execute("SELECT code FROM product")}

    updates: dict[str, dict[str, str | None]] = {}
    skipped: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if row["action"].strip().upper() != ACTION_FILL:
            continue
        code = row["product_code"].strip()
        if code in seen:
            skipped.append(f"{code}: duplicate plan row")
            continue
        seen.add(code)
        if code not in existing:
            skipped.append(f"{code}: not in database")
            continue
        changes: dict[str, str | None] = {}
        for field in ("category", "format", "brand"):
            value = row.get(f"fill_{field}", "").strip()
            if not value:
                continue
            if field == "format" and value not in formats:
                skipped.append(f"{code}: format {value!r} not in formats.csv")
                continue
            changes[field] = value
        if changes:
            updates[code] = changes
        else:
            skipped.append(f"{code}: nothing to write")

    if not updates:
        print("no FILL rows to apply")
        for line in skipped:
            print(f"  skip {line}")
        return 0

    target = backup(db, stamp)
    recovery = db.parent / "data" / f"recovery-pre-enrich-{stamp}.csv"
    write_recovery(conn, sorted(updates), recovery, stamp)

    sql = (
        "UPDATE product SET "
        "category = CASE WHEN trim(coalesce(category, '')) = '' "
        "THEN coalesce(?, category) ELSE category END, "
        "format = CASE WHEN trim(coalesce(format, '')) = '' "
        "THEN coalesce(?, format) ELSE format END, "
        "brand = CASE WHEN trim(coalesce(brand, '')) = '' "
        "THEN coalesce(?, brand) ELSE brand END "
        "WHERE code = ?"
    )
    with conn:
        for code, changes in updates.items():
            conn.execute(
                sql,
                (changes.get("category"), changes.get("format"), changes.get("brand"), code),
            )

    print(f"backup:   {target}")
    print(f"recovery: {recovery}")
    print(f"rows updated: {len(updates)}")
    for line in skipped:
        print(f"  skip {line}")
    return len(updates)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--legacy", type=Path, default=DEFAULT_LEGACY)
    parser.add_argument("--formats", type=Path, default=DEFAULT_FORMATS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--plan", action="store_true", help="write a reviewable plan")
    parser.add_argument("--commit", action="store_true", help="apply a reviewed plan")
    parser.add_argument("--from", dest="source", type=Path, help="reviewed plan CSV")
    args = parser.parse_args(argv)

    if args.commit and args.source is None:
        parser.error("--commit requires --from")
    if not args.plan and not args.commit:
        parser.error("choose --plan or --commit")
    if not args.db.exists():
        raise SystemExit(f"{args.db}: not found")

    conn = sqlite3.connect(args.db)
    try:
        formats = read_formats(args.formats)
        if args.plan:
            if not args.legacy.exists():
                raise SystemExit(f"{args.legacy}: not found")
            products = read_products(conn)
            candidates = build_candidates(products, read_legacy(args.legacy), formats)
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            path = write_plan(candidates, products, args.out, stamp)
            print(f"plan: {path}")
            print(f"candidate rows: {len(candidates)}")
        if args.commit and args.source is not None:
            commit(conn, args.source, args.db, formats)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
