# PLANOGRAM 2.0 — PROJECT HANDOFF

You are taking over programming for **Planogram 2.0**, a personal single-user
2D grocery planogram app. Read this fully before acting. It records decisions
and failures that must not be repeated.

## Identity & locations

- Project: Planogram 2.0 — FastAPI + SQLite catalogue of grocery products,
  eventually a 2D shelf-planogram editor.
- Repo: `~/Documents/planogram2` (Linux laptop). Local branch `master`,
  3 commits, pushed to `github.com/Punkmaxxx/planogram2` (HTTPS remote,
  `gh` CLI authenticated as Punkmaxxx).
- Legacy repo (READ-ONLY reference): `~/Documents/planogram` /
  github.com/Punkmaxxx/planogram. Contains the old 1,952-row catalogue,
  `data/formats.csv` presets, and proven scraping tools.
- Python 3.14 in `.venv/`. NEVER install with system pip (PEP 668 blocks it;
  use the venv). Package is editable-installed (`pip install -e .`,
  src layout, package dir `src/`).

## Stack & tooling (all currently GREEN)

- fastapi, sqlmodel 0.0.50 / SQLAlchemy 2.1, pydantic-settings, openpyxl.
- Dev: pytest 9.2, ruff (E/F/W/I/UP/B/ANN, line 100, isort
  known-first-party=["planogram"]), mypy strict
  (`explicit_package_bases = true`, mypy_path=src, files=src,tools).
- Makefile venv-aware: `install test lint seed run` use `.venv/bin/*` paths.
- Gates: `make lint` (ruff+mypy) and `make test` (currently 6 tests, 3 files).
- Current state: ruff clean, mypy clean (12 files), tests green.

## Repo layout

- `src/planogram/`: `config.py` (pydantic-settings, env prefix PLANOGRAM_),
  `upc.py` (GS1: gtin_check_digit, gtin_is_valid, zero_restore;
  GTIN_LENGTHS={8,12,13,14}), `models.py` (Product + VendorListing),
  `vendor_ingest.py` (parsing/validation core: ingest_file, resolve_barcode,
  assign_codes; Severity=StrEnum; issue codes with severities),
  `reseed.py` (reseed_problems), `errors.py` (RFC 9457 problem+json,
  codes NOT_FOUND/DUPLICATE_BARCODE/INVALID_MEASUREMENT),
  `main.py` (FastAPI: /health, GET /api/v1/catalogue, GET /products/{code},
  PATCH /products/{code}/measurements — the ONLY code path setting
  verified=True and measured_at), `seed.py` (restores data/catalogue.csv
  into an EMPTY db; refuses non-empty).
- `tools/`: `import_vendor.py` (dry-run/commit CLI), `export_catalogue.py`
  (refuses non-reseedable exports), `check_upcs.py` (audit --db or --csv),
  `backfill_vendor_listings.py` (one-time, idempotent, already run).
- `migrations/001_partial_unique_upc.sql`: CREATE UNIQUE INDEX ux_product_upc
  ON product(upc) WHERE upc != '' — duplicates are DB errors. Applied at
  startup via create_engine_for(). `002_vendor_listings.sql`: provenance
  record only (table built by SQLModel.metadata.create_all).
- `data/`: `catalogue.csv` (exported committed backup, 1902 rows),
  `formats.csv` (copied from 1.0 — dimension presets with stack_max),
  `legacy/catalogue_v1.csv` (REFERENCE ONLY — never seeded/imported),
  `vendor/` (the three source xlsx), `vendor_staging/` (kehe.csv,
  rainfor.csv — NOTE: filename is `rainfor.csv` not `rainforest.csv` —
  lipari.csv, plus *-queue.csv worklists), `recovery-pre-import-*.csv`.
- `docs/INGESTION.md` (integrity rules + issue-code table),
  `docs/adr/0002-language-python.md`. ADR numbering restarted at 0001/0002.

## Data model essentials

