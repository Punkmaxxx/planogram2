-- 004: one rule row per kind.
-- The evaluator picks the first enabled rule of a kind, so duplicates are
-- ambiguous. Seeded defaults and POST upserts rely on this.
CREATE UNIQUE INDEX IF NOT EXISTS ux_rulerow_kind ON rulerow (kind);
