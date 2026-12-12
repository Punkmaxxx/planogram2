-- 006: where a product's dimensions came from.
-- Dims arrived in three waves of falling quality (measured OFF record, word
-- token, category default) and nothing distinguishes them, so the measure
-- queue cannot sort by confidence. 'unknown' covers the 1,787 rows filled
-- before this column existed.
ALTER TABLE product ADD COLUMN dim_source VARCHAR(16);
