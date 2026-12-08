-- A duplicate barcode is a database error, not a process hope.
-- Blanks are exempt: rows awaiting a real UPC (needs_barcode) must insert.
CREATE UNIQUE INDEX IF NOT EXISTS ux_product_upc
  ON product (upc) WHERE upc != '';