Product: code (PREFIX####, unique, never regenerated), upc (""-allowed,
unique among non-blanks), brand, description, category, format, source_url,
width/height/depth_mm, weight_g, velocity, margin, verified, measured_at,
vendor, vendor_code (raw source value when not a GTIN), needs_barcode.
VendorListing: product_id FK, vendor, vendor_code, location,
vendor_description, vendor_brand; UNIQUE(product_id, vendor). One product,
many vendors; overlap merges into listings, never a second row.

## LIVE DATA STATE

- planogram.db (gitignored build artifact; rebuild with `make seed`): 1902 products — KEHE 1045, RAINFOR 632,
  LIPARI 225. 1902 vendor listings, one per product.
- Codes assigned: KEH0001+, RNF0001, LIP0001 (4-digit suffix; widened from 3
  because KEHE had 1045 stageable rows > 999 — deliberate documented change).
- ALL products: category="", format="", source_url="", all dims/weight blank,
  velocity=None, margin=None, verified=0. Audit: 0 blank barcodes,
  0 duplicates, 0 checksum failures.
- 67 rows QUEUED (in *-queue.csv), NOT imported: 40 wrong-length (bulk/PLU
  codes like "424"), 19 checksum failures, 5 "?"-digit codes
  (International Harvest, e.g. ?739446400463), 2 in-file duplicate
  (Perfect Pita truncated-UPC twins — superseded by their restored twins).
- ~67 Rainforest rows imported with CASE_PACK warning (wholesale cases).
- Known data quirks (measured, not assumed): brand column drifts in all
  three vendor files (e.g. Lipari rows 135/136: same-ish beef broth
  description, different UPCs 094776237678 vs 094776237685, brands
  "Preserved Harvest" vs "IO Brand"); descriptions truncate at exactly 35
  chars in ALL three files (85 rows flagged).

## Integrity rules (docs/INGESTION.md — ENFORCE THESE IN ANY NEW CODE)

1. Barcode stored ONLY if valid GTIN-8/12/13/14. EAN-13 never truncated,
   EAN-8 never padded.
2. Never fabricate barcodes/velocity/margin. Missing → blank/flagged/queued.
3. 11-digit cell = possible leading-zero loss; restore ONLY if
   zero-padded form passes check digit (ZERO_RESTORED warn).
4. "?"-digit codes never guessed (possible: checksum uniquely determines one
   unknown digit — planned solver requires human confirmation before commit).
5. Duplicates blocked in-file; DB unique index is the backstop. Cross-vendor
   overlap = VENDOR_OVERLAP warn → merges as listing.
6. Backup before any destructive op: --commit auto-copies
   planogram.db.before-import-<ts> + recovery CSV, both committed to git.
7. export_catalogue refuses data that wouldn't reseed (blank code/desc,
   duplicate UPC, checksum failure).
8. sync/scrapers NEVER write dimensions (1.0 rule, still in force);
   formats.csv presets or the measurement endpoint only.
9. verified=True and measured_at ONLY from the measurement endpoint.
10. Codes assigned once at commit, never regenerated (sprite names depend).

## Vendor file census (measured 2026-12-07)

- kehe brands corrected.xlsx: 1091 rows → 1045 stageable / 46 queued
  (12 checksum, 34 length, 13 BLANK_BRAND, 31 truncation, 1 zero-restore).
- rainforest brands corrected.xlsx: 649 → 632 / 17 (4 checksum, 6 length,
  5 uncertain-digit, 2 in-file dupes) + 67 CASE_PACK + 54 truncation +
  2 zero-restore warns.
- lipari brands corrected.xlsx: 229 → 225 / 4 (3 checksum incl. the
  predicted Pretzilla typo 733160960766 and 8-digit Simply Orange
  02502409, 1 length).
- Legacy catalogue_v1.csv audit: 34 blank barcodes (matches the 1.0 README),
  0 duplicates, 0 checksum failures. Caveat: ~1090 rows are 8-digit
  store-internal codes that pass checksum but are not real EAN-8 GTINs.
