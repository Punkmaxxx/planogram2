# Ingestion — how data enters Planogram 2.0

The catalogue starts empty and grows only from real vendor lists. The legacy
1.0 catalogue (`data/legacy/catalogue_v1.csv`) is a reference for lookups,
never a seed: no tool reads it unless it is a documented reference lookup.

## Tools

| Tool | Purpose |
|---|---|
| `tools/import_vendor.py` | Vendor file → validated catalogue rows (dry run / commit) |
| `tools/export_catalogue.py` | DB → `data/catalogue.csv`, refuses non-reseedable data |
| `tools/check_upcs.py` | Barcode audit (DB or CSV) |
| `python -m planogram.seed` | Restore `data/catalogue.csv` into an empty DB only |

## Workflow

1. Drop the vendor file in `data/vendor/`.
2. Dry run: `python tools/import_vendor.py data/vendor/file.xlsx --vendor VENDOR`.
   Nothing touches the DB. Every row gets a status; every defect gets a code.
3. Resolve the queue file (`data/vendor_staging/<vendor>-queue.csv`):
   fill real barcodes, fix brands, decide case packs.
4. Commit: add `--commit`. The tool **takes a DB backup and writes a
   recovery CSV before the first insert** — always, unconditionally.
5. Audit: `python tools/check_upcs.py --db planogram.db`.
6. Export the committed backup: `python tools/export_catalogue.py`.

## Data integrity rules

1. **A barcode is stored only when it is fully valid.** Valid means GTIN-8,
   12, 13 or 14 with a correct GS1 check digit. Everything else leaves
   `upc` blank and preserves the raw value in `vendor_code`.
2. **No fabrication, ever.** `?`-prefixed codes, checksum failures, and
   sub-GTIN item numbers never become barcodes. A missing barcode is a
   queue entry, not an invention.
3. **The zero-restore rule.** An 11-digit cell (spreadsheet leading-zero
   loss) is restored to 12 digits only when the restored form passes the
   check digit, and the restore is reported as `ZERO_RESTORED`. Ten-digit
   and shorter codes are never lengthened.
4. **EAN-13 is never truncated; EAN-8 is never padded.** Both are hard
   rules inherited from the 1.0 catalogue's scars.
5. **Duplicate barcodes are blocked** within the file and against the DB.
   The partial unique index (`migrations/001`) is the backstop: a duplicate
   is a database error, not a process hope.
6. **Brand is a hint, not a fact.** The vendor brand column is stored as
   `brand_hint` provenance; the catalogue `brand` is filled from the best
   available source (UPC reference match, scraper) and reviewed.
7. **velocity and margin are never written by any tool.** They stay blank
   until real data exists. The importer has no code path that could write
   them — this is structural, not procedural.
8. **Dimensions come from two places only**: `data/formats.csv` presets,
   or the measurement endpoint. No importer writes dimensions.
9. **`verified = true` and `measured_at` are set only by the measurement
   endpoint.** Nothing else can promote a row.
10. **Codes are stable once assigned.** `PREFIX + 4 digits`, assigned at
    commit, never regenerated — sprite filenames depend on them.
11. **Backup before any destructive operation.** Commit takes a DB copy and
    a recovery CSV first. Recovery CSVs are committed to the repo.
12. **The export tool refuses data that would not reseed** (blank codes or
    descriptions, duplicate barcodes, checksum failures).

## Issue codes

| Code | Severity | Meaning |
|---|---|---|
| `MISSING_GTIN` | warn | no barcode in source; row imports, flagged |
| `GTIN_LENGTH` | error | not a GTIN length (PLU/bulk code, fragment) |
| `GTIN_CHECKSUM` | error | check digit failed |
| `GTIN_UNCERTAIN_DIGIT` | error | `?` marker — an unknown digit; never guessed |
| `ZERO_RESTORED` | warn | leading zero restored, checksum-confirmed |
| `NON_DIGIT_CHARS` | warn | stray characters stripped |
| `DUPLICATE_IN_FILE` | error | same UPC twice in one file |
| `VENDOR_OVERLAP` | warn | UPC already in the DB; merges as a vendor listing |
| `MISSING_DESCRIPTION` | error | cannot import a row with no description |
| `BLANK_BRAND` | warn | brand needs a lookup |
| `CASE_PACK` | warn | reads as a wholesale case; review before shelving |
| `TRUNCATED_DESCRIPTION` | warn | exactly 35 chars — likely source clipping |

Errors go to the queue file and never reach the DB. Warnings still import.

## Legacy reference policy

`data/legacy/catalogue_v1.csv` may only be used as a UPC-keyed lookup, and
only after `tools/check_upcs.py --csv` passes it. Rows with blank or
invalid barcodes are not eligible to donate data. Anything copied from the
legacy file remains `verified = 0`.

## Enrichment rules (pass 1, legacy)

11. Enrichment writes ONLY blank `category`, `format`, `brand`. It never
    writes `verified`, `measured_at`, dimensions, weight, velocity or margin.
12. Legacy brand is advisory, not authoritative: it agreed on 3 of 22
    candidates. Never overwrite a populated brand from legacy.
13. `format` is confirmed by a human during review. A wrong format is worse
    than a blank one because formats resolve to dimension presets.
14. Matching is GTIN first, then a unique 35-character description prefix.
    Multiple prefix hits emit REVIEW rows that must be resolved by hand.
15. `source_url` is not available from the legacy CSV and stays blank.
16. Every commit backs up the DB to `planogram.db.before-enrich-<ts>` and
    writes `data/recovery-pre-enrich-<ts>.csv` before writing.

## Uncertain-digit resolution (rule 17)

