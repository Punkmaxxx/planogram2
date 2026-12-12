# Planogram 2.0

2D grocery planogram editor over a real product catalogue. FastAPI + SQLite.

**Status: pre-alpha.** The catalogue is real and mostly sized. The editor
renders shelves, places blocks and enforces rules, but has had no human
visual pass yet.

## Catalogue

Built vendor-first from three supplier workbooks (KEHE, RAINFOR, LIPARI) —
never from the retired 1,952-row catalogue, which stays as reference at
`data/legacy/catalogue_v1.csv`.

| | count |
|---|---|
| products | 1,909 |
| with barcode | 1,907 |
| with category | 1,787 |
| with dimensions | 1,788 |
| no category | 122 |
| no dimensions | 121 |

Barcodes, brands, descriptions, categories and dimensions are real. Nothing
is invented. Categories and sizes were recovered by Open Food Facts lookup
(barcode, then name search) and by keyword inference, in that order of trust.

### Dimension provenance

Every product records where its size came from, in falling order of trust:

1. `measured` — an OFF record, or a human through the measurement endpoint
2. `manual` — hand-entered through `tools/apply_manual.py`
3. `word` — a size token mapped through `data/formats.csv`
4. `default` — a per-category default applied when nothing else fired
5. `unknown` — filled before the column existed; provenance lost
6. NULL — no dimensions at all

The measure queue surfaces the weakest tiers first so guesses get replaced
before they are trusted.

## Run

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    make seed                          # restores data/catalogue.csv into an empty DB
    .venv/bin/python -m uvicorn planogram.main:app --reload

Editor at `/`, OpenAPI at `/docs`. System pip is PEP 668-managed; use the venv.

## Ingest a vendor list

    python tools/import_vendor.py data/vendor/kehe.csv --vendor KEHE          # dry run
    python tools/import_vendor.py data/vendor/kehe.csv --vendor KEHE --commit # backup + insert

## Tools

| tool | purpose |
|---|---|
| `import_vendor.py` | stage a vendor workbook, queue bad barcodes, insert good ones |
| `export_catalogue.py` | write `data/catalogue.csv`; refuses non-reseedable data |
| `lookup_upc.py` | Open Food Facts barcode lookup, cached under `data/upc_cache` |
| `search_off.py` | OFF name search for products with no barcode hit, cached under `data/off_search` |
| `infer_category.py` | keyword category and format proposals |
| `apply_format_dims.py` | fill dimensions from `data/formats.csv` presets |
| `export_residual.py` | dump the uncategorised and unsized rows to `data/residual.csv` |
| `apply_manual.py` | apply a hand-filled residual sheet, stamping `manual` |
| `check_upcs.py` | audit barcode validity |

## Test

    .venv/bin/pip install -r requirements-dev.txt
    make lint && make test

## Integrity rules

See `docs/INGESTION.md`. Highlights: barcodes stored only when fully valid
GTINs; no fabricated velocity or margin; commit always backs up the DB first;
`data/catalogue.csv` must stay reseedable.

## Not done yet

- 122 products with no category and no size — need manual entry from spec
  sheets (`data/residual.csv` is exported and waiting)
- 59 vendor queue rows at the mechanical floor: 39 internal 3-6 digit SKUs,
  15 unresolvable check digits, 3 duplicates, 2 mixed
- no velocity source for Grocery; both SPINS exports are HBC-only
- sprites on 13 of 1,909 products
- editor needs a human visual pass: dimming, typography, autofill behaviour
