"""Import a vendor list into the Planogram 2.0 catalogue.

Dry run (default):
    python tools/import_vendor.py data/vendor/kehe.csv --vendor KEHE

Commit (takes a backup first, assigns stable codes, inserts clean rows):
    python tools/import_vendor.py data/vendor/kehe.csv --vendor KEHE --commit
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, create_engine, select

from planogram.models import Product
from planogram.vendor_ingest import (
    IngestError,
    IngestReport,
    VendorRow,
    assign_codes,
    ingest_file,
)

VENDOR_PREFIXES = {"KEHE": "KEH", "RAINFOR": "RNF", "LIPARI": "LIP"}

STAGE_COLUMNS = (
    "vendor", "source_row", "upc", "vendor_code", "description",
    "brand_hint", "location", "needs_barcode", "issues",
)


def take_backup(db_path: Path, data_dir: Path) -> Path:
    if not db_path.exists():
        raise IngestError(
            f"{db_path} does not exist; run python -m planogram.seed first"
        )
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    backup = db_path.with_name(f"{db_path.name}.before-import-{stamp}")
    shutil.copy2(db_path, backup)
    recovery = data_dir / f"recovery-pre-import-{stamp}.csv"
    engine = create_engine(f"sqlite:///{db_path}")
    with Session(engine) as session:
        rows = session.exec(select(Product)).all()
        with recovery.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "code", "upc", "brand", "description", "category", "format",
                    "source_url", "width_mm", "height_mm", "depth_mm", "weight_g",
                    "velocity", "margin", "verified", "measured_at",
                ]
            )
            for product in rows:
                writer.writerow(
                    [
                        product.code, product.upc, product.brand,
                        product.description, product.category, product.format,
                        product.source_url,
                        product.width_mm or "", product.height_mm or "",
                        product.depth_mm or "", product.weight_g or "",
                        product.velocity or "", product.margin or "",
                        int(product.verified),
                        product.measured_at.isoformat() if product.measured_at else "",
                    ]
                )
    print(f"backup: {backup}  recovery: {recovery}")
    return backup


def load_existing_upcs(db_path: Path) -> set[str]:
    if not db_path.exists():
        return set()
    engine = create_engine(f"sqlite:///{db_path}")
    with Session(engine) as session:
        products = session.exec(select(Product.upc)).all()
        return {upc for upc in products if upc}


def commit_rows(report: IngestReport, db_path: Path, data_dir: Path) -> int:
    take_backup(db_path, data_dir)
    prefix = VENDOR_PREFIXES[report.vendor]
    engine = create_engine(f"sqlite:///{db_path}")

    with Session(engine) as session:
        taken = set(session.exec(select(Product.code)).all())
        codes = assign_codes(report.stageable, prefix, taken)
        for row in report.stageable:
            session.add(
                Product(
                    code=codes[row.source_row],
                    upc=row.upc,
                    brand=row.brand_hint,
                    description=row.description,
                    category="",
                    format="",
                    source_url="",
                    velocity=None,
                    margin=None,
                    verified=False,
                    vendor=row.vendor,
                    vendor_code=row.vendor_code or None,
                    needs_barcode=row.needs_barcode,
                )
            )
        try:
            session.commit()
        except IntegrityError as exc:  # partial unique index backstop
            session.rollback()
            raise IngestError(
                "duplicate barcode reached the DB; resolve the queue"
            ) from exc
    return len(report.stageable)


def write_stage_csv(rows: list[VendorRow], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(STAGE_COLUMNS)
        for row in rows:
            writer.writerow(
                [
                    row.vendor, row.source_row, row.upc, row.vendor_code,
                    row.description, row.brand_hint, row.location,
                    int(row.needs_barcode), ";".join(row.issue_codes()),
                ]
            )


def print_report(report: IngestReport) -> None:
    print(f"file: {report.file}   vendor: {report.vendor}")
    print(
        f"rows: {len(report.rows)}   stageable: {len(report.stageable)}   "
        f"queued: {len(report.queued)}"
    )
    for code, count in sorted(report.count_by_issue().items()):
        print(f"  {code:<24} {count}")
        shown = 0
        for row in report.rows:
            if code in row.issue_codes() and shown < 3:
                raw = row.raw_code or "(blank)"
                print(f"      row {row.source_row}: {raw} | {row.description[:48]}")
                shown += 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--vendor", required=True, choices=sorted(VENDOR_PREFIXES))
    parser.add_argument("--db", type=Path, default=Path("planogram.db"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--commit", action="store_true")
    args = parser.parse_args(argv)

    report = ingest_file(args.file, args.vendor, load_existing_upcs(args.db))
    print_report(report)

    stage_dir = args.data_dir / "vendor_staging"
    stage_dir.mkdir(parents=True, exist_ok=True)
    write_stage_csv(report.stageable, stage_dir / f"{args.vendor.lower()}.csv")
    write_stage_csv(report.queued, stage_dir / f"{args.vendor.lower()}-queue.csv")

    if not args.commit:
        print("dry run: nothing written to the database")
        return 0
    if not report.stageable:
        print("nothing stageable; refusing to commit", file=sys.stderr)
        return 1
    inserted = commit_rows(report, args.db, args.data_dir)
    print(f"committed {inserted} rows with codes {VENDOR_PREFIXES[args.vendor]}0001+")
    return 0


if __name__ == "__main__":
    sys.exit(main())