17. A single `?` digit is recoverable from the GS1 check digit: the weights are
    1 and 3, both invertible mod 10, so exactly one substitution validates.
    Two `?`s or a non-GTIN length are not recoverable and stay queued.
    `tools/solve_unknown_digits.py` proposes; a human confirms before
    `--apply`. A resolved 13-digit form beginning `0` is normalised to the
    12-digit UPC-A and the 13-digit string kept in the proposal for audit.
    Apply writes the VENDOR WORKBOOK by `source_row`, never the staging CSV,
    because `import_vendor` regenerates staging from the workbook.

18. `openpyxl` drops cached formula results on save. Any workbook whose codes
    are stored as `="..."` stops reading under `data_only=True` and ingestion
    fails to find the barcode column. `apply_proposals` therefore unwraps
    column A to plain text on every save.

## Case packs (D4 decision, 2026-12-09)

19. Case packs stay imported AND flagged. Measured: all 67 `CASE_PACK` rows
    are genuine cases or multipacks, 0 false positives, and only 5 have a real
    unit twin. Pruning would delete ~62 products. They are therefore kept, but
    a case row is not a shelf unit — a planogram must not model a 12-pack as
    one facing.
20. The 35-character truncation eats the quantity on the rows where the
    pattern sits past the cut, so `CASE_PACK` and `TRUNCATED_DESCRIPTION` are
    expected to co-occur. Until a `case_pack` field exists, quantity is only
    recoverable from the vendor workbook, not from the staging CSV.

## Velocity (rule 21-23)

21. `velocity` comes ONLY from real movement data. Store units over the
    window divided by the window length, rounded to 3dp. NULL means unknown;
    `0.0` is a measured zero and is written.
22. Regional-only figures are NOT written to `velocity`. In the 2026-10-05
    SPINS export only 880 of 40,538 rows carry a Lovettsville column; the rest
    are Mid-Atlantic totals across hundreds of stores and would silently mean
    something different.
23. The not-sold workbook produces a prune list, not an action. It conflicts
    with measured units on 7 of its 23 overlaps (same window, same end date),
    so conflicts are marked and a human decides.

## Enrichment rules (pass 1, legacy)

11. Enrichment writes ONLY blank `category`, `format`, `brand`. It never
    writes `verified`, `measured_at`, dimensions, weight, velocity or margin.
12. Legacy brand is advisory, not authoritative: it agreed on 3 of 22
    candidates. Never overwrite a populated brand from legacy.
13. `format` is confirmed by a human during review. A wrong format is worse
    than a blank one because formats resolve to dimension presets.
14. Matching is GTIN first, then a unique 35-character description prefix.
    Multiple prefix hits emit REVIEW rows that must be resolved by hand.
15. `source_url` is not available from the legacy CSV and stays blank.
16. Every commit backs up the DB to `planogram.db.before-enrich-<ts>` and
    writes `data/recovery-pre-enrich-<ts>.csv` before writing.

## Uncertain-digit resolution (rule 17)

17. A single `?` digit is recoverable from the GS1 check digit: the weights are
    1 and 3, both invertible mod 10, so exactly one substitution validates.
    Two `?`s or a non-GTIN length are not recoverable and stay queued.
    `tools/solve_unknown_digits.py` proposes; a human confirms before
    `--apply`. A resolved 13-digit form beginning `0` is normalised to the
    12-digit UPC-A and the 13-digit string kept in the proposal for audit.
    Apply writes the VENDOR WORKBOOK by `source_row`, never the staging CSV,
    because `import_vendor` regenerates staging from the workbook.

18. `openpyxl` drops cached formula results on save. Any workbook whose codes
    are stored as `="..."` stops reading under `data_only=True` and ingestion
    fails to find the barcode column. `apply_proposals` therefore unwraps
    column A to plain text on every save.

## Case packs (D4 decision, 2026-12-09)

19. Case packs stay imported AND flagged. Measured: all 67 `CASE_PACK` rows
    are genuine cases or multipacks, 0 false positives, and only 5 have a real
    unit twin. Pruning would delete ~62 products. They are therefore kept, but
    a case row is not a shelf unit — a planogram must not model a 12-pack as
    one facing.
20. The 35-character truncation eats the quantity on the rows where the
    pattern sits past the cut, so `CASE_PACK` and `TRUNCATED_DESCRIPTION` are
    expected to co-occur. Until a `case_pack` field exists, quantity is only
    recoverable from the vendor workbook, not from the staging CSV.

## Velocity (rule 21-23)

21. `velocity` comes ONLY from real movement data. Store units over the
    window divided by the window length, rounded to 3dp. NULL means unknown;
    `0.0` is a measured zero and is written.
22. Regional-only figures are NOT written to `velocity`. In the 2026-10-05
    SPINS export only 880 of 40,538 rows carry a Lovettsville column; the rest
    are Mid-Atlantic totals across hundreds of stores and would silently mean
    something different.
23. The not-sold workbook produces a prune list, not an action. It conflicts
    with measured units on 7 of its 23 overlaps (same window, same end date),
    so conflicts are marked and a human decides.

## Enrichment rules (pass 1, legacy)

11. Enrichment writes ONLY blank `category`, `format`, `brand`. It never
    writes `verified`, `measured_at`, dimensions, weight, velocity or margin.
12. Legacy brand is advisory, not authoritative: it agreed on 3 of 22
    candidates. Never overwrite a populated brand from legacy.
13. `format` is confirmed by a human during review. A wrong format is worse
    than a blank one because formats resolve to dimension presets.
14. Matching is GTIN first, then a unique 35-character description prefix.
    Multiple prefix hits emit REVIEW rows that must be resolved by hand.
15. `source_url` is not available from the legacy CSV and stays blank.
16. Every commit backs up the DB to `planogram.db.before-enrich-<ts>` and
    writes `data/recovery-pre-enrich-<ts>.csv` before writing.
