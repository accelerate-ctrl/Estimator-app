-- 0015 — three provenance labels for the direct offering link (PLAN.md §31.2.2, S32).
--
-- mapping.mapping_origin says where a reviewed row came from. Its five labels
-- (PROTOTYPE, USER, INHERITED, SYNC, PUBLICATION) name every source the
-- catalogue linkage has had. The direct GSIM -> Productised Offering link
-- (migration 0016) has three sources none of them describes:
--
--   REFERENCE  the reviewed mapping workbook delivered by the product owner
--              (handoff/sources/offering_map/MAP-2026-10-05-v2), loaded PROPOSED
--   AUTOLINK   the application's own linker, run when a Scope Item is published
--   SCOUT      the custom-scope scout (PLAN.md §31.3; its tables arrive in 0017)
--
-- In a migration of their own because PostgreSQL will not use a new enum
-- label in the transaction that adds it — the 0002/0003 precedent. No DDL in
-- handoff/database/schema.sql is edited.
ALTER TYPE mapping.mapping_origin ADD VALUE IF NOT EXISTS 'REFERENCE';
ALTER TYPE mapping.mapping_origin ADD VALUE IF NOT EXISTS 'AUTOLINK';
ALTER TYPE mapping.mapping_origin ADD VALUE IF NOT EXISTS 'SCOUT';