- Zero cross-vendor UPC overlaps found in the committed data.

## Decisions made (do not relitigate without new evidence)

- Python/FastAPI (ADR 0002): ingestion under adversarial input is the
  project's center of gravity.
- Product-centric catalogue with per-vendor listings (user requirement:
  "duplicates are not all bad" — same product, many vendors).
- Brand column of vendor files is UNRELIABLE (drift evidence above);
  treated as hint; D1 enrichment (UPC-based brand lookup) is planned.
- Sub-GTIN/bulk rows NOT imported (queued with vendor_code preserved,
  needs_barcode=true) — D5 default.
- Case packs imported-and-flagged — D4 default, prune decision open.
- Case regex matches only "N x size" patterns; "N PACK/N CT" unflagged
  (deliberate, under-flag rather than mis-flag).

## Roadmap (agreed next phases, in order)

1. Enrichment pass 1: `tools/enrich_legacy.py` — match legacy
   catalogue_v1.csv by UPC, fill ONLY BLANK category/format/brand/
   source_url as hints; report coverage; produce brand-disagreement
   and format-gap QA lists. Everything stays verified=0.
2. "?"-digit solver: GS1 checksum uniquely determines one unknown digit;
   present candidates for human confirmation before any commit.
3. D4 case-pack review (grep CASE_PACK data/vendor_staging/rainfor.csv).
4. Velocity pipeline from REAL movement data:
   `~/Documents/Lovettsville Item Movement Through 100526.xlsx`
   (+ `Lovettsville SPINS Items Not Sold 52 weeks.xlsx` for pruning).
   This is the legitimate end of the no-fabricated-velocity rule.
5. App surface rebuild (2D editor, shelves, rules engine, autofill,
   measurement UI) — deferred by design; port patterns from the 1.0 repo
   rather than invent (its rules engine, proposal/apply flow, and
   measurement workflow are proven).

## Operational rules for YOU (the agent)

- The user works by copy-pasting what you print. PRINT WHOLE FILES, not
  diffs. Long pastes get truncated: instruct them to verify with
  `wc -l <file>` / `tail -2 <file>` after every long paste, and prefer
  line-targeted `sed -i` edits for small changes to long files.
- Never claim an action happened without the user's pasted output proving
  it. You cannot see their machine. Their pasted terminal output is the
  only ground truth — measure, don't assume (this discipline is already
  baked into the repo's tests).
- After every change: `make lint && make test`. Commit after every green
  gate. `git status` must never list planogram.db or backups.
- Never fabricate vendor data — if source files are unavailable, say so;
  reconstruction from notes is prohibited.
- The current test suite has two deliberate placeholder gaps awaiting
  real-data pinning: test_upc.py's EAN-8 test uses "00000015" (swap in a
  real validated EAN-8 from the data), and case-pack warnings are warn-only.

## First commands on resumption

    cd ~/Documents/planogram2 && source .venv/bin/activate
    git log --oneline && git status        # expect clean, 3+ commits
    make lint && make test                 # expect green
    .venv/bin/python tools/check_upcs.py --db planogram.db
## State as of 2026-12-08

- Build artefacts untracked (`planogram.db`, `.before-*` copies, `.pyc`,
  egg-info) and `.gitignore` committed; the DB is rebuilt by `make seed`.
- Enrichment pass 1 applied to 23 products from `data/legacy/catalogue_v1.csv`
  (category + format only). Brand was left alone: it agreed on just 3 of 22
  candidates, so legacy brand is advisory.
- `tools/enrich_legacy.py` is two-phase (`--plan` then `--commit --from`),
  blank-only, and never touches verified/measured_at/dims/weight.
- Coverage reality: the legacy and vendor assortments are near-disjoint.
  GTIN overlap is 2 rows; unique description-prefix matching adds 18. Any
  future enrichment needs a real UPC lookup, not this file.

