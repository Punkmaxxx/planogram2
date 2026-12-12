-- 005: case pack size.
-- Vendors print wholesale quantities inside the description, e.g. "(12 x 12oz)".
-- Descriptions are clipped at 35 chars, so the pack is captured at import
-- rather than re-derived from a truncated string later.
ALTER TABLE product ADD COLUMN case_pack INTEGER;
