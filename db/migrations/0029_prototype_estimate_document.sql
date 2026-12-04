-- 0029: a place for the artifact prototype to keep its estimates (PLAN.md §55; the user, 2026-12-02:
-- "the link to the gcp is to store the estimates").
--
-- The Estimator prototype is a Claude artifact that calculates in the page (prototype/estimator). It is
-- separate from the governed application: its estimates are not revisions, carry no snapshot and are not
-- calculated by backend/app/engine. This table only keeps them, whole, as the JSON document the page works
-- on, one row per person and document. Nothing governed reads it: no view, no filter, no analytics, no export.
--
-- It is NOT estimate.estimate. The name says prototype so that nobody mistakes a row here for an estimate of
-- record, and the rows are a person's own: the API serves a document to its owner and to nobody else.
--
-- Additive and idempotent. handoff/database/schema.sql is not edited. The number 0029 was once proposed for
-- a different change (a worksheet label on estimate_line), which the owner declined and which was never
-- merged; this file is unrelated to it.

CREATE TABLE IF NOT EXISTS estimate.prototype_document (
  owner_user_id text        NOT NULL,
  doc_id        text        NOT NULL CHECK (length(doc_id) BETWEEN 1 AND 100),
  body          jsonb       NOT NULL CHECK (jsonb_typeof(body) = 'object'),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_user_id, doc_id)
);

COMMENT ON TABLE estimate.prototype_document IS
  '0029 (PLAN.md §55): the documents of the artifact prototype (prototype/estimator), kept whole as JSON, one per person and document. Not estimates of record: calculated in the page, never by the governed engine, and read by nothing governed.';

-- the roles may not exist yet on a database being built for the first time; bootstrap/roles.sql grants the
-- schema as a whole afterwards (guarded the way 0025 guards its own)
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.prototype_document TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON estimate.prototype_document TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.prototype_document TO estimator_superuser;
  END IF;
END $$;