## Uncertain-digit resolution (2026-12-09)

- 5 queued International Harvest rows (`?739446...`) resolved via checksum,
  each uniquely to a leading `0`, normalised to 12-digit UPC-A and imported as
  RNF0633-RNF0637. Rainforest queue is now 12 rows with 0 `?` codes.
- Rainforest workbook codes unwrapped from `="..."` formulas to plain text
  (645 cells) after `openpyxl` dropped the cached values on save.
- Re-import was run twice by accident: 5 inserted, then 0 inserted, 637
  merged. `RNF0001` and the other 632 codes were preserved, confirming the
  merge path is idempotent.
- The 5 new descriptions are thin (`Organic`, `Organic Coconut`) because the
  vendor file itself truncates; row 420 ends `(12` so its case-pack flag is
  missed by the `N x size` regex.
- STILL QUEUED: 12 Rainforest rows (4 checksum, 6 length, 2 pita dupes), 40
  KEHE, 4 LIPARI.

## D4 case packs (2026-12-09, closed)

- Keep all 67, flagged. Zero false positives; pruning would remove ~62
  products for the sake of 5 redundant unit twins.
- Consequence recorded: case rows are not shelf units. A planogram must not
  treat a 12-pack as one facing.
- Gap: truncation eats the quantity on the rows where the pattern falls past
  35 chars, so the case count is not parseable from staging. Follow-up work
  is a `case_pack` integer populated at import from the workbook, which is
  the only place the full string survives.

## Velocity pass 1 (2026-12-09)

- `tools/apply_velocity.py` joins the SPINS movement workbook
  (`~/Documents/Lovettsville Item Movement Through 100526.xlsx`, sheet
  `LVTSvsMA_itemvt`, header row 3, key `UPC EAN13` col C, units col L) on
  EAN13 and writes `velocity = units / 52` only where NULL.
- 31 store-level values written, including one measured zero (KEH0903).
  1.63% coverage. Regional-only items stay NULL by design.
- The not-sold workbook (`~/Documents/Lovettsville SPINS Items Not Sold 52
  weeks.xlsx`, header row 2, UPC col E, 12-digit EAN prefix missing the check
  digit) yields 23 prune candidates. 7 conflict with measured units.
- Both source workbooks live outside the repo and are NOT committed.
- Overlap is poor because both exports are HBC-only: 87 of 1907 items appear
  in movement at all. Grocery has no velocity source yet.

## Where we stopped (2026-12-09)

- Dimension coverage was the blocker for the editor slice: 0 of 1907 products
  had depth, so nothing was placeable. Preset fill from formats.csv now covers
  the 23 products that have a format. Still 1884 with no format and no dims.
- NEXT: port the vertical slice from 1.0 — Fixture/Shelf/Placement/RuleRow
  tables, geometry.py verbatim, rules.py evaluator verbatim, units arithmetic
  (`facings x floor(usable_depth / product_depth) x stack`), hard-rule blocking,
  measurement queue. Autofill and proposals AFTER that slice is green.
- OPEN: grocery has no velocity source. Both SPINS exports are HBC-only, so
  velocity is 31 rows. Autofill ranking leans on velocity and will be inert on
  the grocery bulk until a grocery movement extract exists.
- OPEN: `format` assignment at scale is the real dimension blocker and is the
  D1 UPC-lookup problem again.
- 1.0 is read-only reference at ~/Documents/planogram. Its models.py, rules.py,
  geometry.py and autofill.py are the port sources; README documents the
  invariants (depth is capacity, autofill never mutates).

## Editor slice landed (2026-12-10)

Vertical slice complete: Fixture/Shelf/Placement/RuleRow/ProposalRow tables,
geometry.py and rules.py ported, layout.py bridge, api/ package with the
fixture, shelf, placement, rule, approval and measurement-queue routes.

Invariants now enforced in code and pinned by tests:

