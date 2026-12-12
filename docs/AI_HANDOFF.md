# Onboarding prompt for a new agent

You are picking up Planogram 2.0, a 2D grocery shelf-planogram editor. Read
this whole file before touching anything. It records decisions, numbers and
failures that must not be repeated.

## The project

FastAPI + SQLModel + SQLite. A product catalogue, a fixture/shelf/placement
editor, a rules engine, an autofill proposal endpoint, and a measure queue.
Everything is served by `src/planogram/main.py`; the editor is static HTML
under `web/` and has no build step.

The catalogue was rebuilt vendor-first from three supplier workbooks (KEHE,
RAINFOR, LIPARI). The old 1,952-row catalogue lives at
`data/legacy/catalogue_v1.csv` and is reference only, never a seed.

## Environment

- Python 3.14 venv at `.venv/`. System pip is PEP 668-managed; never install
  with it. Always `.venv/bin/python`, `.venv/bin/pip`, `.venv/bin/ruff`,
  `.venv/bin/mypy`.
- `make lint` = ruff + mypy. `make test` = pytest. Both must pass before any
  commit. Commit on green only.
- `git status` must never list `planogram.db` or any `planogram.db.before-*`
  backup; `.gitignore` covers both.
- The 1.0 app at `~/Documents/planogram` is read-only reference. Port its
  rules and autofill behaviour, never invent replacements.

## Non-negotiable data rules

1. Barcodes are stored only when they are valid GTIN-8/12/13/14 with a correct
   check digit. EAN-8 is never zero-padded.
2. Never fabricate a barcode, a velocity or a margin. Missing means blank,
   flagged, or queued.
3. Dimensions come only from a real source, `data/formats.csv`, or the
   measurement endpoint — and always record which, in `dim_source`.
4. Every destructive tool backs up the DB and writes a recovery CSV first.
5. `data/catalogue.csv` must stay reseedable. `export_catalogue.py` refuses
   data that would not survive a reseed.
6. Vendor rows that fail validation are queued with `needs_barcode = true`,
   never dropped and never guessed.

## Repository map

- `src/planogram/models.py` — Product, VendorListing, Fixture, Shelf,
  Placement, Rule. `Product.dim_source` is the provenance column.
- `src/planogram/api/editor.py` — all editor routes. `schemas.py` holds the
  request/response models.
- `src/planogram/rules.py`, `autofill.py`, `geometry.py`, `units.py`,
  `layout.py` — rule evaluation, proposals, shelf maths.
- `src/planogram/seed.py` — restores `data/catalogue.csv` into an EMPTY db and
  refuses a non-empty one.
- `tools/` — the CLI surface. `import_vendor.py`, `export_catalogue.py`,
  `lookup_upc.py`, `search_off.py`, `infer_category.py`,
  `apply_format_dims.py`, `export_residual.py`, `apply_manual.py`,
  `check_upcs.py`.
- `migrations/` — hand-applied SQL, numbered. Schema comes from the models via
  seed, so a new column needs a model field, a migration, and carry-through in
  `export_catalogue.py` and `seed.py`.
- `data/formats.csv` — the format-to-dimensions table. `data/upc_cache/` and
  `data/off_search/` — cached Open Food Facts responses, including misses.

## Current state

| | count |
|---|---|
| products | 1,909 |
| with barcode | 1,907 |
| with category | 1,787 |
| with dimensions | 1,788 |
| no category | 122 |
| no dimensions | 121 |
| `dim_source = unknown` | 1,788 |
| `dim_source` NULL | 121 |
| vendor queue rows | 59 |
| sprites | 13 |

Categories and sizes were recovered in three waves of falling quality, in this
order: Open Food Facts barcode lookup (57% hit rate on a sample), keyword
inference against a curated head-noun table, then a per-category default
format. Everything from those waves was backfilled to `dim_source = unknown`
because the waves are no longer distinguishable row by row.

`GET /products/pending-measurements` sorts formatted rows first, then worst
provenance first: `default`, `word`, `unknown`, `measured`. `ProductOut`
exposes `dim_source` so the UI can show the tier. The measurement endpoint
stamps `measured`; `apply_manual.py` stamps `manual`.

## How it got here, in order

1. Vendor ingestion with check-digit validation and a queue for failures.
2. Eighteen `GTIN_CHECKSUM` rows were tested by recomputing the check digit
   and querying OFF for both forms. Two were confirmed by product name and
   repaired. LIPARI 188 turned out to be a real product with a bad upstream
   digit.
3. `case_pack` was added as a column, parsed from `(12 x 12oz)`-style
   descriptions at ingest.
4. All 749 barcode-less products were sent to OFF, then applied in waves with
   a Grocery fallback, then a keyword pass.
5. When OFF search 503'd, the merge was rebuilt from the on-disk cache rather
   than the network.
6. `dim_source` was added and the residual export and applier written.

## Failure modes to expect

- **The snippet runner truncates long pastes and re-runs blocks.** Any block
  you send may execute twice. Write edits to be idempotent: check first, or
  verify afterwards with `grep -c` and a `wc -l`. Duplicate model fields and
  duplicate tuple entries are the classic symptom — they produce
  `no-redef` in mypy and `NameError`/`AttributeError` at runtime.
- **`product.format` is NOT NULL.** Bind `coalesce(?, '')`, not a bare `?`.
- **The export can truncate the catalogue** if run against an empty DB. There
  is a guard; keep it.
- **OFF rate-limits.** Honour `Retry-After`, cache 404s, and skip the delay on
  cache hits.
- **Fixture CSVs need quoting** for any description containing a comma.
- **`select(col).distinct()` yields scalars** — index `row` directly, not
  `row[0]`.
- **`cat >` overwrites.** Check whether a test file already exists before
  writing one.

## Open work, in priority order

1. **122 products with no category and no size.** `data/residual.csv` is
   exported and blank. Fill `category` and the `*_mm` cells from spec sheets,
   then `tools/apply_manual.py`. Partial sheets are safe; blank cells are
   skipped.
2. **59 vendor queue rows** — 39 internal 3-6 digit SKUs, 15 unresolvable
   check digits, 3 duplicates, 2 mixed. At the mechanical floor.
3. **Velocity.** Grocery has no source; both SPINS exports are HBC-only.
   Regional-only figures are excluded by design.
4. **Sprites** on 13 of 1,909. Needs the 1.0 fetch pipeline.
5. **Editor human pass** — dimming clarity, em dash readability, autofill
   behaviour.

## Verification protocol

- Never trust your own summary of what ran. Only the operator's pasted output
  is ground truth; you cannot see their machine.
- After any model or export change: `make lint && make test`, then a reseed
  round-trip — `cp` the newest `planogram.db.before-*`, migrate, export,
  `rm planogram.db && make seed`, and confirm the counts above are unchanged.
- Confirm `git status` is clean and lists no DB files before you stop.

## Do not

- Do not seed from `data/legacy/catalogue_v1.csv`.
- Do not invent a dimension, barcode, velocity or margin to fill a gap.
- Do not run an export against an empty database.
- Do not commit on red, and do not skip the reseed check after touching
  `models.py`, `seed.py` or `export_catalogue.py`.
