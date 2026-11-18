-- 0027  A Level or quantity nobody has chosen yet: estimate.estimate_line.to_confirm
--       (PLAN.md §53.9 answer 5, the product owner, 2026-11-18; schema change register S72).
--
-- WHY. A worksheet row that names a library item and leaves the Level or the quantity blank becomes
-- a line whose two NOT NULL columns hold the schema's defaults (Medium, 1). Nobody chose them, and
-- the owner's rule is that nothing is assumed silently: the line reads as incomplete, and gate G1
-- holds the estimate, until a person sets the field on the line. "Not chosen" was first read from
-- the estimate's event log (the review fixes of P6); a gate that depends on a log passes silently
-- when the log's row is absent, so the fact now has a column of its own.
--
--   S72  estimate.estimate_line.to_confirm text[]   NULL, or a list of 'level' and 'quantity': the
--        fields the worksheet left blank and nobody has set since. The import writes it; a line
--        update that names the field removes that member (at any value); a new revision's copy
--        carries it; clearing the adjusted hours leaves it. NULL on every line that exists today.
--
-- WHAT IS NOT TOUCHED. handoff/database/schema.sql (0001) is not edited. No existing column,
-- constraint, trigger, view or function changes. selected_complexity and quantity keep their NOT
-- NULL and their defaults. The frozen-revision trigger of 0022 covers the new column as it covers
-- every column of the line.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, DROP CONSTRAINT IF EXISTS. Applying it twice raises nothing.

ALTER TABLE estimate.estimate_line
  ADD COLUMN IF NOT EXISTS to_confirm text[];

ALTER TABLE estimate.estimate_line DROP CONSTRAINT IF EXISTS line_to_confirm_members;
ALTER TABLE estimate.estimate_line
  ADD CONSTRAINT line_to_confirm_members
  CHECK (to_confirm IS NULL OR (cardinality(to_confirm) > 0 AND to_confirm <@ ARRAY['level', 'quantity']::text[]));

COMMENT ON COLUMN estimate.estimate_line.to_confirm IS
  'v2 (0027): the Level or quantity a worksheet row left blank and nobody has set on the line since (PLAN.md §53.9 answer 5). NULL when there is nothing to choose. Gate G1 holds the estimate while it is not NULL.';