- a product with no dimensions cannot be placed (INVALID_MEASUREMENT)
- overlapping placements are rejected (PLACEMENT_OVERLAP, problem+json)
- hard findings block approve (RULE_BLOCKED)
- any edit to an approved fixture returns it to draft
- blank velocity coerces to 0.0 in layout.views only

Two traps worth remembering:

1. `from __future__ import annotations` in a module that defines a local
   `SessionDep` alias breaks FastAPI: the annotation becomes a string that
   `get_type_hints` cannot resolve from module globals, so `session` is
   demoted to a required request field and every POST 422s. `api/editor.py`
   therefore has no future import.
2. mypy caches module attributes; after adding a module that another module
   already imports, `rm -rf .mypy_cache` before believing an attr-defined
   error.

## Autofill landed (2026-12-10)

Autofill is proposal-only: `POST /api/v1/shelves/{id}/autofill` writes a
ProposalRow and never mutates. `POST /api/v1/proposals/{id}/apply` re-validates
every accepted item against the shelf as it now is, re-checks load headroom,
refuses a second apply, and demotes the fixture to draft.

Rejection vocabulary is carried from 1.0 unchanged: "too tall", "too deep",
"<brand> at N% cap", "skipped", "no width or load headroom". None of it is new.

NEXT: the web UI (elevation render, inspector, measure panel, rule panel).
After that, the dimension gap is the thing that limits the whole app: only 23
products are placeable, so autofill has a 23-SKU universe.

## Editor UI landed (2026-12-10)

web/ served at / with a /static mount. Single page, no build step: elevation
to scale, inspector with x/facings nudges through the gated PATCH, per-shelf
autofill applying its own proposal, measure queue, rule panel, findings with
hard ones in red.

NOT visually verified by an agent - only that / serves 200 and that every
endpoint the page calls is covered by an API test. First human pass should
check: block widths against mm labels, autofill button placement, that the
inspector survives a nudge that gets rejected, and the queue form on a phone.

Known sparse-by-data: 23 placeable products means autofill fills ~9 and
rejects the rest, and every block reads 0/wk because no placeable product has
velocity.

## State as of 2026-12-08

- Build artefacts untracked (`planogram.db`, `.before-*` copies, `.pyc`,
  egg-info) and `.gitignore` committed; the DB is rebuilt by `make seed`.
- Enrichment pass 1 applied to 23 products from `data/legacy/catalogue_v1.csv`
  (category + format only). Brand was left alone: it agreed on just 3 of 22
  candidates, so legacy brand is advisory.
- `tools/enrich_legacy.py` is two-phase (`--plan` then `--commit --from`),
  blank-only, and never touches verified/measured_at/dims/weight.
- Coverage reality: the legacy and vendor assortments are near-disjoint.
  GTIN overlap is 2 rows; unique description-prefix matching adds 18. Any
  future enrichment needs a real UPC lookup, not this file.

## Uncertain-digit resolution (2026-12-09)

- 5 queued International Harvest rows (`?739446...`) resolved via checksum,
  each uniquely to a leading `0`, normalised to 12-digit UPC-A and imported as
  RNF0633-RNF0637. Rainforest queue is now 12 rows with 0 `?` codes.
- Rainforest workbook codes unwrapped from `="..."` formulas to plain text
  (645 cells) after `openpyxl` dropped the cached values on save.
- Re-import was run twice by accident: 5 inserted, then 0 inserted, 637
  merged. `RNF0001` and the other 632 codes were preserved, confirming the
  merge path is idempotent.
- The 5 new descriptions are thin (`Organic`, `Organic Coconut`) because the
  vendor file itself truncates; row 420 ends `(12` so its case-pack flag is
  missed by the `N x size` regex.
- STILL QUEUED: 12 Rainforest rows (4 checksum, 6 length, 2 pita dupes), 40
  KEHE, 4 LIPARI.

