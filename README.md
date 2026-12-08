# Planogram 2.0

2D grocery planogram, rebuilt vendor-first. The catalogue starts EMPTY and
grows only from real vendor lists — the old 1,952-row catalogue is a
reference (`data/legacy/catalogue_v1.csv`), never a seed.

## Run
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    python -m planogram.seed          # creates the empty DB
    uvicorn planogram.main:app --reload

## Ingest a vendor list
    python tools/import_vendor.py data/vendor/kehe.csv --vendor KEHE          # dry run
    python tools/import_vendor.py data/vendor/kehe.csv --vendor KEHE --commit # backup + insert

## Test
    pip install -r requirements-dev.txt
    pytest -q && ruff check . && mypy src tools

## Integrity rules
See docs/INGESTION.md. Highlights: barcodes stored only when fully valid
GTINs; no fabricated velocity/margin; dimensions only from formats.csv or
the measurement endpoint; commit always backs up the DB first.
