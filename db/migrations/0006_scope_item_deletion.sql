-- 0006 — the record of a Scope Item removed from the Global Scope Item Master.
--
-- Retiring an item is already in the schema of record: gsim.scope_item.lifecycle_status
-- carries PUBLISHED and RETIRED, and every view, filter and rail reads only PUBLISHED.
-- That is the reversible removal, and it keeps the row — so an estimate line, an
-- import match or a publication event that points at it still resolves.
--
-- A permanent deletion is the other case: an item that should never have been in
-- the master at all. It takes the row with it, and with the row goes the answer to
-- "what was SI-XXX-000, and who decided it should go?" — which is exactly what a
-- governed catalogue has to be able to answer. This table is that answer: the
-- thirteen source fields as they stood, the linkage that was removed with them,
-- the reason, and the account that took the decision.
--
-- Deletion is refused while anything still points at the item (the API names what);
-- so this table never holds a row whose absence broke a foreign key elsewhere.

CREATE TABLE IF NOT EXISTS govern.scope_item_deletion (
  deletion_id        bigserial PRIMARY KEY,
  si_id              text NOT NULL,                       -- no FK: the row it names is gone
  platform_name      text NOT NULL,
  group_name         text NOT NULL,
  template_name      text NOT NULL,
  description        text NOT NULL,
  assumptions        text,
  estimating_factor  text,
  role_name          text NOT NULL,
  level_1_hours      numeric(8,2) NOT NULL,
  level_2_hours      numeric(8,2) NOT NULL,
  level_3_hours      numeric(8,2) NOT NULL,
  scoping_guidance   text,
  scoping_questions  text,
  lifecycle_status   text NOT NULL,                       -- what it was when it was deleted
  source_row_hash    text,
  removed_linkage    jsonb NOT NULL,                      -- the mapping rows that went with it
  reason             text NOT NULL CHECK (btrim(reason) <> ''),
  deleted_by         text NOT NULL,
  deleted_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS scope_item_deletion_si_idx ON govern.scope_item_deletion (si_id);
CREATE INDEX IF NOT EXISTS scope_item_deletion_at_idx ON govern.scope_item_deletion (deleted_at DESC);
COMMENT ON TABLE govern.scope_item_deletion IS
  'One row per permanently deleted Scope Item: the thirteen source fields as they stood, the linkage removed with them, and the reason. Retirement (lifecycle_status = RETIRED) keeps the row and is not recorded here.';

-- Migrations run before db/bootstrap/roles.sql on a fresh database, so the grants
-- are conditional on the roles existing (the same guard as 0004).
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT ON govern.scope_item_deletion TO estimator_app;   -- a deletion record is never edited or unwritten
    GRANT USAGE, SELECT ON SEQUENCE govern.scope_item_deletion_deletion_id_seq TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON govern.scope_item_deletion TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON govern.scope_item_deletion TO estimator_sync;
  END IF;
END $grants$;