## D4 case packs (2026-12-09, closed)

- Keep all 67, flagged. Zero false positives; pruning would remove ~62
  products for the sake of 5 redundant unit twins.
- Consequence recorded: case rows are not shelf units. A planogram must not
  treat a 12-pack as one facing.
- Gap: truncation eats the quantity on the rows where the pattern falls past
  35 chars, so the case count is not parseable from staging. Follow-up work
  is a `case_pack` integer populated at import from the workbook, which is
  the only place the full string survives.

## Velocity pass 1 (2026-12-09)

- `tools/apply_velocity.py` joins the SPINS movement workbook
  (`~/Documents/Lovettsville Item Movement Through 100526.xlsx`, sheet
  `LVTSvsMA_itemvt`, header row 3, key `UPC EAN13` col C, units col L) on
  EAN13 and writes `velocity = units / 52` only where NULL.
- 31 store-level values written, including one measured zero (KEH0903).
  1.63% coverage. Regional-only items stay NULL by design.
- The not-sold workbook (`~/Documents/Lovettsville SPINS Items Not Sold 52
  weeks.xlsx`, header row 2, UPC col E, 12-digit EAN prefix missing the check
  digit) yields 23 prune candidates. 7 conflict with measured units.
- Both source workbooks live outside the repo and are NOT committed.
- Overlap is poor because both exports are HBC-only: 87 of 1907 items appear
  in movement at all. Grocery has no velocity source yet.

## State as of 2026-12-08

- Build artefacts untracked (`planogram.db`, `.before-*` copies, `.pyc`,
  egg-info) and `.gitignore` committed; the DB is rebuilt by `make seed`.
- Enrichment pass 1 applied to 23 products from `data/legacy/catalogue_v1.csv`
  (category + format only). Brand was left alone: it agreed on just 3 of 22
  candidates, so legacy brand is advisory.
- `tools/enrich_legacy.py` is two-phase (`--plan` then `--commit --from`),
  blank-only, and never touches verified/measured_at/dims/weight.
- Coverage reality: the legacy and vendor assortments are near-disjoint.
  GTIN overlap is 2 rows; unique description-prefix matching adds 18. Any
  future enrichment needs a real UPC lookup, not this file.

## Format inference, UPC lookup and case packs (2026-12-12)

- `tools/infer_category.py` proposes category and format from a curated
  head-noun table learned from 1.0, head-final within the first comma
  segment, with a learned bigram tier. 1,043 categories written (1,159
  total). Formats come mostly from a per-category default: a keyword cannot
  see pack size, so those dims are plausible, not measured.
- `src/planogram/pack.py` holds the shared size tables and `nearest()`.
  Format codes carry their size as an ounce suffix, except flour and bulk
  which are pounds.
- `tools/lookup_upc.py` queries Open Food Facts per GTIN and caches every
  response, 404s included, under `data/upc_cache/`. OFF taxonomy tags are
  matched by specificity, not order. 609 of 748 dimension-less GTINs are
  fetched; 139 remain. Re-run `--limit 748` and the cache makes resume free.
- OFF results are NOT in the catalogue yet; only the cached responses are
  committed, so a later pass costs nothing.
- `case_pack` is a product column (migration 005), parsed from
  `(12 x 12oz)`-style descriptions at import and backfilled on 67 rows.
  Recovery CSVs carry it.
- Two check-digit barcodes repaired and confirmed against OFF (RAINFOR 521,
  KEHE 470). LIPARI 188 (`02502409`) is a real product whose check digit is
  wrong upstream; it stays queued rather than being rewritten.
- Vendor queue stands at 59: 39 internal 3-6 digit SKUs, 15 unresolvable
  checksums, 3 duplicates, 2 mixed. Nothing mechanically decidable remains.

## Format inference, UPC lookup and case packs (2026-12-12)

- `tools/infer_category.py` proposes category and format from a curated
  head-noun table learned from 1.0, head-final within the first comma
  segment, with a learned bigram tier. 1,043 categories written (1,159
  total). Formats come mostly from a per-category default: a keyword cannot
  see pack size, so those dims are plausible, not measured.
- `src/planogram/pack.py` holds the shared size tables and `nearest()`.
  Format codes carry their size as an ounce suffix, except flour and bulk
  which are pounds.
- `tools/lookup_upc.py` queries Open Food Facts per GTIN and caches every
  response, 404s included, under `data/upc_cache/`. OFF taxonomy tags are
  matched by specificity, not order. 609 of 748 dimension-less GTINs are
  fetched; 139 remain. Re-run `--limit 748` and the cache makes resume free.
- OFF results are NOT in the catalogue yet; only the cached responses are
  committed, so a later pass costs nothing.
- `case_pack` is a product column (migration 005), parsed from
  `(12 x 12oz)`-style descriptions at import and backfilled on 67 rows.
  Recovery CSVs carry it.
- Two check-digit barcodes repaired and confirmed against OFF (RAINFOR 521,
  KEHE 470). LIPARI 188 (`02502409`) is a real product whose check digit is
  wrong upstream; it stays queued rather than being rewritten.
- Vendor queue stands at 59: 39 internal 3-6 digit SKUs, 15 unresolvable
  checksums, 3 duplicates, 2 mixed. Nothing mechanically decidable remains.

## 2026-12-12 — OFF search tool and the 122-row residual

`tools/search_off.py` joins `tools/lookup_upc.py`. It searches OFF by product
name, ranks candidate hits by token overlap, and caches every query under
`data/off_search/` (empty result set cached too). 28 rows were recovered from
the cache after live runs became impractical on 503s; the merge was rebuilt
from disk rather than the network.

Coverage after that pass: 122 products with no category, 121 with no
dimensions, 1,787 categorised and sized of 1,909.

### Dimension provenance is now three tiers of falling quality

Nothing distinguishes them in the data yet, so the measure queue cannot sort by
confidence:

1. `measured` — width/height read from an OFF product record
2. `word` — a word or size token in the description mapped through
   `data/formats.csv` (`bottle24`, `box12`, …)
3. `default` — a per-category DEFAULT_FORMAT applied because neither of the
   above fired

The 122 residual will add a fourth, `manual`. Adding `dim_source` (migration
006) is the prerequisite for both honest triage and for manual entry not being
indistinguishable from a measured size.

### Residual

No barcode hit and no usable OFF search result. Needs manual entry from the
vendor spec sheets, or a different source. Export with
`tools/export_residual.py`, fill the cells, then `tools/apply_manual.py` — blank cells are left untouched.

## 2026-12-12 — OFF search tool and the 122-row residual

`tools/search_off.py` joins `tools/lookup_upc.py`. It searches OFF by product
name, ranks candidate hits by token overlap, and caches every query under
`data/off_search/` (empty result set cached too). 28 rows were recovered from
the cache after live runs became impractical on 503s; the merge was rebuilt
from disk rather than the network.

Coverage after that pass: 122 products with no category, 121 with no
dimensions, 1,787 categorised and sized of 1,909.

### Dimension provenance is now three tiers of falling quality

Nothing distinguishes them in the data yet, so the measure queue cannot sort by
confidence:

1. `measured` — width/height read from an OFF product record
2. `word` — a word or size token in the description mapped through
   `data/formats.csv` (`bottle24`, `box12`, …)
3. `default` — a per-category DEFAULT_FORMAT applied because neither of the
   above fired

The 122 residual will add a fourth, `manual`. Adding `dim_source` (migration
006) is the prerequisite for both honest triage and for manual entry not being
indistinguishable from a measured size.

### Residual

No barcode hit and no usable OFF search result. Needs manual entry from the
vendor spec sheets, or a different source. Export with
`tools/export_residual.py`, fill the cells, then `tools/apply_manual.py` — blank cells are left untouched.
